"""Opt-in local EnergyHub battery control; unverified on hardware.

Auto/charge/discharge and optional verified native standby are supported. RevD's default-mode description is
ambiguous; writes require explicit confirmation that mode 0 releases control on
the installation's firmware. Neither solar-only hold nor exact idle is assumed.
"""
import logging
import math
import time
from dataclasses import dataclass

from drivers.host import battery_follow, shadow
from drivers.battery import BatteryDriver
from drivers.ferroamp_modbus import (
    EnergyHubConnection, read_float, read_words, shadow_write, write_float, write_word,
)

log = logging.getLogger(__name__)
POWER_FOLLOW_GRACE_S = 60
POWER_FOLLOW_STALE_S = 120


@dataclass
class PowerCommand:
    intent: str
    watts: float
    sent_at: float
    mqtt_attempted: bool = False
    terminal: bool = False


class FerroampBatteryDriver(BatteryDriver):
    def __init__(self, modbus=None, control_enabled=False, default_mode_verified=False,
                 max_power_w=5000.0, reserve_soc=20.0, max_soc=100.0,
                 live_control_confirmed=False, exclusive_owner_confirmed=False,
                 standby_reference_w=None, standby_verified=False, module_telemetry=None,
                 maintenance_soc=None, command_transport='modbus', mqtt=None, mqtt_control_verified=False,
                 normal_max_soc=None, discharge_buffer_soc=0):
        self._bus = EnergyHubConnection(modbus)
        if command_transport not in ('modbus', 'mqtt', 'modbus_mqtt_auto'):
            raise ValueError('Select modbus, mqtt or modbus_mqtt_auto explicitly')
        self.command_transport = command_transport
        self._split_transport = command_transport == 'modbus_mqtt_auto'
        self._needs_mqtt_auto = self._split_transport
        self._retry_auto_at = 0.0
        self._power_command = None
        self._mqtt = None
        if command_transport != 'modbus':
            from drivers.ferroamp_mqtt import CommandClient
            self._mqtt = CommandClient(mqtt, identity={'host': self._bus.host, 'port': self._bus.port,
                                                      'unit_id': self._bus.unit_id},
                                       execution_result_only=self._split_transport)
        verified = default_mode_verified if command_transport == 'modbus' else mqtt_control_verified
        self._enabled = control_enabled is True and verified is True
        self._live_in_shadow = (self._enabled and live_control_confirmed is True
                                and exclusive_owner_confirmed is True)
        self._standby_w = None
        self._pending_reference = None
        self._pending_release = False
        self._maintenance = False
        self._maintenance_soc = None
        if maintenance_soc is not None:
            if type(maintenance_soc) not in (int,float) or not math.isfinite(maintenance_soc) or not 50 <= maintenance_soc <= 100:
                raise ValueError('Explicit verified maintenance SOC required')
            self._maintenance_soc = float(maintenance_soc)
        self._modules = None
        if (module_telemetry or {}).get('enabled') is True:
            from drivers.ferroamp_modules import ModuleTelemetry
            self._modules = ModuleTelemetry(module_telemetry)
        if standby_verified is True:
            if (type(standby_reference_w) not in (int,float) or not math.isfinite(standby_reference_w)
                    or not 0 < standby_reference_w <= 50):
                raise ValueError('Verified standby requires an explicit small positive reference')
            self._standby_w = float(standby_reference_w)
        self._max_power = float(max_power_w)
        self._reserve, self._max_soc = float(reserve_soc), float(max_soc)
        if not math.isfinite(self._max_power) or not 0 < self._max_power <= 1e9:
            raise ValueError("EnergyHub max_power_w must be finite and positive")
        if not 0 <= self._reserve < self._max_soc <= 100:
            raise ValueError("EnergyHub SOC limits must satisfy 0 <= reserve < max <= 100")
        self._base_reserve = self._reserve
        self._standby_floor = self._reserve
        if type(discharge_buffer_soc) not in (int, float) or not math.isfinite(discharge_buffer_soc) or not 0 <= discharge_buffer_soc <= 20:
            raise ValueError('Invalid discharge reserve margin')
        self.configure_limits(self._max_soc if normal_max_soc is None else normal_max_soc,
                              self._base_reserve + discharge_buffer_soc)
        if self._standby_w is not None and self._standby_w > self._max_power:
            raise ValueError('Standby reference exceeds configured maximum power')

    def supports_control(self):
        return bool(self._bus.host) and self._enabled

    def configure_limits(self, normal_max_soc, discharge_floor_soc, reserve_soc=None):
        # reserve_soc is the effective reserve: max(user reserve, the device's own
        # minimum SoC) from energywizard #927. Standby is a small discharge, so it
        # must stop at that floor too, not at the user's lower reserve.
        standby_floor = self._base_reserve if reserve_soc is None else reserve_soc
        if (any(type(v) not in (int, float) or not math.isfinite(v)
                for v in (normal_max_soc, discharge_floor_soc, standby_floor))
                or not self._base_reserve <= standby_floor <= discharge_floor_soc
                or not discharge_floor_soc < normal_max_soc <= self._max_soc):
            raise ValueError('Invalid normal battery operating limits')
        self._normal_soc = float(normal_max_soc)
        self._reserve = float(discharge_floor_soc)
        self._standby_floor = float(standby_floor)

    def supported_intents(self):
        return ({"auto", "charge", "discharge"} | ({"standby"} if self._standby_w is not None else set())) if self.supports_control() else set()

    def read_state(self):
        state = {"soc_pct": None, "power_w": None, "capacity_kwh": None, "mode": None}
        if self._modules is not None:
            self._modules.start()
            state['modules'] = self._modules.snapshot()
        unit = self._bus.unit_id
        with self._bus.connect() as client:
            if client is None:
                return state
            soc = read_float(client, 6016, unit)
            state["soc_pct"] = soc if soc is not None and 0 <= soc <= 100 else None
            state["soc_sample_at"] = time.time() if state["soc_pct"] is not None else None
            state["soc_source"] = "modbus_received"
            power = read_float(client, 6100, unit)
            state["power_w"] = -power * 1000 if power is not None else None
            state["power_sample_at"] = time.time() if power is not None else None
            capacity = read_float(client, 6008, unit)
            state["capacity_kwh"] = capacity if capacity is not None and capacity > 0 else None
            mode = read_words(client, 6104, 1, unit)
            state["mode"] = str(mode[0]) if mode is not None else None
        return state

    def set_mode(self, mode):
        return self.apply_intent(mode)

    def supports_maintenance(self):
        return self.supports_control() and self._maintenance_soc is not None and self._standby_w is not None

    def hub_maintenance_active(self):
        return self._mqtt is not None and self._mqtt.maintenance_active()

    def set_balancing(self, active):
        self._maintenance = active is True and self.supports_maintenance()

    def configure_maintenance_soc(self, maintenance_soc):
        """Set/clear the verified maintenance ceiling without a restart.

        None removes maintenance authority. A value is accepted only in the
        same 50..100 band as construction; invalid data never widens it.
        """
        if maintenance_soc is None:
            self._maintenance_soc = None
            self._maintenance = False
            return
        if type(maintenance_soc) not in (int, float) or not math.isfinite(maintenance_soc) or not 50 <= maintenance_soc <= 100:
            raise ValueError('Invalid maintenance SOC')
        self._maintenance_soc = float(maintenance_soc)

    def close(self):
        try:
            if self._modules is not None:
                self._modules.stop()
        finally:
            if self._mqtt is not None:
                self._mqtt.close()

    def watchdog(self):
        if self._mqtt is None or not self.supports_control():
            return False
        if not self._live_in_shadow and shadow.active():
            return False
        if self._mqtt.watchdog():
            self._needs_mqtt_auto = False
            if self._power_command and self._power_command.mqtt_attempted:
                self._power_command.terminal = True
            return True
        if self._needs_mqtt_auto and time.monotonic() >= self._retry_auto_at:
            return self._mqtt_auto()
        return False

    def _mqtt_auto(self):
        if self._split_transport:
            self._needs_mqtt_auto = True
            self._retry_auto_at = time.monotonic() + 30
        result = self._mqtt.request('auto')
        self.command_protocol_acknowledged = self._mqtt.protocol_acknowledged
        if result:
            self._needs_mqtt_auto = False
        return result

    def _soc_allows(self, intent, soc):
        if soc is None or not 0 <= soc <= 100:
            return False
        ceiling = self._maintenance_soc if self._maintenance else self._normal_soc
        floor = self._standby_floor if intent == 'standby' else self._reserve
        return not ((intent in ('discharge', 'standby') and soc <= floor)
                    or (intent == 'charge' and soc >= ceiling))

    def supervise_power(self, intent, power_w, state):
        """Recover a still-requested Modbus power command once using MQTT."""
        command = self._power_command
        standby = intent == 'standby'
        if standby and power_w is None:
            power_w = self._standby_w
        if (not command or command.terminal or self._needs_mqtt_auto
                or intent != command.intent or power_w is None or power_w < command.watts):
            return None
        if not self._live_in_shadow and shadow.active():
            return None
        now = time.time()
        age = now - command.sent_at
        if age < POWER_FOLLOW_GRACE_S:
            return None
        watts, stamp = state.get('power_w'), state.get('power_sample_at')
        fresh = (isinstance(watts, (int, float)) and math.isfinite(watts)
                 and isinstance(stamp, (int, float)) and command.sent_at < stamp <= now
                 and now - stamp <= 90)
        if not fresh:
            if age < POWER_FOLLOW_STALE_S:
                return None
            return self._stop_power(command, 'fresh battery power unavailable')
        measured = watts if intent == 'charge' else -watts
        tolerance = 2 * battery_follow.TOL_W if standby else battery_follow.target_tolerance_w(command.watts)
        if (standby or measured > 0) and abs(measured - command.watts) <= tolerance:
            return None
        if not standby and (measured < -tolerance or measured > command.watts + tolerance):
            return self._stop_power(command, 'wrong direction or excess output')
        if command.mqtt_attempted:
            return self._stop_power(command, 'battery under-delivery after MQTT retry')
        fresh_state = self.read_state()
        if not self._soc_allows(intent, fresh_state.get('soc_pct')):
            return self._stop_power(command, 'fresh state of charge outside limits')
        latest = fresh_state.get('power_w')
        if latest is None:
            return self._stop_power(command, 'battery power unavailable before MQTT retry')
        measured = latest if intent == 'charge' else -latest
        if not standby and (measured < -tolerance or measured > command.watts + tolerance):
            return self._stop_power(command, 'wrong direction or excess output before MQTT retry')
        if (standby or measured > 0) and abs(measured - command.watts) <= tolerance:
            return None
        command.mqtt_attempted = True
        log.warning('Ferroamp Modbus %s %.0f W measured %.0f W; retrying once via MQTT',
                    intent, command.watts, latest)
        if not self._mqtt.request('discharge' if standby else intent, command.watts):
            return self._stop_power(command, 'MQTT retry execution unconfirmed')
        command.sent_at = time.time()
        log.info('Ferroamp MQTT %s retry execution confirmed', intent)
        return 'retried'

    def _stop_power(self, command, reason):
        command.terminal = True
        log.warning('Ferroamp power command stopped: %s; requesting MQTT auto', reason)
        self._mqtt_auto()
        return 'stopped'

    def apply_intent(self, intent, power_w=None):
        self.command_reference_verified = False
        self.command_protocol_acknowledged = False
        if intent not in self.supported_intents():
            return False
        power = 0.0
        if intent == 'standby':
            if power_w is not None and (type(power_w) not in (int,float) or not math.isfinite(power_w)
                                        or abs(power_w-self._standby_w) > .001):
                return False
            power = min(self._standby_w, self._max_power) / 1000
        elif intent != "auto":
            if isinstance(power_w, bool):
                return False
            try:
                watts = self._max_power if power_w is None else float(power_w)
            except (TypeError, ValueError):
                return False
            if not math.isfinite(watts) or watts <= 0:
                return False
            power = min(watts, self._max_power) / 1000
            if intent == "charge":
                power = -power
        if not self._live_in_shadow and shadow_write(f"battery {intent}, reference={power:g} kW"):
            return True
        if self._mqtt is not None and intent == 'auto':
            self._power_command = None
            return self._mqtt_auto()  # Release does not require available SOC/Modbus.
        if self._needs_mqtt_auto:
            return False
        if self._split_transport:
            command = self._power_command
            watts = abs(power) * 1000
            if command and command.terminal and (command.intent, command.watts) == (intent, watts):
                return False
            if command and command.mqtt_attempted and not command.terminal and not self._mqtt_auto():
                return False
            self.command_protocol_acknowledged = False
            self._power_command = None
            ok = self._apply_power_or_modbus_auto(intent, power)
            if ok:
                self._power_command = PowerCommand(intent, watts, time.time())
            if not ok and self._needs_mqtt_auto:
                self._mqtt_auto()
                self.command_protocol_acknowledged = False  # The release receipt is not a power receipt.
            return bool(ok)
        return self._apply_power_or_modbus_auto(intent, power)

    def _apply_power_or_modbus_auto(self, intent, power):
        unit = self._bus.unit_id
        with self._bus.connect() as client:
            if client is None:
                return False
            if self._pending_release:
                if read_words(client, 6104, 1, unit) != [0]:
                    return False
                self._pending_release = False
                self._pending_reference = None
                if intent == 'auto':
                    self.command_reference_verified = True
                    return True
            if intent == "auto":
                self.command_reference_verified = self._release(client)
                return self.command_reference_verified
            # Fresh device SOC on every forced request; never rely on an old plan.
            soc = read_float(client, 6016, unit)
            if not self._soc_allows(intent, soc):
                return False
            if self.command_transport == 'mqtt':
                result = self._mqtt.request('discharge' if intent == 'standby' else intent, abs(power)*1000)
                self.command_protocol_acknowledged = self._mqtt.protocol_acknowledged
                return result
            if self._pending_reference is not None:
                if not self._matches(client, self._pending_reference):
                    return False
                confirmed = self._pending_reference
                self._pending_reference = None
                if abs(confirmed-power) <= .000001:
                    self.command_reference_verified = True
                    return True
            if self._split_transport:
                # An interrupted or ambiguous write needs a verified MQTT handback.
                self._needs_mqtt_auto = True
            else:
                self._pending_reference = power
            if not write_float(client, 6064, power, unit):
                return False
            if write_word(client, 6000, 1, unit) and self._bus.verify(lambda: self._matches(client, power, intent)):
                self.command_reference_verified = True
                self._pending_reference = None
                self._needs_mqtt_auto = False
                return True
            # If activation/verification failed, try to release, never report success.
            if not self._split_transport:
                self._release(client)
        return False

    def _matches(self, client, power, intent=None):
        mode = read_words(client, 6104, 1, self._bus.unit_id)
        reference = read_float(client, 6106, self._bus.unit_id)
        if mode != [1] or reference is None:
            return False
        if self._split_transport and intent in ('charge', 'discharge'):
            return reference * power > 0 and abs(reference - power) <= 0.1
        return abs(reference - power) <= 0.001

    def _release(self, client):
        self._pending_release = True
        confirmed = write_word(client, 6000, 0, self._bus.unit_id) and self._bus.verify(
            lambda: read_words(client, 6104, 1, self._bus.unit_id) == [0])
        if confirmed:
            self._pending_release = False
            self._pending_reference = None
        return confirmed
