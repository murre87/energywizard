"""Tester för #913: solgivar-validering - ackumulerad energi/fel skala som effekt
ska fångas och flaggas, inte blåsa upp besparingen. Friska hus ska aldrig flaggas."""
import datetime
import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import savings
import solar_validation


def _day(d, hourly_w, self_share=0.5):
    """Timrader för ett dygn: hourly_w = {timme: snitt-W}. Egenanvänt = andel av pv."""
    return [(d, h, w, w / 1000.0 * self_share, w / 1000.0, 0) for h, w in hourly_w.items()]


def _healthy_december(d):
    # 16 kWp i december: kort dag, topp ~2 kW mitt på dagen, 0 på natten.
    return _day(d, {h: (0 if h < 9 or h > 15 else 400 + 1600 * (1 - abs(h - 12) / 4))
                    for h in range(24)})


def _healthy_summer_west(d):
    # Västvänd anläggning i juni: stiger mot eftermiddagen, faller mot kvällen.
    prof = [0, 0, 0, 0, 50, 200, 600, 1200, 2000, 3000, 4200, 5500,
            6800, 8000, 9000, 9800, 10200, 10000, 9000, 7000, 4200, 1500, 200, 0]
    return _day(d, dict(enumerate(prof)))


def test_ackumulerad_livstids_kwh_i_december_fangas():
    # Räknaren står på ~8500 (kWh sedan start) läst som W, dygnet runt.
    rows = []
    for i in range(5):
        d = datetime.date(2026, 12, 10) + datetime.timedelta(days=i)
        rows += _day(d, {h: 8500 + i * 3 + h * 0.1 for h in range(24)}, self_share=0.9)
    res = solar_validation.assess(rows, today=datetime.date(2026, 12, 14))
    assert res["suspect"] is True
    assert "night_production" in res["reasons"]
    assert "never_dark" in res["reasons"]
    assert len(res["bad_days"]) == 5


def test_dagsenergi_wh_som_watt_sommar_fangas():
    # "Energi idag" i Wh: stiger monotont 0 -> 24000, står kvar på max till midnatt.
    rows = []
    for i in range(3):
        d = datetime.date(2026, 6, 10) + datetime.timedelta(days=i)
        rows += _day(d, {h: (0 if h < 5 else min(24000, (h - 4) * 1600)) for h in range(24)})
    res = solar_validation.assess(rows, today=datetime.date(2026, 6, 12))
    assert res["suspect"] is True
    assert "monotonic_day" in res["reasons"]


def test_fel_skala_tio_ganger_fangas_via_egenforbrukning():
    # Verklig sol x10: natten är 0, men egenanvänt blir >200 kWh/dygn.
    rows = []
    for i in range(3):
        d = datetime.date(2026, 6, 10) + datetime.timedelta(days=i)
        prof = {h: (0 if h < 5 or h > 21 else 90000 * (1 - abs(h - 13) / 9)) for h in range(24)}
        rows += _day(d, prof, self_share=0.6)
    res = solar_validation.assess(rows, today=datetime.date(2026, 6, 12))
    assert res["suspect"] is True
    assert "self_consumption" in res["reasons"] or "pv_energy" in res["reasons"]


def test_friska_hus_flaggas_aldrig():
    rows = []
    for i in range(10):
        rows += _healthy_december(datetime.date(2026, 12, 1) + datetime.timedelta(days=i))
        rows += _healthy_summer_west(datetime.date(2026, 6, 1) + datetime.timedelta(days=i))
    res = solar_validation.assess(rows, today=datetime.date(2026, 12, 10))
    assert res["bad_days"] == {}
    assert res["suspect"] is False


def test_midnattssol_flaggas_inte():
    # Kiruna i juni: sol hela dygnet men djup dipp på natten (<40 % av middag).
    prof = [600, 500, 700, 1200, 2500, 4500, 7000, 9500, 11500, 13000, 14000, 14500,
            14000, 13000, 11500, 9500, 7000, 4500, 2500, 1500, 900, 700, 600, 600]
    rows = []
    for i in range(3):
        rows += _day(datetime.date(2026, 6, 20) + datetime.timedelta(days=i),
                     dict(enumerate(prof)), self_share=0.4)
    res = solar_validation.assess(rows, today=datetime.date(2026, 6, 22))
    assert res["bad_days"] == {}


def test_enstaka_glitchdygn_utesluts_utan_larm_och_flagga_slocknar():
    rows = [_healthy_december(datetime.date(2026, 12, 1) + datetime.timedelta(days=i))
            for i in range(30)]
    rows = [r for day in rows for r in day]
    bad = _day(datetime.date(2026, 12, 15), {h: 9000 for h in range(24)}, self_share=0.9)
    rows = [r for r in rows if r[0] != datetime.date(2026, 12, 15)] + bad
    res = solar_validation.assess(rows, today=datetime.date(2026, 12, 30))
    assert datetime.date(2026, 12, 15) in res["bad_days"]   # utesluts ur solposten
    assert res["suspect"] is False                            # men inget pågående larm


class _FakeRes:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakeConn:
    """Soltimmar: 3 friska decemberdygn (5 kWh egenanvänt/dygn) + 3 dygn med
    ackumulerad givare (8,5 kW dygnet runt, 7,65 kWh egenanvänt/timme)."""

    def execute(self, sql, params=None):
        s = str(sql)
        if "pv_power_w + LEAST(net_power, 0)" in s:
            rows = []
            for i in range(3):
                d = datetime.datetime(2026, 12, 8 + i)
                rows.append((d.replace(hour=12), 5.0, 1.0, 2000.0, 8.0, 0, 60))
                for h in range(24):
                    rows.append((d.replace(hour=h), 0.0, 1.0, 0.0, 0.0, 0, 60))
            for i in range(3):
                d = datetime.datetime(2026, 12, 11 + i)
                for h in range(24):
                    rows.append((d.replace(hour=h), 7.65, 1.0, 8500.0, 8.5, 0, 60))
            return _FakeRes(rows)
        if "GREATEST(-net_power, 0)" in s:
            return _FakeRes([(120.0, 300.0)])       # såld solel ur nätmätaren
        return _FakeRes([])

    def rollback(self):
        pass


def test_besparing_utesluter_orimliga_dygn_och_flaggar(monkeypatch):
    monkeypatch.setattr(savings, "_benefit_cache", {"t": 0, "day": None, "val": None})
    monkeypatch.setattr(savings, "_all_cache", {"t": 0, "day": None, "val": None, "rows": None})
    fake_timing = {"saved_kr": 100.0, "kwh": 200.0, "days": 90, "since": "2026-09-15"}
    with patch.object(savings, "all_time", return_value=fake_timing), \
         patch("nordpool.full_buy_cost", side_effect=lambda p, h=None: p + 1.0), \
         patch.object(savings, "_remember_support", return_value={"na": True}):
        res = savings.total_benefit(_FakeConn(), datetime.date(2026, 12, 13))
    solar = [i for i in res["items"] if i["key"] == "solar_self"]
    assert len(solar) == 1
    assert solar[0]["kwh"] == 15.0                  # bara de 3 friska dygnen
    assert solar[0]["kr"] == 30.0
    sold = [i for i in res["items"] if i["key"] == "solar_sold"]
    assert sold and sold[0]["kr"] == 120.0          # mätarbaserad post kvar
    assert res["solar_suspect"]["reasons"]
    assert "night_production" in res["solar_suspect"]["reasons"]
    assert res["steering_kr"] == 100.0              # styrningen orörd


def test_get_power_w_avvisar_energigivare(monkeypatch):
    import homeassistant
    monkeypatch.setattr(homeassistant, "_states_cache", {
        "sensor.sol_energi": {"state": "8500", "attributes": {"unit_of_measurement": "kWh",
                                                              "device_class": "energy"}},
        "sensor.sol_effekt": {"state": "3.2", "attributes": {"unit_of_measurement": "kW",
                                                             "device_class": "power"}},
        "sensor.mall": {"state": "4200", "attributes": {}},
    })
    assert homeassistant.get_power_w("sensor.sol_energi") is None
    assert homeassistant.get_power_w("sensor.sol_effekt") == 3200.0
    assert homeassistant.get_power_w("sensor.mall") == 4200.0


def test_collector_marker_solgivarfel_och_haller_total_utanfor_snitt(tmp_path, monkeypatch):
    import asyncio
    monkeypatch.setenv("TELEMETRY_DB", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("TELEMETRY_ADMIN_TOKEN", "secret")
    spec = importlib.util.spec_from_file_location(
        "tc_app_913", Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(tmp_path / "t.sqlite3")
    mod.ADMIN_TOKEN = "secret"
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    old_iso = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()
    houses = [("aa" * 8, {"currency": "SEK", "total": 500, "month": 200, "days": 90,
                          "total_monthly": 1200, "steering_monthly": 400}),
              ("bb" * 8, {"currency": "SEK", "total": 500, "month": 200, "days": 90,
                          "total_monthly": 900, "steering_monthly": 600,
                          "solar_suspect": 1, "solar_suspect_reasons": "night_production,skrap"})]
    with mod._db() as c:
        for h, sav in houses:
            c.execute("INSERT OR IGNORE INTO known_houses (house, first_seen) VALUES (?, ?)", (h, old_iso))
            c.execute(
                "INSERT INTO driver_snapshots (received_at, house, version, drivers, ts, savings)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (now_iso, h, "1.705", "price:elprisetjustnu,mode:sharp", now_iso, mod._clean_savings(sav)))

    class _Req:
        headers = {"authorization": "Bearer secret"}
        cookies = {}
        client = type("C", (), {"host": "127.0.0.1"})()

    out = asyncio.run(mod.stats(_Req()))
    sek = out["savings"]["SEK"]
    assert sek["total_monthly_houses"] == 1         # solfelhuset utanför totalsnittet
    assert sek["total_monthly_avg"] == 1200
    assert sek["steering_monthly_houses"] == 2      # men kvar i styrningssnittet
    flagged = [h for h in out["houses"] if h["solar_suspect"]]
    assert len(flagged) == 1
    assert flagged[0]["savings"]["solar_suspect_reasons"] == "night_production"
