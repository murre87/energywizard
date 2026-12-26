"""Senaste kända version per plattform (Emil 2026-12-21).

Apparna frågar här om en nyare version finns än den installerade
och aviserar i vyn en gång per version. Athom har ingen ärlig
publik väg för en app att fråga efter sin senaste butiksversion,
så sanningen bor här: en enkel latest-version per plattform som
Emil uppdaterar vid släpp.

Plattformar:
- homey: miljövariabel/standardvärde (Emil sätter vid släpp).
- addon (#1023, Pavan-fallet 2026-12-21): HA-tilläggets senaste
  version läses automatiskt ur ha-addon/smartbox/config.yaml på
  main — samma fil releasejobbet höjer vid varje publicerad bild.
  Supervisors version_latest kan vara en gammal cache (Pavan satt
  på en gammal add-on utan att någon banner visades), så klienten
  jämför mot det högsta av Supervisor och collectorn.
- docker (#1023): senaste lyckade docker.yml-bygget på main
  (bildversionen 1.<körningsnummer>), så varje hus slipper fråga
  GitHubs API själv.

Så uppdaterar Emil vid släpp: sätt miljövariabeln på collectorn,
t.ex. EW_LATEST_VERSION_HOMEY=0.7.1, och starta om collectorn.
Miljövariabeln vinner alltid (även för addon/docker, som nödstopp
om automatiken skulle läsa fel). Utan miljövariabel gäller
automatiken för addon/docker och standardvärdena nedan för övriga.
Plattform utan känd version svarar ärligt 404 — appen aviserar då
ingenting (ingen falsk avisering). Felformad miljövariabel svarar
503 så felet syns i stället för att tyst låtsas att ingen version
finns. GitHub-läsningen cachas en timme; vid nätfel används förra
svaret, och finns inget förra svar och inget standardvärde blir
det 404 — aldrig ett påhittat versionsnummer.

Publik läsning, ingen autentisering: svaret innehåller bara
plattform + versionsnummer, ingenting om hus eller användare.
Anropet lagras inte.

Serverstyrd notis (Homey 0.7.7, Emil 2026-12-23): svaret kan
bära en notis-flagga notify={id, kind:"next_step"} när
EW_NOTIFY_<PLATTFORM>=<id> är satt (t.ex.
EW_NOTIFY_HOMEY=knuff-2026-12-23, eller
EW_NOTIFY_HOMEY=redo-2026-12-26:ready_sharp för bara redo
hus sedan Homey 0.7.11). Flaggan bär bara id + typ,
aldrig fritext — appen visar sin egen lokaliserade
nästa-steg-text, så den kan per konstruktion inte bli reklam.
Standard av (ingen miljövariabel = ingen flagga). Felformat id
svarar 503 misconfigured ärligt i stället för att tyst låtsas.
Samma id skickas aldrig om till samma hus (appen minns det);
nytt id krävs för ny knuff. Så knuffar Emil: sätt nytt id i
collectorns override och återskapa bara collectorn.
"""
import os
import re
import time

from fastapi.responses import JSONResponse

# Standardvärden när miljövariabel saknas. Homey 0.7.0 (Build 8)
# ligger i Test + Certification sedan 2026-12-21; vid 0.7.1-släpp
# sätter Emil EW_LATEST_VERSION_HOMEY=0.7.1 (eller bumpar här).
# addon-standardvärdet är bara en reserv om GitHub-läsningen aldrig
# lyckats: det kan vara gammalt (då missas en banner, aldrig en
# falsk), automatiken ovan är sanningen.
DEFAULT_LATEST = {
    "homey": "0.7.0",
    "addon": "1.2.399",
}

_VERSION_RE = re.compile(r"^\d{1,4}\.\d{1,4}(\.\d{1,4})?$")
_PLATFORM_RE = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")
_NOTIFY_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

ADDON_CONFIG_URL = ("https://raw.githubusercontent.com/murre87/"
                    "energywizard/main/ha-addon/smartbox/config.yaml")
DOCKER_RUNS_URL = ("https://api.github.com/repos/murre87/energywizard/"
                   "actions/workflows/docker.yml/runs")
_CACHE_S = 3600
_cache: dict = {}          # plattform -> (tid, version)


def _get_json_or_text(url, accept="text/plain"):
    # Bara stdlib: collector-imagen har inte requests (2026-12-24:
    # automatiken föll tyst på reservvärdet 1.2.399 i veckor och
    # uppdateringsbannern nådde aldrig flottan). urllib finns alltid.
    import urllib.request
    req = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "energywizard-collector"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read().decode("utf-8", "replace")


def _fetch_addon():
    text = _get_json_or_text(ADDON_CONFIG_URL)
    m = re.search(r'^version:\s*"?(\d+\.\d+\.\d+)"?\s*$', text, re.M)
    return m.group(1) if m else None


def _fetch_docker():
    import json
    text = _get_json_or_text(
        DOCKER_RUNS_URL + "?branch=main&status=success&per_page=1",
        accept="application/vnd.github+json")
    runs = (json.loads(text) or {}).get("workflow_runs") or []
    n = runs[0].get("run_number") if runs else None
    return f"1.{n}" if n else None


_FETCHERS = {"addon": _fetch_addon, "docker": _fetch_docker}


def _auto_latest(platform: str):
    """Automatisk senaste version för addon/docker, cachad en timme.
    Nätfel: förra svaret om det finns, annars None (ärligt okänt).
    Misslyckad läsning cachas också (med förra svaret) så GitHub
    inte hamras vid fel."""
    now = time.time()
    at, value = _cache.get(platform, (0.0, None))
    if now - at < _CACHE_S:
        return value
    try:
        fetched = _FETCHERS[platform]()
        if fetched and _VERSION_RE.match(fetched):
            value = fetched
    except Exception as e:
        # Synligt i collector-loggen: tyst fallback dolde felet
        # 2026-12-24 (requests saknades i imagen).
        print(f"⚠️ latest-version {platform}: GitHub-läsning misslyckades "
              f"({type(e).__name__}: {e}) - behåller förra svaret/reservvärdet",
              flush=True)
    _cache[platform] = (now, value)
    return value


def latest_for(platform: str):
    """(status, payload) för en plattform. Ren funktion för tester
    (addon/docker läser GitHub via _FETCHERS, som tester mockar)."""
    if not isinstance(platform, str) or not _PLATFORM_RE.match(platform):
        return 404, {"error": "unknown_platform"}
    env_value = os.environ.get(
        "EW_LATEST_VERSION_" + platform.upper().replace("-", "_"), ""
    ).strip()
    if env_value and not _VERSION_RE.match(env_value):
        return 503, {"error": "misconfigured", "platform": platform}
    value = env_value
    if not value and platform in _FETCHERS:
        value = _auto_latest(platform) or ""
    if not value:
        value = DEFAULT_LATEST.get(platform, "")
    if not value:
        return 404, {"error": "no_latest_version", "platform": platform}
    if not _VERSION_RE.match(value):
        return 503, {"error": "misconfigured", "platform": platform}
    payload = {"platform": platform, "latest": value}
    notify_value = os.environ.get(
        "EW_NOTIFY_" + platform.upper().replace("-", "_"), ""
    ).strip()
    if notify_value:
        # "<id>" = next_step som förut. "<id>:ready_sharp"
        # (Homey 0.7.11) går bara till redo hus i appen.
        # Allt annat är felformat och svarar 503 ärligt.
        notify_id, sep, kind = notify_value.partition(":")
        if not sep:
            kind = "next_step"
        if kind not in ("next_step", "ready_sharp") \
                or not _NOTIFY_ID_RE.match(notify_id):
            return 503, {"error": "misconfigured", "platform": platform}
        payload["notify"] = {"id": notify_id, "kind": kind}
    return 200, payload


def register(app):
    @app.get("/api/latest-version")
    async def latest_version(platform: str = ""):
        status, payload = latest_for(platform)
        return JSONResponse(
            payload,
            status_code=status,
            headers={"Cache-Control": "public, max-age=3600"},
        )
