"""update_check.py - finns en nyare EnergyWizard? (Emil 2026-11-13: 84 av 95 hus körde en äldre version och fick inte
rättningarna; tillägg uppdateras inte av sig själva i Home Assistant.)

- HA-tillägget: Supervisor vet både installerad och senaste version (/addons/self/info: version, version_latest,
  update_available). Kräver hassio_api: true i tilläggets config.yaml.
- Docker: bilderna heter 1.<körningsnummer> (APP_VERSION); senaste lyckade bildbygget på main hämtas från GitHubs
  öppna API.
- Annars (utveckling, okänt): ingen uppgift - vi påstår aldrig "senaste" utan att veta.

Kanaler (steg 7a): EW_CHANNEL=dev (standard, som förut: senaste lyckade bygget på main) eller stable. stable följer pekaren i
docs/data/channels.json på sajten ({"stable": {"app_version": "1.560"}}), som ändras när en version flyttas till stable. Saknas pekaren
(ännu) eller går den inte att läsa är det "okänt": vi påstår aldrig "senaste" utan att veta. Tillägget följer Supervisors egen uppgift.

Hämtas högst var sjätte timme, i bakgrunden, så att inget anrop väntar på nätet. Appen och webben visar en uppmaning
och motorn skickar en avisering per ny version.
"""
from __future__ import annotations

import os
import re
import threading
import time

REFRESH_S = 6 * 3600
CHANGELOG_URL = "https://github.com/murre87/energywizard/blob/main/ha-addon/smartbox/CHANGELOG.md"
CHANNELS_URL = "https://murre87.github.io/energywizard/data/channels.json"
CHANNELS = ("dev", "stable")
_state: dict = {"at": 0.0, "result": None, "busy": False}
_lock = threading.Lock()


def _addon_info():
    import requests
    tok = os.environ.get("SUPERVISOR_TOKEN")
    r = requests.get("http://supervisor/addons/self/info", headers={"Authorization": f"Bearer {tok}"}, timeout=8)
    r.raise_for_status()
    d = (r.json() or {}).get("data") or {}
    cur, latest = d.get("version"), d.get("version_latest")
    return {"kind": "addon", "running": cur, "latest": latest,
            "outdated": bool(d.get("update_available")) if d.get("update_available") is not None else
            bool(cur and latest and cur != latest)}


def channel() -> str:
    """Kanalen installationen följer: EW_CHANNEL=stable eller dev. Allt annat (och inget) är dev, som förut."""
    c = os.environ.get("EW_CHANNEL", "").strip().lower()
    return c if c in CHANNELS else "dev"


def _stable_app_version():
    """Versionen stable-pekaren pekar på ("1.560"), eller None om pekaren saknas, är tom eller inte går att läsa."""
    import requests
    r = requests.get(CHANNELS_URL, timeout=8, headers={"Accept": "application/json"})
    r.raise_for_status()
    st = ((r.json() or {}).get("stable") or {})
    v = st.get("app_version") if isinstance(st, dict) else None
    return v if isinstance(v, str) and re.fullmatch(r"1\.\d+", v) else None


def running_version(app_version: str | None = None):
    """Versionen som visas, eller None när den inte är känd (nattloop
    2026-12-17: "Version unknown"). dev/local/unknown/tomt är ingen
    version och visas aldrig som en. Allt-i-ett-bilden sätter commit-SHA:
    den visas kort (7 tecken), inte som "unknown"."""
    v = (os.environ.get("APP_VERSION", "") if app_version is None else app_version or "").strip()
    if not v or v.lower() in ("dev", "local", "unknown", "none"):
        return None
    if re.fullmatch(r"[0-9a-f]{40}", v):
        return v[:7]
    return v


def _docker_info(app_version: str):
    import requests
    m = re.fullmatch(r"1\.(\d+)", app_version or "")
    if not m:
        running = running_version(app_version)
        # Commit-SHA (allt-i-ett) eller annan känd version utan körningsnummer:
        # versionen är känd, bara uppdateringsjämförelsen saknas.
        return {"kind": "docker" if running else "unknown", "running": running,
                "latest": None, "outdated": False}
    if channel() == "stable":
        latest = _stable_app_version()
        return {"kind": "docker", "running": app_version, "latest": latest,
                "outdated": bool(latest and int(m.group(1)) < int(latest.split(".")[1]))}
    r = requests.get("https://api.github.com/repos/murre87/energywizard/actions/workflows/docker.yml/runs",
                     params={"branch": "main", "status": "success", "per_page": 1}, timeout=8,
                     headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    runs = (r.json() or {}).get("workflow_runs") or []
    latest = runs[0].get("run_number") if runs else None
    return {"kind": "docker", "running": app_version, "latest": f"1.{latest}" if latest else None,
            "outdated": bool(latest and int(m.group(1)) < int(latest))}


def _refresh():
    try:
        if os.environ.get("SUPERVISOR_TOKEN"):
            res = _addon_info()
        else:
            res = _docker_info(os.environ.get("APP_VERSION", "").strip())
        res["checked"] = int(time.time())
        res["channel"] = channel()
        res["changelog"] = CHANGELOG_URL
        _state["result"] = res
    except Exception:
        pass                                   # nätet nere eller API:t svarar inte: behåll förra svaret
    finally:
        _state.update(at=time.time(), busy=False)


def status(block: bool = False) -> dict | None:
    """Senaste kända läget, eller None om det inte är känt än. Startar en uppdatering i bakgrunden vid behov."""
    with _lock:
        stale = time.time() - _state["at"] > REFRESH_S
        if stale and not _state["busy"]:
            _state["busy"] = True
            if block:
                _refresh()
            else:
                threading.Thread(target=_refresh, daemon=True, name="ew-update-check").start()
    return _state["result"]


_notified = {"version": None}


def notify_if_new() -> None:
    """Motorn: en avisering per ny version (inte vid varje omstart av samma version)."""
    s = status()
    if not s or not s.get("outdated") or not s.get("latest"):
        return
    try:
        import ew_settings
        if ew_settings.get("update_notified") == s["latest"] or _notified["version"] == s["latest"]:
            return
        import notifier
        how = ("Uppdatera i Home Assistant: Inställningar → Tillägg → EnergyWizard → Uppdatera." if s.get("kind") == "addon"
               else "Hämta den nya bilden (docker compose pull) eller låt Watchtower göra det.")
        notifier.send_emil(f"⬆️ Ny version av EnergyWizard: {s['latest']}",
                           f"Du kör {s.get('running') or 'en äldre version'}. {how} Nyheter och rättningar: {CHANGELOG_URL}",
                           key="system")
        ew_settings.update(update_notified=s["latest"])
        _notified["version"] = s["latest"]
    except Exception:
        pass

# --- Android-appen (2026-12-17): avisera när ny APK-release finns ---
ANDROID_RELEASE_URL = "https://api.github.com/repos/murre87/energywizard-android/releases/latest"
ANDROID_APK_URL = "https://github.com/murre87/energywizard-android/releases/latest"
_android_state: dict = {"at": 0.0, "result": None, "busy": False}


def _android_refresh():
    try:
        import requests
        r = requests.get(ANDROID_RELEASE_URL, timeout=8,
                         headers={"Accept": "application/vnd.github+json"})
        r.raise_for_status()
        d = r.json() or {}
        tag = str(d.get("tag_name") or "").strip()
        if tag:
            _android_state["result"] = {"latest": tag, "url": d.get("html_url") or ANDROID_APK_URL,
                                        "checked": int(time.time())}
    except Exception:
        pass                                   # nät nere: behåll förra svaret, påstå inget nytt
    finally:
        _android_state.update(at=time.time(), busy=False)


def android_status(block: bool = False) -> dict | None:
    """Senaste Android-release ({latest,url,checked}) eller None om okänt. Högst var 6:e timme."""
    with _lock:
        stale = time.time() - _android_state["at"] > REFRESH_S
        if stale and not _android_state["busy"]:
            _android_state["busy"] = True
            if block:
                _android_refresh()
            else:
                threading.Thread(target=_android_refresh, daemon=True,
                                 name="ew-android-check").start()
    return _android_state["result"]


def notify_android_if_new() -> None:
    """En avisering per ny Android-version. Första kollen sätter bara baslinjen
    (ingen avisering för versionen som redan fanns när funktionen slog på)."""
    s = android_status()
    if not s or not s.get("latest"):
        return
    try:
        import ew_settings
        seen = ew_settings.get("android_update_notified")
        if seen == s["latest"]:
            return
        if seen:
            import notifier
            notifier.send_emil(f"📱 Ny Android-app: {s['latest']}",
                               f"En ny version av EnergyWizard-appen finns. Hämta den här: {s['url']}",
                               key="system")
        ew_settings.update(android_update_notified=s["latest"])
    except Exception:
        pass
