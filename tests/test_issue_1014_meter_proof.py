"""#1014: mätarvalet bevisas mot gårdagens kurvor i guiden före Spara."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import home_search


def test_main_meter_is_the_one_with_import_and_export():
    rows = home_search.compare_meters([
        {"entity": "sensor.easee_power", "series": [0, 7400, 7400, 0]},
        {"entity": "sensor.pulse_power", "series": [1200, 8600, -2500, 900]},
    ])
    roles = {r["entity"]: r["role"] for r in rows}
    assert roles == {"sensor.pulse_power": "main", "sensor.easee_power": "sub"}


def test_guide_has_the_proof_button_and_endpoint():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    assert '"/api/home-search/compare-meters"' in app
    seg = app[app.index('"/api/home-search/compare-meters"'):app.index('"/api/home-search/history-proof"')]
    assert "_home_search_owner" in seg and "[:4]" in seg and "_valid_entity" in seg
    assert 'id="pm_proof"' in js and 'postJSON("api/home-search/compare-meters"' in js
