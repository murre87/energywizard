"""Skärmbilder 2026-12-19: fel som syntes i WD mobil+dator ska inte komma tillbaka."""
import pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
WD2 = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
PY = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")

def test_no_raw_js_error_to_user():
    assert "function userErr(e)" in APP
    assert 'main.innerHTML = `<div class="placeholder">${esc(e.message' not in APP
    assert "Promise.allSettled([newsCard" in APP
    assert "const pending = d.pending || [];" in APP

def test_undefined_year_button_gone():
    assert ".filter(Boolean)" in APP and "new Date().getFullYear()" in APP

def test_history_swedish_decimals():
    assert 'fmt(v, v != null && v >= 100 ? 0 : 1, "")' in APP
    assert "v.toFixed(1)" not in APP.split("function kwhTile")[1].split("}")[0]

def test_guards_for_empty_api_answers():
    for s in ["(d.nodes || [])", "(d.lanes || [])", "(d.months || [])", "(d.order || [])",
              "(d.candidates || [])", "(d.categories || [])", "(d.actions || [])",
              "const phones = d.phones || []", "((d.selected || {}).indoor || [])",
              "d[k] = d[k] || {}", "(((d.config || {}).main || {}).entities || [])"]:
        assert s in APP, s

def test_lamp_no_duplicate_and_touch_text():
    assert 'e.name !== e.entity' in APP
    assert "Tryck på lampor för att välja flera." in APP

def test_loopback_not_prefilled():
    assert '"localhost", "127.0.0.1", "::1"' in APP

def test_spa_unknown_heater_and_defaults():
    assert 'badge("off", "okänt")' in APP
    assert "else 34" in PY and "else 40" in PY and "else 15" in PY

def test_house_mobile_never_invents_zero():
    assert "totalKnown == null" in WD2
    assert "Ingen flödesdata just nu." in WD2
    assert 'N(totalOutKw, 1) + " kW"' not in WD2
