"""Tester för #858: rimlighetsspärr mot trasiga solsensor-outliers i savings och telemetri."""
import datetime
import importlib.util
from pathlib import Path
from unittest.mock import patch

import savings


class _FakeRes:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakeConn:
    def execute(self, sql, params=None):
        s = str(sql)
        if "pv_power_w + LEAST(net_power, 0)" in s:
            # En normal soltimme (5 kWh) och en trasig sensortimme (500 kWh)
            return _FakeRes([
                (datetime.datetime(2026, 6, 1, 12, 0), 5.0, 1.0),
                (datetime.datetime(2026, 6, 1, 13, 0), 500.0, 1.0),
            ])
        return _FakeRes([])

    def rollback(self):
        pass


def test_savings_ignorerar_orimlig_soltimme():
    savings._benefit_cache.update(t=0, day=None, val=None)
    today = datetime.date(2026, 12, 11)
    fake_timing = {"saved_kr": 100.0, "kwh": 200.0, "days": 90, "since": "2026-11-11"}
    with patch.object(savings, "all_time", return_value=fake_timing), \
         patch("nordpool.full_buy_cost", side_effect=lambda p, h=None: p + 1.0):
        res = savings.total_benefit(_FakeConn(), today)
    solar = [i for i in res["items"] if i["key"] == "solar_self"]
    assert len(solar) == 1
    assert solar[0]["kwh"] == 5.0
    assert solar[0]["kr"] == 10.0


def test_telemetry_collector_filtrerar_extrem_manadsoutlier(tmp_path, monkeypatch):
    import asyncio
    monkeypatch.setenv("TELEMETRY_DB", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("TELEMETRY_ADMIN_TOKEN", "secret")
    spec = importlib.util.spec_from_file_location(
        "tc_app_858", Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(tmp_path / "t.sqlite3")
    mod.ADMIN_TOKEN = "secret"
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    old_iso = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()
    with mod._db() as c:
        for h, tm, sm in [("aa" * 8, 1200, 400), ("bb" * 8, 2000, 600), ("cc" * 8, 25630, 10)]:
            sav = mod._clean_savings({"currency": "SEK", "total": 500, "month": 200, "days": 90,
                                      "total_monthly": tm, "steering_monthly": sm})
            c.execute("INSERT OR IGNORE INTO known_houses (house, first_seen) VALUES (?, ?)", (h, old_iso))
            c.execute(
                "INSERT INTO driver_snapshots (received_at, house, version, drivers, ts, savings) VALUES (?, ?, ?, ?, ?, ?)",
                (now_iso, h, "1.705", "price:elprisetjustnu,mode:sharp", now_iso, sav),
            )

    class _Req:
        headers = {"authorization": "Bearer secret"}
        cookies = {}
        client = type("C", (), {"host": "127.0.0.1"})()

    out = asyncio.run(mod.stats(_Req()))
    sek = out["savings"]["SEK"]
    # 25 630 markerar huset som savings_suspect -> exkluderas ur både total- och styrningssnittet
    assert sek["total_monthly_houses"] == 2
    assert sek["total_monthly_avg"] == 1600
    assert sek["steering_monthly_houses"] == 2
    assert sek["steering_monthly_avg"] == 500


def test_collector_uppskattningsnivaer_29_30_59_60(tmp_path, monkeypatch):
    """30-dagarsnivån i collectorn: <30 dygn samlar data (ingen månadssiffra),
    30–59 uppskattat separat snitt med orimlighetstak, 60+ fast snitt."""
    import asyncio
    import json as _json
    monkeypatch.setenv("TELEMETRY_DB", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("TELEMETRY_ADMIN_TOKEN", "secret")
    spec = importlib.util.spec_from_file_location(
        "tc_app_30d", Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(tmp_path / "t.sqlite3")
    mod.ADMIN_TOKEN = "secret"
    # _clean_savings släpper igenom uppskattade fält + nivå, kastar okänd nivå.
    cleaned = _json.loads(mod._clean_savings(
        {"currency": "SEK", "total": 300, "days": 30, "savings_level": "estimated",
         "steering_monthly_estimated": 300, "total_monthly_estimated": 910}))
    assert cleaned["steering_monthly_estimated"] == 300 and cleaned["savings_level"] == "estimated"
    assert "savings_level" not in _json.loads(mod._clean_savings(
        {"currency": "SEK", "total": 1, "savings_level": "hittepå"}))
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    old_iso = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()
    houses = [
        ("a1" * 8, {"days": 29, "savings_level": "collecting", "steering_total": 290}),      # samlar data
        ("b2" * 8, {"days": 30, "savings_level": "estimated", "steering_total": 300,
                    "total_benefit_ex_support": 900}),                                       # uppskattad ur totaler
        ("c3" * 8, {"days": 59, "savings_level": "estimated",
                    "steering_monthly_estimated": 500, "total_monthly_estimated": 1500}),    # uppskattad explicit
        ("d4" * 8, {"days": 45, "savings_level": "estimated",
                    "steering_monthly_estimated": 9000}),                                    # över styrningstaket
        ("e5" * 8, {"days": 60, "savings_level": "fixed",
                    "steering_monthly": 400, "total_monthly": 1200}),                        # fast
    ]
    with mod._db() as c:
        for h, sv in houses:
            sav = mod._clean_savings({"currency": "SEK", "total": 500, "month": 200, **sv})
            c.execute("INSERT OR IGNORE INTO known_houses (house, first_seen) VALUES (?, ?)", (h, old_iso))
            c.execute(
                "INSERT INTO driver_snapshots (received_at, house, version, drivers, ts, savings) VALUES (?, ?, ?, ?, ?, ?)",
                (now_iso, h, "1.705", "price:elprisetjustnu,mode:sharp", now_iso, sav),
            )

    class _Req:
        headers = {"authorization": "Bearer secret"}
        cookies = {}
        client = type("C", (), {"host": "127.0.0.1"})()

    out = asyncio.run(mod.stats(_Req()))
    sek = out["savings"]["SEK"]
    assert sek["collecting_houses"] == 1                       # 29 dygn: ingen månadssiffra
    assert sek["steering_monthly_estimated_houses"] == 2       # 30 + 59 dygn, orimliga borträknad
    assert sek["steering_monthly_estimated_avg"] == 400        # (300 + 500) / 2, separat från fasta
    assert sek["total_monthly_estimated_avg"] == 1205          # (910 + 1500) / 2
    assert sek["steering_monthly_houses"] == 1 and sek["steering_monthly_avg"] == 400   # bara 60-dygnshuset
    assert sek["total_monthly_houses"] == 1 and sek["total_monthly_avg"] == 1200
    suspect = {h["label"] for h in out["houses"] if h["savings_suspect"]}
    assert len(suspect) == 1                                   # uppskattade över taket märks orimlig
