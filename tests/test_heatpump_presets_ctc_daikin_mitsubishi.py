"""Namngivna värmepumpspreset CTC/Daikin/Mitsubishi via HA-climate.

Byggda mot integrationernas publika dokumentation (HA:s Daikin AC och
MELCloud/MELCloud Home, CTC via community-integrationerna Easyconf/BMS),
inte mot riktig hårdvara: preset + unverified, skuggläge först, bara
rumsbörvärdet styrs, varmvatten rörs aldrig och inga givare gissas.
"""
from unittest.mock import patch

import pytest
import yaml

import discovery
import ew_settings
import pump_shadow
from house_config import build_heat_pump_driver
from test_solax_modbus_battery import _builder


@pytest.fixture(autouse=True)
def _settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(discovery, "_check_configured_heat_pump", lambda: None)
    yield
    ew_settings._cache.update(mtime=None, data={})


def _e(eid, name, maker, dn, model=None, dc=None, unit=None, state="heat"):
    return {"e": eid, "n": name, "a": None, "d": "dev_pump", "dn": dn, "m": maker,
            "mo": model, "dc": dc, "u": unit, "st": state}


def _temp(eid, name, maker, dn, model=None):
    return _e(eid, name, maker, dn, model, dc="temperature", unit="°C", state="5")


def test_ctc_svenska_namn_kopplas_med_preset_och_overifierat():
    ents = [
        _e("climate.ctc_varmekrets_1", "Värmekrets 1", "CTC", "CTC EcoZenith i360", "EcoZenith i360"),
        _temp("sensor.ctc_utetemperatur", "Utetemperatur", "CTC", "CTC EcoZenith i360"),
        _temp("sensor.ctc_framledningstemperatur", "Framledningstemperatur", "CTC", "CTC EcoZenith i360"),
        _temp("sensor.ctc_returtemperatur", "Returtemperatur", "CTC", "CTC EcoZenith i360"),
        _temp("sensor.ctc_varmvattentemperatur_ovre", "Varmvattentemperatur övre", "CTC", "CTC EcoZenith i360"),
        _temp("sensor.ctc_rumstemperatur", "Rumstemperatur", "CTC", "CTC EcoZenith i360"),
        _e("sensor.ctc_gradminuter", "Gradminuter", "CTC", "CTC EcoZenith i360", state="-120"),
        # Elpatronens effekt är inte kompressorns - kopplas aldrig som power_w.
        _e("sensor.ctc_elpatron_effekt", "Elpatron effekt", "CTC", "CTC EcoZenith i360",
           dc="power", unit="W", state="3000"),
    ]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert hp["preset"] == "ctc_ha" and hp["unverified"] is True
    assert hp["preset_name_sv"] == "CTC via Home Assistant"
    assert hp["preset_name_en"] == "CTC via Home Assistant"
    assert "Overifierad" in hp["note"] and "skuggläge först" in hp["note"]
    assert "Unverified" in hp["note_en"] and "shadow mode first" in hp["note_en"]
    assert hp["driver"] is None and hp["driver_known"] is False   # kryss krävs, inget tyst val
    gs = hp["generic_suggestion"]
    assert gs["driver"] == "generic_climate" and gs["preset"] == "ctc_ha" and gs["unverified"] is True
    assert gs["entities"] == {
        "climate": "climate.ctc_varmekrets_1",
        "outdoor_temp": "sensor.ctc_utetemperatur",
        "forward_temp": "sensor.ctc_framledningstemperatur",
        "return_temp": "sensor.ctc_returtemperatur",
        "water_temp": "sensor.ctc_varmvattentemperatur_ovre",
        "indoor_temp": "sensor.ctc_rumstemperatur",
        "degree_minutes": "sensor.ctc_gradminuter",
    }


def test_daikin_leaving_water_valjs_aldrig_som_rum():
    ents = [
        _e("climate.altherma_leaving_water", "Leaving water", "Daikin", "Daikin Altherma", "Altherma 3"),
        _e("climate.altherma_room_temperature", "Room temperature", "Daikin", "Daikin Altherma", "Altherma 3"),
        _e("water_heater.altherma_tank", "Tank", "Daikin", "Daikin Altherma", "Altherma 3"),
        _temp("sensor.altherma_outside_temperature", "Outside temperature", "Daikin", "Daikin Altherma"),
        _temp("sensor.altherma_inside_temperature", "Inside temperature", "Daikin", "Daikin Altherma"),
        _temp("sensor.altherma_leaving_water_temperature", "Leaving water temperature", "Daikin", "Daikin Altherma"),
        _temp("sensor.altherma_tank_water_temperature", "Tank water temperature", "Daikin", "Daikin Altherma"),
        _temp("sensor.altherma_tank_target_temperature", "Tank target temperature", "Daikin", "Daikin Altherma"),
        _e("sensor.altherma_estimated_power_consumption", "Outside compressor Estimated power consumption",
           "Daikin", "Daikin Altherma", dc="power", unit="W", state="900"),
        _e("sensor.altherma_energy_consumption", "Energy consumption", "Daikin", "Daikin Altherma",
           dc="energy", unit="kWh", state="1234"),
    ]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert hp["preset"] == "daikin_ha" and hp["unverified"] is True
    assert "leaving-water" in hp["note"] and "varmvatten styrs inte" in hp["note"]
    assert hp["generic_suggestion"]["entities"] == {
        "climate": "climate.altherma_room_temperature",
        "outdoor_temp": "sensor.altherma_outside_temperature",
        "forward_temp": "sensor.altherma_leaving_water_temperature",
        "water_temp": "sensor.altherma_tank_water_temperature",
        "indoor_temp": "sensor.altherma_inside_temperature",
        "power_w": "sensor.altherma_estimated_power_consumption",
    }


def test_daikin_bara_leaving_water_ger_ingen_styrning():
    ents = [
        _e("climate.altherma_leaving_water", "Leaving water", "Daikin", "Daikin Altherma", "Altherma 3"),
        _temp("sensor.altherma_outside_temperature", "Outside temperature", "Daikin", "Daikin Altherma"),
    ]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert hp["preset"] == "daikin_ha"
    assert "generic_suggestion" not in hp
    assert "Ingen climate-entitet" in hp["note"] and "No climate entity" in hp["note_en"]
    assert hp["entities"] == {"outdoor_temp": "sensor.altherma_outside_temperature"}


def test_mitsubishi_melcloud_zon1_systemgivare_och_room_lage():
    ents = [
        _e("climate.ecodan_zone_2", "Zone 2", "Mitsubishi Electric", "Ecodan", "Ecodan"),
        _e("climate.ecodan_zone_1", "Zone 1", "Mitsubishi Electric", "Ecodan", "Ecodan"),
        _e("water_heater.ecodan_hot_water", "Hot water", "Mitsubishi Electric", "Ecodan", "Ecodan"),
        _temp("sensor.ecodan_outside_temperature", "Outside temperature", "Mitsubishi Electric", "Ecodan"),
        _temp("sensor.ecodan_system_flow_temperature", "System flow temperature", "Mitsubishi Electric", "Ecodan"),
        _temp("sensor.ecodan_zone_flow_temperature", "Zone flow temperature", "Mitsubishi Electric", "Ecodan"),
        _temp("sensor.ecodan_system_return_temperature", "System return temperature", "Mitsubishi Electric", "Ecodan"),
        _temp("sensor.ecodan_boiler_flow_temperature", "Boiler flow temperature", "Mitsubishi Electric", "Ecodan"),
        _temp("sensor.ecodan_tank_water_temperature", "Tank water temperature", "Mitsubishi Electric", "Ecodan"),
        _temp("sensor.ecodan_room_temperature", "Room temperature", "Mitsubishi Electric", "Ecodan"),
        _e("sensor.ecodan_daily_heating_energy_consumed", "Daily heating energy consumed",
           "Mitsubishi Electric", "Ecodan", dc="energy", unit="kWh", state="12"),
    ]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert hp["preset"] == "mitsubishi_ha" and hp["unverified"] is True
    assert "Room-läge" in hp["note"] and "Room mode" in hp["note_en"]
    assert hp["generic_suggestion"]["entities"] == {
        "climate": "climate.ecodan_zone_1",
        "outdoor_temp": "sensor.ecodan_outside_temperature",
        "forward_temp": "sensor.ecodan_system_flow_temperature",
        "return_temp": "sensor.ecodan_system_return_temperature",
        "water_temp": "sensor.ecodan_tank_water_temperature",
        "indoor_temp": "sensor.ecodan_room_temperature",
    }


@pytest.mark.parametrize("maker,dn,preset", [
    ("CTC", "EcoZenith i255", "ctc_ha"),
    (None, "Daikin Altherma", "daikin_ha"),
    (None, "MELCloud Ecodan", "mitsubishi_ha"),
])
def test_produktnamn_racker_som_igenkanning(maker, dn, preset):
    ents = [_e("climate.pump", "Pump", maker, dn),
            _temp("sensor.pump_outside_temperature", "Outside temperature", maker, dn)]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert hp["preset"] == preset and hp["unverified"] is True


def test_okant_marke_far_ingen_preset():
    # Mitsubishi Heavy har egen preset, aldrig MELCloud-presetens löften.
    heavy = [_e("climate.pump", "Pump", "Mitsubishi Heavy Industries", "Mitsubishi Heavy SRK"),
             _temp("sensor.pump_outside_temperature", "Outside temperature",
                   "Mitsubishi Heavy Industries", "Mitsubishi Heavy SRK")]
    assert discovery.discover_house(heavy)["heat_pump"]["preset"] == "mitsubishi_heavy_ha"
    # Vaillant fick namngiven preset 2026-12-20 (alla märken styrbara i skuggläge).
    ents = [_e("climate.pump", "Pump", "Vaillant", "Vaillant aroTHERM"),
            _temp("sensor.pump_outside_temperature", "Outside temperature", "Vaillant", "Vaillant aroTHERM")]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert hp["preset"] == "vaillant_ha" and hp["unverified"] is True
    # Helt okänt märke: generisk climate utan presetlöften.
    ents = [_e("climate.pump", "Heat Pump", "Okänd", "Okänd heat pump"),
            _temp("sensor.pump_outside_temperature", "Outside temperature", "Okänd", "Okänd heat pump")]
    hp = discovery.discover_house(ents)["heat_pump"]
    assert "preset" not in hp and "unverified" not in hp
    assert hp["generic_suggestion"] == {"driver": "generic_climate",
                                        "entities": {"climate": "climate.pump"}}


@pytest.mark.parametrize("preset", ["ctc_ha", "daikin_ha", "mitsubishi_ha"])
def test_preset_overlever_yaml_och_skugggrinden_galler(preset):
    chosen = {"driver": "generic_climate", "preset": preset, "unverified": True,
              "entities": {"climate": "climate.pump", "outdoor_temp": "sensor.pump_outside"}}
    cfg = yaml.safe_load(_builder()({"heat_pump": chosen}))
    hp = cfg["heat_pump"]
    assert hp["preset"] == preset and hp["unverified"] is True
    assert pump_shadow.applies(hp) and not pump_shadow.allowed(hp)

    driver = build_heat_pump_driver(cfg)
    with patch("drivers.heatpump_generic.homeassistant") as ha, \
            patch("shadow.record") as record:
        ha.set_climate_temperature.return_value = True
        # Skuggläge: journalförs, skickas inte.
        assert driver.set_room_temp(21.0) is True
        ha.set_climate_temperature.assert_not_called()
        record.assert_called_once()
        # Efter uttrycklig bekräftelse skickas börvärdet.
        pump_shadow.confirm(exclusive=True, heat_pump_cfg=hp)
        assert driver.set_room_temp(21.0) is True
        ha.set_climate_temperature.assert_called_once_with("climate.pump", 21.0)


def test_generisk_climate_utan_preset_grindas_inte():
    cfg = {"heat_pump": {"enabled": True, "driver": "generic_climate",
                         "entities": {"climate": "climate.pump"}}}
    driver = build_heat_pump_driver(cfg)
    with patch("drivers.heatpump_generic.homeassistant") as ha:
        ha.set_climate_temperature.return_value = True
        assert driver.set_room_temp(21.0) is True
        ha.set_climate_temperature.assert_called_once_with("climate.pump", 21.0)
