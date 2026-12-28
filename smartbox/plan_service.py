"""Planen framåt i klartext, på ett ställe (steg 6b av uppdelningen, docs/uppdelning/PLAN.md).

Appen (`/api/plan`), webben (`/api/plan`) och Core (som publicerar den i Core-API:t) räknade förut var och en ut samma sak ur databasen med nästan
identisk kod. Nu gör alla tre samma anrop. `compute` bygger ingen ny plan, den beskriver motorns (smartbox/plan_brief.py).
"""
from datetime import datetime
import os
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Stockholm")


def local_tz():
    try:
        import nordpool
        return nordpool.price_timezone()
    except Exception:
        return TZ


def load_prices(conn):
    """Dagens och morgondagens elpriser (kvartar) från midnatt lokal tid, som [(starttid, kr/kWh)]."""
    from local_sql import local_sql
    from sqlalchemy import text
    return conn.execute(text(local_sql(
        "SELECT time_start, sek_per_kwh FROM elpriser "
        "WHERE time_start >= date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__ "
        "ORDER BY time_start"))).fetchall()


def compute(conn, now=None):
    """Planen som {"headline", "items", "note", "solar_days", ...} (brief + solprognos), JSON-säker. `now` styr vad som räknas som framåt (standard: nu)."""
    import nordpool
    import away_recovery
    import plan_brief
    import house_config
    import hot_water_runtime
    import hot_water_status
    from sqlalchemy import text
    now = now or datetime.now(local_tz())
    prices = load_prices(conn)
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
    show_heat = True                     # okänd installation (configen går inte att läsa): som förut
    car_names = {}
    try:
        house = house_config.load_house_config(os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml"))
        show_heat = house_config.has_heat_pump(house)
        show_hot_water = hot_water_runtime.selected(house)
        # Bilens name till plan-headline (nattloop 2026-12-17: "Kia_optima"
        # när mounten inte nådde planvägen — namnet ska följa med härifrån,
        # och plan_brief gör id:t läsbart om configen ändå saknas).
        car_names = house_config.car_names(house)
    except Exception:
        show_hot_water = False
    water = None
    if show_hot_water:
        try:
            water = hot_water_status.read(conn, now.timestamp())
        except Exception:
            conn.rollback()
    cost = nordpool.cost_settings()
    brief = plan_brief.build_brief(now, [(r[0], float(r[1])) for r in prices if r[1] is not None],
                                   [tuple(r) for r in ev_rows], nordpool.calculate_day_strategy,
                                   int(ch[0]) if ch and ch[0] else 8, mode_row[0] if mode_row else None,
                                   battery_rows=[tuple(r) for r in bat_rows], currency=cost["currency"], symbol=cost["symbol"],
                                   hot_water=water, heat=show_heat, car_names=car_names,
                                   away=away_recovery.load_view(conn, now) if show_heat else None,
                                   comfort_below_price=nordpool.comfort_below_price() or None)
    return {**brief, "solar_days": sun}
