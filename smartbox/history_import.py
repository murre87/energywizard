"""Historik dag 1 ur Home Assistants långtidsstatistik (#1020).

En ny installation har ingen egen logg. Home Assistant har ofta redan
månader av timstatistik för nätimporten (energipanelen), så översikten kan
visa husets förbrukning direkt i stället för efter 30 dygn.

Bara läsning. Sensorn tas ur energipanelens val (flow_from.stat_energy_from).
Saknas nätimport i panelen används Tibber Pulse ackumulerade förbrukning när
Home Assistant har exakt en sådan statistikserie (#1020). Flera Pulse-mätare
gissas inte. Timsensorn som nollställs varje timme räknas inte. Enheten tas
ur statistikens metadata (charger_history.read_statistics). Allt märks som
importerad historik, och inga kronor räknas ut här: förbrukningen är
uppmätt, besparing är det inte.
"""

import json
import re
from datetime import datetime, timedelta, timezone

import charger_history

DAYS = 30
MIN_FULL_DAYS = 3
_CACHE: dict = {}
_TTL_S = 3600
# Livstidssumman, inte aktuell timme (den nollställs och ger negativ change).
_TIBBER_TOTAL = re.compile(
    r"^sensor\.[A-Za-z0-9_\-]+_(?:ackumulerad_forbrukning|accumulated_consumption)$")


def tibber_import_ids(listed) -> list[str]:
    """Tibber Pulse livstidssummor ur recorder/list_statistic_ids."""
    out = []
    for row in listed or []:
        if not isinstance(row, dict):
            continue
        sid = row.get("statistic_id")
        unit = row.get("unit_of_measurement") or row.get("statistics_unit_of_measurement")
        if not isinstance(sid, str) or not _TIBBER_TOTAL.match(sid):
            continue
        if row.get("has_sum") is False or unit not in charger_history._FACTOR:
            continue
        if row.get("source") not in (None, "recorder"):
            continue
        if sid not in out:
            out.append(sid)
    return out


def list_statistic_ids(*, url, token, connect):
    """Metadata från recorder/list_statistic_ids. Token stannar i auth-ramen."""
    if not url or not token:
        raise charger_history.HistoryError("statistik")
    ws = connect(url)
    try:
        hello = json.loads(ws.recv())
        if not isinstance(hello, dict) or hello.get("type") != "auth_required":
            raise charger_history.HistoryError("statistik")
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        auth = json.loads(ws.recv())
        if not isinstance(auth, dict) or auth.get("type") != "auth_ok":
            raise charger_history.HistoryError("statistik")
        ws.send(json.dumps({"id": 1, "type": "recorder/list_statistic_ids"}))
        listed = charger_history._recv_result(ws, 1) or []
        return listed if isinstance(listed, list) else []
    finally:
        try:
            ws.close()
        except Exception:
            pass


def grid_import_ids(prefs) -> list[str]:
    """Nätimportens statistik-id:n ur energy/get_prefs, i panelens ordning."""
    out = []
    if not isinstance(prefs, dict):
        return out
    for source in prefs.get("energy_sources") or []:
        if not isinstance(source, dict) or source.get("type") != "grid":
            continue
        flows = source.get("flow_from") or []
        # Nyare Home Assistant har stat_energy_from direkt på nätkällan.
        flows = list(flows) + [source]
        for flow in flows:
            sid = (flow or {}).get("stat_energy_from") if isinstance(flow, dict) else None
            if isinstance(sid, str) and sid and sid not in out:
                out.append(sid)
    return out


def _when(start):
    if isinstance(start, bool) or start is None:
        return None
    try:
        if isinstance(start, (int, float)):
            sec = float(start) / 1000.0 if abs(start) > 10_000_000_000 else float(start)
            return datetime.fromtimestamp(sec, timezone.utc)
        if isinstance(start, str):
            w = datetime.fromisoformat(start.replace("Z", "+00:00"))
            return w if w.tzinfo else w.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None
    return None


def summarize(rows_by_id, units, tz, today):
    """Dygn och timprofil ur timrader (change per timme).

    Flera tariffmätare (dag/natt) summeras per timme. Negativ change är en
    nollställning och hoppas över. Pågående dygn räknas inte, och ett dygn
    med färre än 20 timmar märks som ofullständigt och lämnas utanför snittet.
    """
    hours = {}
    for sid, rows in (rows_by_id or {}).items():
        factor = charger_history._FACTOR.get(units.get(sid) or "")
        if factor is None:
            continue
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            change = row.get("change")
            if isinstance(change, bool) or not isinstance(change, (int, float)) or change != change or change < 0:
                continue
            when = _when(row.get("start"))
            if when is None:
                continue
            local = when.astimezone(tz)
            key = local.replace(minute=0, second=0, microsecond=0)
            hours[key] = hours.get(key, 0.0) + float(change) * factor
    days = {}
    for key, kwh in hours.items():
        d = key.date()
        if d >= today:
            continue
        days.setdefault(d, []).append((key.hour, kwh))
    full = {d: v for d, v in days.items() if len(v) >= 20}
    if len(full) < MIN_FULL_DAYS:
        return {"ok": False, "why": "too_little", "days": len(full)}
    daily = [{"date": d.isoformat(), "kwh": round(sum(k for _, k in v), 2)} for d, v in sorted(full.items())]
    profile_sum = [0.0] * 24
    profile_n = [0] * 24
    for v in full.values():
        for h, k in v:
            profile_sum[h] += k
            profile_n[h] += 1
    profile = [round(profile_sum[h] / profile_n[h], 3) if profile_n[h] else None for h in range(24)]
    known = [(p, h) for h, p in enumerate(profile) if p is not None]
    total = sum(p for p, _ in known)
    top = sorted(known, reverse=True)[:4]
    avg = sum(r["kwh"] for r in daily) / len(daily)
    return {
        "ok": True,
        "imported": True,
        "source": "home_assistant_statistics",
        "days": len(daily),
        "first": daily[0]["date"],
        "last": daily[-1]["date"],
        "avg_kwh_day": round(avg, 1),
        "daily": daily,
        "profile": profile,
        "peak_hours": sorted(h for _, h in top),
        "peak_share_pct": round(100 * sum(p for p, _ in top) / total) if total > 0 else None,
    }


def fetch(*, url, token, connect, tz, today, days=DAYS, prefs_reader=None):
    """Läser energipanelen och timstatistiken. Fel ger {"ok": False, "why": kod}."""
    try:
        prefs = prefs_reader() if prefs_reader else None
    except Exception:
        prefs = None
    ids = grid_import_ids(prefs)
    source = "home_assistant_statistics"
    if not ids:
        try:
            listed = list_statistic_ids(url=url, token=token, connect=connect)
        except charger_history.HistoryError:
            return {"ok": False, "why": "statistics"}
        tibber = tibber_import_ids(listed)
        if len(tibber) > 1:
            return {"ok": False, "why": "ambiguous_tibber"}
        if len(tibber) == 1:
            ids = tibber
            source = "tibber_pulse"
        else:
            return {"ok": False, "why": "no_grid_in_energy_panel"}
    start = datetime(today.year, today.month, today.day, tzinfo=tz) - timedelta(days=days)
    end = datetime(today.year, today.month, today.day, tzinfo=tz) + timedelta(days=1)
    try:
        rows, units = charger_history.read_statistics(
            ids, start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat(),
            url=url, token=token, connect=connect, period="hour")
    except charger_history.HistoryError:
        return {"ok": False, "why": "statistics"}
    if not units:
        return {"ok": False, "why": "no_statistics"}
    out = summarize(rows, units, tz, today)
    out["statistic_ids"] = sorted(units)
    if out.get("ok"):
        out["source"] = source
    return out


def cached(key, compute, now_s):
    hit = _CACHE.get(key)
    if hit and now_s - hit[0] < _TTL_S:
        return hit[1]
    value = compute()
    _CACHE[key] = (now_s, value)
    return value
