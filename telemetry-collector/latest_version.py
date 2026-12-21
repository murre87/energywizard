"""Senaste kända version per plattform (Emil 2026-12-21).

Apparna (först Homey) frågar här om en nyare version finns än den
installerade och aviserar i vyn en gång per version. Athom har ingen
ärlig publik väg för en app att fråga efter sin senaste
butiksversion, så sanningen bor här: en enkel latest-version per
plattform som Emil uppdaterar vid släpp.

Så uppdaterar Emil vid släpp: sätt miljövariabeln på collectorn,
t.ex. EW_LATEST_VERSION_HOMEY=0.7.1, och starta om collectorn.
Utan miljövariabel gäller standardvärdena nedan. Plattform utan
känd version svarar ärligt 404 — appen aviserar då ingenting
(ingen falsk avisering). Felformad miljövariabel svarar 503 så
felet syns i stället för att tyst låtsas att ingen version finns.

Publik läsning, ingen autentisering: svaret innehåller bara
plattform + versionsnummer, ingenting om hus eller användare.
Anropet lagras inte.
"""
import os
import re

from fastapi.responses import JSONResponse

# Standardvärden när miljövariabel saknas. Homey 0.7.0 (Build 8)
# ligger i Test + Certification sedan 2026-12-21; vid 0.7.1-släpp
# sätter Emil EW_LATEST_VERSION_HOMEY=0.7.1 (eller bumpar här).
DEFAULT_LATEST = {
    "homey": "0.7.0",
}

_VERSION_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")
_PLATFORM_RE = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")


def latest_for(platform: str):
    """(status, payload) för en plattform. Ren funktion för tester."""
    if not isinstance(platform, str) or not _PLATFORM_RE.match(platform):
        return 404, {"error": "unknown_platform"}
    env_value = os.environ.get(
        "EW_LATEST_VERSION_" + platform.upper().replace("-", "_"), ""
    ).strip()
    value = env_value or DEFAULT_LATEST.get(platform, "")
    if not value:
        return 404, {"error": "no_latest_version", "platform": platform}
    if not _VERSION_RE.match(value):
        return 503, {"error": "misconfigured", "platform": platform}
    return 200, {"platform": platform, "latest": value}


def register(app):
    @app.get("/api/latest-version")
    async def latest_version(platform: str = ""):
        status, payload = latest_for(platform)
        return JSONResponse(
            payload,
            status_code=status,
            headers={"Cache-Control": "public, max-age=3600"},
        )
