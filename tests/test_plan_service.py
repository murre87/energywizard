"""plan_service.compute ska ge exakt samma plan som den kod appen och webben hade var för sig (steg 6b), mot en riktig databas."""
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))
from conftest import DB_HOST  # noqa: E402

TZ = ZoneInfo("Europe/Stockholm")


def legacy_ewapp(conn, now):
    """Appens /api/plan som den var före steg 6b (kopierad ordagrant, så att den nya koden jämförs mot den gamla)."""
    import nordpool
    import plan_brief
    from local_sql import local_sql
    from sqlalchemy import text
    prices = conn.execute(text(
        local_sql("SELECT time_start, sek_per_kwh FROM elpriser "
                  "WHERE time_start >= date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__ "
                  "ORDER BY time_start"))).fetchall()
    try:
        ev_rows = conn.execute(text("SELECT car_id, t_slot, kw FROM ev_plan_slots")).fetchall()
    except Exception:
        conn.rollback()
        ev_rows = []
    bat_rows = plan_brief.load_battery_rows(conn)
    ch = conn.execute(text("SELECT cheap_hours_count FROM system_settings WHERE id = 1")).fetchone()
    mode_row = conn.execute(text("SELECT active_mode FROM sensor_log WHERE active_mode IS NOT NULL ORDER BY timestamp DESC LIMIT 1")).fetchone()
    try:
        import solar_days
        sun = solar_days.load(conn, now)
    except Exception:
        sun = None
    brief = plan_brief.build_brief(now, [(r[0], float(r[1])) for r in prices if r[1] is not None],
                                   [tuple(r) for r in ev_rows], nordpool.calculate_day_strategy,
                                   int(ch[0]) if ch and ch[0] else 8, mode_row[0] if mode_row else None, battery_rows=[tuple(r) for r in bat_rows],
                                   currency=nordpool.cost_settings()["currency"], symbol=nordpool.cost_settings()["symbol"])
    return {**brief, "solar_days": sun}


@pytest.fixture
def engine(db, smartbox):
    from sqlalchemy import create_engine, text
    eng = create_engine(f"postgresql+psycopg://postgres:test@{DB_HOST}/smartbox_test")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS system_settings (id INTEGER PRIMARY KEY, cheap_hours_count INTEGER)"))
        c.execute(text("CREATE TABLE IF NOT EXISTS ev_plan_slots (car_id TEXT, t_slot TIMESTAMP, kw DOUBLE PRECISION)"))
        c.execute(text("CREATE TABLE IF NOT EXISTS battery_plan_slots (t_slot TIMESTAMPTZ PRIMARY KEY, action TEXT, soc_pct DOUBLE PRECISION, "
                       "spot DOUBLE PRECISION, battery_kw DOUBLE PRECISION, grid_kw DOUBLE PRECISION, balance BOOLEAN)"))
        c.execute(text("TRUNCATE system_settings, ev_plan_slots, battery_plan_slots"))
        c.execute(text("INSERT INTO system_settings (id, cheap_hours_count) VALUES (1, 6)"))
    yield eng
    eng.dispose()


def seed(engine, ev=True, battery=True):
    from sqlalchemy import text
    day0 = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    with engine.begin() as c:
        for i in range(96 * 2):
            t = day0 + timedelta(minutes=15 * i)
            price = 0.4 + 1.6 * (0.5 + 0.5 * __import__("math").sin(i / 9.0))
            c.execute(text("INSERT INTO elpriser (time_start, sek_per_kwh) VALUES (:t, :p) ON CONFLICT DO NOTHING"), {"t": t, "p": price})
        c.execute(text("INSERT INTO sensor_log (timestamp, active_mode) VALUES (now(), 'CHEAP')"))
        now = datetime.now(TZ).replace(second=0, microsecond=0)
        if ev:
            for k in range(1, 9):
                c.execute(text("INSERT INTO ev_plan_slots (car_id, t_slot, kw) VALUES ('bil1', :t, 7.0)"),
                          {"t": (now + timedelta(minutes=15 * (k + 4))).replace(tzinfo=None)})
        if battery:
            for k in range(0, 24):
                c.execute(text("INSERT INTO battery_plan_slots (t_slot, action, soc_pct, spot, battery_kw, grid_kw, balance) "
                               "VALUES (:t, :a, :s, 1.0, :b, 0.5, false)"),
                          {"t": now + timedelta(minutes=15 * k), "a": "charge" if k < 8 else "idle", "s": 30 + k, "b": 3.0 if k < 8 else 0.0})


def test_nya_koden_ger_exakt_samma_plan_som_den_gamla(engine):
    import contracts
    import plan_service
    seed(engine)
    now = datetime.now(TZ)
    with engine.connect() as c:
        old = legacy_ewapp(c, now)
    with engine.connect() as c:
        new = plan_service.compute(c, now)
    assert new == old
    assert new["items"], "testdata ska ge en plan att jämföra"
    assert {i["kind"] for i in new["items"]} >= {"ev", "battery"}
    assert contracts.plain(new) == contracts.plain(old)                    # och samma efter JSON-rensningen som Core publicerar


def test_samma_utan_elbil_och_batteri(engine):
    import plan_service
    seed(engine, ev=False, battery=False)
    now = datetime.now(TZ)
    with engine.connect() as c:
        assert plan_service.compute(c, now) == legacy_ewapp(c, now)


def test_samma_utan_tabeller_för_elbil_och_batteriplan(engine):
    """Tabellerna kan saknas på en ny installation: planen ska då bara bli kortare, inte kasta."""
    from sqlalchemy import text
    import plan_service
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS ev_plan_slots"))
        c.execute(text("DROP TABLE IF EXISTS battery_plan_slots"))
    seed(engine, ev=False, battery=False)
    now = datetime.now(TZ)
    with engine.connect() as c:
        assert plan_service.compute(c, now) == legacy_ewapp(c, now)


def test_en_publicerad_plan_läses_tillbaka_lika_via_core_api(engine):
    """Hela vägen: räkna, publicera i Core-API:t, läs med klienten i skuggläge: lika."""
    import contracts
    import core_api
    import core_read
    import plan_service
    seed(engine)
    api = core_api.CoreApi("t" * 24, port=0).start()
    try:
        now = datetime.now(TZ)
        with engine.connect() as c:
            data = contracts.plain(plan_service.compute(c, now))
        data["computed_at"] = now.isoformat()                                  # som motorn publicerar
        api.publish("plan", data)
        env = {"EW_CORE_API_URL": f"http://127.0.0.1:{api.port}", "EW_CORE_API_TOKEN": "t" * 24, "EW_CORE_READ": "shadow"}
        core_read._stats.clear()

        def local(now=None):
            with engine.connect() as c:
                return plan_service.compute(c, now)
        out = core_read.serve("plan", "plan", local, plain=contracts.plain, env=env)
        assert out["items"] and core_read.stats("plan") == {"identical": 1}
        env["EW_CORE_READ"] = "on"
        served = core_read.serve("plan", "plan", local, plain=contracts.plain, env=env)
        assert served == {k: v for k, v in data.items() if k != "computed_at"}      # i läget på är det Core:s egen plan, utan metadata
        assert "computed_at" not in served and served["items"]
    finally:
        api.close()


@pytest.mark.parametrize("enabled,age_s", [(True, 0), (False, 0), (True, 91)])
def test_shared_plan_only_includes_fresh_opted_in_hot_water(engine, monkeypatch, enabled, age_s):
    import json
    from sqlalchemy import text
    import house_config
    import hot_water_status
    import plan_service

    seed(engine)
    now = datetime.now(TZ)
    stamp = now.timestamp()
    monkeypatch.setattr(house_config, "load_house_config", lambda _: {
        "heat_pump": {"enabled": True, "driver": "nibe_local", "hot_water_control": {"enabled": enabled}},
    })
    report = {"schema": 1, "state": "planned", "reported_at": stamp - age_s,
              "start": stamp + 900, "end": stamp + 1800, "deadline": stamp + 3600}
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS overrides (device TEXT PRIMARY KEY, mode TEXT, updated_at TIMESTAMPTZ)"))
        conn.execute(text("INSERT INTO overrides (device, mode) VALUES (:device, :mode) "
                          "ON CONFLICT (device) DO UPDATE SET mode=EXCLUDED.mode"),
                     {"device": hot_water_status.DEVICE, "mode": json.dumps(report)})
        plan = plan_service.compute(conn, now)
        assert any(item["kind"] == "hot_water" for item in plan["items"]) == (enabled and age_s == 0)
        conn.execute(text("DELETE FROM overrides WHERE device=:device"), {"device": hot_water_status.DEVICE})


@pytest.mark.parametrize("cfg,has_heat", [
    ({"heat_pump": {"enabled": False}}, False),
    ({"heat_pump": {"enabled": True, "driver": "generic_climate"}}, True),
])
def test_utan_varmepump_varken_varmeperioder_i_planen_eller_i_klockan(engine, monkeypatch, cfg, has_heat):
    """Installation utan värmepump: planen visade 'Värmen sänks' och klockan 'Värmen sänkt' fast ingen pump finns.
    Med värmepump är båda som förut."""
    import house_config
    import plan_clock
    import plan_service
    seed(engine, ev=False, battery=False)
    monkeypatch.setattr(house_config, "load_house_config", lambda _: cfg)
    now = datetime.now(TZ)
    with engine.connect() as c:
        plan = plan_service.compute(c, now)
    with engine.connect() as c:
        clock = plan_clock.load(c, now)
    assert any(i["kind"] == "heat" for i in plan["items"]) is has_heat
    assert bool(plan["note"]) is has_heat
    assert clock["slots"], "testdata ska ge en klocka"
    assert any(s["heat"] for s in clock["slots"]) is has_heat


def test_klockan_visar_varmen_som_forut_nar_configen_inte_gar_att_lasa(engine, monkeypatch):
    import house_config
    import plan_clock
    seed(engine, ev=False, battery=False)

    def broken(_):
        raise OSError("ingen config")
    monkeypatch.setattr(house_config, "load_house_config", broken)
    with engine.connect() as c:
        clock = plan_clock.load(c, datetime.now(TZ))
    assert any(s["heat"] for s in clock["slots"])
