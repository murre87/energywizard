from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def test_ewapp_allows_zoom():
    html = (ROOT / "ewapp/static/index.html").read_text(encoding="utf-8")
    assert "user-scalable=no" not in html
    assert "maximum-scale=1" not in html


def test_ewapp_blocks_zoom_only_in_android_app():
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    i = js.index('if (navigator.userAgent.includes("EnergyWizardAndroid/")) {   // bara i Android-appen: ingen nyp-zoom')
    block = js[i:i + 600]
    assert "user-scalable=no" in block and "touchmove" in block


def test_ewapp_confirms_away_and_climall():
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert "function awaySheet()" in js
    assert 'b.dataset.k === "away" && v === "away"' in js
    assert 'Kopiera måndagens schema?' in js


def test_ewapp_touch_targets_and_web_sch_all_confirm():
    css = (ROOT / "ewapp/static/style.css").read_text(encoding="utf-8")
    assert ".mini { min-height:44px;" in css
    assert ".seg button { min-height:44px;" in css
    web_js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "Måndagens laddschema kommer att skriva över alla dagar i veckan. Fortsätta?" in web_js


def test_ewapp_clickable_cards_are_keyboard_accessible():
    import re
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert 'addEventListener("keydown"' in js
    for m in re.finditer(r'<(?:div|section|span)\b[^>]*data-a=[^>]*>', js):
        tag = m.group(0)
        assert 'role="button"' in tag and 'tabindex="0"' in tag, tag


def test_ewapp_empty_car_state_has_next_step():
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert "Inga bilar hittades" in js
    assert 'data-a="tab" data-v="hem"' in js
    assert 'if (a === "retry")' in js



