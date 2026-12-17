"""#715: Balboa Worldwide App publicerar badet till Home Assistant via MQTT.

Enheten är BWA Link (tillverkare Balboa Water Group). Temperaturen är en
water_heater, temperaturområdet en select med high/low, och skalan kan vara
Fahrenheit. Den officiella climate-integrationen ska fortsätta som förut.
"""
import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import discovery  # noqa: E402
import house_config  # noqa: E402
import spa_entities  # noqa: E402
from drivers.spa_balboa import BalboaSpaDriver  # noqa: E402


def _ent(e, n, d="dev_bwa", m="Balboa Water Group", dn="BWA Link", st="electric"):
    return {"e": e, "n": n, "a": None, "d": d, "dn": dn, "m": m, "mo": "BP6013",
            "dc": None, "u": None, "st": st}


BWA = [
    _ent("water_heater.bwa_spa", "Hot Tub"),
    _ent("select.bwa_spa_temperature_range", "Temperature Range", st="high"),
    _ent("select.bwa_spa_temperature_scale", "Temperature Scale", st="celsius"),
    _ent("switch.bwa_spa_pump1", "Pump", st="off"),
    _ent("number.bwa_spa_pump2", "Pump 2", st="0"),
    _ent("light.bwa_spa_light1", "Lights", st="off"),
    _ent("binary_sensor.bwa_filter_cycle1_running", "Filter Cycle 1 Running", st="off"),
    _ent("switch.bwa_spa_hold", "Hold", st="off"),
    _ent("climate.annat_hus_heater", "Värmepump", d="dev_hp", m="Nibe", dn="Nibe F1245", st="heat"),
]


def test_bwa_upptacks_som_balboa_och_kopplar_syskon_pa_samma_enhet():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        spa = discovery.discover_house(BWA)["spa"]
    assert spa["driver"] == "balboa" and spa["driver_known"] is True
    assert spa["current_temp_entity"] == "water_heater.bwa_spa"
    assert spa["entities"]["water_heater"] == "water_heater.bwa_spa"
    assert spa["entities"]["range_select"] == "select.bwa_spa_temperature_range"
    assert spa["entities"]["temp_scale"] == "select.bwa_spa_temperature_scale"
    assert spa["entities"]["pump1"] == "switch.bwa_spa_pump1"
    assert spa["entities"]["pump2"] == "number.bwa_spa_pump2"
    assert spa["entities"]["light"] == "light.bwa_spa_light1"
    assert spa["entities"]["filter_switch"] == "binary_sensor.bwa_filter_cycle1_running"
    assert "hold" not in spa["entities"]
    assert all("nibe" not in str(v) and "annat" not in str(v) for v in spa["entities"].values())


def test_bwa_utan_enhetsid_blandar_inte_in_ett_annat_bad():
    names = {e["e"]: e["n"] for e in BWA}
    done = spa_entities.complete_bwa({"water_heater": "water_heater.bwa_spa"}, names)
    assert done.get("range_select") == "select.bwa_spa_temperature_range"
    assert "climate.annat_hus_heater" not in done.values()


def test_anvandarens_val_skrivs_inte_over():
    mine = {"water_heater": "water_heater.bwa_spa", "range_select": "select.min_egen",
            "pump1": "switch.min_pump"}
    done = spa_entities.complete_bwa(mine, {e["e"]: e["n"] for e in BWA})
    assert done["range_select"] == "select.min_egen" and done["pump1"] == "switch.min_pump"


def test_officiell_climate_ar_kvar_balboa():
    official = [_ent("climate.balboa_spa", "Balboa Spa", m="Balboa", dn="Balboa Spa", st="heat")]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        spa = discovery.discover_house(official)["spa"]
    assert spa["driver"] == "balboa"
    assert spa["entities"] == {"climate": "climate.balboa_spa"}
    assert "note" not in spa


def _yaml(sel):
    cwd = os.getcwd()
    os.chdir(ROOT / "webdashboard")
    try:
        mod = sys.modules.get("webdashboard_app_715")
        if mod is None:
            spec = importlib.util.spec_from_file_location("webdashboard_app_715", ROOT / "webdashboard" / "app.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules["webdashboard_app_715"] = mod
            spec.loader.exec_module(mod)
        return yaml.safe_load(mod._build_house_config_yaml(sel))
    finally:
        os.chdir(cwd)


def test_yaml_skriver_water_heater_inte_climate():
    with patch("discovery._check_configured_heat_pump", return_value=None):
        spa = discovery.discover_house(BWA)["spa"]
    cfg = _yaml({"spa": spa})
    ents = cfg["spa"]["entities"]
    assert cfg["spa"]["driver"] == "balboa"
    assert ents["water_heater"] == "water_heater.bwa_spa"
    assert "climate" not in ents
    assert ents["range_select"] == "select.bwa_spa_temperature_range"
    assert isinstance(house_config.build_spa_driver(cfg), BalboaSpaDriver)


def test_water_heater_satter_temperatur_och_laser_electric_som_varme():
    with patch("drivers.spa_balboa.homeassistant") as ha:
        ha._get_numeric_attribute.side_effect = [37.0, 38.0]
        ha._get_raw_state.side_effect = ["electric", "high"]
        ha.get_attribute.return_value = None
        state = BalboaSpaDriver({
            "water_heater": "water_heater.bwa_spa",
            "range_select": "select.bwa_spa_temperature_range",
        }).read_state()
        assert state["current_temp"] == 37.0 and state["target_temp"] == 38.0
        assert state["heater_state"] == "heating"
        ha.get_attribute.return_value = ["high", "low"]
        BalboaSpaDriver({
            "water_heater": "water_heater.bwa_spa",
            "range_select": "select.bwa_spa_temperature_range",
        }).set_target_temp(36.5)
        BalboaSpaDriver({
            "range_select": "select.bwa_spa_temperature_range",
        }).set_economy(True)
    ha.call_service.assert_called_once_with(
        "water_heater", "set_temperature",
        {"entity_id": "water_heater.bwa_spa", "temperature": 36.5})
    ha.set_select.assert_called_once_with("select.bwa_spa_temperature_range", "low")
    ha.set_climate_temperature.assert_not_called()


def test_fahrenheit_raknas_om_till_celsius():
    with patch("drivers.spa_balboa.homeassistant") as ha:
        ha._get_raw_state.return_value = "fahrenheit"
        ha._get_numeric_attribute.side_effect = [98.6, 104.0]
        state = BalboaSpaDriver({
            "water_heater": "water_heater.bwa_spa",
            "temp_scale": "select.bwa_spa_temperature_scale",
        }).read_state()
        assert state["current_temp"] == 37.0 and state["target_temp"] == 40.0
        BalboaSpaDriver({
            "water_heater": "water_heater.bwa_spa",
            "temp_scale": "select.bwa_spa_temperature_scale",
        }).set_target_temp(38.0)
    ha.call_service.assert_called_once_with(
        "water_heater", "set_temperature",
        {"entity_id": "water_heater.bwa_spa", "temperature": 100.4})


def test_gammal_climate_nyckel_med_water_heater_id_skriver_ratt_tjanst():
    with patch("drivers.spa_balboa.homeassistant") as ha:
        ha.get_attribute.return_value = None
        BalboaSpaDriver({"climate": "water_heater.bwa_spa"}).set_target_temp(37.0)
    ha.call_service.assert_called_once_with(
        "water_heater", "set_temperature",
        {"entity_id": "water_heater.bwa_spa", "temperature": 37.0})
