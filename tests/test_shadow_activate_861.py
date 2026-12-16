"""Tester för #861/#953: skugglägesbannerns knapp öppnar verifieringen.

#953 ersatte 1-klicksaktiveringen: skarp styrning startas först efter
verifieringen "Stämmer detta?", aldrig direkt från bannern.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_shadow_banner_oppnar_verifieringen():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="shadowactivate"' in js
    assert "Slå på skarp styrning" in js
    assert "window.openVerification" in js
    assert 'postJSON("api/shadow", { active: false })' not in js
    assert "sh.forced_by_env" in js
    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    assert 'id="sharpbtn"' in html
    assert "static/verification.js" in html
