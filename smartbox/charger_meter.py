"""Laddboxens mätarhistorik månad för månad ur Home Assistant (#988).

Ingen inloggning hos Easee, Zaptec, Wallbox eller go-e. Månaderna är
long-term statistics för den energisensor installationen redan har
(livstid före session före dagens mätare). Tillverkarens konto är ett
komplement bara när Home Assistant inte har månaderna, och det här
modulet hämtar det aldrig: det sparar inga lösenord och skickar inga.

Statistiken läses med Home Assistants websocket-kommando
recorder/statistics_during_period (period=month, change). change är
ökningen under månaden, i sensorns enhet. Saknas svaret visas inga
påhittade tal.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import house_config

_ENTITY = re.compile(r"^[a-z_]+\.[A-Za-z0-9_\-]+$")
_ENERGY_KEYS = ("lifetime_kwh", "session_kwh", "today_kwh")
_FACTOR = {"kwh": 1.0, "wh": 0.001, "mwh": 1000.0}
_MAX_CHARGERS = 8
_MONTHS = 36
AUTO_AGE = timedelta(hours=20)
MANUAL_AGE = timedelta(minutes=15)


class ChargerMeterError(Exception):
    """Ett fel användaren kan läsa. Meddelandet innehåller aldrig token eller adress."""


def _rank(entity: dict) -> int:
    text = f"{entity.get('n') or ''} {entity.get('e') or ''}"
    if re.search(r"session", text, re.I):
        return 2
    if re.search(r"\bidag\b|today|daily", text, re.I):
        return 3
    if re.search(r"livstid|lifetime|total", text, re.I):
        return 0
    return 1


def pick_energy_entity(ents) -> tuple[str, str] | None:
    """Sensorn månaderna kan räknas ur, eller None.

    Bara energi (kWh/Wh/MWh, eller device_class energy med en räknare).
    Effekt hoppas över. Livstid före en allmän energisensor, före session,
    före dagens mätare. Samma regel för Easee, Zaptec, Wallbox och go-e:
    integrationerna döper sensorn olika, enheten och state_class är gemensamma.
    """
    found = []
    for entity in ents or []:
        if not isinstance(entity, dict):
            continue
        eid = str(entity.get("e") or "")
        if not eid.startswith("sensor.") or not _ENTITY.match(eid):
            continue
        unit = str(entity.get("u") or "")
        if unit in ("W", "kW"):
            continue
        state_class = entity.get("sc")
        if state_class not in (None, "total", "total_increasing"):
            continue
        if unit not in ("kWh", "Wh", "MWh") and not (
                entity.get("dc") == "energy" and state_class in ("total", "total_increasing")):
            continue
        found.append(entity)
    counters = [e for e in found if e.get("sc") in ("total", "total_increasing")]
    pool = counters or found
    if not pool:
        return None
    pool.sort(key=lambda e: (_rank(e), e["e"]))
    best = pool[0]
    kind = {2: "session_kwh", 3: "today_kwh"}.get(_rank(best), "lifetime_kwh")
    return best["e"], kind


def list_targets(cfg: dict) -> list[dict]:
    """En rad per laddbox som har en energisensor i husets config. Samma sensor två gånger räknas en gång."""
    names = {}
    for ev in (cfg or {}).get("evs") or []:
        if isinstance(ev, dict) and ev.get("id"):
            names[ev["id"]] = str(ev.get("name") or ev["id"])[:80]
    targets = []
    seen = set()
    for charger, owner in house_config._nested_and_top_chargers(cfg or {}):
        entities = charger.get("entities") if isinstance(charger.get("entities"), dict) else {}
        entity = kind = None
        for key in _ENERGY_KEYS:
            raw = entities.get(key)
            if isinstance(raw, str) and _ENTITY.match(raw.strip()):
                entity, kind = raw.strip(), key
                break
        if not entity or entity in seen:
            continue
        seen.add(entity)
        if len(targets) >= _MAX_CHARGERS:
            break
        pid = str(house_config.charger_physical_id(charger) or entity)
        targets.append({
            "id": pid,
            "name": str(charger.get("name") or names.get(owner) or pid)[:80],
            "car_name": names.get(owner) if owner else None,
            "entity": entity,
            "kind": kind,
        })
    return targets


def _has_charger(cfg) -> bool:
    return any(True for _ch, _owner in house_config._nested_and_top_chargers(cfg or {}))


def _easee_ids(cfg) -> list[str]:
    out = []
    for charger, _owner in house_config._nested_and_top_chargers(cfg or {}):
        if charger.get("driver") != "easee":
            continue
        entities = charger.get("entities") if isinstance(charger.get("entities"), dict) else {}
        entity = next((str(entities.get(key)).strip() for key in _ENERGY_KEYS
                       if isinstance(entities.get(key), str) and _ENTITY.match(str(entities.get(key)).strip())), None)
        out.append(str(house_config.charger_physical_id(charger) or entity or ""))
    return out


def vendor_needed(cfg, chargers) -> bool:
    """Easee-kontot tillför något bara när den boxen saknar månader i Home Assistant."""
    covered = {c.get("id") for c in chargers or [] if c.get("months")}
    return any(cid not in covered for cid in _easee_ids(cfg))


def _parse_start(value, tz):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        seconds = float(value) / 1000.0 if value > 10_000_000_000 else float(value)
        moment = datetime.fromtimestamp(seconds, timezone.utc)
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
    else:
        return None
    local = moment.astimezone(tz)
    if not 1990 <= local.year <= 2100:
        return None
    return f"{local.year:04d}-{local.month:02d}"


def months_from_statistics(rows, unit, tz) -> list[dict]:
    """HA:s change per månad, nyaste först. Negativ change (räknaren hoppade bakåt) hoppas över.
    Två rader samma månad: den större, så en dubblett inte räknas två gånger."""
    key = str(unit or "").strip().lower()
    factor = _FACTOR.get(key)
    if factor is None:
        return []
    best = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        change = row.get("change")
        if isinstance(change, bool) or not isinstance(change, (int, float)) or change < 0:
            continue
        month = _parse_start(row.get("start"), tz)
        if not month:
            continue
        kwh = round(float(change) * factor, 3)
        if month not in best or kwh > best[month]:
            best[month] = kwh
    return [{"month": month, "kwh": best[month]} for month in sorted(best, reverse=True)]


def _window(now: datetime):
    index = now.year * 12 + (now.month - 1) - (_MONTHS - 1)
    year, month = divmod(index, 12)
    start = now.replace(year=year, month=month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, now


def statistics_command(entity_ids, start: datetime, end: datetime) -> dict:
    ids = [e for e in entity_ids if isinstance(e, str) and _ENTITY.match(e)][:_MAX_CHARGERS]
    return {
        "id": 1,
        "type": "recorder/statistics_during_period",
        "start_time": start.astimezone(timezone.utc).isoformat(),
        "end_time": end.astimezone(timezone.utc).isoformat(),
        "statistic_ids": ids,
        "period": "month",
        "types": ["change"],
    }


def _recv_json(ws):
    raw = ws.recv()
    if isinstance(raw, bytes):
        raw = raw.decode()
    return json.loads(raw)


def read_statistics(ws, token: str, entity_ids, start: datetime, end: datetime) -> dict:
    """Ett kort websocket-samtal. Token lämnar inte felmeddelandet."""
    try:
        first = _recv_json(ws)
        if not isinstance(first, dict) or first.get("type") != "auth_required":
            raise ChargerMeterError("Fick inget svar från Home Assistant.")
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        auth = _recv_json(ws)
        if not isinstance(auth, dict) or auth.get("type") != "auth_ok":
            raise ChargerMeterError("Home Assistant tog inte emot anslutningen.")
        command = statistics_command(entity_ids, start, end)
        ws.send(json.dumps(command))
        for _ in range(6):
            message = _recv_json(ws)
            if not isinstance(message, dict) or message.get("id") != command["id"]:
                continue
            if message.get("type") == "result" and message.get("success") and isinstance(message.get("result"), dict):
                return message["result"]
            raise ChargerMeterError("Home Assistant svarade inte med månaderna.")
        raise ChargerMeterError("Fick inget svar från Home Assistant.")
    except ChargerMeterError:
        raise
    except Exception:
        raise ChargerMeterError("Fick inget svar från Home Assistant.") from None


def ws_url(base: str) -> str:
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/websocket"
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):] + "/websocket"
    raise ChargerMeterError("Home Assistant är inte kopplat, så månaderna kan inte hämtas.")


def _connect(url):
    import ssl
    import homeassistant
    import websocket
    sslopt = None if homeassistant._VERIFY else {"cert_reqs": ssl.CERT_NONE}
    return websocket.create_connection(url, timeout=8, sslopt=sslopt)


def ha_statistics(entity_ids, start, end, connect=None) -> dict:
    import homeassistant
    if not homeassistant.configured():
        raise ChargerMeterError("Home Assistant är inte kopplat, så månaderna kan inte hämtas.")
    token = str(homeassistant._HEADERS.get("Authorization") or "")
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        raise ChargerMeterError("Home Assistant är inte kopplat, så månaderna kan inte hämtas.")
    ws = (connect or _connect)(ws_url(homeassistant._BASE))
    try:
        return read_statistics(ws, token, entity_ids, start, end)
    finally:
        try:
            ws.close()
        except Exception:
            pass


def ha_unit(entity, get=None):
    import homeassistant
    get = get or homeassistant.requests.get
    try:
        response = get(f"{homeassistant._BASE}/states/{entity}", headers=homeassistant._HEADERS,
                       timeout=8, verify=homeassistant._VERIFY)
    except Exception:
        return None
    if getattr(response, "status_code", None) != 200:
        return None
    try:
        attributes = (response.json() or {}).get("attributes") or {}
    except Exception:
        return None
    unit = attributes.get("unit_of_measurement")
    return str(unit) if unit else None


def _stamp(value):
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _due(fetched_at, now, minimum) -> bool:
    then = _stamp(fetched_at)
    return then is None or now - then >= minimum


def _fingerprint(targets) -> str:
    return ",".join(sorted(t["entity"] for t in targets))


def public_view(stored, targets, cfg, error=None, stale=False) -> dict:
    by_id = {c.get("id"): c for c in (stored or {}).get("chargers") or [] if isinstance(c, dict)}
    chargers = []
    for target in targets:
        row = by_id.get(target["id"]) or {}
        months = row.get("months") if isinstance(row.get("months"), list) else []
        chargers.append({
            "id": target["id"], "name": target["name"], "car_name": target["car_name"],
            "entity": target["entity"], "kind": target["kind"], "months": months,
            "unit_assumed": bool(row.get("unit_assumed")),
        })
    has_months = any(c["months"] for c in chargers)
    if not targets:
        note = "no_charger" if not _has_charger(cfg) else "no_sensor"
    elif has_months:
        note = "ha"
    elif error:
        note = "ha_down"
    else:
        note = "no_history"
    return {
        "ok": True, "note": note, "error": error, "stale": stale,
        "fetched_at": (stored or {}).get("fetched_at"),
        "vendor_needed": vendor_needed(cfg, chargers),
        "chargers": chargers,
    }


def _unit_of(units, entity):
    try:
        unit = units(entity) if units else None
    except Exception:
        return None
    return str(unit) if unit else None


def sync(cfg, now, stored, fetch, units, tz, force=False):
    """Hämtar månaderna om de är gamla. Vid fel behålls den sparade historiken."""
    stored = dict(stored or {})
    targets = list_targets(cfg)
    fingerprint = _fingerprint(targets)
    if stored.get("fingerprint") != fingerprint:
        stored = {}
    if not targets:
        return {}, public_view({}, targets, cfg)
    minimum = MANUAL_AGE if force else AUTO_AGE
    if stored.get("fetched_at") and not _due(stored.get("fetched_at"), now, minimum):
        error = "Vänta en stund innan nästa hämtning." if force else None
        return stored, public_view(stored, targets, cfg, error=error, stale=bool(force))
    start, end = _window(now)
    try:
        rows = fetch([t["entity"] for t in targets], start, end) or {}
    except ChargerMeterError as exc:
        return stored, public_view(stored, targets, cfg, error=str(exc), stale=bool(stored.get("chargers")))
    except Exception:
        return stored, public_view(stored, targets, cfg, error="Fick inget svar från Home Assistant.",
                                    stale=bool(stored.get("chargers")))
    if not isinstance(rows, dict):
        rows = {}
    chargers = []
    for target in targets:
        unit = _unit_of(units, target["entity"])
        assumed = unit is None
        months = months_from_statistics(rows.get(target["entity"]) or [], unit or "kWh", tz)
        chargers.append({
            "id": target["id"], "name": target["name"], "car_name": target["car_name"],
            "entity": target["entity"], "kind": target["kind"], "months": months,
            "unit_assumed": assumed and bool(months),
        })
    stored = {"fetched_at": now.isoformat(), "fingerprint": fingerprint, "chargers": chargers}
    return stored, public_view(stored, targets, cfg)
