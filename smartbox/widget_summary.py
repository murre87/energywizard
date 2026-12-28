"""Kompakt sammanfattning för `/api/widget/summary` (#785, #786).

Återanvänder `read_services` när det finns tillgängligt och uppfyller
`contracts/widget-summary.schema.json` (v1) strikt.
"""
from datetime import datetime
import os
import re

SCHEMA_VERSION = 1
_MODE = {"CHEAP": "C", "EXPENSIVE": "E"}


def _num(v, digits=2):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, digits) if f == f and abs(f) != float("inf") else None


def _int_or_none(v):
    n = _num(v, 0)
    return None if n is None else int(n)


def _epoch(iso):
    try:
        return int(datetime.fromisoformat(str(iso)).timestamp())
    except (TypeError, ValueError):
        return None


def _soc_from_detail(detail):
    m = re.search(r"(\d+)\s*%", str(detail or ""))
    return max(0, min(100, int(m.group(1)))) if m else None


def _slots(planclock):
    rows = []
    for s in (planclock or {}).get("slots", []) or []:
        t = _epoch(s.get("t"))
        if t is None:
            continue
        rows.append([t, _num(s.get("price"), 3), _num(s.get("spot"), 3), _MODE.get(s.get("heat"), ""), _int_or_none(s.get("soc"))])
    return rows


def _windows(planclock):
    out = {}
    for s in (planclock or {}).get("slots", []) or []:
        t = _epoch(s.get("t"))
        ev = s.get("ev") or {}
        if t is None or not isinstance(ev, dict):
            continue
        for car, kwv in ev.items():
            k = _num(kwv, 2)
            if not k or k <= 0.05:
                continue
            wins = out.setdefault(car, [])
            if wins and wins[-1][1] == t:
                wins[-1][1] = t + 900
                wins[-1][2] = max(wins[-1][2], k)
            else:
                wins.append([t, t + 900, k])
    return out


def _node_by_key(flow, key):
    for n in (flow or {}).get("nodes") or []:
        if n.get("key") == key:
            return n
    return None


def _price_level(mode, slots, current_price):
    if mode == "C":
        return "cheap"
    if mode == "E":
        return "expensive"
    if current_price is None:
        return "unknown"
    prices = sorted(q[1] for q in slots if len(q) > 1 and q[1] is not None)
    if not prices:
        return "unknown"
    if current_price <= prices[len(prices) // 3]:
        return "cheap"
    if current_price >= prices[2 * len(prices) // 3]:
        return "expensive"
    return "normal"


def build_summary(
    flow,
    planclock,
    *,
    now=None,
    currency="SEK",
    unit="kr",
    savings_periods=None,
    cars_extra=None,
    role="owner",
):
    """Ren byggfunktion utan DB-I/O. Matchar `contracts/widget-summary.schema.json`."""
    now = now or datetime.now().astimezone()
    clean_role = role if role in ("owner", "family", "guest") else "guest"
    slots = _slots(planclock)
    t_now = int(now.timestamp())
    cur = None
    for q in slots:
        if q[0] <= t_now:
            cur = q

    price_now = cur[1] if cur else None
    price_spot = cur[2] if cur else None
    price_mode = cur[3] if cur and cur[3] in ("C", "E") else ""
    price_block = {
        "now": _num(price_now, 3),
        "spot": _num(price_spot, 3),
        "mode": price_mode,
        "level": _price_level(price_mode, slots, price_now),
    }

    sol_node = _node_by_key(flow, "sol")
    grid_node = _node_by_key(flow, "nat")
    house_node = _node_by_key(flow, "hus")
    bat_node = _node_by_key(flow, "batteri")
    ev_nodes = [n for n in (flow or {}).get("nodes") or [] if str(n.get("key") or "").startswith("ev_")]
    ev_watts = [_int_or_none(n.get("w")) for n in ev_nodes if _int_or_none(n.get("w")) is not None]
    ev_total_w = sum(ev_watts) if ev_watts else (0 if ev_nodes else None)

    bat_soc = _soc_from_detail((bat_node or {}).get("detail"))
    if bat_soc is None and cur and cur[4] is not None:
        bat_soc = max(0, min(100, int(cur[4])))

    flow_block = {
        "solar_w": _int_or_none((sol_node or {}).get("w")),
        "grid_w": _int_or_none((grid_node or {}).get("w")),
        "house_w": _int_or_none((house_node or {}).get("w")),
        "battery_w": _int_or_none((bat_node or {}).get("w")),
        "battery_soc": bat_soc,
        "ev_w": ev_total_w,
    }

    savings_block = None
    if clean_role != "guest" and isinstance(savings_periods, dict):
        today_p = savings_periods.get("today") or {}
        month_p = savings_periods.get("month") or {}
        today_kr = _num(today_p.get("saved_kr"), 1)
        month_kr = _num(month_p.get("saved_kr"), 1)
        pct = _num(month_p.get("pct") if month_p.get("pct") is not None else today_p.get("pct"), 1)
        if any(v is not None for v in (today_kr, month_kr, pct)):
            savings_block = {"today_kr": today_kr, "month_kr": month_kr, "pct": pct}

    windows = _windows(planclock)
    extra_by_id = {c["key"]: c for c in (cars_extra or []) if isinstance(c, dict) and c.get("key")}
    seen_ids = set()
    cars_out = []

    for n in ev_nodes:
        cid = str(n.get("key"))[3:]
        if not cid:
            continue
        seen_ids.add(cid)
        ex = extra_by_id.get(cid) or {}
        w_val = _num(n.get("w"), 0)
        power_kw = _num(ex.get("power_kw"), 1) if ex.get("power_kw") is not None else (
            None if w_val is None else round(w_val / 1000.0, 1)
        )
        soc = ex.get("soc") if ex.get("soc") is not None else _soc_from_detail(n.get("detail"))
        soc_int = None if soc is None else max(0, min(100, int(round(float(soc)))))
        win = windows.get(cid) or []
        nxt = next((w for w in win if w[1] > t_now), None)
        mode = ex.get("mode") if ex.get("mode") in ("auto", "manual", "hold") else "auto"
        cars_out.append(
            {
                "id": cid,
                "name": str(ex.get("name") or n.get("label") or cid.capitalize()),
                "soc": soc_int,
                "charging": bool(ex.get("charging") if "charging" in ex else n.get("active")),
                "plugged": bool(ex.get("plugged") if "plugged" in ex else n.get("active")),
                "power_kw": power_kw,
                "mode": mode,
                "next_start": int(nxt[0]) if nxt else None,
                "next_end": int(nxt[1]) if nxt else None,
            }
        )

    for cid, ex in extra_by_id.items():
        if cid in seen_ids:
            continue
        win = windows.get(cid) or []
        nxt = next((w for w in win if w[1] > t_now), None)
        soc = ex.get("soc")
        soc_int = None if soc is None else max(0, min(100, int(round(float(soc)))))
        mode = ex.get("mode") if ex.get("mode") in ("auto", "manual", "hold") else "auto"
        cars_out.append(
            {
                "id": cid,
                "name": str(ex.get("name") or cid.capitalize()),
                "soc": soc_int,
                "charging": bool(ex.get("charging", False)),
                "plugged": bool(ex.get("plugged", False)),
                "power_kw": _num(ex.get("power_kw"), 1),
                "mode": mode,
                "next_start": int(nxt[0]) if nxt else None,
                "next_end": int(nxt[1]) if nxt else None,
            }
        )

    why_map = (flow or {}).get("why") or {}
    summary_text = next((str(v).strip()[:240] for v in why_map.values() if str(v or "").strip()), None)

    car_names = {c["id"]: c["name"] for c in cars_out}
    price_bars = _build_price_bars(slots, t_now)
    best_window = _build_best_window(slots, t_now, price_now)
    runs_out = _build_planned_runs(planclock, t_now, car_names)

    return {
        "ok": True,
        "v": SCHEMA_VERSION,
        "ts": now.isoformat(timespec="seconds"),
        "currency": str(currency or "SEK")[:8],
        "unit": str(unit or "kr")[:8],
        "role": clean_role,
        "price": price_block,
        "flow": flow_block,
        "savings": savings_block,
        "cars": cars_out,
        "price_bars": price_bars,
        "best_window": best_window,
        "runs": runs_out,
        "summary": summary_text,
    }


def _build_price_bars(slots, t_now):
    """Slår ihop kvartspriser till upp till 24 timstaplar för prisgraf-widgeten."""
    buckets = {}
    modes = {}
    for t, p, sp, mode, _soc in slots:
        if p is None and sp is None:
            continue
        hr = t - (t % 3600)
        b = buckets.setdefault(hr, [[], []])
        if p is not None:
            b[0].append(p)
        if sp is not None:
            b[1].append(sp)
        if mode in ("C", "E") and hr not in modes:
            modes[hr] = mode
    now_hr = t_now - (t_now % 3600)
    out = []
    for hr in sorted(buckets)[:24]:
        ps, sps = buckets[hr]
        avg_p = _num(sum(ps) / len(ps), 3) if ps else None
        avg_sp = _num(sum(sps) / len(sps), 3) if sps else None
        lvl = _price_level(modes.get(hr, ""), slots, avg_p if avg_p is not None else avg_sp)
        out.append({
            "t": int(hr),
            "p": avg_p,
            "spot": avg_sp,
            "lvl": lvl,
            "now": bool(hr == now_hr),
        })
    return out


def _build_best_window(slots, t_now, price_now):
    """Billigaste sammanhängande 2 h-fönstret de närmaste 18 timmarna."""
    valid = [q for q in slots if q[0] >= t_now - 900 and q[0] <= t_now + 18 * 3600 and q[1] is not None]
    if len(valid) < 2:
        return None
    step_s = valid[1][0] - valid[0][0]
    span = 8 if step_s <= 900 else 2
    if len(valid) < span:
        span = len(valid)
    best = None
    for i in range(len(valid) - span + 1):
        chunk = valid[i:i + span]
        if chunk[-1][0] - chunk[0][0] > 7200:
            continue
        avg_p = sum(x[1] for x in chunk) / len(chunk)
        sp_vals = [x[2] for x in chunk if x[2] is not None]
        avg_sp = (sum(sp_vals) / len(sp_vals)) if sp_vals else None
        if best is None or avg_p < best[0]:
            end_t = chunk[-1][0] + (900 if step_s <= 900 else 3600)
            best = (avg_p, avg_sp, int(chunk[0][0]), int(end_t))
    if best is None:
        return None
    avg_p, avg_sp, st, en = best
    pct = None
    if price_now is not None and price_now > 0.01 and avg_p < price_now:
        pct = max(0, min(100, int(round((1.0 - avg_p / price_now) * 100))))
    return {
        "start": st,
        "end": en,
        "avg_price": _num(avg_p, 3),
        "avg_spot": _num(avg_sp, 3),
        "pct_below_now": pct,
    }


def _build_planned_runs(planclock, t_now, car_names):
    """Kommande planerade körningar (12 h framåt) ur planclock-kvartarna - aldrig påhittat."""
    raw_slots = (planclock or {}).get("slots") or []
    if not raw_slots:
        return []
    horizon_end = t_now + 12 * 3600
    parsed = []
    for s in raw_slots:
        t = _epoch(s.get("t"))
        if t is None or t + 900 <= t_now or t >= horizon_end:
            continue
        parsed.append((t, s))
    if not parsed:
        return []
    step_s = parsed[1][0] - parsed[0][0] if len(parsed) > 1 and (parsed[1][0] - parsed[0][0]) in (900, 1800, 3600) else 900

    tracks = {}

    def add_slot(key, kind, label, t):
        wins = tracks.setdefault(key, [])
        if wins and wins[-1][3] == t:
            wins[-1][3] = t + step_s
        else:
            wins.append([kind, label[:80], int(t), int(t + step_s)])

    for t, s in parsed:
        if s.get("hw") is True:
            add_slot("hw", "hw", "Varmvatten", t)
        if s.get("bat") == "charge":
            add_slot("bat_charge", "bat_charge", "Ladda batteri", t)
        ev = s.get("ev")
        if isinstance(ev, dict):
            for cid, kwv in ev.items():
                k = _num(kwv, 2)
                if k and k > 0.05:
                    add_slot(f"ev:{cid}", "ev", str(car_names.get(cid) or cid.capitalize()), t)
        if s.get("heat") == "CHEAP":
            add_slot("heat", "heat", "Förvärm hus", t)
        if s.get("spa") is True:
            add_slot("spa", "spa", "Spabad", t)
        if s.get("disk") is True:
            add_slot("disk", "disk", "Disk/tvätt", t)
        if s.get("bat") in ("discharge", "export"):
            add_slot("bat_use", "bat_use", "Använd batteri", t)

    merged = []
    for key, wins in tracks.items():
        for kind, label, st, en in wins:
            # Hoppa över ett värmeläge som ligger konstant på hela 12 h-fönstret (ingen urskiljbar körning).
            if kind == "heat" and (en - st) >= 10 * 3600:
                continue
            merged.append({"kind": kind, "label": label, "start": st, "end": en})

    merged.sort(key=lambda r: (r["start"], r["end"]))
    return merged[:6]


def load_widget_summary(conn, *, house_config_path=None, role="owner", now=None, cars_extra=None):
    """Hämtar flöde, planklocka och besparing via `read_services` och returnerar widget-JSON."""
    import house_config
    import nordpool
    import read_services

    tz = read_services.local_tz()
    now = now or datetime.now(tz)
    hc_path = house_config_path or os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")
    try:
        hc = house_config.load_house_config(hc_path)
    except Exception:
        hc = {}

    flow = {}
    try:
        res = read_services.compute_flow(conn, house_config_path=hc_path, include_battery_plan=False, now=now)
        if isinstance(res, tuple):
            flow = res[0]
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass

    cars_cfg = [{"id": x.get("id"), "name": x.get("name")} for x in (hc.get("evs") or []) if x.get("id")]
    planclock = {}
    try:
        planclock = read_services.compute_planclock(conn, cars=cars_cfg)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass

    savings_periods = None
    if role != "guest":
        try:
            sav = read_services.compute_savings(conn, now=now, include_days=False)
            savings_periods = sav.get("periods") if isinstance(sav, dict) else None
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass

    try:
        cost = nordpool.cost_settings()
    except Exception:
        cost = {"currency": "SEK", "symbol": "kr"}

    return build_summary(
        flow,
        planclock,
        now=now,
        currency=cost.get("currency", "SEK"),
        unit=cost.get("symbol", "kr"),
        savings_periods=savings_periods,
        cars_extra=cars_extra,
        role=role,
    )
