"""#1021: följ HA-entiteter när användaren byter namn på dem.

EnergyWizard pekar på entity_id i house_config.yaml. Byter man namn i Home
Assistant blir den gamla entiteten unavailable i tysthet. HA:s entitetsregister
har ett stabilt ``id`` per post som överlever namnbytet, så vi sparar
entity_id -> registerid för husets entiteter och känner igen bytet.

Vid ett byte läggs ett alias gammal -> ny (ew_settings ``entity_aliases``).
homeassistant.py läser och skriver via aliaset, så styrningen fortsätter, och
användaren får en notis en gång. Konfigurationsfilen skrivs aldrig om här.
"""
from __future__ import annotations

import json
import re
import time

_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
CHECK_S = 3600
_state = {"at": 0.0}


def config_entities(cfg) -> set[str]:
    out = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            for part in v.split(","):
                part = part.strip()
                if _ENTITY.match(part) and not part.startswith(("http.", "https.")):
                    out.add(part)
    walk(cfg)
    return out


def registry_map(entries) -> dict[str, str]:
    """entity_id -> registrets stabila id."""
    out = {}
    for e in entries or []:
        if isinstance(e, dict) and e.get("entity_id") and e.get("id"):
            out[str(e["entity_id"])] = str(e["id"])
    return out


def device_map(entries) -> dict[str, str]:
    """entity_id -> HA device_id. Låter elmätarens stale-koll skilja
    syskonentiteter på samma fysiska mätare från en annan mätare med
    liknande namn (#1192)."""
    out = {}
    for e in entries or []:
        if isinstance(e, dict) and e.get("entity_id") and e.get("device_id"):
            out[str(e["entity_id"])] = str(e["device_id"])
    return out


def detect(cfg_entities, registry: dict, known: dict, aliases: dict):
    """(ny known, nya alias, [(gammal, ny)] som just upptäckts)."""
    known = dict(known) if isinstance(known, dict) else {}
    aliases = dict(aliases) if isinstance(aliases, dict) else {}
    by_id = {rid: eid for eid, rid in registry.items()}
    found = []
    for eid in sorted(cfg_entities):
        if eid in registry:
            known[eid] = registry[eid]
            aliases.pop(eid, None)            # finns igen under gamla namnet: inget alias
            continue
        rid = known.get(eid)
        new = by_id.get(rid) if rid else None
        if new and new != eid and aliases.get(eid) != new:
            aliases[eid] = new
            found.append((eid, new))
    return known, aliases, found


def _fetch_registry():
    import charger_history
    import homeassistant
    url = charger_history.ws_url(homeassistant._BASE)
    token = homeassistant._HEADERS.get("Authorization", "").replace("Bearer ", "")
    if not url or not token:
        return None
    ws = charger_history._connect(url)
    try:
        if json.loads(ws.recv()).get("type") != "auth_required":
            return None
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        if json.loads(ws.recv()).get("type") != "auth_ok":
            return None
        ws.send(json.dumps({"id": 1, "type": "config/entity_registry/list"}))
        return charger_history._recv_result(ws, 1)
    finally:
        ws.close()


def tick(cfg, now=None, fetch=_fetch_registry) -> list[tuple[str, str]]:
    """Högst en gång i timmen: upptäck namnbyten, spara alias, ge nya byten för notis."""
    # main.py skickar en datetime; tick räknar i epoch-sekunder. Utan den
    # här omvandlingen kastade varje varv TypeError (Anton 2026-12-18).
    if hasattr(now, "timestamp"):
        now = now.timestamp()
    now = time.time() if now is None else float(now)
    if now - _state["at"] < CHECK_S:
        return []
    _state["at"] = now
    try:
        entries = fetch()
    except Exception:
        return []
    if not entries:
        return []
    import ew_settings
    known, aliases, found = detect(config_entities(cfg), registry_map(entries),
                                   ew_settings.get("entity_registry_ids"),
                                   ew_settings.get("entity_aliases"))
    try:
        ew_settings.update(entity_registry_ids=known, entity_aliases=aliases,
                           entity_device_ids=device_map(entries))
    except OSError:
        # Alias är en cache, inte styrning: går inställningarna inte att
        # spara (t.ex. /data ej skrivbar) ska tick ändå inte krascha
        # motorvarvet varje timme. Nästa timme försöker den igen.
        pass
    return found


def message(old: str, new: str) -> str:
    return (f"{old} heter nu {new} i Home Assistant. EnergyWizard följer med automatiskt. "
            "Uppdatera gärna valet under Inställningar så att namnet stämmer där också.")
