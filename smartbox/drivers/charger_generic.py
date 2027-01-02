"""GenericChargerDriver: täcker de flesta laddboxar utan en handbyggd drivrutin per
märke, genom HA:s generiska switch.turn_on/off och number.set_value (om laddaren
exponerar strömgräns som en vanlig number-entitet). Easees "dynamiska" gräns och
fasväxling är äkta märkesspecifika HA-tjänster utan generisk motsvarighet.

OCPP (lbbrhzn/ocpp, HA:s OCPP-integration) - lärdomar från SpotNav (henrikekblad/spotnav-home-
assistant, MIT, bekräftat mot riktig hårdvara: Charge Amps HALO):
  - Strömgränsen skrivs till sessionens gräns (number.<cp>_session_current_limit eller
    ..._connector_<n>_session_current_limit), ALDRIG till number.<cp>_maximum_current - den är
    laddboxens bestående tak. Sessionens gräns är 'unavailable' utan pågående laddning; det är normalt.
  - IEC 61851-laddare levererar inte under 6 A: en gräns mellan 0 och 6 A höjs till 6 A, och 0 A
    betyder "stäng av" (switch av), inte en gräns på 0 som laddboxen kan avvisa.
  - Högst en skrivning per 10 s per laddbox.
  - Statusen normaliseras till samma ord som Easee-drivrutinen (connector-statusen i OCPP 1.6),
    så resten av motorn (anslutning, laddstopp-vakten) fungerar likadant.

Strömgräns via tjänst (current_limit_service): vissa integrationer har ingen number-entitet för
laddströmmen utan en egen tjänst - t.ex. Charge Amps molnintegration (kirei/hass-chargeamps:
chargeamps.set_max_current). Då anges tjänsten på laddarnivå i husets config:

    charger:
      driver: generic
      current_limit_service:
        service: chargeamps.set_max_current   # domän.tjänst
        field: max_current                     # fältet som får amperetalet (standard: max_current)
        data: {charge_point: "2012...", connector: 1}   # valfria fasta fält
      entities: {switch: ..., status: ...}

Finns både current_limit (number) och current_limit_service används number-entiteten.

Start/stopp via knappar (start_button/stop_button): Sungrows laddbox (AC007/AC011E/AC22E) via
TCzerny/ha-modbus-manager har knapparna "Start Charging"/"Stop Charging" (register 21211) och en
switch "Charger Enable" (21210 = laddboxen tillgänglig). Samma ordning som evcc:s Sungrow-drivrutin:
på = switch på (tillgänglig) + start-knappen; av = stopp-knappen, laddboxen förblir tillgänglig.
Samma knapp trycks högst en gång per BUTTON_REPEAT_S, så en gräns på 0 A varje varv skriver inte
registret om och om igen.
"""
import time

from drivers.host import homeassistant
from drivers.charger import ChargerDriver

MIN_CHARGE_A = 6
MIN_WRITE_INTERVAL_S = 10.0
BUTTON_REPEAT_S = 300.0

# OCPP 1.6 connector-status (och vanliga generiska ord) -> samma ord som Easee-drivrutinen använder.
_STATUS = {
    # cFos Powerbrain sensor.py publishes numbered display values, not OCPP words (#226).
    "1:standby": "disconnected", "2:carconnected": "awaiting_start",
    "3:charging": "charging", "4:charging/vent": "charging",
    "5:error": "offline", "6:offline": "offline",
    "available": "disconnected", "preparing": "awaiting_start", "charging": "charging",
    "suspendedev": "completed", "suspendedevse": "paused", "finishing": "completed",
    "reserved": "awaiting_start", "unavailable": "offline", "faulted": "offline",
    "disconnected": "disconnected", "connected": "awaiting_start", "ready": "awaiting_start",
    "completed": "completed", "paused": "paused", "offline": "offline", "error": "offline",
    # Sungrow-laddbox, register 21316 (ha-modbus-manager och Louisbertelsmann-yaml:en).
    "idle": "disconnected", "standby": "awaiting_start",
    "chargingsuspended(pile)": "paused", "chargingissuspended(pileside)": "paused",
    "chargingsuspended(vehicle)": "completed", "chargingissuspended(vehicleside)": "completed",
    "chargingcompleted": "completed", "chargingiscompleted": "completed",
    "disabled": "offline", "fault": "offline",
    # Zaptec Go/Go 2/Pro via custom-components/zaptec: sensorn "Charger mode" (v0.8.x, tidigare
    # "Charger operation mode") ger connected_* (EnergyWizard #1115).
    # connected_finished betyder bara "laddar inte just nu" — Zaptec visar det även när
    # EnergyWizard själv pausat laddningen (0 A/switch av), så det får INTE bli "completed":
    # då sätter motorn charge_completed och startar aldrig igen fast bilen är långt ifrån
    # full (EnergyWizard #1123). Det blir "paused" (jämför OCPP SuspendedEVSE=paused,
    # SuspendedEV=completed): en full bil fångas i stället av SOC, och bilen slutar ladda
    # själv trots ström om den är full.
    "connected_requesting": "awaiting_start", "connected_charging": "charging",
    "connected_finished": "paused",
}


def normalize_status(raw):
    if raw is None:
        return None
    key = str(raw).strip().lower().replace(" ", "").replace("_", "").replace("-", "")
    for k, v in _STATUS.items():
        if key == k.replace("_", ""):
            return v
    return str(raw).strip().lower()


def _parse_service(cfg) -> tuple | None:
    """{service: 'domän.tjänst', field?, data?} -> (domän, tjänst, fält, data). None om ogiltig/saknas."""
    if not isinstance(cfg, dict):
        return None
    name = str(cfg.get("service") or "").strip()
    if name.count(".") != 1 or not all(name.split(".")):
        if name:
            print(f"⚠️ current_limit_service: ogiltig tjänst '{name}' - ange domän.tjänst, t.ex. chargeamps.set_max_current")
        return None
    domain, service = name.split(".")
    data = cfg.get("data") if isinstance(cfg.get("data"), dict) else {}
    return domain, service, str(cfg.get("field") or "max_current"), dict(data)


class GenericChargerDriver(ChargerDriver):
    """Default för laddare utan egen drivrutin. Kräver bara en switch-entitet
    (på/av) - strömgräns är valfri, fasväxling stöds inte."""
    supports_phase_switch = False

    def __init__(self, id: str, entities: dict | None = None, current_limit_service: dict | None = None):
        self.id = id
        self._e = entities or {}
        self._svc = _parse_service(current_limit_service)
        self._last_write = {"amps": None, "t": 0.0}

    @property
    def has_current_limit(self) -> bool:
        return bool(self._e.get("current_limit") or self._svc)

    def read_state(self) -> dict:
        status_e = self._e.get("status")
        current_e = self._e.get("current_limit")
        import_e = self._e.get("current_import")
        raw = homeassistant._get_raw_state(status_e) if status_e else None
        # Laddeffekt (#140): entities.power_kw eller power - i kW eller W (enheten ur HA, annars > 100 = W)
        power_e = self._e.get("power_kw") or self._e.get("power")
        power_kw = None
        if power_e:
            w = homeassistant.get_power_w(power_e)
            unit = str(((homeassistant._states_cache.get(power_e) or {}).get("attributes") or {}).get("unit_of_measurement") or "")
            if w is not None:
                power_kw = w / 1000.0 if unit in ("W", "kW", "MW") or w > 100 else w
        phase_a = []
        for key in ("current_l1", "current_l2", "current_l3"):
            ent = self._e.get(key)
            phase_a.append(homeassistant._get_numeric_state(ent) if ent else None)
        measured = [v for v in phase_a if v is not None]
        current_a = homeassistant._get_numeric_state(import_e) if import_e else (
            max(measured) if measured else
            (homeassistant._get_numeric_state(current_e) if current_e else None))
        return {
            "status": normalize_status(raw),
            "status_raw": raw,
            # current_a = uppmätt laddström (current_import eller fasströmmar); saknas de används gränsen
            "current_a": current_a,
            "current_is_limit": not import_e and not measured and bool(current_e),
            "current_l1": phase_a[0],
            "current_l2": phase_a[1],
            "current_l3": phase_a[2],
            "power_kw": round(power_kw, 3) if power_kw is not None else None,
            "phases": None,
        }

    def set_limit_a(self, amps: int, reason: str | None = None) -> bool:
        amps = int(amps or 0)
        if amps <= 0:
            self.turn_off()
            self._last_write = {"amps": 0, "t": time.time()}
            return True
        amps = max(MIN_CHARGE_A, amps)
        current_e = self._e.get("current_limit")
        if not current_e and not self._svc:
            return False
        now = time.time()
        if self._last_write["amps"] == amps:
            return True
        if now - self._last_write["t"] < MIN_WRITE_INTERVAL_S:
            return False                                  # försök igen nästa varv
        if current_e:
            ok = homeassistant.set_number(current_e, amps)
        else:
            domain, service, field, data = self._svc
            ok = homeassistant.call_service(domain, service, {**data, field: amps})
        if ok:
            self._last_write = {"amps": amps, "t": now}
        return ok

    def set_phases(self, phases: int) -> None:
        pass

    def _press(self, key: str) -> bool:
        """Trycker start_button/stop_button. Samma knapp högst en gång per BUTTON_REPEAT_S."""
        button_e = self._e.get(key)
        if not button_e:
            return False
        now = time.time()
        last = getattr(self, "_last_press", None)
        if last and last[0] == key and now - last[1] < BUTTON_REPEAT_S:
            return True
        ok = homeassistant.press_button(button_e)
        if ok:
            self._last_press = (key, now)
        return bool(ok)

    def turn_on(self) -> None:
        switch_e = self._e.get("switch")
        if switch_e:
            homeassistant.set_switch(switch_e, True)
        self._press("start_button")

    def turn_off(self) -> None:
        if self._e.get("stop_button"):
            self._press("stop_button")                    # laddboxen förblir tillgänglig (switch på)
            return
        switch_e = self._e.get("switch")
        if switch_e:
            homeassistant.set_switch(switch_e, False)
