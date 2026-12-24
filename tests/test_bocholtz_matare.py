"""Bocholtz 1730fe83 (2026-12-24): skanningen hittade elmätare men
godkänn-kortet svalde den som okänt brus — discovery skickade
{driver, entities} utan name/maker/power_w, _ha_device läste fält
som inte fanns, approval_plan skippade den helt. Användaren sparade
bil+laddbox, såg "Sparat i skuggläge" och gick; mätaren aldrig vald.

Här bevisas med VERKLIG discovery-form (inte handbyggd fixtur):
1. discover_house sätter name/maker/power_w på mätare/sol/värmepump.
2. Generisk mätare utan profil/värde blir minst osäker (Spara ändå),
   aldrig skipped_unknown/osynlig.
3. Funnel-klick skriver inte över visade antal.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import funnel  # noqa: E402
import home_search as hs  # noqa: E402
from discovery import discover_house  # noqa: E402


def _e(entity, name, maker=None, dc=None, unit=None, state=None,
       device=None, device_name=None):
    return dict(e=entity, n=name, m=maker, dc=dc, u=unit, st=state,
                d=device, dn=device_name)


def test_discovery_satter_name_maker_power_w():
    found = discover_house([
        # Generisk P1-mätare (HomeWizard-typ), kW ska räknas om.
        _e("sensor.p1_power", "Power", "HomeWizard", "power", "kW",
           "0.85", "p1", "HomeWizard P1"),
        # Sol med aktuellt värde.
        _e("sensor.sol_effekt", "PV Power", "Growatt", "power", "W",
           "2400", "inv", "Growatt inverter"),
        # Värmepump med climate + effektgivare.
        _e("climate.nibe", "Nibe", "Nibe", None, None, "heat",
           "pump", "Nibe värmepump"),
        _e("sensor.nibe_effekt", "Power", "Nibe", "power", "W",
           "1200", "pump", "Nibe värmepump"),
        _e("sensor.nibe_ute", "Outdoor temp", "Nibe", "temperature",
           "°C", "3", "pump", "Nibe värmepump"),
    ])
    meter = found["power_meter"]
    assert meter["name"] == "HomeWizard P1"
    assert meter["maker"] == "HomeWizard"
    assert meter["power_w"] == 850
    assert found["solar"]["name"] == "Growatt inverter"
    assert found["solar"]["maker"] == "Growatt"
    assert found["solar"]["power_w"] == 2400
    assert found["heat_pump"]["name"]
    assert found["heat_pump"]["maker"] == "Nibe"
    assert found["heat_pump"]["power_w"] == 1200


def test_bocholtz_form_matare_aldrig_osynlig():
    """Exakt den form discovery skickade före fixen: bara
    driver+entities, inget namn/märke/värde, generisk mätare."""
    discovery = {
        "power_meter": {"driver": "power_w",
                        "entities": {"power_w": "sensor.p1_power"}},
        "solar": {"driver": None, "maker": None,
                  "pv_power_entity": "sensor.sol",
                  "generic_suggestion": {
                      "driver": "generic_number",
                      "entities": {"pv_power_w": "sensor.sol"}}},
        "heat_pump": {"device_name": "Okänd pump", "maker": None,
                      "driver": None,
                      "generic_suggestion": {
                          "driver": "generic_climate",
                          "entities": {"climate": "climate.pump"}}},
        "cars": [], "chargers": [],
    }
    result = hs.search_home(ha_devices=hs.ha_candidates(discovery))
    plan = result["approval"]
    kinds = [r["kind"] for r in
             plan["recommended"] + plan["uncertain"]]
    assert "meter" in kinds, plan
    assert "solar" in kinds and "heat_pump" in kinds
    assert plan["skipped_unknown"] == 0
    meter_row = next(r for r in plan["recommended"] + plan["uncertain"]
                     if r["kind"] == "meter")
    assert meter_row["name"] != "power_w"


def test_matare_med_varde_rekommenderas_eller_osaker():
    discovery = {
        "power_meter": {"driver": "power_w", "name": "HomeWizard P1",
                        "maker": "HomeWizard", "power_w": 850,
                        "entities": {"power_w": "sensor.p1_power"}},
        "cars": [], "chargers": [],
    }
    result = hs.search_home(ha_devices=hs.ha_candidates(discovery))
    plan = result["approval"]
    rows = plan["recommended"] + plan["uncertain"]
    assert len(rows) == 1 and rows[0]["kind"] == "meter"
    assert rows[0]["live_value"] == 850
    assert rows[0]["name"] == "HomeWizard P1"


def test_noll_watt_ar_ett_varde():
    discovery = {
        "power_meter": {"driver": "power_w", "name": "P1",
                        "maker": "HomeWizard", "power_w": 0,
                        "entities": {"power_w": "sensor.p1_power"}},
        "cars": [], "chargers": [],
    }
    device = hs.ha_candidates(discovery)[0]
    assert device["paths"][0]["live_value"] == 0
    assert device["paths"][0]["unit"] == "W"


def test_funnel_klick_skriver_inte_over_visade_antal(tmp_path,
                                                      monkeypatch):
    monkeypatch.setattr(funnel, "_path", lambda: str(tmp_path / "funnel.json"))
    funnel.record_approve_shown(5, 2, scan_at=123.0)
    funnel.record_approve_clicked(0, 1)
    appr = funnel._load()["approve"]
    assert appr["recommended"] == 5
    assert appr["uncertain"] == 2
    assert appr["approve_clicked"] == 1
