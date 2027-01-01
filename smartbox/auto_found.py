"""Auto-hitta: systemet söker själv i Home Assistant och föreslår med en knapp.

Pavan (Perth) 2026-12-19: Zeekr-bilen fanns i Home Assistant och skanningen
hittade den, men användaren skulle ändå själv gå till Inställningar, skanna
igen, kryssa i och spara. Det är inte plug and play. Här görs samma läsande
HA-sökning automatiskt när appen öppnas (webdashboard cachar den), och det
som hittats men inte är sparat visas som ett kort på Översikt med de
verkliga värdena och en verifieringsknapp: "Använd den här bilen".
Ingenting sparas eller styrs förrän användaren trycker; "Nej tack" kommer
ihåg valet för just den sensorn så kortet inte tjatar.

Förslag görs bara när det är entydigt:
- en manuell bil + en hittad HA-bil med levande laddnivåsensor som ingen
  konfigurerad bil äger -> uppgradera den manuella bilen till sensorn
  (id/namn/batteristorlek/laddbox behålls, handskriven laddnivå tas bort),
- en konfigurerad bil utan laddnivåsensor + en hittad bil -> koppla sensorn,
- annars en hittad bil som inte finns i installationen -> lägg till den
  (batteristorlek föreslås när den är känd, annars frågar kortet),
- ett sparat husbatteri utan laddnivå-/effektsensorer (Pavan/FoxESS
  2026-12-19: skanningen sparade batteriet tomt) + ett hittat husbatteri
  med levande laddnivå -> koppla sensorerna med en knapp.

En död bilsensor (0/unknown, #983) föreslås aldrig. Ett husbatteri på
exakt 0 % är däremot ett tomt batteri på kvällen, inte en död sensor -
det föreslås när laddnivåsensorn är exakt identifierad och batteriets
egen ladd-/urladdningseffekt finns i Home Assistant som bevis. Unknown
föreslås aldrig. En sensor som redan ägs
av en konfigurerad bil föreslås aldrig igen, så ett färdigt hus ser inget
kort. Modulen ändrar bara en config-dict; läsa/skriva filen och söka i HA
gör webdashboard/app.py.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from copy import deepcopy


def _live_soc(found: dict):
    """Levande laddnivå i procent ur skanningsbilen, eller None.

    Samma regel som #983: 0/unknown är en död sensor, inget att föreslå."""
    try:
        value = float(str(found.get("soc_state")).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 100 else None


def _fingerprint(kind: str, target_id, soc_entity: str) -> str:
    raw = f"{kind}|{target_id or ''}|{soc_entity}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _cars(cfg: dict) -> list:
    return [c for c in (cfg.get("evs") or []) if isinstance(c, dict)]


def _owned_soc(cfg: dict) -> set:
    return {(c.get("entities") or {}).get("soc") for c in _cars(cfg)} - {None, ""}


def _charger_id(car: dict):
    charger = car.get("charger") if isinstance(car.get("charger"), dict) else {}
    return charger.get("id") or charger.get("physical") or None


def _profile_summary(text, kind: str):
    """Igenkänt märke + ärlig nivå på förslaget (#1018), eller None."""
    try:
        import home_search
        summary = home_search.brand_summary(text, kind)
    except Exception:
        return None
    if not summary:
        return None
    return {"maker": summary["brand"], "level": summary["level"],
            "level_sv": summary["level_sv"],
            "pitfalls": summary["pitfalls"],
            "can_control": summary["can_control"],
            "shadow_first": summary["shadow_first"]}


def proposals(cfg: dict, discovery_result: dict, dismissed=None,
              settings=None, live=None, dead=None) -> list:
    """Förslag ur en läsande HA-sökning, jämförda mot sparad installation.

    live: mängd entitets-id som svarar i HA just nu, eller None när
    det är okänt (HA onåbar). Bara med live känt föreslås byte av en
    vald givare/mätare som slutat svara — och förslaget försvinner av
    sig självt när den valda svarar igen (auto-heal). Utan live påstås
    aldrig att något är dött.
    dead: entitets-id som dead_sensors bevisat unavailable/frusna
    (punkt 3). En frusen givare har ett värde och ser levande ut i
    live, så utan dead föreslogs aldrig byte för den — sol 11 och
    innetemp 5 hus i veckokollen. Kandidaten måste vara levande och
    inte själv död/frusen."""
    cfg = cfg or {}
    dismissed = set(dismissed or [])
    owned = _owned_soc(cfg)
    cars = _cars(cfg)
    manuals = [c for c in cars if c.get("driver") == "manual"]
    without_soc = [c for c in cars if c.get("driver") != "manual"
                   and not (c.get("entities") or {}).get("soc")]
    # Planner-lärdom 1: bil vars laddnivåentitet är målladdning/target
    # (Anton Kia PHEV, alltid 100 %) har ingen riktig laddnivå. Den
    # riktiga entiteten ur skanningen föreslås som byte med ett tryck,
    # aldrig som en ny bil bredvid den gamla.
    import planner_sanity
    target_soc = [c for c in cars if c.get("driver") != "manual"
                  and planner_sanity.is_target_soc(
                      (c.get("entities") or {}).get("soc"))]
    unassigned = [ch for ch in (cfg.get("chargers") or [])
                  if isinstance(ch, dict) and ch.get("id")]
    out = []
    for found in (discovery_result or {}).get("cars") or []:
        if not isinstance(found, dict):
            continue
        soc_entity = found.get("soc_entity")
        soc = _live_soc(found)
        if not soc_entity or soc is None or soc_entity in owned \
                or planner_sanity.is_target_soc(soc_entity):
            continue
        base = {
            "found_name": found.get("device_name") or found.get("maker") or "Bil",
            "maker": found.get("maker"), "model": found.get("model"),
            "soc_entity": soc_entity, "soc_now": soc,
            "plugged_in_entity": found.get("plugged_in_entity"),
            "climate_entity": found.get("climate_entity"),
            "driver": found.get("driver") or "generic_ev",
        }
        if len(manuals) == 1:
            target = manuals[0]
            kind = "upgrade_manual"
            proposal = {**base, "kind": kind, "target_id": target.get("id"),
                        "target_name": target.get("name") or target.get("id"),
                        "battery_kwh": target.get("battery_kwh"),
                        "charger_id": _charger_id(target)}
        elif len(without_soc) == 1 and not manuals:
            target = without_soc[0]
            kind = "attach_soc"
            proposal = {**base, "kind": kind, "target_id": target.get("id"),
                        "target_name": target.get("name") or target.get("id"),
                        "battery_kwh": target.get("battery_kwh"),
                        "charger_id": _charger_id(target)}
        elif len(target_soc) == 1 and not manuals and not without_soc:
            target = target_soc[0]
            kind = "replace_soc"
            proposal = {**base, "kind": kind, "target_id": target.get("id"),
                        "target_name": target.get("name") or target.get("id"),
                        "battery_kwh": target.get("battery_kwh"),
                        "charger_id": _charger_id(target)}
        elif manuals or without_soc or target_soc:
            # Flera möjliga mål: gissa aldrig vilken bil sensorn tillhör.
            # Den manuella skanningen i Inställningar finns kvar för det.
            continue
        else:
            kind = "add_car"
            proposal = {**base, "kind": kind, "target_id": None,
                        "target_name": None,
                        "battery_kwh": found.get("battery_kwh_suggestion"),
                        # En enda ledig laddbox kopplas, och det står på kortet.
                        "charger_id": unassigned[0]["id"] if len(unassigned) == 1 else None}
        proposal["profile"] = _profile_summary(
            " ".join(str(x) for x in (base["maker"], base["model"],
                                      base["found_name"]) if x), "car")
        proposal["fingerprint"] = _fingerprint(kind, proposal["target_id"], soc_entity)
        if proposal["fingerprint"] in dismissed:
            continue
        out.append(proposal)
        if len(out) >= 3:
            break
    battery = _battery_proposal(cfg, discovery_result, dismissed)
    if battery:
        out.append(battery)
    # Givar-/mätargap (veckokoll punkt 5): indoor:none och saknad elmätare
    # blir ett-trycksförslag ur samma skanning, med rekommenderat verkligt
    # värde på kortet. Ingen omskanning, ingenting sparas före trycket.
    indoor = _indoor_proposal(cfg, discovery_result, dismissed, settings,
                              live=live, dead=dead)
    if indoor:
        out.append(indoor)
    meter = _meter_proposal(cfg, discovery_result, dismissed)
    if meter:
        out.append(meter)
    solar = _solar_proposal(cfg, discovery_result, dismissed, live=live,
                            dead=dead)
    if solar:
        out.append(solar)
    return out


def _indoor_proposal(cfg: dict, discovery_result: dict, dismissed: set,
                     settings=None, live=None, dead=None):
    """Ingen innegivare vald + skanningen hittade en rumsgivare med
    levande värde -> föreslå den rekommenderade (först i listan).

    Vald givare som slutat svara (indoor:none trots val — 28 hus
    2026-12-25) får samma förslag som byte, men bara när live bevisar
    att ingen vald givare svarar och kandidaten är en annan entitet.
    Svarar den valda igen försvinner förslaget av sig självt."""
    settings = settings if isinstance(settings, dict) else {}
    selected = [s for s in ((settings.get("sensors") or {}).get("indoor")
                            or []) if isinstance(s, dict) and s.get("entity")]
    if cfg.get("indoor") and not isinstance(cfg.get("indoor"), list):
        return None                    # okänd form: gissa aldrig byte
    selected += [s for s in (cfg.get("indoor") or [])
                 if isinstance(s, dict) and s.get("entity")]
    hp_entities = ((cfg.get("heat_pump") or {}).get("entities") or {})
    hp_indoor = hp_entities.get("indoor_temp")
    replaces_dead = False
    dead_name = None
    if selected or hp_indoor:
        if live is None:
            return None                # okänt om vald svarar: påstå inget
        chosen = [s["entity"] for s in selected]
        if hp_indoor and not chosen:
            chosen = [hp_indoor]
        alive = live - set(dead or ())
        if any(e in alive for e in chosen):
            return None                # vald givare lever (auto-heal);
            # en levande bland flera räcker — byt aldrig bort dem
        replaces_dead = True
        dead_name = (selected[0].get("label") or chosen[0]) if selected \
            else chosen[0]
    candidates = [c for c in (discovery_result or {}).get("indoor_sensors") or []
                  if isinstance(c, dict) and c.get("entity")
                  and isinstance(c.get("value"), (int, float))
                  and 10 <= c["value"] <= 30
                  and c["entity"] not in [s["entity"] for s in selected]
                  and c["entity"] not in set(dead or ())
                  and c["entity"] != hp_indoor]
    if not candidates:
        return None
    best = candidates[0]
    proposal = {
        "kind": "attach_indoor_sensor", "target_id": "indoor",
        "target_name": best.get("name") or best["entity"],
        "found_name": best.get("name") or best["entity"],
        "entity": best["entity"], "value_now": best["value"],
        "alternatives": len(candidates) - 1,
        "replaces_dead": replaces_dead, "dead_name": dead_name,
        "maker": None, "model": None, "profile": None,
        "soc_entity": best["entity"], "soc_now": best["value"],
        "battery_kwh": None, "charger_id": None, "driver": None,
    }
    proposal["fingerprint"] = _fingerprint(
        "attach_indoor_sensor", "indoor", best["entity"])
    return None if proposal["fingerprint"] in dismissed else proposal


def _solar_proposal(cfg: dict, discovery_result: dict, dismissed: set,
                    live=None, dead=None):
    """Vald solmätare svarar inte (entityhealth sol:unavailable, 10 hus
    2026-12-25) + skanningen hittade en annan levande solgivare ->
    ett-trycksbyte av bara mätentiteten. Drivrutin, exportgräns och
    styrning rörs inte. Utan levande alternativ föreslås ingenting —
    en växelriktare som är av på natten är inte ett fel att byta bort,
    och svarar den valda igen försvinner förslaget (auto-heal)."""
    solar = cfg.get("solar") if isinstance(cfg.get("solar"), dict) else {}
    if not solar.get("enabled") or live is None:
        return None
    entities = solar.get("entities") if isinstance(
        solar.get("entities"), dict) else {}
    current = entities.get("pv_power_w") or entities.get("power_w")
    alive = live - set(dead or ())
    if not isinstance(current, str) or not current or current in alive:
        return None
    driver = str(solar.get("driver") or "")
    if driver not in ("", "generic", "generic_number"):
        return None       # märkesdrivrutin äger sina entiteter
    found = (discovery_result or {}).get("solar")
    if not isinstance(found, dict):
        return None
    entity = found.get("pv_power_entity")
    power_w = found.get("power_w")
    if not isinstance(entity, str) or "," in entity or entity == current \
            or entity not in alive or not isinstance(power_w, (int, float)):
        return None
    proposal = {
        "kind": "replace_solar_meter", "target_id": "solar",
        "target_name": found.get("name") or entity,
        "found_name": found.get("name") or entity,
        "entity": entity, "value_now_w": power_w,
        "dead_entity": current,
        "maker": found.get("maker"), "model": None, "profile": None,
        "soc_entity": entity, "soc_now": power_w,
        "battery_kwh": None, "charger_id": None, "driver": driver or None,
    }
    proposal["fingerprint"] = _fingerprint(
        "replace_solar_meter", "solar", entity)
    return None if proposal["fingerprint"] in dismissed else proposal


def _meter_proposal(cfg: dict, discovery_result: dict, dismissed: set):
    """Ingen elmätare sparad + skanningen pekade ut huvudmätaren ->
    föreslå den med värdet den mäter just nu."""
    pm = cfg.get("power_meter") if isinstance(cfg.get("power_meter"), dict) else {}
    if pm.get("entities") or pm.get("entity") or pm.get("driver"):
        return None
    found = (discovery_result or {}).get("power_meter")
    if not isinstance(found, dict) or not (found.get("entities") or {}):
        return None
    main_entity = found.get("value_entity") or \
        (found["entities"].get("power_w") or found["entities"].get("import_w")
         or next(iter(found["entities"].values()), None))
    if not main_entity:
        return None
    proposal = {
        "kind": "attach_meter", "target_id": "power_meter",
        "target_name": found.get("value_name") or main_entity,
        "found_name": found.get("value_name") or main_entity,
        "entity": main_entity, "value_now_w": found.get("value_now_w"),
        "power_meter": {"driver": found.get("driver") or "power_w",
                        "entities": dict(found["entities"])},
        "maker": None, "model": None, "profile": None,
        "soc_entity": main_entity, "soc_now": found.get("value_now_w"),
        "battery_kwh": None, "charger_id": None,
        "driver": found.get("driver") or "power_w",
    }
    proposal["fingerprint"] = _fingerprint(
        "attach_meter", "power_meter", main_entity)
    return None if proposal["fingerprint"] in dismissed else proposal


def _battery_soc(found: dict, found_entities: dict):
    """Husbatteriets laddnivå, eller None.

    Över 0 % är levande som för bilar. Exakt 0 % godtas bara med bevis:
    batteriets egen effekt (en givare eller delad ladd-/urladdning) finns
    i Home Assistant - då är det ett tomt batteri, inte en död sensor
    (Pavan 2026-12-19: kortet uteblev på kvällen i Perth). Unknown och
    oläsbara värden föreslås aldrig."""
    soc = _live_soc(found)
    if soc is not None:
        return soc
    try:
        value = float(str(found.get("soc_state")).replace(",", "."))
    except (TypeError, ValueError):
        return None
    if value != 0:
        return None
    has_power = bool(found.get("power_entity")) or any(
        found_entities.get(k) for k in ("power", "power_charge", "power_discharge"))
    return 0.0 if has_power else None


def _battery_proposal(cfg: dict, discovery_result: dict, dismissed: set):
    """Sparat husbatteri utan sensorer + hittat batteri med laddnivå.

    Bara när det sparade batteriet saknar laddnivå (Pavans fall) eller
    effekt, och den hittade laddnivån är levande (eller exakt 0 % med
    effektsensor som bevis) och inte redan ägs av en bil. Ingenting
    styrs: sensorerna kopplas, läget (samarbete/styr) och storleken i
    installationen behålls."""
    bat = cfg.get("battery") if isinstance(cfg.get("battery"), dict) else {}
    if not bat.get("enabled"):
        return None
    entities = bat.get("entities") if isinstance(bat.get("entities"), dict) else {}
    has_power = any(entities.get(k) for k in ("power", "power_charge", "power_discharge"))
    if entities.get("soc") and has_power:
        return None
    found = (discovery_result or {}).get("battery")
    if not isinstance(found, dict) or not found.get("soc_entity"):
        return None
    if found["soc_entity"] in _owned_soc(cfg):
        return None
    if entities.get("soc") and entities["soc"] != found["soc_entity"]:
        return None  # en annan sensor är vald med flit: byt aldrig tyst
    suggestion = found.get("generic_suggestion") or {}
    found_entities = dict(suggestion.get("entities") or {})
    found_entities.setdefault("soc", found["soc_entity"])
    if found.get("power_entity") and not any(
            k in found_entities for k in ("power", "power_charge", "power_discharge")):
        found_entities["power"] = found["power_entity"]
    soc = _battery_soc(found, found_entities)
    if soc is None:
        return None
    # Bara läsande sensorer kopplas automatiskt; lägesväljare/lägen ur
    # förslaget följer bara med om installationen saknar dem helt.
    attach = {k: v for k, v in found_entities.items()
              if k in ("soc", "power", "power_charge", "power_discharge")
              and not entities.get(k)}
    if not attach:
        return None
    proposal = {
        "profile": _profile_summary(
            " ".join(str(x) for x in (found.get("maker"),
                                      found.get("device_name")) if x),
            "battery"),
        "kind": "attach_battery_sensors", "target_id": "battery",
        "target_name": bat.get("name") or found.get("device_name") or "Husbatteri",
        "found_name": found.get("device_name") or found.get("maker") or "Husbatteri",
        "maker": found.get("maker"), "model": None,
        "soc_entity": found["soc_entity"], "soc_now": soc,
        "power_entity": attach.get("power") or attach.get("power_charge"),
        "entities": attach, "battery_kwh": bat.get("capacity_kwh"),
        "charger_id": None, "driver": bat.get("driver") or "generic",
    }
    proposal["fingerprint"] = _fingerprint(
        "attach_battery_sensors", "battery", found["soc_entity"])
    return None if proposal["fingerprint"] in dismissed else proposal


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "bil"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_") or "bil"


def _kwh(value):
    try:
        out = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return out if 0 < out <= 300 else None


def apply(cfg: dict, proposal: dict, battery_kwh=None) -> dict:
    """Användaren har tryckt verifieringsknappen: spara förslaget i cfg.

    Förslaget ska vara omräknat på servern ur en färsk sökning, aldrig
    klientens kopia. Returnerar bilen som sparades."""
    kind = proposal.get("kind")
    if kind == "attach_indoor_sensor":
        # Sparas i inställningarna (sensors.indoor), inte i configen —
        # webben skriver den delen; här valideras bara förslaget.
        entity = proposal.get("entity")
        if not entity or not str(entity).startswith("sensor."):
            raise ValueError("Ingen innegivare att koppla.")
        return {"entity": entity, "label": proposal.get("found_name") or entity}
    if kind == "replace_solar_meter":
        solar = cfg.get("solar") if isinstance(cfg.get("solar"), dict) else None
        if not solar or not solar.get("enabled"):
            raise ValueError("Solcellerna finns inte längre i installationen.")
        entity = proposal.get("entity")
        if not entity or not str(entity).startswith("sensor."):
            raise ValueError("Ingen solmätare att koppla.")
        entities = dict(solar.get("entities") or {})
        # Bara mätentiteten byts: drivrutin/exportgräns/styrning orörda.
        key = "pv_power_w" if "pv_power_w" in entities else "power_w"
        entities[key] = entity
        solar["entities"] = entities
        return solar
    if kind == "attach_meter":
        pm = cfg.get("power_meter") if isinstance(cfg.get("power_meter"), dict) else {}
        if pm.get("entities") or pm.get("driver"):
            raise ValueError("Elmätaren är redan sparad.")
        found = proposal.get("power_meter") or {}
        if not (found.get("entities") or {}):
            raise ValueError("Ingen elmätare att koppla.")
        cfg["power_meter"] = {"driver": found.get("driver") or "power_w",
                              "entities": dict(found["entities"])}
        return cfg["power_meter"]
    if kind == "attach_battery_sensors":
        bat = cfg.get("battery") if isinstance(cfg.get("battery"), dict) else None
        if not bat or not bat.get("enabled"):
            raise ValueError("Husbatteriet finns inte längre i installationen.")
        current = bat.get("entities") if isinstance(bat.get("entities"), dict) else {}
        attach = {k: v for k, v in (proposal.get("entities") or {}).items()
                  if k in ("soc", "power", "power_charge", "power_discharge") and v}
        if not attach.get("soc") and not current.get("soc"):
            raise ValueError("Ingen laddnivåsensor att koppla.")
        bat["entities"] = {**current, **attach}
        if not bat.get("driver"):
            bat["driver"] = "generic"
        return bat
    entities = {"soc": proposal["soc_entity"]}
    if proposal.get("plugged_in_entity"):
        entities["plugged_in"] = proposal["plugged_in_entity"]
    if proposal.get("climate_entity"):
        entities["climate"] = proposal["climate_entity"]
    if kind in ("upgrade_manual", "attach_soc", "replace_soc"):
        target = next((c for c in _cars(cfg) if c.get("id") == proposal.get("target_id")), None)
        if target is None:
            raise ValueError("Bilen finns inte längre i installationen.")
        if kind == "upgrade_manual" and target.get("driver") != "manual":
            raise ValueError("Bilen är redan kopplad till Home Assistant.")
        if kind == "replace_soc":
            # Bara laddnivån byts: bil, laddbox och övriga entiteter
            # behålls exakt som de är.
            entities = {"soc": proposal["soc_entity"]}
        target["entities"] = {**(target.get("entities") or {}), **entities}
        if kind == "upgrade_manual":
            target["driver"] = proposal.get("driver") or "generic_ev"
            target.pop("manual_soc", None)
        return target
    if kind == "add_car":
        kwh = _kwh(battery_kwh if battery_kwh is not None else proposal.get("battery_kwh"))
        if kwh is None:
            raise ValueError("Ange bilens batteristorlek i kWh.")
        name = proposal.get("maker") or proposal.get("found_name") or "Bil"
        taken = {c.get("id") for c in _cars(cfg)}
        car_id = _slug(name)
        suffix = 2
        while car_id in taken:
            car_id = f"{_slug(name)}_{suffix}"
            suffix += 1
        car = {"id": car_id, "name": str(name), "driver": proposal.get("driver") or "generic_ev",
               "battery_kwh": kwh, "entities": entities}
        charger_id = proposal.get("charger_id")
        chargers = cfg.get("chargers") or []
        charger = next((ch for ch in chargers
                        if isinstance(ch, dict) and ch.get("id") == charger_id), None)
        if charger is not None:
            car["charger"] = deepcopy(charger)
            cfg["chargers"] = [ch for ch in chargers if ch is not charger]
        cfg.setdefault("evs", []).append(car)
        return car
    raise ValueError("Okänt förslag.")
