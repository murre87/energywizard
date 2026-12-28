"""#1020: autopilotprofiler föreslås per hustyp och sparas först efter bekräftelse."""
from pathlib import Path

import autopilot_profiles as ap

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
APP_PY = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")

PUMP_BAT = {
    "heat_pump": {"enabled": True, "driver": "nibe"},
    "battery": {"enabled": True, "driver": "generic"},
}
PUMP_CAR = {
    "heat_pump": {"enabled": True, "driver": "nibe"},
    "evs": [{"id": "bil", "entities": {"soc": "sensor.soc"}}],
}
DIRECT = {"electric_heat": {"enabled": True, "zones": [{"entity": "climate.el"}]}}
SOLAR = {"solar": {"enabled": True, "entities": {"pv_power_w": "sensor.pv"}}}
METER = {"power_meter": {"driver": "generic", "entities": {"power_w": "sensor.meter"}}}


def test_hustyp_foreslas_bara_nar_utrustningen_racker():
    assert ap.suggested_id(PUMP_BAT) == "pump_battery"
    assert ap.suggested_id(PUMP_CAR) == "pump_car"
    assert ap.suggested_id(DIRECT) == "direct_electric"
    assert ap.suggested_id(SOLAR) == "solar_no_battery"
    assert ap.suggested_id(METER) is None
    assert ap.suggested_id(None) is None


def test_bekraftelse_bar_komfort_och_sakring_utan_att_gissa_profil():
    payload = ap.confirm_payload("pump_car", fuse_a=20)
    assert payload["indoor_min"] == 19.0 and payload["car_ready_time"] == "07:00"
    assert payload["fuse_a"] == 20
    try:
        ap.confirm_payload("okand")
        raise AssertionError("okänd profil ska avvisas")
    except ValueError:
        pass
    cat = ap.catalog(METER, fuse_a=16)
    assert cat["suggested"] is None and cat["guessed"] is False
    assert all(p["fuse_a"] == 16 for p in cat["profiles"])


def test_ui_och_api_kraver_bekraftelse():
    assert "/api/autopilot-profiles" in APP_PY
    assert "autopilot_profiles" in APP_PY
    assert "autopilotCard" in APP_JS
    assert "Bekräfta förslaget" in APP_JS
    assert "Inget ändras förrän du bekräftar" in APP_JS
