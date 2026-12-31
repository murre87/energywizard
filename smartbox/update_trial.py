"""update_trial.py - provkörning med automatisk återgång vid uppdatering.

Emil 2026-12-31 (steg 2 av 6): uppdateringsknappen ska uppdatera, prova den
nya versionen och själv rulla tillbaka vid krasch, fel eller när provtiden
tar slut. Emils hus först, bakom flagga, han testar själv innan flottan.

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

Säkerhet:
- Avstängt som standard. På bara med EW_UPDATE_TRIAL=1 (miljö) eller
  inställningen update_trial_enabled - Emil sätter den i sitt hus först.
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

STATE_PATH = os.environ.get("EW_UPDATE_TRIAL_PATH", "/data/update_trial.json")
UPDATER_HEARTBEAT = os.environ.get("EW_UPDATER_HEARTBEAT", "/data/updater_heartbeat.json")
DEFAULT_DEADLINE_S = 600
MIN_DEADLINE_S, MAX_DEADLINE_S = 120, 1800
ACTIVE_PHASES = ("armed", "updating", "proving", "rolling_back")
TERMINAL_PHASES = ("confirmed", "rolled_back", "failed", "needs_manual_restore")


def flag_on(env=None) -> bool:
    env = os.environ if env is None else env
    if str(env.get("EW_UPDATE_TRIAL", "")).strip().lower() in ("1", "true", "ja", "yes"):
        return True
    try:
        import ew_settings
        return ew_settings.get("update_trial_enabled") is True
    except Exception:
        return False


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


def load(path=STATE_PATH):
    return _read(path)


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


def start(from_version, to_version, *, drill=False, env=None, now=None, path=STATE_PATH):
    """Armera ett prov. Returnerar (trial, feltext). Feltext None = armerat.

    drill=True är Emils testväg: samma version installeras om och hälsan
    tvingas fallera så återgången bevisas utan att vänta på nästa version.
    Bara bakom samma flagga och bara ägaren (API-lagret)."""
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
        "shadow_before": shadow_now(),
        "started_at": int(now),
        "deadline_s": deadline_s(env),
        "reason": "",
        "history": [{"t": int(now), "phase": "armed",
                     "note": "provåtergång" if drill else "uppdatering"}],
    }
    _write(trial, path)
    return trial, None


def transition(phase, reason="", *, now=None, path=STATE_PATH, **extra):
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


def request_rollback(reason="Ägaren avbröt provkörningen", *, path=STATE_PATH):
    trial = _read(path)
    if not trial or trial.get("phase") not in ACTIVE_PHASES:
        return None, "Ingen provkörning pågår."
    if trial.get("kind") == "addon":
        return None, ("Tillägget kan inte rulla tillbaka sig självt. Återställ backupen "
                      "från före uppdateringen i Home Assistant.")
    return transition("rolling_back", reason, path=path), None


def boot_self_check(running_version, *, now=None, path=STATE_PATH):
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
    trial.setdefault("history", []).append(
        {"t": int(now), "phase": trial["phase"], "note": "självprov vid start"})
    _write(trial, path)
    return trial


def public_status(env=None, now=None, path=STATE_PATH) -> dict:
    on = flag_on(env)
    cap = capability(env, now=now)
    trial = _read(path) if on else None
    return {
        "enabled": on,
        "kind": cap["kind"],
        "automatic_rollback": bool(on and cap["automatic_rollback"]),
        "backup_first": cap["backup_first"],
        "updater_alive": cap["updater_alive"],
        "signature_required": str((env or os.environ).get(
            "EW_REQUIRE_SIGNATURE", "")).strip().lower() in ("1", "true", "ja", "yes"),
        "deadline_s": deadline_s(env),
        "trial": ({k: trial.get(k) for k in
                   ("id", "kind", "phase", "from_version", "to_version", "drill",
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
