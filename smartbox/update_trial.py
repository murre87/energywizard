"""update_trial.py - provkörning med automatisk återgång vid uppdatering.

Emil 2026-12-31 (steg 2 av 6): uppdateringsknappen ska uppdatera, prova den
nya versionen och själv rulla tillbaka vid krasch, fel eller när provtiden
tar slut. Emils hus testade först; 2027-01-01 godkände Emil för flottan:
autouppdatering är påslaget som standard för alla installationstyper.

Ärligt per installationstyp:
- compose / allt-i-ett Docker: en separat uppdateringsvakt (updater_agent.py,
  egen container med docker-socket, bara påslagen via compose-profilen
  "uppdatering") byter bilderna, provar hälsan och rullar tillbaka till de
  gamla bild-digesten vid fel. Utan vakt igång vägrar knappen - den låtsas
  aldrig att återgång finns när den inte gör det.
- HA-tillägg: tillägget får inte uppdatera sig självt via Supervisor-API:t
  med nuvarande roll (self/update är uttryckligen spärrat, manager-rollen
  sänker säkerhetsbetyget för alla hus). Knappen ber i stället Home
  Assistant installera uppdateringen via update-entiteten med backup först,
  den nya versionen självprovar vid start, och vid fel larmar den högt med
  exakt vilken backup som ska återställas i HA. Automatisk återgång i
  tillägget påstås aldrig.

Autouppdatering (Emil 2026-12-31, flottgodkänd 2027-01-01): PÅ som
standard (opt-out) i inställningarna för alla installationstyper.
Docker: uppdateringsvakten (standardtjänst i compose-filerna) hämtar själv nya bilder
i ett lugnt nattfönster (02-05 lokal tid), provar och rullar tillbaka vid
fel. HA-tillägg: motorn ber HA installera via update-entiteten med backup
först i samma fönster; automatisk återgång påstås aldrig där. En version
som redan rullats tillbaka/fallit provas aldrig automatiskt igen.

Säkerhet:
- Provkörning och autouppdatering är på som standard. Bara ett uttryckligt
  av stänger av: EW_UPDATE_TRIAL=0 (miljö), inställningen
  update_trial_enabled=false, eller opt-out-brytaren i appen/webben
  (auto_update_enabled=false / EW_AUTO_UPDATE=0).
- Bara ägaren startar/avbryter (API-lagret i webben/appen kontrollerar roll;
  familj/gäst/enhetstoken med lägre roll nekas där).
- Skuggläget rörs aldrig av uppdateringen. Läget före sparas i provet;
  står huset i skuggläge före och skarpt efter är det ett fel som ger
  återgång - en uppdatering får aldrig tyst slå på skarp styrning.
- Nya bilder hämtas pinnade på digest och signaturen verifieras av vakten
  när EW_REQUIRE_SIGNATURE=1 (CI signerar med cosign, nyckellöst via
  GitHub). Utan krav är digestpinningen integritetsskyddet, och statusen
  säger ärligt vilket som gäller.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from datetime import datetime

STATE_PATH = os.environ.get("EW_UPDATE_TRIAL_PATH", "/data/update_trial.json")
UPDATER_HEARTBEAT = os.environ.get("EW_UPDATER_HEARTBEAT", "/data/updater_heartbeat.json")
DEFAULT_DEADLINE_S = 600
MIN_DEADLINE_S, MAX_DEADLINE_S = 120, 1800
ACTIVE_PHASES = ("armed", "updating", "proving", "rolling_back")
TERMINAL_PHASES = ("confirmed", "rolled_back", "failed", "needs_manual_restore")


def flag_on(env=None) -> bool:
    """På som standard (Emil 2027-01-01, flottgodkänd). Bara ett uttryckligt
    av stänger av: EW_UPDATE_TRIAL=0/false/nej/no/off i miljön eller
    inställningen update_trial_enabled=false. Okänt/trasigt = på."""
    env = os.environ if env is None else env
    if str(env.get("EW_UPDATE_TRIAL", "")).strip().lower() in ("0", "false", "nej", "no", "off"):
        return False
    try:
        import ew_settings
        return ew_settings.get("update_trial_enabled") is not False
    except Exception:
        return True



AUTO_KEY = "auto_update_enabled"
QUIET_START_H, QUIET_END_H = 2, 5       # lugnt fönster: aldrig mitt i dagen/skarp styrning


def auto_update_enabled(env=None) -> bool:
    """PÅ som standard (opt-out). Bara ett uttryckligt av i inställningarna
    (eller EW_AUTO_UPDATE=0 i miljön) stänger av. Okänt/trasigt = på."""
    env = os.environ if env is None else env
    if str(env.get("EW_AUTO_UPDATE", "")).strip().lower() in ("0", "false", "nej", "no", "off"):
        return False
    try:
        import ew_settings
        return ew_settings.get(AUTO_KEY) is not False
    except Exception:
        return True


def set_auto_update(enabled: bool) -> bool:
    import ew_settings
    ew_settings.update(**{AUTO_KEY: bool(enabled)})
    return auto_update_enabled()


def auto_active(env=None) -> bool:
    """Autouppdatering kör verkligen: default-på och inget uttryckligt av.
    Är den uttryckligt avstängd i installationen säger UI det ärligt."""
    return flag_on(env) and auto_update_enabled(env)


def quiet_window(now=None, env=None) -> bool:
    """02-05 i installationens tidszon (EW_TIMEZONE/TZ, annars svensk tid)."""
    env = os.environ if env is None else env
    now = time.time() if now is None else now
    tzname = str(env.get("EW_TIMEZONE") or env.get("TZ") or "Europe/Stockholm")
    try:
        from zoneinfo import ZoneInfo
        hour = datetime.fromtimestamp(now, ZoneInfo(tzname)).hour
    except Exception:
        hour = datetime.fromtimestamp(now).hour
    return QUIET_START_H <= hour < QUIET_END_H


def auto_due(status, *, now=None, env=None, path=None) -> bool:
    path = path or STATE_PATH
    """Får en automatisk uppdatering starta nu? Alla grindar måste hålla:
    flagga på, opt-out inte vald, lugnt fönster, bevisat nyare version,
    inget prov pågår, och samma version har inte redan fallit/rullats
    tillbaka (aldrig en automatisk omprovningsloop)."""
    now = time.time() if now is None else now
    if not auto_active(env) or not quiet_window(now, env):
        return False
    if not status or not status.get("outdated") or not status.get("latest"):
        return False
    trial = _read(path)
    if trial and trial.get("phase") in ACTIVE_PHASES:
        return False
    if (trial and str(trial.get("to_version")) == str(status.get("latest"))
            and trial.get("phase") in ("rolled_back", "failed", "needs_manual_restore")):
        return False
    return True


def install_kind(env=None) -> str:
    env = os.environ if env is None else env
    forced = str(env.get("EW_INSTALL_KIND", "")).strip().lower()
    if forced in ("addon", "compose", "allinone"):
        return forced
    if env.get("SUPERVISOR_TOKEN"):
        return "addon"
    version = str(env.get("APP_VERSION", "")).strip()
    if re.fullmatch(r"[0-9a-f]{40}", version):
        return "allinone"          # allt-i-ett-bilden sätter commit-SHA
    return "compose"


def deadline_s(env=None) -> int:
    env = os.environ if env is None else env
    try:
        return max(MIN_DEADLINE_S, min(MAX_DEADLINE_S, int(env.get("EW_UPDATE_TRIAL_DEADLINE_S", DEFAULT_DEADLINE_S))))
    except (TypeError, ValueError):
        return DEFAULT_DEADLINE_S


def _read(path=STATE_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(data, path=STATE_PATH):
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".update_trial.", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load(path=None):
    return _read(path or STATE_PATH)


def updater_alive(now=None, path=None) -> bool:
    """Uppdateringsvakten skriver livstecken var 5:e sekund. Äldre än två
    minuter = ingen vakt, och då finns ingen automatisk återgång."""
    now = time.time() if now is None else now
    data = _read(path or UPDATER_HEARTBEAT)
    return bool(data and isinstance(data.get("t"), (int, float)) and now - data["t"] < 120)


def capability(env=None, now=None) -> dict:
    kind = install_kind(env)
    if kind == "addon":
        return {"kind": kind, "automatic_rollback": False, "backup_first": True,
                "updater_alive": False}
    alive = updater_alive(now=now)
    return {"kind": kind, "automatic_rollback": alive, "backup_first": False,
            "updater_alive": alive}


def shadow_now() -> bool:
    try:
        import shadow
        return bool(shadow.active())
    except Exception:
        return True                # kan skuggläget inte bevisas av är det på


def start(from_version, to_version, *, drill=False, trigger="manual", env=None, now=None, path=None):
    path = path or STATE_PATH
    """Armera ett prov. Returnerar (trial, feltext). Feltext None = armerat.

    drill=True är Emils testväg: samma version installeras om och hälsan
    tvingas fallera så återgången bevisas utan att vänta på nästa version.
    Bara ägaren (API-lagret), och aldrig när provkörning uttryckligt stängts av."""
    now = time.time() if now is None else now
    if not flag_on(env):
        return None, "Provkörning är avstängd i den här installationen."
    current = _read(path)
    if current and current.get("phase") in ACTIVE_PHASES:
        return None, "En uppdatering provkörs redan."
    cap = capability(env, now=now)
    if cap["kind"] != "addon" and not cap["updater_alive"]:
        return None, ("Uppdateringsvakten körs inte, så automatisk återgång finns inte. "
                      "Starta den med compose-profilen uppdatering först.")
    trial = {
        "id": uuid.uuid4().hex[:12],
        "kind": cap["kind"],
        "phase": "armed",
        "from_version": str(from_version or "")[:40],
        "to_version": str(to_version or "")[:40],
        "drill": bool(drill),
        "trigger": "auto" if trigger == "auto" else "manual",
        "shadow_before": shadow_now(),
        "started_at": int(now),
        "deadline_s": deadline_s(env),
        "reason": "",
        "history": [{"t": int(now), "phase": "armed",
                     "note": "provåtergång" if drill else
                             "autouppdatering" if trigger == "auto" else "uppdatering"}],
    }
    _write(trial, path)
    return trial, None


def transition(phase, reason="", *, now=None, path=None, **extra):
    path = path or STATE_PATH
    now = time.time() if now is None else now
    trial = _read(path)
    if not trial:
        return None
    trial["phase"] = phase
    if reason:
        trial["reason"] = str(reason)[:300]
    trial.update(extra)
    trial.setdefault("history", []).append(
        {"t": int(now), "phase": phase, "note": str(reason)[:200]})
    trial["history"] = trial["history"][-30:]
    _write(trial, path)
    return trial


def verdict(trial, health, now=None) -> str:
    """'confirm', 'rollback' eller 'wait' ur hälsan den nya versionen visar.

    health: {version_ok, http_ok, heartbeat_age_s, crash_count, shadow_now}
    Okänd hälsa är aldrig godkänd hälsa."""
    now = time.time() if now is None else now
    if not trial or trial.get("phase") not in ("updating", "proving"):
        return "wait"
    if trial.get("shadow_before") and health.get("shadow_now") is False:
        return "rollback"          # skugga före, skarpt efter: aldrig okej
    if int(health.get("crash_count") or 0) >= 3:
        return "rollback"
    age = health.get("heartbeat_age_s")
    healthy = bool(health.get("version_ok") and health.get("http_ok")
                   and isinstance(age, (int, float)) and age < 120)
    if healthy and not trial.get("drill"):
        return "confirm"
    if now - float(trial.get("started_at") or now) >= int(trial.get("deadline_s") or DEFAULT_DEADLINE_S):
        return "rollback"          # provtiden slut utan bevisad hälsa
    if trial.get("drill") and health.get("version_ok"):
        return "rollback"          # provet: bevisa återgången direkt
    return "wait"


def request_rollback(reason="Ägaren avbröt provkörningen", *, path=None):
    path = path or STATE_PATH
    trial = _read(path)
    if not trial or trial.get("phase") not in ACTIVE_PHASES:
        return None, "Ingen provkörning pågår."
    if trial.get("kind") == "addon":
        return None, ("Tillägget kan inte rulla tillbaka sig självt. Återställ backupen "
                      "från före uppdateringen i Home Assistant.")
    return transition("rolling_back", reason, path=path), None


def boot_self_check(running_version, *, now=None, path=None):
    path = path or STATE_PATH
    """Den nya versionen bevisar sig själv vid start: rätt version och
    oförändrat skuggläge skrivs in i provet så vakten (Docker) eller
    ägaren (tillägg) ser det. Ändrar aldrig styrning."""
    now = time.time() if now is None else now
    trial = _read(path)
    if not trial or trial.get("phase") not in ACTIVE_PHASES:
        return None
    note = {"t": int(now), "version": str(running_version or "")[:40],
            "shadow_now": shadow_now()}
    trial["self_check"] = note
    if trial.get("phase") == "armed":
        trial["phase"] = "proving"
    note_text = "självprov vid start"
    if trial.get("kind") == "addon":
        # Tillägget har ingen vakt som bekräftar provet: den nya versionen
        # gör det själv här, annars fastnar provet i proving och blockerar
        # alla framtida autouppdateringar. Skugga före + skarpt efter larmar
        # högt (needs_manual_restore) - automatisk återgång påstås aldrig.
        if trial.get("shadow_before") and note["shadow_now"] is False:
            trial["phase"] = "needs_manual_restore"
            trial["reason"] = ("Skuggläget var på före uppdateringen men är av efter. "
                               "Återställ backupen från före uppdateringen i Home Assistant.")
            note_text = trial["reason"]
        elif note["version"].lstrip("v") == str(trial.get("to_version") or "").lstrip("v") and note["version"]:
            trial["phase"] = "confirmed"
            note_text = "nya versionen bevisad vid start, skuggläget oförändrat"
    trial.setdefault("history", []).append(
        {"t": int(now), "phase": trial["phase"], "note": note_text})
    _write(trial, path)
    return trial


def public_status(env=None, now=None, path=None) -> dict:
    path = path or STATE_PATH
    on = flag_on(env)
    cap = capability(env, now=now)
    trial = _read(path) if on else None
    return {
        "enabled": on,
        "auto_update": auto_update_enabled(env),
        "auto_active": bool(on and auto_update_enabled(env)),
        "quiet_window": f"{QUIET_START_H:02d}:00-{QUIET_END_H:02d}:00",
        "kind": cap["kind"],
        "automatic_rollback": bool(on and cap["automatic_rollback"]),
        "backup_first": cap["backup_first"],
        "updater_alive": cap["updater_alive"],
        "signature_required": str((env or os.environ).get(
            "EW_REQUIRE_SIGNATURE", "")).strip().lower() in ("1", "true", "ja", "yes"),
        "deadline_s": deadline_s(env),
        "trial": ({k: trial.get(k) for k in
                   ("id", "kind", "phase", "from_version", "to_version", "drill", "trigger",
                    "shadow_before", "started_at", "deadline_s", "reason")}
                  if trial else None),
    }


# --- HA-tillägget: be Home Assistant installera, med backup först -----------

def _ha_base(env):
    if env.get("SUPERVISOR_TOKEN"):
        return "http://supervisor/core/api", env["SUPERVISOR_TOKEN"]
    url = str(env.get("HA_URL", "")).strip().rstrip("/")
    tok = str(env.get("HA_TOKEN", "")).strip()
    return (url + "/api", tok) if url and tok else ("", "")


def addon_start_update(env=None, session=None):
    """(ok, feltext). Hittar EnergyWizards update-entitet i HA och ber HA
    installera med backup. Hittas ingen entitet händer ingenting - ärligt
    fel i stället för en knapp som låtsas."""
    env = os.environ if env is None else env
    base, tok = _ha_base(env)
    if not base:
        return False, "Home Assistant nås inte härifrån, så uppdateringen kan inte startas."
    import requests
    http = session or requests
    headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    try:
        r = http.get(f"{base}/states", headers=headers, timeout=10)
        r.raise_for_status()
        states = r.json()
    except Exception:
        return False, "Home Assistant svarade inte, så uppdateringen startades inte."
    entity = None
    for st in states if isinstance(states, list) else []:
        eid = str(st.get("entity_id", ""))
        if not eid.startswith("update."):
            continue
        title = str((st.get("attributes") or {}).get("title", ""))
        if "energywizard" in eid.lower() or "energywizard" in title.lower():
            entity = eid
            break
    if not entity:
        return False, ("Home Assistant visar ingen uppdateringsentitet för EnergyWizard. "
                       "Uppdatera i HA: Inställningar → Tillägg → EnergyWizard → Uppdatera.")
    try:
        r = http.post(f"{base}/services/update/install", headers=headers, timeout=30,
                      json={"entity_id": entity, "backup": True})
        r.raise_for_status()
    except Exception:
        return False, "Home Assistant tog inte emot uppdateringsbegäran. Ingenting ändrades."
    return True, ""


def maybe_auto_addon(status, *, now=None, env=None, path=None, session=None) -> bool:
    path = path or STATE_PATH
    """HA-tillägget: i lugnt fönster, på som standard och utan opt-out, be HA
    installera den nya versionen via update-entiteten med backup först.
    Automatisk återgång finns inte här och påstås aldrig. Docker sköts av
    uppdateringsvakten (updater_agent), inte här. True = startad."""
    env = os.environ if env is None else env
    if install_kind(env) != "addon":
        return False
    if not auto_due(status, now=now, env=env, path=path):
        return False
    trial, err = start((status or {}).get("running"), (status or {}).get("latest"),
                       trigger="auto", env=env, now=now, path=path)
    if err or not trial:
        return False
    ok, err = addon_start_update(env, session=session)
    if not ok:
        transition("failed", err, now=now, path=path)
        return False
    return True
