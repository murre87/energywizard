"""SG Ready-drivrutin (core): fyra lägen block/normal/extra/max.

SG Ready är värmepumpsbranschens standard för prisstyrning: pumpen får
ett av fyra lägen i stället för ett börvärde. EnergyWizards plan talar
börvärde, så målet översätts: kallt mål = block, normalt = normal,
varmt = extra, mycket varmt = max. Lägesväljaren i HA (select med
alternativen ur discovery) är enda skrivvägen. Overifierad profil:
skuggläge först, skarp skrivning kräver ägarens bekräftelse
(pump_shadow, samma grind som overifierade HA-presets).
"""
import homeassistant
from drivers.heatpump import HeatPumpDriver


class SgReadyHeatPumpDriver(HeatPumpDriver):
    def __init__(self, entities: dict | None = None, modes: dict | None = None,
                 cfg: dict | None = None):
        self._e = dict(entities or {})
        self._modes = dict(modes or self._e.get("modes") or {})
        self._cfg = dict(cfg or {})
        self._mode = None

    def _write(self, intent: str) -> bool:
        option = self._modes.get(intent)
        select_e = self._e.get("mode_select")
        if not option or not select_e:
            return False
        import pump_shadow
        import shadow
        if shadow.active() or not pump_shadow.allowed({**self._cfg, "enabled": True}):
            shadow.record("Värmepump (SG Ready)", f"{select_e}={option}")
            self._mode = intent
            return True
        ok = bool(homeassistant.set_select(select_e, option))
        if ok:
            self._mode = intent
        return ok

    def set_room_temp(self, target_c: float) -> bool:
        try:
            target = float(target_c)
        except (TypeError, ValueError):
            return False
        if target <= 19.0:
            intent = "block"
        elif target < 21.0:
            intent = "normal"
        elif target < 22.5:
            intent = "extra"
        else:
            intent = "max"
        if intent not in self._modes:
            intent = "normal" if "normal" in self._modes else intent
        return self._write(intent)

    def set_operating_mode(self, mode) -> bool:
        intent = str(mode or "").strip().lower()
        if intent in ("pause", "block", "off"):
            return self._write("block")
        if intent in ("normal", "extra", "max"):
            return self._write(intent)
        return self._write("normal")

    def pause(self, minutes=None, now=None) -> bool:
        return self._write("block")

    def resume(self) -> bool:
        return self._write("normal")

    def read_sensors(self) -> dict:
        return {}

    def set_water_stop_temp(self, target_c: float) -> bool:
        return False

    def set_water_start_temp(self, target_c: float) -> bool:
        return False

    def set_heating_start_temp(self, target_c: float) -> bool:
        return False

    def read_state(self) -> dict:
        select_e = self._e.get("mode_select")
        raw = homeassistant._get_raw_state(select_e) if select_e else None
        intent = next((k for k, v in self._modes.items() if v == raw), self._mode)
        return {"mode": intent, "sg_ready_raw": raw}
