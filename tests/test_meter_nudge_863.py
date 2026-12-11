"""Tester för #863: elmätar-nudge på Översikt för hushåll utan elmätare."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_meter_nudge_banner_finns_och_ar_avstangningsbar():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert '"has_meter":' in py
    assert 'id="meterslot"' in js
    assert 'id="meterbanner"' in js
    assert "ew_meter_nudge_dismissed" in js
    assert "Tibber Pulse" in js and "HomeWizard P1" in js
