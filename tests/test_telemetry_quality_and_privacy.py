"""Verifierar de 4 telemetri- och besparingsfixarna:
1. Elstöd (support) räknas inte in i monthly_kr / yearly_kr i savings.total_benefit().
2. Telemetri-samlaren flaggar orimliga värden / Forecast.Solar som savings_suspect och
   exkluderar skuggläge + sensorfel ur flottans månadssnitt.
3. Personnamn, gatuadresser och VIN-nummer saneras ur enhetsnamn i både smartbox/telemetry.py
   och telemetry-collector/app.py.
4. Forecast.Solar/Solcast väljs aldrig som elmätare/solgivare, och telefoner/plattor/gräsklippare
   väljs aldrig som elbil eller husbatteri i discovery.py.
"""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))


def _load_collector():
    spec = importlib.util.spec_from_file_location("tc_app_qual", ROOT / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_monthly_kr_excludes_state_electricity_support():
    import savings

    savings._benefit_cache.update(t=0.0, day=None, val=None)
    fake_timing = {"saved_kr": 200.0, "kwh": 600.0, "paid_kr": 900.0, "pct": 18.2, "days": 22, "since": "2026-11-19"}
    fake_support = {"na": False, "partial": False, "kr": 1500.0, "kwh": 1200.0, "month_kr": 1500.0, "pending": False, "by_month": {}}

    class _DummyConn:
        def execute(self, *a, **kw):
            raise RuntimeError("no pv/spa in dummy")
        def rollback(self):
            pass

    def at(days):
        savings._benefit_cache.update(t=0.0, day=None, val=None)
        with patch.object(savings, "all_time", return_value={**fake_timing, "days": days}), \
             patch.object(savings, "_remember_support", return_value=fake_support):
            return savings.total_benefit(_DummyConn(), "2026-12-11")

    val = at(22)
    # Total nytta sedan start inkluderar elstödet som egen rad (200 + 1500 = 1700)
    assert val["total_kr"] == 1700.0
    assert any(i["key"] == "support" and i["kr"] == 1500.0 for i in val["items"])
    # Under 30 räknade dygn: ingen månadssiffra alls (samlar data).
    assert val["level"] == "collecting"
    assert not any(k in val for k in ("monthly_kr", "yearly_kr", "steering_monthly_kr",
                                      "steering_monthly_estimated_kr", "total_monthly_estimated_kr"))
    # 30–59 dygn: uppskattad månadstakt EXKL. elstöd i egna fält.
    val = at(45)
    assert val["level"] == "estimated" and "monthly_kr" not in val
    assert val["steering_monthly_estimated_kr"] == round(200.0 * 30.4375 / 45, 0)
    assert val["total_monthly_estimated_kr"] == round(200.0 * 30.4375 / 45, 0)
    # 60+ dygn: fast månadsvärde, fortfarande EXKL. elstöd (INTE (200+1500) skalat!).
    val = at(90)
    assert val["level"] == "fixed"
    assert val["monthly_kr"] == round(200.0 * 30.4375 / 90, 0)
    assert "yearly_kr" not in val  # ingen årstakt före 365 dygn (vinter × 12 missvisar)
    assert val["steering_monthly_kr"] == round(200.0 * 30.4375 / 90, 0)


@pytest.mark.parametrize("raw,expected", [
    ("heatpump:ha_entities@F730#CU 3x400V Gategårdsvägen 44", "heatpump:ha_entities@F730#CU 3x400V"),
    ("heatpump:ha_entities@SMO#20 Ingemar Hansson", "heatpump:ha_entities@SMO#20"),
    ("charger:generic@Wallbox#Pulsar Max Klaragatan", "charger:generic@Wallbox#Pulsar Max"),
    ("car:generic_ev@MyVauxhall#Electric - VXEV1ZKXZNZ033163", "car:generic_ev@MyVauxhall#Electric"),
    # Normala enhetsnamn ska vara helt orörda
    ("heatpump:ha_entities@NIBE Energy Systems#S1256", "heatpump:ha_entities@NIBE Energy Systems#S1256"),
    ("meter:ha@Tibber#Pulse", "meter:ha@Tibber#Pulse"),
    ("charger:easee@Easee#Charge Lite", "charger:easee@Easee#Charge Lite"),
    ("car:tesla@Tesla#Model Y", "car:tesla@Tesla#Model Y"),
    ("car:generic_ev@Škoda Auto#Enyaq", "car:generic_ev@Škoda Auto#Enyaq"),
    ("meter:ha@HomeWizard#P1 Meter", "meter:ha@HomeWizard#P1 Meter"),
])
def test_privacy_scrub_collector_and_smartbox(raw, expected):
    import telemetry

    tc = _load_collector()
    assert tc._scrub_driver_tag(raw) == expected

    # Testa även smartbox/telemetry.py _brand()
    _, _, rest = raw.partition("@")
    maker, _, model = rest.partition("#")
    brand = telemetry._brand({"entities": {"a": "sensor.x"}}, lambda _e: f"{maker}|{model}")
    expected_brand = "@" + expected.partition("@")[2]
    assert brand == expected_brand


def test_collector_excludes_shadow_and_suspect_from_fleet_avg(tmp_path, monkeypatch):
    import asyncio
    import datetime

    tc = _load_collector()
    monkeypatch.setattr(tc, "DB_PATH", str(tmp_path / "t.sqlite3"))
    monkeypatch.setattr(tc, "ADMINS", {})

    class _PostReq:
        def __init__(self, body):
            self._body = body
        async def json(self):
            return self._body

    class _GetReq:
        headers = {}
        cookies = {}
        client = type("C", (), {"host": "127.0.0.1"})()

    def send(hid, drivers, tm, sm, cur="SEK"):
        res = asyncio.run(tc.ingest_drivers(_PostReq({
            "house": hid, "version": "1.727", "drivers": drivers,
            "savings": {"month": 200, "month_days": 10, "total": 500, "since": "2026-11",
                        "currency": cur, "total_monthly": tm, "steering_monthly": sm, "days": 90},
        })))
        assert res["ok"] is True

    # 1. Skarpt normalt hus
    send("1111111111111111", ["mode:sharp", "heatpump:ha_entities@NIBE#S1256", "meter:ha@Tibber#Pulse"], 1000, 400)
    # 2. Skuggläge-hus (ska INTE räknas in i skarpa snittet)
    send("2222222222222222", ["mode:shadow", "battery:generic@Solis#S6", "meter:ha@Tibber#Pulse"], 6000, 1600)
    # 3. Skarpt hus med trasig elmätare (Forecast.Solar) -> savings_suspect=True
    send("3333333333333333", ["mode:sharp", "meter:ha@Forecast.Solar#public"], 25630, 10)
    # 4. Hus med personnamn & gatuadress -> ska saneras redan vid ingest
    send("4444444444444444", ["mode:sharp", "heatpump:ha_entities@F730#CU 3x400V Gategårdsvägen 44"], 800, 300)

    # Backdate first_seen så inget hus ser ut som en kort testkörning
    old_iso = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()
    with tc._db() as c:
        c.execute("UPDATE known_houses SET first_seen = ?", (old_iso,))

    data = asyncio.run(tc.stats(_GetReq()))
    sek = data["savings"]["SEK"]
    # Bara hus 1 (1000/400) och hus 4 (800/300) ska ingå i skarpa snittet
    assert sek["total_monthly_houses"] == 2
    assert sek["total_monthly_avg"] == 900
    assert sek["steering_monthly_houses"] == 2
    assert sek["steering_monthly_avg"] == 350

    by_meter = {tuple(h["devices"].get("meter", [])): h for h in data["houses"]}
    bad = by_meter[("ha@Forecast.Solar#public",)]
    assert bad["savings_suspect"] is True
    # Ingen gatuadress får finnas kvar i /api/stats
    assert "Gategårdsvägen" not in str(data)


def test_discovery_blocks_forecast_solar_and_phones_mowers():
    import discovery

    entities = [
        # Forecast.Solar som inte får väljas som elmätare eller solgivare
        {"e": "sensor.power_production_now", "n": "Estimated power production - now", "d": "dev_fs",
         "dn": "Forecast.Solar", "m": "Forecast.Solar", "mo": "public", "dc": "power", "u": "W", "st": "1200"},
        {"e": "sensor.forecast_solar_consumption", "n": "Power meter forecast", "d": "dev_fs",
         "dn": "Forecast.Solar", "m": "Forecast.Solar", "mo": "public", "dc": "power", "u": "W", "st": "1200"},
        # Robotgräsklippare Mammotion YUKA mini 600 (får inte bli elbil)
        {"e": "sensor.yuka_battery", "n": "Battery level", "d": "dev_yuka",
         "dn": "YUKA mini 600", "m": "Mammotion", "mo": "YUKA mini 600", "dc": "battery", "u": "%", "st": "90"},
        {"e": "device_tracker.yuka", "n": "YUKA tracker", "d": "dev_yuka",
         "dn": "YUKA mini 600", "m": "Mammotion", "mo": "YUKA mini 600", "dc": None, "u": None, "st": "home"},
        # Google Pixel 6a (får inte bli husbatteri eller elbil)
        {"e": "sensor.pixel_6a_battery_level", "n": "Battery level", "d": "dev_pix",
         "dn": "Pixel 6a", "m": "Google", "mo": "Pixel 6a", "dc": "battery", "u": "%", "st": "85"},
        {"e": "sensor.pixel_6a_battery_power", "n": "Battery power", "d": "dev_pix",
         "dn": "Pixel 6a", "m": "Google", "mo": "Pixel 6a", "dc": "power", "u": "W", "st": "5"},
    ]
    res = discovery.discover_house(entities)
    assert res["power_meter"] is None
    assert res["solar"] is None
    assert res["cars"] == []
    assert res["battery"] is None
