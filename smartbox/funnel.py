"""Installationsfunnel + kommandokvitto (variant A "Funnel först", 2026-12-17).

Bakgrund (genomlysningen 2026-12-17): 267 installationer någonsin, 125 aktiva
≤7 dygn, 142 tysta >7 dygn, 85 versioner — men ingen visste VAR installationerna
fastnade, eftersom stegen aldrig mättes. Den här modulen mäter dem från och med
nu. Historiska steg kan inte återskapas: ett hus som redan är skarpt får sina
steg härledda ur configen med tiden "när mätningen började", aldrig påhittade
tider bakåt. Samlaren visar hus utan funnelrapport som saknad mätpunkt.

Integritet (#986-designen): bara stegnamn, kommandotyper, utfall och
skanningsförslag (roll + antal) ur fasta listor nedan, plus sekunder sedan
installationen mättes första gången. Inga entitets-ID:n, inga namn, inga
värden, ingen feltext. Skanningsförslagen loggas sedan 2026-12-20: ett
Stockholm-hus fastnade efter skanningen utan sparad utrustning och loggen
kunde inte svara på vad skanningen ens hade föreslagit. Rapporten följer med den befintliga
dygnstelemetrin (telemetry.py) — det är en utökning av den och står i README
under "Telemetri". Beslut om opt-out för just funnelrapporten är Emils (#986);
tills det är taget gäller samma villkor som övrig telemetri i byggena.

Tillståndet sparas i funnel_state.json bredvid inställningarna. Motorn och
webben skriver båda; varje skrivning läser färskt och slår ihop (minsta
stegtiden, största räknaren vinner) så inget tappas vid samtidiga skrivningar.
Allt här är fail-safe: mätning får aldrig störa styrningen.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time

# Fasta steg, i ordning. Samlaren (telemetry-collector/app.py) har samma lista —
# håll dem i synk; allt utanför listan kastas i båda ändar.
STEPS = (
    "installed",              # installerad (mätningen såg installationen)
    "scan_done",              # skanning körd (discovery mot HA)
    "equipment_saved",        # utrustning sparad i configen
    "meter_selected",         # huvudmätare vald
    "indoor_selected",        # innegivare vald
    "verification_opened",    # verifieringen öppnad
    "verification_approved",  # verifieringen godkänd (kvitto sparat)
    "shadow",                 # skuggläge på
    "sharp",                  # skarp styrning på
    "first_command_ok",       # första kommandot bekräftat av HA
    "active_7d",              # aktiv efter 7 dygn
)
STEP_LABELS_SV = {
    "installed": "Installerad",
    "scan_done": "Skanning körd",
    "equipment_saved": "Utrustning sparad",
    "meter_selected": "Mätare vald",
    "indoor_selected": "Innegivare vald",
    "verification_opened": "Verifiering öppnad",
    "verification_approved": "Verifiering godkänd",
    "shadow": "Skuggläge",
    "sharp": "Skarp styrning",
    "first_command_ok": "Första kommandot lyckades",
    "active_7d": "Aktiv efter 7 dygn",
}

# Kommandotyper ur fast lista (HA-tjänst -> typ). Allt annat blir "other".
# Ingen entitet följer med, bara typen.
COMMAND_TYPES = {
    "climate/set_temperature": "climate_set_temperature",
    "climate/set_hvac_mode": "climate_set_hvac_mode",
    "switch/turn_on": "switch_on",
    "switch/turn_off": "switch_off",
    "number/set_value": "number_set_value",
    "select/select_option": "select_option",
    "light/turn_on": "light_on",
    "light/turn_off": "light_off",
    "water_heater/set_temperature": "water_heater_set_temperature",
    "water_heater/set_operation_mode": "water_heater_set_operation_mode",
}
COMMAND_OUTCOMES = ("confirmed", "unverified", "rejected", "timeout", "skipped_offline")
# confirmed = värdet lästes tillbaka på entiteten efter skrivningen
# (planner-lärdom 2: bara återläst värde räknas som lyckat), eller stod
# redan på värdet efter en timeout (_landed i homeassistant.py). HTTP 200
# ensamt är unverified = skickat men inte återläst (eller tjänsten har
# inget återläsbart värde). Det är inte ett bevis för att hårdvaran
# fysiskt rörde sig. rejected = HA svarade med fel (4xx/5xx efter
# omprövning). timeout = inget svar och värdet landade inte.
# skipped_offline = kommandot skickades aldrig för att entiteten var
# unavailable/unknown i HA (offline enhet); räknas en gång per episod,
# inte per cykel, och är varken timeout eller avvisat.

# Skanningsförslag: roll ur fast lista + antal. Samlaren har samma lista.
# Aldrig entitets-ID, enhetsnamn, tillverkare eller värden — bara att
# skanningen t.ex. föreslog 1 värmepump och 2 laddboxar, eller ingenting.
SCAN_ROLES = ("heat_pump", "solar", "battery", "charger", "car", "meter",
              "spa", "radiator", "device")
SCAN_ROLE_LABELS_SV = {
    "heat_pump": "värmepump", "solar": "solceller", "battery": "husbatteri",
    "charger": "laddbox", "car": "elbil", "meter": "elmätare",
    "spa": "spa", "radiator": "element/luft-luft", "device": "annan enhet",
}
SCAN_COUNT_CAP = 99

_lock = threading.Lock()


def _path() -> str:
    try:
        import ew_settings
        folder = os.path.dirname(ew_settings.PATH) or "."
    except Exception:
        folder = os.environ.get("EW_DATA_DIR", "/data")
    return os.path.join(folder, "funnel_state.json")


def _load(path: str | None = None) -> dict:
    try:
        with open(path or _path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _merge(a: dict, b: dict) -> dict:
    """Slå ihop två tillstånd: tidigaste stegtid och största räknare vinner."""
    out = dict(a)
    steps = dict(a.get("steps") or {})
    for k, v in (b.get("steps") or {}).items():
        if k in STEPS and isinstance(v, (int, float)):
            steps[k] = min(steps[k], v) if k in steps else v
    out["steps"] = steps
    cmds: dict = {}
    for src in (a.get("commands") or {}, b.get("commands") or {}):
        for typ, outcomes in src.items():
            if typ not in COMMAND_TYPES.values() and typ != "other":
                continue
            row = cmds.setdefault(typ, {})
            for outcome, n in (outcomes or {}).items():
                if outcome in COMMAND_OUTCOMES and isinstance(n, (int, float)):
                    row[outcome] = max(int(row.get(outcome, 0)), int(n))
    out["commands"] = cmds
    seen = dict(a.get("version_seen") or {})
    for k, v in (b.get("version_seen") or {}).items():
        if isinstance(v, (int, float)):
            seen[str(k)[:40]] = min(seen[str(k)[:40]], v) if str(k)[:40] in seen else v
    out["version_seen"] = seen
    starts = [x for x in (a.get("installed_at"), b.get("installed_at")) if isinstance(x, (int, float))]
    if starts:
        out["installed_at"] = min(starts)
    # Senaste skanningen vinner (inte största antal): en ny skanning som
    # hittar mindre är sanningen nu, den gamla får inte ligga kvar och ljuga.
    # Godkänn-telemetri (Emil 2026-12-24 punkt 5): räknare största
    # vinner, senaste visningens antal vinner. Bara heltal ur fast
    # form — inga namn/entiteter/värden.
    appr = {}
    for src in (a.get("approve") or {}, b.get("approve") or {}):
        if not isinstance(src, dict):
            continue
        for k in ("approve_shown", "approve_clicked", "uncertain_shown"):
            v = src.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                appr[k] = max(int(appr.get(k, 0)), min(int(v), 100000))
        if isinstance(src.get("at"), (int, float)) and src["at"] >= appr.get("at", 0):
            appr["at"] = src["at"]
            for k in ("recommended", "uncertain"):
                v = src.get(k)
                appr[k] = (min(int(v), 99) if isinstance(v, (int, float))
                           and not isinstance(v, bool) and v >= 0 else 0)
            if isinstance(src.get("shown_scan_at"), (int, float)):
                appr["shown_scan_at"] = src["shown_scan_at"]
    if appr:
        out["approve"] = appr
    scans = [x for x in (a.get("last_scan"), b.get("last_scan"))
             if isinstance(x, dict) and isinstance(x.get("at"), (int, float))]
    if scans:
        latest = max(scans, key=lambda x: x["at"])
        out["last_scan"] = {"at": latest["at"],
                            "roles": _clean_scan_roles(latest.get("roles")),
                            "complete": latest.get("complete") is not False}
    return out


def _save(state: dict) -> None:
    path = _path()
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    # Fillås över processer (motor + webb skriver samma fil): utan det kan
    # två samtidiga skrivningar tappa den enas steg trots merge-läsningen.
    lock = open(os.path.join(folder, ".funnel.lock"), "a")
    try:
        try:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        _save_locked(state, path, folder)
    finally:
        lock.close()


def _save_locked(state: dict, path: str, folder: str) -> None:
    merged = _merge(_load(path), state)   # läs färskt under låset
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".funnel.", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _state(now: float) -> dict:
    st = _load()
    if not isinstance(st.get("installed_at"), (int, float)):
        st["installed_at"] = now
        st.setdefault("steps", {})["installed"] = now
        _save(st)
        st = _load()
    return st


def _clean_scan_roles(roles) -> dict:
    """Bara roller ur fasta listan och rimliga heltal. Allt annat kastas,
    så inget entitets-ID/namn/värde kan smyga med ens om anroparen buggar."""
    out = {}
    if isinstance(roles, dict):
        for role in SCAN_ROLES:
            n = roles.get(role)
            if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
                out[role] = min(SCAN_COUNT_CAP, int(n))
    return out


def scan_roles_from_discovery(res) -> dict:
    """Roller+antal ur /api/discover-resultatet (discovery.discover_house)."""
    res = res if isinstance(res, dict) else {}
    def one(key):
        return 1 if isinstance(res.get(key), dict) and res.get(key) else 0
    def many(key):
        v = res.get(key)
        return len([x for x in v if isinstance(x, dict)]) if isinstance(v, list) else 0
    # power_meter är det valda förslaget; grid_meters är kandidaterna som
    # visades när ingen huvudmätare kunde pekas ut ensam.
    meter = one("power_meter") or many("grid_meters")
    return _clean_scan_roles({
        "heat_pump": one("heat_pump"), "solar": one("solar"),
        "battery": one("battery"), "charger": many("chargers"),
        "car": many("cars"), "meter": meter, "spa": one("spa"),
        "radiator": many("radiators")})


def scan_roles_from_home_search(result) -> dict:
    """Roller+antal ur Sök i mitt hem-korten (home_search.search_home).
    Home Assistant själv är ingen utrustning och räknas inte."""
    roles: dict = {}
    devices = (result or {}).get("devices") if isinstance(result, dict) else None
    for d in devices or []:
        if not isinstance(d, dict):
            continue
        kind = d.get("kind")
        if kind == "home_assistant":
            continue
        role = kind if kind in SCAN_ROLES else "device"
        roles[role] = roles.get(role, 0) + 1
    return _clean_scan_roles(roles)


def unknown_roles_from_home_search(result) -> dict:
    """#1018 funnel: hittad men okänd per roll (profil saknas). Bara roll+antal
    lämnar huset — märkesnamn är fingeravtrycksdelning och väntar #986."""
    roles: dict = {}
    devices = (result or {}).get("devices") if isinstance(result, dict) else None
    for d in devices or []:
        if not isinstance(d, dict) or d.get("kind") == "home_assistant":
            continue
        if d.get("profile"):
            continue
        role = d.get("kind") if d.get("kind") in SCAN_ROLES else "device"
        roles[role] = roles.get(role, 0) + 1
    return _clean_scan_roles(roles)


def record_scan(roles, now: float | None = None, complete: bool = True,
                unknown=None) -> None:
    """Spara senaste skanningens förslag (roll+antal) + scan_done-steget.
    Tomt resultat sparas också: 'skanningen föreslog ingenting' är just det
    svar som saknades för Stockholm-huset 2026-12-20."""
    try:
        now = time.time() if now is None else now
        with _lock:
            st = _state(now)
            st.setdefault("steps", {}).setdefault("scan_done", now)
            # complete=False: sökningen nådde inte allt (t.ex. HA svarade
            # inte). Då får tomt resultat aldrig läsas som "inget finns".
            st["last_scan"] = {"at": now, "roles": _clean_scan_roles(roles),
                               "unknown": _clean_scan_roles(unknown),
                               "complete": bool(complete)}
            _save(st)
    except Exception:
        pass


def last_scan() -> dict | None:
    """Senaste skanningen som {"at": epoch, "roles": {...}}, eller None."""
    scan = _load().get("last_scan")
    if isinstance(scan, dict) and isinstance(scan.get("at"), (int, float)):
        return {"at": scan["at"], "roles": _clean_scan_roles(scan.get("roles")),
                "unknown": _clean_scan_roles(scan.get("unknown")),
                "complete": scan.get("complete") is not False}
    return None


def record_approve_shown(recommended: int, uncertain: int,
                         scan_at: float | None = None,
                         now: float | None = None) -> None:
    """Godkänn-kortet visades (punkt 5): approve_shown + uncertain_shown
    med antal rekommenderade/osäkra. En gång per skanning (scan_at) så
    sidladdningar inte blåser upp räknaren; utan scan_at räknas varje
    visning. Bara antal lämnar huset."""
    try:
        now = time.time() if now is None else now
        with _lock:
            st = _state(now)
            appr = dict(st.get("approve") or {})
            if scan_at is not None and appr.get("shown_scan_at") == scan_at:
                return
            appr["approve_shown"] = int(appr.get("approve_shown") or 0) + 1
            if int(uncertain or 0) > 0:
                appr["uncertain_shown"] = int(appr.get("uncertain_shown") or 0) + 1
            appr["recommended"] = max(0, min(int(recommended or 0), 99))
            appr["uncertain"] = max(0, min(int(uncertain or 0), 99))
            appr["at"] = now
            if scan_at is not None:
                appr["shown_scan_at"] = scan_at
            st["approve"] = appr
            _save(st)
    except Exception:
        pass


def record_approve_clicked(recommended: int = 0, uncertain: int = 0,
                           now: float | None = None) -> None:
    """Ett tryck på godkänn/spara (punkt 5), räknat före utfallet så
    även ett misslyckat sparande syns som tryck utan equipment_saved."""
    try:
        now = time.time() if now is None else now
        with _lock:
            st = _state(now)
            appr = dict(st.get("approve") or {})
            appr["approve_clicked"] = int(appr.get("approve_clicked") or 0) + 1
            # Bocholtz: klicket skriver aldrig över visade antal från
            # record_approve_shown — annars försvinner vad kortet visade.
            if "recommended" not in appr:
                appr["recommended"] = max(0, min(int(recommended or 0), 99))
            if "uncertain" not in appr:
                appr["uncertain"] = max(0, min(int(uncertain or 0), 99))
            appr["at"] = now
            st["approve"] = appr
            _save(st)
    except Exception:
        pass


def scan_text(scan: dict | None = None) -> str:
    """En rad för supportloggen/mejlet: vad senaste skanningen föreslog."""
    scan = last_scan() if scan is None else scan
    if not scan:
        return "Senaste skanning: ingen skanning loggad ännu."
    roles = _clean_scan_roles(scan.get("roles"))
    if not roles:
        if scan.get("complete") is False:
            return ("Senaste skanning föreslog: ingenting (0 förslag), men "
                    "sökningen nådde inte allt — Home Assistant svarade "
                    "kanske inte, så det bevisar inte att inget finns.")
        return "Senaste skanning föreslog: ingenting (0 förslag)."
    parts = [f"{SCAN_ROLE_LABELS_SV[r]}×{roles[r]}" for r in SCAN_ROLES if r in roles]
    text = "Senaste skanning föreslog: " + ", ".join(parts) + "."
    if scan.get("complete") is False:
        text += " Sökningen nådde inte allt, så mer kan finnas."
    return text


def record_step(step: str, now: float | None = None) -> None:
    """Markera ett funnelsteg första gången det nås. Okända steg ignoreras."""
    if step not in STEPS:
        return
    try:
        now = time.time() if now is None else now
        with _lock:
            st = _state(now)
            steps = st.setdefault("steps", {})
            if step not in steps:
                steps[step] = now
                _save(st)
    except Exception:
        pass


# Kommandon kan komma varje minut: räknarna hålls i minnet och skrivs högst
# var 30:e sekund (och alltid före en rapport), så mätningen inte sliter disk.
_pending: dict = {}
_last_flush = 0.0


def _flush(now: float) -> None:
    global _last_flush
    if not _pending:
        return
    st = _state(now)
    for typ, outcomes in _pending.items():
        row = st.setdefault("commands", {}).setdefault(typ, {})
        for outcome, n in outcomes.items():
            row[outcome] = int(row.get(outcome, 0)) + n
    if any(o.get("confirmed") for o in _pending.values()):
        st.setdefault("steps", {}).setdefault("first_command_ok", now)
    _pending.clear()
    _last_flush = now
    _save(st)


def record_command(service: str, outcome: str, now: float | None = None) -> None:
    """Kommandokvitto: ett skickat kommando och hur det slutade. Bara typ+utfall."""
    if outcome not in COMMAND_OUTCOMES:
        return
    try:
        now = time.time() if now is None else now
        typ = COMMAND_TYPES.get(str(service or ""), "other")
        with _lock:
            row = _pending.setdefault(typ, {})
            row[outcome] = int(row.get(outcome, 0)) + 1
            if now - _last_flush >= 30:
                _flush(now)
    except Exception:
        pass


def _has_equipment(cfg: dict) -> bool:
    cfg = cfg or {}
    for key in ("heat_pump", "solar", "spa", "battery", "electric_heat"):
        sec = cfg.get(key) or {}
        if isinstance(sec, dict) and sec.get("enabled"):
            return True
    return bool(cfg.get("evs") or cfg.get("chargers") or (cfg.get("lamps") or {}).get("groups")
                or cfg.get("smart_plugs"))


def has_equipment(cfg: dict | None) -> bool:
    """Sparad utrustning alls? Samma definition överallt (telemetri,
    verifiering, onboarding-kort) så ingen yta kan säga "skarpt" om ett
    hus en annan yta ser som tomt."""
    return _has_equipment(cfg or {})


def has_controllable(cfg: dict | None) -> bool:
    """Utrustning EnergyWizard faktiskt kan styra. Solceller mäts bara:
    ett hus med enbart sol + mätare har inget att styra skarpt."""
    cfg = cfg or {}
    for key in ("heat_pump", "spa", "battery", "electric_heat"):
        sec = cfg.get(key) or {}
        if isinstance(sec, dict) and sec.get("enabled"):
            if key == "heat_pump" and str(sec.get("driver") or "") == "ha_entities":
                # Karlskrona: ha_entities utan room_target/curve_offset
                # (och utan varmvattenskrivväg) läser bara — aldrig
                # styrbar på papperet.
                ents = sec.get("entities") if isinstance(
                    sec.get("entities"), dict) else {}
                if not (ents.get("room_target") or ents.get("curve_offset")
                        or ents.get("water_start") or ents.get("water_stop")
                        or ents.get("water_heater")):
                    continue
            if key == "battery" and not (sec.get("driver") or sec.get("capacity_kwh")
                                         or sec.get("entities")):
                continue          # tomt batteriskal är inget batteri
            if key == "battery" and str(sec.get("control") or "") == "samarbete":
                continue          # någon annan styr; EW läser bara
            if key == "battery" and str(sec.get("driver") or "") == "ftw":
                # C&I/SvK-drivrutin mot hembatteri svarar inte
                # (Karlskrona 50-125k-svk) — inte styrbar.
                ftw = sec.get("ftw") if isinstance(sec.get("ftw"), dict) else {}
                if str(ftw.get("driver") or "").startswith(
                        ("50-125k-svk", "konja-261-svk")):
                    try:
                        capacity = float(sec.get("capacity_kwh"))
                    except (TypeError, ValueError):
                        capacity = 0.0
                    if capacity < 50:
                        continue
            if key == "electric_heat" and not sec.get("zones"):
                continue
            return True
    return bool(cfg.get("evs") or cfg.get("chargers")
                or (cfg.get("lamps") or {}).get("groups") or cfg.get("smart_plugs"))


def derive_steps(cfg: dict | None, settings: dict | None, now: float | None = None) -> None:
    """Steg som syns i configen/inställningarna markeras när de först ses.

    För hus som fanns före mätningen blir tiden "när mätningen började" — det
    är ärligt märkt i samlarvyn (steg före mätstart kan inte återskapas).
    sharp härleds när styrningen faktiskt är på (skuggläge av + styrbar
    utrustning), oavsett verifieringskvitto: verifieringen är en egen
    milstolpe (verification_approved), inte beviset för att det styr.
    Före 2026-12-27 krävdes kvitto för sharp-steget, så Skurup-huset som
    gick skarpt 09:12 saknade steget och mejlet sa "ännu inte skarpt".
    Utan styrbar utrustning styrs fortfarande ingenting."""
    try:
        now = time.time() if now is None else now
        cfg = cfg or {}
        settings = settings or {}
        record_step("installed", now)
        if _has_equipment(cfg):
            record_step("equipment_saved", now)
        pm = cfg.get("power_meter") or {}
        if isinstance(pm, dict) and (pm.get("entities") or pm.get("driver")):
            record_step("meter_selected", now)
        if cfg.get("indoor"):
            record_step("indoor_selected", now)
        if settings.get("sharp_verification"):
            record_step("verification_approved", now)
        shadow = bool(settings.get("shadow_mode")) or \
            os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes")
        if shadow or not has_controllable(cfg):
            # Utan styrbar utrustning styrs ingenting, även med ett gammalt
            # verifieringskvitto kvar (utrustningen kan ha tagits bort).
            record_step("shadow", now)
        else:
            record_step("sharp", now)
        st = _load()
        start = st.get("installed_at")
        # Aktiv efter 7 dygn betyder aktiv DÅ, inte "sågs igen någon gång
        # senare": ett hus som återkommer dag 30 var inte bevisat aktivt
        # dag 7. Fönstret 7-14 dygn är det ärliga beviset.
        if isinstance(start, (int, float)) and 7 * 86400 <= now - start < 14 * 86400:
            record_step("active_7d", now)
    except Exception:
        pass


def onboarding_report_interval(now: float | None = None,
                               cfg: dict | None = None) -> float:
    """Sekunder mellan telemetrirapporter: varje timme första veckan tills
    huset styr verifierat skarpt, så samlarens nyinstallationsmejl (efter 1 timme, sedan
    uppföljning 1/7 dygn) ser färska funnelsteg och kan hjälpa fastnade
    användare igång. Därefter dygnsvis som förut."""
    now = time.time() if now is None else now
    st = _load()
    start = st.get("installed_at")
    steps = st.get("steps") or {}
    # Ett gammalt sharp-steg utan utrustning (före #1143) får inte stoppa
    # timrapporteringen: huset är fortfarande fast i installationen.
    # Skarpt men overifierat (Skurup 2026-12-27) rapporterar också varje
    # timme tills verifieringen är godkänd, så uppföljningen ser det.
    stuck = ("sharp" not in steps or "equipment_saved" not in steps
             or "verification_approved" not in steps)
    if cfg is not None and not has_controllable(cfg):
        stuck = True
    if isinstance(start, (int, float)) and 0 <= now - start < 7 * 86400 and stuck:
        return 3600.0
    return 86400.0


def mode(settings: dict | None = None, cfg: dict | None = None) -> str:
    """Läget, alltid angivet: 'shadow' eller 'sharp'. Aldrig okänt.

    Utan sparad utrustning styrs ingenting alls, så läget är 'shadow' även om
    skuggläget aldrig slagits på (EW-NSW4R: ett hus utan HA-koppling och utan
    utrustning rapporterade mode:sharp i telemetri och nyinstallationsmejl)."""
    try:
        if settings is None:
            import ew_settings
            settings = ew_settings.load()
    except Exception:
        settings = settings or {}
    if cfg is None or not has_controllable(cfg):
        # Okänd config bevisar ingen styrning: aldrig "sharp" på gissning.
        return "shadow"
    if bool((settings or {}).get("shadow_mode")) or \
            os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes"):
        return "shadow"
    return "sharp"


def payload(cfg: dict | None = None, settings: dict | None = None,
            now: float | None = None) -> dict:
    """Det som följer med dygnstelemetrin: steg -> sekunder sedan mätstart,
    kommandoräknare per typ/utfall, och läget. Inget annat."""
    now = time.time() if now is None else now
    with _lock:
        _flush(now)
    derive_steps(cfg, settings, now)
    st = _load()
    start = st.get("installed_at") if isinstance(st.get("installed_at"), (int, float)) else now
    steps = {}
    for step in STEPS:
        ts = (st.get("steps") or {}).get(step)
        if isinstance(ts, (int, float)):
            steps[step] = max(0, int(ts - start))
    commands = {}
    for typ, outcomes in (st.get("commands") or {}).items():
        row = {o: int(outcomes[o]) for o in COMMAND_OUTCOMES
               if isinstance((outcomes or {}).get(o), (int, float)) and outcomes[o] > 0}
        if row:
            commands[typ] = row
    out = {"steps": steps, "commands": commands, "mode": mode(settings, cfg)}
    scan = st.get("last_scan")
    if isinstance(scan, dict) and isinstance(scan.get("at"), (int, float)):
        roles = _clean_scan_roles(scan.get("roles"))
        out["scan"] = {"roles": roles, "total": sum(roles.values()),
                       "unknown": _clean_scan_roles(scan.get("unknown")),
                       "complete": scan.get("complete") is not False}
    appr = st.get("approve")
    if isinstance(appr, dict) and appr:
        # Bakåtkompatibelt: äldre samlare ignorerar fältet, äldre
        # klienter skickar det inte och samlaren behåller det kända.
        out["approve"] = {
            k: max(0, min(int(appr.get(k) or 0), 100000))
            for k in ("approve_shown", "approve_clicked", "uncertain_shown",
                      "recommended", "uncertain")}
    return out


def note_version(version: str, now: float | None = None) -> float | None:
    """Första gången den här versionen sågs köra här. Ger tidsstämpeln, så
    uppdateringsnudgen kan säga hur gammal den körande versionen är lokalt."""
    version = str(version or "").strip()[:40]
    if not version:
        return None
    try:
        now = time.time() if now is None else now
        with _lock:
            st = _state(now)
            seen = st.setdefault("version_seen", {})
            if version not in seen:
                seen[version] = now
                _save(st)
            return seen[version]
    except Exception:
        return None


UPDATE_NUDGE_DAYS = 14


def update_nudge(status: dict | None, running_first_seen: float | None,
                 now: float | None = None) -> dict | None:
    """Uppdateringsnudge: nyare version finns OCH den körande har körts här
    i mer än 14 dygn. En mening om vad som hänt sedan dess + hur man uppdaterar.
    Åldern är lokal (första gången versionen sågs här), inte versionsdatumet —
    det vet bara samlaren, och texten säger det rakt."""
    if not status or not status.get("outdated") or not status.get("latest"):
        return None
    if not isinstance(running_first_seen, (int, float)):
        return None
    now = time.time() if now is None else now
    age_days = int((now - running_first_seen) // 86400)
    if age_days <= UPDATE_NUDGE_DAYS:
        return None
    running = status.get("running") or "en äldre version"
    latest = status["latest"]
    how = ("Home Assistant → Inställningar → Tillägg → ⋮ → Sök efter uppdateringar, öppna sedan EnergyWizard → Uppdatera"
           if status.get("kind") == "addon" else "docker compose pull (eller Watchtower)")
    return {
        "age_days": age_days,
        "running": running,
        "latest": latest,
        "text": (f"Du har kört version {running} i {age_days} dygn. Version {latest} innehåller "
                 f"rättningar och förbättringar som gjorts sedan dess — uppdatera via {how}."),
        "changelog": status.get("changelog"),
    }
