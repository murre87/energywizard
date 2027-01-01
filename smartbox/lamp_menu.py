"""Lampmeny med grupper och scheman (#889) — premiumfunktion kopplad till registreringen.

Emil 2026-12-15: lampmenyn ska byggas i plannern/premium, inte så att alla kan ha den gratis
i öppna basen. Grunden låses inte: befintliga lampknappar i ewapp och handredigerad
``lights``-konfig fortsätter fungera utan registrering. Det som kräver registrering är
menyn där man väljer lampor, gör grupper och sätter scheman — och schemana själva.

Scheman exekveras lokalt i motorn (smartbox) mot Home Assistant. Plannern bär bara
rättigheten (registreringsnyckeln sparas lokalt av portal_signup); scheman fortsätter
köra även om plannern/molnet är nere, och överlever omstart via sparad körhistorik.
Lampor är inte prisstyrda.
"""
import calendar
import math
import re
from datetime import datetime, timedelta, timezone

import ew_settings

KEY = "lamp_menu"
LAST_RUN_KEY = "lamp_menu_last_run"
CATCH_UP_MIN = 15          # omstart mitt i en schemaminut ska inte tappa tändningen
_ENTITY = re.compile(r"^(light|switch)\.[a-z0-9_]+$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_TRIGGERS = ("time", "sunrise", "sunset")
_ACTIONS = ("on", "off")


class LampError(ValueError):
    """Fel med text som går att visa för användaren."""


def registered() -> bool:
    """Premiumrättigheten: registrerad hos plannern (nyckel sparad lokalt, visas aldrig)
    eller adminflagga i konfigfilen (Emil/utvecklare, premium_admin — sätts bara i
    /data/energywizard.json, ingen UI-väg)."""
    import portal_signup
    return portal_signup.entitled()


def authorize(role, is_registered=None):
    """None = ok, annars (status, text). Inställningar är owner-only; menyn kräver registrering."""
    if role != "owner":
        return 403, "Bara ägaren"
    if is_registered is None:
        is_registered = registered()
    if not is_registered:
        return 403, "Lampmenyn ingår när du registrerar dig"
    return None


def choices(ents) -> dict:
    """Lampor och färdiga grupper att välja mellan (webben och appen), från discovery.read_all_entities()."""
    out = [{"entity": e["e"], "name": e.get("n") or e["e"], "area": e.get("a"), "state": e.get("st"),
            "members": e.get("members")}
           for e in ents if str(e.get("e", "")).startswith(("light.", "switch."))]
    out.sort(key=lambda e: (e["area"] or "", e["name"].lower()))
    # HA:s egna grupper: light-entiteter med medlemmar + områden med lampor.
    groups = [{"name": e["name"], "entities": [m for m in e["members"] if str(m).startswith(("light.", "switch."))]}
              for e in out if isinstance(e.get("members"), list) and len(e["members"]) > 1]
    areas = {}
    for e in out:
        if e["area"] and not (isinstance(e.get("members"), list) and len(e["members"]) > 1):
            areas.setdefault(e["area"], []).append(e["entity"])
    groups += [{"name": a, "entities": v} for a, v in sorted(areas.items()) if len(v) > 1]
    return {"entities": out, "ha_groups": groups}


def _entities(value) -> list:
    if isinstance(value, str):
        value = [value]
    out = []
    for e in value or []:
        if isinstance(e, str) and _ENTITY.match(e) and e not in out:
            out.append(e)
    return out


def _schedule(raw, idx) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    action = raw.get("action") if raw.get("action") in _ACTIONS else "on"
    trigger = raw.get("trigger") if raw.get("trigger") in _TRIGGERS else "time"
    time = str(raw.get("time") or "18:00")
    if trigger == "time" and not _TIME.match(time):
        raise LampError("Ogiltig tid i schemat")
    try:
        offset = max(-180, min(180, int(raw.get("offset_min") or 0)))
    except (TypeError, ValueError):
        raise LampError("Ogiltig förskjutning i schemat")
    days = sorted({d for d in (raw.get("days") or range(7)) if isinstance(d, int) and 0 <= d <= 6})
    return {"id": str(raw.get("id") or f"s{idx + 1}")[:40], "action": action, "trigger": trigger,
            "time": time, "offset_min": offset, "days": days or list(range(7)),
            "enabled": raw.get("enabled") is not False}


def normalize(raw) -> dict:
    """Validerar menyns konfig. Kastar LampError vid ogiltiga värden i stället för att tappa dem tyst."""
    raw = raw if isinstance(raw, dict) else {}
    groups, seen = [], set()
    for i, g in enumerate(raw.get("groups") or []):
        if not isinstance(g, dict):
            continue
        gid = re.sub(r"[^a-z0-9_]", "", str(g.get("id") or f"grupp{i + 1}").lower())[:40] or f"grupp{i + 1}"
        if gid in seen:
            gid = f"{gid}{i + 1}"
        seen.add(gid)
        name = str(g.get("name") or gid).strip()[:60] or gid
        groups.append({"id": gid, "name": name, "entities": _entities(g.get("entities")),
                       "schedules": [_schedule(s, j) for j, s in enumerate(g.get("schedules") or [])]})
    ns = raw.get("night_skip") if isinstance(raw.get("night_skip"), dict) else {}
    night_skip = {}
    if isinstance(ns.get("entity"), str) and _ENTITY.match(ns["entity"]):
        try:
            night_skip = {"entity": ns["entity"],
                          "from": max(0, min(23, int(ns.get("from", 18)))),
                          "to": max(0, min(23, int(ns.get("to", 8))))}
        except (TypeError, ValueError):
            raise LampError("Ogiltiga timmar för nattregeln")
    # Grupper som visas som knappar i ewapp (Emil 2026-12-15). Saknas valet gäller
    # det gamla beteendet: fönster + uppe. Tom lista = inga gruppknappar i appen.
    ids = {g["id"] for g in groups}
    if isinstance(raw.get("app_buttons"), list):
        app_buttons = [b for b in dict.fromkeys(raw["app_buttons"]) if b in ids]
    else:
        app_buttons = [b for b in ("windows", "up") if b in ids]
    return {"groups": groups, "night_skip": night_skip, "skip": _entities(raw.get("skip")),
            "app_buttons": app_buttons}


def from_legacy(lights) -> dict:
    """Befintlig handredigerad lights-konfig som menygrupper: fönster + uppe, night_skip/skip kvar."""
    lights = lights if isinstance(lights, dict) else {}
    groups = []
    if lights.get("windows_group"):
        groups.append({"id": "windows", "name": "Fönsterlampor",
                       "entities": _entities(lights["windows_group"]), "schedules": []})
    if lights.get("up"):
        groups.append({"id": "up", "name": "Uppe", "entities": _entities(lights["up"]), "schedules": []})
    return normalize({"groups": groups, "night_skip": lights.get("night_skip") or {},
                      "skip": lights.get("skip") or []})


def load() -> dict:
    """Menyns konfig; saknas den läses den handredigerade lights-konfigen in (skrivs inte över)."""
    saved = ew_settings.get(KEY)
    if isinstance(saved, dict) and saved.get("groups") is not None:
        return normalize(saved)
    return from_legacy(ew_settings.get("lights"))


def _legacy_sync(config: dict, lights) -> dict:
    """Speglar fönster/uppe-grupperna till legacy-nycklarna så ewapp-knapparna följer menyn.
    Övriga legacy-nycklar (handredigerade) bevaras."""
    out = dict(lights) if isinstance(lights, dict) else {}
    by_id = {g["id"]: g for g in config["groups"]}
    if "windows" in by_id:
        out["windows_group"] = by_id["windows"]["entities"]
    if "up" in by_id:
        out["up"] = by_id["up"]["entities"]
    out["night_skip"] = config["night_skip"]
    out["skip"] = config["skip"]
    return out


def save(raw) -> dict:
    config = normalize(raw)
    ew_settings.update(**{KEY: config, "lights": _legacy_sync(config, ew_settings.get("lights"))})
    return config


def expand(entities, states: dict, skip=()) -> list:
    """Lamporna bakom grupper/listor, grupper i grupper expanderade, utan skip-lamporna."""
    skip = set(skip or [])
    out, seen = [], set()

    def walk(e, depth=0):
        if not isinstance(e, str) or e in seen or depth > 5:
            return
        seen.add(e)
        sub = ((states or {}).get(e) or {}).get("attributes", {}).get("entity_id")
        if isinstance(sub, list) and sub:
            for x in sub:
                walk(x, depth + 1)
        elif e not in skip:
            out.append(e)
    for e in entities or []:
        walk(e)
    return out


def sun_times(day, latitude, longitude, tz):
    """(soluppgång, solnedgång) som aware datetime i tz, NOAA:s ekvationer. None vid polardag/natt."""
    year_days = 366 if calendar.isleap(day.year) else 365
    g = 2 * math.pi / year_days * (day.timetuple().tm_yday - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    lat = math.radians(latitude)
    cos_ha = (math.cos(math.radians(90.833)) / (math.cos(lat) * math.cos(decl))
              - math.tan(lat) * math.tan(decl))
    if not -1 <= cos_ha <= 1:
        return None
    ha = math.degrees(math.acos(cos_ha))
    base = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    sunrise = base + timedelta(minutes=720 - 4 * (longitude + ha) - eq)
    sunset = base + timedelta(minutes=720 - 4 * (longitude - ha) - eq)
    return sunrise.astimezone(tz), sunset.astimezone(tz)


def due(config: dict, now: datetime, latitude, longitude, last_run: dict) -> list:
    """Scheman som ska köras nu: [(nyckel, grupp, schema)]. Fångar upp missade minuter vid
    omstart (CATCH_UP_MIN) men kör aldrig samma schema två gånger samma dag."""
    out = []
    sun = None
    for group in config.get("groups") or []:
        for sched in group.get("schedules") or []:
            if not sched.get("enabled", True) or now.weekday() not in (sched.get("days") or range(7)):
                continue
            if sched["trigger"] == "time":
                h, m = (int(x) for x in sched["time"].split(":"))
                when = now.replace(hour=h, minute=m, second=0, microsecond=0)
            else:
                if sun is None:
                    sun = sun_times(now.date(), latitude, longitude, now.tzinfo) or (None, None)
                base = sun[0] if sched["trigger"] == "sunrise" else sun[1]
                if base is None:
                    continue
                when = base + timedelta(minutes=sched.get("offset_min") or 0)
            key = f"{group['id']}:{sched['id']}"
            if when <= now < when + timedelta(minutes=CATCH_UP_MIN) and last_run.get(key) != now.date().isoformat():
                out.append((key, group, sched))
    return out


def run_due(now: datetime, states: dict, send, latitude, longitude, is_registered=None) -> list:
    """Kör förfallna scheman lokalt. send(entities, action). Returnerar körda nycklar.
    Oregistrerad: scheman körs inte (premium), men inget annat låses."""
    if is_registered is None:
        is_registered = registered()
    if not is_registered:
        return []
    config = load()
    if not any(g.get("schedules") for g in config["groups"]):
        return []
    last_run = ew_settings.get(LAST_RUN_KEY)
    last_run = dict(last_run) if isinstance(last_run, dict) else {}
    done = []
    for key, group, sched in due(config, now, latitude, longitude, last_run):
        ents = expand(group["entities"], states, config["skip"])
        ns = config["night_skip"]
        if sched["action"] == "on" and ns.get("entity"):
            h, f, t = now.hour, ns["from"], ns["to"]
            if (h >= f or h < t) if f > t else (f <= h < t):
                ents = [e for e in ents if e != ns["entity"]]
        if not ents:
            continue          # inget att tända/släcka: markera inte som kört
        result = send(ents, sched["action"])
        if result is False or getattr(result, "shadow_blocked", False):
            continue          # skuggläge/fel är inte kört - försök igen i fönstret
        last_run[key] = now.date().isoformat()
        done.append(key)
    if done:
        ew_settings.update(**{LAST_RUN_KEY: last_run})
    return done
