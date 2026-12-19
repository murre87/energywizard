"""Installationsfunnel + kommandokvitto (variant A "Funnel först", 2026-12-17).

Bakgrund (genomlysningen 2026-12-17): 267 installationer någonsin, 125 aktiva
≤7 dygn, 142 tysta >7 dygn, 85 versioner — men ingen visste VAR installationerna
fastnade, eftersom stegen aldrig mättes. Den här modulen mäter dem från och med
nu. Historiska steg kan inte återskapas: ett hus som redan är skarpt får sina
steg härledda ur configen med tiden "när mätningen började", aldrig påhittade
tider bakåt. Samlaren visar hus utan funnelrapport som saknad mätpunkt.

Integritet (#986-designen): bara stegnamn, kommandotyper och utfall ur fasta
listor nedan, plus sekunder sedan installationen mättes första gången. Inga
entitets-ID:n, inga värden, ingen feltext. Rapporten följer med den befintliga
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
COMMAND_OUTCOMES = ("confirmed", "rejected", "timeout")
# confirmed = HA tog emot och utförde tjänsteanropet (HTTP 200), eller värdet
# lästes tillbaka på entiteten efter en timeout (_landed i homeassistant.py).
# Det är inte ett bevis för att hårdvaran fysiskt rörde sig — den återläsningen
# finns bara för number/select. rejected = HA svarade med fel (4xx/5xx efter
# omprövning). timeout = inget svar trots omprövning och värdet landade inte.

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
    return bool(cfg.get("evs") or cfg.get("chargers") or (cfg.get("lamps") or {}).get("groups"))


def derive_steps(cfg: dict | None, settings: dict | None, now: float | None = None) -> None:
    """Steg som syns i configen/inställningarna markeras när de först ses.

    För hus som fanns före mätningen blir tiden "när mätningen började" — det
    är ärligt märkt i samlarvyn (steg före mätstart kan inte återskapas).
    sharp härleds bara med verifieringskvitto: skuggläge av utan kvitto är
    inte bevis för skarp styrning (32 % av aktiva hus saknade lägestagg)."""
    try:
        now = time.time() if now is None else now
        cfg = cfg or {}
        settings = settings or {}
        record_step("installed", now)
        if _has_equipment(cfg):
            record_step("equipment_saved", now)
        pm = cfg.get("power_meter") or {}
        if isinstance(pm, dict) and pm.get("entities"):
            record_step("meter_selected", now)
        if cfg.get("indoor"):
            record_step("indoor_selected", now)
        if settings.get("sharp_verification"):
            record_step("verification_approved", now)
        shadow = bool(settings.get("shadow_mode")) or \
            os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes")
        if shadow:
            record_step("shadow", now)
        elif settings.get("sharp_verification"):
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


def mode(settings: dict | None = None) -> str:
    """Läget, alltid angivet: 'shadow' eller 'sharp'. Aldrig okänt."""
    try:
        if settings is None:
            import ew_settings
            settings = ew_settings.load()
    except Exception:
        settings = settings or {}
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
    return {"steps": steps, "commands": commands, "mode": mode(settings)}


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
    how = ("Home Assistant → Inställningar → Tillägg → EnergyWizard → Uppdatera"
           if status.get("kind") == "addon" else "docker compose pull (eller Watchtower)")
    return {
        "age_days": age_days,
        "running": running,
        "latest": latest,
        "text": (f"Du har kört version {running} i {age_days} dygn. Version {latest} innehåller "
                 f"rättningar och förbättringar som gjorts sedan dess — uppdatera via {how}."),
        "changelog": status.get("changelog"),
    }
