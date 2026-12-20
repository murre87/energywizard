"""GenericSpaDriver (core): spabad som når HA som climate/water_heater.

Täcker märken utan egen drivrutin (Jacuzzi/Sundance SmartTub, Arctic
Spas, Lay-Z-Spa/Bestway, MSpa, Intex m.fl.) så länge integrationen
exponerar en climate-/water_heater-entitet med måltemperatur. Eco
mappas bara när entiteten själv erbjuder det (climate preset_mode
"eco" eller en uttryckligt konfigurerad range_select med low/high) —
aldrig gissat. Overifierad: skuggläge först, som alla nya profiler.
Bor i core, inte i vendored drivers/ (samma mönster som manual_car).
"""
import homeassistant
from drivers.spa import SpaDriver
from drivers.spa_balboa import _fahrenheit, _from_native, _range_option, _set_temperature, _temp_entity, _to_native


class GenericSpaDriver(SpaDriver):
    def __init__(self, entities: dict | None = None):
        self._e = dict(entities or {})
        if not self._e.get("climate") and not self._e.get("water_heater"):
            fallback = self._e.get("current_temp") or self._e.get("target_temp")
            if fallback and str(fallback).startswith("water_heater."):
                self._e["water_heater"] = fallback
            elif fallback:
                self._e["climate"] = fallback

    def read_state(self) -> dict:
        entity = _temp_entity(self._e)
        fahrenheit = _fahrenheit(homeassistant, entity, self._e.get("temp_scale"))
        current = homeassistant._get_numeric_attribute(entity, "current_temperature") if entity else None
        target = homeassistant._get_numeric_attribute(entity, "temperature") if entity else None
        range_e = self._e.get("range_select")
        range_raw = homeassistant._get_raw_state(range_e) if range_e else None
        preset = homeassistant.get_attribute(entity, "preset_mode") if entity else None
        if range_raw:
            economy = 1.0 if str(range_raw).lower() == "low" else 0.0
        elif isinstance(preset, str) and preset:
            economy = 1.0 if preset.lower() == "eco" else 0.0
        else:
            economy = None
        action = homeassistant.get_attribute(entity, "hvac_action") if entity else None
        return {
            "current_temp": _from_native(current, fahrenheit),
            "target_temp": _from_native(target, fahrenheit),
            "heater_state": action if isinstance(action, str) and action else None,
            "economy_mode": economy,
        }

    def set_target_temp(self, temp_c: float) -> None:
        entity = _temp_entity(self._e)
        if not entity or temp_c is None:
            return
        fahrenheit = _fahrenheit(homeassistant, entity, self._e.get("temp_scale"))
        lo_raw = homeassistant.get_attribute(entity, "min_temp")
        hi_raw = homeassistant.get_attribute(entity, "max_temp")
        lo = _from_native(float(lo_raw), fahrenheit) if isinstance(lo_raw, (int, float)) else 5.0
        hi = _from_native(float(hi_raw), fahrenheit) if isinstance(hi_raw, (int, float)) else 40.0
        if temp_c < lo:
            self.set_economy(True)
            return
        _set_temperature(entity, _to_native(min(float(temp_c), hi), fahrenheit))

    def set_economy(self, enable: bool) -> None:
        range_e = self._e.get("range_select")
        if range_e:
            homeassistant.set_select(range_e, _range_option(homeassistant, range_e, enable))
            return
        entity = self._e.get("climate")
        if entity:
            modes = homeassistant.get_attribute(entity, "preset_modes")
            if isinstance(modes, (list, tuple)):
                want = "eco" if enable else "none"
                hit = next((m for m in modes if isinstance(m, str) and m.lower() == want), None)
                if hit:
                    homeassistant.call_service(
                        "climate", "set_preset_mode",
                        {"entity_id": entity, "preset_mode": hit})

    def read_power_w(self) -> float | None:
        power_e = self._e.get("power")
        return homeassistant._get_numeric_state(power_e) if power_e else None

    def read_activities(self) -> dict:
        return {}

    def set_plug_power(self, on: bool) -> bool:
        plug_e = self._e.get("plug")
        if not plug_e:
            return False
        return homeassistant.set_switch(plug_e, on)
