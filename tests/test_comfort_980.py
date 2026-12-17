"""#980: Ändra gränser sätter lägsta inne, lägsta varmvatten och bilens klockslag
utan värmepump. Priset får inte gå under varmvattnets golv. Avstängt varmvatten
(10 °C) lämnas. Utan sparad tid är fallback 07:00."""
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import verification as v  # noqa: E402
from gpm import GlobalPriorityManager  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 10, 30, 12, 0)
# Låset läses ur Postgres. Utan databas väntar konstruktorn ut anslutningen.
GlobalPriorityManager._restore_compressor_lock = lambda self: None


def test_parse_comfort_utan_pump():
    parsed, err = v.parse_comfort({
        "indoor_min": 18, "indoor_max": 22.5, "water_min": 45, "car_time": "06:30"})
    assert err is None
    assert parsed == {"indoor_min": 18.0, "indoor_max": 22.5, "water_min": 45.0, "car_time": "06:30"}


def test_parse_comfort_avvisar_orimligt():
    assert v.parse_comfort({"indoor_min": 22, "indoor_max": 21, "water_min": 45, "car_time": "07:00"})[0] is None
    assert "lägre" in v.parse_comfort({
        "indoor_min": 22, "indoor_max": 21, "water_min": 45, "car_time": "07:00"})[1]
    assert v.parse_comfort({
        "indoor_min": 19, "indoor_max": 22.5, "water_min": 30, "car_time": "07:00"})[0] is None
    assert v.parse_comfort({
        "indoor_min": 19, "indoor_max": 22.5, "water_min": 45, "car_time": "7:30"})[0] is None
    assert v.car_ready_time(None) == "07:00"
    assert v.car_ready_time("06:15") == "06:15"


def test_kortet_visar_sparade_granser_utan_varmepump():
    items = {i["id"]: i for i in v.build_items(
        {}, {}, facts={"comfort_indoor_min": 18, "comfort_water_min": 45, "comfort_car_time": "06:30"})}
    desc = items["komfort"]["desc"]
    assert "lägsta inne 18 °C" in desc
    assert "lägsta varmvatten 45 °C" in desc
    assert "bilen klar 06:30" in desc
    other = v.build_items({}, {}, facts={
        "comfort_indoor_min": 19, "comfort_water_min": 40, "comfort_car_time": "07:00"})
    assert v.fingerprint([items["komfort"]]) == v.fingerprint(
        [i for i in other if i["id"] == "komfort"])


def test_olasst_varmvatten_ar_forslag_inte_ett_sparat_varde():
    form = v.comfort_form(None, None, None, None)
    assert form["water_min"] == 40.0 and form["car_time"] == "07:00"
    assert form["water_known"] is False and form["car_known"] is False
    assert form["indoor_known"] is False
    saved = v.comfort_form(18, 22, 45, "06:30")
    assert saved["water_known"] and saved["car_known"] and saved["indoor_known"]


def _water(state):
    # Dyrt pris, så varmvattnet annars sänks 10 °C under normalmålet (50 → 40).
    state = {"current_price": 5.0, "dynamic_limit": 1.0, **state}
    return GlobalPriorityManager().evaluate(state)["water_target_temp"]


def test_priset_far_inte_under_sparad_lagsta_varmvatten():
    base = {"now": NOW, "car_ids": [], "water_target_normal": 50.0, "water_temp": 48.0}
    assert _water(base) == 40.0
    assert _water({**base, "water_min_temp": 45}) == 45.0


def test_kallt_vatten_under_golvet_tvingar_uppvarmning():
    actions = GlobalPriorityManager().evaluate({
        "now": NOW, "car_ids": [], "water_target_normal": 50.0,
        "water_temp": 42.0, "water_min_temp": 45,
    })
    assert actions["water_target_temp"] >= 45
    assert any("VV-FAILSAFE" in line for line in actions["log"])


def test_avstangt_varmvatten_stannar_pa_10():
    assert _water({
        "now": NOW, "car_ids": [], "away_mode_active": True,
        "water_min_temp": 45, "water_temp": 50.0,
    }) == 10.0


def test_formular_sparar_alla_tre_och_vantar_pa_svar():
    src = (ROOT / "webdashboard" / "static" / "verification.js").read_text(encoding="utf-8")
    assert "vcomfortwater" in src and "vcomforttime" in src
    assert "api/verification/comfort" in src
    save = src.split('action === "comfort-save"')[1].split('action === "no"')[0]
    assert "if (!r.ok)" in save and "vcomforterr" in save
    assert save.index("if (!r.ok)") < save.index('act("yes", "komfort"')
    app = (ROOT / "webdashboard" / "app.py").read_text(encoding="utf-8")
    assert '/api/verification/comfort' in app
    assert "water_min_temp" in app and "ev_ready_time" in app
    main = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    assert "car_ready_time" in main and "water_min_temp" in main
