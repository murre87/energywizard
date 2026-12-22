"""Månadshistorik för laddboxar ur Home Assistants långtidsstatistik (#988).

Ingen vendor-inloggning och inget lösenord. Energisensorn som redan finns på
laddboxens enhet i Home Assistant läses via recorder/statistics_during_period
(period=month, change), senaste 36 månaderna. Kortet på elbilssidan visar
månaderna bara när de tillför något; annars en ärlig kod som gränssnittet
skriver ut. Tillverkarens konto (Easee) erbjuds bara som komplement när Home
Assistant saknar månaderna för den boxen.

Inventering, vilka integrationer som brukar exponera en summerbar
energimätare (state_class total eller total_increasing, enhet kWh/Wh) när
recorder är på — inte en gissning på entity-id i det här huset, och ännu
inte live-verifierat per märke (Easee hos Anton + en box till återstår):

- Easee: lifetime energy (session nollställs och används inte)
- Zaptec: total energy
- Wallbox: total energy där den finns (added energy är session och hoppas över)
- go-e: energy total
- OCPP: Energy.Active.Import.Register när laddboxen skickar den

Gemensamt är device_class energy eller enhet kWh/Wh plus state_class total
eller total_increasing. Sensorn väljs på laddboxens egen enhet (samma device
som statusgivaren), eller entities.lifetime_kwh om installationen redan pekar
ut den. Session, idag och dygn hoppas över: en sessionsmätare med
state_class total ger negativ change vid nollställning och skulle räkna för
lite i tysthet.

Home Assistant lagrar energistatistik i kWh även när sensorn visar Wh, så
enheten tas från statistikens egen metadata (list_statistic_ids), aldrig
från sensorns visade enhet. Saknas enheten där gissas den inte.
Saknas statistik är det inte en gissning ur den levande räknaren.

Ärlighet om månaderna: pågående månad märks som delmånad, första månaden i
statistiken märks som möjlig delmånad (sensorn kan ha tillkommit mitt i
månaden), och en månad som saknas mellan två kända månader visas som
saknad i stället för att tyst hoppas över eller bli en nolla. Det gäller
också pågående månad (#988, odlan): nollställdes summan mitt i månaden blir
change negativ och raden hoppas över i months_from_change - månaden ska då
visas som saknad, inte försvinna tyst ur historiken.
Jämförelsen mot förra året räknar bara hela månader.
"""

import json
import re
import time
from datetime import datetime, timedelta, timezone

_ENTITY = re.compile(r"^[a-z_]+\.[A-Za-z0-9_\-]+$")
_SESSION = re.compile(r"session|\badded\b", re.I)
_TODAY = re.compile(r"(^|[_\s])(idag|today|daily|dag|dygn)([_\s]|$)", re.I)
_COST = re.compile(r"cost|pris|price", re.I)
_TOTAL = re.compile(r"livstid|lifetime|total", re.I)
_ENERGY = re.compile(r"energi|energy", re.I)
_FACTOR = {"kWh": 1.0, "Wh": 0.001, "MWh": 1000.0}
_CACHE: dict = {}
_TTL_S = 900
WINDOW_MONTHS = 36


class HistoryError(Exception):
    """Statistiken gick inte att läsa. Meddelandet är en kod, aldrig en token."""


def ws_url(base):
    """.../api -> websocket-adressen. Token läggs aldrig i adressen.

    Supervisor-proxyn är undantaget: REST ligger på http://supervisor/core/api
    men websocket på ws://supervisor/core/websocket (HA:s add-on-dokumentation).
    """
    if not isinstance(base, str) or not base.endswith("/api"):
        return None
    if base == "http://supervisor/core/api":
        return "ws://supervisor/core/websocket"
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/websocket"
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):] + "/websocket"
    return None


def pick_energy_sensor(rows):
    """Energimätaren på en laddboxs enhet, eller None. Session och dygn räknas inte."""
    candidates = []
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
        if _SESSION.search(blob) or _TODAY.search(blob) or _COST.search(blob):
            continue
        score = 0
        if row.get("dc") == "energy":
            score += 1
        if _ENERGY.search(blob):
            score += 2
        if _TOTAL.search(blob):
            score += 3
        candidates.append((-score, eid, unit))
    if not candidates:
        return None
    candidates.sort()
    return {"entity": candidates[0][1], "unit": candidates[0][2]}


def _month(start):
    """Månaden en period=month-rad hör till, eller None.

    Home Assistant skickar start som epoch-millisekunder (ISO-sträng i äldre
    svar). Perioden börjar vid månadsskiftet i Home Assistants tidszon, alltså
    upp till ett dygn före/efter månadsskiftet i UTC. Två dygn in i perioden
    ligger säkert i rätt månad oavsett tidszon, så månaden läses därifrån i
    stället för att gissa att installationens tidszon är Home Assistants.
    """
    if isinstance(start, bool) or start is None:
        return None
    try:
        if isinstance(start, (int, float)):
            seconds = float(start) / 1000.0 if abs(start) > 10_000_000_000 else float(start)
            when = datetime.fromtimestamp(seconds, timezone.utc)
        elif isinstance(start, str) and len(start) >= 7:
            when = datetime.fromisoformat(start.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            when = when.astimezone(timezone.utc)
        else:
            return None
    except (ValueError, OverflowError, OSError):
        return None
    when = when + timedelta(days=2)
    if not 1990 <= when.year <= 2100:
        return None
    return f"{when.year:04d}-{when.month:02d}"


def months_from_change(rows, unit):
    """[{month, kwh}] stigande. change är periodens förbrukning. Negativt, tomt
    och okänd enhet hoppas över i stället för att bli en påhittad summa.
    Två rader för samma månad: den större, så en dubblett inte räknas två gånger."""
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
        kwh = round(float(change) * factor, 3)
        if month not in buckets or kwh > buckets[month]:
            buckets[month] = kwh
    return [{"month": month, "kwh": buckets[month]} for month in sorted(buckets)]


def _month_index(month):
    return int(month[:4]) * 12 + int(month[5:7]) - 1


def _month_at(index):
    year, month = divmod(index, 12)
    return f"{year:04d}-{month + 1:02d}"


def window_start_month(today):
    """Första månaden i fönstret: WINDOW_MONTHS månader med pågående månad sist."""
    return _month_at(today.year * 12 + (today.month - 1) - (WINDOW_MONTHS - 1))


def shape_months(months, today):
    """Månaderna i fönstret, nyaste först, med delmånad/saknad märkt ärligt.

    months är months_from_change-resultat (stigande). En månad som saknas
    mellan första kända månaden och pågående månad blir en saknad-rad
    (kwh None), aldrig en nolla - även pågående månad själv när dess rad
    saknas eller var negativ efter en nollställning (#988). Pågående månad
    och första månaden i statistiken märks som delmånad/möjlig delmånad.
    """
    first = window_start_month(today)
    ceiling = f"{today.year:04d}-{today.month:02d}"
    known = {m["month"]: m["kwh"] for m in months if first <= m["month"] <= ceiling}
    if not known:
        return []
    lo, hi = min(known), ceiling
    out = []
    for index in range(_month_index(hi), _month_index(lo) - 1, -1):
        month = _month_at(index)
        if month not in known:
            out.append({"month": month, "kwh": None, "missing": True, "partial": None})
            continue
        partial = None
        if month == ceiling and month == lo and lo > first:
            partial = "current_first"
        elif month == ceiling:
            partial = "current"
        elif month == lo and lo > first:
            partial = "first"
        out.append({"month": month, "kwh": known[month], "missing": False, "partial": partial})
    return out


def compare_complete_months(shaped, today):
    """Hela månader i år mot samma månader förra året, eller None.

    Pågående månad räknas inte (den är inte hel än), en saknad månad räknas
    inte som noll, och jämförelsen uteblir om någon månad saknas på någon
    sida eller är första månaden i statistiken (möjlig delmånad).
    """
    if today.month == 1:
        return None
    by = {m["month"]: m for m in shaped if not m.get("missing")}
    this = [f"{today.year}-{m:02d}" for m in range(1, today.month)]
    prev = [f"{today.year - 1}-{m:02d}" for m in range(1, today.month)]
    if any(k not in by or by[k].get("partial") for k in this + prev):
        return None
    return {"this_kwh": round(sum(by[k]["kwh"] for k in this), 3),
            "last_kwh": round(sum(by[k]["kwh"] for k in prev), 3),
            "last_year": str(today.year - 1), "months": len(this)}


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
    """Energisensorn för en laddbox: konfigurerad lifetime_kwh, annars den
    summerbara energimätaren på samma enhet som statussensorn."""
    if ch["configured_energy"]:
        return ch["configured_energy"]
    by_e = {r.get("e"): r for r in rows or [] if isinstance(r, dict) and r.get("e")}
    device = (by_e.get(ch["status"]) or {}).get("d") if ch["status"] else None
    if not device:
        return None
    same = [r for r in rows if isinstance(r, dict) and r.get("d") == device]
    picked = pick_energy_sensor(same)
    return picked["entity"] if picked else None


def _blank(show=False):
    return {"ok": True, "show": show, "adds": False, "note": None,
            "offer_vendor": False, "chargers": []}


def _recv_result(ws, expect_id):
    """Resultatet för ett kommando. Andra ramar (event m.m.) hoppas över."""
    for _ in range(10):
        msg = json.loads(ws.recv())
        if not isinstance(msg, dict) or msg.get("id") != expect_id:
            continue
        if msg.get("type") != "result" or msg.get("success") is False:
            raise HistoryError("statistik")
        return msg.get("result")
    raise HistoryError("statistik")


def read_statistics(entity_ids, start_iso, end_iso, *, url, token, connect, period="month"):
    """(rader per statistic_id, enhet per statistic_id). Token stannar i auth-ramen.

    Enheten läses ur statistikens metadata. En sensor vars statistik saknar
    enhet eller summa hoppas över — enheten gissas aldrig från sensorn, för
    Home Assistant lagrar energistatistik i kWh även för en Wh-sensor.
    """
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
        listed = _recv_result(ws, 1) or []
        units = {}
        for row in listed if isinstance(listed, list) else []:
            if not isinstance(row, dict):
                continue
            sid = row.get("statistic_id")
            unit = row.get("unit_of_measurement") or row.get("statistics_unit_of_measurement")
            if sid not in ids or row.get("has_sum") is False or unit not in _FACTOR:
                continue
            if row.get("source") not in (None, "recorder"):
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
            "period": period,
            "types": ["change"],
        }))
        data = _recv_result(ws, 2) or {}
        if not isinstance(data, dict):
            raise HistoryError("statistik")
        return {k: v for k, v in data.items() if k in units}, units
    finally:
        close = getattr(ws, "close", None)
        if close:
            close()


def _connect(url):
    import ssl

    import homeassistant
    import websocket
    kwargs = {"timeout": 8}
    if url.startswith("wss://") and not homeassistant._VERIFY:
        # Samma som homeassistant._VERIFY: HA nås ofta med ett självsignerat cert.
        kwargs["sslopt"] = {"cert_reqs": ssl.CERT_NONE}
    return websocket.create_connection(url, **kwargs)


def _live_fetch(entity_ids, today):
    import homeassistant
    url = ws_url(homeassistant._BASE)
    token = homeassistant.SUPERVISOR_TOKEN or homeassistant.HA_TOKEN
    first = window_start_month(today)
    # Några dygn före fönstrets första månadsskifte, så månadens period
    # kommer med oavsett Home Assistants tidszon. Månader före fönstret
    # filtreras bort i shape_months.
    start = datetime(int(first[:4]), int(first[5:7]), 1, tzinfo=timezone.utc) - timedelta(days=3)
    end = datetime(today.year, today.month, today.day, tzinfo=timezone.utc) + timedelta(days=1)
    return read_statistics(entity_ids, start.isoformat(), end.isoformat(), url=url, token=token, connect=_connect)


def _safe_rows():
    try:
        import discovery
        rows = discovery.read_all_entities()
    except Exception:
        return []
    return rows if isinstance(rows, list) else []


def _total_complete(shaped, today, months):
    """Summa kWh för de senaste `months` hela månaderna, eller None om
    någon månad i fönstret saknas/är delmånad."""
    ceiling = _month_index(f"{today.year:04d}-{today.month:02d}") - 1
    by_month = {m["month"]: m for m in shaped}
    total = 0.0
    for index in range(ceiling - months + 1, ceiling + 1):
        row = by_month.get(_month_at(index))
        if not row or row.get("missing") or row.get("partial"):
            return None
        total += row["kwh"]
    return round(total, 1)


def collect(cfg, today, *, rows=None, fetch=None):
    """Vyn till elbilssidan. fetch(entity_ids, today) -> (statistik, enheter)
    och rows är discovery-rader; båda går att byta ut så inget test når Home Assistant.

    Live-vägen cachas en kvart: discovery-skanningen av alla entiteter plus
    websocket-hämtningen ska inte köras vid varje sidladdning. Ett svar där
    Home Assistant inte nåddes cachas inte, så nästa laddning provar igen.
    """
    chargers = _configured(cfg)
    if not chargers:
        return _blank(False)
    if rows is None:
        rows = _safe_rows()
    resolved = []
    seen_entities = {}
    for ch in chargers:
        entity = _resolve(ch, rows)
        if entity and entity in seen_entities:
            # Samma mätare för två laddboxar: visa månaderna en gång, med
            # båda namnen, i stället för samma tal två gånger.
            first = seen_entities[entity]
            if ch["name"] not in first["name"].split(" + "):
                first["name"] = f"{first['name']} + {ch['name']}"
            if ch["driver"] == "easee":
                first["driver"] = "easee"
            continue
        entry = {**ch, "entity": entity}
        resolved.append(entry)
        if entity:
            seen_entities[entity] = entry
    cache_key = None
    if fetch is None:
        cache_key = (today.isoformat(), tuple(
            (ch["id"], ch["name"], ch["driver"], ch["entity"]) for ch in resolved))
        hit = _CACHE.get(cache_key)
        if hit and 0 <= time.monotonic() - hit[0] < _TTL_S:
            return hit[1]
    ids = sorted({ch["entity"] for ch in resolved if ch["entity"]})
    failed = False
    stats, units = {}, {}
    if ids:
        try:
            stats, units = (fetch or _live_fetch)(ids, today)
            if not isinstance(stats, dict) or not isinstance(units, dict):
                raise HistoryError("statistik")
        except Exception:
            failed = True
            stats, units = {}, {}
    # Tom discovery-lista betyder att Home Assistant inte svarade, inte
    # att laddboxen saknar energimätare.
    view = _view(resolved, stats, units, today, failed, rows_missing=not rows)
    if cache_key is not None and view["note"] != "unreachable":
        _CACHE[cache_key] = (time.monotonic(), view)
        if len(_CACHE) > 8:
            _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k][0]), None)
    return view


def _view(resolved, stats, units, today, failed, rows_missing=False):
    out = []
    missing_sensor = False
    missing_stats = False
    easee_gap = False
    for ch in resolved:
        ent = ch.get("entity")
        shaped = []
        note = None
        if not ent and rows_missing:
            missing_stats = True
            note = "unreachable"
        elif not ent:
            missing_sensor = True
            note = "no_sensor"
        elif failed:
            missing_stats = True
            note = "unreachable"
        elif ent not in units:
            # Ingen statistik med känd enhet för sensorn. Enheten gissas inte.
            missing_stats = True
            note = "no_stats"
        else:
            shaped = shape_months(months_from_change(stats.get(ent), units[ent]), today)
            if not any(not m["missing"] for m in shaped):
                shaped = []
                missing_stats = True
                note = "no_stats"
        if not shaped and ch.get("driver") == "easee":
            easee_gap = True
        out.append({
            "id": ch["id"],
            "name": ch["name"],
            "car": ch["car"],
            "entity": ent,
            "months": shaped,
            "note": note,
            "compare": compare_complete_months(shaped, today) if shaped else None,
            # Summan av de senaste 12 hela månaderna; saknas en månad i
            # fönstret är summan None i stället för för liten i tysthet.
            "total_12m_kwh": _total_complete(shaped, today, 12) if shaped else None,
        })
    adds = any(ch["months"] for ch in out)
    if (failed or rows_missing) and not adds and missing_stats:
        note = "unreachable"
    elif not adds and missing_sensor and not missing_stats:
        note = "no_sensor"
    elif not adds:
        note = "no_stats"
    else:
        note = None
    return {"ok": True, "show": True, "adds": adds, "note": note,
            "offer_vendor": easee_gap, "chargers": out if adds else []}
