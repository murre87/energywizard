"""#562: /api/economy gav "Internal server error" för alla på 1.2.118 eller senare. Raden som tar fram dagens datum anropade
local_sql.installation_timezone(), men local_sql är importerad som funktionen, inte modulen. Endast databasen och
besparingsberäkningarna ersätts här; allt annat i svaret byggs på riktigt, så en sådan miss syns."""
import asyncio
import importlib
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webdashboard"))
sys.path.insert(0, str(ROOT / "smartbox"))


def _app():
    for k, v in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"), ("POSTGRES_DB", "d")):
        os.environ.setdefault(k, v)
    sys.modules.pop("app", None)
    cwd = os.getcwd()
    os.chdir(ROOT / "webdashboard")
    try:
        return importlib.import_module("app")
    finally:
        os.chdir(cwd)


def test_ekonomisidans_api_bygger_svaret(monkeypatch):
    mod = _app()
    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = []
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    mod.ENGINE = engine
    monkeypatch.setattr(mod, "_latest_row", lambda c: {"price": 1.5})
    monkeypatch.setattr(mod, "_price_24h", lambda c: None)
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import savings
    monkeypatch.setattr(savings, "money_rows", lambda c, days=40: [])
    monkeypatch.setattr(savings, "daily_rows", lambda c, days=40: [])
    # Pengarna sedan start läses i en bakgrundstråd (savings.cached) och sidan visar det som är cachat. Fyll cachen så att testet inte beror på tråden.
    now_t = time.time()
    today = datetime.now(ZoneInfo("Europe/Stockholm")).date().isoformat()
    monkeypatch.setattr(savings, "_money_cache", {"t": now_t, "day": today, "val": dict(savings._money_total([]), since=None)})
    monkeypatch.setattr(savings, "_all_cache", {"t": now_t, "day": today, "val": dict(savings._summary([]), since=None)})
    monkeypatch.setattr(savings, "_benefit_cache", {"t": now_t, "day": today, "val": {"items": [{"key": "timing", "kr": 0, "kwh": 0}], "total_kr": 0, "days": 0}})
    monkeypatch.setattr(savings, "_hist_cache", {"t": now_t, "day": today, "money": [], "timing": []})
    monkeypatch.setattr(savings, "_support_cache", {"t": now_t, "day": today, "val": {"na": True}})
    monkeypatch.setattr(savings, "_refresh", {"running": False})
    out = asyncio.run(mod.api_economy())
    assert out["ok"] is True and out["price"] == 1.5 and "money" in out and "timing" in out
    assert out["money"]["all"]["days"] == 0 and out["money"]["all"]["since"] is None
    assert "all" in out["timing"]
    assert out["history"]["months"] == [] and out["history"]["years"] == []      # månader och år fylls av bakgrundstråden (pending tills den är klar)


def test_ingen_modulattribut_pa_funktionen_local_sql():
    """local_sql är funktionen: ingenting ska anropa attribut på den (det var felet)."""
    for f in ("webdashboard/app.py", "ewapp/app.py", "smartbox/main.py"):
        assert "local_sql.installation_timezone" not in (ROOT / f).read_text(encoding="utf-8"), f


def test_electricity_support_uses_one_window_and_leaves_bill_totals_separate(monkeypatch):
    import electricity_support

    mod = _app()
    engine = MagicMock()
    monkeypatch.setattr(mod, "ENGINE", engine)
    monkeypatch.setattr(electricity_support, "eligible_area", lambda *a: None)
    assert mod.api_electricity_support() == {"available": False, "rule": electricity_support.DEFAULT_RULE}
    engine.connect.assert_not_called()

    windows = {}

    def grid_import(conn, start, end):
        windows["import"] = (start, end)
        return 6000, 0.8

    def spot_average(area, start, end):
        assert area == "SE4"
        windows["spot"] = (start, end)
        return 1.75

    monkeypatch.setattr(electricity_support, "eligible_area", lambda *a: "SE4")
    monkeypatch.setattr(electricity_support, "grid_import", grid_import)
    monkeypatch.setattr(electricity_support, "spot_average", spot_average)
    assert mod.api_electricity_support() == {
        "available": True, "spot_average": 1.75, "imported_kwh": 6000, "coverage": 0.8, "estimate_kr": 1125,
        "rule": electricity_support.DEFAULT_RULE,
    }
    assert windows["import"] == windows["spot"]


def test_arbitrage_switches_are_owner_writable_and_validated(monkeypatch):
    mod = _app()
    store = {}
    monkeypatch.setattr(mod.ew_settings, "update", lambda **values: store.update(values))
    monkeypatch.setattr(mod.ew_settings, "get", lambda key: store.get(key))
    request = MagicMock()
    request.json = lambda: None
    monkeypatch.setattr(mod.AUTH, "session", lambda request: ("guest", "guest"))
    assert asyncio.run(mod.save_arbitrage_settings(request)).status_code == 403
    assert store == {}
    monkeypatch.setattr(mod.AUTH, "session", lambda request: ("owner", "owner"))
    assert mod.api_arbitrage_preview(request)["enabled"] is False

    async def body():
        return {"enabled": True, "mode": "invalid"}

    request.json = body
    assert asyncio.run(mod.save_arbitrage_settings(request)).status_code == 400

    async def selected():
        return {"enabled": True, "mode": "support"}

    request.json = selected
    assert asyncio.run(mod.save_arbitrage_settings(request)) == {"ok": True}
    assert store == {"arbitrage_preview": {"enabled": True, "mode": "support"}}


def test_arbitrage_support_mode_falls_back_outside_support_months(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import electricity_support

    mod = _app()
    request = MagicMock()
    monkeypatch.setattr(mod.AUTH, "session", lambda request: ("owner", "owner"))
    monkeypatch.setattr(mod.ew_settings, "get", lambda key: {"enabled": True, "mode": "support"} if key == "arbitrage_preview" else None)
    monkeypatch.setattr(mod, "_ev_house_cfg", lambda: {"battery": {"enabled": True, "control": "styr", "cycle_cost": 0.70}})
    price_time = datetime(2026, 7, 1, tzinfo=timezone.utc)
    quarter = timedelta(minutes=15)
    conn = MagicMock()
    conn.execute.return_value.all.return_value = [
        (price_time, price_time + quarter, 1.0),
        (price_time + quarter, price_time + 2 * quarter, 5.0),
    ]
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    monkeypatch.setattr(mod, "ENGINE", engine)
    monkeypatch.setattr(electricity_support, "eligible_area", lambda *args: None)
    price_fetch = MagicMock()
    monkeypatch.setattr(electricity_support, "spot_average", price_fetch)
    result = mod.api_arbitrage_preview(request)
    assert result["credit_status"] == "outside_period"
    assert result["pair"]["margin_with_credit"] is None
    assert round(result["pair"]["wear_kr"], 2) == 0.63
    price_fetch.assert_not_called()


def test_live_support_switch_is_separate_owner_only_and_defaults_off(monkeypatch):
    mod = _app()
    store = {}
    monkeypatch.setattr(mod.ew_settings, "load", lambda: dict(store))
    monkeypatch.setattr(mod.ew_settings, "update", lambda **values: store.update(values))
    monkeypatch.setattr(mod.house_config, "load_house_config", lambda path: {})
    request = MagicMock()
    assert asyncio.run(mod.api_battery_plan_settings())["support_arbitrage"] is False

    async def selected():
        return {"support_arbitrage": True}

    request.json = selected
    monkeypatch.setattr(mod.AUTH, "session", lambda r: ("guest", "guest"))
    assert asyncio.run(mod.api_battery_plan_settings_save(request)).status_code == 403
    monkeypatch.setattr(mod.AUTH, "session", lambda r: ("owner", "owner"))
    assert asyncio.run(mod.api_battery_plan_settings_save(request))["ok"]
    assert store == {"battery_support_arbitrage": True}
    assert asyncio.run(mod.api_battery_plan_settings())["support_arbitrage"] is True


def test_elstod_ligger_pa_sparat_och_inte_pa_rakningen(monkeypatch):
    """#606: månad och totalt får stödets kronor. Köpt, sålt och netto är elräkningen och rörs inte."""
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import savings

    mod = _app()
    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = []
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = conn
    mod.ENGINE = engine
    monkeypatch.setattr(mod, "_latest_row", lambda c: {"price": 1.5})
    monkeypatch.setattr(mod, "_price_24h", lambda c: None)
    monkeypatch.setattr(savings, "money_rows", lambda c, days=40: [])
    monkeypatch.setattr(savings, "daily_rows", lambda c, days=40: [])
    now_t = time.time()
    today = datetime.now(ZoneInfo("Europe/Stockholm")).date().isoformat()
    monkeypatch.setattr(savings, "_money_cache", {"t": now_t, "day": today, "val": dict(savings._money_total([]), since=None)})
    monkeypatch.setattr(savings, "_all_cache", {"t": now_t, "day": today, "val": {"saved_kr": 12.0, "kwh": 10, "paid_kr": 80, "pct": 10, "days": 2, "since": "2026-11-01"}})
    monkeypatch.setattr(savings, "_benefit_cache", {"t": now_t, "day": today, "val": {"items": [], "total_kr": 12, "days": 2}})
    monkeypatch.setattr(savings, "_hist_cache", {"t": now_t, "day": today, "money": [
        {"day": "2026-11-02", "bought_kwh": 1, "cost": 2, "sold_kwh": 0, "income": 0, "net": 2}], "timing": []})
    monkeypatch.setattr(savings, "_support_cache", {"t": now_t, "day": today, "val": {
        "na": False, "partial": False, "pending": True, "kr": 450.0, "kwh": 2000.0, "month_kr": 225.0,
        "by_month": {"2026-11": 225.0, "2026-12": None}}})
    monkeypatch.setattr(savings, "_refresh", {"running": False})
    out = asyncio.run(mod.api_economy())
    assert out["money"]["month"]["net"] == 0 and out["money"]["all"]["net"] == 0
    assert out["timing"]["month"]["saved_kr"] == 0 and out["timing"]["month"]["support_kr"] == 225
    assert out["timing"]["all"]["saved_kr"] == 12 and out["timing"]["all"]["support_kr"] == 450
    assert "support_kr" not in out["timing"]["today"] and "support_kr" not in out["timing"]["week"]
    assert out["timing"]["support_pending"] is True
    months = {b["key"]: b for b in out["history"]["months"]}
    if "2026-11" in months:
        assert months["2026-11"]["timing"]["support_kr"] == 225
    if "2026-12" in months:
        assert months["2026-12"]["timing"].get("support_kr") is None
        assert months["2026-12"]["timing"]["support_pending"] is True
