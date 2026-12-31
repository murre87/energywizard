"""#1396: NIBE S1255 via Nibe Heat Pump och Zaptec Go.

Rapporten: UTE visar streck trots att BT1 är 3,7 °C i Home Assistant,
climate och water_heater kopplas inte (bara platshållare, pumpen blir
läsbar), och Zaptec-förslaget valde min_laddstrom i stället för max.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

from discovery import _nibe_bt_entities, _zaptec_charger_entities, discover_house
from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver
import homeassistant
from unittest.mock import patch


def _nibe(eid, name, dc=None, unit=None, state="1"):
    return {"e": eid, "n": name, "a": "Källare", "d": "dev_s1255",
            "dn": "NIBE S1255", "m": "NIBE", "mo": "S1255",
            "dc": dc, "u": unit, "st": state}


def _zap(eid, name, unit=None, dc=None, state="1"):
    return {"e": eid, "n": name, "a": "Garage", "d": "dev_zaptec",
            "dn": "Zaptec Go", "m": "Zaptec", "mo": "Go",
            "dc": dc, "u": unit, "st": state}


S1255_DEFAULTS = [
    _nibe("sensor.nibe_s1255_current_outdoor_temperature_bt1_30002",
          "Current outdoor temperature (BT1)", "temperature", "°C", "3.7"),
    _nibe("climate.nibe_s1255_climate_system_s1", "Climate System S1", state="auto"),
    _nibe("climate.nibe_s1255_climate_system_s2", "Climate System S2", state="auto"),
    _nibe("climate.nibe_s1255_climate_system_s3", "Climate System S3", state="auto"),
    _nibe("climate.nibe_s1255_climate_system_s4", "Climate System S4", state="auto"),
    _nibe("water_heater.nibe_s1255_hot_water", "Hot Water", state="eco"),
]


S1255_WITH_AVERAGE = [
    _nibe("sensor.nibe_s1255_average_temperature_bt1_30038",
          "Average temperature (BT1)", "temperature", "°C", "unavailable"),
    *S1255_DEFAULTS,
    _nibe("sensor.nibe_s1255_supply_line_bt2_30006",
          "Supply line (BT2)", "temperature", "°C", "32"),
]


ZAPTEC_SV = [
    _zap("sensor.zaptec_go_charger_operation_mode", "Laddstatus", state="connected_charging"),
    _zap("switch.zaptec_go_charger_operation_mode", "Laddar", state="on"),
    _zap("number.zaptec_go_charger_min_current", "Min laddström", "A", state="6"),
    _zap("number.zaptec_go_charger_max_current", "Max laddström", "A", state="16"),
    _zap("sensor.zaptec_go_total_charge_power", "Laddeffekt", "W", "power", "0"),
]


def test_s1255_bt1_blir_utetemperatur_aven_nar_medel_bt1_kommer_forst():
    got = _nibe_bt_entities(S1255_WITH_AVERAGE)
    assert got["outdoor_temp"] == "sensor.nibe_s1255_current_outdoor_temperature_bt1_30002"
    assert got["forward_temp"] == "sensor.nibe_s1255_supply_line_bt2_30006"


def test_s1255_climate_s1_och_water_heater_kopplas():
    hp = discover_house(S1255_DEFAULTS)["heat_pump"]
    assert hp["driver"] == "ha_entities"
    ents = hp["entities"]
    assert ents["outdoor_temp"] == "sensor.nibe_s1255_current_outdoor_temperature_bt1_30002"
    assert ents["room_target"] == "climate.nibe_s1255_climate_system_s1"
    assert ents["water_heater"] == "water_heater.nibe_s1255_hot_water"
    assert "bara läsas" not in (hp.get("note") or "")


def test_s1255_bara_bt1_och_climate_laser_ute_inte_streck():
    hp = discover_house(S1255_DEFAULTS)["heat_pump"]
    drv = HaEntitiesHeatPumpDriver(hp["entities"])
    with patch.object(homeassistant, "_get_numeric_state",
                      side_effect=lambda e: 3.7 if e.endswith("bt1_30002") else None), \
            patch.object(homeassistant, "_get_numeric_attribute", return_value=None), \
            patch.object(homeassistant, "_get_raw_state", return_value=None), \
            patch.object(homeassistant, "_states_cache", {}):
        assert drv.read_sensors()["outdoor_temp"] == 3.7


def test_nibe_water_heater_utan_maltemperatur_skrivs_inte():
    drv = HaEntitiesHeatPumpDriver({"water_heater": "water_heater.nibe_s1255_hot_water"})
    cache = {"water_heater.nibe_s1255_hot_water":
             {"attributes": {"supported_features": 2, "min_temp": 5, "max_temp": 35}}}
    with patch("shadow.active", return_value=False), \
            patch.object(homeassistant, "_states_cache", cache), \
            patch.object(homeassistant, "call_service") as cs:
        assert drv.set_water_stop_temp(52.0) is False
    cs.assert_not_called()


def test_zaptec_svenska_namn_valjer_max_inte_min():
    assert _zaptec_charger_entities(ZAPTEC_SV)["current_limit"] == \
        "number.zaptec_go_charger_max_current"
    charger = discover_house(ZAPTEC_SV)["chargers"][0]
    assert charger["generic_suggestion"]["entities"]["current_limit"] == \
        "number.zaptec_go_charger_max_current"
    assert charger["generic_suggestion"]["entities"]["switch"] == \
        "switch.zaptec_go_charger_operation_mode"
    assert "min_current" not in charger["generic_suggestion"]["entities"]["current_limit"]


def test_guidens_varmelista_har_climate_och_water_heater():
    js = open(os.path.join(os.path.dirname(__file__), "..", "webdashboard",
                           "static", "app.js"), encoding="utf-8").read()
    assert '["room_target", "Rumsbörvärde (climate eller number)", "setpoint"]' in js
    assert '["water_heater", "Varmvatten (water_heater, valfri)", "water_heater"]' in js
