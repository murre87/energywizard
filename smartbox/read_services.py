"""Delade lästjänster för webben, mobilappen och Core-API:t (steg 6b2 av uppdelningen).

Samlar besparingskortet (`compute_savings`), husets realtidsflöde (`compute_flow`) och
planklockan (`compute_planclock`) på ett ställe så att `webdashboard/app.py`, `ewapp/app.py`
och `smartbox/main.py` inte duplicerar databasfrågor, tidszonshantering eller formattering.
"""
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

_DEFAULT_TZ = ZoneInfo("Europe/Stockholm")


def local_tz():
    """Installationens lokala tidszon (från nordpool.price_timezone), med svensk tid som reserv."""
    try:
        import nordpool
        return nordpool.price_timezone()
    except Exception:
        return _DEFAULT_TZ


def compute_savings(conn, now=None, include_days=True):
    """Besparingskortet: Idag / 7 dagar / Månad / Totalt + total nytta sedan start."""
    import nordpool
    import savings
    now = now or datetime.now(local_tz())
    today = now.date().isoformat()
    rows = savings.daily_rows(conn, days=40)
    everything, benefit = savings.cached(conn, today)
    out = {
        "ok": True,
        "today": today,
        "periods": savings.present_periods(
            savings.summarize_periods(rows, today, everything),
            today,
            nordpool.cost_settings(),
            now,
        ),
        "benefit": benefit,
    }
    try:
        import hindsight
        out["hindsight"] = hindsight.compute(conn, days=30)
    except Exception:
        out["hindsight"] = None
    if include_days:
        out["days"] = rows[-31:]
        # Netto-snittpris per period (köpt kr inkl. avgifter − sålt kr) / köpta kWh,
        # samma formel som Ekonomi-sidan i wd. Totalt ur cachen (None tills bakgrundstråden
        # fyllt den, då saknas perioden "all" i stället för att blockera).
        out["money"] = savings.money_periods(
            savings.money_rows(conn, days=40), today, savings.money_cached())
    return out


def compute_flow(conn, house_config_path=None, include_battery_plan=False, ts_slice=(0, 16), now=None):
    """Husets levande effektflöde (live_flow.py) ur senaste sensor_log-raden."""
    from local_sql import local_sql
    from sqlalchemy import text
    import house_config
    import live_flow
    import plan_brief

    row = conn.execute(text(local_sql(
        "SELECT *, timestamp AT TIME ZONE __EW_TIMEZONE__ AS sthlm_time FROM sensor_log "
        "ORDER BY timestamp DESC LIMIT 1"
    ))).mappings().first()
    if row is None:
        return {"ok": False, "error": "Ingen data i sensor_log än"}
    row = dict(row)
    pump_w = live_flow.latest_pump_w(conn)
    manual = live_flow.manual_charge_cars(conn)
    battery_rows = (
        plan_brief.load_battery_rows(conn)
        if include_battery_plan and row.get("battery_soc") is not None
        else []
    )
    try:
        items = json.loads(row.get("decision_summary") or "[]")
    except (TypeError, ValueError):
        items = []
    try:
        hc = house_config.load_house_config(
            house_config_path or os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")
        )
    except Exception:
        hc = {}
    cars, has_spa, _heat = live_flow.house_parts(hc)
    nodes = live_flow.nodes(
        row,
        items if isinstance(items, list) else [],
        cars=cars,
        has_spa=has_spa,
        pump_w=pump_w,
        manual_cars=manual,
    )
    ts_str = str(row.get("sthlm_time") or "")
    out = {"ok": True, "ts": ts_str[ts_slice[0]:ts_slice[1]], **nodes}
    if include_battery_plan:
        ref = now or datetime.now(local_tz())
        battery_plan = plan_brief.battery_items(battery_rows, ref)
        next_export = next((item for item in battery_plan if item["action"] == "export"), None)
        upcoming = battery_plan[:1]
        if next_export and next_export not in upcoming:
            upcoming.append(next_export)
        out["battery_plan"] = upcoming
    return out, row


def compute_planclock(conn, cars):
    """Den dragbara planklockan: en rad per kvart 24 h framåt (plan_clock.py)."""
    import plan_clock
    return plan_clock.load(conn, cars=cars)


def compute_why(conn, hours=24, max_changes=8):
    """Varför gjorde huset så här? Nuvarande beslut per enhet + senaste
    beslutsväxlingarna ur sensor_log (decision_summary, motorns egen text).
    Skuggläge markeras ärligt: besluten simuleras, inget skickas skarpt."""
    from local_sql import local_sql
    from sqlalchemy import text
    rows = conn.execute(text(local_sql(
        "SELECT timestamp AT TIME ZONE __EW_TIMEZONE__ AS ts, decision_summary, active_decision "
        "FROM sensor_log WHERE decision_summary IS NOT NULL "
        "AND timestamp >= now() - make_interval(hours => :h) ORDER BY timestamp DESC LIMIT 3000"
    )), {"h": int(hours)}).fetchall()
    def items(raw):
        try:
            v = json.loads(raw or "[]")
            return v if isinstance(v, list) else []
        except (TypeError, ValueError):
            return []
    current, changes, seen = [], [], None
    for ts, raw, _active in rows:
        cur = items(raw)
        key = json.dumps(cur, ensure_ascii=False, sort_keys=True)
        if seen is None:
            current, seen = cur, key
            continue
        if key != seen:
            # Växlingen skedde vid raden före (nyare) den här; tiden är den
            # äldre radens slut, visad som ungefärlig start för nya beslutet.
            changes.append({"at": ts.isoformat() if hasattr(ts, "isoformat") else str(ts),
                            "items": json.loads(seen)})
            seen = key
            if len(changes) >= max_changes:
                break
    shadow = False
    try:
        import shadow as _shadow
        shadow = bool(_shadow.active())
    except Exception:
        pass
    return {"ok": True, "shadow": shadow, "current": current, "changes": changes}
