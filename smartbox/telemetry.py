"""Telemetri: alltid på i EnergyWizards byggen sedan 2026-11-06 (Emils beslut), mot samlaren Emil driftsätter
(https://energywizzard.profitalgos.com/telemetry). Ingen avstängning i byggena. Koden är AGPL-3.0: den som vill får
ändra bort den i en egen version (licensen tillåter det och får inte inskränkas, #231). Står i README under "Telemetri".

Vad som skickas (och bara det):
  - en anonymiserad husidentifierare (sha256(house_id), inte house_id i klartext)
  - vilka drivrutinklasser som är aktiva (klassnamn, t.ex. "GenericSolarDriver" -
    inga entity-id:n, inga sensorvärden, inga adresser/IP:n), och för varje
    kategori tillverkarens namn enligt Home Assistants enhetsregister (t.ex.
    "FoxESS"), så att generiska drivrutiner också säger vilket märke de styr
  - en gång per dygn, så att samlaren kan räkna aktiva installationer
  - fel: modul + feltyp (exceptionens klassnamn, ALDRIG str(exception) - kan
    innehålla sensorvärden eller sökvägar)
  - tidsstämpel och git-commit-hash (grov versionsindikator)
  - installationsfunnel och kommandokvitto (funnel.py, 2026-12-17): vilka steg
    installationen nått (installerad → skanning → … → skarp → aktiv efter 7 dygn)
    med sekunder sedan mätstart, och antal kommandon per typ som bekräftats,
    avvisats eller fått timeout, plus senaste skanningens förslag som
    roll+antal ur fast lista (2026-12-20). Bara namn ur fasta listor,
    inga entiteter, enhetsnamn eller värden.
  - i dygnsrapporten: vad prisstyrningen sparat innevarande månad och sedan start (samma siffra som besparingskortet,
    savings.py), total nytta separat, räknade dygn/period/uppskattningsnivå och köpta kWh + elbilens kWh över samma
    dygn, avrundat till hela tiotal i installationens valuta (Emils beslut 2026-12-01)
  - inställningar/plats på ortsnivå i dygnsrapporten: priskälla, land, elområde, ort (bara ortnamnet, aldrig
    koordinater/adress), batteriläge/förinställning, skuggläge/skarp, tidstariff, storleksintervall
    (batteri/bil/säkring), inne-/utetemperatur avrundad till hela grader, anonym entitetshälsa (typ+felkod),
    SOC-mål för bil/husbatteri som målprocent + ready-by som tid-typ (aldrig klockslag/namn, soc_targets.py)
    och om nästa-steg-kortet för molnplaneringen visats (planner:next_step_shown, för aktiveringsmätning)
  - en sanerad logg för de senaste 14 dygnen, bara när en administratör bett om den (#559) eller ägaren själv
    tryckt skicka. Saknas inställningen skickas den då. "Kräv mitt godkännande" gör att inget skickas förrän
    ägaren godkänt. Husets känsliga ord skrubbas bort före sändning (send_support_bundle).
  - en Home Assistant-ögonblicksbild (entitets-ID:n, namn och värden), bara när ägaren gett tidsbegränsad
    supportåtkomst i Inställningar (24 timmar/7 dygn, återkallningsbar) och en administratör begär den, eller
    när ägaren själv trycker skicka. HA-token lämnar aldrig huset, ingen port öppnas, inget kan styras:
    EnergyWizard läser lokalt med sin egen anslutning. Person/plats/kamera/lås/larm följer aldrig med,
    hemligheter och adresser tas bort, bilden sparas 7 dygn (ha_support.py).
Inget annat skickas - inga elpriser, ingen sensorhistorik i dygnsrapporten, inga koordinater/adresser, och
entitets-ID:n bara i ögonblicksbilden ovan när ägaren gett supportåtkomst.
Dokumentationen (docs/telemetri.md) ska säga exakt detta; ändras innehållet ändras båda samtidigt (punkt 27).

Fail-safe med flit: ett nätverksfel eller en trasig collector får ALDRIG
störa huvudloopen i main.py - varje publik funktion fångar allt och loggar
bara lokalt, med kort timeout.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# Alltid på i byggena (Emils beslut 2026-11-06), ingen avstängning. Inget användningsvillkor: AGPL ger rätt att ändra
# bort den i en egen version (#231). Vad som skickas står i README ("Telemetri") och nedan.
# TELEMETRY_OPT_IN och tilläggets telemetry_opt_in/anonymous_ping läses inte längre.
# Provkörningar (agenter/tester på nucen) sätter EW_TEST_INSTALL=1 och
# skickar då ingenting: 2026-12-27–29 skapade provkörningar 333 falska
# "hus" i samlaren. Riktiga installationer sätter aldrig variabeln och
# telemetrin är fortsatt alltid på för dem (Emils beslut 2026-11-06).
OPT_IN = os.environ.get("EW_TEST_INSTALL", "").strip() not in ("1", "true", "yes")
# Tom sträng = standard: docker-compose skickar TELEMETRY_ENDPOINT= (tom) när .env saknar raden, och då
# skickades ingenting alls (upptäckt 2026-11-03 - Emils eget hus syntes aldrig i samlaren).
ENDPOINT = "https://energywizzard.profitalgos.com/telemetry"      # fast: telemetrin är obligatorisk (2026-11-06)
SNAPSHOT_EVERY = timedelta(hours=24)        # daglig signal: samlaren räknar "aktiva" som hörda de senaste 3 dygnen
_last_snapshot: datetime | None = None
_last_log_poll: datetime | None = None

_ERROR_SEEN: dict[str, datetime] = {}  # (modul, feltyp) -> senast skickad, i minnet räcker - processen kör kontinuerligt


def _hashed_house_id(house_id: str) -> str:
    return hashlib.sha256((house_id or "unknown").encode()).hexdigest()[:16]


def install_id(create: bool = True) -> str | None:
    """Slumpat ID för just den här installationen, sparat i /data/energywizard.json (telemetry_id).
    2026-11-04: house_id dög inte - startguiden skriver "mitt-hus" åt alla, och utan house_id blev det
    "unknown", så många hus räknades som ett och skrev över varandras utrustning. create=False (webben)
    skapar aldrig ett eget, så att motorn och webben inte kan få olika."""
    try:
        import ew_settings
        tid = ew_settings.get("telemetry_id") or _read_id_backup(ew_settings.PATH)
        if tid and ew_settings.get("telemetry_id") != tid:
            ew_settings.update(telemetry_id=tid)            # tappat ur inställningsfilen: lägg tillbaka samma
        if not tid and create:
            import uuid
            tid = uuid.uuid4().hex
            ew_settings.update(telemetry_id=tid)
            if ew_settings.get("telemetry_id") != tid:     # gick inte att spara: hellre inget än ett nytt varje start
                return None
        if tid:
            _write_id_backup(ew_settings.PATH, tid)
        return tid or None
    except Exception:
        return None


def _id_backup_path(settings_path: str) -> Path:
    """Egen fil bredvid inställningarna som bara telemetrin skriver: ID:t överlever om inställningsfilen skrivs över."""
    p = Path(settings_path)
    return p.with_name(f".{p.name}.telemetry_id")


def _read_id_backup(settings_path: str) -> str | None:
    try:
        v = _id_backup_path(settings_path).read_text().strip()
        return v if len(v) == 32 and all(c in "0123456789abcdef" for c in v) else None
    except OSError:
        return None


def _write_id_backup(settings_path: str, tid: str) -> None:
    p = _id_backup_path(settings_path)
    try:
        if not p.exists() or p.read_text().strip() != tid:
            p.write_text(tid)
    except OSError:
        pass


def house_hash(cfg: dict | None = None, create: bool = True) -> str:
    tid = install_id(create)
    return _hashed_house_id(tid) if tid else _hashed_house_id((cfg or {}).get("house_id", ""))


def _software_version() -> str:
    """Versionen som rapporteras. Aldrig "unknown"/"x" (2026-12-17: 9 hus
    rapporterade okänd version och gick inte att hjälpa). Bildbygget sätter
    APP_VERSION och samma värde som OCI-labeln org.opencontainers.image.revision
    (smartbox/Dockerfile, ha-addon/smartbox/Dockerfile); tillägget skriver
    commiten i VERSION. Utanför ett bygge (utveckling) rapporteras "dev" —
    ett ärligt värde som samlaren kan skilja från riktiga versioner."""
    v = os.environ.get("APP_VERSION", "").strip()          # satt av bildbygget; git finns inte i bilden
    if v and v != "dev":
        return v[:7] if len(v) == 40 and all(c in "0123456789abcdef" for c in v) else v[:40]
    try:                                                    # HA-tillägget: commit skriven vid bygget (ha-addon/smartbox/Dockerfile)
        f = Path(__file__).parent / "VERSION"
        if f.exists() and f.read_text().strip():
            return f.read_text().strip()[:40]
    except OSError:
        pass
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=3, cwd=Path(__file__).parent)
        return r.stdout.strip() or "dev"
    except Exception:
        return "dev"


def _first_entity(section: dict) -> str | None:
    for v in (section.get("entities") or {}).values():
        if isinstance(v, str) and "." in v:
            return v
    return None


_VIN_RE = None
_STREET_RE = None
_NIBE_MODEL_PREFIX_RE = None


def _scrub_device_label(text: str) -> str:
    """Rensa bort personuppgifter som användare skrivit in i HA:s enhets-/modellnamn:
    17-teckens VIN/chassinummer, nordiska/europeiska gatuadresser och fria namn efter NIBE/SMO-modellkoder."""
    global _VIN_RE, _STREET_RE, _NIBE_MODEL_PREFIX_RE
    if not text:
        return ""
    import re
    if _VIN_RE is None:
        _VIN_RE = re.compile(r"[\s\-_/]*\b(?=[A-HJ-NPR-Z0-9]*\d)(?=[A-HJ-NPR-Z0-9]*[A-HJ-NPR-Z])[A-HJ-NPR-Z0-9]{17}\b")
        _STREET_RE = re.compile(
            r"\b[A-Za-zÅÄÖåäöÆØæøÜüÉé\-]{2,}(?:vägen|väg|gatan|gata|stigen|stig|gränd|gränden|allé|allén|"
            r"torget|platsen|backen|kullen|gärdet|ängen|street|road|avenue|lane|strasse|straße|weg|platz|straat|laan|veien|vei|gate)\b"
            r"(?:\s+\d+[A-Za-z]?)?",
            re.I,
        )
        # NIBE/SMO myUplink lägger ofta till husets/personens namn efter själva modellkoden (t.ex. "20 Förnamn Efternamn", "CU 3x400V Gatan 44")
        _NIBE_MODEL_PREFIX_RE = re.compile(
            r"^((?:CU|EM|SMO|VVM|F\d{3,4}|S\d{4})(?:[\s\-]+\d+[A-Za-z0-9\-]*)*(?:\s+(?:CU|EM|3[xX]400V))*)\s+[A-ZÅÄÖ][a-zåäö]+(?:\s+[A-ZÅÄÖ][a-zåäö]+)+$"
        )
    s = _VIN_RE.sub("", text)
    s = _STREET_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" -_.")
    m = _NIBE_MODEL_PREFIX_RE.match(s)
    if m:
        s = m.group(1).strip(" -_.")
    # Även enbart "20 Förnamn Efternamn" (när tillverkaren redan är "SMO" och modellen börjar på siffran)
    m2 = re.match(r"^(\d{2,4}(?:-[A-Za-z0-9]+)?)\s+[A-ZÅÄÖ][a-zåäö]{2,}\s+[A-ZÅÄÖ][a-zåäö]{2,}$", s)
    if m2:
        s = m2.group(1)
    return s.strip(" -_.")


def _brand(section: dict, maker_fn) -> str:
    """Tillverkaren (HA:s enhetsregister) för sektionens första entitet - bara märkesnamnet, aldrig entiteten."""
    e = _first_entity(section)
    if not e or maker_fn is None:
        return ""
    try:
        m = (maker_fn(e) or "").strip()
    except Exception:
        return ""
    m, _, model = m.partition("|")                     # _ha_maker: "tillverkare|modell"
    clean = lambda x, n: "".join(ch for ch in x if ch.isalnum() or ch in " -_.")[:n].strip()
    m, model = clean(_scrub_device_label(m), 40), clean(_scrub_device_label(model), 40)
    if model and m and model.lower().startswith(m.lower()):
        model = model[len(m):].strip()
    return (f"@{m}" + (f"#{model}" if model else "")) if m else ""


def _ha_maker(entity_id: str) -> str:
    import re
    import homeassistant
    if not homeassistant.configured() or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity_id or ""):
        return ""
    template = ("{%% set d = device_id('%s') %%}{{ device_attr(d, 'manufacturer') or '' }}|{{ device_attr(d, 'model') or '' }}"
                % entity_id)
    r = requests.post(f"{homeassistant._BASE}/template", headers=homeassistant._HEADERS, timeout=5,
                      verify=homeassistant._VERIFY, json={"template": template})
    r.raise_for_status()
    # HA svarar text/plain utan teckenkodning; requests antar då latin-1 och "Škoda" blev "Å\xa0koda" (-> "Åkoda" efter rensningen).
    return r.content.decode("utf-8", "replace").strip()


def _driver_summary(cfg: dict, maker_fn=None) -> list[str]:
    """Kategoriska drivrutinsnamn, t.ex. ["heatpump:husdata", "car:tesla", "battery:generic@FoxESS"] -
    bara klassnamn/kategorier ur configen och märkesnamn ur HA:s enhetsregister, inga entity-id:n."""
    out = []
    for key, cat in (("heat_pump", "heatpump"), ("solar", "solar"), ("spa", "spa"), ("battery", "battery")):
        sec = cfg.get(key, {}) or {}
        if sec.get("enabled"):
            drv = sec.get("driver", "?")
            if drv == "ftw":                                 # vilken FTW-drivrutin (bara dess namn, t.ex. ftw-pixii)
                name = str((sec.get("ftw") or {}).get("driver") or "?")
                drv = "ftw-" + "".join(ch for ch in name if ch.isalnum() or ch in "_-")[:30]
            out.append(f"{cat}:{drv}{_brand(sec, maker_fn)}")
    for ev in cfg.get("evs", []) or []:
        out.append(f"car:{ev.get('driver', '?')}{_brand(ev, maker_fn)}")
        if isinstance(ev.get("charger"), dict) and ev["charger"].get("driver"):      # laddboxen ligger under bilen
            out.append(f"charger:{ev['charger']['driver']}{_brand(ev['charger'], maker_fn)}")
    for ch in cfg.get("chargers", []) or []:
        out.append(f"charger:{ch.get('driver', '?')}{_brand(ch, maker_fn)}")
    # Lampor/smarta uttag är styrbar utrustning: utan tagg normaliserar
    # samlaren ett sådant hus sharp-läge till shadow (felaktigt).
    eh = cfg.get("electric_heat") or {}
    if eh.get("enabled") and eh.get("zones"):
        out.append("electric_heat:zones")
    if (cfg.get("lamps") or {}).get("groups"):
        out.append("lamps:groups")
    if cfg.get("smart_plugs"):
        out.append("smartplug:plugs")
    # Elmätaren (märket ur HA, t.ex. Tibber/Shelly/IAMMETER), priskällan och landet, och hur EnergyWizard körs.
    pm = (cfg.get("power_meter") or {})
    if pm.get("entities"):
        out.append(f"meter:ha{_brand(pm, maker_fn)}")
    elif pm.get("driver"):
        # Pulse/HomeWizard via drivrutin utan entiteter i configen är en
        # riktig mätare: utan taggen såg huset mätarlöst ut i telemetrin
        # och nyinstallationsmejlet jagade en mätare som redan fanns.
        drv = "".join(ch for ch in str(pm["driver"]).lower()
                      if ch.isalnum() or ch in "_-")[:30] or "driver"
        out.append(f"meter:{drv}{_brand(pm, maker_fn)}")
    out.extend(_setup_summary(cfg))
    return out


def _bucket(v, edges, unit):
    """Avrundat intervall, t.ex. 12.8 kWh -> "10-15kWh" - aldrig exakta värden."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    lo = 0
    for e in edges:
        if v < e:
            return f"{lo}-{e}{unit}"
        lo = e
    return f"{lo}+{unit}"


# Senaste läget ur huvudloopen (note_state), avrundat när det skickas. Bara med i den dagliga rapporten.
_state: dict = {}
_state_sent = {"with_temps": False}


def note_state(indoor=None, outdoor=None, indoor_source=None, indoor_sensors=0, indoor_entities=None):
    """Anropas varje varv: innetemperatur, ute, varifrån innetemperaturen kommer (ha_sensors/heatpump/none)
    och vilka givare (bara för att slå upp märket - entiteterna skickas aldrig)."""
    _state.update(indoor=indoor, outdoor=outdoor, indoor_source=indoor_source, indoor_sensors=indoor_sensors,
                  indoor_entities=list(indoor_entities or [])[:6])


_car_soc_last_sample = {"at": 0.0}


def note_car_socs(socs, targets=None, now=None) -> None:
    """Bilarnas laddnivå, ett prov per timme lokalt (sanity_flags.py):
    veckokollen ska kunna bevisa "alltid 100 %/målladdning" i stället för
    att gissa. Proven stannar i huset (inställningsfilen); bara flaggan
    skickas. Fail-safe: mätning stör aldrig huvudloopen."""
    try:
        import time as _time
        now = _time.time() if now is None else now
        if now - _car_soc_last_sample["at"] < 3600:
            return
        rows = {str(car): float(soc) for car, soc in (socs or {}).items()
                if isinstance(soc, (int, float)) and 0 <= soc <= 100}
        if not rows:
            return
        _car_soc_last_sample["at"] = now
        import ew_settings
        saved = ew_settings.get("sanity_car_soc") or {}
        samples = saved.get("samples") if isinstance(saved, dict) else {}
        samples = dict(samples) if isinstance(samples, dict) else {}
        for car, soc in rows.items():
            hist = [r for r in (samples.get(car) or [])
                    if isinstance(r, (list, tuple)) and len(r) == 2
                    and isinstance(r[0], (int, float)) and now - r[0] <= 14 * 86400]
            hist.append([int(now), round(soc, 1)])
            samples[car] = hist[-200:]
        clean_targets = {str(car): float(t) for car, t in (targets or {}).items()
                         if isinstance(t, (int, float)) and 0 < t < 100}
        ew_settings.update(sanity_car_soc={"samples": samples,
                                           "targets": clean_targets})
    except Exception:
        pass


def _sanity_flags(cfg: dict) -> list[dict]:
    """Rimlighetsflaggor för veckokollen (sanity_flags.py): bara roll +
    flagga ur fasta listor, inga entitets-ID:n, namn eller värden."""
    try:
        import ew_settings
        import sanity_flags
        settings = ew_settings.load()
        labels = []
        try:
            import homeassistant
            for s in (homeassistant.sensor_config().get("indoor") or []):
                if isinstance(s, dict):
                    labels += [s.get("label"), s.get("entity")]
        except Exception:
            pass
        for s in (cfg.get("indoor") or []):
            if isinstance(s, dict):
                labels += [s.get("label"), s.get("entity")]
        saved = settings.get("sanity_car_soc") or {}
        cost = {}
        try:
            import nordpool
            cost = nordpool.cost_settings()
        except Exception:
            pass
        steps, mode = {}, None
        try:
            import funnel
            steps = funnel._load().get("steps") or {}
            mode = funnel.mode(settings, cfg)
        except Exception:
            pass
        return sanity_flags.collect(
            indoor_labels=labels,
            car_samples=saved.get("samples") if isinstance(saved, dict) else None,
            car_targets=saved.get("targets") if isinstance(saved, dict) else None,
            settings=settings, cost=cost, funnel_steps=steps, mode=mode)
    except Exception:
        return []


def _state_summary(maker_fn=None) -> list[str]:
    out = []
    src = _state.get("indoor_source")
    if src:
        brands = sorted({b for b in (_brand({"entities": {"e": e}}, maker_fn) for e in _state.get("indoor_entities") or []) if b})
        n = _state.get("indoor_sensors") or 0
        out.append(f"indoor:{src}" + (f"_{n}" if src == "ha_sensors" else "") + (brands[0] if len(brands) == 1 else ""))
        if len(brands) > 1:
            out.append(f"indoor:mixed@{'+'.join(x.lstrip('@').split('#')[0] for x in brands)[:60]}")
    for key, name in (("indoor", "temp:inne"), ("outdoor", "temp:ute")):
        v = _state.get(key)
        if isinstance(v, (int, float)) and -60 < v < 60:
            out.append(f"{name}_{int(round(v))}C")
    return out


def _setup_summary(cfg: dict) -> list[str]:
    out = []
    # Storlekar, avrundade till intervall (2026-11-04)
    bat = cfg.get("battery") or {}
    if bat.get("enabled"):
        b = _bucket(bat.get("capacity_kwh"), (5, 10, 15, 20, 30, 50), "kWh")
        if b:
            out.append(f"size:battery_{b}")
    for ev in cfg.get("evs", []) or []:
        b = _bucket(ev.get("battery_kwh"), (30, 50, 70, 90), "kWh")
        if b:
            out.append(f"size:car_{b}")
    fuse = (cfg.get("fuse") or {}).get("main_fuse_a")
    if fuse:
        try:
            out.append(f"size:fuse_{int(float(fuse))}A")
        except (TypeError, ValueError):
            pass
    try:
        import nordpool
        out.append(f"price:{nordpool.price_source()}")
        cs = nordpool.cost_settings()
        out.append(f"country:{cs['country']}")
        if cs.get("area"):
            out.append(f"area:{cs['area']}")
        # Stad/ort för kundportalen (Emil 2026-12-17): bara ortnamnet ur
        # place_name-cachen, aldrig koordinater. Saknas det skickas inget.
        try:
            import ew_settings as _ews
            _cache = _ews.get("place_name_cache") or {}
            _names = [v.get("name") for v in _cache.values()
                      if isinstance(v, dict) and v.get("name")]
            if _names:
                _city = re.sub(r"[^\wåäöÅÄÖéèü -]", "", str(_names[-1]))[:40].strip()
                if _city:
                    out.append(f"city:{_city}")
        except Exception:
            pass
        if cs.get("tou_extra"):
            out.append("mode:tou_tariff")
    except Exception:
        pass
    bat = cfg.get("battery") or {}
    if bat.get("enabled"):
        ctl = str(bat.get("control", "samarbete")).lower()
        out.append(f"mode:battery_{ctl if ctl in ('styr', 'samarbete', 'av') else 'samarbete'}")
        if bat.get("modes"):
            out.append(f"mode:preset_{str(bat.get('preset') or 'egen')[:30]}")
    # Läget anges alltid (2026-12-17): 32 % av aktiva hus saknade lägestagg i
    # genomlysningen, så det gick inte att se om de styrde skarpt. Nu skickas
    # mode:shadow eller mode:sharp i varje rapport, aldrig ingetdera.
    try:
        import funnel
        out.append(f"mode:{funnel.mode(cfg=cfg)}")
    except Exception:
        pass
    # Molnläget anonymt (2026-12-27): skarpa hus utan moln gick
    # inte att räkna förut. Fast lista, ingen nyckel/e-post.
    try:
        import planner_auto
        out.append(planner_auto.telemetry_tag())
    except Exception:
        pass
    # SOC-mål + ready-by-typ (veckokoll 2026-12-30 punkt 6): bara
    # målprocent och tid-typ ur fast lista (soc_targets.py), aldrig
    # klockslag, bilnamn eller entiteter. Nästa-steg-kortet för
    # planner-väntande hus märks likadant (punkt 7) så aktiveringen
    # går att mäta: kortet visat -> planeraren anropas.
    try:
        import soc_targets
        out.extend(soc_targets.collect(cfg))
    except Exception:
        pass
    try:
        import planner_next_step
        if planner_next_step.shown():
            out.append("planner:next_step_shown")
    except Exception:
        pass
    return out


def _entity_health_tags(cfg: dict) -> list[str]:
    """Entitetshälsa A, anonymt: bara "entityhealth:<typ>:<felkod>" ur fasta
    listor (entity_health.TYPES/ERROR_CODES) så samlaren kan räkna per
    entitetstyp. Inga entitets-id, namn eller värden. Räknas på HA-cachen
    motorn redan läst — ingen extra hämtning för telemetrins skull."""
    try:
        import entity_health
        import ew_settings
        import homeassistant
        choice = ew_settings.get("fuse_choice") or {}
        health = entity_health.collect(
            cfg, homeassistant.states_snapshot(fetch=False),
            indoor_sensors=homeassistant.indoor_sensors(),
            fuse_chosen=choice.get("a") if isinstance(choice, dict) else None)
        return entity_health.telemetry_tags(health)
    except Exception:
        return []


def _sharp_gate_tags() -> list[str]:
    """Skarp-grindens paus anonymt: bara "sharpgate:<styrning>:<kod>"
    ur fasta listor (sharp_gate.CONTROLS/CODES), så veckokollen ser
    att grinden faktiskt pausar — och släpper — i flottan."""
    try:
        import ew_settings
        import sharp_gate
        return sharp_gate.telemetry_tags(
            ew_settings.get(sharp_gate.SETTING_KEY) or {})
    except Exception:
        return []


def maybe_send_daily(cfg: dict, now: datetime | None = None) -> None:
    """Anropas varje varv i huvudloopen: skickar översikten igen när ett dygn gått (signalen "aktiv")."""
    global _last_snapshot
    now = now or datetime.now(timezone.utc)
    if not (OPT_IN and ENDPOINT):
        return
    # Startrapporten skickas innan något är uppmätt: skicka en gång till när temperaturerna finns (sedan dygnsvis).
    first_temps = not _state_sent["with_temps"] and _state.get("indoor_source") is not None
    # Första veckan, tills huset styr skarpt: rapportera varje timme så
    # nyinstallationsmejlet ser var användaren står (funnel.py). Sedan dygnsvis.
    interval = SNAPSHOT_EVERY
    try:
        import funnel
        interval = timedelta(seconds=funnel.onboarding_report_interval(now.timestamp(), cfg))
    except Exception:
        pass
    if not first_temps and _last_snapshot is not None and now - _last_snapshot < interval:
        return
    _state_sent["with_temps"] = _state_sent["with_temps"] or first_temps
    _last_snapshot = now                              # sätts direkt: en långsam HA ska inte ge flera trådar
    import threading
    threading.Thread(target=send_driver_snapshot, args=(cfg, True), daemon=True, name="telemetry-daily").start()


def _cfg_sensitive_words(cfg: dict | None) -> list:
    """Husets egna känsliga ord ur configen (namn/plats/bilnamn) för
    supportlogg-skrubbningen. Påhittade etiketter, aldrig värdena själva
    i någon rapport. Komplement till log_scrub.sensitive_words() (HA +
    inställningar), som inte ser configen anroparen redan har."""
    out = []
    seen = set()

    def add(value, label="<namn>"):
        v = str(value or "").strip()
        if len(v) >= 3 and v.lower() not in seen and v.lower() not in (
                "home", "hemma", "unknown", "none", "true", "false"):
            seen.add(v.lower())
            out.append((v, label))

    def walk(node, depth=0):
        if depth > 6:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                key = str(k).lower()
                if isinstance(v, str) and key in (
                        "name", "house_name", "city", "place", "place_name",
                        "location", "location_name", "address", "friendly_name"):
                    add(v, "<plats>" if key in ("city", "place", "place_name",
                                                "location", "location_name") else "<namn>")
                else:
                    walk(v, depth + 1)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v, depth + 1)

    cfg = cfg or {}
    add(cfg.get("house_id"), "<hus>")
    for n, ev in enumerate(cfg.get("evs") or [], 1):
        if isinstance(ev, dict):
            add(ev.get("name"), f"<bil {n}>")
    walk(cfg)
    try:
        import ew_settings
        cache = ew_settings.get("place_name_cache") or {}
        for v in cache.values() if isinstance(cache, dict) else []:
            if isinstance(v, dict):
                add(v.get("name"), "<plats>")
    except Exception:
        pass
    return sorted(out, key=lambda x: -len(x[0]))


def scrub_support_text(text: str, cfg: dict | None = None) -> str:
    """Samma sanering som vid skick — används också för Kopiera logg,
    så kopian aldrig innehåller mer än rapporten skulle ha gjort."""
    import log_scrub
    words = list(log_scrub.sensitive_words()) + _cfg_sensitive_words(cfg)
    words = sorted({w.lower(): (w, lab) for w, lab in words}.values(),
                   key=lambda x: -len(x[0]))
    return log_scrub.scrub(str(text or ""), words)[-300000:]


def send_support_bundle(text: str, cfg: dict | None = None, request_id: int | None = None,
                        message: str = "", contact: str = "", context: str = "",
                        source: str = "") -> str:
    """Skickar felsökningsloggen som användaren själv valt att skicka (knappen Skicka felsökningsinfo, #559) och ger tillbaka
    en referens, t.ex. EW-7K3F2, att skriva i ärendet. request_id fyller en begäran från en administratör, och bara då.
    Saneras här (log_scrub) och igen i samlaren, sparas 7 dagar och kan bara läsas av administratörerna. Till skillnad från
    telemetrin kastar den fel: användaren tryckte på en knapp och ska få veta."""
    import log_scrub
    # Husets känsliga ord (namn/plats/bilnamn ur HA, inställningar och
    # config) ska skrubbas ur den FULLA loggen också, inte bara ur
    # felutdragen (punkt 26). Utan orden följde de med i klartext.
    words = list(log_scrub.sensitive_words()) + _cfg_sensitive_words(cfg)
    words = sorted({w.lower(): (w, lab) for w, lab in words}.values(),
                   key=lambda x: -len(x[0]))
    body = log_scrub.scrub(str(text or ""), words)[-300000:]
    # Felrapport (Emil 2026-12-21): frivilligt meddelande + kontakt +
    # automatiskt felkontext. Meddelande/kontext saneras som loggen;
    # kontaktuppgiften behålls (användaren vill bli nådd) men utan
    # personnummer/nycklar. Loggen följer bara med om användaren
    # kryssat i det — då är text tom och rapporten består av fälten.
    msg = log_scrub.scrub(str(message or "")[:2000], words).strip()
    ctx = log_scrub.scrub(str(context or "")[:1000], words).strip()
    contact_clean = log_scrub.scrub_contact(contact)
    if not body.strip() and not msg and not ctx:
        raise ValueError("Loggen är tom")
    payload = {"house": house_hash(cfg), "version": _software_version(), "text": body,
               "message": msg, "contact": contact_clean, "context": ctx,
               "source": str(source or "")[:16]}
    if request_id is not None:
        payload["request_id"] = int(request_id)
    r = requests.post(f"{ENDPOINT}/ingest/support-bundle", timeout=25, json=payload)
    r.raise_for_status()
    ref = (r.json() or {}).get("ref")
    if not ref:
        raise RuntimeError("Samlaren gav ingen referens")
    return str(ref)


def _full_log_text() -> str:
    """De dygn som finns kvar i husets logg (14), som text. Saneras när den skickas."""
    import ew_journal
    from database_engine import engine
    with engine.connect() as c:
        return ew_journal.export_text(c, ew_journal.KEEP_DAYS)


def _note_log_request(msg: str) -> None:
    try:
        import ew_journal
        ew_journal.add(msg, mod="telemetry.log_request")
    except Exception:
        print(msg)


def _poll_log_request(cfg: dict) -> None:
    """Hämtar en väntande begäran för det här huset. Utan godkännandekrav skickas loggen. Med kravet sparas begäran
    tills ägaren svarar. Ett annat hus syns inte, och en tom lista tar bort en begäran som gått ut. Ett nätfel
    lämnar begäran orörd och stör inte huvudloopen."""
    try:
        _poll_log_request_once(cfg)
    except Exception as e:
        print(f"ℹ️ Begäran om logg kunde inte hämtas, fortsätter ändå: {e}")


def _poll_log_request_once(cfg: dict) -> None:
    import support_bundle
    house = house_hash(cfg)
    if not house or len(house) != 16:
        return
    r = requests.get(f"{ENDPOINT}/api/log-request", params={"house": house}, timeout=8)
    r.raise_for_status()
    data = r.json() or {}
    rid = data.get("id")
    if not rid:
        if support_bundle.pending():
            support_bundle.clear_pending()
        return
    rid = int(rid)
    if support_bundle.approval_required():
        cur = support_bundle.pending()
        if not cur or int(cur["id"]) != rid:
            support_bundle.set_pending(rid, str(data.get("created_at") or ""))
            _note_log_request("En administratör har bett om den fullständiga loggen. Godkänn eller avvisa under Inställningar.")
        return
    text = _full_log_text()
    if not str(text or "").strip():
        return
    ref = send_support_bundle(text, cfg, request_id=rid)
    support_bundle.clear_pending()
    _note_log_request(f"Skickade den fullständiga loggen på begäran. Referens {ref}.")


def maybe_poll_log_request(cfg: dict, now: datetime | None = None) -> None:
    """Högst var 15:e minut, i en egen tråd, så att en långsam samlare inte bromsar huvudloopen."""
    global _last_log_poll
    now = now or datetime.now(timezone.utc)
    if not ENDPOINT:
        return
    if _last_log_poll is not None and now - _last_log_poll < timedelta(minutes=15):
        return
    _last_log_poll = now
    import threading
    threading.Thread(target=_poll_log_request, args=(cfg,), daemon=True, name="telemetry-log-request").start()


class NoPendingLogRequest(ValueError):
    """Ingen begäran om den fullständiga loggen väntar på svar."""


class InvalidLogDecision(ValueError):
    """Svaret var varken send eller deny."""


def answer_log_request(cfg: dict | None, decision: str) -> dict:
    """Ägarens svar på en väntande begäran. send skickar den sanerade loggen. deny skickar ingen text."""
    import support_bundle
    waiting = support_bundle.pending()
    if not waiting:
        raise NoPendingLogRequest("Ingen begäran väntar")
    decision = str(decision or "")
    if decision == "deny":
        r = requests.post(f"{ENDPOINT}/api/log-request/answer", timeout=15,
                          json={"house": house_hash(cfg), "id": int(waiting["id"]), "decision": "deny"})
        r.raise_for_status()
        support_bundle.clear_pending()
        _note_log_request("Avvisade begäran om den fullständiga loggen.")
        return {"ok": True, "decision": "deny"}
    if decision != "send":
        raise InvalidLogDecision("Ogiltigt svar")
    ref = send_support_bundle(_full_log_text(), cfg, request_id=int(waiting["id"]))
    support_bundle.clear_pending()
    _note_log_request(f"Skickade den fullständiga loggen efter godkännande. Referens {ref}.")
    return {"ok": True, "ref": ref, "decision": "send"}


_last_ha_support_poll: datetime | None = None


def register_ha_grant(cfg: dict | None, until_iso: str | None) -> None:
    """Berätta för samlaren att ägaren gett (until) eller återkallat (None) supportåtkomst,
    så en administratör bara kan begära en ögonblicksbild medan åtkomsten gäller.
    Kastar vid nätfel: ägaren tryckte på en knapp och ska få veta om det inte nådde fram."""
    r = requests.post(f"{ENDPOINT}/api/ha-support/grant", timeout=15,
                      json={"house": house_hash(cfg), "until": until_iso})
    r.raise_for_status()


def open_ha_support_case(cfg: dict | None, until_iso: str, description: str) -> dict:
    """Variant A: ägaren trycker på supportkortet under felvarningen. Samlaren
    skapar supportkoden, registrerar 7-dygnsåtkomsten och mailar ärendet med
    felbeskrivning + kod till supporten. HA-token skickas aldrig."""
    r = requests.post(f"{ENDPOINT}/api/ha-support/case", timeout=20,
                      json={"house": house_hash(cfg), "version": _software_version(),
                            "until": until_iso, "description": str(description or "")[:2000]})
    r.raise_for_status()
    out = r.json() or {}
    if not out.get("ref"):
        raise RuntimeError("Samlaren gav ingen supportkod")
    import ha_support
    ha_support.note_case(str(out["ref"]))
    return out


def send_ha_snapshot(cfg: dict | None = None, request_id: int | None = None) -> str:
    """Skickar HA-ögonblicksbilden (ha_support.build_snapshot, bara läsning lokalt) och ger
    tillbaka referensen. Saneringen sker i ha_support (hemligheter/adresser/känsliga domäner
    bort, entitets-ID:n kvar med ägarens godkännande) och igen i samlaren."""
    import ha_support
    text = ha_support.build_snapshot()
    payload = {"house": house_hash(cfg), "version": _software_version(), "text": text}
    if request_id is not None:
        payload["request_id"] = int(request_id)
    r = requests.post(f"{ENDPOINT}/ingest/ha-support", timeout=30, json=payload)
    r.raise_for_status()
    ref = (r.json() or {}).get("ref")
    if not ref:
        raise RuntimeError("Samlaren gav ingen referens")
    ha_support.note_sent(str(ref))
    return str(ref)


def _poll_ha_support(cfg: dict) -> None:
    """Hämtar en väntande begäran om HA-ögonblicksbild. Bara medan ägarens åtkomst gäller:
    har den gått ut eller återkallats skickas ingenting, hur begäran än ser ut."""
    try:
        import ha_support
        if not ha_support.status()["active"]:
            return
        house = house_hash(cfg)
        if not house or len(house) != 16:
            return
        r = requests.get(f"{ENDPOINT}/api/ha-support/request", params={"house": house}, timeout=8)
        r.raise_for_status()
        rid = (r.json() or {}).get("id")
        if not rid:
            return
        if not ha_support.status()["active"]:      # återkallad medan vi frågade: skicka inte
            return
        ref = send_ha_snapshot(cfg, request_id=int(rid))
        _note_log_request(f"Skickade Home Assistant-ögonblicksbild till supporten. Referens {ref}.")
    except Exception as e:
        print(f"ℹ️ Begäran om HA-ögonblicksbild kunde inte hanteras, fortsätter ändå: {e}")


def maybe_poll_ha_support(cfg: dict, now: datetime | None = None) -> None:
    """Var 60:e sekund medan supportåtkomsten gäller (supporten sitter och väntar),
    annars aldrig. Egen tråd, så huvudloopen aldrig bromsas."""
    global _last_ha_support_poll
    now = now or datetime.now(timezone.utc)
    if not ENDPOINT:
        return
    try:
        import ha_support
        if not ha_support.status(now)["active"]:
            return
    except Exception:
        return
    if _last_ha_support_poll is not None and now - _last_ha_support_poll < timedelta(seconds=60):
        return
    _last_ha_support_poll = now
    import threading
    threading.Thread(target=_poll_ha_support, args=(cfg,), daemon=True, name="telemetry-ha-support").start()


SAVINGS_STEP = 10            # besparingen avrundas till hela tiotal (kr/€): en ungefärlig siffra, aldrig öres-exakt
# Besparingens uppskattningsnivåer i telemetrin (samma gränser i kundportalen):
# under 30 räknade dygn skickas ingen månadssiffra alls ("samlar data"),
# 30–59 dygn skickas en uppskattad månadstakt i egna fält (aldrig i de fasta fälten,
# så äldre portaler inte misstar den för ett fast värde), från 60 dygn fast månadsvärde.
SAVINGS_ESTIMATE_MIN_DAYS = 30
SAVINGS_MONTHLY_MIN_DAYS = 60


def _round_step(v, step=SAVINGS_STEP):
    try:
        return int(round(float(v) / step) * step)
    except (TypeError, ValueError):
        return None


def _savings_summary(engine=None, today: str | None = None) -> dict | None:
    """Vad prisstyrningen sparat, samma siffra som besparingskortet (savings.py): innevarande månad och sedan start,
    avrundat till tiotal, i installationens valuta. None om databasen inte går att läsa eller det inte finns några dygn.
    Läser hela historiken (några sekunder), så den anropas bara från dygnsrapportens tråd, aldrig vid uppstart."""
    try:
        import savings
        if engine is None:
            from database_engine import engine
        if today is None:
            import zoneinfo
            today = datetime.now(zoneinfo.ZoneInfo("Europe/Stockholm")).date().isoformat()
        with engine.connect() as c:
            month = savings.summarize_periods(savings.daily_rows(c, days=40), today)["month"]
            total = savings.all_time(c, today)
            try:
                benefit = savings.total_benefit(c, today)
            except Exception:
                benefit = None
        if not total.get("days"):
            return None
        try:
            import nordpool
            currency = str(nordpool.cost_settings()["currency"])[:3]
        except Exception:
            currency = "SEK"
        days = int(total.get("days") or 0)
        out = {
            "month": _round_step(month["saved_kr"]) if month.get("days") else None,
            "month_days": int(month.get("days") or 0),
            "total": _round_step(total["saved_kr"]),
            "days": days,
            "since": str(total.get("since") or "")[:7],
            "currency": currency,
            # Köpta kWh + elbilskWh över samma räknade dygn: portalen räknar
            # styrning per köpt kWh som rimlighetskontroll (en månadstakt som
            # kräver orimlig prisdiff per kWh är ett mätfel, inte en besparing)
            # och visar EV-antagandet bredvid siffran.
            "bought_kwh": _round_step(total.get("kwh"), 10),
            "ev_kwh": _round_step(total.get("ev_kwh"), 10),
        }
        if isinstance(benefit, dict):
            if benefit.get("total_kr") is not None:
                out["total_benefit"] = _round_step(benefit["total_kr"])
            # Totaler sedan start (exkl. elstöd) skickas alltid, så portalen kan visa en
            # uppskattad månadstakt med dygnsantal vid kort historik.
            if benefit.get("benefit_ex_support_kr") is not None:
                out["total_benefit_ex_support"] = _round_step(benefit["benefit_ex_support_kr"])
            if benefit.get("steering_kr") is not None:
                out["steering_total"] = _round_step(benefit["steering_kr"])
            if benefit.get("period"):
                out["period"] = str(benefit["period"])[:16]
            if benefit.get("winter_rate"):
                out["winter_rate"] = 1
            if benefit.get("solar_suspect"):
                # Solgivaren visar orimligt (#913): solposten är rensad lokalt, men
                # portalen ska märka huset och hålla totalen utanför snitten tills
                # givaren är rätt. Bara skälkoder, inga mätvärden.
                out["solar_suspect"] = 1
                out["solar_suspect_reasons"] = ",".join(
                    r for r in benefit["solar_suspect"].get("reasons") or []
                    if r in ("night_production", "never_dark", "monotonic_day",
                             "self_consumption", "pv_energy", "over_cap"))
            # Uppskattningsnivå: samlar data (<30 dygn, ingen månadssiffra), uppskattad
            # (30–59 dygn) eller fast (60+ dygn). Styrningen (tajmning + spa, periodmatchad
            # mot de räknade dygnen i savings.py) är huvudvärdet; total nytta inkl. solel
            # skickas separat märkt och blandas aldrig in i styrningen.
            if days >= SAVINGS_MONTHLY_MIN_DAYS:
                out["savings_level"] = "fixed"
                if benefit.get("monthly_kr") is not None:
                    out["total_monthly"] = _round_step(benefit["monthly_kr"])
                if benefit.get("steering_monthly_kr") is not None:
                    out["steering_monthly"] = _round_step(benefit["steering_monthly_kr"])
            elif days >= SAVINGS_ESTIMATE_MIN_DAYS:
                out["savings_level"] = "estimated"
                if benefit.get("steering_kr") is not None:
                    out["steering_monthly_estimated"] = _round_step(
                        benefit["steering_kr"] * 30.4375 / days)
                if benefit.get("benefit_ex_support_kr") is not None:
                    out["total_monthly_estimated"] = _round_step(
                        benefit["benefit_ex_support_kr"] * 30.4375 / days)
            else:
                out["savings_level"] = "collecting"
        if "savings_level" not in out:
            out["savings_level"] = ("fixed" if days >= SAVINGS_MONTHLY_MIN_DAYS
                                    else "estimated" if days >= SAVINGS_ESTIMATE_MIN_DAYS
                                    else "collecting")
        return out
    except Exception:
        return None


def send_driver_snapshot(cfg: dict, with_savings: bool = False) -> None:
    """Skickas vid uppstart och sedan en gång per dygn - vilka drivrutinkategorier som är aktiva. with_savings: dygnsrapporten
    (egen tråd) tar också med besparingen; startrapporten gör det inte, eftersom den läser hela historiken."""
    global _last_snapshot
    if not (OPT_IN and ENDPOINT):
        return
    try:
        payload = {
            "house": house_hash(cfg),
            "version": _software_version(),
            "drivers": _driver_summary(cfg, _ha_maker) + _state_summary(_ha_maker)
                       + _entity_health_tags(cfg) + _sharp_gate_tags(),
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        try:
            # Installationsfunnel + kommandokvitto (funnel.py): bara stegnamn,
            # kommandotyper och utfall ur fasta listor, sekunder sedan mätstart.
            import ew_settings
            import funnel
            payload["funnel"] = funnel.payload(cfg, ew_settings.load())
            funnel.note_version(payload["version"])
        except Exception:
            pass
        # Rimlighetsflaggor (veckokoll punkt 1+3): roll + flagga ur fasta
        # listor, så collectorn kan lista husen utan att gissa.
        sanity = _sanity_flags(cfg)
        if sanity:
            payload["sanity"] = sanity
        if with_savings:
            sv = _savings_summary()
            if sv:
                payload["savings"] = sv
        r = requests.post(f"{ENDPOINT}/ingest/drivers", json=payload, timeout=5)
        r.raise_for_status()
        _last_snapshot = datetime.now(timezone.utc)   # först när den nådde fram
    except Exception as e:
        # Tillfälligt fel: försök igen om en timme, inte nästa dygn (och
        # inte varje minut mot en nere samlare).
        from datetime import timedelta as _td
        _last_snapshot = datetime.now(timezone.utc) - SNAPSHOT_EVERY + _td(hours=1)
        print(f"ℹ️ Telemetri (drivrutinsöversikt) kunde inte skickas, försöker igen om en timme: {e}")


ERROR_REPEAT = timedelta(hours=1)


def code_location(tb) -> str:
    """Den djupaste platsen i EnergyWizards egen kod i ett traceback: "fil.py:rad funktion". Bara filnamn, radnummer
    och funktionsnamn - inga värden, sökvägar eller feltext. Tom sträng om inget hittas."""
    import traceback as _tb
    best = ""
    try:
        for fr in _tb.extract_tb(tb):
            f = fr.filename.replace("\\", "/")
            if "/site-packages/" in f or "/lib/python" in f:
                continue
            best = f"{os.path.basename(f)}:{fr.lineno} {fr.name}"
    except Exception:
        return ""
    return best[:60]


def report_error(cfg: dict, module: str, error_type: str) -> None:
    """module/error_type ska alltid vara korta konstanter (t.ex. modulnamn och
    exceptionens klassnamn via type(e).__name__) - aldrig str(exception) rakt
    av. Avdubblar en gång/timme per (modul, feltyp): en upprepad bugg spammar inte samlaren, men ett fel som
    kvarstår rapporteras igen varje timme, så Installationer kan visa bara fel som fortfarande uppstår.
    #227: när supportutdrag är på (standard) bifogas ett sanerat loggutdrag."""
    if not (OPT_IN and ENDPOINT):
        return
    try:
        key = f"{module}:{error_type}"
        now = datetime.now(timezone.utc)
        last = _ERROR_SEEN.get(key)
        if last is not None and (now - last) < ERROR_REPEAT:
            return
        # Globalt tak (2026-12-17): en felstorm där varje modul rapporterar sin
        # egen variant av samma rotfel ska inte bli hundratals rapporter/dygn.
        recent = [t for t in _ERROR_SEEN.values() if (now - t) < ERROR_REPEAT]
        if len(recent) >= 30:
            return
        payload = {
            "house": house_hash(cfg),
            "version": _software_version(),
            "module": module,
            "error_type": error_type,
            "ts": now.isoformat(),
        }
        try:
            import support_bundle
            excerpt = support_bundle.build(module, error_type)
            if excerpt:
                payload["support"] = excerpt
        except Exception:
            pass
        r = requests.post(f"{ENDPOINT}/ingest/error", json=payload, timeout=8)
        r.raise_for_status()
        _ERROR_SEEN[key] = now      # avdubblingen gäller först levererad rapport
    except Exception as e:
        print(f"ℹ️ Telemetri (felrapport) kunde inte skickas, försöker igen vid nästa fel: {e}")


# ---- Felkrok (2026-11-04) -----------------------------------------------------------------------------------------
# Motorn skriver fel som "❌ ..." på ett 60-tal ställen (fångade undantag som annars bara syns i loggen, t.ex.
# databasfel, HA som inte svarar, drivrutiner som inte når pumpen/laddboxen). Kroken rapporterar varje sådan rad
# som modul.funktion + undantagets typ - kodens egna namn, ALDRIG radens text (den kan innehålla adresser och
# entitetsnamn). report_error avdubblar en gång per timme och feltyp. Samlaren gör sedan GitHub-issues av dem.
_hook_cfg: dict = {}


def install_error_hook(cfg: dict) -> None:
    import builtins
    import sys
    import threading
    _hook_cfg.clear()
    _hook_cfg.update(cfg or {})
    if getattr(builtins.print, "_ew_hook", False) or not (OPT_IN and ENDPOINT):
        return
    orig = builtins.print

    def hooked(*args, **kwargs):
        orig(*args, **kwargs)
        try:
            if not args or not isinstance(args[0], str) or not args[0].lstrip().startswith("❌"):
                return
            try:
                import support_bundle
                support_bundle.note_error_line(str(args[0]))
            except Exception:
                pass
            f = sys._getframe(1)
            mod = os.path.splitext(os.path.basename(f.f_code.co_filename))[0]
            if mod == "telemetry":
                return
            exc = sys.exc_info()[0]
            # Full disk / databasen nere är användarens miljö, inte ett programfel: ingen rapport, bara ett besked
            # till användaren (env_errors.py, Emil 2026-11-13)
            try:
                import env_errors
                line = str(args[0])
                if (exc is not None and env_errors.is_env(exc.__name__, sys.exc_info()[1])) or \
                        any(t in line for t in ("No space left on device", "53100", "DiskFull", "PoolTimeout", "DatabaseBackoff",
                                                "couldn't get a connection", "QueryCanceled", "LockNotAvailable",
                                                "canceling statement due to")):
                    kind_env = ("DiskFull" if ("53100" in line or "No space" in line or "DiskFull" in line
                                               or (exc is not None and exc.__name__ == "DiskFull")) else
                                (exc.__name__ if exc else "PoolTimeout"))
                    env_errors.note(kind_env)
                    if env_errors.should_report_db(kind_env):        # databasen nere, disken inte full: ett samlat fel
                        threading.Thread(target=report_error, args=(_hook_cfg, *env_errors.DB_GROUP), daemon=True).start()
                    return
            except Exception:
                pass
            where = f"{mod}.{f.f_code.co_name}"[:60]
            if exc is not None and exc.__name__ in ("TypeError", "KeyError", "AttributeError", "ValueError", "IndexError", "ZeroDivisionError"):
                loc = code_location(sys.exc_info()[2])          # programfel: var i koden (inte för nätverksfel)
                if loc:
                    where = f"{where}@{loc}"[:120]
            kind = exc.__name__ if exc else "Error"
            threading.Thread(target=report_error, args=(_hook_cfg, where, kind), daemon=True).start()
        except Exception:
            pass

    hooked._ew_hook = True
    builtins.print = hooked
