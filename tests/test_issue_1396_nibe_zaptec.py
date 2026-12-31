"""#1396: NIBE S1255 via Nibe Heat Pump och Zaptec Go på svenska.

nibe_heatpump har climate och water_heater på som standard, medan
givarna är avstängda. BT1 som användaren slagit på ska bli Ute, aktuell
BT1 ska vinna över medelvärdet, climate S1 och water_heater ska kopplas
även när S2 finns. Zaptec-integrationen på svenska heter Laddstatus /
Laddar / Max laddström - första förslaget får inte ta Min laddström.
"""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

from discovery import _nibe_bt_entities, _zaptec_charger_entities, discover_house  # noqa: E402


def _nibe(e, n, **kw):
    return {"e": e, "n": n, "a": None, "d": "dev_s1255", "dn": "S1255",
            "m": "NIBE", "mo": "S1255", "dc": kw.get("dc"), "u": kw.get("u"),
            "st": kw.get("st", "0")}


S1255 = [
    _nibe("sensor.average_temperature_bt1_30038", "Average temperature (BT1)",
          dc="temperature", u="°C", st="unavailable"),
    _nibe("sensor.current_outdoor_temperature_bt1_30002",
          "Current outdoor temperature (BT1)", dc="temperature", u="°C", st="3.7"),
    _nibe("sensor.supply_line_ep23_bt2_30003", "Supply line (EP23-BT2)",
          dc="temperature", u="°C", st="unavailable"),
    _nibe("sensor.supply_line_bt2_30006", "Supply line (BT2)",
          dc="temperature", u="°C", st="32.1"),
    _nibe("sensor.return_line_bt3_30008", "Return line (BT3)",
          dc="temperature", u="°C", st="28.0"),
    _nibe("climate.climate_system_s1", "Climate System S1", st="heat"),
    _nibe("climate.climate_system_s2", "Climate System S2", st="unavailable"),
    _nibe("water_heater.hot_water", "Hot Water", st="heat_pump"),
    _nibe("number.start_temperature_hw_normal_temperature_40060",
          "Start temperature HW normal temperature", u="°C", st="47"),
    _nibe("number.stop_temperature_hw_normal_temperature_40064",
          "Stop temperature HW normal temperature", u="°C", st="53"),
]


def test_s1255_tar_aktuell_bt1_inte_medel_eller_otillganglig():
    got = _nibe_bt_entities(S1255, require_temps=False)
    assert got["outdoor_temp"] == "sensor.current_outdoor_temperature_bt1_30002"
    assert got["forward_temp"] == "sensor.supply_line_bt2_30006"
    assert got["return_temp"] == "sensor.return_line_bt3_30008"


def test_s1255_kopplar_climate_s1_och_water_heater():
    got = _nibe_bt_entities(S1255, require_temps=False)
    assert got["room_target"] == "climate.climate_system_s1"
    assert got["water_heater"] == "water_heater.hot_water"
    assert got["water_start"] == "number.start_temperature_hw_normal_temperature_40060"
    assert got["water_stop"] == "number.stop_temperature_hw_normal_temperature_40064"


def test_s1255_bara_bt1_climate_och_water_heater_blir_ha_entities():
    """Typiskt nibe_heatpump-läge: givarna utom BT1 är av, climate och
    water_heater är på. Pumpen ska inte bli generic_climate med platshållare."""
    ents = [
        _nibe("sensor.current_outdoor_temperature_bt1_30002",
              "Current outdoor temperature (BT1)", dc="temperature", u="°C", st="3.7"),
        _nibe("climate.climate_system_s1", "Climate System S1", st="heat"),
        _nibe("water_heater.hot_water", "Hot Water", st="heat_pump"),
    ]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        hp = discover_house(ents)["heat_pump"]
    assert hp["driver"] == "ha_entities"
    assert hp["entities"]["outdoor_temp"] == "sensor.current_outdoor_temperature_bt1_30002"
    assert hp["entities"]["room_target"] == "climate.climate_system_s1"
    assert hp["entities"]["water_heater"] == "water_heater.hot_water"
    assert "generic_suggestion" not in hp


def _zaptec(e, n, **kw):
    return {"e": e, "n": n, "a": "Garage", "d": "dev_zaptec_go", "dn": "Zaptec Go",
            "m": "Zaptec", "mo": "Go", "dc": kw.get("dc"), "u": kw.get("u"),
            "st": kw.get("st", "0")}


ZAPTEC_SV = [
    _zaptec("sensor.zaptec_go_laddstatus", "Laddstatus", st="connected_charging"),
    _zaptec("switch.zaptec_go_laddar", "Laddar", st="on"),
    _zaptec("number.zaptec_go_min_laddstrom", "Min laddström", u="A", st="6"),
    _zaptec("number.zaptec_go_max_laddstrom", "Max laddström", u="A", st="16"),
    _zaptec("sensor.zaptec_go_laddeffekt", "Laddeffekt", dc="power", u="W", st="0"),
]


def test_zaptec_svenska_tar_max_laddstrom_inte_min():
    assert _zaptec_charger_entities(ZAPTEC_SV) == {
        "status": "sensor.zaptec_go_laddstatus",
        "switch": "switch.zaptec_go_laddar",
        "current_limit": "number.zaptec_go_max_laddstrom",
        "power": "sensor.zaptec_go_laddeffekt",
    }
    with patch("discovery._check_configured_heat_pump", return_value=None):
        charger = discover_house(ZAPTEC_SV)["chargers"][0]
    assert charger["generic_suggestion"]["entities"]["current_limit"] == \
        "number.zaptec_go_max_laddstrom"
    assert "min_laddstrom" not in charger["generic_suggestion"]["entities"].values()


def test_zaptec_engelska_entity_id_med_svenska_namn_tar_max():
    ents = [
        _zaptec("sensor.zaptec_go_charger_operation_mode", "Laddstatus",
                st="connected_charging"),
        _zaptec("switch.zaptec_go_charger_operation_mode", "Laddar", st="on"),
        _zaptec("number.zaptec_go_charger_min_current", "Min laddström", u="A", st="6"),
        _zaptec("number.zaptec_go_charger_max_current", "Max laddström", u="A", st="16"),
        _zaptec("sensor.zaptec_go_total_charge_power", "Laddeffekt",
                dc="power", u="W", st="0"),
    ]
    assert _zaptec_charger_entities(ents)["current_limit"] == \
        "number.zaptec_go_charger_max_current"
