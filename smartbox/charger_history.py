"""Månadshistorik för laddboxar ur Home Assistants långtidsstatistik (#988).

Ingen vendor-inloggning och inget lösenord. Energisensorn som redan finns på
laddboxens enhet i Home Assistant läses via recorder/statistics_during_period
(period=month, change). Kortet på elbilssidan visar månaderna bara när de
tillför något; annars en ärlig kod som gränssnittet skriver ut.

Inventering, vilka integrationer som brukar exponera en summerbar
energimätare (state_class total eller total_increasing, enhet kWh/Wh) när
recorder är på — inte en gissning på entity-id i det här huset:

- Easee: lifetime energy (session nollställs och används inte)
- Zaptec: total energy
- Wallbox: added energy / total energy
- go-e: energy total
- OCPP: Energy.Active.Import.Register när laddboxen skickar den

Gemensamt är device_class energy eller enhet kWh/Wh plus state_class total
eller total_increasing. Sensorn väljs på laddboxens egen enhet (samma device
som statusgivaren), eller entities.lifetime_kwh om installationen redan pekar
ut den. Session, idag och dygn hoppas över.

Home Assistant lagrar energistatistik i kWh även när sensorn visar Wh.
Enheten tas från statistic_id:ts unit_of_measurement. Saknas statistik är
det inte en gissning ur den levande räknaren.
"""

import json
import re
import time
from datetime import datetime, timedelta, timezone

_ENTITY = re.compile(r"^[a-z_]+\.[A-Za-z0-9_\-]+$")
_SESSION = re.compile(r"session", re.I)
_TODAY = re.compile(r"(^|[_\s])(idag|today|daily|dag|dygn)([_\s]|$)", re.I)
_TOTAL = re.compile(r"livstid|lifetime|total|energi|energy", re.I)
_FACTOR = {"kWh": 1.0, "Wh": 0.001, "MWh": 1000.0}
_CACHE: dict = {}
_TTL_S = 900


class HistoryError(Exception):
    """Statistiken gick inte att läsa. Meddelandet är en kod, aldrig en token."""


def ws_url(base):
    """.../api -> websocket-adressen. Token läggs aldrig i adressen."""
    if not isinstance(base, str) or not base.endswith("/api"):
        return None
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/websocket"
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):] + "/websocket"
    return None


def pick_energy_sensor(rows):
    """Energimätaren på en laddboxs enhet, eller None. Session och dygn räknas inte."""
    best = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        eid = str(row.get("e") or "")
        if not eid.startswith("sensor.") or not _ENTITY.match(eid):
            continue
        unit = row.get("u")
        if unit not in _FACTOR:
            continue
        if (row.get("sc") or "") not in ("total", "total_increasing"):
            continue
        blob = f"{row.get('n') or ''} {eid}"
        if _SESSION.search(blob) or _TODAY.search(blob):
            continue
        score = 0
        if row.get("dc") == "energy":
            score += 1
        if _TOTAL.search(blob):
            score += 2
        if best is None or score > best[0]:
            best = (score, eid, unit)
    if not best:
        return None
    return {"entity": best[1], "unit": best[2]}


def months_from_change(rows, unit):
    """[{month, kwh}] stigande. change är periodens förbrukning. Negativt, tomt
    och okänd enhet hoppas över i stället för att bli en påhittad summa."""
    factor = _FACTOR.get(unit or "")
    if factor is None:
        return []
    buckets = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        change = row.get("change")
        if isinstance(change, bool) or not isinstance(change, (int, float)):
            continue
        if change != change or change < 0:  # NaN eller en nollställning
            continue
        month = _month(row.get("start"))
        if not month:
            continue
        buckets[month] = buckets.get(month, 0.0) + float(change) * factor
    return [{"month": month, "kwh": round(kwh, 3)} for month, kwh in sorted(buckets.items())]


def _month(start):
    if not isinstance(start, str) or len(start) < 7:
        return None
    try:
        when = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError:
        return None
    if not 1990 <= when.year <= 2100:
        return None
    return f"{when.year:04d}-{when.month:02d}"


def _entity(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if _ENTITY.match(value) else None


def _configured(cfg):
    import house_config
    names = {}
    for ev in (cfg or {}).get("evs") or []:
        if isinstance(ev, dict) and ev.get("id"):
            names[ev.get("id")] = str(ev.get("name") or ev.get("id"))
    out = []
    for ch, owner in house_config._nested_and_top_chargers(cfg or {}):
        if not isinstance(ch, dict):
            continue
        if not (ch.get("id") or ch.get("entities") or ch.get("driver")):
            continue
        ents = ch.get("entities") if isinstance(ch.get("entities"), dict) else {}
        out.append({
            "id": str(house_config.charger_physical_id(ch) or ch.get("id") or ""),
            "name": str(ch.get("name") or names.get(owner) or ch.get("id") or "Laddbox"),
            "car": owner or None,
            "driver": str(ch.get("driver") or ""),
            "configured_energy": _entity(ents.get("lifetime_kwh")),
            "status": _entity(ents.get("status")),
        })
    return out


def _resolve(ch, rows):
    by_e = {r.get("e"): r for r in rows or [] if isinstance(r, dict) and r.get("e")}
    if ch["configured_energy"]:
        row = by_e.get(ch["configured_energy"]) or {}
        return ch["configured_energy"], row.get("u") or "kWh"
    device = (by_e.get(ch["status"]) or {}).get("d") if ch["status"] else None
    if not device:
        return None, None
    same = [r for r in rows if isinstance(r, dict) and r.get("d") == device]
    picked = pick_energy_sensor(same)
    if not picked:
        return None, None
    return picked["entity"], picked["unit"]


def _blank(show=False):
    return {"ok": True, "show": show, "adds": False, "note": None,
            "offer_vendor": False, "chargers": []}


def _result(msg, expect_id):
    if not isinstance(msg, dict) or msg.get("type") != "result" or msg.get("id") != expect_id or msg.get("success") is False:
        raise HistoryError("statistik")
    return msg.get("result")


def read_statistics(entity_ids, start_iso, end_iso, *, url, token, connect):
    """(rader per statistic_id, enhet per statistic_id). Token stannar i auth-ramen."""
    ids = [e for e in entity_ids if _entity(e)]
    if not ids or not url or not token:
        raise HistoryError("statistik")
    ws = connect(url)
    try:
        hello = json.loads(ws.recv())
        if not isinstance(hello, dict) or hello.get("type") != "auth_required":
            raise HistoryError("statistik")
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        auth = json.loads(ws.recv())
        if not isinstance(auth, dict) or auth.get("type") != "auth_ok":
            raise HistoryError("statistik")
        ws.send(json.dumps({"id": 1, "type": "recorder/list_statistic_ids"}))
        listed = _result(json.loads(ws.recv()), 1) or []
        units = {}
        for row in listed if isinstance(listed, list) else []:
            if not isinstance(row, dict):
                continue
            sid = row.get("statistic_id")
            unit = row.get("unit_of_measurement") or "kWh"
            if sid not in ids or row.get("has_sum") is False or unit not in _FACTOR:
                continue
            units[sid] = unit
        if not units:
            return {}, {}
        ws.send(json.dumps({
            "id": 2,
            "type": "recorder/statistics_during_period",
            "start_time": start_iso,
            "end_time": end_iso,
            "statistic_ids": sorted(units),
            "period": "month",
            "types": ["change"],
        }))
        data = _result(json.loads(ws.recv()), 2) or {}
        if not isinstance(data, dict):
            raise HistoryError("statistik")
        return {k: v for k, v in data.items() if k in units}, units
    finally:
        close = getattr(ws, "close", None)
        if close:
            close()


def _connect(url):
    import ssl
    import websocket
    kwargs = {"timeout": 8}
    if url.startswith("wss://"):
        # Samma som homeassistant._VERIFY: HA nås ofta med ett självsignerat cert.
        kwargs["sslopt"] = {"cert_reqs": ssl.CERT_NONE}
    return websocket.create_connection(url, **kwargs)


def _live_fetch(entity_ids, today):
    import homeassistant
    url = ws_url(homeassistant._BASE)
    token = homeassistant.SUPERVISOR_TOKEN or homeassistant.HA_TOKEN
    start = datetime(today.year, today.month, 1, tzinfo=timezone.utc) - timedelta(days=800)
    end = datetime(today.year, today.month, today.day, tzinfo=timezone.utc) + timedelta(days=1)
    return read_statistics(entity_ids, start.isoformat(), end.isoformat(), url=url, token=token, connect=_connect)


def _cached_fetch(entity_ids, today):
    key = (tuple(entity_ids), today.isoformat())
    now = time.monotonic()
    hit = _CACHE.get(key)
    if hit and 0 <= now - hit[0] < _TTL_S:
        return hit[1]
    data = _live_fetch(entity_ids, today)
    _CACHE[key] = (now, data)
    if len(_CACHE) > 8:
        _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k][0]), None)
    return data


def _safe_rows():
    try:
        import discovery
        rows = discovery.read_all_entities()
    except Exception:
        return []
    return rows if isinstance(rows, list) else []


def collect(cfg, today, *, rows=None, fetch=None):
    """Vyn till elbilssidan. fetch(entity_ids, today) -> (statistik, enheter)
    och rows är discovery-rader; båda går att byta ut så inget test når Home Assistant."""
    chargers = _configured(cfg)
    if not chargers:
        return _blank(False)
    if rows is None:
        rows = _safe_rows()
    resolved = []
    for ch in chargers:
        entity, unit = _resolve(ch, rows)
        resolved.append({**ch, "entity": entity, "unit": unit})
    ids = sorted({ch["entity"] for ch in resolved if ch["entity"]})
    failed = False
    stats, units = {}, {}
    if ids:
        try:
            stats, units = (fetch or _cached_fetch)(ids, today)
            if not isinstance(stats, dict) or not isinstance(units, dict):
                raise HistoryError("statistik")
        except Exception:
            failed = True
            stats, units = {}, {}
    return _view(resolved, stats, units, today, failed)


def _view(resolved, stats, units, today, failed):
    import easee_account
    out = []
    missing_sensor = False
    missing_stats = False
    easee_gap = False
    ceiling = f"{today.year:04d}-{today.month:02d}"
    for ch in resolved:
        ent = ch.get("entity")
        months = []
        if not ent:
            missing_sensor = True
        elif failed or (ent not in stats and ent not in units):
            missing_stats = True
        else:
            unit = units.get(ent) or ch.get("unit") or "kWh"
            months = [m for m in months_from_change(stats.get(ent), unit) if m["month"] <= ceiling]
            if not months:
                missing_stats = True
        if not months:
            if ch.get("driver") == "easee":
                easee_gap = True
            continue
        shaped = [{"month": m["month"], "kwh": m["kwh"], "cost": None, "currency": ""} for m in months]
        out.append({
            "id": ch["id"],
            "name": ch["name"],
            "car": ch["car"],
            "months": list(reversed(shaped)),
            "compare": easee_account.same_months_last_year(shaped, today),
        })
    adds = bool(out)
    if failed and not adds:
        note = "unreachable"
    elif not adds and missing_sensor and not missing_stats:
        note = "no_sensor"
    elif not adds:
        note = "no_stats"
    else:
        note = None
    return {"ok": True, "show": True, "adds": adds, "note": note,
            "offer_vendor": easee_gap, "chargers": out if adds else []}
