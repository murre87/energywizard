"""Tester för #861: 1-klicksknapp i skugglägesbannern för att slå på skarp styrning."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_shadow_banner_har_enklicksaktivering():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="shadowactivate"' in js
    assert "Slå på skarp styrning" in js
    assert 'postJSON("api/shadow", { active: false })' in js
    assert "sh.forced_by_env" in js
