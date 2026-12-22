"""#1021: disken varnas i UI långt innan databasen stannar (#1010)."""
from pathlib import Path

import storage_watch as sw

ROOT = Path(__file__).resolve().parents[1]


def test_nivaer():
    assert sw.level(50, 100) == "ok"
    assert sw.level(86, 40) == "warn"
    assert sw.level(60, 2.5) == "warn"          # liten disk: lite ledigt räcker för varning
    assert sw.level(96, 20) == "critical"
    assert sw.level(70, 0.5) == "critical"
    assert sw.level(None, None) == "unknown"


def test_tillvaxt_och_dygn_kvar():
    s = []
    for i, gb in enumerate([2.0, 2.1, 2.2, 2.3, 2.4]):
        s = sw.record(s, f"2026-12-{10 + i:02d}", gb)
    assert abs(sw.growth_gb_per_day(s) - 0.1) < 1e-9
    out = sw.assess({"disk_pct": 90, "disk_free_gb": 3.05, "db_total_gb": 2.4, "sensor_log_gb": 2.0}, s)
    assert out["level"] == "warn" and out["days_left"] == 30


def test_samma_dygn_skrivs_over_och_listan_har_tak():
    s = sw.record([], "2026-12-01", 1.0)
    s = sw.record(s, "2026-12-01", 1.5)
    assert s == [["2026-12-01", 1.5]]
    for i in range(30):
        s = sw.record(s, f"2027-01-{i + 1:02d}", 1.0 + i)
    assert len(s) == sw.KEEP_SAMPLES


def test_krympande_eller_for_kort_ger_ingen_gissning():
    assert sw.growth_gb_per_day([["2026-12-01", 2.0], ["2026-12-02", 3.0]]) is None
    assert sw.growth_gb_per_day([["2026-12-01", 3.0], ["2026-12-09", 2.0]]) is None
    assert sw.assess({"disk_pct": 90, "disk_free_gb": 2.0}, [])["days_left"] is None


def test_kortet_finns_och_raderar_inget():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="diskslot"' in js and "api/storage-health" in js
    src = (ROOT / "smartbox/storage_watch.py").read_text(encoding="utf-8")
    assert "DELETE" not in src.upper().replace("RADERAS", "")


def test_databasen_nere_varnar_aven_utan_diskgrans_457():
    """#457: databasen nere (oftast full disk) syns i UI även när
    diskprocenten är låg eller okänd, och bannern finns även på
    Översiktens felläge - enda skärmen användaren ser då."""
    out = sw.assess({"disk_pct": 40, "disk_free_gb": 50, "db_ok": False}, [])
    assert out["level"] == "warn" and out["db_ok"] is False
    out = sw.assess({"db_ok": False}, [])
    assert out["level"] == "warn" and out["disk_pct"] is None
    out = sw.assess({"disk_pct": 40, "disk_free_gb": 50, "db_ok": True}, [])
    assert out["level"] == "ok" and out["db_ok"] is True
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert js.count('id="diskslot"') >= 3        # ok, ingen-logg-än och felläget
    assert "Databasen svarar inte" in js and "db_ok" in js
