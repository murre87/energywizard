"""2026-12-30 (Emil: "Bygg alla" ur larsfrisk-forken): bilen väcks-vänteläge,
knappväntan, värme-/kylvågor och utetemperatur i husbilden.

Vänteläget får aldrig ljuga: bara med färsk tidsstämpel från knapptrycket,
bevisat på/av vinner alltid, och efter 12 minuter försvinner det."""
import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ewapp():
    os.environ.setdefault("POSTGRES_USER", "u")
    os.environ.setdefault("POSTGRES_PASSWORD", "p")
    os.environ.setdefault("POSTGRES_DB", "d")
    os.environ.setdefault("DASHBOARD_PASSWORD", "test")
    os.environ.setdefault("EW_NO_WATCH", "1")
    from starlette.staticfiles import StaticFiles
    original = StaticFiles.__init__

    def quiet(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "check_dir": False})

    StaticFiles.__init__ = quiet
    cwd = os.getcwd()
    os.chdir(ROOT / "ewapp")
    try:
        spec = importlib.util.spec_from_file_location("ewapp_vacks", ROOT / "ewapp" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def test_vantelage_bara_med_farsk_stampel_och_bevisat_vinner():
    app = _ewapp()
    now = 1_800_000_000
    on = {"tesla_climate": "21.0", "tesla_climate_at": str(now - 60)}
    assert app.climate_pending(on, "tesla", None, False, now) == "on"        # väcks
    assert app.climate_pending(on, "tesla", "heat", False, now) is None      # bevisat på vinner
    off = {"tesla_climate": "off_pending", "tesla_climate_at": str(now - 60)}
    assert app.climate_pending(off, "tesla", "heat", False, now) == "off"    # stänger av
    assert app.climate_pending(off, "tesla", None, False, now) is None       # bevisat av
    assert app.climate_pending({"tesla_climate": "21.0"}, "tesla", None, False, now) is None  # ingen stämpel
    old = {"tesla_climate": "21.0", "tesla_climate_at": str(now - 13 * 60)}
    assert app.climate_pending(old, "tesla", None, False, now) is None       # timeout, fastnar aldrig
    assert app.climate_pending(on, "tesla", None, True, now) is None         # körning är inte förvärmning
    assert app.climate_pending({"tesla_climate": "off", "tesla_climate_at": str(now)},
                               "tesla", None, False, now) is None


def test_husnoden_bar_utetemperatur_bara_nar_givaren_finns():
    import live_flow
    hus = lambda row: next(n for n in live_flow.nodes(row)["nodes"] if n["key"] == "hus")
    assert hus({"house_consumption_w": 900, "outdoor_temp": -3.24})["ute_c"] == -3.2
    assert "ute_c" not in hus({"house_consumption_w": 900})
    assert "ute_c" not in hus({"house_consumption_w": 900, "outdoor_temp": "nan"})


def test_appen_har_vantelage_vagor_och_efteruppdatering():
    js = (ROOT / "ewapp/static/app.js").read_text()
    css = (ROOT / "ewapp/static/style.css").read_text()
    assert "Bilen väcks…" in js and "Stänger av…" in js
    assert "CLIM_WAIT" in js and "climWaves" in js
    assert '[6000, 16000, 45000]' in js                       # efteruppdatering för värme
    assert ".climwaves.heat" in css and ".climwaves.cool" in css
    assert "@media (prefers-reduced-motion:reduce) { .climwaves i" in css
    flow = (ROOT / "smartbox/static/liveflow.js").read_text()
    assert flow.count("ute_c") >= 2                            # appens cirkel + webbens hubb
    wd = (ROOT / "webdashboard/static/app.js").read_text()
    assert "Bilen väcks…" in wd and "climwaves" in wd          # WD-paritet
