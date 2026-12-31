"""update_check.py - finns en nyare EnergyWizard? (Emil 2026-11-13: 84 av 95 hus körde en äldre version och fick inte
rättningarna; tillägg uppdateras inte av sig själva i Home Assistant.)

- HA-tillägget: Supervisor vet installerad version (/addons/self/info: version), men dess version_latest kan vara en
  gammal cache (Pavan-fallet 2026-12-21: gammal add-on, ingen banner). Därför frågas också collectorn
  (/api/latest-version?platform=addon, telemetry-collector/latest_version.py) och senaste är det högsta av de två.
  Kräver hassio_api: true i tilläggets config.yaml.
- Docker: bilderna heter 1.<körningsnummer> (APP_VERSION); senaste lyckade bildbygget på main frågas collectorn
  (platform=docker), med GitHubs öppna API som reserv om collectorn inte svarar.
- Allt-i-ett-Docker (docker run ghcr.io/murre87/energywizard): APP_VERSION är commit-SHA. Collectorn jämför
  commiten mot main (platform=commit&running=<sha>, GitHub compare centralt): bara bevisat efter (förfader
  till main) ger banner, samma tröskel som andra (>2 efter). Dev/grencommit eller collector nere = okänt,
  ingen banner och inget "senaste"-påstående.
- Annars (utveckling, okänt): ingen uppgift - vi påstår aldrig "senaste" utan att veta.

Kanaler (steg 7a): EW_CHANNEL=dev (standard, som förut: senaste lyckade bygget på main) eller stable. stable följer pekaren i
docs/data/channels.json på sajten ({"stable": {"app_version": "1.560"}}), som ändras när en version flyttas till stable. Saknas pekaren
(ännu) eller går den inte att läsa är det "okänt": vi påstår aldrig "senaste" utan att veta. Tillägget följer Supervisors egen uppgift.

Hämtas högst var sjätte timme, i bakgrunden, så att inget anrop väntar på nätet. Appen och webben visar en uppmaning
och motorn skickar en avisering per ny version.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time

log = logging.getLogger(__name__)

REFRESH_S = 6 * 3600
# Collectorn (telemetry.py ENDPOINT): publik läsning, bara plattform +
# versionsnummer skickas dit, ingenting om huset. Frågas högst var
# sjätte timme (REFRESH_S) — ingen hamring, nätfel behåller förra svaret.
COLLECTOR_LATEST_URL = "https://energywizzard.profitalgos.com/telemetry/api/latest-version"
CHANGELOG_URL = "https://github.com/murre87/energywizard/blob/main/ha-addon/smartbox/CHANGELOG.md"
CHANNELS_URL = "https://murre87.github.io/energywizard/data/channels.json"
CHANNELS = ("dev", "stable")
_state: dict = {"at": 0.0, "result": None, "busy": False}
_lock = threading.Lock()


def _ver_tuple(v):
    """\"1.2.399\" -> (1, 2, 399), annars None. Jämförelse sker numeriskt,
    aldrig som text (\"1.2.99\" är äldre än \"1.2.399\")."""
    if not isinstance(v, str) or not re.fullmatch(r"\d+(\.\d+){1,2}", v.strip()):
        return None
    return tuple(int(p) for p in v.strip().split("."))


def versions_behind(running, latest):
    """Hur många versioner huset ligger efter, eller None om det inte går
    att räkna (commit-SHA, olika serier). Docker 1.N och tillägg 1.2.N
    räknas på sista talet inom samma serie."""
    r, l = _ver_tuple(running), _ver_tuple(latest)
    if not r or not l or l <= r:
        return 0 if (r and l) else None
    if r[:-1] != l[:-1]:
        return None                    # seriebyte: avståndet är okänt
    return l[-1] - r[-1]


# Uppdateringstryck (veckokoll punkt 2): bannern visas först när huset
# ligger mer än två versioner efter — en version efter är normalt och
# ska inte tjata. Okänt avstånd men bevisat äldre = banner (Pavan-fallet).
BANNER_BEHIND = 2


def banner_due(status) -> bool:
    if not status or not status.get("outdated") or not status.get("latest"):
        return False
    behind = status.get("versions_behind")
    if behind is None:
        behind = versions_behind(status.get("running"), status.get("latest"))
    return behind is None or behind > BANNER_BEHIND


def _collector_latest(platform: str):
    """Senaste version enligt collectorn, eller None om den inte vet/svarar.
    Okänd senaste = inget påstående, aldrig en gissning. Fel loggas en
    gång per kontroll (var sjätte timme), ingen spam-loop."""
    import requests
    try:
        r = requests.get(COLLECTOR_LATEST_URL, params={"platform": platform},
                         timeout=8, headers={"Accept": "application/json"})
        if r.status_code != 200:
            log.warning("update_check: collectorn svarade %s för %s, senaste version okänd därifrån",
                        r.status_code, platform)
            return None
        v = (r.json() or {}).get("latest")
        return v if _ver_tuple(v) else None
    except Exception as e:
        log.warning("update_check: collectorn nåddes inte för %s (%s), senaste version okänd därifrån",
                    platform, type(e).__name__)
        return None


def _addon_info():
    import requests
    tok = os.environ.get("SUPERVISOR_TOKEN")
    r = requests.get("http://supervisor/addons/self/info", headers={"Authorization": f"Bearer {tok}"}, timeout=8)
    r.raise_for_status()
    d = (r.json() or {}).get("data") or {}
    cur = d.get("version")
    # Supervisors version_latest kan vara en gammal cache (Pavan-fallet):
    # senaste är det högsta av Supervisor och collectorn. Collectorn
    # nere/okänd: Supervisors uppgift gäller som förut.
    candidates = [v for v in (d.get("version_latest"), _collector_latest("addon"))
                  if _ver_tuple(v)]
    latest = max(candidates, key=_ver_tuple) if candidates else None
    outdated = bool(_ver_tuple(cur) and _ver_tuple(latest)
                    and _ver_tuple(cur) < _ver_tuple(latest))
    if d.get("update_available") and not outdated and latest == d.get("version_latest"):
        outdated = True                # Supervisor säger uttryckligen att uppdatering finns
    return {"kind": "addon", "running": cur, "latest": latest, "outdated": outdated}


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


_COMMIT_RE = re.compile(r"[0-9a-f]{7,40}")


def _collector_commit(running: str):
    """Allt-i-ett-commit mot main via collectorn, eller None om okänt.
    Svaret bär outdated + versions_behind (commits efter) bara när
    commiten bevisat är förfader till main; dev/nyare ger outdated
    False utan latest. Fel/offline = None = inget påstående."""
    import requests
    try:
        r = requests.get(COLLECTOR_LATEST_URL,
                         params={"platform": "commit", "running": running},
                         timeout=8, headers={"Accept": "application/json"})
        if r.status_code != 200:
            log.warning("update_check: collectorn svarade %s för commit, senaste version okänd därifrån",
                        r.status_code)
            return None
        d = r.json() or {}
        latest = d.get("latest")
        if latest is not None and not (isinstance(latest, str) and _COMMIT_RE.fullmatch(latest)):
            return None
        behind = d.get("versions_behind")
        if behind is not None and not isinstance(behind, int):
            return None
        return {"latest": latest, "outdated": bool(d.get("outdated") and latest),
                "versions_behind": behind}
    except Exception as e:
        log.warning("update_check: collectorn nåddes inte för commit (%s), senaste version okänd därifrån",
                    type(e).__name__)
        return None


def _docker_info(app_version: str):
    import requests
    m = re.fullmatch(r"1\.(\d+)", app_version or "")
    if not m:
        running = running_version(app_version)
        if running and _COMMIT_RE.fullmatch((app_version or "").strip().lower()):
            info = _collector_commit((app_version or "").strip().lower())
            if info is None:
                return {"kind": "docker", "install": "commit", "running": running,
                        "latest": None, "outdated": False, "versions_behind": None}
            return {"kind": "docker", "install": "commit", "running": running,
                    "latest": info["latest"], "outdated": info["outdated"],
                    "versions_behind": info["versions_behind"]}
        # Annan känd version utan körningsnummer: versionen är känd,
        # bara uppdateringsjämförelsen saknas.
        return {"kind": "docker" if running else "unknown", "running": running,
                "latest": None, "outdated": False}
    if channel() == "stable":
        latest = _stable_app_version()
        return {"kind": "docker", "running": app_version, "latest": latest,
                "outdated": bool(latest and int(m.group(1)) < int(latest.split(".")[1]))}
    # Collectorn först (#1023): ett svar för alla hus i stället för att
    # varje hus frågar GitHub. Svarar den inte/okänt: GitHub direkt, som förut.
    latest = _collector_latest("docker")
    if not latest:
        r = requests.get("https://api.github.com/repos/murre87/energywizard/actions/workflows/docker.yml/runs",
                         params={"branch": "main", "status": "success", "per_page": 1}, timeout=8,
                         headers={"Accept": "application/vnd.github+json"})
        r.raise_for_status()
        runs = (r.json() or {}).get("workflow_runs") or []
        n = runs[0].get("run_number") if runs else None
        latest = f"1.{n}" if n else None
    return {"kind": "docker", "running": app_version, "latest": latest,
            "outdated": bool(_ver_tuple(latest) and _ver_tuple(app_version) < _ver_tuple(latest))}


def _refresh():
    try:
        if os.environ.get("SUPERVISOR_TOKEN"):
            res = _addon_info()
        else:
            res = _docker_info(os.environ.get("APP_VERSION", "").strip())
        res["checked"] = int(time.time())
        if res.get("versions_behind") is None:
            res["versions_behind"] = versions_behind(res.get("running"), res.get("latest"))
        res["banner_due"] = banner_due(res)
        res["channel"] = channel()
        res["changelog"] = CHANGELOG_URL
        _state["result"] = res
    except Exception:
        pass                                   # nätet nere eller API:t svarar inte: behåll förra svaret
    finally:
        _state.update(at=time.time(), busy=False)


def status(block: bool = False, force: bool = False) -> dict | None:
    """Senaste kända läget, eller None om det inte är känt än. Startar en uppdatering i bakgrunden vid behov.
    force=True kollar om även när svaret är färskt (System-sidans knapp på HA-tillägget)."""
    with _lock:
        stale = force or time.time() - _state["at"] > REFRESH_S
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
        how = ("Uppdatera i Home Assistant: Inställningar → Tillägg → ⋮ → Sök efter uppdateringar, öppna sedan EnergyWizard och tryck Uppdatera." if s.get("kind") == "addon"
               else "Hämta den nya bilden (docker pull ghcr.io/murre87/energywizard:latest) och starta om containern, eller låt Watchtower göra det." if s.get("install") == "commit"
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
ANDROID_DIRECT_APK_URL = "https://github.com/murre87/energywizard-android/releases/latest/download/energywizard-android.apk"
_android_state: dict = {"at": 0.0, "result": None, "busy": False}


def _pick_android_apk_url(release: dict) -> str:
    assets = release.get("assets")
    if isinstance(assets, list):
        for a in assets:
            if isinstance(a, dict) and a.get("name") == "energywizard-android.apk" and a.get("browser_download_url"):
                return str(a["browser_download_url"])
        for a in assets:
            if isinstance(a, dict) and str(a.get("name") or "").endswith(".apk") and a.get("browser_download_url"):
                return str(a["browser_download_url"])
    return ANDROID_DIRECT_APK_URL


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
                                        "apk": _pick_android_apk_url(d),
                                        "checked": int(time.time())}
    except Exception:
        pass                                   # nät nere: behåll förra svaret, påstå inget nytt
    finally:
        _android_state.update(at=time.time(), busy=False)


def android_status(block: bool = False) -> dict | None:
    """Senaste Android-release ({latest,url,apk,checked}) eller None om okänt. Högst var 6:e timme."""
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
            dl = s.get("apk") or s["url"]
            notifier.send_emil(f"📱 Ny Android-app: {s['latest']}",
                               f"En ny version av EnergyWizard-appen finns. Tryck här för att uppdatera: {dl}",
                               key="system")
        ew_settings.update(android_update_notified=s["latest"])
    except Exception:
        pass
