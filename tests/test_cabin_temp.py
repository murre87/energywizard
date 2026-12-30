"""#610: bilfliken visar kupétemperaturen även när värmen är av.
Egen givare går före. Annars climate-entitetens current_temperature."""
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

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
        spec = importlib.util.spec_from_file_location("ewapp_cabin", ROOT / "ewapp" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def _car():
    return {
        "name": "Tesla", "status": "sensor.bil_status", "power": "sensor.bil_power", "soc": "sensor.bil_soc",
        "tracker": "device_tracker.bil", "climate": "climate.bil", "inside": "sensor.bil_inne",
        "arrival": None, "dist": None, "destination": None, "shift": None, "online": None,
        "lock": None, "trunk": None, "frunk": None, "phases": 3, "cap_kwh": 75.0, "facts": {}, "tpms": [],
    }


def _state(inside=None, climate="off", cabin=None, tracker="home", attrs=None):
    st = {
        "sensor.bil_status": {"state": "disconnected"},
        "device_tracker.bil": {"state": tracker},
        "sensor.bil_soc": {"state": "55"},
        "climate.bil": {"state": climate, "attributes": {**({} if cabin is None else {"current_temperature": cabin}), **(attrs or {})}},
    }
    if inside is not None:
        st["sensor.bil_inne"] = {"state": inside}
    return st


def test_kupe_fran_givare_gar_fore_climate_och_saknad_ar_none(monkeypatch):
    ew = _ewapp()
    ew.CARS["bil"] = _car()
    monkeypatch.setattr(ew, "_car_mem_load", lambda: None)
    monkeypatch.setattr(ew, "plan_segments", lambda *a, **k: [])
    monkeypatch.setattr(ew, "plan_blocks_ui", lambda *a, **k: {"blocks": [], "kwh": 0.0})
    monkeypatch.setattr(ew, "plan_slots", lambda *a, **k: [])

    own = ew.car_state("bil", _state(inside="18.5", cabin=11), {})
    assert own["inside"] == 18.5 and own["climate_on"] is False

    fallback = ew.car_state("bil", _state(cabin=11.2), {})
    assert fallback["inside"] == 11.2 and fallback["climate_on"] is False

    heating = ew.car_state("bil", _state(climate="heat_cool", cabin=21), {})
    assert heating["inside"] == 21 and heating["climate_on"] is True

    unavailable = ew.car_state("bil", _state(inside="unavailable", cabin=9), {})
    assert unavailable["inside"] == 9

    assert ew.car_state("bil", _state(), {})["inside"] is None
    cold = ew.car_state("bil", _state(cabin=0), {})
    assert cold["inside"] == 0


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_bilfliken_ritar_kupe_aven_nar_varmen_ar_av():
    script = r"""
const fs = require("fs");
const src = fs.readFileSync("ewapp/static/app.js", "utf8");
const f1 = (x, d = 1) => (x == null ? "–" : Number(x).toFixed(d));
const heatChip = new Function("f1", src.slice(src.indexOf("const climateKind"), src.indexOf("const planPill")) + "\nreturn heatChip;")(f1);
const off = heatChip({ climate_on: false, inside: 12.4 });
const on = heatChip({ climate_on: true, climate_mode: "heat", inside: 21 });
const cool = heatChip({ climate_on: true, climate_mode: "cool", inside: 31 });
const neutral = heatChip({ climate_on: true, climate_mode: "climate", inside: 21 });
const none = heatChip({ climate_on: false, inside: null });
if (!off.includes("Kupé") || !off.includes("12") || off.includes("Värmen är på")) process.exit(1);
if (!on.includes("Värmen är på") || !on.includes("21") || !on.includes("chip heat")) process.exit(1);
if (!cool.includes("Kylningen är på") || cool.includes("Värmen") || !cool.includes("chip cool")) process.exit(1);
if (!neutral.includes("Klimatet är på") || neutral.includes("Värmen")) process.exit(1);
if (none !== "") process.exit(1);
const compact = src.slice(src.indexOf("function compact"), src.indexOf("function sunWindow"));
if (!compact.includes("Kupé") || !compact.includes("c.inside")) process.exit(1);
const web = fs.readFileSync("webdashboard/static/app.js", "utf8");
const car = web.slice(web.indexOf("api/car"), web.indexOf("api/car") + 2500);
if (!car.includes("Kupé") || !car.includes("climate_temp")) process.exit(1);
"""
    result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_varmen_syns_aven_nar_bilen_ar_borta(monkeypatch):
    """Värmeknappen doldes när bilen var borta, fast backend saknar hemma-krav:
    förvärma på parkeringen ska gå. climate_on visas borta, men inte i körläge."""
    ew = _ewapp()
    ew.CARS["bil"] = _car()
    monkeypatch.setattr(ew, "_car_mem_load", lambda: None)
    monkeypatch.setattr(ew, "plan_segments", lambda *a, **k: [])
    monkeypatch.setattr(ew, "plan_blocks_ui", lambda *a, **k: {"blocks": [], "kwh": 0.0})
    monkeypatch.setattr(ew, "plan_slots", lambda *a, **k: [])

    away = ew.car_state("bil", _state(climate="heat_cool", cabin=21, tracker="not_home"), {})
    assert away["home"] is False and away["has_climate"] is True and away["climate_on"] is True

    ew.CARS["bil"] = {**_car(), "climate": None}
    no_climate = ew.car_state("bil", _state(tracker="not_home"), {})
    assert no_climate["has_climate"] is False and no_climate["climate_on"] is False

    ew.CARS["bil"] = {**_car(), "shift": "sensor.bil_vaxel"}
    st = _state(climate="heat_cool", cabin=21, tracker="not_home")
    st["sensor.bil_vaxel"] = {"state": "D"}
    driving = ew.car_state("bil", st, {})
    assert driving["driving"] is True and driving["climate_on"] is False


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_varmeknappen_visas_borta_med_climate_men_inte_utan():
    script = r"""
const fs = require("fs");
const src = fs.readFileSync("ewapp/static/app.js", "utf8");
const slice = src.slice(src.indexOf("function hero"), src.indexOf("function sunWindow"));
const stubs = {
  statusInfo: () => ({ t: "Inte hemma" }), ring: () => "", staleChip: () => "", chargerStaleChip: () => "",
  heatChip: () => "", climateKind: (c) => c.climate_mode || (c.climate_on ? "climate" : null), esc: (x) => String(x), ER: () => "owner", planLink: (c, t) => t, solarText: () => "",
  actions: () => "", stopNote: () => "", hhmm: () => "", climWait: () => null, climWaves: () => "", f1: (x, d = 1) => (x == null ? "–" : Number(x).toFixed(d)),
};
const { hero, compact } = new Function(...Object.keys(stubs), slice + "\nreturn { hero, compact };")(...Object.values(stubs));
const base = { key: "bil", name: "Leaf", soc: 86, home: false, plugged: false, climate_on: false,
  has_climate: true, driving: false, inside: 5, mode: "auto", facts: [], away: null, access: null,
  guest: null, limit_note: null, goal_risk: null, soc_stale: false, age_h: 0 };
const away = hero(base) + compact(base);
if (!away.includes('data-a="heat_on"') || !away.includes("Starta värme")) process.exit(1);
const heating = hero({ ...base, climate_on: true, climate_mode: "heat" }) + compact({ ...base, climate_on: true, climate_mode: "heat" });
if (!heating.includes('data-a="heat_off"') || !heating.includes("Stoppa värme") || !heating.includes("heating")) process.exit(1);
const cooling = hero({ ...base, climate_on: true, climate_mode: "cool" }) + compact({ ...base, climate_on: true, climate_mode: "cool" });
if (!cooling.includes("Stoppa kylning") || cooling.includes("värmen är på") || !cooling.includes("cooling")) process.exit(1);
const neutral = hero({ ...base, climate_on: true, climate_mode: "climate" }) + compact({ ...base, climate_on: true, climate_mode: "climate" });
if (!neutral.includes("Stoppa klimatet") || neutral.includes("värmen är på")) process.exit(1);
const noClimate = hero({ ...base, has_climate: false }) + compact({ ...base, has_climate: false });
if (noClimate.includes("heat_on") || noClimate.includes("Starta värme")) process.exit(1);
const driving = hero({ ...base, driving: true }) + compact({ ...base, driving: true });
if (driving.includes("heat_on") || driving.includes("Starta värme")) process.exit(1);
"""
    result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_varmekommandots_text_ar_oversatt():
    import i18n_py
    msg = ("Värmekommando skickat (21 °C). EnergyWizard kollar att bilen startar värmen. "
           "Hemma värmer den igen om kupén svalnat 10 min efter att den gått av (i en timme). "
           "Borta drar värmen ur bilbatteriet och värms inte igen automatiskt.")
    for lang in ("en", "cs"):
        out = i18n_py.tr(msg, lang)
        assert "bilbatteriet" not in out and "kupén svalnat" not in out, (lang, out)


def test_klimatriktning_ar_arlig(monkeypatch):
    """Kyla kallas aldrig värme: hvac_action/state avgör, heat_cool bara vid
    tydlig marginal mot måltemperaturen, annars neutralt klimat."""
    ew = _ewapp()
    ew.CARS["bil"] = _car()
    monkeypatch.setattr(ew, "_car_mem_load", lambda: None)
    monkeypatch.setattr(ew, "plan_segments", lambda *a, **k: [])
    monkeypatch.setattr(ew, "plan_blocks_ui", lambda *a, **k: {"blocks": [], "kwh": 0.0})
    monkeypatch.setattr(ew, "plan_slots", lambda *a, **k: [])
    mode = lambda st: ew.car_state("bil", st, {})["climate_mode"]
    assert mode(_state(climate="cool", cabin=31)) == "cool"
    assert mode(_state(climate="heat", cabin=5)) == "heat"
    assert mode(_state(climate="heat_cool", cabin=31, attrs={"hvac_action": "cooling", "temperature": 21})) == "cool"
    assert mode(_state(climate="heat_cool", cabin=5, attrs={"hvac_action": "heating", "temperature": 21})) == "heat"
    # heat_cool utan action: tydlig marginal avgör, nära målet gissas inte
    assert mode(_state(climate="heat_cool", cabin=31, attrs={"temperature": 21})) == "cool"
    assert mode(_state(climate="heat_cool", cabin=5, attrs={"temperature": 21})) == "heat"
    assert mode(_state(climate="heat_cool", cabin=21, attrs={"temperature": 21})) == "climate"
    assert mode(_state(climate="heat_cool", cabin=21)) == "climate"
    assert mode(_state(climate="off", cabin=31)) is None
    assert ew.car_state("bil", _state(climate="cool", cabin=31), {})["climate_on"] is True
