"""Samlarens funnel (variant A): vitlista vid ingest, aggregering med
saknade mätpunkter rakt redovisade, tysta hus med sista kända tillstånd."""
import asyncio
import importlib.util
import pathlib
from datetime import datetime, timedelta, timezone


def _collector(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    monkeypatch.delenv("STATS_TOKEN", raising=False)
    monkeypatch.delenv("STATS_TOKENS", raising=False)
    path = pathlib.Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    spec = importlib.util.spec_from_file_location("collector_funnel_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Req:
    def __init__(self, body=None):
        self.headers, self._body = {}, body

    async def json(self):
        return self._body


def test_funnel_ingest_vitlista_och_aggregering(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    a, b, c = "a" * 16, "b" * 16, "c" * 16
    funnel_a = {"steps": {"installed": 0, "scan_done": 600, "equipment_saved": 3600,
                          "sensor.hemlig": 5, "sharp": -1},
                "commands": {"climate_set_temperature": {"confirmed": 3, "timeout": 1, "sensor.x": 9},
                             "okand_typ": {"confirmed": 7}},
                "mode": "sharp", "entity": "sensor.vardagsrum"}
    asyncio.run(mod.ingest_drivers(Req({"house": a, "version": "1.314",
                                        "drivers": ["mode:sharp"], "funnel": funnel_a})))
    asyncio.run(mod.ingest_drivers(Req({"house": b, "version": "unknown", "drivers": ["mode:shadow"],
                                        "funnel": {"steps": {"installed": 0, "shadow": 60},
                                                   "commands": {}, "mode": "shadow"}})))
    # c: äldre version utan funnelrapport = saknad mätpunkt, aldrig påhittad
    asyncio.run(mod.ingest_drivers(Req({"house": c, "version": "beb1b4b", "drivers": []})))
    f = asyncio.run(mod.funnel_api(Req()))
    assert f["total_houses"] == 3 and f["measured_houses"] == 2 and f["missing_measurement"] == 1
    steps = {s["step"]: s for s in f["steps"]}
    assert steps["installed"]["houses"] == 2
    assert steps["scan_done"]["houses"] == 1 and steps["scan_done"]["median_after_s"] == 600
    assert steps["scan_done"]["dropped_from_prev"] == 1
    assert steps["sharp"]["houses"] == 0          # negativ tid kastades av vitlistan
    assert f["commands"] == {"climate_set_temperature":
                             {"confirmed": 3, "unverified": 0, "rejected": 0, "timeout": 1,
                              "skipped_offline": 0, "sent": 4}}
    assert f["unknown_version_active"] == 1
    assert "sensor" not in str(f)


def test_tyst_hus_visas_med_sista_kanda_tillstand(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    house = "d" * 16
    asyncio.run(mod.ingest_drivers(Req({"house": house, "version": "1.300",
                                        "drivers": ["mode:shadow"],
                                        "funnel": {"steps": {"installed": 0, "scan_done": 10},
                                                   "commands": {}, "mode": "shadow"}})))
    old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
    with mod._db() as conn:
        conn.execute("UPDATE driver_snapshots SET received_at = ? WHERE house = ?", (old, house))
    f = asyncio.run(mod.funnel_api(Req()))
    assert f["silent_7d"] == 1 and f["active_7d"] == 0
    silent = f["silent_houses"][0]
    assert silent["house"] == "d" * 8 and silent["silent_days"] == 20
    assert silent["last_step"] == "Skanning körd" and silent["mode"] == "shadow"
    assert silent["version"] == "1.300"


def test_skanningsforslag_vitlista_tom_och_mejlrad(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    a, b = "a" * 16, "b" * 16
    # a: skanningen föreslog ingenting (Stockholm-fallet). b: förslag med
    # smuggelförsök som vitlistan ska kasta.
    asyncio.run(mod.ingest_drivers(Req({"house": a, "version": "1.375",
        "drivers": ["mode:shadow"],
        "funnel": {"steps": {"installed": 0, "scan_done": 600}, "commands": {},
                   "mode": "shadow", "scan": {"roles": {}, "total": 0, "unknown": {}, "complete": True}}})))
    asyncio.run(mod.ingest_drivers(Req({"house": b, "version": "1.375",
        "drivers": ["mode:shadow"],
        "funnel": {"steps": {"installed": 0, "scan_done": 60}, "commands": {},
                   "mode": "shadow",
                   "scan": {"roles": {"heat_pump": 1, "charger": 2,
                                      "sensor.hemlig": 9, "car": "x"},
                            "total": 999}}})))
    f = asyncio.run(mod.funnel_api(Req()))
    assert f["scan"]["houses_with_scan"] == 2
    assert f["scan"]["houses_empty_scan"] == 1
    assert f["scan"]["role_houses"]["heat_pump"] == 1
    assert f["scan"]["role_houses"]["charger"] == 1
    assert "sensor" not in str(f)
    # Mejlet säger rakt vad skanningen föreslog.
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    with mod._db() as c:
        facts_a = mod._house_facts(c, a, now)
        facts_b = mod._house_facts(c, b, now)
    assert facts_a["scan"] == {"roles": {}, "total": 0, "unknown": {}, "complete": True}
    assert facts_b["scan"] == {"roles": {"heat_pump": 1, "charger": 2}, "total": 3, "unknown": {}, "complete": True}
    assert "ingenting (0 förslag)" in mod._scan_text(facts_a["scan"])
    assert mod._scan_text(facts_b["scan"]) == \
        "Senaste skanning föreslog: värmepump×1, laddbox×2."
    # Äldre klient utan scan raderar inte känd skanning.
    asyncio.run(mod.ingest_drivers(Req({"house": b, "version": "1.300",
        "drivers": ["mode:shadow"],
        "funnel": {"steps": {"installed": 0}, "commands": {}, "mode": "shadow"}})))
    with mod._db() as c:
        assert mod._house_facts(c, b, now)["scan"]["total"] == 3
