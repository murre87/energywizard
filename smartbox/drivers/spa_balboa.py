"""BalboaSpaDriver: för HA:s officiella `balboa`-integration (home-assistant.io/
integrations/balboa/) - till skillnad från Gecko använder den uteslutande STANDARD
HA-domäner (climate/select/switch/fan), inte en egen rå protokolltolkning. Byggd mot
integrationens EGEN dokumenterade entitetsform (climate för temp, select för låg/hög
temperaturområde, switch för filtercykel, fan för pumpar/jets) - inte reverse-
engineerad eller gissad.

VIKTIGT, ärligt: aldrig verifierad mot ett riktigt Balboa-system (ingen betatestare
har ett) - bara mockade tester mot integrationens dokumenterade entitetsformer. Samma
osäkerhet som den generiska värmepump-/laddar-/batteridrivrutinen, inte en anledning
att inte bygga den, men en anledning att vara tydlig om det.

set_economy() mappar till Balboa:s låg/hög-temperaturområde-select (närmaste analog
till "economy" i den officiella integrationen) - en rimlig tolkning av dokumentationens
egen terminologi, inte en gissning på rått protokollnivå som Gecko-misstagen var.

#715: Balboa Worldwide App (BWA) publicerar samma bad via MQTT till Home Assistant som
en water_heater (läge electric när elementet är på) och en select med high/low.
Temperaturen räknas i °C mot motorn. Fahrenheit skrivs bara om skalan eller enheten
säger det rakt ut."""
from drivers.host import homeassistant
from drivers.spa import SpaDriver


def _temp_entity(entities: dict) -> str | None:
    climate = entities.get("climate")
    if climate:
        return climate
    wh = entities.get("water_heater")
    if wh:
        return wh
    return entities.get("current_temp") or entities.get("target_temp")


def _fahrenheit(ha, entity, scale_entity) -> bool:
    """Sant bara när HA säger Fahrenheit. Saknas skalan antas °C (officiella integrationen)."""
    if scale_entity:
        raw = ha._get_raw_state(scale_entity)
        if isinstance(raw, str):
            low = raw.strip().lower()
            if low.startswith("f"):
                return True
            if low.startswith("c"):
                return False
    if not entity:
        return False
    for attr in ("temperature_unit", "unit_of_measurement"):
        unit = ha.get_attribute(entity, attr)
        if isinstance(unit, str) and "f" in unit.lower() and "c" not in unit.lower():
            return True
    return False


def _from_native(value, fahrenheit: bool):
    if value is None:
        return None
    number = float(value)
    if fahrenheit:
        return round((number - 32.0) * 5.0 / 9.0, 2)
    return number


def _to_native(temp_c: float, fahrenheit: bool) -> float:
    if fahrenheit:
        return round(float(temp_c) * 9.0 / 5.0 + 32.0, 1)
    return float(temp_c)


def _heater_state(ha, entity):
    if not entity:
        return None
    # BWA:s water_heater-läge är "electric" när heating är true, "off" annars
    # (bryggan mappar booleanen så, inte ett driftläge man väljer).
    if str(entity).startswith("water_heater."):
        raw = ha._get_raw_state(entity)
        if not isinstance(raw, str) or not raw:
            return None
        low = raw.strip().lower()
        if low == "electric":
            return "heating"
        return raw
    action = ha.get_attribute(entity, "hvac_action")
    return action if isinstance(action, str) and action else ha._get_raw_state(entity)


def _range_option(ha, entity, enable: bool) -> str:
    """Officiella integrationen har Low/High. BWA har high/low. Välj det alternativet som finns."""
    want = "low" if enable else "high"
    options = ha.get_attribute(entity, "options") if entity else None
    if isinstance(options, (list, tuple)):
        for opt in options:
            if isinstance(opt, str) and opt.strip().casefold() == want:
                return opt
    return "Low" if enable else "High"


def _set_temperature(entity: str, native: float) -> None:
    if str(entity).startswith("water_heater."):
        homeassistant.call_service("water_heater", "set_temperature",
                                   {"entity_id": entity, "temperature": native})
    else:
        homeassistant.set_climate_temperature(entity, native)


class BalboaSpaDriver(SpaDriver):
    def __init__(self, entities: dict | None = None):
        self._e = dict(entities or {})
        # Installationen skriver current_temp/target_temp (odlan 2026-12-16:
        # spasidan visade "-" trots climate.bp6013g1 10,0/10,0 i HA).
        # En water_heater (BWA) får inte hamna i climate-nyckeln: den tjänsten är en annan.
        if not self._e.get("climate") and not self._e.get("water_heater"):
            fallback = self._e.get("current_temp") or self._e.get("target_temp")
            if fallback and not str(fallback).startswith("water_heater."):
                self._e["climate"] = fallback
            elif fallback:
                self._e["water_heater"] = fallback

    def read_state(self) -> dict:
        entity = _temp_entity(self._e)
        fahrenheit = _fahrenheit(homeassistant, entity, self._e.get("temp_scale"))
        current = homeassistant._get_numeric_attribute(entity, "current_temperature") if entity else None
        target = homeassistant._get_numeric_attribute(entity, "temperature") if entity else None
        range_e = self._e.get("range_select")
        return {
            "current_temp": _from_native(current, fahrenheit),
            "target_temp": _from_native(target, fahrenheit),
            "heater_state": _heater_state(homeassistant, entity),
            "economy_mode": homeassistant._get_raw_state(range_e) if range_e else None,
        }

    def set_target_temp(self, temp_c: float) -> None:
        entity = _temp_entity(self._e)
        if entity:
            native = _to_native(temp_c, _fahrenheit(homeassistant, entity, self._e.get("temp_scale")))
            _set_temperature(entity, native)

    def set_economy(self, enable: bool) -> None:
        range_e = self._e.get("range_select")
        if range_e:
            homeassistant.set_select(range_e, _range_option(homeassistant, range_e, enable))

    def read_power_w(self) -> float | None:
        power_e = self._e.get("power")
        return homeassistant._get_numeric_state(power_e) if power_e else None

    def read_activities(self) -> dict:
        out = {}
        for key in ("filter_switch", "pump1", "pump2", "light"):
            entity = self._e.get(key)
            if entity:
                out[key] = homeassistant._get_raw_state(entity)
        return out

    def set_plug_power(self, on: bool) -> bool:
        plug_e = self._e.get("plug")
        if not plug_e:
            return False
        return homeassistant.set_switch(plug_e, on)
