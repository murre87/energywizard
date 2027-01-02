"""EnergyWizard Webdashboard: ny dator-/surfplatte-dashboard, ersätter smartdashboard
(Streamlit) stegvis (EnergyWizard Open, Fas A-F - se /home/emil/.claude/plans/
glowing-moseying-octopus.md). Byggd på samma mönster som ewapp (FastAPI, inget
byggsteg, delad databas) men med en desktop-layout (sidomeny, flera sidor samtidigt
synliga, vanlig scroll) istället för ewapp:s enda-skärm-mobillayout.

Fas A: bara inloggning (delad med ewapp via smartbox/webauth.py), sidomeny-skal med
alla 13 planerade sidor, och en testgraf som bevisar att ECharts-pipen fungerar.
Ingen sida har riktigt innehåll än - det är Fas B och framåt.
"""
import asyncio
import hashlib
import hmac
import json
import math
import os
import sys
import threading
import time
import zoneinfo
from contextlib import asynccontextmanager

import re
import requests

# Image updates must not import shared helpers from an older host checkout.
sys.path.insert(0, "/opt/energywizard/smartbox" if os.path.isdir("/opt/energywizard/smartbox") else "/smartbox")
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy import create_engine, text

import webauth
try:
    import device_tokens
    import qr_svg
except ImportError:                   # äldre smartbox/ på värden: QR-parning (#785) är av, resten som förut
    device_tokens = qr_svg = None
try:
    import mobile_proxy
except ImportError:                   # äldre smartbox/ på värden: /mobile/ är av, resten som förut
    mobile_proxy = None
import discovery
import electric_heat
import house_config
import manual_car
try:
    import ocpp_charger
    import ocpp_server
except ImportError:                   # äldre smartbox/ på värden: OCPP-kortet är av, resten som förut
    ocpp_charger = ocpp_server = None
from public_errors import validation_message
from local_sql import local_sql, installation_timezone
import pump_duty
import car_log
import pump
from image_updates import ImageUpdates

IMAGE_UPDATES = ImageUpdates()
_image_update_task = None


async def _image_update_loop():
    while True:
        await asyncio.to_thread(IMAGE_UPDATES.check)
        await asyncio.sleep(60)

WATCHTOWER_URL = os.environ.get("WATCHTOWER_URL", "http://host.docker.internal:8090")
WATCHTOWER_TOKEN = os.environ.get("WATCHTOWER_API_TOKEN", "")
# Bara på utvecklarens egen installation: telemetrisamlarens sammanställning (antal aktiva + utrustning).
TELEMETRY_STATS_URL = os.environ.get("TELEMETRY_STATS_URL", "").strip()
TELEMETRY_STATS_TOKEN = os.environ.get("TELEMETRY_STATS_TOKEN", "").strip()       # samma som samlarens STATS_TOKEN
# #265: utöver owner får namnen i TELEMETRY_ADMIN_USERS se Installationer (anonym flotta/fel).
# Ge dem EW_USERS=namn:lösen:family - inte :owner. Flottkonton får BARA Installationer — inte
# ägarens hus-UI (Översikt/Elbil/…); se _is_fleet_admin + guard nedan.
TELEMETRY_ADMIN_USERS = {
    u.strip().lower()
    for u in os.environ.get("TELEMETRY_ADMIN_USERS", "").split(",")
    if u.strip()
}
INSTALLS_PAGE = {"id": "installationer", "name": "Installationer", "icon": "👥", "built": True, "group": "System"}
# API-vägar ett flottkonto får nå. Allt annat (ägarens sensorer, styrning, logg) är 403.
FLEET_ADMIN_API = frozenset({
    "/api/me", "/api/installs", "/api/installs/support", "/api/login", "/api/logout", "/api/setup/status", "/api/ping",
})


def _is_fleet_admin(role: str | None, user: str | None) -> bool:
    """Allowlistad family-användare: flottvy, inte husägare (och inte gäst)."""
    if not TELEMETRY_STATS_URL or role != "family":
        return False
    return (user or "").strip().lower() in TELEMETRY_ADMIN_USERS


def _can_view_installs(role: str | None, user: str | None) -> bool:
    """Utvecklarserverns flottvy: owner, eller allowlistad family (#265)."""
    if not TELEMETRY_STATS_URL:
        return False
    if role == "owner":
        return True
    return _is_fleet_admin(role, user)
# /v1/check gör en riktig registry-koll (tar ~5s) - cachas här så "System"-sidan
# inte startar om den varje gång sidan öppnas.
_wt_cache = {"ts": 0, "data": None}
WT_CACHE_TTL = 600

from sqlalchemy import URL as _SA_URL
ENGINE = create_engine(
    _SA_URL.create("postgresql+psycopg", username=os.environ['POSTGRES_USER'],
                   password=os.environ['POSTGRES_PASSWORD'],
                   host=os.environ.get('POSTGRES_HOST', 'postgres-smartbox'),
                   database=os.environ['POSTGRES_DB']),
    pool_pre_ping=True, pool_size=3, max_overflow=2, pool_timeout=5,
    connect_args={"connect_timeout": 10, "options": "-c lock_timeout=5000 -c statement_timeout=120000 -c idle_in_transaction_session_timeout=120000"},  # tak, se database_engine.py
)

# Eget salt ("webdash") -> egen cookie-scope, skild session från ewapp även om PASSWORD
# är detsamma. family-rollen har inga skriv-vägar än (Fas A har inga formulär alls).
AUTH = webauth.Auth(salt="webdash", family_write_prefixes=(), cookie="ew_web")      # egen kaka, se webauth.Auth

# -- styrkommandon: samma knappar som ewapp, inte dubblerad logik ------------------------
# webdashboard har ingen egen Tesla/Nissan/SolarEdge/spa-styrningskod - den enda riktiga
# hårdvarulogiken (handskakningar, HA-anrop) finns i ewapp/app.py, redan testad i skarp
# drift. Istället för att skriva om den (gissad kod = exakt det det här projektet undviker,
# se ROADMAP) PROXAR webdashboard de skrivande anropen till ewapp-containern internt
# (samma docker-nät, container_name "ewapp", port 8502) med ett eget serversignerat
# "ew"-cookie - exakt samma HMAC-formel ewapp/app.py:s _sign() använder (salt "ewapp"),
# bara byggd server-till-server här istället för att komma från webbläsaren.
# OBS: /api/secure + /api/tesla/access (lås/upplåsning/luckor) är MEDVETET INTE proxade -
# det är ett separat omverifieringsflöde (eget "ew2"-cookie, lösenord igen, 10 minuters
# fönster) som förtjänar sin egen, noga testade implementation - inte en hastig kopia.
EWAPP_URL = os.environ.get("EWAPP_URL", "http://ewapp:8502")
_EWAPP_SECRET = webauth.session_key(webauth.owner_password(), "ewapp")


def _ewapp_cookie() -> str:
    exp = int(time.time()) + 60
    payload = f"{exp}.owner.owner"
    return f"{payload}.{hmac.new(_EWAPP_SECRET, payload.encode(), hashlib.sha256).hexdigest()}"


async def _ewapp_proxy(path: str, body: dict, extra_cookies: dict | None = None) -> JSONResponse:
    try:
        cookies = {"ew": _ewapp_cookie()}
        cookies.update(extra_cookies or {})
        r = requests.post(f"{EWAPP_URL}{path}", cookies=cookies, json=body, timeout=25)
    except requests.RequestException as e:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)
    try:
        data = r.json()
    except ValueError:
        data = {"detail": r.text}
    return JSONResponse(data, status_code=r.status_code)


# -- Bil-lås/luckor: eget, separat omverifieringsflöde (ew2), inte bara proxat rakt av ----
# Lås upp/luckor kräver lösenordet igen (10 min) precis som i ewapp - webdashboard har sin
# EGEN ew2-kaka (samma hemlighet/formel som ewapp:s _secure_ok(), eftersom bägge delar
# PASSWORD) så den kan vidareskickas till ewapp:s /api/tesla/access och godkännas där utan
# att webdashboard behöver duplicera Tesla-hanteringen eller spärrlogiken - ewapp:s egen
# _secure_ok()/_unlock_fails kör fortfarande på riktigt, bara anropad härifrån också.
_secure_fails: dict = {}


def _secure_ok(request: Request) -> bool:
    v = request.cookies.get("ew2", "")
    try:
        exp, sig = v.split(".", 1)
        return int(exp) > time.time() and _ct_eq(sig, hmac.new(_EWAPP_SECRET, ("sec" + exp).encode(), hashlib.sha256).hexdigest())
    except Exception:
        return False


# Sidorna enligt inventeringen av smartdashboard. "built": False döljs i menyn (se /api/me)
# tills sidan faktiskt har eget innehåll i app.js - en platshållarflik ("byggs i en senare
# fas") är precis det en betatestare tolkar som att allt är trasigt, så den ska aldrig
# synas i en skarp installation.
# group ritar rubriken i menyn (#774). fold betyder att sidan slås ihop med en annan när
# den finns: temperaturerna ligger då på värmepumpen, aviseringarna under Inställningar.
PAGES = [
    {"id": "oversikt", "name": "Översikt", "icon": "📊", "built": True, "group": "Hus"},
    {"id": "ekonomi", "name": "Ekonomi", "icon": "💰", "built": True, "group": "Hus"},
    {"id": "elforbrukning", "name": "Elförbrukning", "icon": "🔌", "built": True, "group": "Hus"},
    {"id": "elbil", "name": "Elbil", "icon": "⚡", "built": True, "group": "Utrustning"},
    {"id": "varmepump", "name": "Värmepump", "icon": "♨️", "built": True, "group": "Utrustning"},
    {"id": "solceller", "name": "Solceller", "icon": "☀️", "built": True, "group": "Utrustning"},
    {"id": "spabad", "name": "Spabad", "icon": "🛁", "built": True, "group": "Utrustning"},
    {"id": "lampor", "name": "Lampor", "icon": "💡", "built": True, "group": "Utrustning"},
    {"id": "temperaturer", "name": "Temperaturer", "icon": "🌡️", "built": True, "group": "Utrustning", "fold": "varmepump"},
    {"id": "prognos", "name": "Prognos", "icon": "📅", "built": True, "group": "Tid"},
    {"id": "historik", "name": "Historik", "icon": "📈", "built": True, "group": "Tid"},
    {"id": "logg", "name": "Logg", "icon": "📜", "built": True, "group": "Tid"},
    {"id": "app", "name": "App", "icon": "📱", "built": True, "group": "System"},
    {"id": "installningar", "name": "Inställningar", "icon": "⚙️", "built": True, "group": "System"},
    {"id": "aviseringar", "name": "Aviseringar", "icon": "🔔", "built": True, "group": "System", "menu": False, "fold": "installningar"},
    {"id": "nyheter", "name": "Nyheter", "icon": "📰", "built": True, "group": "System"},
    {"id": "om", "name": "Om EnergyWizard", "icon": "💡", "built": True, "group": "System"},
    {"id": "system", "name": "System", "icon": "🛠️", "built": True, "group": "System"},
]

def _ct_eq(a, b) -> bool:
    """Konstanttidsjämförelse som tål icke-ASCII-text. hmac.compare_digest kastar TypeError på en str med å, ä eller ö, så en felaktig gissning med
    svenska tecken blev 500 i stället för 401."""
    import hmac
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


@asynccontextmanager
async def _lifespan(_app):
    await _start_image_checks()
    await _start_year_use_warm()
    await _print_welcome()
    try:
        yield
    finally:
        await _stop_image_checks()


app = FastAPI(title="EnergyWizard Webdashboard", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=_lifespan)
# Laddtid (Emil 2026-12-31): JS/CSS skickades okomprimerade (app.js 727 kB)
# genom proxyn, vars gzip bara täckte text/html. Komprimera här i stället,
# så alla installationer får det utan proxykonfiguration.
app.add_middleware(GZipMiddleware, minimum_size=500)


async def _start_image_checks():
    global _image_update_task
    _image_update_task = asyncio.create_task(_image_update_loop())
    try:
        import savings
        from datetime import datetime
        from local_sql import installation_timezone
        today = datetime.now(installation_timezone()).date().isoformat()
        with ENGINE.connect() as c:
            savings.cached(c, today)
    except Exception:
        pass


# Årsförbrukningen (consumption-year) skannar årets minuttabeller kallt
# (27-31 s på Emils nuc, varv 14/15); cachen i year_use lever 6 h för
# avslutade månader. Förvärm i bakgrundstråd vid uppstart och var 4:e timme
# (warm() fräschar vid halva TTL:en) så ingen besökare får den kalla frågan.
# Blockerar aldrig uppstarten och felar tyst i loggen, sidan funkar ändå.
_YEAR_WARM_INTERVAL_S = 4 * 3600


def _warm_year_use():
    try:
        import year_use
        t0 = time.monotonic()
        with ENGINE.connect() as c:
            year_use.warm(c)
        print(f"🔥 Årsförbrukningens cache förvärmd på {time.monotonic() - t0:.1f} s", flush=True)
    except Exception as e:
        print(f"⚠️ Förvärmningen av årsförbrukningen felade: {e}", flush=True)


def _year_use_warm_loop():
    time.sleep(20)               # låt dashboarden (och savings-värmningen) komma upp först
    while True:
        _warm_year_use()
        time.sleep(_YEAR_WARM_INTERVAL_S)


async def _start_year_use_warm():
    threading.Thread(target=_year_use_warm_loop, daemon=True, name="year-use-warm").start()


async def _stop_image_checks():
    if _image_update_task:
        _image_update_task.cancel()
        try:
            await _image_update_task
        except asyncio.CancelledError:
            pass


@app.get("/api/image-updates")
async def image_updates(request: Request, force: bool = False):
    return await asyncio.to_thread(IMAGE_UPDATES.check, force)

try:
    import ew_journal
    ew_journal.install("webb")                 # installationens logg (smartbox/ew_journal.py)
except Exception as _je:
    print(f"⚠️ Loggen startade inte: {_je}")


async def _print_welcome():
    """Skriver ut adressen i docker-loggarna direkt vid start, samma mönster som
    ha-gateway/print-url.sh - annars är README den ENDA platsen en ny användare kan
    hitta adressen, och det kräver att man redan vet att man ska leta där. Kan inte
    räkna ut värdens egen LAN-IP pålitligt inifrån en bridge-nätverkad container
    (containerns egen IP är inte samma sak, skulle bli missvisande) - ärligt
    generiskt istället för en gissning som ser exakt ut men kan vara fel."""
    print("")
    print("=" * 66)
    print("🔆  EnergyWizard webdashboard är igång!")
    print("    Besök http://<din-servers-lokala-IP>:8503 i webbläsaren")
    print("    (hittar du inte IP:n? \"ip addr\" på servern, eller din routers DHCP-lista)")
    print("=" * 66)
    print("")


@app.middleware("http")
async def guard(request: Request, call_next):
    err = AUTH.guard_response(request)
    if err is not None:
        return err
    # Flottkonto (#265): bara Installationer — blockera övriga hus-API:er även om UI:t läcker.
    role, user = AUTH.session(request)
    if _is_fleet_admin(role, user):
        p = request.url.path
        if p.startswith("/api/") and p not in FLEET_ADMIN_API:
            return JSONResponse(
                {"detail": "Flottkonto: du ser bara Installationer, inte det här huset"},
                status_code=403,
            )
    resp = await call_next(request)
    resp.headers.update(webauth.SECURITY_HEADERS)
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/static/") or request.url.path == "/" or request.url.path.endswith(".js"):
        # Versionsmärkta filer (?v=innehållshash) kan cachas för evigt: ny
        # version = ny URL. Omärkta hämtas alltid om, annars ser man kvarbliven
        # gammal kod efter en uppdatering (2026-10-31).
        if request.query_params.get("v"):
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.post("/api/login")
async def login(request: Request):
    return await AUTH.login(request)


@app.post("/api/logout")
async def logout():
    return AUTH.logout()


# ---------- Mobilappen under /mobile/ (#784) ----------
# HA stöder bara en Ingress-port per tillägg (dashboardens 8503), så ewapp
# proxas hit under en sökväg i stället för att kräva egen portöppning - då
# nås mobilappen via HA:s sidomeny och Nabu Casa. Port 8502 finns kvar.
# Kräver dashboard-session (Ingress-användaren eller egen kaka); till ewapp
# mintas en kortlivad kaka med samma roll (smartbox/mobile_proxy.py).
@app.get("/mobile")
async def mobile_redirect():
    return RedirectResponse("mobile/", status_code=307)   # relativ: rätt även under Ingress-prefixet


@app.api_route("/mobile/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"])
async def mobile_app(path: str, request: Request):
    if mobile_proxy is None:
        return JSONResponse({"detail": "Mobilappen är inte tillgänglig i den här versionen"}, status_code=503)
    secret = webauth.session_key(webauth.owner_password(), "ewapp")
    role, user = AUTH.session(request)
    forward_auth = ""
    # Android-appen kan använda samma port som webdashboard (8503 / reverse proxy)
    # under /mobile/: antingen med Bearer ewt_...-enhetstoken (ping/session/widget)
    # eller med den ew-kaka som POST /mobile/api/mobile/session utfärdade till WebViewn.
    if role is None and device_tokens is not None and request.headers.get("authorization"):
        raw = device_tokens.extract_bearer(request.headers.get("authorization"))
        if raw:
            try:
                with ENGINE.begin() as conn:
                    info = device_tokens.verify_token(conn, raw, client_ip=AUTH.client_ip(request))
            except Exception:
                info = None
            if info:
                role, user = info["role"], info["user"]
                forward_auth = request.headers.get("authorization", "")
    if role is None and request.cookies.get("ew"):
        role, user = mobile_proxy.verify_ewapp_cookie(request.cookies.get("ew", ""), secret)
    if role is None:
        # Android-appen (UA EnergyWizardAndroid/) får 401 i stället för
        # redirect: appen bootstrapar då om sin kaka. En 307 till "../"
        # lämnade WebViewn på webbdashboarden, med dubbla menyer och
        # "finns som Android-app"-banner inne i appen. Men aldrig rå JSON
        # på en navigering: misslyckas ombootstrapen (kakan fastnade inte)
        # ska användaren se en begriplig sida, inte {"detail": ...}.
        if not path and "EnergyWizardAndroid/" not in request.headers.get("user-agent", ""):
            return RedirectResponse("../", status_code=307)   # webbläsare: till inloggningen (relativt, Ingress-säkert)
        if not path and request.method == "GET":
            en = request.headers.get("accept-language", "").lower().startswith("en")
            title = "Not signed in" if en else "Inte inloggad"
            body = ("The app session is missing. Close and reopen the EnergyWizard app, "
                    "or pair the phone again under the App tab in the web dashboard."
                    if en else
                    "App-sessionen saknas. Stäng och öppna EnergyWizard-appen igen, "
                    "eller para telefonen på nytt under fliken App i webbdashboarden.")
            return HTMLResponse(
                f'<!doctype html><html lang="{"en" if en else "sv"}"><head><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width, initial-scale=1">'
                f"<title>{title} – EnergyWizard</title></head>"
                f'<body style="font-family:system-ui,sans-serif;background:#0b1220;color:#e8eef7;'
                f'padding:32px 20px;line-height:1.5"><h1 style="font-size:1.3rem">{title}</h1>'
                f"<p>{body}</p></body></html>",
                status_code=401, headers={"Cache-Control": "no-store"})
        return JSONResponse({"detail": "Inte inloggad"}, status_code=401)
    if _is_fleet_admin(role, user):
        return JSONResponse({"detail": "Flottkonto: du ser bara Installationer, inte det här huset"}, status_code=403)
    clean = mobile_proxy.clean_path(path)
    if clean is None:
        return JSONResponse({"detail": "Finns inte"}, status_code=404)
    body = await request.body()
    # Ägaren mintas som "owner" (som vid direkt ewapp-inloggning), inte HA-namnet:
    # ewapps /api/secure slår upp lösenordet på användarnamnet och hade annars
    # nekat bil-lås via Ingress för alla vars HA-namn inte är "owner".
    headers = mobile_proxy.upstream_headers(
        request.headers, role, "owner" if role == "owner" else user, secret,
        ew2=request.cookies.get("ew2", ""), client_ip=AUTH.client_ip(request),
        proto="https" if mobile_proxy.is_https(request.headers, request.url.scheme) else "http",
        forward_authorization=forward_auth)
    url = f"{EWAPP_URL}/{clean}"
    if request.url.query:
        url += f"?{request.url.query}"

    def _open():
        # stream=True + iter_content nedan: SSE (/mobile/api/stream) och
        # nedladdningar strömmas igenom i stället för att buffras. Läs-
        # timeouten är längre än ewapps egna HA-anrop (25 s) men kort nog
        # att en död ewapp märks; SSE pingar var 20:e sekund.
        return requests.request(request.method, url, headers=headers, data=body or None,
                                stream=True, allow_redirects=False, timeout=(5, 65))
    try:
        upstream = await asyncio.to_thread(_open)
    except requests.RequestException:
        return JSONResponse({"detail": "Nådde inte mobilappen (ewapp)"}, status_code=502)
    prefix = mobile_proxy.browser_prefix(request.headers.get("x-ingress-path"))
    secure = mobile_proxy.is_https(request.headers, request.url.scheme)
    raw_headers = upstream.raw.headers.items() if upstream.raw is not None else upstream.headers.items()

    def _body():
        try:
            yield from upstream.iter_content(chunk_size=16384)
        except requests.RequestException:
            return          # ewapp dog mitt i strömmen: avsluta rent, klienten ansluter om
        finally:
            upstream.close()
    pairs = mobile_proxy.response_headers(
        raw_headers, prefix, secure,
        # Appens Bearer-bootstrap: utelämna Path på sessionkakan, servern
        # känner inte reverse proxyns prefix (/wd/mobile hos Emil) och en
        # Path=/mobile-kaka matchar aldrig /wd/mobile/ - appen satte kakan
        # manuellt mot bas-URL:en och fick ändå 401 (2026-12-16). WebViewn
        # härleder då default-path ur bas-URL:en. Se mobile_proxy.
        omit_cookie_path=bool(forward_auth) and clean == "api/mobile/session")
    resp = StreamingResponse(_body(), status_code=upstream.status_code,
                             headers={k: v for k, v in pairs if k.lower() != "set-cookie"})
    # Flera Set-Cookie (ew + ew2 vid utloggning) ryms inte i en dict.
    resp.raw_headers.extend((b"set-cookie", v.encode("latin-1")) for k, v in pairs if k.lower() == "set-cookie")
    return resp


# ---------- Enhetstokens och QR-parning för Android-appen (#785) ----------
# Bara ägaren, bara via sessionskakan: Bearer är medvetet inte inkopplad i
# webdashboardens AUTH, så en enhetstoken kan aldrig hantera tokens här.
def _require_token_owner(request: Request) -> str:
    role, user = AUTH.session(request)
    if role != "owner":
        raise HTTPException(403, "Det här kan bara administratören ändra")
    if device_tokens is None:
        raise HTTPException(503, "Mobil-API:t är inte tillgängligt i den här versionen")
    return user


@app.get("/api/tokens")
async def list_device_tokens(request: Request):
    _require_token_owner(request)
    with ENGINE.begin() as conn:
        return {"ok": True, "tokens": device_tokens.list_tokens(conn)}


@app.post("/api/tokens")
async def create_device_token(request: Request):
    user = _require_token_owner(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        with ENGINE.begin() as conn:
            result = device_tokens.create_token_with_pairing(
                conn, body=body, created_by=user, render_qr=qr_svg.render_svg)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@app.delete("/api/tokens/{token_id}")
async def delete_device_token(token_id: str, request: Request):
    user = _require_token_owner(request)
    with ENGINE.begin() as conn:
        revoked = device_tokens.revoke_token(conn, token_id, revoked_by=user)
    if not revoked:
        raise HTTPException(404, "Token hittades inte eller är redan återkallad")
    return {"ok": True}

# ---------- AI-assistent med scope: hanteringen proxas till ewapp ----------
# Samma kort som i appen (smartbox/static/ai_assistant.js); ewapp äger
# MCP/OAuth och verkställandet, webben duplicerar ingen logik.
def _ai_forwarded_headers(request: Request) -> dict:
    """Så ewapp kan bygga MCP-adressen på den adress ägaren faktiskt
    öppnar webben på, inte den interna containeradressen."""
    return {
        "x-forwarded-proto": request.headers.get("x-forwarded-proto") or request.url.scheme,
        "x-forwarded-host": request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc,
        "x-forwarded-prefix": (request.headers.get("x-forwarded-prefix")
                               or request.headers.get("x-ingress-path") or "").rstrip("/"),
    }


@app.get("/api/driver-catalog")
async def driver_catalog_wd(request: Request):
    # Samma genererade katalog som i appen och på sajten, direkt ur
    # registren — webben duplicerar ingen lista.
    import driver_catalog
    return driver_catalog.build_catalog()


@app.get("/api/ai")
async def ai_overview_wd(request: Request):
    _require_token_owner(request)
    try:
        r = requests.get(f"{EWAPP_URL}/api/ai", cookies={"ew": _ewapp_cookie()},
                         headers=_ai_forwarded_headers(request), timeout=25)
        return JSONResponse(r.json(), status_code=r.status_code)
    except Exception:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)


async def _ai_proxy(request: Request, path: str) -> Response:
    """MCP/OAuth proxas rakt till ewapp så kundens AI når /mcp på samma
    adress som webben. Ingen WD-inloggning krävs här: AI:n har sin egen
    OAuth-token som ewapp validerar. Bara samtycket (/oauth/authorize)
    får en ägarkaka, och bara när WD-sessionen verkligen är ägaren —
    annars svarar ewapp ärligt att ägaren ska logga in först."""
    body = await request.body()
    headers = _ai_forwarded_headers(request)
    for h in ("content-type", "authorization", "accept"):
        if request.headers.get(h):
            headers[h] = request.headers[h]
    cookies = {}
    if path.startswith("/oauth/authorize"):
        role, _user = AUTH.session(request)
        if role == "owner":
            cookies = {"ew": _ewapp_cookie()}
    url = f"{EWAPP_URL}{path}"
    if request.url.query:
        url += f"?{request.url.query}"
    try:
        r = await asyncio.to_thread(
            requests.request, request.method, url, headers=headers,
            cookies=cookies, data=body or None, allow_redirects=False, timeout=25)
    except requests.RequestException:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)
    out = {h: r.headers[h] for h in ("location", "www-authenticate", "cache-control")
           if r.headers.get(h)}
    return Response(content=r.content, status_code=r.status_code, headers=out,
                    media_type=r.headers.get("content-type"))


@app.get("/.well-known/oauth-authorization-server")
async def ai_oauth_metadata_wd(request: Request):
    return await _ai_proxy(request, "/.well-known/oauth-authorization-server")


@app.get("/.well-known/oauth-protected-resource")
@app.get("/.well-known/oauth-protected-resource/mcp")
async def ai_resource_metadata_wd(request: Request):
    return await _ai_proxy(request, "/.well-known/oauth-protected-resource")


@app.post("/oauth/register")
async def ai_register_wd(request: Request):
    return await _ai_proxy(request, "/oauth/register")


@app.api_route("/oauth/authorize", methods=["GET", "POST"])
async def ai_authorize_wd(request: Request):
    return await _ai_proxy(request, "/oauth/authorize")


@app.post("/oauth/token")
async def ai_token_wd(request: Request):
    return await _ai_proxy(request, "/oauth/token")


@app.api_route("/mcp", methods=["GET", "POST"])
async def ai_mcp_wd(request: Request):
    return await _ai_proxy(request, "/mcp")


@app.post("/api/ai/revoke")
async def ai_revoke_wd(request: Request):
    _require_token_owner(request)
    return await _ewapp_proxy("/api/ai/revoke", await request.json())


@app.get("/api/ai/gateway")
async def ai_gateway_overview_wd(request: Request):
    _require_token_owner(request)
    try:
        r = requests.get(f"{EWAPP_URL}/api/ai/gateway", cookies={"ew": _ewapp_cookie()}, timeout=25)
        return JSONResponse(r.json(), status_code=r.status_code)
    except Exception:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)


@app.post("/api/ai/gateway/enable")
async def ai_gateway_enable_wd(request: Request):
    _require_token_owner(request)
    return await _ewapp_proxy("/api/ai/gateway/enable", await request.json())


@app.post("/api/ai/gateway/pairing")
async def ai_gateway_pairing_wd(request: Request):
    _require_token_owner(request)
    return await _ewapp_proxy("/api/ai/gateway/pairing", await request.json())


@app.post("/api/ai/gateway/revoke")
async def ai_gateway_revoke_wd(request: Request):
    _require_token_owner(request)
    return await _ewapp_proxy("/api/ai/gateway/revoke", await request.json())


@app.post("/api/ai/gateway/decide")
async def ai_gateway_decide_wd(request: Request):
    _require_token_owner(request)
    return await _ewapp_proxy("/api/ai/gateway/decide", await request.json())

@app.post("/api/ai/decide")
async def ai_decide_wd(request: Request):
    _require_token_owner(request)
    return await _ewapp_proxy("/api/ai/decide", await request.json())




# ---------- Startguiden: lösenord, Home Assistant, prylar (allt i webben) ----------
import ew_settings  # noqa: E402
import homeassistant  # noqa: E402


def _devices_chosen() -> bool:
    # Filen som den står (inte med standardvärden ifyllda): något mer än house_id?
    try:
        import yaml
        with open(HOUSE_CONFIG_FILE, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    except Exception:
        return False
    return isinstance(cfg, dict) and any(k != "house_id" and v for k, v in cfg.items())


def _setup_code_needed(request: Request) -> bool:
    """Engångskod krävs för första lösenordet, utom via HA Ingress där
    HA redan loggat in ägaren (punkt 32)."""
    return webauth.Auth.ingress_user(request) is None


def _ensure_setup_code() -> str:
    import setup_code
    if setup_code.env_code():
        return setup_code.env_code()
    stored = ew_settings.get("setup_code", "") or ""
    if not stored:
        stored = setup_code.generate()
        ew_settings.update(setup_code=stored)
    print("=" * 66, flush=True)
    print(f"🔐 EnergyWizard startguide: engångskod {stored}", flush=True)
    print("   Skriv in den i webben när du väljer första lösenordet.", flush=True)
    print("=" * 66, flush=True)
    return stored


@app.get("/api/setup/status")
async def api_setup_status(request: Request):
    """Vad som saknas. Öppen före inloggning, men avslöjar inget utöver ja/nej."""
    role, _ = AUTH.session(request)
    has_pw = bool(webauth.owner_password())
    if not has_pw and _setup_code_needed(request):
        _ensure_setup_code()   # koden ska finnas i loggen innan guiden öppnas
    out = {"needs_password": not has_pw, "supervisor": bool(homeassistant.SUPERVISOR_TOKEN),
           "needs_setup_code": not has_pw and _setup_code_needed(request),
           "ha_ok": homeassistant.configured(), "devices_chosen": _devices_chosen()}
    if role == "owner":
        out.update(ha_url=homeassistant.HA_URL or "", ha_from_env=homeassistant.env_address_managed(),
                   ha_invalid_env=homeassistant.invalid_env_address(),
                   can_save_config=_config_writable())
    return out


@app.post("/api/setup/password")
async def api_setup_password(request: Request):
    """Första lösenordet. Går bara när inget lösenord finns; loggar in direkt."""
    if webauth.owner_password():
        return JSONResponse({"detail": "Lösenordet är redan valt. Logga in."}, status_code=409)
    body = await request.json()
    if _setup_code_needed(request):
        import setup_code
        if not setup_code.verify(body.get("setup_code", ""),
                                 ew_settings.get("setup_code", "")):
            _ensure_setup_code()
            return JSONResponse(
                {"detail": "Fel engångskod. Den står i EnergyWizards serverlogg "
                           "(docker compose logs / tilläggets logg)."},
                status_code=403)
    pw = str(body.get("password", ""))
    if len(pw) < 8:
        return JSONResponse({"detail": "Välj minst 8 tecken."}, status_code=400)
    ew_settings.update(dashboard_password=pw, setup_code=None)  # engångskoden förbrukad
    return await AUTH.login(request)


@app.get("/api/setup/ha-suggest")
async def api_setup_ha_suggest(request: Request):
    """#1013: Home Assistant hittad i lokala nätet (Docker-drift), som förslag till adressfältet. Sparas aldrig här."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    if homeassistant.SUPERVISOR_TOKEN or homeassistant.env_address_managed():
        return {"ok": True, "found": None}
    import ha_locate
    import home_search

    def _look():
        try:
            mdns = home_search.probe_mdns(1.5)
            ips = [d.get("ip") for d in mdns.get("devices") or [] if d.get("kind") == "home_assistant"]
        except Exception:
            ips = []
        return ha_locate.find(ips)
    return {"ok": True, "found": await asyncio.to_thread(_look)}


@app.post("/api/setup/ha")
async def api_setup_ha(request: Request):
    """Testar och sparar adress + token till Home Assistant (bara ägaren)."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra anslutningen"}, status_code=403)
    if homeassistant.SUPERVISOR_TOKEN:
        return {"ok": True, "message": "Körs som Home Assistant-tillägg: anslutningen sköts av Home Assistant."}
    if homeassistant.env_address_managed():
        return JSONResponse({"detail": "Anslutningen styrs av HA_URL/HA_IP i .env och ändras där."}, status_code=409)
    body = await request.json()
    url, token = str(body.get("url", "")).strip(), str(body.get("token", "")).strip()
    if not url and body.get("keep_url"):          # #1021: bara ny token, samma adress som förut
        url = str(ew_settings.get("ha_url") or "").strip()
    if not token and body.get("keep_token"):      # #1021: HA bytte IP - ny adress, samma token.
        token = str(ew_settings.get("ha_token") or "").strip()   # test_connection nedan avgör; inget sparas om token inte tas emot där.
    if not url or not token:
        return JSONResponse({"detail": "Fyll i både adress och token."}, status_code=400)
    ok, msg = homeassistant.test_connection(url, token)
    if not ok:
        return JSONResponse({"detail": msg}, status_code=400)
    ew_settings.update(ha_url=homeassistant.normalize_ha_url(url), ha_token=token)
    homeassistant.reconfigure()
    _HA_AUTH_CACHE.clear()
    return {"ok": True, "message": msg}


_HA_AUTH_CACHE: dict = {}


@app.get("/api/ha-auth")
async def api_ha_auth():
    """#1021: tar Home Assistant emot token? Ett utgånget token ska synas i UI med en väg ut, inte bara i loggen.
    Som tillägg sköter Supervisor token, så då finns inget att visa."""
    import time
    from starlette.concurrency import run_in_threadpool
    if homeassistant.SUPERVISOR_TOKEN:
        return {"ok": True, "rejected": False, "managed": "supervisor"}
    hit = _HA_AUTH_CACHE.get("v")
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    checks = await run_in_threadpool(_precheck_ha_token_clock)
    out = {"ok": True, "rejected": checks.get("ha_token") is False,
           # #1021: konfigurerad adress som inte svarar alls (t.ex. HA bytte IP)
           # är inte samma sak som avvisad token - UI erbjuder att leta på nätet.
           "unreachable": bool(homeassistant.configured() and "ha_token" not in checks),
           "managed": "env" if (homeassistant.env_address_managed() or homeassistant._ENV_TOKEN) else "ui",
           "ha_ui": (homeassistant.HA_URL or "").rstrip("/") or None}
    _HA_AUTH_CACHE["v"] = (time.time(), out)
    return out


# ---------- Batteriets planering: stil och försäljning (valt i webben) ----------
def _ev_house_cfg():
    try:
        return house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        return {}


@app.get("/api/solar-order")
async def api_solar_order():
    """#430: ordningen för solöverskottet. #984: laster huset inte har märks
    present:false så webben gråar ut dem i stället för aktivt val som luras.
    available/visible_order (nattloop) listar bara lasterna huset har."""
    import solar_order
    cfg = _ev_house_cfg()
    present = house_config.equipment_present(cfg)
    loads = {"battery": present["battery"], "ev": present["ev"], "spa": present["spa"],
             "hotwater": present["hotwater"], "house": True}
    return {"order": solar_order.normalize(ew_settings.get("solar_order")),
            "default": solar_order.DEFAULT, "names": solar_order.NAMES, "present": loads,
            "available": solar_order.available_loads(cfg),
            "visible_order": solar_order.visible_order(ew_settings.get("solar_order"), cfg)}


@app.post("/api/solar-order")
async def api_solar_order_save(request: Request):
    import solar_order
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra ordningen"}, status_code=403)
    body = await request.json()
    raw = body.get("order")
    cfg = _ev_house_cfg()
    if not isinstance(raw, list):
        return JSONResponse({"detail": "Ordningen ska innehålla varje last huset har en gång"}, status_code=400)
    try:
        order = solar_order.merge_visible(ew_settings.get("solar_order"), raw, cfg)
    except ValueError as e:
        return JSONResponse({"detail": "Ordningen ska innehålla varje last huset har en gång"}, status_code=400)
    ew_settings.update(solar_order=None if order == solar_order.DEFAULT else order)
    return {"ok": True, "order": solar_order.visible_order(order, cfg),
            "message": "Sparat - gäller från nästa beslut"}


@app.get("/api/ev-rules")
async def api_ev_rules():
    """Per bil: bara sol / maxpris för laddning från nätet (#427, #429),
    avgångstid med källa (ägarens svar eller märkt gissning) och
    varningar med ett-trycksrättelse (planner-lärdom 4)."""
    import ev_rules
    st = ew_settings.load()
    cars = [c.get("id") for c in (_ev_house_cfg().get("evs") or []) if c.get("id")]
    return {c: {**r, **ev_rules.ready_state(r), "warnings": ev_rules.warnings(r)}
            for c, r in ev_rules.all_rules(cars, st).items()}


@app.post("/api/ev-rules")
async def api_ev_rules_save(request: Request):
    import ev_rules
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra laddreglerna"}, status_code=403)
    body = await request.json()
    car = str(body.get("car") or "")
    cars = [c.get("id") for c in (_ev_house_cfg().get("evs") or []) if c.get("id")]
    if car not in cars:
        return JSONResponse({"detail": "Okänd bil"}, status_code=400)
    # Deluppdatering: ett tryck (t.ex. golv-rättelsen eller svaret på
    # avgångsfrågan) skickar bara sitt fält och ska aldrig nollställa
    # bilens övriga regler. Fält som skickas tomma rensar som förut.
    existing = (ew_settings.get("ev_rules") or {}).get(car) or {}
    merged = {**existing, **{k: body.get(k) for k in
              ("grid", "max_price", "open_soc", "max_wait_h", "floor_soc", "solar_soc",
               "solar_start_kw", "solar_balance_w", "ready_by", "ready_asked") if k in body}}
    rule, err = ev_rules.validate(merged)
    if err:
        return JSONResponse({"detail": err}, status_code=400)
    rules = dict(ew_settings.get("ev_rules") or {})
    rules[car] = rule
    ew_settings.update(ev_rules=rules)
    return {"ok": True, **rule, **ev_rules.ready_state(rule),
            "warnings": ev_rules.warnings(rule)}


@app.get("/api/hw-ml")
async def api_hw_ml():
    """ML-styrt varmvatten (hw_ml.py): av / skugga / på."""
    return {"mode": ew_settings.get("hw_ml") or "av"}


@app.post("/api/hw-ml")
async def api_hw_ml_save(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra värmestyrningen"}, status_code=403)
    mode = (await request.json()).get("mode")
    if mode not in ("av", "skugga", "på"):
        return JSONResponse({"detail": "Okänt läge"}, status_code=400)
    ew_settings.update(hw_ml=mode)
    return {"ok": True, "mode": mode}


def _heat_feedback_status(st):
    """#780: läge + skydd (ramp/tillsatsvakt) + om rekommendationen ska visas.
    Rumsgivare = valda innegivare; pumprapportering läses ur husets config,
    så det fungerar redan i startguiden innan motorn loggat något."""
    import heat_defaults
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    return heat_defaults.status(st, len(homeassistant.indoor_sensors()),
                                heat_defaults.pump_reports_dm_or_forward(cfg))


@app.get("/api/heat-feedback")
async def api_heat_feedback():
    """Rumsåterkoppling för värmepumpen (gpm.py Prio 5b): av / skugga / på."""
    st = ew_settings.load()
    return {"mode": st.get("heat_feedback") or "av", "min_sp": st.get("heat_feedback_min_sp"), "max_sp": st.get("heat_feedback_max_sp"),
            "lead_min": st.get("heat_lead_minutes"), "lead_up_min": st.get("heat_lead_up_minutes"),
            **_heat_feedback_status(st)}


@app.post("/api/heat-feedback")
async def api_heat_feedback_save(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra värmestyrningen"}, status_code=403)
    body = await request.json()
    upd = {}
    if "recommended" in body:      # #780: ett klick - läge + beprövade standardvärden för osatta nycklar
        if body["recommended"] not in ("skugga", "på"):
            return JSONResponse({"detail": "Okänt läge"}, status_code=400)
        import heat_defaults
        upd.update(heat_defaults.recommended_update(
            ew_settings.load(), body["recommended"], _heat_feedback_status(ew_settings.load())["pump_reports"]))
    if "mode" in body:
        if body["mode"] not in ("av", "skugga", "på"):
            return JSONResponse({"detail": "Okänt läge"}, status_code=400)
        upd["heat_feedback"] = body["mode"]
    for k in ("min_sp", "max_sp"):                       # börvärdets intervall, 15-25 °C (tomt = standard)
        if k in body:
            v = body[k]
            if v in (None, ""):
                upd[f"heat_feedback_{k}"] = None
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                return JSONResponse({"detail": "Börvärdet ska vara ett tal"}, status_code=400)
            if not 15.0 <= v <= 25.0:
                return JSONResponse({"detail": "Börvärdet ska vara 15–25 °C"}, status_code=400)
            upd[f"heat_feedback_{k}"] = v
    for k, key in (("lead_min", "heat_lead_minutes"), ("lead_up_min", "heat_lead_up_minutes")):   # minuter före prisskiftet, 0–240 (tomt = av)
        if k in body:
            v = body[k]
            if v in (None, ""):
                upd[key] = None
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                return JSONResponse({"detail": "Ledtiden ska vara ett tal"}, status_code=400)
            if not 0.0 <= v <= 240.0:
                return JSONResponse({"detail": "Ledtiden ska vara 0–240 minuter"}, status_code=400)
            upd[key] = v
    lo, hi = upd.get("heat_feedback_min_sp", ew_settings.get("heat_feedback_min_sp")), upd.get("heat_feedback_max_sp", ew_settings.get("heat_feedback_max_sp"))
    if lo is not None and hi is not None and lo > hi:
        return JSONResponse({"detail": "Lägsta börvärdet kan inte vara högre än högsta"}, status_code=400)
    ew_settings.update(**upd)
    return {"ok": True, **upd}


@app.get("/api/battery-plan-settings")
async def api_battery_plan_settings():
    import battery_plan
    import battery_limits
    st = ew_settings.load()
    try:
        bs = house_config.battery_settings(house_config.load_house_config(HOUSE_CONFIG_FILE))
    except Exception:
        bs = {}
    limits = battery_limits.resolve(bs, st)
    # #927: motorn publicerar den effektiva urladdningsgränsen (drivrutinens
    # rapporterade min-SoC kan ligga över reserven); configvärdet är reservväg.
    _full_status = {}
    try:
        with ENGINE.connect() as c:
            _ov = _overrides(c, ("battery_floor_status", "battery_full_charge"))
            _floor = json.loads(_ov.get("battery_floor_status") or "null")
            _full_status = json.loads(_ov.get("battery_full_charge") or "{}") or {}
        if isinstance(_floor, dict):
            limits.update({k: _floor[k] for k in
                           ('user_reserve_soc', 'device_min_soc', 'device_min_soc_source',
                            'discharge_floor_soc', 'discharge_floor_source') if k in _floor})
            limits['reserve_soc'] = max(limits['user_reserve_soc'], limits['device_min_soc'] or 0)
    except Exception:
        pass
    # "Så räknar planen": samma antaganden som dygnsplanen, med källa per
    # värde (standard/inställt/inlärt/uppmätt) - smartbox/battery_plan_view.py.
    try:
        import battery_plan_view
        _cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        _plan = battery_plan_view.plan_view(_cfg, st)
    except Exception:
        _plan = {"has_battery": bs.get("control", "av") != "av"}
    return {"style": st.get("battery_plan_style") or bs.get("plan_style") or battery_plan.DEFAULT_STYLE,
            "plan": _plan,
            **{k: limits[k] for k in ('normal_max_soc', 'discharge_buffer_soc', 'reserve_soc', 'max_soc',
                                      'user_reserve_soc', 'device_min_soc', 'device_min_soc_source',
                                      'discharge_floor_soc', 'discharge_floor_source')},
            "allow_export": st.get("battery_allow_export", bs.get("allow_export", True)) is not False,
            "support_arbitrage": st.get("battery_support_arbitrage") is True,
            # Slitage öre/kWh genomströmning (#801): None = standard (cycle_cost per urladdad kWh)
            "wear_ore_per_kwh": st.get("battery_wear_ore_per_kwh", bs.get("wear_ore_per_kwh")),
            "wear_default_ore_per_kwh": round(float(bs.get("cycle_cost", 0.30)) * 100),
            "full_charge": {
                "interval_days": (st.get("battery_full_charge_interval_days")
                                  if st.get("battery_full_charge_interval_days") is not None
                                  else bs.get("full_charge_interval_days", 0)),
                "state": _full_status.get("state"),
                "text": _full_status.get("text") or "",
                "target_soc": _full_status.get("target_soc"),
                "last_full_at": _full_status.get("last_full_at"),
                "next_due_at": _full_status.get("next_due_at"),
                "next_attempt_at": _full_status.get("next_attempt_at")},
            "styles": list(battery_plan.PLAN_STYLES), "has_battery": bs.get("control", "av") != "av"}


@app.get("/api/battery-power-test")
async def api_battery_power_test():
    """Batteriets effekttest (smartbox/battery_power_test.py): senaste uppmätta effekt, förlopp och om det nattliga provet är på.
    Motorn skriver förloppet i överstyrningen battery_power_test_status; webben läser bara."""
    import json as _json
    import battery_power_test as bpt
    st = ew_settings.load()
    try:
        bs = house_config.battery_settings(house_config.load_house_config(HOUSE_CONFIG_FILE))
    except Exception:
        bs = {}
    with ENGINE.connect() as c:
        ov = _overrides(c, (bpt.OVERRIDE_STATUS, bpt.OVERRIDE_REQ))
    try:
        status = _json.loads(ov.get(bpt.OVERRIDE_STATUS) or "null")
    except ValueError:
        status = None
    req = ov.get(bpt.OVERRIDE_REQ)
    result = st.get(bpt.SETTING_RESULT) or {}
    return {"has_battery": bs.get("control", "av") != "av", "can_run": bs.get("control") == "styr",
            "enabled": bpt.enabled(st), "time": st.get(bpt.SETTING_TIME) or bpt.DEFAULT_TIME,
            "max_w": bpt.max_w_by(bs), "result": {k: result.get(k) for k in ("charge", "discharge")},
            "valid_w": {k: bpt.measured_w(result, k) for k in ("charge", "discharge")},
            "status": status, "requested": bool(req) and str(req).lower() != "false"}


@app.post("/api/battery-power-test/start")
async def api_battery_power_test_start(request: Request):
    """Begär provet nu (bara ägaren, med uttrycklig bekräftelse). Motorn startar det inom några sekunder."""
    import json as _json
    import battery_power_test as bpt
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan starta batteriprovet"}, status_code=403)
    body = await request.json()
    if body.get("confirm") is not True:
        return JSONResponse({"detail": "Bekräfta att provet får ladda och ladda ur batteriet"}, status_code=400)
    with ENGINE.begin() as c:
        cur = _overrides(c, (bpt.OVERRIDE_STATUS,))
        try:
            running = (_json.loads(cur.get(bpt.OVERRIDE_STATUS) or "null") or {}).get("state") == "running"
        except ValueError:
            running = False
        if running:
            return JSONResponse({"detail": "Ett prov pågår redan"}, status_code=409)
        c.execute(text("INSERT INTO overrides (device, mode) VALUES (:d, :m) ON CONFLICT (device) DO UPDATE SET mode = :m, updated_at = now()"),
                  {"d": bpt.OVERRIDE_REQ, "m": "true"})
        c.execute(text("DELETE FROM overrides WHERE device = :d"), {"d": bpt.OVERRIDE_STATUS})
    return {"ok": True, "message": "Provet startar inom några sekunder."}


@app.post("/api/battery-power-test/settings")
async def api_battery_power_test_settings(request: Request):
    import battery_power_test as bpt
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra batteriprovet"}, status_code=403)
    body = await request.json()
    upd = {}
    if "enabled" in body:
        if type(body["enabled"]) is not bool:
            return JSONResponse({"detail": "Ogiltigt värde"}, status_code=400)
        upd[bpt.SETTING_ENABLED] = body["enabled"]
    if "time" in body:
        try:
            hh, mm = str(body["time"]).split(":")
            assert 0 <= int(hh) <= 23 and 0 <= int(mm) <= 59
        except (ValueError, AssertionError):
            return JSONResponse({"detail": "Ogiltig tid, skriv HH:MM"}, status_code=400)
        upd[bpt.SETTING_TIME] = f"{int(hh):02d}:{int(mm):02d}"
    if upd:
        ew_settings.update(**upd)
    return {"ok": True}


@app.post("/api/battery-plan-settings")
async def api_battery_plan_settings_save(request: Request):
    import battery_plan
    import battery_limits
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra batteriets planering"}, status_code=403)
    body = await request.json()
    upd = {}
    if "style" in body:
        if body["style"] not in battery_plan.PLAN_STYLES:
            return JSONResponse({"detail": "Okänd stil"}, status_code=400)
        upd["battery_plan_style"] = body["style"]
    if "allow_export" in body:
        upd["battery_allow_export"] = bool(body["allow_export"])
    if "wear_ore_per_kwh" in body:
        v = body["wear_ore_per_kwh"]
        if v in (None, ""):
            upd["battery_wear_ore_per_kwh"] = None       # tomt = standardvärdet igen
        else:
            try:
                v = float(str(v).replace(",", "."))
            except (TypeError, ValueError):
                return JSONResponse({"detail": "Slitagekostnaden ska vara 0–500 öre/kWh"}, status_code=400)
            if isinstance(body["wear_ore_per_kwh"], bool) or not 0.0 <= v <= 500.0:
                return JSONResponse({"detail": "Slitagekostnaden ska vara 0–500 öre/kWh"}, status_code=400)
            upd["battery_wear_ore_per_kwh"] = v
    if "full_charge_interval_days" in body:
        v = body["full_charge_interval_days"]
        if isinstance(v, bool) or v not in (0, 14, 30, 90):
            return JSONResponse({"detail": "Full laddning ska vara av eller var 14:e, 30:e eller 90:e dag"}, status_code=400)
        upd["battery_full_charge_interval_days"] = int(v)
    if "support_arbitrage" in body:
        if type(body["support_arbitrage"]) is not bool:
            return JSONResponse({"detail": "Ogiltigt värde"}, status_code=400)
        upd["battery_support_arbitrage"] = body["support_arbitrage"]
    for field in ('normal_max_soc', 'discharge_buffer_soc'):
        if field in body:
            upd['battery_' + field] = body[field]
    try:
        bs = house_config.battery_settings(house_config.load_house_config(HOUSE_CONFIG_FILE))
        limits = battery_limits.resolve(bs, {**ew_settings.load(), **upd})
    except (ValueError, TypeError, OverflowError):
        return JSONResponse({"detail": "Ogiltiga batterigränser"}, status_code=400)
    if any(k in body for k in ('normal_max_soc', 'discharge_buffer_soc')):
        # Save a validated pair atomically, so concurrent edits cannot combine
        # a lower ceiling with an independently raised reserve margin.
        upd.update(battery_normal_max_soc=limits['normal_max_soc'],
                   battery_discharge_buffer_soc=limits['discharge_buffer_soc'])
    ew_settings.update(**upd)
    return {"ok": True, **upd, **{k: limits[k] for k in ('normal_max_soc', 'discharge_buffer_soc')}}


@app.get("/api/solar-forecast-settings")
async def solar_forecast_settings_get(request: Request):
    import asyncio
    import ha_solar_forecast as forecast
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra solprognosen"}, status_code=403)
    source, entities = forecast.configuration()
    def read():
        candidates = []
        try:
            response = homeassistant.requests.get(f"{homeassistant._BASE}/states", headers=homeassistant._HEADERS,
                                                 verify=homeassistant._VERIFY, timeout=10)
            response.raise_for_status()
            for state in response.json():
                attrs = state.get("attributes") or {}
                entity = state.get("entity_id", "")
                if entity.startswith("sensor.") and ("detailedForecast" in attrs or "detailedHourly" in attrs):
                    candidates.append({"entity": entity, "name": attrs.get("friendly_name") or entity})
        except Exception:
            pass
        return sorted(candidates, key=lambda item: item["entity"]), forecast.snapshot()
    candidates, snapshot = await asyncio.to_thread(read)
    return {"ok": True, "source": source, "entities": list(entities), "candidates": candidates,
            "status": snapshot["state"]}


@app.post("/api/solar-forecast-settings")
async def solar_forecast_settings_save(request: Request):
    import ha_solar_forecast as forecast
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra solprognosen"}, status_code=403)
    body = await request.json()
    try:
        entities = forecast.validate(body.get("source"), body.get("entities"))
    except ValueError as exc:
        messages = {"invalid_source": "Okänd källa för solprognosen",
                    "invalid_entities": "Välj högst sju giltiga sensorentiteter",
                    "missing_entities": "Välj minst en Solcast-prognossensor"}
        return JSONResponse({"detail": messages[str(exc)]}, status_code=400)
    ew_settings.update(solar_forecast_source=body["source"], solar_forecast_entities=entities)
    forecast.invalidate()
    return {"ok": True}


@app.get("/api/mqtt-settings")
async def mqtt_get(request: Request):
    """Inställningar -> Home Assistant via MQTT (smartbox/mqtt_bridge.py). Lösenordet skickas aldrig tillbaka."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    st = ew_settings.load()
    from urllib.parse import urlparse
    guess = urlparse(homeassistant._BASE).hostname or ""
    ha_broker = None
    if not st.get("mqtt_host"):
        # #1013: brokern som Home Assistant redan använder, som förslag (sparas aldrig av sig självt).
        import mqtt_suggest
        ha_broker = await asyncio.to_thread(
            lambda: mqtt_suggest.suggest(_ha_ws_result, ha_host=guess or None))
    return {"ok": True, "host": st.get("mqtt_host") or "", "port": st.get("mqtt_port") or 1883, "user": st.get("mqtt_user") or "",
            "has_password": bool(st.get("mqtt_password")), "status": st.get("mqtt_status"), "suggested_host": guess,
            "ha_broker": ha_broker}


@app.post("/api/mqtt-settings")
async def mqtt_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra MQTT"}, status_code=403)
    b = await request.json()
    if b.get("from_ha"):
        # #1013: ägaren tryckte "Använd" på Supervisorns broker; lösenordet hämtas här och lämnar aldrig servern.
        import mqtt_suggest
        found = await asyncio.to_thread(mqtt_suggest.resolve)
        if not found:
            return JSONResponse({"error": "Hittade ingen broker hos Home Assistant"}, status_code=404)
        ew_settings.update(mqtt_host=found["host"], mqtt_port=found["port"], mqtt_user=found["user"],
                           mqtt_password=found["password"], mqtt_status=None)
        return {"ok": True, "host": found["host"]}
    host = str(b.get("host") or "").strip()
    if host and not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,253}", host):
        return JSONResponse({"error": "Ogiltig adress"}, status_code=400)
    try:
        port = int(b.get("port") or 1883)
    except ValueError:
        return JSONResponse({"error": "Ogiltig port"}, status_code=400)
    upd = {"mqtt_host": host or None, "mqtt_port": port if host else None, "mqtt_user": (str(b.get("user") or "").strip() or None) if host else None,
           "mqtt_status": None}
    if not host:
        upd["mqtt_password"] = None
    elif b.get("password"):                        # tomt fält = behåll det sparade lösenordet
        upd["mqtt_password"] = str(b["password"])
    ew_settings.update(**upd)
    return {"ok": True}


@app.get("/api/shadow")
async def shadow_get():
    """Skuggläget (smartbox/shadow.py): på/av och vad EnergyWizard hade gjort de senaste dygnen."""
    import shadow
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text(local_sql("SELECT ts AT TIME ZONE __EW_TIMEZONE__, what, detail FROM shadow_actions "
                                  "ORDER BY ts DESC LIMIT 60"))).fetchall()
    except Exception:          # tabellen finns först när något loggats
        rows = []
    try:
        _house = house_config.load_house_config(HOUSE_CONFIG_FILE)
        scopes = shadow.scoped_controls(_house)
        # #1121: motsatsen till scoped_controls - pumpen kan vara skuggad
        # (obekräftad overifierad pump) fast huset styrs skarpt i övrigt.
        shadowed = shadow.shadowed_controls(_house)
    except Exception:
        scopes = None
        shadowed = None
    # Skarp-grinden (veckokoll punkt 4): motorns paustillstånd, läst
    # ur ew_settings — webben räknar aldrig om grinden själv, så
    # bannern visar samma sanning motorn styr efter. I skuggläge är
    # pausen meningslös och visas inte.
    import sharp_gate
    sharp_gate_state = sharp_gate.public_state(
        ew_settings.get("sharp_gate_state"), shadow.active())
    # Döda givare (punkt 3): motorns varningstillstånd, läst ur
    # ew_settings — webben räknar aldrig om givarna själv. Visas även
    # i skuggläge (till skillnad från skarp-grinden): en död givare
    # blockerar verifiering/skarp oavsett läge, och varningen rensas
    # av motorn när givaren svarar igen.
    try:
        import dead_sensors
        dead_sensors_state = dead_sensors.validate_public(
            ew_settings.get(dead_sensors.SETTING_KEY))
    except Exception:
        dead_sensors_state = None
    return {"ok": True, "active": shadow.active(), "forced_by_env": os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"),
            "no_equipment": any(m["id"] == "utrustning"
                                for m in (_onboarding_missing() or [])),
            "scoped_controls": scopes,
            "shadowed_controls": shadowed,
            "sharp_gate": sharp_gate_state,
            "dead_sensors": dead_sensors_state,
            "actions": [{"ts": str(r[0])[:16], "what": r[1], "detail": r[2]} for r in rows]}


@app.get("/api/shadow-report")
async def shadow_report_get():
    """Skugglägesrapporten (shadow_report.py): beslutet efter 14 dygn i skuggläge
    (simulering med intervall), sedan rapport efter 30 räknade dygn, uppdaterad
    vid 60. Siffrorna är Sparat-kortets (savings.total_benefit via cachen)."""
    import shadow
    import shadow_report
    benefit = None
    benefit_status = "error"
    daily = None
    per = shadow_report.ensure_period()
    try:
        import savings
        from datetime import datetime
        today = datetime.now(installation_timezone()).date().isoformat()
        with ENGINE.connect() as c:
            _all, benefit = savings.cached(c, today)
            if per["due_reached"]:
                daily = shadow_report.fetch_daily_kr(c, per["shadow_since_ts"])
        benefit_status = savings.benefit_status()
    except Exception:
        benefit = None
    st = shadow_report.state(benefit, daily_kr=daily)
    # pending = väntar på 30 dygn. Kall/felande benefit-cache är inte
    # datasamling (genomlysning 2026-12-16).
    days = (benefit or {}).get("days") if isinstance(benefit, dict) else None
    return {"ok": True, "active": shadow.active(),
            "forced_by_env": os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"),
            "pending": bool(days is not None and days < 30),
            "pending_reason": ("collecting" if days is not None and days < 30
                               else "computing" if benefit is None else None),
            "benefit_status": benefit_status, **st}


@app.post("/api/shadow-report/dismiss")
async def shadow_report_dismiss(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan klicka bort rapporten"}, status_code=403)
    import shadow_report
    return {"ok": True, **shadow_report.dismiss()}


@app.post("/api/shadow-report/extend")
async def shadow_report_extend(request: Request):
    """'Stanna i skuggläge 14 dygn till': utgångsdatumet flyttas fram och
    beslutskortet + notisen återkommer vid det nya datumet."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan förlänga skuggläget"}, status_code=403)
    import shadow_report
    return {"ok": True, **shadow_report.extend()}


@app.get("/api/auto-sharp")
async def auto_sharp_get():
    """Auto-skarpt om 7 dagar (auto_sharp.py, Emil 2026-12-27): kortets
    läge ur persisterat tillstånd. Nedräkningen tickas av motorn;
    här visas den bara, så sidladdningen aldrig samlar fakta."""
    import auto_sharp
    import shadow
    return {"ok": True, "active": shadow.active(),
            **auto_sharp.public_state()}


@app.post("/api/auto-sharp/opt-out")
async def auto_sharp_opt_out(request: Request):
    """'Stanna i skuggläge': permanent opt-out, nedräkningen startar
    aldrig om automatiskt."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan stanna i skuggläge"}, status_code=403)
    import auto_sharp
    return {"ok": True, **auto_sharp.opt_out("webdashboard")}


@app.post("/api/auto-sharp/activate-now")
async def auto_sharp_activate_now(request: Request):
    """'Slå på skarpt nu' i nedräkningskortet: samma grind som
    godkänn-kortets aktiv-knapp (bakgrundsverifiering grön +
    provskrivning grön, annars stannar skuggläget med orsaken synlig)."""
    role, user = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan starta skarp styrning"}, status_code=403)
    import auto_sharp
    activation = _auto_activate_after_approve(user)
    if activation.get("state") in ("sharp", "already_sharp"):
        auto_sharp.mark_manual_activation()
    return {"ok": True, "activation": activation,
            **auto_sharp.public_state()}


def _verification_state():
    """#953: de 14 posterna för det här huset + om kvittot fortfarande gäller."""
    import verification
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        labels = [s.get("label") for s in homeassistant.indoor_sensors()]
    except Exception:
        labels = []
    try:
        import grid_rewards
        gr = grid_rewards.load_with_fallback(house_config.grid_rewards_config(cfg))
    except Exception:
        gr = None
    try:
        with ENGINE.connect() as c:
            db = _settings_row(c, ("peak_shaving_enabled",
                                   "power_limit_kw_hog",
                                   "power_limit_kw_bas"))
    except Exception:
        db = None
    items = verification.build_items(cfg, ew_settings.load(), indoor_labels=labels,
                                     grid_rewards=gr, facts=verification.collect_facts(cfg),
                                     db_settings=db)
    saved = ew_settings.get("sharp_verification")
    return items, saved, verification.receipt_valid(saved, items)


# --- Topp 3 punkt 3: provskrivning inbyggd i skarpt-trycket ---
# Skarpt-trycket startar systemtestet (provskrivning med återläsning och
# återställning i motorn) och skarp styrning slås på först när domen är
# grön. Under provet ligger det väntande godkännandet i ew_settings, så
# det överlever omladdning/omstart; en bevakningstråd + varje läsning av
# verifieringen stämmer av domen. Misslyckas provet blir skuggläget kvar
# och felet visas rakt ut — aldrig fake-success.
_PROBE_PENDING = "sharp_probe_pending"
_PROBE_RESULT = "sharp_probe_result"
_PROBE_MAX_S = 1800


def _system_test_snapshot():
    """(status, begärt?) ur överstyrningarna — samma läsning som
    /api/system_test, delad med skarpt-provets avstämning."""
    import system_test
    try:
        with ENGINE.connect() as c:
            ov = _overrides(c, (system_test.OVERRIDE_STATUS,
                                system_test.OVERRIDE_REQ))
    except Exception:
        return None, False
    try:
        status = json.loads(ov.get(system_test.OVERRIDE_STATUS) or "null")
    except ValueError:
        status = None
    if isinstance(status, dict) and status.get("state") == "running":
        try:
            from datetime import datetime as _dt
            age = (_dt.now() - _dt.fromisoformat(
                str(status.get("started")))).total_seconds()
            if age > _PROBE_MAX_S:
                status = {**status, "state": "failed", "stale": True,
                          "summary": "Testet avbröts (systemet startades "
                                     "om under testet). Kör det igen."}
        except Exception:
            pass
    req = ov.get(system_test.OVERRIDE_REQ)
    return status, bool(req) and str(req).lower() != "false"


def _request_system_test(picked):
    """Begär systemtestet av motorn. (ok, feltext, http-status)."""
    import system_test
    status, requested = _system_test_snapshot()
    if requested or (isinstance(status, dict)
                     and status.get("state") == "running"):
        return False, "Ett test pågår redan", 409
    try:
        with ENGINE.begin() as c:
            c.execute(text(
                "INSERT INTO overrides (device, mode) VALUES (:d, :m) "
                "ON CONFLICT (device) DO UPDATE SET mode = :m, "
                "updated_at = now()"),
                {"d": system_test.OVERRIDE_REQ,
                 "m": json.dumps({"tests": picked})})
            c.execute(text("DELETE FROM overrides WHERE device = :d"),
                      {"d": system_test.OVERRIDE_STATUS})
    except Exception:
        return False, "Kunde inte starta provskrivningen", 500
    return True, "", 200


def _finish_sharp_activation(items, user, probe=None):
    """Kvittot sparas och skuggläget slås av — först när allt är grönt."""
    import verification
    rec = verification.receipt(items, user, int(time.time()))
    if probe is not None:
        rec["probe"] = {k: probe.get(k) for k in
                        ("state", "passed", "skipped", "read_fails",
                         "no_probe", "summary")}
    ew_settings.update(sharp_verification=rec, shadow_mode=None,
                       sharp_verification_draft=None,
                       **{_PROBE_PENDING: None})
    # Skarpt på = molnstyrning på direkt (Emil 2026-12-27), inte
    # först vid nästa omstart. Uttrycklig avstängning respekteras.
    try:
        import planner_auto
        planner_auto.ensure_on_sharp()
    except Exception:
        pass
    try:
        import funnel
        funnel.record_step("verification_approved")
        funnel.record_step("sharp")
    except Exception:
        pass

    def _report_live():
        try:
            import telemetry
            telemetry.send_driver_snapshot(
                house_config.load_house_config(HOUSE_CONFIG_FILE))
        except Exception:
            pass
    threading.Thread(target=_report_live, daemon=True).start()
    return rec


def _reconcile_sharp_probe(items=None):
    """Stäm av ett väntande skarpt-prov mot systemtestets dom.

    Returnerar provläget för UI:t eller None. Grön dom + oförändrad
    utrustning slår på skarp styrning; allt annat lämnar skuggläget på
    och sparar felet så det syns tills nästa försök.
    """
    import verification
    pending = ew_settings.get(_PROBE_PENDING)
    if not isinstance(pending, dict) or not pending.get("fingerprint"):
        result = ew_settings.get(_PROBE_RESULT)
        return result if isinstance(result, dict) else None
    if items is None:
        items, _saved, _valid = _verification_state()
    status, requested = _system_test_snapshot()
    started = pending.get("ts") or 0
    if status is None and not requested:
        if time.time() - started > _PROBE_MAX_S:
            verdict = {"state": "failed", "ready": False, "passed": [],
                       "failed": [], "skipped": [], "read_fails": [],
                       "error": "Provskrivningen kom aldrig igång. "
                                + ("Skuggläget är kvar på — tryck skarpt "
                                   "igen."
                                   if pending.get("was_shadow", True) else
                                   "Verifieringen sparades inte — "
                                   "tryck igen.")}
        else:
            return {"state": "running", "ready": False,
                    "tests": pending.get("tests") or []}
    else:
        verdict = verification.probe_verdict(
            status or {"state": "running"}, pending.get("tests") or [],
            was_shadow=bool(pending.get("was_shadow", True)))
    if verdict["state"] == "running":
        return {**verdict, "tests": pending.get("tests") or []}
    if verdict["ready"] and \
            verification.fingerprint(items) != pending["fingerprint"]:
        verdict = {**verdict, "state": "failed", "ready": False,
                   "error": "Utrustningen ändrades under provskrivningen, "
                            + ("så skarp styrning startades inte. "
                               if pending.get("was_shadow", True) else
                               "så verifieringen sparades inte. ")
                            + "Granska verifieringen och tryck igen."}
    if verdict["ready"]:
        err = verification.validate_answers(items, pending.get("answers"))
        if err:
            verdict = {**verdict, "state": "failed", "ready": False,
                       "error": err}
    if verdict["ready"]:
        rec = _finish_sharp_activation(items, pending.get("user"), verdict)
        result = {**verdict, "ts": int(time.time()), "receipt": rec}
    else:
        result = {**verdict, "ts": int(time.time())}
        ew_settings.update(**{_PROBE_PENDING: None})
    ew_settings.update(**{_PROBE_RESULT: result})
    return result


def _watch_sharp_probe():
    """Bevaka provet i bakgrunden så skarpt slås på (eller felet sparas)
    även om användaren stänger fliken under de minuter provet tar."""
    for _ in range(_PROBE_MAX_S // 5 + 12):
        time.sleep(5)
        try:
            if not isinstance(ew_settings.get(_PROBE_PENDING), dict):
                return
            result = _reconcile_sharp_probe()
            if result and result.get("state") != "running":
                return
        except Exception:
            continue


def _comfort_payload(cfg):
    """#980: komfortgränserna som gäller nu, till Ändra gränser i kortet.
    Innetemperaturen ur system_settings (samma band motorn styr mot),
    varmvatten/biltid ur sparade comfort_limits; bilar med schema-nivå så
    klockslaget kan skrivas till laddschemat utan att nivån tappas."""
    saved = ew_settings.get("comfort_limits") or {}
    lo = hi = None
    try:
        with ENGINE.connect() as c:
            band = c.execute(text(
                "SELECT indoor_min, indoor_max, temp_cheap FROM system_settings WHERE id = 1")).fetchone()
        lo, hi = _comfort_band({"indoor_min": band[0], "indoor_max": band[1],
                                "temp_cheap": band[2]} if band else {})
    except Exception:
        lo, hi = saved.get("indoor_min", 19.0), saved.get("indoor_max", 22.5)
    cars = []
    sched = {}
    try:
        with ENGINE.connect() as c:
            for s in c.execute(text(
                    "SELECT car_id, day_of_week, target_time, target_soc, enabled "
                    "FROM ev_charging_schedule ORDER BY car_id, day_of_week")).mappings():
                # Punkt 11: hela befintliga schemat följer med (dagar/SOC/
                # på-av per rad), så verifieringen kan visa faktiska
                # värden och bara ändra klockslaget - aldrig skriva över
                # alla veckodagar eller SOC.
                rows = sched.setdefault(s["car_id"], {})
                key = (s["target_time"].strftime("%H:%M") if s["target_time"] else None,
                       int(s["target_soc"]) if s["target_soc"] is not None else None,
                       bool(s["enabled"]))
                rows.setdefault(key, []).append(int(s["day_of_week"]))
    except Exception:
        sched = {}
    for ev in (cfg.get("evs") or []):
        if isinstance(ev, dict) and ev.get("id"):
            schedule = [{"days": sorted(days), "time": t, "soc": soc, "enabled": en}
                        for (t, soc, en), days in (sched.get(ev["id"]) or {}).items()]
            first_on = next((s for s in schedule if s["enabled"]), None)
            cars.append({"id": ev["id"], "name": ev.get("name") or ev["id"],
                         "ready_time": first_on["time"] if first_on else None,
                         "soc": first_on["soc"] if first_on else None,
                         "schedule": schedule})
    present = house_config.equipment_present(cfg)
    return {"indoor_min": lo, "indoor_max": hi,
            "hot_water_min": saved.get("hot_water_min", 40.0),
            "car_ready_time": saved.get("car_ready_time") or (cars[0]["ready_time"] if cars else None),
            "cars": cars, "has_hotwater": present["hotwater"], "has_car": present["ev"]}


@app.get("/api/verification")
def verification_get(request: Request):
    """Verifiering A (#953): poster, läge och sparat kvitto. Säkringsskyddet
    är alltid på — det ingår som egen post och väntar aldrig på verifieringen."""
    import shadow
    import verification
    items, saved, valid = _verification_state()
    # Oförändrade kort från ett gammalt kvitto förifylls: bara det som
    # ändrats (t.ex. spabad påslaget efter kvittot) ska bekräftas igen.
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    # #980: delbekräftelser + oförändrade kort ur kvittot förifylls; bara det
    # som ändrats sedan sist behöver bekräftas på nytt.
    try:
        import funnel
        funnel.record_step("verification_opened")   # funnel: var fastnar installationerna?
    except Exception:
        pass
    draft = verification.draft_answers(ew_settings.get("sharp_verification_draft"), items)
    unchanged = verification.unchanged_answers(saved, items) if not valid else []
    # Topp 3 punkt 3: bakgrundsverifieringen räknas vid varje läsning
    # (skarpt-knappen pollar den var 30:e sekund under skuggläge) och ett
    # väntande skarpt-prov stäms av — bara ägarens läsning får slå på
    # skarp styrning, andra roller ser bara läget.
    role, _user = AUTH.session(request)
    probe = None
    if role == "owner":
        try:
            probe = _reconcile_sharp_probe(items)
            if probe and probe.get("state") == "passed":
                items, saved, valid = _verification_state()
        except Exception:
            probe = None
    if probe is None:
        _saved_probe = ew_settings.get(_PROBE_RESULT)
        probe = _saved_probe if isinstance(_saved_probe, dict) else None
    background = verification.background_status(
        items, confirmed=set(draft) | set(unchanged))
    choice = ew_settings.get("fuse_choice") or {}
    fuse_a = (choice.get("a") if isinstance(choice, dict) else None) or \
        (cfg.get("fuse") or {}).get("main_fuse_a")
    return {"ok": True, "items": items, "active": shadow.active(),
            "no_equipment": any(i["id"] == "utrustning" for i in items),
            "onboarding_missing": _onboarding_missing(),
            "draft_answers": sorted(set(draft) | set(unchanged)),
            "comfort": _comfort_payload(cfg),
            # Entitetshälsa A: säkringsväljaren i kortet förifylls med det som
            # gäller; chosen=False = standardvärde ingen valt (blockerande).
            "fuse": {"a": fuse_a, "sizes": list(verification.FUSE_SIZES_A),
                     "chosen": bool(cfg.get("_fuse_in_file")) or bool(choice)},
            "background": background,
            "probe": probe,
            "probe_tests": [t for t in _system_test_tests() if t["eligible"]],
            "forced_by_env": os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"),
            "verified": valid, "receipt": saved if isinstance(saved, dict) else None,
            # Skarp styrning kör men kvittot gäller inte längre (konfigen
            # ändrad efter verifieringen): säg det rakt ut i stället för
            # verified:false + active:false utan förklaring (odlan 2026-12-16).
            "needs_reverification": bool(not valid and not shadow.active()
                                         and not any(i["id"] == "utrustning"
                                                     for i in items)),
            "fuse_guard_always_on": True}


@app.post("/api/verification/comfort")
async def verification_comfort(request: Request):
    """#980: Ändra gränser i komfortkortet sparar server-side (ew_settings
    comfort_limits), även utan registrerad värmepump/bil. Innetemperaturen
    skrivs dessutom till motorns band av webben via settings-action och
    biltiden till laddschemat via api/schedule."""
    role, _user = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra komfortgränserna"}, status_code=403)
    import verification
    try:
        limits = verification.clean_comfort_limits(await request.json() or {})
    except ValueError:
        return JSONResponse({"error": "Ogiltiga komfortgränser"}, status_code=400)
    merged = {**(ew_settings.get("comfort_limits") or {}), **limits}
    ew_settings.update(comfort_limits=merged)
    return {"ok": True, "comfort_limits": merged}


@app.post("/api/verification/fuse")
async def verification_fuse(request: Request):
    """Entitetshälsa A: huvudsäkringens storlek vald i verifieringskortet
    sparas server-side (ew_settings fuse_choice) så standardvärdet slutar
    blockera. Själva motorns gräns skrivs av webben via settings-action
    fuse_size_a först — samma mönster som komfortgränserna (#980)."""
    role, user = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan välja huvudsäkring"}, status_code=403)
    import verification
    try:
        amps = verification.clean_fuse_choice(await request.json() or {})
    except ValueError:
        return JSONResponse({"error": "Ogiltig säkringsstorlek"}, status_code=400)
    ew_settings.update(fuse_choice={"a": amps, "user": user, "ts": int(time.time())})
    return {"ok": True, "fuse": {"a": amps, "chosen": True}}


@app.post("/api/verification/sanity")
async def verification_sanity(request: Request):
    """Planner-lärdom 1+5: ägarens svar på en sanity-fråga i
    verifieringen. Frågan räknas om på servern ur aktuell config och
    inställningar — klienten skickar bara fråge-id och vald åtgärd,
    aldrig värden. Bekräfta sparar fingeravtrycket så frågan tystnar
    för exakt den givaren/entiteten/inställningen; rätta utför bara
    den åtgärd ägaren tryckte på. Ingenting ändras tyst."""
    role, _user = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan svara på frågan"},
                            status_code=403)
    body = await request.json() or {}
    item_id, action = str(body.get("id") or ""), str(body.get("action") or "")
    items, _saved, _valid = _verification_state()
    item = next((i for i in items if i["id"] == item_id
                 and i.get("sanity_code")), None)
    if item is None:
        return JSONResponse(
            {"error": "Frågan gäller inte längre. Ladda om verifieringen."},
            status_code=409)
    allowed = {a["id"] for a in item.get("fix_actions") or []}
    if action != "confirm" and action not in allowed:
        return JSONResponse({"error": "Okänd åtgärd"}, status_code=400)
    import planner_sanity
    if action == "confirm":
        confirmed = list(ew_settings.get(planner_sanity.CONFIRMED_KEY) or [])
        if item["sanity_fingerprint"] not in confirmed:
            ew_settings.update(**{planner_sanity.CONFIRMED_KEY:
                                  (confirmed + [item["sanity_fingerprint"]])[-50:]})
        return {"ok": True, "message": "Bekräftat. Frågan kommer inte tillbaka för det här valet."}
    try:
        if action == "peak_on":
            with ENGINE.begin() as c:
                c.execute(text("UPDATE system_settings "
                               "SET peak_shaving_enabled = TRUE WHERE id = 1"))
            message = "Effektvakten är påslagen."
        elif action == "high_off":
            ew_settings.update(power_high_enabled=False)
            message = "Höglastfönstret är avstängt."
        elif action == "spa_bath_mode":
            ew_settings.update(spa_bath_mode="bath")
            message = "Tiderna är nu badtider. Badet värms inför dem."
        elif action == "spa_clear_windows":
            ew_settings.update(spa_bath_mode="bath", spa_bath_windows=None)
            message = "Badtiderna är borttagna. Badet hålls varmt som förut."
        elif action == "cap_off":
            cap = dict(ew_settings.get("capacity_tariff") or {})
            cap.pop("target_kw", None)
            cap.pop("kw_limit", None)
            if cap:
                ew_settings.update(capacity_tariff=cap)
            with ENGINE.begin() as c:
                cols = {r[0] for r in c.execute(text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'system_settings'")).fetchall()}
                for col in ("power_limit_kw_hog", "power_limit_kw_bas"):
                    if col in cols:
                        c.execute(text(f"UPDATE system_settings SET {col} = 0 "
                                       "WHERE id = 1"))
            message = "Effekttaket är borttaget. Effektavgiften förblir av."
        elif action == "replace_indoor_from_scan":
            entities = await asyncio.to_thread(discovery.read_all_entities)
            sensors = dict(ew_settings.get("sensors") or {})
            indoor = [s for s in (sensors.get("indoor") or [])
                      if isinstance(s, dict)]
            # Byt bara den sort frågan gällde (kallrum/rökdetektor/
            # misstänkt rum) — övriga valda givare rörs inte.
            predicate = {
                "indoor_smoke_detector": planner_sanity.is_smoke_detector,
                "indoor_suspect_room": planner_sanity.is_suspect_room_sensor,
            }.get(item.get("sanity_code"),
                  planner_sanity.is_cold_room_sensor)
            cold = [s for s in indoor if predicate(
                s.get("entity"), s.get("label"))]
            candidate = planner_sanity.indoor_candidate(
                entities, exclude={s.get("entity") for s in indoor})
            if candidate is None:
                return JSONResponse(
                    {"error": "Ingen givare i ett vistelserum hittades i skanningen. Välj givare under Inställningar, Givare."},
                    status_code=409)
            kept = [s for s in indoor if s not in cold]
            key = (cold[0].get("key") if cold else None) or "in_1"
            kept.append({"key": key, "entity": candidate["entity"],
                         "label": candidate["name"]})
            ew_settings.update(sensors={**sensors, "indoor": kept})
            message = "Innegivaren är bytt till {namn} ({varde} °C).".replace(
                "{namn}", candidate["name"]).replace(
                "{varde}", str(candidate["value"]).replace(".", ","))
        elif action == "replace_car_soc_from_scan":
            identity = json.loads(item.get("identity") or "{}")
            car_id = identity.get("car")
            if not _config_writable():
                return JSONResponse(
                    {"error": "Den här installationen sparar inte från webben. Välj laddnivå under Inställningar, Bilar."},
                    status_code=409)
            cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
            car = next((c for c in (cfg.get("evs") or [])
                        if isinstance(c, dict) and c.get("id") == car_id), None)
            current = (car.get("entities") or {}).get("soc") if car else None
            entities = await asyncio.to_thread(discovery.read_all_entities)
            candidate = planner_sanity.soc_candidate(
                discovery.soc_options(entities, current), current=current)
            if candidate is None:
                return JSONResponse(
                    {"error": "Ingen riktig laddnivåentitet hittades i skanningen. Välj laddnivå under Inställningar, Bilar."},
                    status_code=409)
            with open(HOUSE_CONFIG_FILE, encoding="utf-8") as f:
                original = f.read()
            updated = house_config.replace_car_soc(
                original, car_id, candidate["entity"])
            import tempfile
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml",
                                             encoding="utf-8") as tmp:
                tmp.write(updated)
                tmp.flush()
                house_config.build_car_drivers(
                    house_config.load_house_config(tmp.name))
            with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
                f.write(updated)
            message = "Laddnivån hämtas nu från {entitet} ({varde} %).".replace(
                "{entitet}", candidate["entity"]).replace(
                "{varde}", f"{candidate['state']:g}")
        elif action == "remove_wrong_car":
            # Telefon/dator/SmartShunt vald som bil (veckokoll punkt
            # 5): ta bort bilen, men laddboxen flyttas till egna
            # laddboxar så laddstyrningen inte försvinner med den.
            identity = json.loads(item.get("identity") or "{}")
            car_id = identity.get("car")

            def _remove(cfg):
                evs = [c for c in (cfg.get("evs") or [])
                       if isinstance(c, dict)]
                car = next((c for c in evs if c.get("id") == car_id), None)
                if car is None or not planner_sanity.car_wrong_thing(car):
                    raise ValueError(
                        "Bilen gäller inte längre. Ladda om verifieringen.")
                charger = car.get("charger")
                cfg["evs"] = [c for c in evs if c is not car]
                if isinstance(charger, dict) and charger.get("id"):
                    chargers = [c for c in (cfg.get("chargers") or [])
                                if isinstance(c, dict)]
                    if not any(c.get("id") == charger["id"]
                               for c in chargers):
                        chargers.append(charger)
                    cfg["chargers"] = chargers
                return {"ok": True,
                        "message": "Borttagen som bil. Laddboxen finns kvar i installationen."}
            result = _manual_car_save(request, _remove)
            if not (isinstance(result, dict) and result.get("ok")):
                return result
            message = result["message"]
        elif action in ("replace_meter_from_scan",
                        "replace_solar_from_scan"):
            # Prissensor som mätare / prognos som sol: byt till den
            # riktiga givaren ur en färsk skanning på servern.
            found = await asyncio.to_thread(discovery.discover_house)
            if action == "replace_meter_from_scan":
                pm = (found or {}).get("power_meter") or {}
                entities_found = pm.get("entities") or {}
                main_entity = entities_found.get("power_w") \
                    or entities_found.get("import_w")
                if not entities_found or not main_entity \
                        or planner_sanity.meter_wrong_thing(
                            {"power_meter": pm}):
                    return JSONResponse(
                        {"error": "Ingen riktig elmätare hittades i skanningen. Välj elmätaren (Pulse/P1) under Inställningar, Elmätare."},
                        status_code=409)

                def _swap_meter(cfg):
                    cfg["power_meter"] = {
                        "driver": pm.get("driver") or "power_w",
                        "entities": dict(entities_found)}
                    return {"ok": True,
                            "message": "Elmätaren är bytt. Motorn läser in den inom en minut."}
                result = _manual_car_save(request, _swap_meter)
            else:
                solar_found = (found or {}).get("solar") or {}
                entity = solar_found.get("pv_power_entity")
                if not entity or "," in str(entity) \
                        or planner_sanity.solar_forecast_entity(
                            {"solar": {"enabled": True, "entities":
                                       {"pv_power_w": entity}}}):
                    return JSONResponse(
                        {"error": "Ingen riktig solmätare hittades i skanningen. Välj växelriktarens effektgivare under Inställningar, Solceller."},
                        status_code=409)

                def _swap_solar(cfg):
                    solar = cfg.get("solar") \
                        if isinstance(cfg.get("solar"), dict) else None
                    if not solar or not solar.get("enabled"):
                        raise ValueError(
                            "Solcellerna finns inte längre i installationen.")
                    entities_cfg = dict(solar.get("entities") or {})
                    key = "pv_power_w" if "pv_power_w" in entities_cfg \
                        else "power_w"
                    entities_cfg[key] = entity
                    solar["entities"] = entities_cfg
                    return {"ok": True,
                            "message": "Solmätaren är bytt. Motorn läser in den inom en minut."}
                result = _manual_car_save(request, _swap_solar)
            if not (isinstance(result, dict) and result.get("ok")):
                return result
            message = result["message"]
        else:  # pragma: no cover - allowed-kollen ovan täcker
            return JSONResponse({"error": "Okänd åtgärd"}, status_code=400)
    except Exception:
        return JSONResponse(
            {"error": "Det gick inte att spara. Ingenting har ändrats — försök igen."},
            status_code=409)
    return {"ok": True, "message": message}


@app.post("/api/verification/draft")
async def verification_draft(request: Request):
    """Spara delbekräftelser server-side så de överlever omladdning/omstart och
    att man går ut och in i verifieringen igen (Emil 2026-12-16)."""
    role, user = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan bekräfta verifieringen"}, status_code=403)
    import verification
    body = await request.json() or {}
    items, _saved, _valid = _verification_state()
    # Per kort server-side: en gammal flik som sparar sin kortare lista får
    # aldrig radera bekräftelser som redan sparats för oförändrade kort.
    kept = verification.draft_answers(ew_settings.get("sharp_verification_draft"), items)
    answers = list(dict.fromkeys(kept + [a for a in (body.get("answers") or []) if isinstance(a, str)]))
    draft = verification.make_draft(items, answers, user, int(time.time()))
    ew_settings.update(sharp_verification_draft=draft)
    return {"ok": True, "draft_answers": draft["answers"]}


def _start_sharp_activation(items, answers, user):
    """Samma skarpt-väg för verifieringstrycket och godkänn-kortets
    aktiv-standard (Emil 2026-12-27): provskrivning (skriv, läs
    tillbaka, återställ) först, skarp styrning först vid grön dom.
    Ingen ny skrivväg. Returnerar (http-status, payload)."""
    import shadow
    import verification
    was_shadow = shadow.active()
    if not verification.probe_needed(was_shadow, ew_settings.load()):
        rec = _finish_sharp_activation(items, user)
        return 200, {"ok": True, "receipt": rec}
    picked = [t["id"] for t in _system_test_tests() if t["eligible"]]
    if not picked:
        # Ingen provskrivning finns för den här utrustningen: säg det i
        # kvittot i stället för att låtsas att ett prov körts.
        probe = verification.probe_verdict({"state": "done", "steps": []}, [])
        rec = _finish_sharp_activation(items, user, probe)
        return 200, {"ok": True, "receipt": rec, "probe": probe}
    if isinstance(ew_settings.get(_PROBE_PENDING), dict):
        return 409, {"ok": False,
                     "error": "Provskrivningen pågår redan. "
                              + ("Skuggläget är kvar tills den är klar."
                                 if was_shadow else
                                 "Verifieringen sparas när den är klar.")}
    pending = {"user": user, "ts": int(time.time()),
               "fingerprint": verification.fingerprint(items),
               "answers": list(answers or []),
               "was_shadow": was_shadow,
               "tests": picked}
    # Begär provet först: ett gammalt systemtest-resultat får aldrig
    # räknas som domen för det här skarpt-trycket.
    ok, error, code = _request_system_test(picked)
    if not ok:
        return code, {"ok": False,
                      "error": error + (". Skarp styrning startades inte och "
                                        "skuggläget är kvar på." if was_shadow
                                        else ". Verifieringen sparades inte.")}
    ew_settings.update(**{_PROBE_PENDING: pending, _PROBE_RESULT: None})
    threading.Thread(target=_watch_sharp_probe, daemon=True).start()
    return 202, {"ok": True, "probing": True,
                 "message": "Provskrivning pågår: EnergyWizard provar "
                            "styrningen, läser tillbaka och sätter tillbaka "
                            "allt. " + ("Skarp styrning slås på först när provet "
                                        "är grönt." if was_shadow else
                                        "Verifieringen sparas först när provet "
                                        "är grönt.")}


def _auto_activate_after_approve(user):
    """Aktiv standard vid godkänn (Emil 2026-12-27): ägarens tryck på
    aktiv-knappen är bekräftelsen av det som visades, men skarp
    styrning slås på automatiskt först när bakgrundsverifieringen är
    grön (inget blockerar, ingen varning väntar på ägarens ögon) och
    provskrivningen är grön — exakt samma grind som skarpt-trycket.
    Annars stannar huset i skuggläge och orsaken sägs rakt ut.
    Overifierade enheter (pump_shadow m.fl.) förblir skuggade per
    enhet även när huset blir skarpt; det namnges i svaret."""
    import shadow
    import verification
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        shadowed = shadow.shadowed_controls(cfg)
    except Exception:
        shadowed = []
    base = {"shadowed_controls": shadowed}
    if os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"):
        return {**base, "state": "blocked", "ready": False,
                "error": "Skuggläget är påslaget med SHADOW_MODE i miljön "
                         "och kan inte stängas av härifrån"}
    try:
        items, saved, valid = _verification_state()
        if valid and not shadow.active():
            return {**base, "state": "already_sharp", "ready": True}
        confirmed = set(verification.draft_answers(
            ew_settings.get("sharp_verification_draft"), items))
        confirmed |= set(verification.unchanged_answers(saved, items))
        bg = verification.background_status(items, confirmed=confirmed)
        if not bg["ready"]:
            return {**base, "state": bg["state"], "ready": False,
                    "blocked": [r["title"] for r in bg["blocked"]],
                    "attention": [r["title"] for r in bg["attention"]]}
        answers = [i["id"] for i in items]
        err = verification.validate_answers(items, answers)
        if err:
            return {**base, "state": "blocked", "ready": False, "error": err}
        code, payload = _start_sharp_activation(items, answers, user)
    except Exception:
        return {**base, "state": "failed", "ready": False,
                "error": "Aktiv styrning kunde inte startas just nu."}
    if payload.get("probing"):
        return {**base, "state": "probing", "ready": False,
                "message": payload.get("message")}
    if payload.get("ok"):
        return {**base, "state": "sharp", "ready": True,
                "probe": payload.get("probe")}
    return {**base, "state": "failed", "ready": False,
            "error": payload.get("error") or
                     "Aktiv styrning kunde inte startas just nu."}


@app.post("/api/verification/activate")
async def verification_activate(request: Request):
    """Starta skarp styrning (topp 3 punkt 3): bakgrundsverifieringen är
    grön och användaren trycker skarpt en gång — då körs provskrivningen
    (systemtestet: skriv, läs tillbaka, återställ) först, och skarp
    styrning slås på först när provet är grönt. Misslyckas provet blir
    skuggläget kvar och felet visas. Redan skarp styrning som
    omverifieras störs inte av ett prov — men skarpt UTAN kvitto
    (skuggläget slogs aldrig på) provskrivs som skuggläge, annars
    kunde "verifierat" stå på ett hus som aldrig skickat ett kommando
    (9 av 10 skarpa hus utan lyckat kommando 2026-12-25). Kvittot
    sparas innan skuggläget slås av."""
    role, user = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan starta skarp styrning"}, status_code=403)
    if os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"):
        return JSONResponse({"error": "Skuggläget är påslaget med SHADOW_MODE i miljön "
                                      "och kan inte stängas av härifrån"}, status_code=409)
    import verification
    body = await request.json()
    items, _saved, _valid = _verification_state()
    err = verification.validate_answers(items, body.get("answers") or [])
    if err:
        return JSONResponse({"error": err}, status_code=409)
    code, payload = _start_sharp_activation(
        items, body.get("answers") or [], user)
    if code == 200:
        return payload
    return JSONResponse(payload, status_code=code)
# Månadsrapport A Kvittot (#954): fryst arkiv under Historik → Månadsrapporter.
@app.get("/api/monthly-reports")
async def monthly_reports_list():
    import monthly_report
    return {"ok": True, "reports": monthly_report.archive_list(),
            "email": monthly_report.saved_email(),
            "mail_configured": monthly_report.mail_configured(),
            "mail": monthly_report.public_mail_settings(),
            "delivery": monthly_report.delivery_info()}


@app.post("/api/monthly-reports/mail-settings")
async def monthly_report_mail_settings(request: Request):
    """Koppla en egen mailtjänst (SMTP) för månadsrapporten. Bara ägaren;
    lösenordet sparas men visas aldrig tillbaka. När tjänsten finns töms
    mailkön direkt, så köade rapporter skickas på riktigt."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan koppla en mailtjänst"}, status_code=403)
    import monthly_report
    body = await request.json() or {}
    try:
        mail = monthly_report.save_mail_settings(body)
    except monthly_report.MonthlyReportError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    drained = monthly_report.drain_pending_mail()
    return {"ok": True, "mail": monthly_report.public_mail_settings(),
            "drained": drained}


@app.get("/api/monthly-reports/{month}")
async def monthly_report_get(month: str):
    import monthly_report
    try:
        rep = monthly_report.archived(month)
        if rep is None:                       # avslutad månad utan arkiv: generera + frys
            with ENGINE.connect() as c:
                rep = monthly_report.get_or_generate(c, month)
    except monthly_report.MonthlyReportError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return {"ok": True, "report": rep, "email": monthly_report.saved_email(),
            "mail_configured": monthly_report.mail_configured()}


@app.get("/api/monthly-reports/{month}/pdf")
async def monthly_report_pdf(month: str):
    import monthly_report
    try:
        rep = monthly_report.archived(month)
        if rep is None:
            with ENGINE.connect() as c:
                rep = monthly_report.get_or_generate(c, month)
    except monthly_report.MonthlyReportError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return Response(monthly_report.report_pdf(rep), media_type="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="energywizard-manadsrapport-{month}.pdf"'})


@app.post("/api/monthly-reports/{month}/email")
async def monthly_report_email(month: str, request: Request):
    """'Skicka till min e-post' i rapporten: adressen sparas för kommande
    månader och kvittot skickas (eller köas ärligt utan mailtjänst)."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan skicka rapporten"}, status_code=403)
    import monthly_report
    body = await request.json()
    address = str(body.get("email") or "").strip().lower()
    try:
        rep = monthly_report.archived(month)
        if rep is None:
            with ENGINE.connect() as c:
                rep = monthly_report.get_or_generate(c, month)
        outcome = monthly_report.send_email(rep, address)
    except monthly_report.MonthlyReportError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    ew_settings.update(**{monthly_report.EMAIL_KEY: address})
    return {"ok": True, **outcome}


@app.post("/api/shadow")
async def shadow_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan slå på eller av skuggläget"}, status_code=403)
    was_active = bool(ew_settings.get("shadow_mode", False))
    new_active = bool((await request.json()).get("active"))
    if was_active and not new_active:
        # #953: skarp styrning startas via verifieringen, aldrig direkt härifrån,
        # så länge kvittot inte gäller för utrustningen som visas nu. Samma
        # grind och feltext (sv/en/cs) som MQTT och ewapp.
        import verification
        try:
            import i18n_py
            lang = i18n_py.language()
        except Exception:
            lang = "sv"
        _items, _saved, valid = _verification_state()
        if not valid:
            return JSONResponse({"error": verification.leave_shadow_error(_items, _saved, lang),
                                 "needs_verification": True}, status_code=409)
    # Provenance (2026-12-27): uttryckligt val skiljs från gamla
    # standarden framåt; befintliga hus beteende ändras inte.
    ew_settings.update(
        shadow_mode=new_active or None,
        shadow_choice={"mode": "shadow" if new_active else "active",
                       "via": "shadow_toggle", "at": int(time.time()),
                       "explicit": True})
    if new_active and not was_active:
        ew_settings.update(**{_PROBE_PENDING: None, _PROBE_RESULT: None})
        import shadow_report
        shadow_report.start_period()   # utgångsdatum om 14 dygn: beslutskort + notis
    try:
        import funnel
        funnel.record_step("shadow" if new_active else "sharp")
    except Exception:
        pass
    if was_active and not new_active:
        try:
            import planner_auto
            planner_auto.ensure_on_sharp()
        except Exception:
            pass
        def _report_live():
            try:
                import telemetry
                telemetry.send_driver_snapshot(house_config.load_house_config(HOUSE_CONFIG_FILE))
            except Exception:
                pass
        threading.Thread(target=_report_live, daemon=True).start()
    return {"ok": True}


_CLOUD_PLANNER_URL = os.environ.get("EW_PLANNER_URL", "").strip().rstrip("/") or "https://energywizzard.profitalgos.com/planner"


def _planner_cloud_status() -> dict:
    """Molnoptimerarens läge (smartbox/planner_status.py, delad med
    mobilappen): active = molnet styr faktiskt nu, status säger varför inte
    annars, och state (#1119) säger ärligt om premiumplaneringen arbetar,
    väntar på första planen eller misslyckades senast - ur bryggans sparade
    bevis, aldrig påhittat."""
    try:
        import planner_status
        import shadow
        return planner_status.cloud_status(ew_settings.get, shadow_house=shadow.active())
    except Exception:
        return {"active": False, "status": "inactive", "mode": "local", "email": None,
                "registered": False, "state": "inactive", "last_ok_at": None,
                "last_fallback_at": None, "last_fallback_why": None, "shadow_house": False}


@app.get("/api/planner/status")
async def planner_status(request: Request):
    return _planner_cloud_status()


@app.post("/api/planner/register")
async def planner_register(request: Request):
    """1-klicks gratis beta-registrering mot EnergyWizards molnoptimerare (energywizard-planner)."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan aktivera molnoptimeraren"}, status_code=403)
    body = await request.json()
    email = str((body or {}).get("email") or "").strip()
    if "@" not in email or "." not in email.partition("@")[2] or len(email) > 160:
        return JSONResponse({"error": "Ange en giltig e-postadress"}, status_code=400)
    try:
        import telemetry
        hid = telemetry.house_hash(house_config.load_house_config(HOUSE_CONFIG_FILE), create=True)
    except Exception:
        import secrets
        hid = secrets.token_hex(8)
    url = _CLOUD_PLANNER_URL
    try:
        r = requests.post(
            f"{url}/register",
            json={"house_hash": hid, "email": email},
            timeout=12,
        )
        if r.status_code != 200:
            return JSONResponse({"error": f"Kunde inte registrera (HTTP {r.status_code})"}, status_code=502)
        data = r.json()
        key = str(data.get("api_key") or "").strip()
        if not key:
            return JSONResponse({"error": "Fick ingen nyckel från molnoptimeraren"}, status_code=502)
    except Exception as e:
        return JSONResponse({"error": f"Kunde inte nå molnoptimeraren: {type(e).__name__}"}, status_code=502)
    plan = data.get("plan") or "beta_free"
    ew_settings.update(
        planner_mode="remote",
        planner_url=url,
        planner_house_hash=hid,
        planner_token=key,
        planner_email=email,
        planner_status="waiting",
        planner_opt_out=False,
        portal_signup={"api_key": key, "plan": plan, "email": email,
                       "dismissed": True, "anonymous": False},
    )
    return {"ok": True, "plan": plan}


@app.post("/api/planner/opt-out")
async def planner_opt_out(request: Request):
    """Ägaren stänger av aktiv styrning (Emil 2026-12-27: skarp och moln
    är samma sak): molnnyckeln tas bort OCH huset sätts i skuggläge —
    ej moln = skuggläge, aldrig skarpt utan moln. Bara ägaren."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan stänga av molnplaneringen"}, status_code=403)
    try:
        import planner_auto
    except ImportError:
        return JSONResponse({"error": "Molnplaneringen kunde inte stängas av just nu"}, status_code=503)
    was_shadow = bool(ew_settings.get("shadow_mode", False))
    result = planner_auto.opt_out()
    ew_settings.update(
        shadow_mode=True,
        shadow_choice={"mode": "shadow", "via": "planner_opt_out",
                       "at": int(time.time()), "explicit": True})
    if not was_shadow:
        try:
            import shadow_report
            shadow_report.start_period()
        except Exception:
            pass
    return {"ok": True, **result, "shadow": True,
            "planner_cloud": _planner_cloud_status()}


@app.post("/api/planner/opt-in")
async def planner_opt_in(request: Request):
    """Ägaren slår på molnplaneringen igen: tidigare nej rensas och
    kopplingen görs direkt, anonymt utan e-post. Slår INTE på skarpt
    själv — aktiv styrning startas först efter verifieringen, så
    skuggläget ligger kvar tills dess. Ärligt svar om det inte går."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan slå på molnplaneringen"}, status_code=403)
    try:
        import planner_auto
    except ImportError:
        return JSONResponse({"error": "Molnplaneringen kunde inte kopplas på just nu"}, status_code=503)
    result = planner_auto.opt_in()
    if not result.get("connected") and result.get("status") == "error":
        planner_auto.start_background_thread()
        return JSONResponse(
            {"ok": False,
             "error": "Molnplaneringen kunde inte kopplas på just nu. Den lokala grunden styr, och EnergyWizard försöker igen automatiskt.",
             "planner_cloud": _planner_cloud_status()},
            status_code=502)
    if not result.get("connected"):
        return JSONResponse(
            {"ok": False,
             "error": "Molnplaneringen är avstängd i installationens inställningar och kan inte slås på härifrån.",
             "planner_cloud": _planner_cloud_status()},
            status_code=409)
    return {"ok": True, **result, "planner_cloud": _planner_cloud_status()}

@app.post("/api/planner/next-step-dismiss")
async def planner_next_step_dismiss(request: Request):
    """Ägaren avstår nästa-steg-kortet för molnplaneringen: stängs för
    alltid, som onboarding-påminnelsen. Bara ägaren."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan stänga kortet"}, status_code=403)
    import planner_next_step
    planner_next_step.dismiss()
    return {"ok": True}


@app.post("/api/planner/portal")
async def planner_portal(request: Request):
    """Öppnar Stripes kundportal (kortbyte/kvitton/uppsägning) när Stripe är påslaget på planner-servern."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan hantera kontot"}, status_code=403)
    tok = str(ew_settings.get("planner_token") or os.environ.get("EW_PLANNER_TOKEN") or "").strip()
    if not tok:
        return JSONResponse({"error": "Ingen molnnyckel konfigurerad"}, status_code=400)
    body = await request.json()
    ret = str((body or {}).get("return_url") or "").strip() or "https://murre87.github.io/energywizard/"
    url = str(ew_settings.get("planner_url") or _CLOUD_PLANNER_URL).strip().rstrip("/")
    try:
        r = requests.post(
            f"{url}/billing/portal",
            headers={"Authorization": f"Bearer {tok}"},
            json={"return_url": ret},
            timeout=12,
        )
        if r.status_code != 200:
            return JSONResponse({"error": f"Kundportalen inte tillgänglig (HTTP {r.status_code})"}, status_code=r.status_code)
        return r.json()
    except Exception as e:
        return JSONResponse({"error": f"Kunde inte nå molnoptimeraren: {type(e).__name__}"}, status_code=502)


_PRICE_KEYS = ("price_country", "price_area", "price_vat_pct", "price_buy_extra", "price_sell_extra", "price_sell_vat",
               "price_sell_factor", "price_sell_negative_factor",
               "price_currency", "price_timezone", "price_final", "price_current_entity", "price_ha_entity", "price_tou_extra", "price_tou_hours", "price_tou_months", "price_tou_weekdays",
               "price_buy_mode", "price_buy_fixed", "price_sell_mode", "price_sell_fixed", "price_sell_extra_schedule",
               "price_hdo_entity", "price_distribution_nt", "price_distribution_vt",
               "price_buy_nt", "price_buy_vt", "price_hdo_price_source")


@app.get("/api/price-settings")
async def price_settings_get():
    """Inställningar -> Elpris och avgifter: gällande värden, länderna och ett räkneexempel."""
    import nordpool
    c = nordpool.cost_settings()
    c = {**c, "tou_hours": f"{c['tou_hours'][0]}-{c['tou_hours'][1]}", "tou_months": f"{c['tou_months'][0]}-{c['tou_months'][1]}"}
    w = nordpool.high_load_window()
    # Effekttariffens höglasttid (#180): "egen" / "av" / "tidstariff" / "standard" (inget valt)
    power_high = {"choice": w["source"], "hours": f"{w['hours'][0]}-{w['hours'][1]}" if w["source"] == "egen" else "7-20",
                  "months": f"{w['months'][0]}-{w['months'][1]}" if w["source"] == "egen" else "11-3",
                  "weekdays": w["weekdays"] if w["source"] == "egen" else True}
    # #1022: värden ingen skrivit in är landets standard, en uppskattning - visas märkta, aldrig som fakta.
    estimated = [k for k, key, env in (("area", "price_area", "PRICE_AREA"),
                                       ("buy_extra", "price_buy_extra", "PRICE_BUY_EXTRA"),
                                       ("vat_pct", "price_vat_pct", "PRICE_VAT_PCT"))
                 if nordpool._setting(key, env) is None]
    # #1085: utanför Nord Pool-området utan hittad prissensor föreslås fast pris, och en prissensor som
    # slutat svara visas med ett byte till fast pris i stället för tyst gårdagsprofil.
    from starlette.concurrency import run_in_threadpool

    def _price_question():
        # Frågan "Hur betalar du för elen?" med förval efter land (#1085). En vald
        # sensor som svarar och täcker landet, eller en hittad sensor, betyder
        # spot - ingen fråga. En Nord Pool-sensor i fel land (Thailand EW-KKBMJ)
        # räknas aldrig som fungerande priskälla.
        dead = nordpool.sensor_problem() is not None
        entity = nordpool.explicit_price_entity()
        mismatch = nordpool.nordpool_sensor_mismatch(c["country"], entity)
        has_sensor = bool(entity)
        if not has_sensor and not dead:
            if nordpool.price_question(c["country"], buy_mode=c.get("buy_mode")) is None:
                return None
            try:
                has_sensor = nordpool.auto_price_entity()[0] is not None
            except Exception:
                has_sensor = False
        return nordpool.price_question(c["country"], buy_mode=c.get("buy_mode"),
                                       has_sensor=has_sensor, sensor_dead=dead,
                                       sensor_mismatch=mismatch)

    question_default = await run_in_threadpool(_price_question)
    countries = {k: {"name": v["name"], "vat_pct": v["vat_pct"], "currency": v["currency"], "symbol": nordpool.CURRENCY_SYMBOL.get(v["currency"], v["currency"]),
                      "timezone": v.get("timezone", "Europe/Stockholm"), "areas": v["areas"]}
                 for k, v in nordpool.COUNTRIES.items()}
    if c["country"] not in countries:
        # Land ärvt från HA utan färdig profil (t.ex. NZ): visas som det är med
        # husets valuta/tidszon, så sparande aldrig tyst byter land till Sverige.
        countries[c["country"]] = {"name": c["country"], "vat_pct": c["vat_pct"], "currency": c["currency"],
                                   "symbol": c["symbol"], "timezone": c["timezone"],
                                   "areas": [c["area"]] if c["area"] else []}
    # Pristillägg per hus (planner-lärdom 3): standard/kopierat märks
    # obekräftat tills ägaren bekräftat sitt eget avtal med ett tryck.
    import price_contract
    import grid_operators as _go
    contract = price_contract.status(ew_settings.load(), c)
    return {"ok": True, **c, "estimated": estimated, "power_high": power_high, "source": nordpool.price_source(),
            "price_contract": contract, "grid_benefit": _go.grid_benefit_catalogue(),
            "sensor_problem": nordpool.sensor_problem(), "suggest_fixed": question_default is not None,
            "price_question_default": question_default,
            "nordpool_sensor_mismatch": nordpool.nordpool_sensor_mismatch(
                c["country"], nordpool.explicit_price_entity()),
            # Nord Pool-sensorn är förval bara där Nord Pool täcker landet;
            # i t.ex. Thailand visas ingen påhittad sensor som vald.
            "ha_entity": ew_settings.get("price_ha_entity") or (
                "sensor.nordpool" if c["country"] in nordpool.NORDPOOL_API_COUNTRIES else ""),
            "countries": countries,
            # Räkneexempel för spotpris 1,00 exkl. moms: samma formel som nordpool.full_buy_cost/full_sell_income
            "example": {"spot": 1.0, "buy": round(nordpool.full_buy_cost(1.0 * (1 + c["vat_pct"] / 100) if nordpool.prices_include_vat() else 1.0), 4),
                        "sell": round(nordpool.full_sell_income(1.0 * (1 + c["vat_pct"] / 100) if nordpool.prices_include_vat() else 1.0), 4)}}


@app.get("/api/grid-operators")
async def grid_operators_get(postal: str = "", ort: str = "", operator: str = "", fuse: int = 20):
    """#1022: nätbolag föreslås ur postnummer/ort med avgifter ur bolagets
    publicerade prislista (källa + datum). Bara förslag - inget skrivs förrän
    användaren bekräftar. Saknas bolaget i databasen sägs det rakt ut och den
    manuella vägen finns kvar."""
    import grid_operators
    import nordpool
    suggested = grid_operators.suggest(postal, ort)
    chosen = operator or suggested
    confirmed = ew_settings.get("grid_operator")
    return {"ok": True, "operators": grid_operators.catalogue(), "suggested": suggested,
            "proposal": grid_operators.proposal(chosen, fuse) if chosen else None,
            "confirmed": confirmed if isinstance(confirmed, dict) else None,
            "update": grid_operators.update_available(confirmed),
            "current_buy_extra_ore": round(nordpool.cost_settings()["buy_extra"] * 100, 2),
            "current_area": nordpool.cost_settings()["area"]}


@app.post("/api/grid-operators/confirm")
async def grid_operators_confirm(request: Request):
    """#1022: användaren bekräftar nätbolag (inte öre/kWh). Värdena hämtas ur
    databasen på servern, aldrig ur klientens tal, och manuella värden byts
    bara genom denna uttryckliga bekräftelse."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra elpris och avgifter"}, status_code=403)
    import grid_operators
    body = await request.json()
    upd = grid_operators.confirm_settings(body.get("operator"), body.get("fuse") or 20)
    if upd is None:
        return JSONResponse({"error": "Okänt nätbolag eller säkring"}, status_code=400)
    # Prislistan bekräftar köptillägget (planner-lärdom 3) - bara den
    # delen; nätnyttan bekräftas mot nätbolaget separat.
    import nordpool
    import price_contract
    from datetime import datetime as _dt
    cost = {**nordpool.cost_settings(), "buy_extra": upd["price_buy_extra"]}
    upd["price_contract_confirmed"] = price_contract.confirm_record(
        cost, _dt.now(installation_timezone()).date(), parts=("buy",),
        existing=ew_settings.get("price_contract_confirmed"))
    ew_settings.update(**upd)
    return {"ok": True, "confirmed": upd["grid_operator"]}


@app.post("/api/price-contract/confirm")
async def price_contract_confirm(request: Request):
    """Ett tryck bekräftar husets egna pristillägg (planner-lärdom 3).

    Tre tryck, samma väg: "Detta är mitt avtal" (båda delarna som de
    står), nätbolagets nätnytta (t.ex. Jönköping Energi 1,7 öre,
    2,7 från 2027-01-01 - skriver prisinställningarnas enda
    nätnytta-ställe) och flytt av solkalkylens gamla nätnytta dit.
    Bekräftelsen sparar värdena den gäller; ändras ett värde faller
    bekräftelsen för det fältet automatiskt."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra elpris och avgifter"}, status_code=403)
    import nordpool
    import price_contract
    from datetime import datetime as _dt
    body = await request.json()
    today = _dt.now(installation_timezone()).date()
    upd = {}
    if body.get("grid_benefit"):
        import grid_operators
        benefit = grid_operators.grid_benefit_confirm_settings(body.get("grid_benefit"), today)
        if benefit is None:
            return JSONResponse({"error": "Okänt nätbolag"}, status_code=400)
        upd.update(benefit)
        cost = {**nordpool.cost_settings(),
                "sell_extra_base": benefit["price_sell_extra"],
                "sell_extra_schedule": benefit["price_sell_extra_schedule"]}
        parts = ("sell",)
    elif body.get("legacy_natnytta"):
        solar = dict(_solar_payback_settings())
        legacy_ore = solar.get("natnytta_ore")
        if legacy_ore in (None, ""):
            return JSONResponse({"error": "Ingen gammal nätnytta att flytta"}, status_code=400)
        sched = nordpool.parse_sell_extra_schedule(solar.get("natnytta_schedule"))
        upd.update(price_sell_extra=round(float(legacy_ore) / 100.0, 6),
                   price_sell_extra_schedule=sched or None)
        solar.pop("natnytta_ore", None)
        solar.pop("natnytta_schedule", None)
        upd["solar_payback"] = solar
        cost = {**nordpool.cost_settings(),
                "sell_extra_base": upd["price_sell_extra"],
                "sell_extra_schedule": sched}
        parts = ("sell",)
    else:
        cost = nordpool.cost_settings()
        parts = ("buy", "sell")
    upd["price_contract_confirmed"] = price_contract.confirm_record(
        cost, today, parts=parts,
        existing=ew_settings.get("price_contract_confirmed"))
    ew_settings.update(**upd)
    try:
        import savings
        savings.invalidate_benefit()
    except Exception:
        pass
    return {"ok": True, "price_contract": price_contract.status(
        ew_settings.load(), nordpool.cost_settings())}


@app.get("/api/distribution-schedules")
async def distribution_schedules():
    try:
        r = requests.get(f"{homeassistant._BASE}/states", headers=homeassistant._HEADERS, timeout=10, verify=homeassistant._VERIFY)
        r.raise_for_status()
        entities = [{"entity_id": st["entity_id"], "name": (st.get("attributes") or {}).get("friendly_name") or st["entity_id"],
                     "nt": st["attributes"].get("low_tariff_price"), "vt": st["attributes"].get("high_tariff_price")}
                    for st in r.json() if st.get("entity_id", "").startswith("sensor.")
                    and isinstance((st.get("attributes") or {}).get("schedule"), list)
                    and any(isinstance(row, dict) and row.get("tariff") in ("NT", "VT") for row in st["attributes"]["schedule"])]
        return {"ok": True, "entities": entities}
    except Exception:
        return {"ok": False, "entities": [], "error": "Could not read distribution schedules from Home Assistant"}


@app.get("/api/price-entities")
async def price_entities():
    """Prissensorer i Home Assistant med dygnets priser (Nord Pool, ENTSO-e, EPEX Spot, Energi Data Service, Octopus,
    Amber ...), för valet av priskälla i installationen och under Inställningar."""
    import nordpool
    try:
        r = requests.get(f"{homeassistant._BASE}/states", headers=homeassistant._HEADERS, timeout=20, verify=homeassistant._VERIFY)
        r.raise_for_status()
        states = r.json()
    except Exception as e:
        return {"ok": False, "error": "Kunde inte läsa Home Assistant", "entities": []}
    out = []
    for st in states:
        e = st.get("entity_id", "")
        if not (e.startswith("sensor.") or e.startswith("event.")) or e.endswith("_next_day_rates"):
            continue
        kind = nordpool.recognize_price_entity(st)
        if kind:
            a = st.get("attributes") or {}
            n = len(nordpool.parse_price_attributes(a, a.get("unit_of_measurement", "")))
            out.append({"entity_id": e, "name": a.get("friendly_name") or e, "integration": kind,
                        "unit": a.get("unit_of_measurement") or "", "points": n})
    selected = ew_settings.get("price_ha_entity") or ""
    auto = False
    if not selected and nordpool.price_source() == "ha_nordpool":
        auto_e = nordpool.auto_price_entity()[0]          # vald automatiskt (land utan Nord Pool, ingen egen sensor)
        if auto_e:
            selected, auto = auto_e, True
        elif "NORDPOOL_HA_ENTITY" in os.environ:         # vald via miljön
            selected = os.environ["NORDPOOL_HA_ENTITY"]
        elif nordpool.cost_settings()["country"] in nordpool.NORDPOOL_API_COUNTRIES:
            selected = "sensor.nordpool"   # förval bara där Nord Pool täcker landet
    return {"ok": True, "entities": out, "selected": selected, "auto": auto,
            "final": nordpool.price_final_mode(),
            "current_entity": ew_settings.get("price_current_entity") or "",
            "includes_vat": nordpool.prices_include_vat() if nordpool.price_source() == "ha_nordpool" else
            str(ew_settings.get("price_includes_vat", nordpool.cost_settings()["country"] != "CZ")).lower() not in ("0", "false", "nej", "no")}


# ---- Aviseringar till vilken telefon (issue #123: förut den första mobile_app_* i HA - kunde vara fel persons) ----
@app.get("/api/notify-target")
async def notify_target_get(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    try:
        r = requests.get(f"{homeassistant._BASE}/services", headers=homeassistant._HEADERS, timeout=15, verify=homeassistant._VERIFY)
        r.raise_for_status()
        svcs = next((d.get("services") or {} for d in r.json() if d.get("domain") == "notify"), {})
    except Exception as e:
        return {"ok": False, "error": "Kunde inte läsa Home Assistant"}
    phones = sorted(n for n in svcs if n.startswith("mobile_app_"))
    # #170: även andra notify-tjänster (grupper, e-post, Telegram ...) och egna skript (får title och message)
    others = sorted(n for n in svcs if not n.startswith("mobile_app_") and n not in ("notify", "persistent_notification"))
    scripts = []
    try:
        st = requests.get(f"{homeassistant._BASE}/states", headers=homeassistant._HEADERS, timeout=15, verify=homeassistant._VERIFY).json()
        scripts = sorted(({"id": s["entity_id"], "name": (s.get("attributes") or {}).get("friendly_name") or s["entity_id"]}
                          for s in st if str(s.get("entity_id", "")).startswith("script.")), key=lambda x: x["name"].lower())
    except Exception:
        pass
    import notifier
    resolved = notifier.resolve_target(ew_settings.get("notify_target") or "",
                                       os.environ.get("NOTIFY_TARGET", ""),
                                       phones, others, scripts)
    return {"ok": True, "phones": phones, "others": others, "scripts": scripts,
            "home_only": bool(ew_settings.get("notify_home_only")), **resolved}


@app.post("/api/notify-target")
async def notify_target_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan välja telefon"}, status_code=403)
    body = await request.json()
    t = str(body.get("target") or "").strip()
    if os.environ.get("NOTIFY_TARGET", "").strip() and "target" in body:
        # Env vinner i motorn — en sparning här vore tyst verkningslös.
        return JSONResponse({"error": "Aviseringsmottagaren styrs av NOTIFY_TARGET i miljön och kan inte ändras här"}, status_code=409)
    if t and not re.fullmatch(r"(script\.)?[a-z0-9_]+", t):
        return JSONResponse({"error": "Ogiltig mottagare"}, status_code=400)
    ew_settings.update(notify_target=t or None)
    if "home_only" in body:
        ew_settings.update(notify_home_only=bool(body.get("home_only")) or None)
    return {"ok": True, "message": "Sparat - aviseringarna går till " + (t or "den första telefonen i Home Assistant")}


@app.get("/api/journal")
async def api_journal(request: Request, hours: float = 24, lvl: str = "", q: str = "", src: str = "", limit: int = 500):
    """Installationens logg (smartbox/ew_journal.py): allt motorn, appen och webben skrivit - nyast först. Bara ägaren."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan läsa loggen"}, status_code=403)
    import ew_journal
    with ENGINE.connect() as c:
        rows = ew_journal.read(c, since_h=max(0.1, min(hours, 24 * ew_journal.KEEP_DAYS)), lvl=lvl or None, q=q.strip() or None,
                               src=src or None, limit=limit)
    return {"ok": True, "rows": rows, "keep_days": ew_journal.KEEP_DAYS}


@app.post("/api/support/send")
async def api_support_send(request: Request):
    """Skicka felrapport (Emil 2026-12-21, bygger på #559): frivilligt
    meddelande + kontakt, felkontext automatiskt från felstället, och
    den sanerade loggen (2 dygn) bara om ägaren kryssat i den. EW-kod
    tillbaka som kvitto. Bara ägaren — gäster skickar ingenting."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan skicka loggen"}, status_code=403)
    import ew_journal
    import telemetry
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        text = ""
        if body.get("include_log", True):
            with ENGINE.connect() as c:
                text = ew_journal.export_text(c, 2)
        ref = telemetry.send_support_bundle(
            text, cfg, message=str(body.get("message") or "")[:2000],
            contact=str(body.get("contact") or "")[:200],
            context=str(body.get("context") or "")[:1000], source="wd")
        return {"ok": True, "ref": ref}
    except Exception:
        return JSONResponse({"error": "Kunde inte skicka felrapporten"}, status_code=502)


@app.get("/api/support/log-text")
async def api_support_log_text(request: Request):
    """Kopiera logg-fallbacken: exakt den sanerade text felrapporten
    skulle ha skickat, så användaren kan klistra in den själv när
    sändningen misslyckats. Bara ägaren."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan läsa loggen"}, status_code=403)
    import ew_journal
    import telemetry
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    with ENGINE.connect() as c:
        text = ew_journal.export_text(c, 2)
    return {"ok": True, "text": telemetry.scrub_support_text(text, cfg)}


@app.get("/api/support-approval")
async def support_approval_get(request: Request):
    """#559: om en begärd fullständig logg ska fråga ägaren, och om en begäran väntar."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan se det här"}, status_code=403)
    import support_bundle
    return {"ok": True, "approval_required": support_bundle.approval_required(), "pending": support_bundle.pending()}


@app.post("/api/support-approval")
async def support_approval_set(request: Request):
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra det här"}, status_code=403)
    import support_bundle
    body = await request.json()
    support_bundle.set_approval_required(bool(body.get("approval_required")))
    return {"ok": True, "approval_required": support_bundle.approval_required(), "pending": support_bundle.pending(), "message": "Sparat"}


@app.post("/api/support/request")
async def api_support_request(request: Request):
    """Ägaren skickar eller avvisar en begärd fullständig logg. Avvisa skickar ingen text."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan svara på begäran"}, status_code=403)
    import telemetry
    body = await request.json()
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        return telemetry.answer_log_request(cfg, str(body.get("decision") or ""))
    # Fasta texter: undantagets egen text skickas aldrig till webbläsaren (CodeQL py/stack-trace-exposure).
    except telemetry.NoPendingLogRequest:
        return JSONResponse({"error": "Ingen begäran väntar"}, status_code=409)
    except telemetry.InvalidLogDecision:
        return JSONResponse({"error": "Ogiltigt svar"}, status_code=409)
    except Exception:
        return JSONResponse({"error": "Kunde inte svara på begäran"}, status_code=502)


@app.get("/api/ha-support")
async def ha_support_get(request: Request):
    """Supportåtkomst till Home Assistant i läsläge: status för ägaren."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan se det här"}, status_code=403)
    import ha_support
    return {"ok": True, "ha_configured": homeassistant.configured(), **ha_support.status()}


@app.post("/api/ha-support/grant")
async def ha_support_grant(request: Request):
    """Ägaren ger tidsbegränsad supportåtkomst (24 timmar eller 7 dygn). HA-token
    lämnar aldrig huset; samlaren får bara veta att åtkomsten gäller och till när."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan ge supportåtkomst"}, status_code=403)
    if not homeassistant.configured():
        return JSONResponse({"error": "Home Assistant är inte kopplat än"}, status_code=409)
    from starlette.concurrency import run_in_threadpool
    import ha_support
    import telemetry
    body = await request.json()
    try:
        hours = float(body.get("hours") or 24)
    except (TypeError, ValueError):
        return JSONResponse({"error": "Ogiltig tid"}, status_code=400)
    if hours not in (24.0, 168.0):
        return JSONResponse({"error": "Välj 24 timmar eller 7 dygn"}, status_code=400)
    st = ha_support.grant(hours)
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        await run_in_threadpool(telemetry.register_ha_grant, cfg, st["until"])
    except Exception:
        return {"ok": True, **st, "message": "Åtkomsten är på i huset, men samlaren nåddes inte. "
                                              "Supporten kan inte begära ännu — prova Skicka ögonblicksbild nu."}
    return {"ok": True, **st, "message": "Supportåtkomsten är på"}


@app.post("/api/ha-support/case")
async def ha_support_case(request: Request):
    """Variant A: supportkortet under felvarningen. Ett tryck (efter bekräftelse
    med felbeskrivningen) ger 7 dygns läsåtkomst, skapar supportkoden hos
    samlaren och mailar ärendet dit. Ingen HA-token skapas eller skickas —
    en long-lived token är full admin i HA och lämnar aldrig huset."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan skicka supportärendet"}, status_code=403)
    if not homeassistant.configured():
        return JSONResponse({"error": "Home Assistant är inte kopplat än"}, status_code=409)
    from starlette.concurrency import run_in_threadpool
    import ha_support
    import telemetry
    body = await request.json()
    description = str(body.get("description") or "")[:2000]
    st = ha_support.grant(168)
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        out = await run_in_threadpool(telemetry.open_ha_support_case, cfg, st["until"], description)
    except Exception:
        ha_support.revoke()
        return JSONResponse({"error": "Kunde inte nå supporten. Ingen åtkomst gavs — försök igen om en stund."},
                            status_code=502)
    return {"ok": True, "ref": out["ref"], "mail_sent": bool(out.get("mail_sent")),
            **ha_support.status()}


@app.post("/api/ha-support/revoke")
async def ha_support_revoke(request: Request):
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan återkalla supportåtkomst"}, status_code=403)
    from starlette.concurrency import run_in_threadpool
    import ha_support
    import telemetry
    st = ha_support.revoke()
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        await run_in_threadpool(telemetry.register_ha_grant, cfg, None)
    except Exception:
        pass        # huset skickar ändå inget mer; samlarens rad går ut av sig själv
    return {"ok": True, **st, "message": "Supportåtkomsten är av"}


@app.post("/api/ha-support/send-now")
async def ha_support_send_now(request: Request):
    """Ägaren skickar en HA-ögonblicksbild direkt, utan att ge stående åtkomst."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan skicka ögonblicksbilden"}, status_code=403)
    if not homeassistant.configured():
        return JSONResponse({"error": "Home Assistant är inte kopplat än"}, status_code=409)
    from starlette.concurrency import run_in_threadpool
    import ha_support
    import telemetry
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        ref = await run_in_threadpool(telemetry.send_ha_snapshot, cfg)
    except Exception:
        return JSONResponse({"error": "Kunde inte läsa Home Assistant eller nå samlaren"}, status_code=502)
    return {"ok": True, "ref": ref, **ha_support.status()}


@app.get("/api/journal/download")
async def api_journal_download(request: Request, days: float = 2):
    """Supportfil: hela loggen de senaste dygnen som text - att bifoga i en issue (granska den först)."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan läsa loggen"}, status_code=403)
    import ew_journal
    from datetime import datetime
    with ENGINE.connect() as c:
        body = ew_journal.export_text(c, days)
    name = f"energywizard-logg-{datetime.now().strftime('%Y%m%d-%H%M')}.txt"
    return Response(content=body, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f"attachment; filename={name}"})


@app.get("/api/ev-cost")
def api_ev_cost():
    """Elbilsladdningens energi och kostnad idag, veckan, månaden (smartbox/ev_cost.py) - samma i appen och webben."""
    import ev_cost
    with ENGINE.connect() as c:
        return {"ok": True, "periods": ev_cost.summary(c)}


@app.get("/api/notify-log")
def api_notify_log(days: int = 7):
    """Aviseringshistorik med leveransstatus (smartbox/notify_log.py) - samma i appen och webben."""
    import notify_log
    with ENGINE.connect() as c:
        return {"ok": True, "rows": notify_log.recent(c, max(1, min(60, int(days))))}


@app.get("/api/update-status")
def api_update_status():
    """Finns en nyare EnergyWizard? (smartbox/update_check.py) - samma i appen och webben. None = inte känt än."""
    import update_check
    st = update_check.status(block=True)     # väntar bara när svaret är äldre än sex timmar
    nudge = None
    try:
        # Nudge när den körande versionen körts här >14 dygn och en nyare finns (funnel.py)
        import funnel
        running = (st or {}).get("running") or os.environ.get("APP_VERSION", "").strip()
        nudge = funnel.update_nudge(st, funnel.note_version(running) if running else None)
    except Exception:
        pass
    return {"ok": True, "status": st, "nudge": nudge,
            "android": update_check.android_status(),
            "version": os.environ.get("APP_VERSION") or None}


# --- Provkörning med automatisk återgång (Emil 2026-12-31, steg 2) ---------
# Samma API i webben och appen. Bara ägaren får starta/avbryta.

@app.get("/api/update-trial")
def api_update_trial(request: Request):
    import update_trial
    if AUTH.session(request)[0] != "owner":
        return {"ok": True, "enabled": False}
    return {"ok": True, **update_trial.public_status()}


@app.post("/api/update-trial-start")
async def api_update_trial_start(request: Request):
    import update_check
    import update_trial
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Bara ägaren kan uppdatera"}, status_code=403)
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    st = update_check.status() or {}
    trial, err = update_trial.start(st.get("running"), st.get("latest"),
                                    drill=bool((body or {}).get("drill")))
    if err:
        return JSONResponse({"detail": err}, status_code=409)
    if trial["kind"] == "addon" and not trial["drill"]:
        ok, err = update_trial.addon_start_update()
        if not ok:
            update_trial.transition("failed", err)
            return JSONResponse({"detail": err}, status_code=409)
    return {"ok": True, **update_trial.public_status()}


@app.post("/api/update-trial-auto")
async def api_update_trial_auto(request: Request):
    """Autouppdatering på som standard (opt-out). Bara ägaren ändrar."""
    import update_trial
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra autouppdatering"}, status_code=403)
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    update_trial.set_auto_update(bool((body or {}).get("enabled", True)))
    return {"ok": True, **update_trial.public_status()}


@app.post("/api/update-trial-rollback")
def api_update_trial_rollback(request: Request):
    import update_trial
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Bara ägaren kan avbryta uppdateringen"}, status_code=403)
    _trial, err = update_trial.request_rollback()
    if err:
        return JSONResponse({"detail": err}, status_code=409)
    return {"ok": True, **update_trial.public_status()}


@app.get("/api/version")
def api_version():
    """Running dashboard build and freshness for the configured release channel."""
    import update_check

    running = update_check.running_version()
    status = "unknown"
    if IMAGE_UPDATES.image and IMAGE_UPDATES.running:
        check = IMAGE_UPDATES.snapshot()
        if (running and check.get("last_success_at") is not None
                and time.time() - check["last_success_at"] <= check["interval_seconds"]
                and check["status"] in ("up_to_date", "update_available")):
            status = check["status"]
    else:
        check = update_check.status() or {}
        if check.get("kind") == "addon" and check.get("running"):
            running = check["running"]
        if (running and check.get("running") == running and check.get("latest")
                and check.get("checked") is not None
                and time.time() - check["checked"] <= update_check.REFRESH_S):
            status = "update_available" if check.get("outdated") else "up_to_date"
    return {"running": running, "status": status}


@app.get("/api/snapshot-status")
def api_snapshot_status(request: Request):
    if AUTH.session(request)[0] != 'owner':
        return JSONResponse({'detail':'Bara ägaren kan se diagnostiken'},status_code=403)
    import snapshot_status
    try:
        with ENGINE.connect() as connection:
            return {'ok':True,'status':snapshot_status.read(connection)}
    except Exception:
        return {'ok':True,'status':{'state':'unknown','fresh':False}}


@app.get("/api/hot-water-shadow-status")
def api_hot_water_shadow_status(request: Request):
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    import hot_water_monitor
    import house_config
    unknown = {"state": "unknown", "fresh": False, "control_ready": False}
    try:
        hp = house_config.load_house_config(HOUSE_CONFIG_FILE).get("heat_pump") or {}
        enabled = hp.get("enabled") is True and (hp.get("hot_water_shadow") or {}).get("enabled") is True
    except Exception:
        return {"ok": True, "enabled": None, "status": unknown}
    if not enabled:
        return {"ok": True, "enabled": False, "status": unknown}
    try:
        with ENGINE.connect() as connection:
            status = hot_water_monitor.read(connection)
        return {"ok": True, "enabled": True, "status": status}
    except Exception:
        return {"ok": True, "enabled": True, "status": unknown}


@app.get("/api/hot-water-control-status")
def api_hot_water_control_status(request: Request):
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    import hot_water_runtime
    import hot_water_status
    unknown = {"state": "unknown", "fresh": False}
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        mode = house_config.hot_water_mode(cfg)
        boost = hot_water_runtime.selected(cfg)
    except Exception:
        return {"ok": True, "enabled": None, "mode": None, "boost_enabled": None, "status": unknown}
    if mode == "pump":
        # Varmvatten styrs via pumpens börvärden — inte "av/okänt".
        return {"ok": True, "enabled": True, "mode": "pump", "boost_enabled": False,
                "status": {"state": "pump_controlled", "fresh": True,
                           "text": "Styrs via värmepumpens börvärden; boost gäller bara Nibe lokalt"}}
    if not boost:
        return {"ok": True, "enabled": False, "mode": mode, "boost_enabled": False, "status": unknown}
    try:
        with ENGINE.connect() as connection:
            status = hot_water_status.read(connection)
        return {"ok": True, "enabled": True, "mode": "boost", "boost_enabled": True, "status": status}
    except Exception:
        return {"ok": True, "enabled": True, "mode": "boost", "boost_enabled": True, "status": unknown}


@app.get("/api/smart-plug-status")
def api_smart_plug_status(request: Request):
    """#217: read-only status/besparing för inskrivna smarta kontakter (smartbox/smart_plug_status.py).

    Bara ägaren: entitetsnamn och trösklar är husets egna inställningar.
    Kortet visas bara när policyn faktiskt har inskrivna enheter; en ogiltig
    konfiguration stänger policyn (se loggen) och räknas som avstängd här.
    """
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    import smart_plug_history
    import smart_plug_status
    import smart_plugs
    unknown = {"state": "unknown", "fresh": False, "shadow": False, "devices": [],
               "totals": {"devices": 0, "held_off": 0, "paused": 0,
                          "avoided_kwh": 0.0, "avoided_money": 0.0}}
    no_history = smart_plug_history.empty()
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE).get("smart_plugs")
    except Exception:
        return {"ok": True, "enabled": None, "status": unknown, "history": no_history}
    try:
        enabled = bool(smart_plugs.Controller(cfg).devices)
    except Exception:
        enabled = False
    if not enabled:
        return {"ok": True, "enabled": False, "status": unknown, "history": no_history}
    try:
        with ENGINE.connect() as connection:
            status = smart_plug_status.read(connection)
            history = smart_plug_history.read(connection)
        return {"ok": True, "enabled": True, "status": status, "history": history}
    except Exception:
        return {"ok": True, "enabled": True, "status": unknown, "history": no_history}


@app.get("/api/control-journal")
def api_control_journal(back: int = 1):
    """Höll vi planen? Per enhet för ett dygn (0 = idag, 1 = igår), smartbox/control_journal.py - samma i appen och webben."""
    import control_journal
    back = max(0, min(29, int(back)))
    with ENGINE.connect() as c:
        return {"ok": True, "back": back, "devices": control_journal.day_summary(c, back)}


@app.get("/api/support-quarters")
def api_support_quarters(back: int = 1):
    """#386: felsökning per kvart - beställt mot uppmätt per enhet, pris, uppmätt energi och täckning (bara läsning)."""
    import support_view
    back = max(0, min(29, int(back)))
    with ENGINE.connect() as c:
        return {"ok": True, "back": back, "rows": support_view.load(c, back)}


@app.get("/api/control-alerts")
async def control_alerts():
    """Enheter som inte gör det EnergyWizard säger åt dem (smartbox/control_alerts.py, samma som appen) - visas överst."""
    import control_alerts as _ca
    with ENGINE.connect() as c:
        try:
            rows = c.execute(text("SELECT device, mode FROM overrides WHERE device IN ('battery_follow', 'ev_hold', 'ev_in_meter')")).all()
        except Exception:
            rows = []
    return {"ok": True, "alerts": _ca.build({r[0]: r[1] for r in rows})}


@app.get("/api/capacity-tariff")
async def capacity_tariff_get():
    """Effektavgift efter månadens högsta timmar (#141): inställningen och läget just nu (smartbox/capacity_tariff.py)."""
    import capacity_tariff
    from datetime import datetime
    cfg = ew_settings.get("capacity_tariff") or {}
    with ENGINE.connect() as c:
        rows = c.execute(text(local_sql("""SELECT (h AT TIME ZONE __EW_TIMEZONE__)::date, EXTRACT(hour FROM h AT TIME ZONE __EW_TIMEZONE__)::int, kw FROM (
                                   SELECT date_trunc('hour', timestamp) h, avg(GREATEST(net_power, 0)) / 1000.0 kw FROM sensor_log
                                   WHERE timestamp >= date_trunc('month', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__
                                     AND timestamp < date_trunc('hour', now()) GROUP BY 1) x"""))).fetchall()
    nw = cfg.get("night_weight", 1.0)
    peaks = capacity_tariff.weigh([(d, int(h), float(k or 0)) for d, h, k in rows], nw)
    from local_sql import installation_timezone
    loc = datetime.now(installation_timezone())            # installationens tid, inte en fast tidszon
    today = loc.date()
    n, distinct = int(cfg.get("top_n") or 3), cfg.get("distinct_days", True) is not False
    lim, info = capacity_tariff.limit_kw(peaks, today, n, distinct, cfg.get("steps"), cfg.get("target_kw"),
                                         weight_now=capacity_tariff.hour_weight(loc.hour, nw))
    top = capacity_tariff.top_hours(peaks, n, distinct)
    return {"ok": True, "enabled": bool(cfg.get("enabled")), "top_n": n, "distinct_days": distinct, "night_weight": nw,
            "steps": cfg.get("steps") or capacity_tariff.DEFAULT_STEPS, "target_kw": cfg.get("target_kw"),
            "status": {**info, "top_days": [[str(d), round(k, 2)] for d, k in top]}}


@app.post("/api/capacity-tariff")
async def capacity_tariff_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra effektavgiften"}, status_code=403)
    b = await request.json()
    try:
        steps = sorted({float(str(x).replace(",", ".")) for x in (b.get("steps") or []) if str(x).strip()})
        n = max(1, min(10, int(b.get("top_n") or 3)))
        target = float(str(b.get("target_kw")).replace(",", ".")) if b.get("target_kw") not in (None, "") else None
        nw_raw = b.get("night_weight_pct")
        night_weight = 1.0 if nw_raw in (None, "") else float(str(nw_raw).replace(",", ".")) / 100.0
    except (TypeError, ValueError):
        return JSONResponse({"error": "Ogiltigt värde"}, status_code=400)
    if not 0.0 <= night_weight <= 1.0:
        return JSONResponse({"error": "Natten ska räknas som 0-100 % av effekten"}, status_code=400)
    if steps and (steps[0] <= 0 or len(steps) > 20):
        return JSONResponse({"error": "Trappstegen ska vara positiva kW-värden"}, status_code=400)
    ew_settings.update(capacity_tariff={"enabled": bool(b.get("enabled")), "top_n": n, "distinct_days": b.get("distinct_days", True) is not False,
                                        "steps": steps or None, "target_kw": target, "night_weight": round(night_weight, 4)})
    return {"ok": True, "message": "Sparat"}


@app.get("/api/support-diag")
async def support_diag_get():
    """#227: felsökningsutdrag vid fel — på som standard, kan stängas av."""
    import support_bundle
    return {"ok": True, "enabled": support_bundle.enabled()}


@app.post("/api/support-diag")
async def support_diag_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra felsökningsutdrag"}, status_code=403)
    import support_bundle
    body = await request.json()
    support_bundle.set_enabled(bool(body.get("enabled")))
    return {"ok": True, "enabled": support_bundle.enabled(), "message": "Sparat"}


@app.get("/api/genomlysning")
async def genomlysning_get():
    """#986: anonym felrapportering — på/av och exakt nästa rapport (utan id, nyckel och signatur)."""
    import ew_settings
    import genomlysning
    st = ew_settings.load()
    return {"ok": True, "enabled": genomlysning.enabled(st), "shown": genomlysning.shown(st),
            "payload": genomlysning.preview(st), "last_sent": st.get("genomlysning_last_sent"),
            "retention_days": genomlysning.RETENTION_DAYS}


@app.post("/api/genomlysning")
async def genomlysning_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra felrapporteringen"}, status_code=403)
    import genomlysning
    body = await request.json()
    genomlysning.set_enabled(bool(body.get("enabled")))
    if body.get("enabled"):
        genomlysning.mark_shown()          # påslaget i kortet där innehållet visas
    return {"ok": True, "enabled": genomlysning.enabled(), "message": "Sparat"}


@app.post("/api/genomlysning/seen")
async def genomlysning_seen():
    """Kortet med exakt innehåll har visats. Först därefter får motorn skicka."""
    import genomlysning
    genomlysning.mark_shown()
    return {"ok": True}


def _notify_categories():
    """#984: kategorier för utrustning huset inte har märks present:false."""
    import notify_prefs
    try:
        present = house_config.equipment_present(house_config.load_house_config(HOUSE_CONFIG_FILE))
    except Exception:
        present = {}
    by_key = {"elbil": present.get("ev", True), "batteri": present.get("battery", True),
              "sol": present.get("solar", True), "varmepump": present.get("heat_pump", True),
              "tillsats": present.get("heat_pump", True), "hgw": present.get("heat_pump", True),
              "spabad": present.get("spa", True), "lampor": present.get("lamps", True)}
    return [{**c, "present": by_key.get(c["key"], True)} for c in notify_prefs.listing()]


@app.get("/api/notify-prefs")
async def notify_prefs_get():
    """Notiskategorierna och om de är på (smartbox/notify_prefs.py) - alla notiser går att stänga av."""
    return {"ok": True, "categories": _notify_categories()}


@app.post("/api/notify-prefs")
async def notify_prefs_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra notiserna"}, status_code=403)
    import notify_prefs
    on = (await request.json()).get("on") or {}
    off = [k for k in notify_prefs.KEYS if on.get(k) is False or (k not in on and k in notify_prefs.disabled())]
    notify_prefs.set_disabled(off)
    return {"ok": True, "categories": _notify_categories(), "message": "Sparat"}


# ---- Givare (2026-11-04): innegivare, utegivare och fukt väljs av användaren - inget är hårdkodat --------------------
_INDOOR_HINT = re.compile(r"inne|inomhus|vardagsrum|sovrum|kök|kok|hall|kontor|living|bedroom|kitchen|room|rum|indoor|matter|zigbee|aqara|timmerflotte|esp|tempsensor|temperaturgivare", re.I)
_OUTDOOR_HINT = re.compile(r"\bute\b|utomhus|outdoor|outside|ute_|_ute", re.I)
_NOT_ROOM = re.compile(r"cpu|processor|battery|batteri|tesla|leaf|car|bil|inverter|växelriktare|framledning|retur|forward|return|"
                       r"brine|köldbärare|varmvatten|hot ?water|dhw|spa|pool|bad|tank|frys|kyl|freezer|fridge|motor|chip|disk|nas|router|"
                       r"compressor|kompressor|wled|esp32 internal|board|matkällare|tvättstuga|garage|uterum|förråd|källare|"
                       r"verisure|rökdetektor|rokdetektor|brandvarnare|smoke|fire ?alarm", re.I)
_SMOKE_HINT = re.compile(r"verisure|rökdetektor|rokdetektor|brandvarnare|smoke|fire ?alarm", re.I)


@app.get("/api/sensors")
async def sensors_get(request: Request):
    """Temperatur- och fuktgivare i Home Assistant med förslag (innegivare, utegivare), plus nuvarande val."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    try:
        r = requests.get(f"{homeassistant._BASE}/states", headers=homeassistant._HEADERS, timeout=20, verify=homeassistant._VERIFY)
        r.raise_for_status()
        states = r.json()
    except Exception as e:
        return {"ok": False, "error": "Kunde inte läsa Home Assistant"}
    temps, hums = [], []
    for st in states:
        e, a = st.get("entity_id", ""), st.get("attributes") or {}
        if not e.startswith("sensor.") or homeassistant.is_own_entity(e):
            continue                 # EnergyWizards egna publicerade sensorer (t.ex. sensor.smartbox_inomhustemp) är inga mätvärden
        name = a.get("friendly_name") or e
        try:
            val = float(st.get("state"))
        except (TypeError, ValueError):
            val = None
        dc, unit = a.get("device_class"), a.get("unit_of_measurement")
        text_ = f"{e} {name}"
        if dc == "temperature" or unit in ("°C", "°F"):
            room = bool(_INDOOR_HINT.search(text_)) and not _NOT_ROOM.search(text_) and not _OUTDOOR_HINT.search(text_)
            suggest = room and val is not None and 10 <= val <= 30
            # Varför en givare inte föreslås ska aldrig vara tyst.
            reason = None if suggest else ("smoke" if _SMOKE_HINT.search(text_)
                                           else "not_room" if _NOT_ROOM.search(text_)
                                           else "outdoor" if _OUTDOOR_HINT.search(text_)
                                           else "value" if val is None or not 10 <= val <= 30
                                           else "no_hint")
            temps.append({"entity": e, "name": name, "value": val, "suggest_indoor": suggest,
                          "suggest_reason": reason,
                          "suggest_outdoor": bool(_OUTDOOR_HINT.search(text_)) and not _NOT_ROOM.search(text_)})
        elif dc == "humidity" or (unit == "%" and re.search(r"humid|fukt", text_, re.I)):
            hums.append({"entity": e, "name": name, "value": val})
    temps.sort(key=lambda x: (not x["suggest_indoor"], not x["suggest_outdoor"], x["name"].lower()))
    hums.sort(key=lambda x: x["name"].lower())
    return {"ok": True, "temperatures": temps, "humidities": hums, "selected": homeassistant.sensor_config()}


@app.post("/api/sensors")
async def sensors_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra givare"}, status_code=403)
    body = await request.json()
    ent_ok = lambda x: isinstance(x, str) and re.fullmatch(r"sensor\.[a-z0-9_]+", x)
    old = {s.get("entity"): s for s in (homeassistant.sensor_config().get("indoor") or []) if isinstance(s, dict)}
    used, indoor = set(), []
    for item in (body.get("indoor") or [])[:12]:
        e = item.get("entity")
        if not ent_ok(e):
            return JSONResponse({"error": f"Ogiltig givare: {e}"}, status_code=400)
        if homeassistant.is_outdoor_sensor(e, item.get("label"), body.get("outdoor")):     # issue #149
            return JSONResponse({"error": f"{item.get('label') or e} är en utegivare och kan inte räknas in i innetemperaturen. "
                                          "Välj den som utegivare längst ner i stället."}, status_code=400)
        prev = old.get(e, {})
        key = prev.get("key")
        if not key or key in used:                       # behåll nyckeln (loggkolumnen) för givare som redan var valda
            n = 1
            while f"in_{n}" in used or any(s.get("key") == f"in_{n}" for s in old.values() if s.get("entity") != e):
                n += 1
            key = f"in_{n}"
        used.add(key)
        s = {"key": key, "entity": e, "label": str(item.get("label") or prev.get("label") or e)[:60]}
        if ent_ok(item.get("humidity")):
            s["humidity"] = item["humidity"]
        try:
            off = float(str(item.get("offset") or 0).replace(",", "."))
        except ValueError:
            return JSONResponse({"error": "Ogiltig korrigering"}, status_code=400)
        if not -5 <= off <= 5:
            return JSONResponse({"error": "Korrigeringen ska vara mellan -5 och 5 °C"}, status_code=400)
        if off:
            s["offset"] = off
        if prev.get("esphome_ip"):
            s["esphome_ip"] = prev["esphome_ip"]
        indoor.append(s)
    outdoor = body.get("outdoor")
    if outdoor and not ent_ok(outdoor):
        return JSONResponse({"error": "Ogiltig utegivare"}, status_code=400)
    ew_settings.update(sensors={"indoor": indoor, **({"outdoor": outdoor} if outdoor else {})})
    return {"ok": True, "message": "Sparat - motorn använder givarna från nästa varv."}


@app.post("/api/price-source")
async def price_source_set(request: Request):
    """Väljer prissensor i HA (tom = standard: elprisetjustnu.se i Sverige) och om priset i den är inklusive moms."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra priskällan"}, status_code=403)
    body = await request.json()
    ent = str(body.get("ha_entity") or "").strip()
    if ent and not re.fullmatch(r"(sensor|event)\.[a-z0-9_]+", ent):
        return JSONResponse({"error": "Ogiltig entitet"}, status_code=400)
    import nordpool
    mode = str(body.get("final", "auto")).lower()
    if mode not in ("auto", "true", "false"):
        return JSONResponse({"error": "Invalid price finality"}, status_code=400)
    current = str(body.get("current_entity") or "").strip()
    if current and not re.fullmatch(r"sensor\.[a-z0-9_]+", current):
        return JSONResponse({"error": "Invalid current price entity"}, status_code=400)
    ew_settings.update(price_ha_entity=ent or None, price_includes_vat=bool(body.get("includes_vat", nordpool.cost_settings()["country"] != "CZ")),
                       price_final=mode, price_current_entity=current or None)

    return {"ok": True}


@app.post("/api/price-settings")
async def price_settings_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra elpris och avgifter"}, status_code=403)
    import nordpool
    body = await request.json()
    from price_options import extended_price_options, validate_result
    try:
        upd = extended_price_options(body)
        if body.get("buy_mode") == "hdo" and body.get("hdo_price_source") == "ha":
            from distribution_tariff import prices_for
            rates = prices_for(upd["price_hdo_entity"])
            if rates is None:
                raise ValueError("ČEZ HDO saknar giltiga priser för NT och VT. Ange priserna manuellt eller konfigurera dem i integrationen.")
            upd.update(price_buy_nt=rates[0], price_buy_vt=rates[1])
    except ValueError as exc:
        return JSONResponse({"error": validation_message(exc)}, status_code=400)
    country = str(body.get("country") or "SE").upper()
    _current = nordpool.cost_settings()
    # #1085: husets eget land ärvt från HA (t.ex. NZ) får sparas som det är även
    # utan färdig profil; andra okända länder avvisas som förut.
    if country not in nordpool.COUNTRIES and country != _current.get("country"):
        return JSONResponse({"error": "Okänt land"}, status_code=400)
    upd["price_country"] = country
    if country != _current.get("country") and country in nordpool.COUNTRIES:
        # Valutan följer landet: en valuta ärvd från HA (A$ i Perth) ska inte
        # ligga kvar och märka priserna efter ett landbyte i Inställningar.
        upd["price_currency"] = nordpool.COUNTRIES[country]["currency"]
    if "timezone" in body:
        tz = str(body.get("timezone") or nordpool.COUNTRIES.get(country, {}).get("timezone", "Europe/Stockholm"))
        try:
            zoneinfo.ZoneInfo(tz)
        except (ValueError, zoneinfo.ZoneInfoNotFoundError):
            return JSONResponse({"error": "Invalid timezone"}, status_code=400)
        upd["price_timezone"] = tz
    area = str(body.get("area") or "").upper()
    _areas = nordpool.COUNTRIES.get(country, {}).get("areas") or ([area] if area else [""])
    upd["price_area"] = area if area in _areas else _areas[0]
    for key, field, lo, hi in (("price_vat_pct", "vat_pct", 0, 50), ("price_buy_extra", "buy_extra", -50, 50), ("price_sell_extra", "sell_extra", -50, 50)):
        v = body.get(field)
        if v in (None, ""):
            upd[key] = None                     # tomt = landets standard
            continue
        try:
            v = float(str(v).replace(",", "."))
        except ValueError:
            return JSONResponse({"error": f"Ogiltigt värde: {field}"}, status_code=400)
        if not lo <= v <= hi:
            return JSONResponse({"error": f"{field} utanför rimligt intervall"}, status_code=400)
        upd[key] = v
    for field in ("sell_factor", "sell_negative_factor"):
        if field not in body:
            continue  # Older clients must preserve existing contract factors.
        value = body[field]
        if value in (None, ""):
            upd["price_" + field] = None
            continue
        try:
            if isinstance(value, bool):
                raise ValueError()
            value = float(str(value).replace(",", "."))
            if not 0 <= value <= 10:
                raise ValueError()
        except (TypeError, ValueError):
            return JSONResponse({"error": "Ogiltig faktor för såld el"}, status_code=400)
        upd["price_" + field] = value
    if "sell_extra_schedule" in body:    # datumstyrd nätnytta (#965); äldre klienter rör den inte
        try:
            sched = nordpool.parse_sell_extra_schedule(body.get("sell_extra_schedule"), strict=True)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        upd["price_sell_extra_schedule"] = sched or None
    upd["price_sell_vat"] = bool(body.get("sell_vat"))
    # Tidstariff (issue #98): tillägg under höglasttid. Tomt/0 = ingen.
    if "tou_extra" in body:
        v = body.get("tou_extra")
        try:
            v = 0.0 if v in (None, "") else float(str(v).replace(",", "."))
        except ValueError:
            return JSONResponse({"error": "Ogiltigt värde: tou_extra"}, status_code=400)
        if not 0 <= v <= 50:
            return JSONResponse({"error": "tou_extra utanför rimligt intervall"}, status_code=400)
        upd["price_tou_extra"] = v or None
        for key, field, lo, hi in (("price_tou_hours", "tou_hours", 0, 24), ("price_tou_months", "tou_months", 1, 12)):
            raw = str(body.get(field) or "").replace("–", "-").replace(" ", "")
            m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", raw)
            if not m or not all(lo <= int(x) <= hi for x in m.groups()):
                return JSONResponse({"error": f"Ogiltigt intervall: {field} (t.ex. {'6-22' if field == 'tou_hours' else '11-3'})"}, status_code=400)
            upd[key] = f"{int(m.group(1))}-{int(m.group(2))}"
        upd["price_tou_weekdays"] = bool(body.get("tou_weekdays", True))
    if "power_high" in body:                         # #180: effekttariffens höglasttid
        ph = body.get("power_high") or {}
        choice = str(ph.get("choice") or "")
        if choice == "egen":
            for key, field, lo, hi in (("power_high_hours", "hours", 0, 24), ("power_high_months", "months", 1, 12)):
                raw = str(ph.get(field) or "").replace("–", "-").replace(" ", "")
                m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", raw)
                if not m or not all(lo <= int(x) <= hi for x in m.groups()):
                    return JSONResponse({"error": f"Ogiltigt intervall för effekttariffen: {field} (t.ex. {'7-20' if field == 'hours' else '11-3'})"}, status_code=400)
                upd[key] = f"{int(m.group(1))}-{int(m.group(2))}"
            upd["power_high_enabled"] = True
            upd["power_high_weekdays"] = bool(ph.get("weekdays", True))
        elif choice == "av":
            upd["power_high_enabled"] = False
        else:                                        # tidstariffens tider / standard: inget eget val sparat
            upd.update(power_high_enabled=None, power_high_hours=None, power_high_months=None, power_high_weekdays=None)
    if "ha_entity" in body:
        ent = str(body.get("ha_entity") or "").strip()
        upd["price_ha_entity"] = ent if re.fullmatch(r"(sensor|event)\.[a-z0-9_]+", ent) else None
    # #1085: 33 när 0,33 menas - samma koll på avgiftsfälten som på fasta priser, annars
    # kan 33 A$/kWh i avgift sparas tyst och förstöra alla kostnader. confirm_high=True
    # (äldre klienter) bekräftar allt; en lista bekräftar bara de fält användaren svarat på,
    # så ett "nej" på ett fält aldrig släpper igenom ett annat orimligt fält.
    _confirm = body.get("confirm_high")
    _confirmed = None if _confirm is True else set(_confirm) if isinstance(_confirm, list) else set()
    if _confirmed is not None:
        _cur = nordpool.cost_settings()
        currency = str(body.get("currency") or (_cur.get("currency") if country == _cur.get("country")
                                                else nordpool.COUNTRIES.get(country, {}).get("currency")) or "")
        for field in ("buy_fixed", "sell_fixed", "buy_extra", "sell_extra", "tou_extra",
                      "distribution_nt", "distribution_vt", "buy_nt", "buy_vt"):
            if field in _confirmed:
                continue
            guess = nordpool.implausible_price(upd.get("price_" + field), currency)
            if guess is not None:
                return JSONResponse({"error": "Priset är ovanligt högt för valutan. Skrev du cent eller öre i stället för hela valutan?",
                                     "field": field, "value": upd["price_" + field], "suggest": guess}, status_code=400)
    try:
        validate_result(nordpool.cost_settings(), upd)
    except ValueError as exc:
        return JSONResponse({"error": validation_message(exc)}, status_code=400)
    # Veckokoll 2026-12-30 punkt 1, rotorsaken: formuläret är
    # förifyllt med landets standardvärde, så ett Spara av vilken
    # anledning som helst skrev standardvärdet som explicit val.
    # Exakt standardvärde lagras nu som "inget inskrivet" tills
    # ägaren bekräftat det i bekräftelsekortet ("Detta är mitt
    # avtal"). Effektivt värde är detsamma.
    import confirm_defaults
    _preset = nordpool.COUNTRIES.get(country, {})
    upd = confirm_defaults.strip_copied_standard(
        upd, _preset.get("buy_extra", 0.0), _preset.get("sell_extra", 0.0),
        has_sell_schedule=bool(upd.get("price_sell_extra_schedule")
                               or ew_settings.get("price_sell_extra_schedule")),
        buy_env_set=bool(os.environ.get("PRICE_BUY_EXTRA", "").strip()),
        sell_env_set=bool(os.environ.get("PRICE_SELL_EXTRA", "").strip()))
    ew_settings.update(**upd)
    return {"ok": True}


def _hidden_pages(cfg: dict) -> set:
    """#161: flikar för utrustning som installationen inte har döljs (en tom Spabad-flik ser trasig ut), plus de man
    själv valt att dölja (ui.hidden_tabs i house_config.yaml). Översikt, Inställningar och System döljs aldrig."""
    # #984: tomma skal (enabled utan innehåll) räknas inte som utrustning.
    present = house_config.equipment_present(cfg)
    hidden = set()
    if not present["spa"]:
        hidden.add("spabad")
    if not present["ev"]:
        hidden.add("elbil")
    if not present["heat_pump"]:
        hidden.add("varmepump")
    if not present["solar"] and not present["battery"]:  # Solceller-fliken visar även husbatteriet
        hidden.add("solceller")
    extra = (cfg.get("ui") or {}).get("hidden_tabs") or []
    if isinstance(extra, list):
        hidden |= {str(x) for x in extra}
    return hidden - {"oversikt", "app", "installningar", "system"}


def _running_version():
    import update_check
    return update_check.running_version()


@app.get("/api/me")
async def me(request: Request):
    role, user = AUTH.session(request)
    import nordpool
    c = nordpool.cost_settings()
    # Flottkonto: en enda sida — Installationer. Inte ägarens Översikt/Elbil/m.m.
    if _is_fleet_admin(role, user):
        return {"role": role, "user": user, "pages": [INSTALLS_PAGE], "mode": "fleet",
                "default_page": "installationer",
                "currency": c["currency"], "currency_symbol": c["symbol"],
            "timezone": str(installation_timezone())}
    try:
        hidden = _hidden_pages(house_config.load_house_config(HOUSE_CONFIG_FILE))
    except Exception:
        hidden = set()                                    # ingen/trasig installation: visa allt
    pages = [p for p in PAGES if p["built"] and p["id"] not in hidden]
    if _can_view_installs(role, user):               # owner på utvecklarservern
        pages.insert(len(pages) - 1, INSTALLS_PAGE)
    return {"role": role, "user": user, "pages": pages, "mode": "house",
            "default_page": "oversikt",
            "version": _running_version(),
            "house_id": __import__("telemetry").house_hash({}, create=False),
            "currency": c["currency"], "currency_symbol": c["symbol"],
            "timezone": str(installation_timezone())}


# Husbildens variant (bara E/F på dator; G är mobilens automatiska lista) + paus sparas per användare
# i config (ew_settings), så valet följer användaren mellan webbläsare. Gamla A-D-val och okända
# värden landar på F Raka ledningar, som är standard i webbläsaren (Emil 2026-12-21).
# Sparat eget val (E eller F) vinner alltid över standarden.
HOUSE_VARIANTS = ("e", "f")
OVERSIKT_BLOCKS = ("kpis", "savings", "house_plan", "runs", "devices")


def _clean_oversikt_order(raw) -> list[str]:
    seen: list[str] = []
    for k in (raw if isinstance(raw, list) else []):
        if isinstance(k, str) and k in OVERSIKT_BLOCKS and k not in seen:
            seen.append(k)
    for k in OVERSIKT_BLOCKS:
        if k not in seen:
            seen.append(k)
    return seen


def _clean_oversikt_hidden(raw) -> list[str]:
    out: list[str] = []
    for k in (raw if isinstance(raw, list) else []):
        if isinstance(k, str) and k in OVERSIKT_BLOCKS and k not in out:
            out.append(k)
    return out


def _ui_pref_key(request: Request) -> str:
    role, user = AUTH.session(request)
    return str(user or role or "owner")


@app.get("/api/ui-prefs")
async def api_ui_prefs(request: Request):
    prefs = ew_settings.get("ui_prefs") or {}
    mine = prefs.get(_ui_pref_key(request)) or {}
    variant = mine.get("house_variant") if mine.get("house_variant") in HOUSE_VARIANTS else "f"
    return {
        "ok": True,
        "house_variant": variant,
        "house_paused": bool(mine.get("house_paused")),
        "oversikt_order": _clean_oversikt_order(mine.get("oversikt_order")),
        "oversikt_hidden": _clean_oversikt_hidden(mine.get("oversikt_hidden")),
    }


@app.post("/api/ui-prefs")
async def api_ui_prefs_save(request: Request):
    role, _user = AUTH.session(request)
    if not role:
        return JSONResponse({"detail": "Logga in först"}, status_code=401)
    body = await request.json()
    prefs = dict(ew_settings.get("ui_prefs") or {})
    key = _ui_pref_key(request)
    prev = dict(prefs.get(key) or {})
    if "house_variant" in body:
        variant = body.get("house_variant")
        if variant not in HOUSE_VARIANTS:
            return JSONResponse({"detail": "house_variant ska vara e eller f"}, status_code=400)
    else:
        variant = prev.get("house_variant") if prev.get("house_variant") in HOUSE_VARIANTS else "f"
    paused = bool(body["house_paused"]) if "house_paused" in body else bool(prev.get("house_paused"))
    order = _clean_oversikt_order(body["oversikt_order"] if "oversikt_order" in body else prev.get("oversikt_order"))
    hidden = _clean_oversikt_hidden(body["oversikt_hidden"] if "oversikt_hidden" in body else prev.get("oversikt_hidden"))
    saved = {
        "house_variant": variant,
        "house_paused": paused,
        "oversikt_order": order,
        "oversikt_hidden": hidden,
    }
    prefs[key] = saved
    ew_settings.update(ui_prefs=prefs)
    return {"ok": True, **saved}


@app.get("/api/ping")
async def ping():
    """Bevisar att databaskopplingen fungerar - samma ENGINE-mönster som ewapp/smartbox."""
    with ENGINE.connect() as c:
        c.exec_driver_sql("SELECT 1")
    return {"ok": True, "ts": int(time.time())}


def _n(v, default=None):
    """None/NaN-säker talkonvertering - sensor_log har gott om NULL/NaN."""
    try:
        f = float(v)
        return default if math.isnan(f) else f
    except (TypeError, ValueError):
        return default


def _is_high_load_time(dt):
    """Effekttariffens höglasttid ur inställningarna (#180), samma som motorn (nordpool.is_high_load_time)."""
    import nordpool
    return nordpool.is_high_load_time(dt)


def _comfort_band(cfg) -> tuple:
    """Komfortbandet som motorn styr mot (#884, samma regel som smartbox/settings):
    golvet som lagrat (standard 19 °C), taket aldrig under billigt + 1 °C."""
    lo = _n(cfg.get("indoor_min"), 19.0)
    hi = _n(cfg.get("indoor_max"), 22.5)
    cheap = _n(cfg.get("temp_cheap"), 22.0)
    return lo, max(hi, cheap + 1.0)


def _effective_temp_pair(cfg) -> tuple:
    """(billigt, dyrt) som motorn styr mot (samma regel som
    smartbox/settings.effective_temp_pair): lagrat omvänt par visas klampat."""
    cheap = _n(cfg.get("temp_cheap"), 22.0)
    expensive = _n(cfg.get("temp_expensive"), 20.0)
    return cheap, (cheap - 0.5 if expensive >= cheap else expensive)


def _temp_target(conn, mode: str) -> float:
    row = conn.execute(text("SELECT temp_cheap, temp_expensive FROM system_settings WHERE id = 1")).fetchone()
    cheap, expensive = _effective_temp_pair(
        {"temp_cheap": row[0], "temp_expensive": row[1]} if row else {})
    return cheap if mode == "CHEAP" else expensive


def shown_indoor_target(logged, fallback):
    """Översiktens mål är börvärdet motorn beställde (target_room_temp), inte billig/dyr-inställningen.

    #517: inställningen vid dyr el var 21 °C medan rumsåterkopplingen hade beställt 17,5 °C. Kortet
    visade 21, så det såg ut som att sparläget inte sänkte värmen fast pumpen fått ett lägre börvärde.
    """
    return logged if logged is not None else fallback


def _heat_battery(row) -> dict | None:
    """Varmvattenberedaren som ett termiskt batteri: laddnivå = var water_temp ligger
    mellan husets EGNA aktuella golv (water_start_temp) och tak (water_setpoint) -
    samma gränser gpm.py Prio 4.5 redan styr mot, inte hårdkodade konstanter."""
    water_temp = _n(row.get("water_temp"))
    floor = _n(row.get("water_start_temp"))
    ceiling = _n(row.get("water_setpoint"))
    if water_temp is None or floor is None or ceiling is None or ceiling <= floor:
        return None
    charge_pct = max(0.0, min(100.0, (water_temp - floor) / (ceiling - floor) * 100.0))
    compressor_running = bool(row.get("compressor_running"))
    if compressor_running:
        status = "Laddar"
    elif charge_pct >= 95:
        status = "Vilar"
    else:
        status = "Tömmer"
    return {"charge_pct": round(charge_pct, 0), "status": status, "water_temp": water_temp, "floor": floor, "ceiling": ceiling}


def _hot_water(row) -> dict:
    """#945: varmvattengivarna var för sig (BT5 startgivare, BT6 laddning, BT7 topp) och
    start/stopp-BÖRVÄRDENA var för sig. BT5 är en temperaturgivare, aldrig startbörvärdet -
    laddnivån (_heat_battery) räknas bara när riktiga börvärden loggats."""
    return {"bt5": _n(row.get("water_temp_start_sensor")), "bt6": _n(row.get("water_temp_mid")),
            "bt7": _n(row.get("water_temp_top")), "start_setpoint": _n(row.get("water_start_temp")),
            "stop_setpoint": _n(row.get("water_setpoint"))}


@app.get("/api/overview")
def overview(request: Request):
    """Fas B, sida 1 (Översikt): beslutsbanner + de åtta nyckeltalen, portade från
    smartdashboard/app.py:s page_overview() (samma SQL, samma fält - bara flyttat
    bakom ett JSON-API istället för Streamlit-rendering)."""
    with ENGINE.connect() as c:
        row = c.execute(text(
            local_sql("SELECT *, timestamp AT TIME ZONE __EW_TIMEZONE__ AS sthlm_time FROM sensor_log ORDER BY timestamp DESC LIMIT 1")
        )).mappings().first()
        price_hist = c.execute(text(
            "SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= now() - interval '24 hours' ORDER BY time_start"
        )).fetchall()
        if row is None:
            # #1020: mätare + pris räcker för en meningsfull översikt direkt,
            # även innan motorn loggat första minuten. Saknade delar märks
            # ärligt och kompletteras senare - de blockerar aldrig huset.
            import progressive
            prog = progressive.assess(_ev_house_cfg(), price_known=bool(price_hist))
            if prog["present"]:
                return {"ok": True, "no_log_yet": True, "progressive": prog,
                        "has_meter": "meter" in prog["present"],
                        "has_heat_pump": "heat_pump" in prog["present"],
                        "has_indoor_sensor": False,
                        "price": float(price_hist[-1][1]) if price_hist else None,
                        "price_24h": [{"t": r[0].isoformat(), "p": float(r[1])} for r in price_hist],
                        "onboarding_missing": _onboarding_missing(),
                        "ftw_problems": [], "planner_cloud": _planner_cloud_status()}
            return {"ok": False, "error": "Ingen data i sensor_log än",
                    "onboarding_missing": _onboarding_missing(),
                    "planner_cloud": _planner_cloud_status()}
        mode = str(row.get("active_mode") or "").upper()
        target_room = shown_indoor_target(_n(row.get("target_room_temp")), _temp_target(c, mode))
        ov = _overrides(c, ("heat", "hotwater", "pump_smart_mode"))
        cfg = _settings_row(c, ("temp_cheap", "temp_expensive", "indoor_min", "indoor_max", "legionella_days", "legionella_temp", "away_mode_enabled", "away_return_date", "away_target_temp"))
        leg_last = _legionella_last(c, cfg.get("legionella_temp"))
        duty_today = _pump_duty_today(c)
    is_high_load = _is_high_load_time(row["sthlm_time"])
    import nordpool
    import progressive
    high_load_source = nordpool.high_load_window()["source"]
    spot_price = _n(row.get("price"))

    return {
        "ok": True,
        "mode": mode,
        "heat_mode": ov.get("heat", "auto"), "hotwater_mode": ov.get("hotwater", "auto"),
        "has_spa": _house_parts()[1], "away": bool(cfg.get("away_mode_enabled")), "away_target": _n(cfg.get("away_target_temp")) or 15.0, "away_why": _away_why(ov), "away_hw_block": ew_settings.get("away_hw_block_status") if ew_settings else None, "away_return": (cfg["away_return_date"].astimezone(installation_timezone()).strftime("%Y-%m-%dT%H:%M") if cfg.get("away_return_date") else None),
        "temp_cheap": _effective_temp_pair(cfg)[0], "temp_expensive": _effective_temp_pair(cfg)[1],
        "indoor_min": _comfort_band(cfg)[0], "indoor_max": _comfort_band(cfg)[1],   # #884: bandet som gäller
        "legionella_days": _n(cfg.get("legionella_days")) or 14, "legionella_temp": _n(cfg.get("legionella_temp")) or 60.0,
        "legionella_last": leg_last.isoformat() if leg_last else None,
        "decision": row.get("active_decision") or "Utvärderar…",
        "decision_items": _json_list(row.get("decision_summary")),     # vad görs nu och varför, per enhet
        "price": spot_price,
        "total_purchase_price": nordpool.full_buy_cost(spot_price, row["timestamp"]) if spot_price is not None else None,
        "indoor_temp": _n(row.get("indoor_temp")),
        "rooms": [r for r in homeassistant.room_temps() if r["temp"] is not None],
        "indoor_target": target_room,
        "indoor_humidity": _n(row.get("indoor_humidity")),
        "outdoor_temp": _n(row.get("outdoor_temp")),
        "net_power_w": _n(row.get("net_power")),
        "pv_power_w": _n(row.get("pv_power_w")),
        "water_temp": _n(row.get("water_temp")),
        # Båda laddboxarna (ev_* = Nissans, ev_carport_* = Teslas) - förut bara den ena, så rutan visade
        # 0 kW medan Teslan laddade.
        "ev_power_kw": (None if row.get("ev_power_kw") is None and row.get("ev_carport_power_kw") is None
                        else round((_n(row.get("ev_power_kw")) or 0) + (_n(row.get("ev_carport_power_kw")) or 0), 2)),
        "is_high_load": is_high_load,
        # Visas bara för den som har en effekt- eller tidstariff inställd (#180: alla såg Jönköpings tider)
        "high_load_source": high_load_source,
        # FTW-enheter som inte svarar eller inte ger sol/batteri (#184-#186: tomma flikar utan förklaring)
        "ftw_problems": [s for s in (ew_settings.get("ftw_status") or [])
                         if isinstance(s, dict) and (not s.get("ok") or s.get("calibrating"))],
        "has_meter": _has_power_meter(),
        "has_heat_pump": _has_heat_pump(),
        "progressive": progressive.assess(
            _ev_house_cfg(), price_known=spot_price is not None,
            indoor_known=row.get("indoor_temp") is not None),
        "has_indoor_sensor": row.get("indoor_temp") is not None,
        "onboarding_missing": _onboarding_missing(
            has_indoor=row.get("indoor_temp") is not None),
        "next_step": _next_step(has_indoor=row.get("indoor_temp") is not None),
        "planner_cloud": _planner_cloud_status(),
        "sthlm_time": str(row["sthlm_time"]),
        "price_24h": [{"t": r[0].isoformat(), "p": float(r[1])} for r in price_hist],
        "heat_battery": _heat_battery(row),
        "hot_water": _hot_water(row),
        "pump": _pump_block(row, duty_today),
    }


_FUSE_PEAK_CACHE = {"at": 0.0, "peak_a": None}


def _fuse_peak_a():
    """Högsta uppmätta fasström 30 dygn (cachad 1 h; DB-frågan ska
    inte köras vid varje Översikt-laddning). None = okänt."""
    if time.time() - _FUSE_PEAK_CACHE["at"] < 3600:
        return _FUSE_PEAK_CACHE["peak_a"]
    peak = None
    try:
        import verification
        peak = verification.peak_phase_current_a()
    except Exception:
        peak = None
    _FUSE_PEAK_CACHE.update(at=time.time(), peak_a=peak)
    return peak


def _onboarding_missing(has_indoor=None):
    """Exakt vad som saknas för klar installation (onboarding_status.py),
    räknat live ur configen: kortet på Översikt försvinner av sig självt
    när saken är på plats. Fel ger None (okänt visas aldrig som klart).
    Säkringsraden bär storlekar + uppmätt topp så valet kan göras med
    ett tryck i kortet, inte bara inne i verifieringen (13 hus med
    obekräftad säkring 2026-12-25)."""
    try:
        import onboarding_status
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        settings = ew_settings.load()
        # Veckokoll 2026-12-30 punkt 1+2: pristillägget bekräftas i
        # samma kort som säkringen, med faktiskt värde. Prisdata
        # räknas live; fel i den delen ger bara ingen prisrad, aldrig
        # att hela kortet försvinner.
        try:
            import nordpool as _np
            cost = _np.cost_settings()
        except Exception:
            cost = None
        rows = onboarding_status.missing(cfg, settings,
                                         has_indoor=has_indoor, cost=cost)
        for row in rows:
            if row.get("id") == "sakring":
                import confirm_defaults
                import entity_health
                import verification
                peak = _fuse_peak_a()
                row["fuse"] = {
                    "a": (cfg.get("fuse") or {}).get("main_fuse_a"),
                    "sizes": list(verification.FUSE_SIZES_A),
                    "peak_a": peak,
                    "floor_a": entity_health.fuse_floor(peak),
                    # Tills storleken är vald räknar planen med högst
                    # taket — kortet säger det rakt ut.
                    "cap_a": confirm_defaults.UNCONFIRMED_FUSE_CAP_A,
                }
            if row.get("id") == "prisavtal" and cost:
                import price_contract
                st = price_contract.status(settings, cost)
                row["price"] = {
                    "buy_extra": cost.get("buy_extra"),
                    "sell_extra_base": cost.get("sell_extra_base",
                                                cost.get("sell_extra")),
                    "symbol": cost.get("symbol"),
                    "source": st.get("source"),
                }
        return rows
    except Exception:
        return None


@app.get("/api/onboarding-reminder")
async def api_onboarding_reminder(request: Request):
    """Påminnelse efter 1 dygn utan mål + auto-skanning ska köra eller ej.

    auto_scan: ingen utrustning sparad och ingen skanning körd än — då
    kör webben HA-skanningen själv vid öppning (läsande, ingen LAN-probe)
    i stället för att vänta på ett tryck som aldrig kommer.
    """
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    try:
        import funnel
        import onboarding_reminder
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        st = onboarding_reminder.status(cfg)
        scan = (funnel._load() or {}).get("last_scan")
        st["auto_scan"] = ("utrustning" in st["missing"]
                           and not (isinstance(scan, dict) and scan.get("at")))
        return {"ok": True, **st}
    except Exception:
        return {"ok": False, "due": False, "auto_scan": False}


@app.post("/api/onboarding-reminder/dismiss")
async def api_onboarding_reminder_dismiss(request: Request):
    """Ägaren avstår medvetet (t.ex. vill köra skuggläge): aldrig mer."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import onboarding_reminder
    onboarding_reminder.dismiss()
    return {"ok": True}


@app.post("/api/onboarding-reminder/reply")
async def api_onboarding_reminder_reply(request: Request):
    """Svarsrutan: användaren skriver sin utrustning/fråga, svaret går
    till Emil via befintlig supportväg med husreferens. Bara texten
    användaren själv skrev, sanerad som övriga supportmeddelanden,
    ingen logg bifogas."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import onboarding_reminder
    import telemetry
    try:
        body = await request.json()
    except Exception:
        body = {}
    message = str((body or {}).get("message") or "").strip()[:2000]
    if not message:
        return JSONResponse({"error": "Skriv något först"}, status_code=400)
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    try:
        st = onboarding_reminder.status(cfg)
        ref = telemetry.send_support_bundle(
            "", cfg, message=message,
            contact=str((body or {}).get("contact") or "")[:200],
            context=f"onboarding-reminder reason={st.get('reason') or '-'} "
                    f"missing={','.join(st.get('missing') or []) or '-'}",
            source="wd")
    except Exception:
        return JSONResponse({"error": "Kunde inte skicka svaret"},
                            status_code=502)
    onboarding_reminder.mark_sent()
    return {"ok": True, "ref": ref}


def _next_step(has_indoor=None):
    """Exakt nästa steg (veckokoll punkt 3): godkänn utrustning / slå på
    skarp / kör systemtest, räknat live. Fel ger None, aldrig ett gissat steg.
    Systemtest/verifiering bär vilka styrtester som faktiskt går att
    köra (och varför övriga inte går), så kortet aldrig lovar ett prov
    som inte finns för husets utrustning."""
    try:
        import funnel
        import onboarding_status
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        import planner_next_step
        step = onboarding_status.next_step(
            cfg, ew_settings.load(),
            funnel_steps=(funnel._load().get("steps") or {}),
            has_indoor=has_indoor,
            planner_waiting=planner_next_step.due())
        if step and step.get("id") == "connect_planner":
            planner_next_step.mark_shown()
        if step and step.get("id") in ("system_test", "verify_sharp"):
            tests = _system_test_tests()
            step["probe_tests"] = [t["label"] for t in tests
                                   if t.get("eligible")]
            step["probe_blocked"] = [t["reason"] for t in tests
                                     if not t.get("eligible")
                                     and t.get("reason")]
        return step
    except Exception:
        return None


def _has_power_meter():
    try:
        pm = (house_config.load_house_config(HOUSE_CONFIG_FILE) or {}).get("power_meter") or {}
        return bool(pm.get("entities") or pm.get("driver"))
    except Exception:
        return None


def _has_heat_pump():
    try:
        hp = (house_config.load_house_config(HOUSE_CONFIG_FILE) or {}).get("heat_pump") or {}
        return bool(hp.get("enabled"))
    except Exception:
        return None


def _pump_duty_today(conn):
    """#644: dagens kWh per läge. En minutrad är effekt i W, så summan delad med 60 000 är kWh.
    Saknas kolumnen (motorn skapar den vid start) visas ingen uppdelning."""
    try:
        row = conn.execute(text(local_sql("""
            SELECT coalesce(sum(compressor_power_w) FILTER (WHERE pump_duty = 'heat'), 0) / 60000.0,
                   coalesce(sum(compressor_power_w) FILTER (WHERE pump_duty = 'hot_water'), 0) / 60000.0,
                   coalesce(sum(compressor_power_w) FILTER (WHERE pump_duty = 'other'), 0) / 60000.0,
                   count(pump_duty)
            FROM sensor_log
            WHERE timestamp >= date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__
        """))).fetchone()
    except Exception:
        conn.rollback()
        return None
    if not row or not row[3]:
        return None
    return {"heat_kwh": round(float(row[0]), 2), "hot_water_kwh": round(float(row[1]), 2),
            "other_kwh": round(float(row[2]), 2)}


def _pump_block(row, duty_today=None):
    """Värmepumpens mätvärden för Värmepump-fliken. COP (uppmätt) = producerad värme / använd el senaste timmen ur pumpens
    egen energilogg (NIBE); den skattade COP:n (cop) räknas av motorn ur framledning och brinetemperatur."""
    produced, used = _n(row.get("heat_produced_kwh_1h")), _n(row.get("electric_used_kwh_1h"))
    return {"forward_temp": _n(row.get("forward_temp")), "return_temp": _n(row.get("return_temp")),
            "compressor_running": row.get("compressor_running"),
            "compressor_frequency_hz": _n(row.get("compressor_frequency_hz")),
            "compressor_power_w": _n(row.get("compressor_power_w")),
            "compressor_power_source": row.get("compressor_power_source") if row.get("compressor_power_source") in ("elmätare", "drivrutin", "uppskattad", "okänd") else None,
            "heat_produced_kwh_1h": produced, "electric_used_kwh_1h": used,
            "cop_1h": round(produced / used, 1) if produced is not None and used is not None and used >= 0.05 else None,
            "cop_est": _n(row.get("cop")),
            "hgw_running": row.get("hgw_running"), "hgw_estimated": row.get("hgw_estimated"),
            "duty": row.get("pump_duty") if row.get("pump_duty") in ("heat", "hot_water", "other") else None,
            "today": duty_today}


@app.get("/api/updates")
async def updates(request: Request, force: bool = False):
    """System-sidan: vilka containrar på hela NUC:en (inte bara EnergyWizard) har en
    nyare image enligt Watchtower. Cachas 10 min - force=1 kollar om direkt."""
    if not WATCHTOWER_TOKEN:          # ingen Watchtower här (HA-tillägget, de flesta installationer) - inget fel (#121)
        return {"ok": True, "configured": False, "addon": bool(homeassistant.SUPERVISOR_TOKEN)}
    now = time.time()
    if force or _wt_cache["data"] is None or now - _wt_cache["ts"] > WT_CACHE_TTL:
        try:
            r = requests.post(
                f"{WATCHTOWER_URL}/v1/check",
                headers={"Authorization": f"Bearer {WATCHTOWER_TOKEN}"},
                timeout=30,
            )
            r.raise_for_status()
            _wt_cache["data"] = r.json()
            _wt_cache["ts"] = now
        except requests.RequestException as e:
            if _wt_cache["data"] is None:
                # Watchtower stoppad/ej igång är ett tillstånd, inte ett fel —
                # samma mönster som token saknas (genomlysning 2026-12-16).
                return {"ok": True, "configured": False, "reason": "watchtower_unreachable",
                        "addon": bool(homeassistant.SUPERVISOR_TOKEN)}
    containers = _wt_cache["data"].get("containers", [])
    pending = [c["name"] for c in containers if c.get("update_available")]
    return {
        "ok": True,
        "checked_at": _wt_cache["ts"],
        "total": len(containers),
        "pending": sorted(pending),
    }


@app.get("/api/installs")
async def installs(request: Request):
    """System-sidan: hur många som kör EnergyWizard och med vilken utrustning (från telemetrisamlaren)."""
    role, user = AUTH.session(request)
    if not _can_view_installs(role, user):
        return {"ok": False, "configured": False}
    try:
        import telemetry
        try:
            cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        except Exception:
            cfg = {}
        me = telemetry.house_hash(cfg, create=False)      # samma som motorn skickar (installationens slumpade ID)
        r = requests.get(TELEMETRY_STATS_URL, timeout=10, headers={"X-Stats-Token": TELEMETRY_STATS_TOKEN}, params={"me": me})
        r.raise_for_status()
        return {"ok": True, "configured": True, **r.json()}
    except (requests.RequestException, ValueError) as e:
        return {"ok": False, "configured": True, "error": "Kunde inte nå telemetrisamlaren"}


def _support_url(stats_url: str) -> str:
    """Samlarens /api/support ur samma adress som flottvyn (…/api/stats -> …/api/support)."""
    return stats_url.rstrip("/").rsplit("/api/", 1)[0] + "/api/support"


@app.get("/api/installs/support")
async def installs_support(request: Request, key: str = ""):
    """Sanerade loggutdrag för en felgrupp ("modul: feltyp") ur samlaren, för flottvyn. Hämtas med den här installationens
    egen administratörsnyckel, så samlarens granskningslogg visar vem som tittade. Aldrig utan flottvy-behörighet."""
    role, user = AUTH.session(request)
    if not _can_view_installs(role, user):
        raise HTTPException(status_code=403, detail="forbidden")
    module, _, error_type = key.partition(": ")
    if not module or not error_type:
        return {"ok": False, "error": "Ogiltig felgrupp"}
    try:
        r = requests.get(_support_url(TELEMETRY_STATS_URL), timeout=10, headers={"X-Stats-Token": TELEMETRY_STATS_TOKEN},
                         params={"module": module, "error_type": error_type, "limit": 10})
        r.raise_for_status()
        return {"ok": True, "items": r.json().get("items", [])}
    except (requests.RequestException, ValueError):
        return {"ok": False, "error": "Kunde inte hämta loggen från telemetrisamlaren (har du en administratörsnyckel?)"}


def _latest_row(c):
    """Senaste raden i sensor_log som dict - delad av alla de nya datasidorna nedan
    istället för att varje endpoint skriver om samma SELECT * ... LIMIT 1."""
    row = c.execute(text(
        local_sql("SELECT *, timestamp AT TIME ZONE __EW_TIMEZONE__ AS sthlm_time FROM sensor_log ORDER BY timestamp DESC LIMIT 1")
    )).mappings().first()
    return dict(row) if row else None


def _json_list(raw):
    import json
    try:
        v = json.loads(raw) if raw else []
        return v if isinstance(v, list) else []
    except (ValueError, TypeError):
        return []


def _overrides(c, keys):
    rows = c.execute(text("SELECT device, mode FROM overrides WHERE device = ANY(:k)"), {"k": list(keys)}).fetchall()
    return {r[0]: r[1] for r in rows}


def _settings_row(c, cols):
    row = c.execute(text(f"SELECT {', '.join(cols)} FROM system_settings WHERE id = 1")).mappings().first()
    return dict(row) if row else {}


def _away_why(ov: dict) -> str:
    """Samma orsak som MQTT-väljaren och appen. Får inte fälla översikten."""
    try:
        import mqtt_bridge
        import shadow
        return mqtt_bridge.away_block(ov, shadow.active())
    except Exception:
        return ""


def _price_24h(c):
    rows = c.execute(text(
        "SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= now() - interval '24 hours' ORDER BY time_start"
    )).fetchall()
    return [{"t": r[0].isoformat(), "p": float(r[1])} for r in rows]


def _ewapp_cars() -> list:
    """Bilarna som mobilappen räknar fram ur installationen (house_config.yaml) och Home Assistant."""
    try:
        r = requests.get(f"{EWAPP_URL}/api/state", cookies={"ew": _ewapp_cookie()}, timeout=25)
        r.raise_for_status()
        return r.json().get("cars", []) or []
    except Exception as e:
        print(f"⚠️ Bilarna från mobilappen: {e}", flush=True)
        return []


def _car_limits(charger: dict, learned: dict) -> dict:
    """{"phases": "1"/"3"/"auto", "phases_src", "max_a", "max_a_src"} - src: installation / inlärt / standard."""
    out = {}
    if "phases" in charger:
        out.update(phases=str(charger["phases"]), phases_src="installation")
    elif learned.get("phases") in (1, 3, "1", "3"):
        out.update(phases=str(learned["phases"]), phases_src="inlärt")
    else:
        out.update(phases="auto", phases_src="standard")
    if charger.get("max_a"):
        out.update(max_a=int(charger["max_a"]), max_a_src="installation")
    elif isinstance(learned.get("max_a"), (int, float)) and 6 <= learned["max_a"] < 16:   # som motorn: bara lägre
        out.update(max_a=int(learned["max_a"]), max_a_src="inlärt")
    else:
        out.update(max_a=16, max_a_src="standard")
    return out


@app.get("/api/car")
async def api_car():
    """Elbil-sidan: SoC/laddstatus för båda bilarna + dagens schema (ev_charging_schedule)
    och planerade laddningspass (ev_plan_slots, summeras bara - full passplan hör hemma
    i ewapp:s egen editor, inte duplicerad här)."""
    with ENGINE.connect() as c:
        row = _latest_row(c)
        if row is None:
            return {"ok": False, "error": "Ingen data i sensor_log än",
                    "onboarding_missing": _onboarding_missing()}
        # Hela veckan per bil (#142: förut bara dagens veckodag - planen på kvällen räknar på morgondagens rad)
        try:
            sched = c.execute(text("SELECT car_id, day_of_week, target_time, target_soc, enabled FROM ev_charging_schedule")).mappings().all()
        except Exception:
            c.rollback()
            sched = []
        planned = c.execute(text(
            "SELECT car_id, SUM(kw) / 4.0 AS kwh FROM ev_plan_slots WHERE t_slot::date = CURRENT_DATE GROUP BY car_id"   # 15-min-slottar: kW × 0,25 h
        )).mappings().all()
        try:
            slots = c.execute(text(local_sql("SELECT car_id, t_slot, kw, start_soc, end_soc FROM ev_plan_slots "
                                   "WHERE t_slot >= (now() AT TIME ZONE __EW_TIMEZONE__) - interval '15 minutes' ORDER BY t_slot"))).fetchall()
            plan_prices = c.execute(text("SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= now() - interval '1 hour' "
                                         "AND time_start < now() + interval '36 hours' ORDER BY time_start")).fetchall()
        except Exception:
            c.rollback()
            slots, plan_prices = [], []
    planned_by_car = {p["car_id"]: _n(p["kwh"]) for p in planned}
    # Bilarna ur installationen, live från mobilappens /api/state (samma bilar och entiteter som där) - inga
    # inbyggda bilnamn eller loggkolumner per bil (issue #113: andra såg Emils Tesla/Nissan utan värden).
    cars = []
    for c in _ewapp_cars():
        cars.append({"id": c.get("key"), "name": c.get("name"), "soc": _n(c.get("soc")), "stale": bool(c.get("soc_stale")),
                     "power_kw": _n(c.get("power_kw")), "status": c.get("status"),
                     "stop_note": c.get("stop_note"), "charger_age_h": _n(c.get("charger_age_h")),   # #802
                     "climate_temp": _n(c.get("inside")), "climate_pending": c.get("climate_pending"),
                     "climate_state": c.get("climate_mode") or ("climate" if c.get("climate_on") else "off")})
    # Faser och maxström per bil (roadmap): installationens värde, annars det motorn lärt sig av laddningarna
    # (ev_limits.py, "learned_ev"), annars standard (auto, 16 A)
    try:
        _evs = {e.get("id"): (e.get("charger") or {}) for e in (house_config.load_house_config(HOUSE_CONFIG_FILE).get("evs") or [])}
    except Exception:
        _evs = {}
    import ev_limits
    _learner = ev_limits.LimitLearner(ew_settings.get("learned_ev"))
    for car in cars:
        car["planned_kwh_today"] = planned_by_car.get(car["id"])
        car["has_charger"] = bool(_evs.get(car["id"]))   # #984: schema utan laddbox styrs inte
        car["limits"] = _car_limits(_evs.get(car["id"]) or {},
                                    {"phases": _learner.phases(car["id"]), "max_a": _learner.max_a(car["id"])})
    week = {car["id"]: [{"day": d, "time": "07:00", "soc": 100, "enabled": False} for d in range(7)] for car in cars}
    for s in sched:
        if s["car_id"] in week and 0 <= int(s["day_of_week"]) <= 6:
            week[s["car_id"]][int(s["day_of_week"])] = {"day": int(s["day_of_week"]), "enabled": bool(s["enabled"]),
                                                        "time": s["target_time"].strftime("%H:%M") if s["target_time"] else "07:00",
                                                        "soc": int(s["target_soc"] or 100)}
    from datetime import datetime
    import read_services
    tz = read_services.local_tz()
    now = datetime.now(tz)
    goals = {g["car"]: g for g in _car_goals([(s["car_id"], int(s["day_of_week"]), s["target_time"], s["target_soc"])
                                               for s in sched if s["enabled"]], now)}
    for car in cars:
        car["next_goal"] = goals.get(car["id"])          # det mål planen räknar med just nu (dag, klockslag, %)
    return {"ok": True, "cars": cars, "session_kwh": _n(row.get("ev_session_kwh")),
            "current_a": _n(row.get("ev_current_a")), "dynamic_limit_a": _n(row.get("ev_dynamic_limit_a")),
            "current_target_limit": _n(row.get("current_target_limit")), "schedule": week,
            # Laddplanen per kvart (naiv lokaltid i ev_plan_slots) + elpriset, för grafen
            "plan": [{"car": r[0], "t": r[1].isoformat(), "kw": _n(r[2]), "soc0": _n(r[3]), "soc1": _n(r[4])} for r in slots],
            "plan_prices": [{"t": t.astimezone(tz).replace(tzinfo=None).isoformat(), "p": float(p)} for t, p in plan_prices if p is not None]}


def _battery_soc_age_min(row, now=None):
    """Minuter sedan batterivärdet i raden lästes (#469). Visas bredvid laddnivån så ett gammalt
    värde inte ser aktuellt ut: motorn loggar varje minut, så >10 min betyder att något stannat
    (eller att sensorn i installationen inte är den man tittar på i HA)."""
    from datetime import datetime, timezone
    ts = row.get("timestamp")
    if ts is None:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return max(0.0, ((now or datetime.now(timezone.utc)) - ts).total_seconds() / 60.0)


@app.get("/api/solar")
async def api_solar():
    """Solceller-sidan: produktion, dagens energi, exportgräns och husbatteriet - allt
    redan loggat av smartbox i sensor_log varje cykel, ingen live HA-fråga behövs."""
    with ENGINE.connect() as c:
        row = _latest_row(c)
        if row is None:
            return {"ok": False, "error": "Ingen data i sensor_log än",
                    "onboarding_missing": _onboarding_missing()}
        price_24h = _price_24h(c)
        ov = _overrides(c, ("solar_auto_export", "notify_solar_limit"))
        # Dagens produktion: växelriktarens egen räknare om den finns, annars uppmätt effekt minut för minut.
        pv_today = c.execute(text(local_sql("SELECT sum(pv_power_w) / 60000.0 FROM sensor_log WHERE pv_power_w > 0 AND "
                                  "timestamp >= date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__"))).scalar()
    auto = str(ov.get("solar_auto_export", "true")).lower() != "false"
    # #982/#984: exportgräns visas bara aktiv när växelriktaren faktiskt kan
    # styras (skrivbar exportgräns-entitet eller drivrutin med styrning, samma
    # villkor som drivrutinerna). Growatt via moln är bara läsning.
    try:
        _cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        _cfg = {}
    can_limit = house_config.solar_can_limit_export(_cfg)
    present = house_config.equipment_present(_cfg)
    price_now = _n(row.get("price"))
    # "Så räknar planen" på batterikortet: planens antaganden med källa per
    # värde, energi i kWh ur aktuell laddnivå (battery_plan_view.py).
    _bat_plan = None
    if present["battery"]:
        try:
            import battery_plan_view
            _bat_plan = battery_plan_view.plan_view(_cfg, ew_settings.load(),
                                                    soc_pct=_n(row.get("battery_soc")))
        except Exception:
            _bat_plan = None
    return {"ok": True, "pv_power_w": _n(row.get("pv_power_w")),
            "solar_today_kwh": _n(row.get("solar_today_kwh")) if row.get("solar_today_kwh") is not None else _n(pv_today),
            "solar_forecast_w": _n(row.get("solar_forecast_w")),
            "solar_limit_pct": _n(row.get("solar_limit_pct")) if can_limit else None,
            "inverter_status": row.get("inverter_status"), "battery_soc": _n(row.get("battery_soc")),
            # Ingen färsk tidsstämpel på ett värde som inte finns.
            "battery_soc_at": (str(row.get("sthlm_time") or "")[:16] or None) if row.get("battery_soc") is not None else None,
            "battery_soc_age_min": _battery_soc_age_min(row) if row.get("battery_soc") is not None else None,
            "battery_power_w": _n(row.get("battery_power_w")), "net_power_w": _n(row.get("net_power")),
            "price": _n(row.get("price")), "price_24h": price_24h,
            "auto_export": auto, "ai_limit": can_limit and auto and price_now is not None and price_now < 0,
            "notify": ov.get("notify_solar_limit", "true") == "true",
            "has_solar": present["solar"], "has_battery": present["battery"],
            "battery_plan_view": _bat_plan,
            "can_limit_export": can_limit}


@app.get("/api/economy")
async def api_economy():
    """Ekonomi-sidan: vad elen kostar att köpa idag (min/medel/max, inkl. avgifter) och
    kostnaden hittills, räknad minut för minut. Spotpriset följer med så det går att
    skilja från det man faktiskt betalar (#510)."""
    with ENGINE.connect() as c:
        row = _latest_row(c)
        if row is None:
            return {"ok": False, "error": "Ingen data i sensor_log än",
                    "onboarding_missing": _onboarding_missing()}
        today_prices = c.execute(text(local_sql(
            "SELECT time_start, sek_per_kwh FROM elpriser "
            "WHERE time_start >= date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__ "
            "AND time_start < date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__ "
            "+ interval '1 day'"))).fetchall()
        price_24h = _price_24h(c)
        import savings
        import nordpool
        from electricity_support import eligible_area
        from datetime import datetime
        now = datetime.now(installation_timezone())
        today = now.date().isoformat()
        money = savings.money_rows(c, days=40)
        timing = savings.daily_rows(c, days=40)
        everything, _benefit = savings.cached(c, today)          # bakgrundstråd: blockerar inte sidan
        everything_money = savings.money_cached()               # fylls av samma tråd; None tills den är klar (då visas ingen period "Totalt")
        long_money, long_timing = savings.history_cached()      # fylls av samma tråd; (None, None) tills den är klar
        comfort = None
        try:                                                    # Pris & komfort-facit: får aldrig stoppa resten av sidan
            import comfort_scorecard
            band = c.execute(text("SELECT indoor_min, indoor_max, temp_cheap FROM system_settings WHERE id = 1")).fetchone()
            lo, hi = _comfort_band({"indoor_min": band[0], "indoor_max": band[1], "temp_cheap": band[2]} if band else {})
            comfort = comfort_scorecard.cached(c, today, lo, hi)
        except Exception as e:
            print(f"Pris & komfort kunde inte räknas: {e}")
    span = savings.price_span(today_prices)
    spot, buy = span["spot"], span["buy"]
    settings = nordpool.cost_settings()
    _price_now = _n(row.get("price"))
    return {"ok": True, "price": _price_now,
            "price_buy_now": nordpool.full_buy_cost(_price_now, now) if _price_now is not None else None,
            "price_min": spot["min"],
            "price_avg": spot["avg"], "price_max": spot["max"],
            "price_buy_min": buy["min"], "price_buy_avg": buy["avg"], "price_buy_max": buy["max"],
            "price_24h": price_24h,
            "symbol": settings["symbol"], "money_days": money[-31:],
            "electricity_support_area": _support_area(settings, now), "electricity_support_rule": _support_rule()[0], "electricity_support_rule_error": _support_rule()[1], "electricity_support_country": settings.get("country"),
            "money": savings.money_periods(money, today, everything_money),
            "timing": savings.present_periods(savings.summarize_periods(timing, today, everything), today, settings, now),
            "history": savings.present_history(savings.history_buckets(long_money, long_timing, today), today),
            "comfort": comfort}


def _support_rule():
    import electricity_support
    return electricity_support.rule_or_error()


def _support_area(settings, now):
    import electricity_support
    try:
        return electricity_support.eligible_area(settings, now)
    except ValueError:
        return None   # ogiltig regel: felet visas via electricity_support_rule_error, aldrig default


@app.get("/api/economy/electricity-support")
def api_electricity_support():
    from datetime import datetime, timezone
    import electricity_support
    import nordpool

    now = datetime.now(timezone.utc)
    rule, rule_err = electricity_support.rule_or_error()
    if rule_err:
        return {"available": False, "rule": rule, "rule_error": rule_err}
    area = electricity_support.eligible_area(nordpool.cost_settings(), now, rule)
    if area is None:
        return {"available": False, "rule": rule}
    start, end = electricity_support.month_to_date(now)
    with ENGINE.connect() as conn:
        imported, coverage = electricity_support.grid_import(conn, start, end)
    average = electricity_support.spot_average(area, start, end)
    return {"available": True, "spot_average": average, "imported_kwh": imported,
            "coverage": coverage, "rule": rule, "estimate_kr": electricity_support.estimate_kr(average, imported, rule)}


_ARBITRAGE_MODES = ("standard", "support")


@app.post("/api/economy/arbitrage")
async def save_arbitrage_settings(request: Request):
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    body = await request.json()
    if not isinstance(body, dict) or type(body.get("enabled")) is not bool or body.get("mode") not in _ARBITRAGE_MODES:
        return JSONResponse({"error": "Ogiltigt värde"}, status_code=400)
    ew_settings.update(arbitrage_preview={"enabled": body["enabled"], "mode": body["mode"]})
    return {"ok": True}


@app.get("/api/economy/arbitrage")
def api_arbitrage_preview(request: Request):
    from datetime import datetime, timedelta, timezone
    import electricity_support
    import nordpool
    import support_arbitrage

    saved = ew_settings.get("arbitrage_preview")
    saved = saved if isinstance(saved, dict) else {}
    mode = "support" if saved.get("mode") == "support" else "standard"
    bs = house_config.battery_settings(_ev_house_cfg())
    result = {"enabled": saved.get("enabled") is True, "mode": mode,
              "has_battery": bs.get("control", "av") != "av",
              "writable": AUTH.session(request)[0] == "owner", "pair": None, "credit_status": "standard"}
    # #984: utan husbatteri är arbitrage inget aktivt val — webben gråar ut kortet.
    if not result["enabled"] or not result["has_battery"]:
        return result
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(hours=24)
    area = electricity_support.eligible_area(nordpool.cost_settings(), now) if mode == "support" else None
    with ENGINE.connect() as conn:
        prices = conn.execute(text("""
            SELECT time_start, time_end, sek_per_kwh
            FROM elpriser
            WHERE time_start >= :now AND time_start < :horizon AND time_end > time_start
              AND sek_per_kwh IS NOT NULL
            ORDER BY time_start
        """), {"now": now, "horizon": horizon}).all()
        if area is not None:
            start, end = electricity_support.month_to_date(now)
            imported, coverage = electricity_support.grid_import(conn, start, end)
    credit = credit_before = None
    if area is not None:
        average = electricity_support.spot_average(area, start, end)
        credit = support_arbitrage.estimated_credit(average, imported)
        # Reaching the next month's boundary ends this month's credit for new charges.
        credit_before, _ = electricity_support.month_to_date(start + timedelta(days=32))
        result["credit_status"] = "estimate" if credit is not None else "missing"
        result["coverage"] = coverage
    elif mode == "support":
        result["credit_status"] = "outside_period"
    vat = nordpool._vat_factor() if nordpool.prices_include_vat() else 1
    slots = [(t, end_t, spot / vat, nordpool.full_buy_cost(spot, t), nordpool.full_sell_income(spot, t))
             for t, end_t, spot in ((t, end_t, float(value)) for t, end_t, value in prices)]
    result["pair"] = support_arbitrage.best_pair(slots, bs, credit, credit_before)
    return result


def _solar_payback_settings():
    """Inställningarna för solcellernas återbetalning (smartbox/solar_payback.py). Sparas i /data/energywizard.json."""
    st = ew_settings.get("solar_payback")
    return st if isinstance(st, dict) else {}


@app.get("/api/solar-payback")
async def api_solar_payback(request: Request):
    """Solcellernas nytta månad för månad, per år och totalt, med återbetalning (#599, #602).
    Inskrivna månader går före EnergyWizards egna mätvärden. Beräkningen och formlerna finns i smartbox/solar_payback.py.
    Elstödet (#606) läggs på efter databasen, som en egen rad, och skrivs inte in i de frysta månaderna."""
    import solar_payback
    import electricity_support
    import nordpool
    from datetime import datetime
    role, _ = AUTH.session(request)
    now = datetime.now(installation_timezone())
    with ENGINE.begin() as c:
        out = solar_payback.build(c, _solar_payback_settings(), now.date())
    rates = await asyncio.to_thread(
        electricity_support.rates_for, [m["month"] for m in out["months"]], nordpool.cost_settings(), now)
    solar_payback.apply_support(out, rates)
    out.update(ok=True, owner=(role == "owner"), csv_columns=solar_payback.CSV_COLUMNS)
    return out


@app.post("/api/solar-payback/settings")
async def api_solar_payback_settings(request: Request):
    import solar_payback
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra solcellernas uppgifter"}, status_code=403)
    clean, errors = solar_payback.validate_settings(await request.json())
    if errors:
        return JSONResponse({"detail": errors[0], "errors": errors}, status_code=400)
    st = dict(_solar_payback_settings())
    st.update(clean)
    ew_settings.update(solar_payback=st)
    return {"ok": True}


@app.post("/api/solar-payback/history")
async def api_solar_payback_history(request: Request):
    """Läser in månader ur mallens CSV. replace=true ersätter allt inskrivet, annars läggs/ersätts bara månaderna i filen."""
    import solar_payback
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan läsa in månader"}, status_code=403)
    body = await request.json()
    text_in = str(body.get("csv") or "")
    if len(text_in) > 400_000:
        return JSONResponse({"detail": "Filen är för stor"}, status_code=400)
    rows, errors = solar_payback.parse_history_csv(text_in)
    if body.get("preview"):
        return {"ok": True, "preview": True, "rows": len(rows), "errors": errors,
                "first": rows[0]["manad"] if rows else None, "last": rows[-1]["manad"] if rows else None}
    if not rows:
        return JSONResponse({"detail": errors[0] if errors else "Inga månader att läsa in", "errors": errors}, status_code=400)
    st = dict(_solar_payback_settings())
    old = [] if body.get("replace") else [r for r in (st.get("history") or []) if r.get("manad") not in {x["manad"] for x in rows}]
    merged = sorted(old + rows, key=lambda r: r["manad"])
    if len(merged) > solar_payback.MAX_HISTORY:
        return JSONResponse({"detail": "För många månader"}, status_code=400)
    st["history"] = merged
    ew_settings.update(solar_payback=st)
    return {"ok": True, "rows": len(rows), "errors": errors, "total": len(merged)}


def _easee_stored():
    st = ew_settings.get("easee")
    return dict(st) if isinstance(st, dict) else {}


@app.get("/api/charger-history")
async def api_charger_history():
    """Månadshistorik ur Home Assistants långtidsstatistik (#988). Ingen vendor-inloggning."""
    import charger_history
    from datetime import datetime
    from starlette.concurrency import run_in_threadpool

    def _load():
        try:
            cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        except Exception:
            cfg = {}
        return charger_history.collect(cfg, datetime.now(installation_timezone()).date())

    return await run_in_threadpool(_load)


@app.get("/api/history-import")
async def api_history_import():
    """#1020: husets förbrukning ur Home Assistants timstatistik, dag 1.

    Bara läsning. Visas tills EnergyWizard har loggat 14 dygn själv, och är
    alltid märkt som importerad historik ur Home Assistant."""
    import time
    from datetime import datetime

    import charger_history
    import history_import
    from starlette.concurrency import run_in_threadpool

    def _logged_days():
        try:
            with ENGINE.connect() as c:
                first = c.execute(text("SELECT min(timestamp) FROM sensor_log")).scalar()
        except Exception:
            return None
        if first is None:
            return 0
        if first.tzinfo is None:
            first = first.replace(tzinfo=installation_timezone())
        return max(0, (datetime.now(installation_timezone()) - first).days)

    def _load():
        logged = _logged_days()
        if logged is not None and logged >= 14:
            return {"ok": False, "why": "own_log", "logged_days": logged}
        tz = installation_timezone()
        today = datetime.now(tz).date()

        def compute():
            url = charger_history.ws_url(homeassistant._BASE)
            token = homeassistant.SUPERVISOR_TOKEN or homeassistant.HA_TOKEN
            if not url or not token:
                return {"ok": False, "why": "no_home_assistant"}
            return history_import.fetch(
                url=url, token=token, connect=charger_history._connect, tz=tz, today=today,
                prefs_reader=lambda: _ha_ws_result("energy/get_prefs"))

        out = dict(history_import.cached(today.isoformat(), compute, time.time()))
        out["logged_days"] = logged
        return out

    return await run_in_threadpool(_load)


@app.get("/api/easee-history")
async def api_easee_history(request: Request, refresh: int = 0):
    """Laddboxens egen månadshistorik från Easee. Lösenord och token lämnar inte svaret (#605)."""
    import easee_account
    from datetime import datetime, timezone
    role, _ = AUTH.session(request)
    now = datetime.now(timezone.utc)
    today = datetime.now(installation_timezone()).date()
    before = _easee_stored()
    stored, view = easee_account.sync(before, easee_account.Client(), now, today, force=bool(refresh))
    if stored.get("username") and stored != before:
        ew_settings.update(easee=stored)
    view.update(ok=True, owner=(role == "owner"))
    return view


@app.post("/api/easee-history")
async def api_easee_history_save(request: Request):
    import easee_account
    from datetime import datetime, timezone
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan ändra Easee-kontot"}, status_code=403)
    body = await request.json()
    if body.get("clear"):
        ew_settings.update(easee={})
        return {"ok": True, "configured": False, "username": "", "chargers": [], "owner": True, "error": None}
    try:
        stored = easee_account.apply_credentials(_easee_stored(), str(body.get("username") or ""), str(body.get("password") or ""))
    except easee_account.EaseeError as exc:
        return JSONResponse({"detail": validation_message(exc)}, status_code=400)
    now = datetime.now(timezone.utc)
    today = datetime.now(installation_timezone()).date()
    stored, view = easee_account.sync(stored, easee_account.Client(), now, today)
    ew_settings.update(easee=stored)
    view.update(ok=True, owner=True)
    return view


@app.get("/api/savings")
async def api_savings():
    """Besparingskortet: per dag de senaste ~40 dygnen + Idag / 7 dagar / Månad. Samma formel
    som den publika sidan och HA-sensorn - se smartbox/savings.py (och read_services.py)."""
    import contracts
    import core_read
    import read_services
    from datetime import datetime
    now = datetime.now(read_services.local_tz())

    def local(now=None, _wall=now):
        with ENGINE.connect() as c:
            return read_services.compute_savings(c, now or _wall, include_days=True)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(lambda: core_read.serve("savings", "savings", local, plain=contracts.plain))


@app.get("/api/why")
async def api_why():
    """Varför gjorde huset så här? Beslut per enhet + senaste växlingarna."""
    import read_services
    from starlette.concurrency import run_in_threadpool
    def local():
        with ENGINE.connect() as c:
            return read_services.compute_why(c)
    return await run_in_threadpool(local)


@app.get("/api/plan")
async def api_plan():
    """Planen framåt i klartext: elbilens laddpass + värmepumpens grundläge enligt elpriset.
    Bygger ingen ny plan, beskriver bara motorns - se smartbox/plan_brief.py. Själva planen räknas i smartbox/plan_service.py och kan läsas från
    Core-API:t i stället (steg 6b: EW_CORE_READ_PLAN=shadow|on, av som standard, med den gamla vägen som reserv)."""
    import contracts
    import core_read
    import nordpool
    import plan_service
    from datetime import datetime
    now = datetime.now(plan_service.local_tz())

    def local(now=None, _wall=now):           # core_read anropar med now=<ögonblicksbildens tid>
        with ENGINE.connect() as c:
            return plan_service.compute(c, now or _wall)
    from starlette.concurrency import run_in_threadpool            # klientens nätanrop (högst 1,5 s) ska inte blockera webbens händelseslinga
    base = await run_in_threadpool(lambda: core_read.serve("plan", "plan", local, plain=contracts.plain))
    return await run_in_threadpool(lambda: _plan_tail(base, now, nordpool, plan_service))


def _plan_tail(base, now, nordpool, plan_service):
    with ENGINE.connect() as c:
        prices = plan_service.load_prices(c)
        try:                       # bilarnas mål till planklockan: närmaste påslagna schema idag eller imorgon
            sched = c.execute(text("SELECT car_id, day_of_week, target_time, target_soc FROM ev_charging_schedule "
                                   "WHERE enabled")).fetchall()
        except Exception:
            c.rollback()
            sched = []
    from datetime import timedelta
    clock_prices = [{"t": r[0].isoformat(), "spot": round(float(r[1]), 4), "total": round(nordpool.full_buy_cost(float(r[1]), r[0]), 4)}
                    for r in prices if r[1] is not None and now - timedelta(minutes=15) <= r[0] < now + timedelta(hours=24)]
    return {"ok": True, **base, "now": now.isoformat(), "prices": clock_prices,
            "car_goals": _with_plugged(_car_goals(sched, now))}


def _with_plugged(goals):
    """Lägger till om bilen är ansluten (evs[].entities.plugged_in i house_config): ett mål är bara en plan om
    kabeln sitter i. None = okänt (ingen sådan entitet)."""
    try:
        evs = {e.get("id"): e for e in (house_config.load_house_config(HOUSE_CONFIG_FILE).get("evs") or [])}
    except Exception:
        evs = {}
    for g in goals:
        ent = ((evs.get(g["car"]) or {}).get("entities") or {}).get("plugged_in")
        st = homeassistant._get_raw_state(ent) if ent else None
        g["plugged"] = None if st in (None, "unknown", "unavailable") else str(st).lower() in ("on", "true", "home", "1")
    return goals


def _car_goals(sched, now):
    """Nästa mål per bil ur laddschemat: {'car', 'at' (iso), 'soc'} - första påslagna dagen de kommande sju dygnen
    vars klockslag inte passerat, samma som motorn (decisions.get_car_plan_details, #142)."""
    from datetime import datetime, timedelta
    goals = {}
    for car, dow, tt, soc in sched or []:
        for add in range(8):
            day = (now + timedelta(days=add)).date()
            if day.weekday() != dow or tt is None:
                continue
            at = datetime.combine(day, tt if not isinstance(tt, str) else datetime.strptime(tt[:5], "%H:%M").time(),
                                  tzinfo=now.tzinfo)
            if at > now and (car not in goals or at < datetime.fromisoformat(goals[car]["at"])):
                goals[car] = {"car": car, "at": at.isoformat(), "soc": None if soc is None else int(soc)}
    return sorted(goals.values(), key=lambda g: g["at"])


@app.get("/api/flow")
def api_flow():
    """Översiktens levande bild: vad som drar/ger el just nu, bara det huset har (read_services.py / live_flow.py)."""
    import read_services
    with ENGINE.connect() as c:
        res = read_services.compute_flow(c, house_config_path=HOUSE_CONFIG_FILE, include_battery_plan=True, ts_slice=(0, 16))
    if isinstance(res, dict):
        return res
    out, row = res
    out["battery_sign"] = _battery_sign_hint(row)
    # #256: senaste batterikommandots utfall (koder + evidens ur motorn).
    # Texten formuleras i gränssnittet på alla språk; här bara koderna.
    try:
        with ENGINE.connect() as c:
            raw = _overrides(c, ("battery_command",)).get("battery_command")
        out["battery_command"] = json.loads(raw) if raw else None
    except Exception:
        out["battery_command"] = None
    return out


def _battery_sign_hint(row):
    """#166/#139: huset = sol + nät - batteri (+ = laddar). Blir det kraftigt negativt men går ihop med omvänt tecken
    har batterisensorn troligen motsatt tecken. Då föreslår Översikt "Vänd tecknet" (bara om det inte är låst i
    house_config.yaml med battery.power_invert). None = inget att föreslå."""
    pv, net, bat = (_n(row.get(k)) for k in ("pv_power_w", "net_power", "battery_power_w"))
    if net is None:
        return None
    # #139: orimlig batterieffekt (över 15 kW) är fel givare, inte fel tecken
    implausible = bat is not None and abs(bat) > 15000
    raw = (pv or 0) + net - (bat or 0)
    if raw > -300 and not implausible:
        return None
    # #139: visa alltid delarna när huset blir negativt; knappen bara när ett omvänt batteritecken får det att gå ihop
    flipped = (pv or 0) + net + (bat or 0)
    flip_ok = bat is not None and abs(bat) >= 200 and flipped >= -100 and not implausible
    try:
        locked = "power_invert" in (house_config.load_house_config(HOUSE_CONFIG_FILE).get("battery") or {})
    except Exception:
        locked = False
    return {"house_w": round(raw), "house_w_flipped": round(flipped), "locked": locked, "flip_ok": flip_ok,
            "battery_implausible": implausible,
            "pv_w": round(pv or 0), "net_w": round(net), "battery_w": None if bat is None else round(bat),
            "inverted": bool(ew_settings.get("battery_power_invert", False))}


@app.get("/api/sign-settings")
async def sign_settings_get(request: Request):
    """#171: effektgivarnas tecken (batteri, nät) - valen i webben, och om house_config.yaml låser dem."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    try:
        hc = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        hc = {}
    bat, pm = (hc.get("battery") or {}), (hc.get("power_meter") or {})
    pm_e = pm.get("entities") if isinstance(pm.get("entities"), dict) else pm
    pm_e = pm_e or {}
    # Plug-and-play (Emil 2026-12-18): systemet ska känna tecknet själv.
    # Känd givare = ingen fråga: Tibber Pulse och varje mätare med separata
    # köp-/säljentiteter har tecknet inbyggt (netto = köp - sälj). Bara en
    # ensam nettoeffektgivare kan visa tvärtom, och då ska live-värdet och
    # energibalansen visas som bevis, aldrig en naken brytare.
    grid_known = (pm.get("driver") == "tibber_pulse"
                  or bool(pm_e.get("import_w") and pm_e.get("export_w"))
                  or not pm_e.get("power_w"))
    live = {}
    try:
        with ENGINE.connect() as c:
            row = _latest_row(c) or {}
        pv, net, bat_w = (_n(row.get(k)) for k in ("pv_power_w", "net_power", "battery_power_w"))
        live = {"pv_w": None if pv is None else round(pv),
                "net_w": None if net is None else round(net),
                "battery_w": None if bat_w is None else round(bat_w),
                # Husets förbrukning ska vara >= 0: sol + nät - batteri (+ laddar).
                "house_w": None if net is None else round((pv or 0) + net - (bat_w or 0))}
    except Exception:
        live = {}
    return {"ok": True, "has_battery": bool(bat.get("enabled")) and bool(
                bat.get("driver") or bat.get("capacity_kwh") or bat.get("entities") or bat.get("host") or bat.get("control")),
            "battery": bool(ew_settings.get("battery_power_invert", False)), "battery_locked": "power_invert" in bat,
            "grid": bool(ew_settings.get("grid_power_invert", False)), "grid_locked": "power_w_invert" in pm_e,
            "grid_known": grid_known, "live": live}


@app.post("/api/sign-settings")
async def sign_settings_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    b = await request.json()
    upd = {}
    if "battery" in b:
        upd["battery_power_invert"] = bool(b["battery"])
    if "grid" in b:
        upd["grid_power_invert"] = bool(b["grid"])
    ew_settings.update(**upd)
    return {"ok": True}


@app.post("/api/battery-invert")
async def battery_invert(request: Request):
    """Vänder tecknet på batteriets effekt (ew_settings, gäller om house_config.yaml inte anger power_invert)."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra batteriets inställningar"}, status_code=403)
    new = not bool(ew_settings.get("battery_power_invert", False))
    ew_settings.update(battery_power_invert=new)
    return {"ok": True, "inverted": new}


def _house_parts():
    """Se live_flow.house_parts (delad med mobilappen)."""
    import live_flow
    try:
        hc = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception as e:
        print(f"⚠️ Bilar/spa ur installationen: {e}", flush=True)
        return None, None, None
    return live_flow.house_parts(hc)


@app.get("/api/planclock")
def api_planclock():
    """Den dragbara planklockan: en rad per kvart 24 h framåt (read_services.py / plan_clock.py, samma som mobilappen)."""
    import read_services
    cars, _spa, _heat = _house_parts()
    with ENGINE.connect() as c:
        return read_services.compute_planclock(c, cars=[{"id": cid, "name": n} for cid, n, _col in (cars or [])])


@app.get("/ew_common.js")
async def ew_common_js():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "ew_common.js"),
                        media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/planclock.js")
async def planclock_js():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "planclock.js"),
                        media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/journal.js")
async def journal_js():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "journal.js"),
                        media_type="application/javascript", headers={"Cache-Control": "no-cache"})

@app.get("/driver_catalog.js")
def driver_catalog_js_wd():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "driver_catalog.js"),
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/ai_gateway.js")
def ai_gateway_js_wd():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "ai_gateway.js"),
                        media_type="application/javascript")


@app.get("/ai_assistant.js")
def ai_assistant_js_wd():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "ai_assistant.js"),
                        media_type="application/javascript")



@app.get("/liveflow.js")
async def liveflow_js():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "liveflow.js"),
                        media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/planskyline.js")
async def planskyline_js():
    import plan_clock
    return FileResponse(os.path.join(os.path.dirname(plan_clock.__file__), "static", "planskyline.js"),
                        media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/timeline")
async def api_timeline():
    """Dygnet timme för timme: uppmätt 24 h bakåt och framåt så långt elpriserna räcker (timeline.py)."""
    import timeline
    cars, has_spa, has_heat = _house_parts()
    with ENGINE.connect() as c:
        return timeline.load(c, cars=cars, has_spa=has_spa, has_heat=has_heat)


@app.get("/api/energyhistory")
async def api_energyhistory(range: str = "24h"):
    """Historik-sidan: energisummor Idag/7 dagar/30 dagar + effekt över tid + senaste värden
    (smartbox/energy_history.py, delad med mobilappen)."""
    import energy_history
    with ENGINE.connect() as c:
        return energy_history.history_payload(c, range)


@app.get("/api/hidden-loads")
async def api_hidden_loads():
    """Dolda laster (#1174): kliv mot utetemperatur + alltid-på-last ur historiken.

    Bara läsning (fungerar i skuggläge), styr ingenting och stänger aldrig av
    något. Pengar med husets verkliga köpkostnad (nordpool.full_buy_cost).
    smartbox/hidden_loads.py."""
    import hidden_loads
    import nordpool
    # Kostnadsinställningarna läses en gång, inte per historiktimme (9600 timmar).
    nordpool.set_cost_settings_override(nordpool.cost_settings())
    try:
        with ENGINE.connect() as c:
            return hidden_loads.payload(c, tz=installation_timezone(),
                                        price_fn=nordpool.full_buy_cost)
    finally:
        nordpool.set_cost_settings_override(None)


@app.post("/api/hidden-loads/marks")
async def api_hidden_loads_marks(request: Request):
    """Användaren namnger/avfärdar en insikt (bara ägaren). Sparas lokalt och
    styr ingenting - det är en anteckning, inte en styrning."""
    import hidden_loads
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"detail": "Invalid request"}, status_code=400)
    with ENGINE.begin() as c:
        marks = hidden_loads.write_marks(c, body)
    return {"ok": True, "marks": marks}


@app.get("/api/consumption")
def api_consumption():
    """Elförbrukning-sidan: fasströmmar/effekt just nu + senaste förklarade uppdelningen
    (load_breakdown - EV/pump/spa/oförklarat) och effektvaktens status."""
    with ENGINE.connect() as c:
        row = _latest_row(c)
        if row is None:
            return {"ok": False, "error": "Ingen data i sensor_log än",
                    "onboarding_missing": _onboarding_missing()}
        try:
            lb = c.execute(text(
                "SELECT timestamp, total_w, ev_w, pump_w, spa_w, unexplained_w, extra_w FROM load_breakdown ORDER BY timestamp DESC LIMIT 1"
            )).mappings().first()
        except Exception:                               # äldre databas utan extra_w (skapas av motorn vid nästa loggning)
            c.rollback()
            lb = c.execute(text(
                "SELECT timestamp, total_w, ev_w, pump_w, spa_w, unexplained_w FROM load_breakdown ORDER BY timestamp DESC LIMIT 1"
            )).mappings().first()
        cfg = _settings_row(c, ("peak_shaving_enabled", "power_limit_kw", "fuse_size_a"))
    # avg_w_l1..3 är (trots namnet) fasströmmar i ampere ur elmätaren - visas i A mot huvudsäkringen (#130)
    cars, has_spa, has_heat = _house_parts()          # #191: bara det huset har (None = okänt -> visa allt)
    return {"ok": True, "fuse_size_a": _n(cfg.get("fuse_size_a")),
            "has_spa": has_spa, "has_heat": has_heat, "has_ev": None if cars is None else bool(cars),
            "avg_w_l1": _n(row.get("avg_w_l1")), "avg_w_l2": _n(row.get("avg_w_l2")),
            "avg_w_l3": _n(row.get("avg_w_l3")), "avg_w_tot": _n(row.get("avg_w_tot")),
            # Rätt namn/enhet (avg_w_* är historiska alias, använd dem inte i ny
            # kod): faserna är AMPERE trots _w i kolumnnamnet — de märktes som
            # watt. avg_w_tot är värmepumpens eleffekt i watt, inte husets.
            "phase_a_l1": _n(row.get("avg_w_l1")), "phase_a_l2": _n(row.get("avg_w_l2")),
            "phase_a_l3": _n(row.get("avg_w_l3")), "phase_unit": "A",
            "pump_power_w": (None if _n(row.get("avg_w_tot")) == 0
                             and row.get("compressor_power_source") == "okänd"
                             else _n(row.get("avg_w_tot"))),
            "pump_power_source": row.get("compressor_power_source"),
            "house_consumption_w": _n(row.get("house_consumption_w")), "power_oven_w": _n(row.get("power_oven_w")),
            "power_computer_w": _n(row.get("power_computer_w")), "peak_shaving_active": bool(row.get("peak_shaving_active")),
            "predicted_base_load_kw": _n(row.get("predicted_base_load_kw")),
            "peak_shaving_enabled": bool(cfg.get("peak_shaving_enabled")), "power_limit_kw": _n(cfg.get("power_limit_kw")),
            "breakdown": ({**{k: _n(lb[k]) for k in ("total_w", "ev_w", "pump_w", "spa_w", "unexplained_w")},
                           "ts": str(lb.get("timestamp") or "") or None,
                           "extra": [x for x in _json_list(lb.get("extra_w")) if isinstance(x, dict) and x.get("name")]} if lb else None)}


def _consumption_history():
    """Inskrivna månader för årsförbrukningen (#603). Sparas i /data/energywizard.json."""
    stored = ew_settings.get("consumption_year")
    if not isinstance(stored, dict):
        return []
    history = stored.get("history") or []
    return [row for row in history if isinstance(row, dict)]


@app.get("/api/consumption-year")
async def api_consumption_year(request: Request, year: int = 0):
    """Årets förbrukning (#603): köpt och använd el per månad, fördelning, kostnad per del och ett spann för hela året.
    Inskrivna månader från fakturorna går före mätningen i de fält som är ifyllda."""
    import year_use
    role, _ = AUTH.session(request)
    history = _consumption_history()
    with ENGINE.connect() as c:
        out = year_use.load(c, year or None, history=history)
    out.update(owner=(role == "owner"), csv_columns=year_use.CSV_COLUMNS, history_months=len(history),
               imported_history_months=len(history),
               has_spa=_house_parts()[1])             # None = okänt -> visa allt, False = inget spa i huset
    return out


@app.post("/api/consumption-year/history")
async def api_consumption_year_history(request: Request):
    """Läser in månader ur mallens CSV. replace=true ersätter allt inskrivet, annars läggs månaderna till."""
    import year_use
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan läsa in månader"}, status_code=403)
    body = await request.json()
    text_in = str(body.get("csv") or "")
    if len(text_in) > 400_000:
        return JSONResponse({"detail": "Filen är för stor"}, status_code=400)
    rows, errors = year_use.parse_history_csv(text_in)
    if body.get("preview"):
        return {"ok": True, "preview": True, "rows": len(rows), "errors": errors,
                "first": rows[0]["manad"] if rows else None, "last": rows[-1]["manad"] if rows else None}
    if not rows:
        return JSONResponse({"detail": errors[0] if errors else "Inga månader att läsa in", "errors": errors}, status_code=400)
    kept = [] if body.get("replace") else [row for row in _consumption_history() if row.get("manad") not in {item["manad"] for item in rows}]
    merged = sorted(kept + rows, key=lambda row: row["manad"])
    if len(merged) > year_use.MAX_HISTORY:
        return JSONResponse({"detail": "För många månader"}, status_code=400)
    ew_settings.update(consumption_year={"history": merged})
    return {"ok": True, "rows": len(rows), "errors": errors, "total": len(merged)}


@app.get("/api/pump-modes")
async def api_pump_modes(hours: int = 24):
    """Värmepumpens driftläge per tiominuters ruta ur sensor_log: tillsats 2 > tillsats 1 > HGW > varmvatten > värme > övrigt > vilar.
    Tillsatsen kommer från Husdatas register för Add heat step 1/2 (Thermia Diplomat); saknas de visas inget tillsatsläge.
    HGW (#587) visas bara när drivrutinen rapporterar hgw_running - registret är ännu inte kartlagt på hårdvara.
    #644: när pump_duty finns väljs värme, varmvatten eller övrigt efter den el som dragits i rutan."""
    hours = max(1, min(int(hours), 72))
    q = """SELECT (floor(extract(epoch FROM timestamp) / 600) * 600)::bigint t,
                  {aux}
                  max(hotwater_valve * compressor_running) hw, max(compressor_running) comp, {n}
           FROM sensor_log WHERE timestamp > now() - make_interval(hours => :h) GROUP BY 1 ORDER BY 1"""
    duty_q = """SELECT (floor(extract(epoch FROM timestamp) / 600) * 600)::bigint t,
                  max(add_heat_2), max(add_heat_1), max(add_heat_pct),
                  coalesce(sum(compressor_power_w) FILTER (WHERE pump_duty = 'heat'), 0),
                  coalesce(sum(compressor_power_w) FILTER (WHERE pump_duty = 'hot_water'), 0),
                  coalesce(sum(compressor_power_w) FILTER (WHERE pump_duty = 'other'), 0),
                  count(pump_duty),
                  max(hotwater_valve * compressor_running), max(compressor_running), count(add_heat_1),
                  max(hgw_running), count(hgw_running)
           FROM sensor_log WHERE timestamp > now() - make_interval(hours => :h) GROUP BY 1 ORDER BY 1"""
    with ENGINE.connect() as c:
        try:
            rows = [("duty", *r) for r in c.execute(text(duty_q), {"h": hours}).fetchall()]
        except Exception:          # pump_duty eller tillsatskolumnerna skapas av motorn efter uppdateringen
            c.rollback()
            try:
                rows = [("aux", *r) for r in c.execute(text(q.format(
                    aux="max(add_heat_2) a2, max(add_heat_1) a1, max(add_heat_pct) pct,",
                    n="count(add_heat_1) n_add")), {"h": hours}).fetchall()]
            except Exception:
                c.rollback()
                rows = [("plain", t, None, None, None, hw, comp, 0) for t, hw, comp, _ in
                        c.execute(text(q.format(aux="", n="0")), {"h": hours}).fetchall()]
    out, have_add, have_hgw = [], False, False
    for row in rows:
        if row[0] == "duty":
            _, t, a2, a1, pct, heat_w, hw_w, oth_w, n_duty, hw, comp, n_add, hgw, n_hgw = row
            mode = pump_duty.slot_mode(a2, a1, heat_w, hw_w, oth_w, n_duty, hw, comp, hgw=hgw)
            have_hgw = have_hgw or bool(n_hgw)
        else:
            _, t, a2, a1, pct, hw, comp, n_add = row
            mode = pump_duty.slot_mode(a2, a1, 0, 0, 0, 0, hw, comp)
        have_add = have_add or bool(n_add)
        out.append({"t": int(t), "m": mode, "pct": _n(pct) if mode in ("aux1", "aux2") else None})
    # Tillsatsen senaste sju dygnen: tid, uppskattad energi (steg 1 = 3 kW, steg 1+2 = 6 kW, Thermias tillsatssteg) och kostnad
    aux = None
    try:
        with ENGINE.connect() as c:
            r = c.execute(text("""SELECT count(*) FILTER (WHERE add_heat_1 > 0 OR add_heat_2 > 0),
                                         count(*) FILTER (WHERE add_heat_2 > 0),
                                         coalesce(sum(CASE WHEN add_heat_2 > 0 THEN 6.0 WHEN add_heat_1 > 0 THEN 3.0 ELSE 0 END) / 60.0, 0),
                                         coalesce(sum(CASE WHEN add_heat_2 > 0 THEN 6.0 WHEN add_heat_1 > 0 THEN 3.0 ELSE 0 END * price) / 60.0, 0),
                                         min(timestamp) FILTER (WHERE add_heat_1 IS NOT NULL)
                                  FROM sensor_log WHERE timestamp > now() - interval '7 days' AND add_heat_1 IS NOT NULL""")).fetchone()
        if r and r[4] is not None:
            aux = {"minutes": int(r[0] or 0), "minutes_step2": int(r[1] or 0), "kwh": round(float(r[2] or 0), 1),
                   "cost": round(float(r[3] or 0), 0), "since": r[4].isoformat()}
    except Exception:
        aux = None
    return {"ok": True, "hours": hours, "step_s": 600, "has_aux": have_add, "has_hgw": have_hgw, "slots": pump_duty.trim_slots(out, hours), "aux_week": aux}  # #752: max 144 rutor/24 h


@app.get("/api/spa")
async def api_spa():
    """Spabad-sidan: temperatur, mål, värmarstatus och signalstyrka (RF-kanal till
    styrenheten) - direkt ur sensor_log, samma fält gpm.py redan styr mot."""
    with ENGINE.connect() as c:
        row = _latest_row(c)
        if row is None:
            return {"ok": False, "error": "Ingen data i sensor_log än",
                    "onboarding_missing": _onboarding_missing()}
        cfg = _settings_row(c, ("spa_force_heat", "spa_normal_temp", "spa_max_temp", "spa_low_temp",
                                "spa_schedule_enabled", "spa_target_datetime", "spa_target_temp"))
        ov = _overrides(c, ("spa_force_eco", "spa_force_eco_until", "spa_force_heat_until", "spa_force_temp"))
        hist = c.execute(text(local_sql("""SELECT date_trunc('hour', timestamp AT TIME ZONE __EW_TIMEZONE__) h, avg(spa_temp), avg(spa_target),
                                        avg(spa_heater_running::int) FROM sensor_log WHERE timestamp > now() - interval '24 hours'
                                 GROUP BY 1 ORDER BY 1"""))).fetchall()
    # ready_at bara när schemat är på OCH tiden ligger i framtiden — annars
    # visades ett förflutet datum som aktivt (genomlysning 2026-12-16).
    import datetime as _dt
    _ready_dt = cfg.get("spa_target_datetime")
    _ready_on = bool(cfg.get("spa_schedule_enabled")) and _ready_dt is not None \
        and _ready_dt > _dt.datetime.now(_ready_dt.tzinfo)
    import timed_override as _to
    _eco_manual = _to.spa_eco_manual(ov, time.time())
    return {"ok": True, "temp": _n(row.get("spa_temp")), "target": _n(row.get("spa_target")),
            "heater_running": (None if row.get("spa_heater_running") is None and row.get("spa_temp") is None and row.get("spa_power_w") is None else bool(row.get("spa_heater_running"))), "power_w": _n(row.get("spa_power_w")),
            "signal_pct": _n(row.get("spa_signal_pct")), "rf_channel": _n(row.get("spa_rf_channel")),
            "force_heat": bool(cfg.get("spa_force_heat")),
            "force_temp": _to.spa_force_temp(ov) if cfg.get("spa_force_heat") else None,
            "force_until": (int(float(ov["spa_force_heat_until"]))
                            if cfg.get("spa_force_heat") and ov.get("spa_force_heat_until") else None),
            # Eco-flaggan ärligt: manuell Eco som fortfarande gäller (utgången
            # tid = Auto även innan motorn skrivit tillbaka). Faktiskt läge i
            # badet finns inte i sensor_log, så eco_actual är None här.
            "eco": _eco_manual, "eco_manual": _eco_manual, "eco_actual": None,
            "eco_until": (int(float(ov["spa_force_eco_until"]))
                          if _eco_manual and ov.get("spa_force_eco_until") else None),
            "normal_temp": _n(cfg.get("spa_normal_temp")) if cfg.get("spa_normal_temp") is not None else 34,
            "max_temp": _n(cfg.get("spa_max_temp")) if cfg.get("spa_max_temp") is not None else 40,
            "low_temp": _n(cfg.get("spa_low_temp")) if cfg.get("spa_low_temp") is not None else 15,
            "ready_enabled": _ready_on,
            "ready_at": _ready_dt.astimezone(__import__("read_services").local_tz()).strftime("%Y-%m-%dT%H:%M") if _ready_on else None,
            "ready_temp": _n(cfg.get("spa_target_temp")) if _ready_on else None,
            "bath_suggestion": _bath_suggestion(), "bath_windows": _bath_windows(), "bath_mode": ew_settings.get("spa_bath_mode") or "bath",
            "history": [{"t": h.isoformat(), "temp": _n(a), "target": _n(b), "heating": _n(hr)} for h, a, b, hr in hist]}


def _bath_suggestion():
    """Förslag på badtider ur de bad som loggats (smartbox/spa_bath_learn.py)."""
    try:
        import read_services
        import spa_bath_learn
        from datetime import datetime
        return spa_bath_learn.suggest(ew_settings.get("spa_bath_log"), datetime.now(read_services.local_tz()).replace(tzinfo=None))
    except Exception:
        return None


def _bath_windows() -> list:
    """Badtider (smartbox/spa_bath.py, samma som mobilappen)."""
    import spa_bath
    return spa_bath.listing(ew_settings.get("spa_bath_windows"))


@app.post("/api/spa-bath")
async def spa_bath_set(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan ändra badtiderna"}, status_code=403)
    import spa_bath
    try:
        body = await request.json()
        mode = "nobath" if body.get("mode") == "nobath" else "bath"
        saved = spa_bath.clean(body.get("windows"), mode)
    except ValueError as e:
        return JSONResponse({"error": validation_message(e)}, status_code=400)
    ew_settings.update(spa_bath_windows=saved, spa_bath_mode=mode)
    return {"ok": True, "message": spa_bath.summary(saved, mode)}


@app.get("/api/temperatures")
async def api_temperatures():
    """Temperaturer-sidan: rummen är de valda innegivarna (homeassistant.room_temps, samma som appens /api/rooms)."""
    with ENGINE.connect() as c:
        row = _latest_row(c)
    if row is None:
        return {"ok": False, "error": "Ingen data i sensor_log än"}
    rooms = homeassistant.room_temps()        # de valda innegivarna, live (#128 - inga fasta rum)
    return {"ok": True, "indoor_temp": _n(row.get("indoor_temp")), "outdoor_temp": _n(row.get("outdoor_temp")),
            "indoor_humidity": _n(row.get("indoor_humidity")), "rooms": [r for r in rooms if r["temp"] is not None],
            "vent_supply_temp": _n(row.get("vent_supply_temp")), "vent_exhaust_temp": _n(row.get("vent_exhaust_temp")),
            "vent_setpoint_c": _n(row.get("vent_setpoint_c"))}


@app.get("/api/curves")
async def api_curves(day: int = 0):
    """Kurvlabb (wd2): ett dygn timme för timme - elpris, rumstemp, börvärde, utetemp och värmepumpens gång.
    day: -1 igår, 0 idag, 1 imorgon (installationens lokala dygn). Bara uppmätta värden; saknas de blir de null."""
    from datetime import datetime, timedelta
    day = max(-7, min(1, int(day)))
    tz = installation_timezone()
    d0 = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=day)
    d1 = d0 + timedelta(days=1)
    f = lambda v: round(float(v), 2) if v is not None else None
    hours = {}
    with ENGINE.connect() as c:
        for h, ind, out, tgt, comp, ah, hgw, fwd in c.execute(text(local_sql(
                "SELECT date_trunc('hour', timestamp AT TIME ZONE __EW_TIMEZONE__), avg(indoor_temp), avg(outdoor_temp), "
                "avg(target_room_temp), avg(compressor_running), avg(add_heat_pct) FILTER (WHERE add_heat_pct > 0 AND add_heat_pct <= 100), "
                "avg(hgw_running), avg(forward_temp) FROM sensor_log WHERE timestamp >= :a AND timestamp < :b GROUP BY 1 ORDER BY 1")),
                {"a": d0, "b": d1}).fetchall():
            hours[h.strftime("%Y-%m-%dT%H:00")] = {"indoor": f(ind), "outdoor": f(out), "target": f(tgt), "compressor": f(comp),
                                                   "elpatron_pct": f(ah), "hgw": f(hgw), "forward": f(fwd)}
        for h, p in c.execute(text(local_sql(
                "SELECT date_trunc('hour', time_start AT TIME ZONE __EW_TIMEZONE__), avg(sek_per_kwh) FROM elpriser "
                "WHERE time_start >= :a AND time_start < :b GROUP BY 1 ORDER BY 1")), {"a": d0, "b": d1}).fetchall():
            hours.setdefault(h.strftime("%Y-%m-%dT%H:00"), {})["price"] = f(p)
        try:
            for h, t in c.execute(text(local_sql(
                    "SELECT date_trunc('hour', timestamp AT TIME ZONE __EW_TIMEZONE__), avg(temp) FROM weather_forecast "
                    "WHERE timestamp >= :a AND timestamp < :b GROUP BY 1 ORDER BY 1")), {"a": d0, "b": d1}).fetchall():
                hours.setdefault(h.strftime("%Y-%m-%dT%H:00"), {})["outdoor_forecast"] = f(t)
        except Exception:
            pass
    return {"ok": True, "day": day, "date": d0.strftime("%Y-%m-%d"),
            "hours": [{"t": k, **v} for k, v in sorted(hours.items())]}


@app.get("/api/forecast")
async def api_forecast():
    """Prognos-sidan: kommande väder (weather_forecast) och kommande elpriser (elpriser) -
    samma tabeller gpm.py redan planerar mot, bara en vy på dem."""
    with ENGINE.connect() as c:
        weather = c.execute(text(
            "SELECT timestamp, temp, cloud_cover, wind_speed, rain_probability, thunder_probability "
            "FROM weather_forecast WHERE timestamp >= now() ORDER BY timestamp LIMIT 48"
        )).mappings().all()
        prices = c.execute(text(
            "SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= now() ORDER BY time_start LIMIT 48"
        )).fetchall()
    return {"ok": True,
            "weather": [{"t": w["timestamp"].isoformat(), "temp": _n(w["temp"]), "cloud_cover": _n(w["cloud_cover"]),
                         "wind_speed": _n(w["wind_speed"]), "rain_probability": _n(w["rain_probability"]),
                         "thunder_probability": _n(w["thunder_probability"])} for w in weather],
            "prices": [{"t": r[0].isoformat(), "p": float(r[1])} for r in prices]}


@app.get("/api/historylog")
async def api_historylog():
    """Historik-sidan: ew_log (familjelogg + systemhändelser) - de senaste 80 posterna,
    nyast först."""
    with ENGINE.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS ew_log (id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ DEFAULT NOW(), usr TEXT, txt TEXT)"))
        rows = c.execute(text("SELECT ts, usr, txt FROM ew_log ORDER BY ts DESC LIMIT 80")).fetchall()
    return {"ok": True, "entries": [{"ts": r[0].isoformat(), "user": r[1], "text": r[2]} for r in rows]}


NOTIFY_LABELS = {
    "notify_spa_boost": "Spabadet värmer extra (boost)", "notify_spa_reconnect": "Spabadet tappade kontakten och är tillbaka",
    "notify_ev_full": "Elbilen är fulladdad", "notify_price_tip": "Pristips (ovanligt billig/dyr timme)",
    "notify_high_low": "Höglast/baslast byter", "notify_peak_shaving": "Effektvakten griper in",
    "notify_pump_alarm": "Värmepumpen larmar", "notify_pump_mode": "Värmepumpen byter läge",
    "notify_solar_error": "Solcellsväxelriktaren svarar inte", "notify_solar_limit": "Solexporten begränsas/släpps",
}


@app.get("/api/notifications")
async def api_notifications():
    """Aviseringar-sidan: nuvarande på/av-läge för varje aviseringstyp (overrides-
    tabellen, delad med ewapp - samma device/mode-par ewapp:s /api/energy-action:notify
    redan skriver till, bara en läsvy här)."""
    with ENGINE.connect() as c:
        rows = c.execute(text("SELECT device, mode FROM overrides WHERE device LIKE 'notify_%'")).fetchall()
    items = [{"key": r[0], "label": NOTIFY_LABELS.get(r[0], r[0]), "on": str(r[1]).lower() == "true"} for r in rows]
    items.sort(key=lambda i: i["label"])
    return {"ok": True, "items": items}


@app.post("/api/notifications/{key}")
async def set_notification(key: str, request: Request):
    """Växlar en aviseringstyp - samma overrides-tabell/semantik som ewapp:s notify-
    inställningar, så en ändring här syns direkt i ewapp också (och tvärtom)."""
    if key not in NOTIFY_LABELS:
        return JSONResponse({"ok": False, "error": "Okänd aviseringstyp"}, status_code=404)
    v = (await request.json()).get("value")
    with ENGINE.begin() as c:
        c.execute(text(
            "INSERT INTO overrides (device, mode) VALUES (:d, :m) ON CONFLICT (device) DO UPDATE SET mode = :m, updated_at = now()"
        ), {"d": key, "m": "true" if v else "false"})
    return {"ok": True}


def _system_test_tests():
    """Styrtesterna som går att välja (system_test.config_tests) ur installationen."""
    import system_test
    try:
        hc = house_config.load_house_config(HOUSE_CONFIG_FILE)
        bs = house_config.battery_settings(hc)
    except Exception:
        return []
    return system_test.config_tests(hc, bs)


# ---- Veckobrevet (news_signup.py): valfritt fält i installationsguiden och under System, bara ägaren ----
def _news_guard(request: Request):
    role, _ = AUTH.session(request)
    return JSONResponse({"detail": "Bara ägaren"}, status_code=403) if role != "owner" else None


@app.get("/api/news/issues")
async def api_news_issues(request: Request, lang: str = "sv"):
    """Fliken Nyheter: de utskickade veckobreven. Publikt innehåll, så alla inloggade roller får se det."""
    role, _ = AUTH.session(request)
    if role is None:
        return JSONResponse({"detail": "Inte inloggad"}, status_code=401)
    import news_feed
    return {"ok": True, "issues": news_feed.issues(lang)}


@app.get("/api/news")
async def api_news_state(request: Request):
    if (bad := _news_guard(request)) is not None:
        return bad
    import news_signup
    return {"ok": True, **news_signup.state(refresh=True)}


@app.post("/api/news/subscribe")
async def api_news_subscribe(request: Request):
    if (bad := _news_guard(request)) is not None:
        return bad
    import news_signup
    body = await request.json()
    try:
        return {"ok": True, **news_signup.subscribe((body or {}).get("email"), (body or {}).get("lang"))}
    except news_signup.NewsError as e:
        return JSONResponse({"detail": news_signup.public_error_message(e)}, status_code=400)


@app.post("/api/news/cancel")
async def api_news_cancel(request: Request):
    if (bad := _news_guard(request)) is not None:
        return bad
    import news_signup
    try:
        return {"ok": True, **news_signup.cancel()}
    except news_signup.NewsError as e:
        return JSONResponse({"detail": news_signup.public_error_message(e)}, status_code=502)


# ---- Kundportalen/optimeringsmotorn (portal_signup.py): frivillig registrering, bara ägaren ----
@app.get("/api/portal")
async def api_portal_state(request: Request):
    if (bad := _news_guard(request)) is not None:
        return bad
    import portal_signup
    return {"ok": True, **portal_signup.state()}


@app.post("/api/portal/register")
async def api_portal_register(request: Request):
    if (bad := _news_guard(request)) is not None:
        return bad
    import portal_signup
    body = await request.json()
    try:
        return {"ok": True, **portal_signup.register((body or {}).get("email"))}
    except portal_signup.PortalError as e:
        return JSONResponse({"detail": portal_signup.public_error_message(e)}, status_code=400)


@app.post("/api/billing/checkout")
async def api_billing_checkout(request: Request):
    """Köpknapp: checkout-session kopplad till huset via planeraren."""
    if (bad := _news_guard(request)) is not None:
        return bad
    import portal_signup
    body = await request.json() or {}
    return portal_signup.billing_checkout(
        (body or {}).get("interval"), (body or {}).get("success_url"),
        (body or {}).get("cancel_url"))


@app.post("/api/billing/portal")
async def api_billing_portal(request: Request):
    """Kundportalknapp: portal-session direkt för huset, utan e-postkod."""
    if (bad := _news_guard(request)) is not None:
        return bad
    import portal_signup
    body = await request.json() or {}
    return portal_signup.billing_portal((body or {}).get("return_url"))


@app.post("/api/portal/dismiss")
async def api_portal_dismiss(request: Request):
    if (bad := _news_guard(request)) is not None:
        return bad
    import portal_signup
    return {"ok": True, **portal_signup.dismiss()}


# ---- Lampmeny (#889): premium vid registrering, scheman körs lokalt i motorn ----
def _lamp_guard(request: Request):
    import lamp_menu
    role, _ = AUTH.session(request)
    bad = lamp_menu.authorize(role)
    return JSONResponse({"detail": bad[1]}, status_code=bad[0]) if bad else None


@app.get("/api/lamp-menu")
async def api_lamp_menu(request: Request):
    """Menyns läge. Oregistrerad ägare får förklaringen + sin befintliga konfig att se,
    men kan inte ändra; befintliga lampknappar/handredigerad konfig låses inte."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    import lamp_menu
    import portal_signup
    st = portal_signup.state()
    return {"ok": True, "registered": st["registered"], "admin": st["admin"],
            "entitled": st["entitled"], "config": lamp_menu.load()}


@app.get("/api/lamp-menu/entities")
async def api_lamp_menu_entities(request: Request):
    if (bad := _lamp_guard(request)) is not None:
        return bad
    ents = await asyncio.to_thread(discovery.read_all_entities)
    import lamp_menu
    return {"ok": True, **lamp_menu.choices(ents)}


@app.post("/api/lamp-menu")
async def api_lamp_menu_save(request: Request):
    if (bad := _lamp_guard(request)) is not None:
        return bad
    import lamp_menu
    body = await request.json()
    try:
        return {"ok": True, "config": lamp_menu.save((body or {}).get("config"))}
    except lamp_menu.LampError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)


@app.post("/api/lamp-menu/action")
async def api_lamp_menu_action(request: Request):
    """Tänd/släck en grupp direkt från menyn (testknapp), med night_skip/skip som schemana."""
    if (bad := _lamp_guard(request)) is not None:
        return bad
    import lamp_menu
    body = await request.json()
    config = lamp_menu.load()
    group = next((g for g in config["groups"] if g["id"] == (body or {}).get("group")), None)
    action = (body or {}).get("action")
    if group is None or action not in ("on", "off"):
        return JSONResponse({"detail": "Okänd grupp eller åtgärd"}, status_code=400)

    def _send():
        import homeassistant
        homeassistant.update_states()
        ents = lamp_menu.expand(group["entities"], homeassistant._states_cache, config["skip"])
        ns = config["night_skip"]
        if action == "on" and ns.get("entity"):
            import datetime as _dt
            from local_sql import installation_timezone
            h, f, t = _dt.datetime.now(installation_timezone()).hour, ns["from"], ns["to"]
            if (h >= f or h < t) if f > t else (f <= h < t):
                ents = [e for e in ents if e != ns["entity"]]
        if ents:
            homeassistant.post_service(f"homeassistant/turn_{action}", {"entity_id": ents}, timeout=15)
        return ents
    try:
        ents = await asyncio.to_thread(_send)
    except Exception:
        return JSONResponse({"detail": "Home Assistant svarade inte - inget skickades"}, status_code=502)
    if not ents:
        # Punkt 15: tom grupp/nattregel som hoppar över allt är inte
        # "Tänt". Ärligt fel i stället för fake-success.
        return JSONResponse(
            {"detail": "Inga lampor att " + ("tända" if action == "on" else "släcka")
             + " i den sparade gruppen (tom grupp eller nattregeln hoppar över alla). "
             + "Spara gruppen först om du ändrat den."},
            status_code=400)
    return {"ok": True, "entities": ents}


# ---- Grid Rewards (#930): opt-in/ägarskap öppen grund, samordning premium ----
@app.get("/api/grid-rewards")
async def api_grid_rewards(request: Request):
    """Opt-in-läge, status, guide och bokföring. Utan premium visas ägarskapet och
    förklaringen, men ingen Grid Rewards-status läses eller bokförs."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    import grid_rewards
    import portal_signup
    import time as _t
    st = portal_signup.state()
    config = grid_rewards.load()
    return {"ok": True, "registered": st["registered"], "admin": st["admin"],
            "entitled": st["entitled"], "config": config,
            "info": grid_rewards.opt_in_info(config, st["entitled"]),
            "status": grid_rewards.status(config, _t.time(), st["entitled"]),
            "events": grid_rewards.events()[-20:],
            "ledger": grid_rewards.ledger() if st["entitled"] else []}


@app.post("/api/grid-rewards")
async def api_grid_rewards_save(request: Request):
    """Sparar opt-in och ägarskap per enhet (vem/varför/till när i info-texten).
    Öppen grund: att lämna en Tibber-ägd enhet i fred kräver ingen registrering."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    import grid_rewards
    body = await request.json()
    try:
        config = grid_rewards.save((body or {}).get("config"))
    except grid_rewards.GridRewardsError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    grid_rewards.append_events([{"ts": __import__("time").time(), "device": "house",
                                 "kind": "opt_in" if config["opt_in"] else "opt_out",
                                 "text": "Grid Rewards opt-in sparad" if config["opt_in"]
                                         else "Grid Rewards opt-in avstängd"}])
    return {"ok": True, "config": config}


@app.post("/api/grid-rewards/takeover")
async def api_grid_rewards_takeover(request: Request):
    """Manuell övertagning (tar tillbaka enheten med tidsgräns) eller lämna tillbaka."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    import grid_rewards
    import time as _t
    body = await request.json() or {}
    try:
        if body.get("action") == "hand_back":
            config, event = grid_rewards.hand_back(grid_rewards.load(), body.get("device"), _t.time())
        else:
            config, event = grid_rewards.manual_takeover(
                grid_rewards.load(), body.get("device"), _t.time(), body.get("minutes") or 120)
    except grid_rewards.GridRewardsError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    grid_rewards.save(config)
    grid_rewards.append_events([event])
    return {"ok": True, "config": config, "event": event}


@app.post("/api/grid-rewards/compensation")
async def api_grid_rewards_compensation(request: Request):
    """Bokför bekräftad ersättning (premium). Detektion bokförs aldrig."""
    import grid_rewards
    role, _ = AUTH.session(request)
    bad = grid_rewards.authorize(role, premium=True)
    if bad:
        return JSONResponse({"detail": bad[1]}, status_code=bad[0])
    body = await request.json() or {}
    try:
        _rows, row = grid_rewards.record_compensation(
            body.get("amount_kr"), body.get("source"), body.get("period"),
            body.get("device") or "battery", body.get("timing_overlap_kr") or 0.0)
    except grid_rewards.GridRewardsError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    return {"ok": True, "row": row, "ledger_total_kr": grid_rewards.ledger_total_kr()}


# ---- Vem styr vad? (Emil 2026-12-16): ett ägarval per sak, sparas direkt ----
def _control_owners_state():
    """Husets saker med riktiga namn och nuvarande val, för menyn i wd.
    Bilar/batteri förifylls ur installationen; Grid Rewards-enheter som redan
    finns behåller sina avancerade fält (mål, avfärd) i Avancerat-delen."""
    import control_owners
    import grid_rewards
    import lamp_menu
    import time as _t
    cfg = _ev_house_cfg()
    owners = control_owners.load()
    gr = grid_rewards.load_with_fallback(house_config.grid_rewards_config(cfg))
    now = _t.time()

    def owner_of(device_id):
        owner = grid_rewards.effective_owner(gr, device_id, now)
        return owner if owner in ("ew", "tibber", "none") else "ew"

    cars = [{"id": ev["id"], "label": ev.get("name") or ev["id"],
             "owner": owner_of(ev["id"])}
            for ev in cfg.get("evs") or [] if isinstance(ev, dict) and ev.get("id")]
    bat = cfg.get("battery") or {}
    hp = cfg.get("heat_pump") or {}
    spa = cfg.get("spa") or {}
    lamps = lamp_menu.load()
    return {"ok": True, "owners": owners, "cars": cars,
            "battery": {"present": bool(bat.get("enabled")),
                        "label": bat.get("name") or "Husbatteriet",
                        "owner": owner_of("battery"),
                        "mode": owners["battery_mode"] or house_config.battery_settings(cfg)["control"]},
            "pump": {"present": bool(hp.get("enabled")),
                     "label": hp.get("name") or "Värmepumpen", "choice": owners["pump"]},
            "hotwater": {"present": bool(hp.get("enabled")), "choice": owners["hotwater"]},
            "spa": {"present": bool(spa.get("enabled")),
                    "label": spa.get("name") or "Spabadet", "choice": owners["spa"]},
            "lamps": {"present": bool(lamps.get("groups")), "choice": owners["lamps"],
                      "groups": [g["name"] for g in lamps.get("groups") or []]}}


@app.get("/api/control-owners")
async def api_control_owners(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    return _control_owners_state()


@app.post("/api/control-owners")
async def api_control_owners_save(request: Request):
    """Ett tryck = sparat. {id, choice}: car:<id>/battery = ew|tibber|none,
    pump = ew|self, hotwater/spa/lamps = ew|off, battery_mode = styr|samarbete|av."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    import control_owners
    import grid_rewards
    body = await request.json() or {}
    device, choice = str(body.get("id") or ""), str(body.get("choice") or "")
    cfg = _ev_house_cfg()
    try:
        if device.startswith("car:") or device == "battery":
            if device == "battery":
                label = (cfg.get("battery") or {}).get("name") or "Husbatteriet"
                kind, device_id = "battery", "battery"
            else:
                device_id = device[4:]
                ev = next((e for e in cfg.get("evs") or []
                           if isinstance(e, dict) and e.get("id") == device_id), None)
                if ev is None:
                    return JSONResponse({"detail": "Okänd bil"}, status_code=404)
                label, kind = ev.get("name") or device_id, "car"
            gr = grid_rewards.load_with_fallback(house_config.grid_rewards_config(cfg))
            grid_rewards.save(grid_rewards.set_owner(gr, device_id, kind, label, choice))
            if device == "battery" and choice == "ew":
                control_owners.set_choice("battery_mode", "styr")
        else:
            control_owners.set_choice(device, choice)
    except (control_owners.ControlOwnersError, grid_rewards.GridRewardsError) as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    return _control_owners_state()


# ---- Mätareditor + pumpstyrning (#900): öppen grund, owner-only ----
def _owner_guard(request: Request):
    role, _ = AUTH.session(request)
    return None if role == "owner" else JSONResponse({"detail": "Bara ägaren"}, status_code=403)


@app.get("/api/meter-editor")
async def api_meter_editor(request: Request):
    if (bad := _owner_guard(request)) is not None:
        return bad
    import pump_meter
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    return {"ok": True, "config": pump_meter.load(cfg)}


@app.get("/api/meter-editor/entities")
async def api_meter_editor_entities(request: Request):
    if (bad := _owner_guard(request)) is not None:
        return bad
    ents = await asyncio.to_thread(discovery.read_all_entities)
    out = [{"entity": e["e"], "name": e.get("n") or e["e"], "area": e.get("a"),
            "state": e.get("st"), "unit": e.get("u"), "state_class": e.get("sc")}
           for e in ents if str(e.get("e", "")).startswith("sensor.")
           and (e.get("dc") == "power" or e.get("u") in ("W", "kW"))]
    # #974 variant A: förslaget räknas ut här (momentan effekt = huvudmätare,
    # Max/Min/Genomsnittlig/Produktion = fel val) så webben kan förvälja det
    # och stoppa fel val med varning i stället för att användaren gissar.
    import meter_choice
    out = meter_choice.annotate(out)
    rec = meter_choice.recommend_main(out)
    return {"ok": True, "entities": out,
            "recommended_main": rec["entity"] if rec else None,
            "recommended_reason": rec["reason"] if rec else ""}


@app.post("/api/meter-editor")
async def api_meter_editor_save(request: Request):
    if (bad := _owner_guard(request)) is not None:
        return bad
    import pump_meter
    body = await request.json()
    try:
        return {"ok": True, "config": pump_meter.save((body or {}).get("config"))}
    except pump_meter.MeterError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)


@app.get("/api/pump-control")
async def api_pump_control(request: Request):
    if (bad := _owner_guard(request)) is not None:
        return bad
    import pump_shadow
    try:
        hp = house_config.load_house_config(HOUSE_CONFIG_FILE).get("heat_pump") or {}
    except Exception:
        hp = {}
    return {"ok": True, "preset": hp.get("preset"), **pump_shadow.status(hp)}


@app.post("/api/pump-control")
async def api_pump_control_set(request: Request):
    if (bad := _owner_guard(request)) is not None:
        return bad
    import pump_shadow
    body = await request.json() or {}
    try:
        if body.get("confirm") is True:
            try:
                hp = house_config.load_house_config(HOUSE_CONFIG_FILE).get("heat_pump") or {}
            except Exception:
                hp = {}
            # #1121: bind bekräftelsen till just den här pumpen (preset/
            # entiteter) så den överlever omstart men inte ett pumpbyte.
            # Går configen inte att läsa binds den till tom config och
            # allowed() säger ärligt nej tills ägaren bekräftar igen.
            st = pump_shadow.confirm(body.get("exclusive") is True, hp)
        else:
            st = pump_shadow.back_to_shadow()
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    return {"ok": True, **st}


@app.get("/api/ferroamp-commissioning")
async def api_ferroamp_commissioning(request: Request):
    """#1049: Ferroamp EnergyHub-kortet i Inställningar (driftsättning utan YAML)."""
    if (bad := _owner_guard(request)) is not None:
        return bad
    import ferroamp_commissioning
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    return {"ok": True, "writable": _config_writable(), **ferroamp_commissioning.status(cfg)}


@app.post("/api/ferroamp-commissioning")
async def api_ferroamp_commissioning_set(request: Request):
    if (bad := _owner_guard(request)) is not None:
        return bad
    if not _config_writable():
        return JSONResponse({"detail": "Den här installationen sparar inte från webben. Ladda ner filen i stället."},
                            status_code=409)
    import tempfile
    import yaml as _yaml
    import ferroamp_commissioning
    body = await request.json() or {}
    try:
        with open(HOUSE_CONFIG_FILE, encoding="utf-8") as current:
            existing = _yaml.safe_load(current) or {}
        if not isinstance(existing, dict):
            raise ValueError("Configuration must be a mapping")
    except Exception:
        return JSONResponse({"detail": "Konfigurationen kunde inte läsas."}, status_code=409)
    updated, error = ferroamp_commissioning.apply(existing, body)
    if error:
        return JSONResponse({"detail": error}, status_code=400)
    yaml_text = _yaml.safe_dump(updated, allow_unicode=True, sort_keys=False)
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", encoding="utf-8") as candidate:
            candidate.write(yaml_text)
            candidate.flush()
            checked = house_config.load_house_config(candidate.name)
            house_config.build_battery_driver(checked)
            house_config.build_solar_driver(checked)
    except Exception:
        return JSONResponse({"detail": "Konfigurationen kunde inte uppdateras. Den befintliga filen har inte ändrats."},
                            status_code=409)
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
        f.write(yaml_text)
    return {"ok": True, **ferroamp_commissioning.status(updated),
            "message": "Sparat. Motorn startar om och läser in den nya inställningen inom en minut."}


@app.get("/api/homey-devices")
async def api_homey_devices(request: Request):
    """#1046: Homey-enheter EnergyWizard kan använda, med förslag på configutdrag.
    Läser bara; nyckeln (HOMEY_API_KEY) lämnar aldrig servern."""
    if (bad := _owner_guard(request)) is not None:
        return bad
    import homey_discovery
    try:
        res = await asyncio.to_thread(homey_discovery.scan)
    except Exception:
        res = {"configured": True, "reachable": False, "devices": []}
    return {"ok": True, **res}


@app.get("/api/system_test")
async def api_system_test(request: Request):
    """"Testa ditt system": vilka tester som finns och hur det gick (smartbox/system_test.py). Motorn skriver förloppet i
    överstyrningen system_test_status; webben läser bara."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren"}, status_code=403)
    status, requested = _system_test_snapshot()
    return {"ok": True, "tests": _system_test_tests(), "eligible": True,
            "reason": "", "status": status, "requested": requested}


@app.post("/api/system_test/start")
async def api_system_test_start(request: Request):
    """Begär testet (bara ägaren, och bara med uttryckligt bekräftande). Läsningarna körs alltid; styrtesterna väljs i tests.
    Motorn startar det inom tio sekunder."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"detail": "Bara ägaren kan starta testet"}, status_code=403)
    body = await request.json()
    if body.get("confirm") is not True:
        return JSONResponse({"detail": "Bekräfta att testet får skicka kommandon till batteriet"}, status_code=400)
    avail = {t["id"] for t in _system_test_tests() if t["eligible"]}
    picked = body.get("tests")
    picked = [t for t in picked if t in avail] if isinstance(picked, list) else sorted(avail)
    ok, error, code = _request_system_test(picked)
    if not ok:
        return JSONResponse({"detail": error}, status_code=code)
    return {"ok": True, "message": "Testet startar inom några sekunder."}


@app.post("/api/car/{car}/action")
async def proxy_car_action(car: str, request: Request):
    """Elbil-sidan: start/max/stop/auto-laddning + värm/stoppa klimatet - ewapp:s egen
    car_command()/heat_on/heat_off, bara anropad härifrån också."""
    if not car_log.car_id_ok(car):
        return JSONResponse({"detail": "Okänd bil"}, status_code=404)
    body = await request.json()
    if body.get("kind") not in ("start", "max", "set", "stop", "auto", "heat_on", "heat_off"):
        return JSONResponse({"detail": "Okänd åtgärd"}, status_code=400)
    return await _ewapp_proxy(f"/api/car/{car}/action", body)


@app.post("/api/home-action/{what}")
async def proxy_home_action(what: str, request: Request):
    """Spabad-sidan: spa_heat/spa_auto/spa_eco, Värmepump-sidan: heat/hotwater/away - ewapp:s
    /api/home/{what}. Eget pathnamn (inte /api/home/{what}) så det inte krockar med en
    egen framtida webdashboard-endpoint under /api/home."""
    if what not in ("heat", "hotwater", "spa_heat", "spa_auto", "spa_eco", "spa_ready", "away", "away_return"):
        return JSONResponse({"detail": "Okänd åtgärd"}, status_code=404)
    body = await request.json()
    return await _ewapp_proxy(f"/api/home/{what}", body)


@app.post("/api/electricity-support-rule")
async def proxy_electricity_support_rule(request: Request):
    """Elstödsregeln ändras i ewapp (samma validering/lagring som mobilen)."""
    return await _ewapp_proxy("/api/electricity-support-rule", await request.json())


@app.post("/api/energy-action/{what}")
async def proxy_energy_action(what: str, request: Request):
    """Solceller-sidan: manuell exportgräns, prisgolv, avisering på/av - ewapp:s
    /api/energy/{what}."""
    if what not in ("limit", "auto", "notify"):
        return JSONResponse({"detail": "Okänd åtgärd"}, status_code=404)
    body = await request.json()
    return await _ewapp_proxy(f"/api/energy/{what}", body)


@app.get("/api/schedule")
async def schedule_get():
    """Laddschemat för hela veckan per bil (mobilappens /api/schedule)."""
    try:
        r = requests.get(f"{EWAPP_URL}/api/schedule", cookies={"ew": _ewapp_cookie()}, timeout=25)
        return JSONResponse(r.json(), status_code=r.status_code)
    except Exception as e:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)


@app.post("/api/schedule")
async def proxy_schedule(request: Request):
    """Elbil-sidan: redigera laddschemat (klar kl/nivå per veckodag) - ewapp:s
    /api/schedule, samma ev_charging_schedule-tabell vi redan läser i /api/car."""
    return await _ewapp_proxy("/api/schedule", await request.json())


@app.get("/api/schedule/climate")
async def climate_schedule_get():
    """Kupévärme till ett klockslag (#233), samma svar som mobilappen."""
    try:
        r = requests.get(f"{EWAPP_URL}/api/schedule/climate", cookies={"ew": _ewapp_cookie()}, timeout=25)
        return JSONResponse(r.json(), status_code=r.status_code)
    except Exception:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)


@app.post("/api/schedule/climate")
async def proxy_climate_schedule(request: Request):
    return await _ewapp_proxy("/api/schedule/climate", await request.json())


def _legionella_last(c, temp):
    """Senaste gången varmvattnet nådde legionellatemperaturen (samma regel som motorn: högst 0,5 °C under), inom 90 dygn."""
    try:
        t = float(temp if temp is not None else 60.0) - 0.5
        r = c.execute(text("SELECT MAX(timestamp) FROM sensor_log WHERE timestamp > now() - interval '90 days' AND water_temp >= :t"),
                      {"t": t}).first()
        import hot_water_hygiene
        hp = house_config.load_house_config(HOUSE_CONFIG_FILE).get("heat_pump") or {}
        return hot_water_hygiene.last_event(r[0] if r and r[0] else None, hp.get("hygiene_reset_at"))
    except Exception:
        return None


@app.post("/api/settings-action")
async def proxy_setting(request: Request):
    """Elförbrukning-sidan (effektvakt på/av + effektgräns) och Värmepump-sidan
    (billig/dyr måltemperatur) - ewapp:s /api/settings, begränsat till de nycklar
    webdashboards sidor faktiskt visar kontroller för."""
    body = await request.json()
    if body.get("key") not in ("peak_shaving_enabled", "power_limit_kw", "temp_cheap", "temp_expensive",
                               "indoor_min", "indoor_max", "fuse_size_a",
                               "spa_normal_temp", "spa_max_temp", "spa_low_temp", "legionella_days", "legionella_temp"):
        return JSONResponse({"detail": "Okänd inställning"}, status_code=400)
    if body.get("key") == "fuse_size_a" \
            and AUTH.session(request)[0] != "owner":
        # Säkringsstorleken är ägarens val (samma grind som
        # /api/verification/fuse); annars kunde en familje-/gästroll
        # ändra motorns skyddsgräns utan att valet sparades.
        return JSONResponse({"detail": "Bara ägaren kan välja huvudsäkring"},
                            status_code=403)
    return await _ewapp_proxy("/api/settings", body)


@app.post("/api/secure")
async def secure(request: Request):
    """Lösenordet igen innan ett lås-/luckokommando går igenom - samma 10-minutersfönster
    som ewapp:s /api/secure, men verifierat lokalt (delad PASSWORD) istället för proxat,
    så webdashboard kan sätta sin egen ew2-kaka utan en extra nätverksrunda."""
    ip = AUTH.client_ip(request)
    if _secure_fails.get(ip, (0, 0))[0] >= 5 and time.time() - _secure_fails[ip][1] < 900:
        return JSONResponse({"detail": "För många försök – vänta en stund"}, status_code=429)
    body = await request.json()
    role, user = AUTH.session(request)
    expected = AUTH.user_password(user or "", role)   # Ingress: HA-namn, men rollen är owner
    if not expected or not _ct_eq(str(body.get("password", "")), expected):
        _secure_fails[ip] = (_secure_fails.get(ip, (0, 0))[0] + 1, time.time())
        return JSONResponse({"detail": "Fel lösenord"}, status_code=401)
    _secure_fails.pop(ip, None)
    exp = int(time.time()) + 600
    r = JSONResponse({"ok": True, "until": exp})
    r.set_cookie("ew2", f"{exp}." + hmac.new(_EWAPP_SECRET, ("sec" + str(exp)).encode(), hashlib.sha256).hexdigest(), max_age=600, httponly=True, secure=webauth.is_https(request), samesite="lax", path="/")
    return r


@app.post("/api/tesla/access")
async def proxy_tesla_access(request: Request):
    """Lås/lås upp bilen, öppna/stäng luckor - ewapp:s /api/tesla/access. Allt utom 'lock'
    kräver en färsk /api/secure härifrån (INTE bara ewapp:s egen, se ovan) innan vi ens
    försöker proxa - annars kunde vem som helst med ett inloggat webdashboard-fönster
    låsa upp bilen utan att ange lösenordet igen."""
    body = await request.json()
    what = body.get("what")
    if what not in ("lock", "unlock", "trunk", "frunk"):
        return JSONResponse({"detail": "Okänd åtgärd"}, status_code=400)
    if what != "lock" and not _secure_ok(request):
        return JSONResponse({"detail": "secure"}, status_code=403)
    car = next((c.get("key") for c in _ewapp_cars() if c.get("access")), None)   # bilen som har lås valda i installationen
    if not car:
        return JSONResponse({"detail": "Ingen bil har lås valda i installationen"}, status_code=404)
    return await _ewapp_proxy(f"/api/car/{car}/access", body, extra_cookies={"ew2": request.cookies.get("ew2", "")})


@app.get("/api/tesla/access-state")
async def tesla_access_state():
    """Lås-/luckostatus (låst/upplåst, bak-/frontlucka öppen) för Elbil-sidan - ewapp:s
    egen /api/state beräknar redan det här (live HA-läsning), vi plockar bara ut biten för
    Tesla istället för att läsa HA-entiteterna en gång till här."""
    try:
        r = requests.get(f"{EWAPP_URL}/api/state", cookies={"ew": _ewapp_cookie()}, timeout=25)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        return JSONResponse({"detail": "Nådde inte ewapp"}, status_code=502)
    car = next((c for c in data.get("cars", []) if c.get("access")), None)
    return {"ok": True, "access": car.get("access") if car else None, "car": car.get("name") if car else None}


def _install_guide(res: dict) -> dict:
    """Installationsguide A ur en skanning: checklista, kända fakta (ort/
    elområde från HA - frågas aldrig), rangordnade mätare med förvalt
    förslag och sparat läge så guiden går att återuppta."""
    import ew_settings
    import install_guide
    return install_guide.build_guide(
        res, progress=ew_settings.get("install_guide_progress"))


@app.get("/api/install-guide")
async def api_install_guide(request: Request):
    """Guidens läge utan ny skanning (kända fakta + var man var)."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    return {"ok": True, **_install_guide({})}


@app.post("/api/install-guide/progress")
async def api_install_guide_progress(request: Request):
    """Spara var i checklistan man är, så guiden minns det till nästa gång."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import ew_settings
    import install_guide
    body = await request.json()
    progress = install_guide.normalize_progress(body)
    ew_settings.update(install_guide_progress=progress)
    return {"ok": True, "progress": progress}


@app.post("/api/discover")
async def api_discover():
    """Entitetsväljare (Inställningar-sidan): skannar husets riktiga Home Assistant
    efter kandidat-entiteter per kategori. Live-anrop mot HA, bara på knapptryck -
    inte cachat/automatiskt som /api/overview."""
    try:
        res = {"ok": True, **discovery.discover_house()}
        try:
            import funnel
            # Roll+antal, aldrig entitets-ID: så går det att svara på
            # "vad föreslog skanningen?" när ett hus fastnar efter den.
            _roles = funnel.scan_roles_from_discovery(res)
            # Helt tomt OCH inga givare alls sedda: HA nåddes kanske inte.
            # Då markeras skanningen ofullständig i stället för att ljuga
            # "ingenting finns" (discovery returnerar tomt även vid HA-fel).
            _saw = bool(_roles or res.get("power_sensors")
                        or res.get("compressor_sensors")
                        or any((res.get("heat_pump_candidates") or {}).values()))
            funnel.record_scan(_roles, complete=_saw)
        except Exception:
            pass
    except Exception as e:
        return {"ok": False, "error": "Kunde inte skanna Home Assistant"}
    try:                                                   # sparad pump ska gå att ta bort även när skanningen inte hittar den
        _hp = house_config.load_house_config(HOUSE_CONFIG_FILE).get("heat_pump") or {}
        if _hp.get("enabled") or _hp.get("driver"):
            res["configured_heat_pump"] = {"driver": _hp.get("driver"),
                                           "enabled": bool(_hp.get("enabled"))}
    except Exception:
        pass
    if not res.get("cars"):                               # #1186: inaktiverad bil syns inte i states
        try:
            res["disabled_car_entities"] = discovery.disabled_car_hints_live()
        except Exception:
            res["disabled_car_entities"] = []
    res["form"] = _wizard_form()                          # #173: tidigare sparade val fylls i även efter ny skanning
    try:
        res["install_guide"] = _install_guide(res)
    except Exception:
        pass                                              # guiden är hjälp, skanningen gäller ändå
    try:                                                   # #168: senaste skanningen visas igen när man kommer tillbaka
        import json as _json
        res["scanned_at"] = time.time()
        tmp = _last_discovery_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            _json.dump(res, f, ensure_ascii=False)         # utan learned_limits: de räknas om varje visning
        os.replace(tmp, _last_discovery_path())
    except Exception as e:
        print(f"⚠️ Kunde inte spara senaste skanningen: {e}")
    return _attach_learned_limits(_annotate_configured_cars(res))


def _annotate_configured_cars(res):
    """Skanningen får aldrig se ut att ersätta en konfigurerad bil (#983):
    föreslagen generisk bil annoteras med befintlig bil (id/kWh/namn) så
    UI:t visar "redan konfigurerad — värdena behålls" i stället för 60 kWh."""
    try:
        evs = [e for e in (house_config.load_house_config(HOUSE_CONFIG_FILE).get("evs") or []) if isinstance(e, dict)]
    except Exception:
        evs = []
    if not evs:
        return res
    for c in res.get("cars") or []:
        if not isinstance(c, dict):
            continue
        # Sparad skanning kan ha configured_id utan configured_kwh (Anton
        # 2026-12-17 visade 60) — uppdatera alltid mot aktuell konfig.
        match = next((e for e in evs if e.get("id") in (c.get("configured_id"), c.get("id"), c.get("driver"))), None)
        if match is None and len(evs) == 1 and (c.get("driver") == "generic_ev" or not c.get("battery_kwh")):
            match = evs[0]
        if match:
            c["configured_id"] = match.get("id")
            c["configured_kwh"] = match.get("battery_kwh")
            c["configured_name"] = house_config.car_display_name(match)
    return res


def _last_discovery_path() -> str:
    return os.path.join(os.path.dirname(ew_settings.PATH) or ".", "last_discovery.json")


def _wizard_form_path() -> str:
    return os.path.join(os.path.dirname(ew_settings.PATH) or ".", "wizard_form.json")


def _wizard_form():
    try:
        import json as _json
        with open(_wizard_form_path(), encoding="utf-8") as f:
            return _json.load(f)
    except Exception:
        return None


def _attach_learned_limits(res):
    """Faser och maxström motorn lärt sig (ev_limits). Räknas om vid varje visning, skrivs inte in i konfigurationen."""
    import ev_limits
    saved = ew_settings.get("learned_ev")
    res["learned_limits"] = ev_limits.LimitLearner(saved if isinstance(saved, dict) else None).for_guide()
    return res


@app.post("/api/discover/form")
async def api_discover_form(request: Request):
    """#173: guidens val (ikryssat, bilnamn, batteristorlek) sparas när man sparar installationen."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    body = await request.json()
    if not isinstance(body, dict) or len(str(body)) > 20000:
        return JSONResponse({"error": "Ogiltigt"}, status_code=400)
    import json as _json
    tmp = _wizard_form_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        _json.dump(body, f, ensure_ascii=False)
    os.replace(tmp, _wizard_form_path())
    return {"ok": True}


@app.get("/api/discover/last")
async def api_discover_last(request: Request):
    """Senaste skanningens resultat (sparat på servern, #168) - eller ok: False om ingen skanning gjorts."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    try:
        import json as _json
        with open(_last_discovery_path(), encoding="utf-8") as f:
            res = _json.load(f)
    except Exception:
        return {"ok": False}
    res["form"] = _wizard_form()
    try:
        res["install_guide"] = _install_guide(res)
    except Exception:
        pass
    return _attach_learned_limits(_annotate_configured_cars(res))


@app.get("/api/modbus-current")
async def api_modbus_current():
    """Aktuell Modbus-anslutning (Emil 2026-12-17: kortet ska visa vad som
    redan är anslutet, t.ex. Thermia via Husdata H66 på IP:502)."""
    try:
        hp = house_config.load_house_config(HOUSE_CONFIG_FILE).get("heat_pump") or {}
    except Exception:
        hp = {}
    conn = hp.get("connection") or {}
    host = conn.get("modbus_host") or hp.get("host")
    return {"ok": True, "enabled": bool(hp.get("enabled")), "driver": hp.get("driver"),
            "host": host, "port": conn.get("modbus_port") or hp.get("port") or (502 if host else None)}


@app.post("/api/house-config/husdata")
async def api_adopt_husdata(request: Request):
    """#1012: Husdata-pumpen som sökningen hittade sparas direkt (ingen .env, ingen omstart)."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan spara"}, status_code=403)
    if not _config_writable():
        return JSONResponse({"error": "Den här installationen sparar inte från webben. Lägg heat_pump.connection.modbus_host i house_config.yaml."}, status_code=409)
    import husdata_adopt
    import yaml as _yaml
    body = await request.json()
    cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    try:
        cfg, msg = husdata_adopt.apply(cfg, body.get("ip"))
    except ValueError as exc:
        reasons = {"invalid_ip": "Ogiltig adress",
                   "other_driver": "En annan värmepump styrs redan. EnergyWizard tar inte över den, så det blir aldrig två som styr samma pump."}
        return JSONResponse({"error": reasons.get(str(exc), "Ogiltig adress")}, status_code=400)
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
        _yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    return {"ok": True, "message": msg + ". Motorn läser in den inom en minut. Skuggläget gäller som förut."}


@app.post("/api/discover-modbus")
async def api_discover_modbus(request: Request):
    """Eget, valfritt steg - söker efter en Husdata-värmepump på det lokala nätverket
    (för installationer utan PUMP_IP satt alls). EN RIKTIG nätverksoperation (probear
    andra enheter på användarens LAN), därför en separat knapp i gränssnittet, aldrig
    en del av /api/discover. Körs i tråd så den inte blockerar servern i upp till en
    minut (pump.scan_for_husdata gör ett blockerande nätverksanrop per kandidat-IP)."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"ok": False, "error": "Bara ägaren"}, status_code=403)
    try:
        found = await asyncio.to_thread(pump.scan_for_husdata)
        return {"ok": True, "found": found}
    except Exception as e:
        return {"ok": False, "error": "Kunde inte söka på nätverket"}


def _home_search_owner(request: Request):
    role, _ = AUTH.session(request)
    return role == "owner"


def _ha_ws_result(msg_type: str, payload: dict | None = None):
    """Ett läsande websocket-anrop mot HA (energipanel m.m.), eller None."""
    try:
        import charger_history
        import homeassistant
        url = charger_history.ws_url(homeassistant._BASE)
        token = homeassistant._HEADERS.get("Authorization", "").replace(
            "Bearer ", "")
        if not url or not token:
            return None
        ws = charger_history._connect(url)
        try:
            hello = json.loads(ws.recv())
            if not isinstance(hello, dict) or \
                    hello.get("type") != "auth_required":
                return None
            ws.send(json.dumps({"type": "auth", "access_token": token}))
            if json.loads(ws.recv()).get("type") != "auth_ok":
                return None
            ws.send(json.dumps({"id": 1, "type": msg_type,
                                **(payload or {})}))
            return charger_history._recv_result(ws, 1)
        finally:
            ws.close()
    except Exception:
        return None


def _run_home_search(ha_only: bool = False) -> dict:
    """Sök i mitt hem A: HA + MQTT + Modbus + LAN parallellt i trådar.

    Bara läsning överallt. Modbus probas bara med känd registersignatur
    (Husdata), MQTT prenumererar kort på discovery-topics, LAN lyssnar
    efter SSDP/mDNS. Hittat är inte styrt: ägaren väljs på kortet och
    skuggläge gäller som förut.
    """
    import concurrent.futures

    import home_search
    import mqtt_bridge

    def ha_leg():
        try:
            result = discovery.discover_house()
            return home_search.ha_candidates(result), result
        except Exception:
            return [], {}

    def mqtt_leg():
        broker = mqtt_bridge.config()
        if not broker:
            # #1013: broker hittas via HA:s MQTT-integration om möjligt.
            entries = _ha_ws_result("config_entries/get",
                                    {"domain": "mqtt"})
            if entries:
                return {"ok": False, "configured": True, "devices": [],
                        "why": "Home Assistant har en MQTT-integration. "
                               "Tryck Använd den under Home Assistant via MQTT, "
                               "så söker vi där också."}
        return home_search.probe_mqtt(broker)

    def modbus_leg():
        try:
            return pump.scan_for_husdata()
        except Exception:
            return []

    # ha_only (auto-skanning vid första öppning): bara Home Assistant som
    # redan är anslutet, läsande. Inga LAN-prober, så inget samtycke krävs
    # och inget på nätverket rörs. Full sökning kräver fortfarande consent.
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            "ha": pool.submit(ha_leg),
            "energy": pool.submit(_ha_ws_result, "energy/get_prefs"),
            "ha_config": pool.submit(_ha_ws_result, "get_config"),
        }
        if not ha_only:
            futures.update({
                "mqtt": pool.submit(mqtt_leg),
                "modbus": pool.submit(modbus_leg),
                "ssdp": pool.submit(home_search.probe_ssdp),
                "mdns": pool.submit(home_search.probe_mdns),
            })
        done = {}
        for name, future in futures.items():
            try:
                done[name] = future.result(timeout=90)
            except Exception:
                done[name] = None
    ha_devices, _discovery = done.get("ha") or ([], {})

    def ftw_leg():
        """Auto-upptäckt FTW: sök nätverket, provkör drivrutiner läsande,
        föreslå. Körs efter HA/LAN så märkesledtrådarna kan styra vilken
        drivrutin som provas först på varje värd."""
        try:
            import ftw_discovery
            import urllib.parse
            base = homeassistant.clean_env_value(os.environ.get("PUMP_IP")) or homeassistant.HA_IP
            if not base and homeassistant.HA_URL:
                base = urllib.parse.urlparse(homeassistant.HA_URL).hostname
            if not base:
                base = next((a for a in _local_addresses()
                             if ftw_discovery.private_subnet(a)), None)
            hints = []
            for device in ha_devices or []:
                hints += [str(device.get(k) or "") for k in
                          ("name", "maker", "model", "integration")]
            for result in (done.get("ssdp") or {}, done.get("mdns") or {}):
                for device in result.get("devices") or []:
                    hints += [str(device.get(k) or "") for k in
                              ("name", "maker", "model", "fingerprint")]
            return ftw_discovery.discover(base, hints=[h for h in hints if h])
        except Exception:
            return {"ok": False, "proposals": [],
                    "why": "FTW-autoupptäckten kunde inte köras här."}

    try:
        ftw_result = ({'ok': False, 'proposals': [], 'why': ''} if ha_only else ftw_leg())
    except Exception:
        ftw_result = {"ok": False, "proposals": [], "why": ""}
    checks = {
        "ha_reachable": bool(ha_devices) or done.get("ha_config") is not None,
        "disk": _disk_free_ok(),
    }
    # #1016: token, klocka och version i förkontrollen, inte bara nåbarhet.
    checks.update(_precheck_ha_token_clock())
    try:
        import update_check
        upd = update_check.status()
        if upd and upd.get("latest"):
            checks["version"] = not upd.get("outdated")
    except Exception:
        pass
    # MQTT av med flit (ingen broker inställd, ingen HA-integration) är
    # inget fel och ska inte varna.
    mqtt_result = done.get("mqtt") or {}
    if mqtt_result.get("configured") is not False:
        checks["mqtt_broker"] = bool(mqtt_result.get("ok"))
    # Docker-nätvarning bara när den faktiskt döljer något: hittades
    # enheter via Modbus mot känd adress fungerar vägen, då ingen varning.
    # En varning, inte två (förkontroll + bridge-kort sa samma sak).
    bridge = None if done.get("modbus") else \
        home_search.docker_bridge_hint(_local_addresses(), None)
    result = home_search.search_home(
        ha_devices=ha_devices,
        mqtt_result=done.get("mqtt") or {},
        modbus_found=done.get("modbus") or [],
        lan_results=[done.get("ssdp") or {}, done.get("mdns") or {}],
        energy_prefs=done.get("energy"),
        checks=checks, ftw_result=ftw_result)
    # Givar-/mätargap som guide-steg (veckokoll punkt 5): samma skannings
    # innegivar-/mätarförslag med verkligt värde, ett tryck sparar via
    # auto-found-vägen. Ingen omskanning för att fylla gapet.
    try:
        import auto_found as _af
        _cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        _cfg = {}
    try:
        result["gap_proposals"] = [
            p for p in _af.proposals(
                _cfg, _discovery,
                dismissed=ew_settings.get("auto_found_dismissed") or [],
                settings=ew_settings.load())
            if p.get("kind") in ("attach_indoor_sensor", "attach_meter")]
    except Exception:
        result["gap_proposals"] = []
    result["known_facts"] = home_search.known_house_facts(
        done.get("ha_config"), _install_guide({}).get("known"))
    if bridge:
        result["docker_bridge"] = bridge
    # #1016: bas för djup-länkar i förkontrollen. Som tillägg (Ingress) ligger HA på samma origin.
    result["ha_ui"] = "" if homeassistant.SUPERVISOR_TOKEN else ((homeassistant.HA_URL or "").rstrip("/") or None)
    # Godkänn/spara (Emil 2026-12-24 punkt 1): discovery-resultatet är
    # det guiden sparar ur (entiteter, drivrutiner, presets). Det cachas
    # på servern bredvid sökresultatet så ett tryck på godkänn-kortet
    # kan spara riktig utrustning i house_config — förut sparades bara
    # ägarval som ingen läste (fake-success, Tumba c01fceaf).
    _cache_home_search(result, _discovery)
    return result


def _precheck_ha_token_clock() -> dict:
    """#1016: gäller token (inte 401) och går klockan rätt mot HA:s (Date-huvudet, högst 2 min fel)?
    Tomt när HA inte svarar alls - då säger ha_reachable redan det."""
    import email.utils
    import homeassistant
    try:
        r = requests.get(f"{homeassistant._BASE}/", headers=homeassistant._HEADERS, timeout=5,
                         verify=homeassistant._VERIFY)
    except Exception:
        return {}
    out = {"ha_token": r.status_code != 401}
    try:
        ha_now = email.utils.parsedate_to_datetime(r.headers.get("Date")).timestamp()
        out["clock_dns"] = abs(ha_now - time.time()) <= 120
    except Exception:
        pass
    return out


def _local_addresses() -> list:
    import socket as _socket
    try:
        return [_socket.gethostbyname(_socket.gethostname())]
    except Exception:
        return []


_STORAGE_CACHE: dict = {}


@app.get("/api/storage-health")
async def api_storage_health():
    """#1021: disk och databas, med varning långt före full disk. Bara läsning, cachas tio minuter."""
    import time
    from datetime import datetime

    import storage_watch
    from starlette.concurrency import run_in_threadpool

    hit = _STORAGE_CACHE.get("v")
    if hit and time.time() - hit[0] < (600 if hit[1].get("db_ok") is not False else 60):
        return hit[1]

    def _load():
        info = {}
        try:
            import storage_watch
            disk = storage_watch.measure_disk()
            info.update(disk_pct=disk.used / disk.total * 100, disk_free_gb=disk.free / 1e9)
        except Exception:
            pass
        try:
            with ENGINE.connect() as c:
                info["db_total_gb"] = c.execute(text("SELECT pg_database_size(current_database())")).scalar() / 1e9
                info["sensor_log_gb"] = c.execute(text("SELECT pg_total_relation_size('sensor_log')")).scalar() / 1e9
            info["db_ok"] = True
        except Exception:
            info["db_ok"] = False       # #457: UI ska säga att databasen är nere, inte tiga
        day = datetime.now(installation_timezone()).date().isoformat()
        # Husfilen kan saknas (första installationen, smoke-test): då mäts
        # disken ändå, bara tillväxtproven uteblir - aldrig 500 på Översikt.
        try:
            before = ew_settings.get("storage_samples")
        except Exception:
            before = None
        samples = storage_watch.record(before, day, info.get("db_total_gb"))
        if samples != before:
            try:
                ew_settings.update(storage_samples=samples)
            except Exception:
                pass
        return storage_watch.assess(info, samples)

    out = await run_in_threadpool(_load)
    _STORAGE_CACHE["v"] = (time.time(), out)
    return out


_CONNECTION_CACHE: dict = {}


@app.get("/api/connection-health")
async def api_connection_health():
    """#1021: kvitto per koppling i UI - svarar elmätare/bil/laddbox/sol just nu?

    Samma enheter och tystnadsregel som contact_watch-larmen i motorn.
    Svarar Home Assistant inte alls blir läget unknown, aldrig silent:
    då vet vi inte om det är enheten eller hela HA som är borta. Bara
    läsning, cachas en minut så Översikt inte hämtar alla HA-states ofta.
    """
    import time

    import contact_watch
    from starlette.concurrency import run_in_threadpool

    hit = _CONNECTION_CACHE.get("v")
    if hit and time.time() - hit[0] < 60:
        return hit[1]

    def _load():
        states = {}
        try:
            if homeassistant.configured() and homeassistant.update_states():
                states = homeassistant.states_snapshot(fetch=False)
        except Exception:
            states = {}
        rows = contact_watch.status(_ev_house_cfg(), states)
        return {"ok": True, "ha_reachable": bool(states), "connections": rows}

    out = await run_in_threadpool(_load)
    _CONNECTION_CACHE["v"] = (time.time(), out)
    return out


def _disk_free_ok() -> bool:
    try:
        import storage_watch
        return storage_watch.measure_disk().free > 200 * 1024 * 1024
    except Exception:
        return True


# ------------------------------------------------ godkänn/spara (2026-12-24)
# Emil punkterna 1,2,3,5,6: ett tryck sparar rekommenderade enheter i
# house_config (samma sparflöde som guiden), snapshot/ångra, skuggläge
# på för hus utan skarp-kvitto, equipment_saved sant först när configen
# verkligen innehåller utrustningen — aldrig fake-success. Rotorsaken
# var att approve-all bara skrev home_search_owners som ingen läste.

def _last_home_search_path() -> str:
    return os.path.join(os.path.dirname(ew_settings.PATH) or ".",
                        "last_home_search.json")


def _cache_home_search(result: dict, discovery: dict | None) -> None:
    try:
        import json as _json
        tmp = _last_home_search_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            _json.dump({"at": time.time(), "result": result,
                        "discovery": discovery or {}}, f,
                       ensure_ascii=False)
        os.replace(tmp, _last_home_search_path())
    except Exception:
        pass          # cachen är hjälp; sökningen gäller ändå


def _cached_home_search() -> dict | None:
    try:
        import json as _json
        with open(_last_home_search_path(), encoding="utf-8") as f:
            data = _json.load(f)
        return data if isinstance(data, dict) and data.get("result") else None
    except Exception:
        return None


def _record_approve_shown(result: dict, scan_at) -> None:
    try:
        import funnel
        plan = (result or {}).get("approval") or {}
        funnel.record_approve_shown(len(plan.get("recommended") or []),
                                    len(plan.get("uncertain") or []),
                                    scan_at=scan_at)
    except Exception:
        pass


# Discovery-nyckel per enhetskind (samma som home_search._KIND_BY_KEY,
# omvänd) — sel-formen _build_house_config_yaml förväntar sig.
_SEL_KEY_BY_KIND = {"heat_pump": "heat_pump", "solar": "solar",
                    "battery": "battery", "spa": "spa",
                    "meter": "power_meter"}


def _discovery_item_for(device: dict, discovery: dict):
    """Discovery-posten bakom ett sök-kort, matchad på kind + delade
    entiteter (starkast) eller namn. None när kortet inte kommer ur
    HA-skanningen (då avgör vägen om det går att spara)."""
    import home_search
    kind = device.get("kind")
    ha_path = next((p for p in device.get("paths") or []
                    if p.get("source") == "ha"), None)
    if ha_path is None:
        return None, None
    entities = set(ha_path.get("entities") or [])
    candidates = []
    for cand in home_search.ha_candidates(discovery or {}):
        if cand.get("kind") != kind:
            continue
        cand_entities = set()
        for path in cand.get("paths") or []:
            cand_entities.update(path.get("entities") or [])
        overlap = len(entities & cand_entities)
        name_match = bool(device.get("name")
                          and cand.get("name") == device.get("name"))
        candidates.append((overlap, name_match, cand))
    if not candidates:
        return None, None
    candidates.sort(key=lambda row: (row[0], row[1]), reverse=True)
    overlap, name_match, cand = candidates[0]
    if not overlap and not name_match and len(candidates) > 1:
        return None, None        # tvetydigt: gissa aldrig vilken enhet
    # Råposten ur discovery (sel-form), inte kandidat-kortet.
    if kind in _SEL_KEY_BY_KIND:
        item = (discovery or {}).get(_SEL_KEY_BY_KIND[kind])
        return (_SEL_KEY_BY_KIND[kind],
                item if isinstance(item, dict) and item else None)
    if kind in ("car", "charger"):
        key = "cars" if kind == "car" else "chargers"
        rows = [r for r in (discovery or {}).get(key) or []
                if isinstance(r, dict)]
        # Matcha raden vars entiteter överlappar kortets mest.
        def row_entities(row):
            ents = set()
            for value in (row.get("entities") or {}).values():
                if isinstance(value, str):
                    ents.add(value)
            for field in ("soc_entity", "status_entity", "climate_entity",
                          "plugged_in_entity", "power_entity", "entity"):
                if isinstance(row.get(field), str):
                    ents.add(row[field])
            return ents
        ranked = sorted(rows, key=lambda r: len(entities & row_entities(r)),
                        reverse=True)
        if ranked and (entities & row_entities(ranked[0])
                       or len(ranked) == 1):
            return key, ranked[0]
    return None, None


def _svk_model_proven(ftw: dict) -> bool:
    """Enhetens egen modell (ur provkörningen) matchar SvK-
    drivrutins testade modeller — annars är det ett hembatteri."""
    try:
        import ftw_discovery
        meta = next((m for m in ftw_discovery.catalog()
                     if m["driver"] == ftw.get("driver")), None)
        values = ftw.get("values") if isinstance(ftw.get("values"), dict) else {}
        return bool(meta and ftw_discovery.svk_model_proven(
            meta, values.get("model")))
    except Exception:
        return False


def _approve_sel(rows: list, cached: dict, cfg: dict | None = None):
    """Bygg guidens sel ur godkända kort + cachad discovery.

    Returnerar (sel, saved_kinds, not_saved) där not_saved är ärliga
    rader {name, why} för enheter som inte kan sparas i house_config
    via den valda vägen — de räknas aldrig som sparade.

    HA-hittad Thermia/Husdata utan Modbus-IP är en sådan rad
    (Stockholm c8d9a0ed): drivrutinen thermia_husdata ensam kan
    varken läsa eller styra pumpen, så den sparas aldrig som
    styrbar pump utan adress. Adress kan komma från en godkänd
    Modbus-rad i samma tryck, från befintlig config/PUMP_IP, eller
    från själva discovery-posten — annars not_saved med nästa steg
    (sök Husdata på nätverket / skriv in IP i kortet på Översikt).
    Auto-skanningen (ha_only) probear aldrig LAN utan samtycke, så
    sökningen körs inte tyst här."""
    devices = {d.get("id"): d
               for d in (cached.get("result") or {}).get("devices") or []
               if isinstance(d, dict)}
    discovery = cached.get("discovery") or {}
    sel = {"cars": [], "chargers": []}
    saved_kinds, not_saved = [], []
    # Godkänd Modbus-rad i samma tryck bär adressen, oavsett radordning.
    approved_modbus_ip = None
    for device_id, owner, _sources, row in rows:
        device = devices.get(device_id) or {}
        if (owner == "modbus"
                and ((device.get("kind") or (row or {}).get("kind"))
                     == "heat_pump")
                and device.get("ip")):
            approved_modbus_ip = device["ip"]
    try:
        import onboarding_status
        known_hosts = onboarding_status.husdata_hosts(cfg or {})
    except Exception:
        known_hosts = []
    for device_id, owner, _sources, row in rows:
        device = devices.get(device_id)
        name = (device or {}).get("name") or row.get("name") or "Enhet"
        kind = (device or {}).get("kind") or row.get("kind")
        if device is None:
            not_saved.append({"id": device_id, "name": name, "kind": kind,
                              "why": "Enheten finns inte i senaste "
                                     "sökningen. Sök igen och godkänn "
                                     "på nytt."})
            continue
        path = next((p for p in device.get("paths") or []
                     if p.get("source") == owner), None)
        if path is None:
            not_saved.append({"id": device_id, "name": name, "kind": kind,
                              "why": "Den vägen hittades inte för enheten."})
            continue
        if owner == "ha":
            key, item = _discovery_item_for(device, discovery)
            if not key or not item:
                not_saved.append(
                    {"id": device_id, "name": name, "kind": kind,
                     "why": "Vi hittade ingen koppling att spara för den "
                            "här enheten. Öppna guiden under Inställningar "
                            "→ Utrustning och välj den där."})
                continue
            if (key == "heat_pump"
                    and str(item.get("driver") or "") == "thermia_husdata"
                    and not approved_modbus_ip and not known_hosts
                    and not item.get("ip")
                    and not ((item.get("connection") or {})
                             .get("modbus_host")
                             if isinstance(item.get("connection"), dict)
                             else None)):
                not_saved.append(
                    {"id": device_id, "name": name, "kind": kind,
                     "why": "Värmepumpen hittades i Home Assistant, "
                            "men adressen till Husdata-boxen saknas, "
                            "så pumpen är inte sparad som styrbar. "
                            "Sök Husdata på nätverket i kortet på "
                            "Översikt så sparas adressen automatiskt, "
                            "eller skriv in Husdata-boxens IP-adress "
                            "där."})
                continue
            if (key == "heat_pump"
                    and str(item.get("driver") or "") == "ha_entities"
                    and not ((item.get("entities") or {}).get("room_target")
                             or (item.get("entities") or {}).get("curve_offset"))):
                # Karlskrona 8741750c: pump utan börvärde/kurv-
                # förskjutning kan bara läsas. Spara den aldrig som
                # styrbar utrustning med ett tryck.
                not_saved.append(
                    {"id": device_id, "name": name, "kind": kind,
                     "why": "Värmepumpen hittades i Home Assistant, "
                            "men inget rumsbörvärde eller "
                            "kurvförskjutning hittades, så "
                            "EnergyWizard kan bara läsa den — den är "
                            "inte sparad som styrbar. Välj pumpens "
                            "rumsbörvärde (number eller climate) "
                            "under Inställningar → Utrustning, så "
                            "kan värmen styras."})
                continue
            if (key == "heat_pump"
                    and str(item.get("driver") or "") == "thermia_husdata"):
                # Adressen discovery-posten själv bär sparas via
                # husdata_adopt, inte som guidens XXX-platshållare.
                _host = item.get("ip") or (
                    (item.get("connection") or {}).get("modbus_host")
                    if isinstance(item.get("connection"), dict) else None)
                if _host and "XXX" not in str(_host):
                    sel["_husdata_ip"] = str(_host)
            if key in ("cars", "chargers"):
                if item not in sel[key]:
                    sel[key].append(item)
            elif key in sel and sel[key] is not item:
                not_saved.append(
                    {"id": device_id, "name": name, "kind": kind,
                     "why": "En annan enhet av samma sort sparades redan "
                            "i det här trycket. Den här är reserv och "
                            "sparas inte samtidigt — aldrig dubbelstyrning."})
                continue
            else:
                sel[key] = item
            saved_kinds.append(kind)
        elif owner == "modbus" and kind == "heat_pump" and device.get("ip"):
            sel["_husdata_ip"] = device["ip"]
            saved_kinds.append(kind)
        elif owner == "ftw" and isinstance(path.get("ftw"), dict) \
                and kind in ("battery", "solar") \
                and str(path["ftw"].get("driver") or "").startswith(
                    ("50-125k-svk", "konja-261-svk")) \
                and not _svk_model_proven(path["ftw"]):
            # Karlskrona: C&I/SvK-drivrutin sparas aldrig för ett
            # hembatteri utan att enhetens modell bevisar den.
            not_saved.append(
                {"id": device_id, "name": name, "kind": kind,
                 "why": "Drivrutinen som svarade är för kommersiella "
                        "SvK-anläggningar (50–125 kW / 261 kWh), inte "
                        "ett vanligt hembatteri, så den är inte "
                        "sparad. Sök i mitt hem igen så föreslås "
                        "hembatteridrivrutinen för ditt märke."})
        elif owner == "ftw" and isinstance(path.get("ftw"), dict) \
                and kind in ("battery", "solar"):
            ftw = dict(path["ftw"])
            ftw["battery"] = kind == "battery"
            ftw["solar"] = kind == "solar"
            ftw["control"] = False       # overifierad: läs/skugga först
            sel["ftw"] = ftw
            saved_kinds.append(kind)
        else:
            not_saved.append(
                {"id": device_id, "name": name, "kind": kind,
                 "why": "Den här vägen kan EnergyWizard ännu inte spara "
                        "som styrning. Enheten är inte sparad — välj den "
                        "i guiden under Inställningar → Utrustning om den "
                        "finns där, annars lämna den osparad."})
    # Laddbox + bil i samma tryck: para dem som guiden gör (laddaren
    # under bilen) i stället för lös laddare + bil utan laddare.
    if sel["cars"] and sel["chargers"]:
        for car, charger in zip(sel["cars"], sel["chargers"]):
            car.setdefault("charger", charger)
        sel["chargers"] = sel["chargers"][len(sel["cars"]):]
    return sel, saved_kinds, not_saved


def _section_present(cfg: dict, kind: str) -> bool:
    cfg = cfg or {}
    if kind in ("heat_pump", "solar", "spa", "battery"):
        sec = cfg.get(kind) or {}
        if not (isinstance(sec, dict) and sec.get("enabled")):
            return False
        if kind == "heat_pump":
            # Sparad drivrutin utan adress är inte en sparad styrbar
            # pump (Stockholm c8d9a0ed): erbjud aldrig "redan sparad"
            # för den, och bevisa aldrig ett sparande med den.
            # Samma för pump utan börvärde (Karlskrona 8741750c):
            # en ny sökning som hittar börvärdet ska erbjudas.
            try:
                import onboarding_status
                if onboarding_status.pump_address_missing(cfg):
                    return False
                if onboarding_status.pump_setpoint_missing(cfg):
                    return False
            except Exception:
                pass
        if kind == "battery":
            # Hembatteri med C&I/SvK-drivrutin är inte sparat klart
            # (Karlskrona): erbjud hembatteridrivrutinen i stället.
            try:
                import onboarding_status
                if onboarding_status.battery_driver_mismatch(cfg):
                    return False
            except Exception:
                pass
        return True
    if kind == "meter":
        pm = cfg.get("power_meter") or {}
        return bool(isinstance(pm, dict)
                    and (pm.get("entities") or pm.get("driver")))
    if kind == "car":
        return bool(cfg.get("evs"))
    if kind == "charger":
        return bool(cfg.get("chargers") or any(
            isinstance(car, dict) and car.get("charger")
            for car in cfg.get("evs") or []))
    return False


# Sorter där bara en kan gälla: finns sektionen redan i configen ska
# Översikt/ewapp aldrig erbjuda samma tryck igen (mätare-enda-huset
# Jönköping 639d0a4b loopade: mätaren sparad men "utrustning saknas"
# för evigt, så kortet visade samma elmätare att spara om och om igen).
# Reservbyte av en annan enhet av samma sort är ett medvetet val i
# Inställningar och blockeras inte här.
_SINGLE_SECTION_KINDS = ("meter", "heat_pump", "solar", "battery", "spa")


def _annotate_saved(result: dict) -> dict:
    """Märk godkänn-planens rader already_saved räknat LIVE ur config +
    ägarval, så ett delvis sparat hus (Bocholtz: bil+laddbox sparade,
    elmätare kvar) får kortet igen med bara det osparade — och ett hus
    vars hittade redan är sparat aldrig erbjuds samma spar-tryck igen.
    Planen filtreras inte bort: Inställningar visar hela sökningen."""
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    owners = ew_settings.get("home_search_owners") or {}
    plan = (result or {}).get("approval")
    if not isinstance(plan, dict):
        return result
    already = []
    for key in ("recommended", "uncertain"):
        for row in plan.get(key) or []:
            if not isinstance(row, dict):
                continue
            kind = row.get("kind")
            saved = bool(_section_present(cfg, kind) and (
                row.get("id") in owners
                or kind in _SINGLE_SECTION_KINDS))
            row["already_saved"] = saved
            if saved:
                already.append({"id": row.get("id"), "kind": kind,
                                "name": row.get("name")})
    plan["already_saved"] = already
    plan["remaining"] = sum(
        1 for key in ("recommended", "uncertain")
        for row in plan.get(key) or []
        if isinstance(row, dict) and not row.get("already_saved"))
    return result


def _approve_why(mode, activation, shadow_on, already_sharp=False):
    """Ärlig klartext efter godkänn-trycket, mening för mening ur
    språkkatalogen (Emil 2026-12-27: aktiv standard, skuggläge val)."""
    parts = ["Sparat i house_config.yaml och bevisat genom att läsa "
             "tillbaka filen."]
    state = (activation or {}).get("state")
    if already_sharp or state == "already_sharp":
        parts.append("Skarp styrning var redan på och är oförändrad.")
    elif mode == "active" and state == "sharp":
        parts.append("Provskrivningen är grön och aktiv styrning är på.")
        parts.append("Du kan slå på skuggläge när som helst.")
    elif mode == "active" and state == "probing":
        parts.append("Provskrivning pågår: skarp styrning slås på "
                     "automatiskt först när provet är grönt. Tills dess "
                     "gäller skuggläge.")
    elif mode == "active":
        parts.append("Aktiv styrning kunde inte startas än, så "
                     "skuggläge gäller tills det som saknas är löst. "
                     "Tryck Skarp styrning överst när det är klart.")
    elif mode == "shadow":
        parts.append("Skuggläge gäller, som du valde — inget styrs "
                     "skarpt förrän du själv slår på det i "
                     "verifieringen.")
    else:
        parts.append("Skuggläge gäller — inget styrs skarpt förrän du "
                     "själv slår på det i verifieringen.")
    if (activation or {}).get("shadowed_controls"):
        parts.append("Overifierad värmepump förblir i skuggläge tills "
                     "du bekräftar den.")
    parts.append("Ångra återställer läget före trycket.")
    return " ".join(parts)


def _save_approved(rows: list, via: str, mode=None, user=None):
    """Samma sparflöde som guiden: bygg YAML ur sel, slå ihop med
    befintlig config utan att röra sektioner som inte godkänts,
    validera hela configen, skriv på plats, läs tillbaka och bevisa
    att utrustningen finns. Returnerar (status, payload).

    mode (Emil 2026-12-27): "active" är standardvalet i godkänn-
    kortet — spara, provskriv och slå på skarp styrning automatiskt
    först när verifiering + prov är gröna. "shadow" är det synliga
    uttryckliga skugglägesvalet och sparas med provenance
    (shadow_choice) så det framåt går att skilja från gamla
    standarden. Utan mode (gammal klient vars knapp lovade
    skuggläge) gäller skuggläge som förut — aldrig aktivt bakom
    ryggen på texten användaren tryckte på. Befintliga val rörs
    inte: ett hus som redan styr skarpt med kvitto förblir skarpt
    oavsett knapp, och ett hus i skuggläge flippas aldrig utan
    ägarens eget aktiv-tryck."""
    import funnel
    cached = _cached_home_search()
    if not cached:
        return 409, {"ok": False,
                     "error": "Ingen sökning att godkänna. Tryck Sök i "
                              "mitt hem först, så sparar vi det vi hittar."}
    if not _config_writable():
        return 409, {"ok": False,
                     "error": "Den här installationen sparar inte från "
                              "webben, så ingenting är sparat. Ladda ner "
                              "house_config.yaml i guiden under "
                              "Inställningar → Utrustning i stället."}
    # Redan sparad exakt enhet (ägarval + sektion bevisad i configen):
    # idempotent svar utan omskrivning/snapshot-churn, aldrig fake —
    # sektionen läses ur filen motorn läser. En annan enhet av samma
    # sort (reservbyte) passerar som förut.
    try:
        _cfg_now = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        _cfg_now = {}
    _owners_now = ew_settings.get("home_search_owners") or {}
    already_saved, _todo = [], []
    for _row in rows:
        _dev_id, _owner, _src, _r = _row
        _kind = (_r or {}).get("kind")
        if _dev_id in _owners_now and _section_present(_cfg_now, _kind):
            already_saved.append({"id": _dev_id, "kind": _kind,
                                  "name": (_r or {}).get("name")})
        else:
            _todo.append(_row)
    if already_saved and not _todo:
        activation = None
        already_sharp = bool(ew_settings.get("sharp_verification")) and \
            not ew_settings.get("shadow_mode")
        if mode == "active" and not already_sharp:
            activation = _auto_activate_after_approve(user)
        elif mode == "shadow" and not already_sharp and \
                not ew_settings.get("shadow_mode"):
            ew_settings.update(
                shadow_mode=True,
                shadow_choice={"mode": "shadow", "via": via,
                               "at": int(time.time()), "explicit": True})
        shadow_now = bool(ew_settings.get("shadow_mode"))
        return 200, {
            "ok": True, "approved": 0, "saved_kinds": [],
            "already_saved": already_saved, "not_saved": [],
            "equipment_saved": funnel.has_equipment(_cfg_now),
            "shadow": shadow_now,
            "activation": activation,
            "onboarding_missing": _onboarding_missing(),
            "why": _approve_why(mode, activation, shadow_now,
                                 already_sharp=already_sharp)}
    rows = _todo
    sel, saved_kinds, not_saved = _approve_sel(rows, cached,
                                               cfg=_cfg_now)
    if not saved_kinds:
        why = " ".join(r["why"] for r in not_saved) or \
            "Inga enheter kunde sparas."
        return 409, {"ok": False, "error": why, "not_saved": not_saved}
    import yaml as _yaml
    try:
        with open(HOUSE_CONFIG_FILE, encoding="utf-8") as f:
            before_text = f.read()
        existing = _yaml.safe_load(before_text) or {}
        if not isinstance(existing, dict):
            raise ValueError("config is not a mapping")
    except FileNotFoundError:
        before_text, existing = "", {}
    except Exception:
        return 409, {"ok": False,
                     "error": "Den befintliga house_config.yaml kunde "
                              "inte läsas, så ingenting ändrades."}
    husdata_ip = sel.pop("_husdata_ip", None)
    generated = _yaml.safe_load(_build_house_config_yaml(sel)) or {}
    # Bara godkända sektioner ur genereringen; resten av huset orört.
    # Guidens generering skriver enabled:false för ovalda sektioner —
    # det får aldrig stänga av utrustning som redan finns.
    keep = {}
    for kind in saved_kinds:
        key = _SEL_KEY_BY_KIND.get(kind)
        if key and isinstance(generated.get(key), dict):
            keep[key] = generated[key]
    keep["evs"] = generated.get("evs") or [] if "car" in saved_kinds else []
    if "charger" in saved_kinds or "car" in saved_kinds:
        keep["chargers"] = generated.get("chargers") or []
    merged = house_config.merge_setup_config(existing, keep)
    if husdata_ip:
        import husdata_adopt
        try:
            merged, _msg = husdata_adopt.apply(merged, husdata_ip)
        except ValueError:
            return 409, {"ok": False,
                         "error": "En annan värmepump styrs redan. "
                                  "EnergyWizard tar inte över den, så "
                                  "ingenting sparades."}
    merged.pop("_fuse_in_file", None)
    yaml_text = _yaml.safe_dump(merged, allow_unicode=True,
                                sort_keys=False)
    # Validera exakt det som ska skrivas (samma grind som guiden).
    import tempfile
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml",
                                         encoding="utf-8") as candidate:
            candidate.write(yaml_text)
            candidate.flush()
            cfg = house_config.load_house_config(candidate.name)
            for build in (house_config.build_car_drivers,
                          house_config.build_heat_pump_driver,
                          house_config.build_solar_driver,
                          house_config.build_spa_driver,
                          house_config.build_battery_driver):
                build(cfg)
    except Exception:
        return 409, {"ok": False,
                     "error": "Konfigurationen kunde inte uppdateras. "
                              "Den befintliga filen har inte ändrats."}
    # Snapshot före (owners + hela configen + skuggläge) så Ångra
    # återställer exakt läget före trycket.
    owners_before = ew_settings.get("home_search_owners") or {}
    snapshot = {"label": "före godkänn/spara", "at": int(time.time()),
                "config": {"home_search_owners": owners_before},
                "house_config": before_text,
                "shadow_mode": ew_settings.get("shadow_mode"),
                "shadow_choice": ew_settings.get("shadow_choice"),
                "sharp_verification":
                    ew_settings.get("sharp_verification")}
    owners = dict(owners_before)
    for device_id, owner, sources, row in rows:
        if any(r.get("id") == device_id for r in not_saved):
            continue          # osparad enhet får ingen ägare heller
        owners[device_id] = {
            "owner": owner,
            "reserve": [x for x in sources if x != owner],
            "kind": str(row.get("kind") or "")[:32],
            "name": str(row.get("name") or "")[:80],
            "at": int(time.time()), "via": via}
    # Installationsfas (inget skarp-kvitto än) eller hus i skuggläge:
    # skuggläge på under sparandet/provskrivningen, fail-closed.
    # Aktiv-valet försöker sedan slå på skarpt automatiskt via samma
    # verifiering+prov som skarpt-trycket; skugglägesvalet stannar.
    # Redan skarpt hus med kvitto rörs aldrig av någon av knapparna.
    was_shadow = bool(ew_settings.get("shadow_mode"))
    already_sharp = bool(ew_settings.get("sharp_verification")) and \
        not was_shadow
    shadow_on = was_shadow
    if not already_sharp and not shadow_on:
        ew_settings.update(shadow_mode=True)
        shadow_on = True
    if mode in ("active", "shadow") and not already_sharp:
        ew_settings.update(shadow_choice={
            "mode": mode, "via": via, "at": int(time.time()),
            "explicit": True})
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
        f.write(yaml_text)
    # Bevis: läs tillbaka filen motorn läser. Saknas en godkänd
    # sektion är det inte sparat — rulla tillbaka och säg det rakt.
    try:
        written = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        written = {}
    missing = [k for k in saved_kinds if not _section_present(written, k)]
    if missing:
        with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
            f.write(before_text)
        return 500, {"ok": False,
                     "error": "Sparandet kunde inte bevisas i "
                              "house_config.yaml, så ändringen rullades "
                              "tillbaka. Ingenting är sparat."}
    ew_settings.update(home_search_owners=owners,
                       home_search_snapshot=snapshot)
    equipment_saved = funnel.has_equipment(written)
    if equipment_saved:
        funnel.record_step("equipment_saved")
    if _section_present(written, "meter"):
        funnel.record_step("meter_selected")
    activation = None
    if mode == "active" and not already_sharp:
        activation = _auto_activate_after_approve(user)
        shadow_on = bool(ew_settings.get("shadow_mode"))
    if shadow_on:
        funnel.record_step("shadow")
    funnel.derive_steps(written, ew_settings.load())
    return 200, {
        "ok": True, "owners": owners, "approved": len(saved_kinds),
        "saved_kinds": saved_kinds, "not_saved": not_saved,
        "already_saved": already_saved,
        "equipment_saved": equipment_saved,
        "shadow": shadow_on,
        "activation": activation,
        "onboarding_missing": _onboarding_missing(),
        "why": _approve_why(mode, activation, shadow_on,
                             already_sharp=already_sharp)}


@app.post("/api/home-search")
async def api_home_search(request: Request):
    """En knapp: Sök i mitt hem. Kräver uttryckligt samtycke i kroppen,
    eftersom Modbus/LAN-benet probear andra enheter på användarens nät."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    body = await request.json()
    ha_only = isinstance(body, dict) and body.get("ha_only") is True
    if not ha_only and (not isinstance(body, dict) or body.get("consent") is not True):
        return JSONResponse(
            {"ok": False,
             "error": "Sökningen letar i ditt lokala nätverk och läser "
                      "bara. Bekräfta för att starta."},
            status_code=400)
    result = await asyncio.to_thread(_run_home_search, ha_only)
    try:
        import funnel
        _ha = next((c for c in result.get("precheck") or []
                    if c.get("check") == "ha_reachable"), None)
        funnel.record_scan(funnel.scan_roles_from_home_search(result),
                           complete=bool(_ha and _ha.get("ok")),
                           unknown=funnel.unknown_roles_from_home_search(result))
    except Exception:
        pass
    _record_approve_shown(result, (_cached_home_search() or {}).get("at"))
    return {"ok": True, **_annotate_saved(result)}


@app.get("/api/home-search/demo")
async def api_home_search_demo(request: Request):
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import home_search
    return {"ok": True, **home_search.demo_house()}


@app.get("/api/home-search/last")
async def api_home_search_last(request: Request):
    """Senaste sökningen med godkänn-plan, utan ny skanning (punkt 2):
    Översikt och ewapp visar samma kort igen tills utrustningen är
    sparad — ett hus som skannat men inte sparat (Tumba) fastnar
    aldrig bakom en engångs-flagga."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    cached = _cached_home_search()
    if not cached:
        return {"ok": False}
    result = cached.get("result") or {}
    _record_approve_shown(result, cached.get("at"))
    return {"ok": True, "scanned_at": cached.get("at"),
            **_annotate_saved(result)}


@app.post("/api/home-search/owner")
async def api_home_search_owner_choice(request: Request):
    """En enhets ägarval = spara den enheten i house_config (punkt 3:
    osäker enhet har alltid "Spara ändå i skuggläge"). Samma sparflöde,
    snapshot/ångra och bevis som godkänn-allt — aldrig bara ägarval."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import home_search
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse({"error": "Ogiltigt"}, status_code=400)
    device_id = str(body.get("device_id") or "")[:32]
    owner = str(body.get("owner") or "")
    sources = [s for s in (body.get("sources") or [])
               if s in home_search.SOURCES]
    if not device_id or owner not in sources:
        return JSONResponse(
            {"ok": False,
             "error": "Den vägen hittades inte för enheten."},
            status_code=400)
    try:
        import funnel
        funnel.record_approve_clicked(0, 1)
    except Exception:
        pass
    row = {"id": device_id, "owner": owner, "sources": sources,
           "kind": body.get("kind"), "name": body.get("name")}
    # "Spara ändå i skuggläge" är ett uttryckligt skugglägesval för
    # den osäkra enheten; provenance sparas, huset flippas aldrig.
    _role, user = AUTH.session(request)
    status, payload = _save_approved(
        [(device_id, owner, sources, row)], via="owner_choice",
        mode="shadow", user=user)
    if status != 200:
        return JSONResponse(payload, status_code=status)
    return payload


@app.post("/api/home-search/approve-all")
async def api_home_search_approve_all(request: Request):
    """Godkänn-allt (Emil 2026-12-24 punkt 1, aktiv standard
    2026-12-27): ett tryck sparar de rekommenderade enheterna i
    house_config med snapshot/ångra, ok först när filen lästs
    tillbaka med utrustningen i. mode="active" (standardknappen)
    provskriver och slår på skarp styrning automatiskt först när
    verifiering + prov är gröna; mode="shadow" är det synliga
    skugglägesvalet. Utan mode gäller skuggläge som förut (gammal
    klient). Osäkra enheter ingår aldrig här — de sparas var för
    sig med "Spara ändå i skuggläge". Exakt en ägare per enhet,
    aldrig dubbelstyrning."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import home_search
    body = await request.json()
    rows = body.get("devices") if isinstance(body, dict) else None
    if not isinstance(rows, list) or not rows or len(rows) > 64:
        return JSONResponse(
            {"ok": False, "error": "Inga rekommenderade enheter att godkänna."},
            status_code=400)
    cleaned, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            return JSONResponse({"ok": False, "error": "Ogiltigt förslag."},
                                status_code=400)
        device_id = str(row.get("id") or "")[:32]
        owner = str(row.get("owner") or "")
        sources = [x for x in (row.get("sources") or [])
                   if x in home_search.SOURCES]
        if not device_id or device_id in seen or owner not in sources:
            return JSONResponse(
                {"ok": False,
                 "error": "Den vägen hittades inte för enheten."},
                status_code=400)
        seen.add(device_id)
        cleaned.append((device_id, owner, sources, row))
    try:
        import funnel
        plan = ((_cached_home_search() or {}).get("result") or {}) \
            .get("approval") or {}
        funnel.record_approve_clicked(
            len(plan.get("recommended") or cleaned),
            len(plan.get("uncertain") or []))
    except Exception:
        pass
    mode = body.get("mode") if isinstance(body, dict) else None
    if mode not in ("active", "shadow"):
        mode = None
    _role, user = AUTH.session(request)
    status, payload = _save_approved(cleaned, via="approve_all",
                                     mode=mode, user=user)
    if status != 200:
        return JSONResponse(payload, status_code=status)
    return payload


@app.post("/api/home-search/restore")
async def api_home_search_restore(request: Request):
    """Ångra: återställ house_config, ägarval och skuggläge till
    snapshoten före godkänn/spara-trycket."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    snapshot = ew_settings.get("home_search_snapshot") or {}
    config = snapshot.get("config") or {}
    if "home_search_owners" not in config:
        return JSONResponse({"ok": False,
                             "error": "Ingen snapshot att återställa."},
                            status_code=404)
    before_text = snapshot.get("house_config")
    if isinstance(before_text, str):
        if not _config_writable():
            return JSONResponse(
                {"ok": False,
                 "error": "Den här installationen sparar inte från "
                          "webben, så house_config.yaml kan inte "
                          "återställas härifrån. Ingenting ändrades."},
                status_code=409)
        with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
            f.write(before_text)
        try:
            written = open(HOUSE_CONFIG_FILE, encoding="utf-8").read()
        except OSError:
            written = None
        if written != before_text:
            return JSONResponse(
                {"ok": False,
                 "error": "Återställningen kunde inte bevisas i "
                          "house_config.yaml."},
                status_code=500)
    updates = {"home_search_owners":
               config.get("home_search_owners") or {}}
    if "shadow_mode" in snapshot:
        updates["shadow_mode"] = snapshot.get("shadow_mode") or None
    if "shadow_choice" in snapshot:
        updates["shadow_choice"] = snapshot.get("shadow_choice") or None
    if "sharp_verification" in snapshot:
        # Ångra efter aktiv aktivering: kvittot som trycket skapade
        # följer med tillbaka, och ett väntande prov får aldrig
        # slå på skarpt efter ångrat sparande.
        updates["sharp_verification"] = \
            snapshot.get("sharp_verification") or None
        updates[_PROBE_PENDING] = None
        updates[_PROBE_RESULT] = None
    ew_settings.update(**updates)
    return {"ok": True,
            "why": "Återställt till läget före ändringen.",
            "onboarding_missing": _onboarding_missing()}



@app.post("/api/home-search/support-package")
async def api_home_search_support(request: Request):
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import ew_settings
    import home_search
    body = await request.json()
    body = body if isinstance(body, dict) else {}
    package = home_search.support_package(
        os.environ.get("APP_VERSION") or "okänd",
        body.get("checks") or {},
        body.get("search") or {},
        ew_settings.get("home_search_owners") or {},
        body.get("errors") or [])
    return {"ok": True, "package": package}


def _valid_entity(entity: str) -> bool:
    _domain, _dot, _object = entity.partition(".")
    return bool(_dot) and len(entity) <= 160 and _domain.isalpha() and bool(_object) and all(
        c.islower() or c.isdigit() or c == "_" for c in _object)


def _history_24h(entity: str) -> list:
    """Senaste dygnets numeriska värden för en entitet ur HA:s historik (tom lista vid fel)."""
    import datetime as _dt
    import homeassistant
    start = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=24)).isoformat()
    try:
        r = requests.get(f"{homeassistant._BASE}/history/period/{start}", headers=homeassistant._HEADERS,
                         params={"filter_entity_id": entity, "minimal_response": ""},
                         timeout=15, verify=homeassistant._VERIFY)
        r.raise_for_status()
        rows = (r.json() or [[]])[0]
    except Exception:
        return []
    series = []
    for row in rows:
        try:
            series.append(float(row.get("state")))
        except (TypeError, ValueError, AttributeError):
            continue
    return series


@app.post("/api/home-search/compare-meters")
async def api_home_search_compare_meters(request: Request):
    """#1014: vilken kandidat beter sig som huvudmätare respektive delmätare, ur gårdagens kurvor."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import home_search
    body = await request.json()
    entities = [str(e) for e in ((body or {}).get("entities") or []) if isinstance(e, str)][:4]
    if not entities or not all(_valid_entity(e) for e in entities):
        return JSONResponse({"error": "Ogiltig entitet"}, status_code=400)
    series = await asyncio.gather(*(asyncio.to_thread(_history_24h, e) for e in entities))
    rows = home_search.compare_meters([{"entity": e, "series": s} for e, s in zip(entities, series)])
    step = lambda s: s[::max(1, len(s) // 96)]
    return {"ok": True, "rows": rows, "series": {e: step(s) for e, s in zip(entities, series)}}


@app.post("/api/home-search/history-proof")
async def api_home_search_history(request: Request):
    """24 h-repris för en vald givare före Spara (#1014)."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import home_search
    body = await request.json()
    entity = str((body or {}).get("entity") or "")
    _domain, _dot, _object = entity.partition(".")
    if not _dot or len(entity) > 160 or not _domain.isalpha() \
            or not _object or not all(
                c.islower() or c.isdigit() or c == "_" for c in _object):
        return JSONResponse({"error": "Ogiltig entitet"}, status_code=400)

    series = await asyncio.to_thread(_history_24h, entity)
    # Glesa till högst 96 punkter för kurvan i guiden.
    step = max(1, len(series) // 96)
    proof = home_search.analyze_history(
        series, (body or {}).get("unit"), (body or {}).get("role") or "grid")
    return {"ok": True, "entity": entity, "series": series[::step],
            "proof": proof}


@app.post("/api/home-search/sum-helper")
async def api_home_search_sum_helper(request: Request):
    """Summa-hjälpare: förhandsvisning först, skapande bara på godkännande
    och märkt som skapad av EnergyWizard (#1014)."""
    if not _home_search_owner(request):
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import home_search
    body = await request.json()
    body = body if isinstance(body, dict) else {}
    plan = home_search.sum_helper_plan(body.get("entities") or [],
                                       str(body.get("name") or
                                           "Solel totalt")[:60])
    if not plan["ok"] or body.get("approve") is not True:
        return {"ok": plan["ok"], "plan": plan, "created": False}
    created = await asyncio.to_thread(_create_sum_helper, plan)
    return {"ok": bool(created.get("ok")), "plan": plan,
            "created": bool(created.get("ok")), **created}


def _create_sum_helper(plan: dict) -> dict:
    """Template-hjälpare via HA:s config-flow. Misslyckas det sägs det
    rakt ut och planen kan läggas in manuellt; inget halvt skapas tyst."""
    try:
        import homeassistant
        r = requests.post(
            f"{homeassistant._BASE}/config/config_entries/flow",
            headers=homeassistant._HEADERS, json={"handler": "template"},
            timeout=10, verify=homeassistant._VERIFY)
        r.raise_for_status()
        flow = r.json()
        flow_id = flow["flow_id"]
        # Första steget väljer hjälpartyp; andra steget tar template.
        step = requests.post(
            f"{homeassistant._BASE}/config/config_entries/flow/{flow_id}",
            headers=homeassistant._HEADERS,
            json={"next_step_id": "sensor"}, timeout=10,
            verify=homeassistant._VERIFY)
        step.raise_for_status()
        done = requests.post(
            f"{homeassistant._BASE}/config/config_entries/flow/{flow_id}",
            headers=homeassistant._HEADERS,
            json={"name": plan["name"], "state": plan["template"],
                  "unit_of_measurement": plan["unit"],
                  "device_class": "power", "state_class": "measurement"},
            timeout=10, verify=homeassistant._VERIFY)
        done.raise_for_status()
        result = done.json()
        if result.get("type") != "create_entry":
            return {"ok": False,
                    "error": "Home Assistant tog inte emot hjälparen. "
                             "Lägg in förhandsvisningen manuellt under "
                             "Hjälpare i Home Assistant."}
        return {"ok": True, "entry_id": (result.get("result") or {}).get(
            "entry_id"),
            "why": "Summa-hjälparen är skapad och märkt i Home "
                   "Assistant. Den kan tas bort därifrån."}
    except Exception:
        return {"ok": False,
                "error": "Kunde inte skapa hjälparen i Home Assistant. "
                         "Förhandsvisningen ovan kan läggas in manuellt."}


def _yaml_str(v) -> str:
    return "null" if v is None else f'"{v}"'


def _current_limit_service_lines(charger: dict, indent: str) -> list:
    """current_limit_service ur skanningens förslag -> YAML-rader.

    Strömgräns via integrationens egen tjänst när number-entitet saknas
    (Charge Amps: chargeamps.set_max_current, pearldrums fork). Frontendens
    kopia är obetrodd: bara domän.tjänst/fält/fasta fält som matchar strikta
    mönster skrivs, allt annat tappas i stället för att hamna i configen.
    """
    svc = charger.get("current_limit_service") if isinstance(charger, dict) else None
    if not isinstance(svc, dict):
        return []
    name = str(svc.get("service") or "").strip()
    field = str(svc.get("field") or "max_current").strip()
    # Längdtak före regex: obetrodd indata får aldrig nå mönstermatchningen
    # obegränsad (CodeQL: polynomisk regex på okontrollerad data).
    if len(name) > 64 or not re.fullmatch(r"[a-z_][a-z0-9_]{0,31}\.[a-z_][a-z0-9_]{0,31}", name):
        return []
    if len(field) > 32 or not re.fullmatch(r"[a-z_][a-z0-9_]{0,31}", field):
        return []
    lines = [f"{indent}current_limit_service:  # strömgräns via integrationens tjänst (ingen number-entitet)",
             f"{indent}  service: {name}",
             f"{indent}  field: {field}"]
    data = svc.get("data") if isinstance(svc.get("data"), dict) else {}
    safe = {}
    for key, val in data.items():
        if not (isinstance(key, str) and len(key) <= 32
                and re.fullmatch(r"[a-z_][a-z0-9_]{0,31}", key)):
            continue
        if isinstance(val, bool):
            continue
        if isinstance(val, int) and 0 <= val <= 999:
            safe[key] = str(val)
        elif isinstance(val, str) and len(val) <= 64 and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", val):
            safe[key] = f'"{val}"'
    if safe:
        lines.append(f"{indent}  data: {{{', '.join(f'{k}: {v}' for k, v in safe.items())}}}")
    return lines


def _build_house_config_yaml(sel: dict) -> str:
    """Bygger en riktig house_config.yaml-text från de BEKRÄFTADE valen frontend
    skickar in (samma form som discovery.discover_house() ger, men bara det
    användaren lämnat ikryssat). Fält discovery inte kan avgöra (Modbus-adress,
    fysisk laddarplats) lämnas som tydliga FYLL I-platshållare, inte gissade."""
    lines = ['house_id: "mitt-hus"   # byt gärna till något eget', ""]

    lines.append("evs:")
    cars = sel.get("cars") or []
    if not cars:
        lines[-1] = "evs: []"
    import ev_limits
    _saved_ev = ew_settings.get("learned_ev")
    _ev_learn = ev_limits.LimitLearner(_saved_ev if isinstance(_saved_ev, dict) else None)
    for i, c in enumerate(cars):
        car_id = c.get("id") or f"bil{i + 1}"
        lines.append(f"  - id: {car_id}")
        _note = _ev_learn.guide_yaml_line(car_id)          # kommentar, inte phases/max_a (de ska fortsätta läras)
        if _note:
            lines.append(_note)
        lines.append(f"    driver: {c.get('driver') or 'generic_ev'}")
        # #983: ingen 60 kWh-standard (fel för laddhybrider) - saknas storleken
        # lämnas raden som FYLL I-kommentar i stället för en gissning.
        try:
            _kwh = float(c.get("battery_kwh"))
        except (TypeError, ValueError):
            _kwh = 0
        lines.append(f"    battery_kwh: {_kwh:g}  # din bils batteristorlek i kWh" if _kwh > 0
                     else "    # battery_kwh: FYLL I - din bils batteristorlek i kWh (t.ex. 11.26 för Kia Optima SW PHEV)")
        lines.append("    entities:")
        _soc = c.get("soc_entity")
        if isinstance(_soc, str) and re.fullmatch(r"sensor\.[a-z0-9_]{1,128}", _soc):
            lines.append(f"      soc: {_soc}")
        if c.get("plugged_in_entity"):
            lines.append(f"      plugged_in: {c['plugged_in_entity']}")
        if c.get("climate_entity"):
            lines.append(f"      climate: {c['climate_entity']}")
        charger = c.get("charger")
        if charger:
            charger_driver = charger.get("driver") or "generic"
            lines.append("    charger:")
            # Easee: laddboxens serienummer (integrationens tjänster kräver det), annars enhetsnamnet
            _cid = charger.get("charger_id") if charger_driver == "easee" else None
            lines.append(f"      id: {_cid or charger.get('device_name') or car_id + '_laddare'}")
            lines.append(f"      driver: {charger_driver}  # ihopparningen bil<->laddare är en gissning (ordning på vad du kryssade i) - dubbelkolla den")
            lines.append("      # vehicle_entity: input_text.laddbox_bil  # valfritt: tillståndet är bilens id eller namn. Tomt = ingen känd bil, ingen gissning")
            if charger_driver == "easee" and not _cid:
                lines.append("      # FYLL I id: laddboxens serienummer (t.ex. EH123456), står i Easee-appen och i ström-sensorns attribut 'id'")
            if charger_driver == "easee" and charger.get("enable_switch"):
                lines.append(f"      enable_switch: {charger['enable_switch']}")
            lines += _current_limit_service_lines(charger, "      ")
            lines.append("      entities:")
            charger_entities = {**(charger.get("easee_entities") or {}), **(charger.get("entities") or {})} \
                if charger_driver == "easee" else (charger.get("entities") or {}).copy()
            if charger.get("status_entity"):
                charger_entities.setdefault("status", charger["status_entity"])
            for key, val in charger_entities.items():
                lines.append(f"        {key}: {val}")
    # Laddare utan bil: ikryssad i skanningen men ingen bil att para med (bilen
    # saknar HA-integration). Sparas i toppnivåns chargers[] i stället för att
    # tappas; en manuell bil kopplas till den under Dina bilar efteråt.
    lone_chargers = sel.get("chargers") or []
    if lone_chargers:
        lines.append("chargers:")
        for charger in lone_chargers:
            charger_driver = charger.get("driver") or "generic"
            _cid = charger.get("charger_id") if charger_driver == "easee" else None
            lines.append(f"  - id: {_cid or charger.get('device_name') or 'laddare'}")
            lines.append(f"    driver: {charger_driver}  # laddare utan bil än - koppla en manuell bil under Dina bilar")
            if charger_driver == "easee" and not _cid:
                lines.append("    # FYLL I id: laddboxens serienummer (t.ex. EH123456), står i Easee-appen och i ström-sensorns attribut 'id'")
            if charger_driver == "easee" and charger.get("enable_switch"):
                lines.append(f"    enable_switch: {charger['enable_switch']}")
            lines += _current_limit_service_lines(charger, "    ")
            lines.append("    entities:")
            charger_entities = {**(charger.get("easee_entities") or {}), **(charger.get("entities") or {})} \
                if charger_driver == "easee" else (charger.get("entities") or {}).copy()
            if charger.get("status_entity"):
                charger_entities.setdefault("status", charger["status_entity"])
            for key, val in charger_entities.items():
                lines.append(f"      {key}: {val}")
    lines.append("")

    hp = sel.get("heat_pump")
    if hp:
        hp_driver = hp.get("driver") or "generic_climate"
        lines += ["heat_pump:", "  enabled: true", f"  driver: {hp_driver}"]
        if hp.get("preset") in ("nibe_f730", "nibe_f370"):
            # #900: F-serie-preset, overifierad modell - skuggläge tills ägaren
            # uttryckligen bekräftar aktiv styrning (pump_shadow).
            lines += [f"  preset: {hp['preset']}   # NIBE F-serie via HA-entiteter, kurvförskjutning styr",
                      "  unverified: true   # skuggläge som standard, bekräfta i Inställningar -> Styrning"]
        elif hp.get("preset") in ("ctc_ha", "daikin_ha", "mitsubishi_ha") and hp.get("unverified") is True:
            # Namngiven men overifierad preset via HA-climate: preset + unverified
            # måste följa med, annars tappar pumpen skugglägesgrinden (pump_shadow).
            lines += [f"  preset: {hp['preset']}   # namngiven preset via HA-climate, overifierad på riktig pump",
                      "  unverified: true   # skuggläge som standard, bekräfta i Inställningar -> Styrning"]
        if hp_driver in ("generic_climate", "ha_entities"):
            lines += ["  entities:"]
            for key, val in (hp.get("entities") or {}).items():
                if not (isinstance(key, str) and len(key) <= 64 and re.fullmatch(r"[a-z_]{1,64}", key)):
                    continue
                if isinstance(val, str) and len(val) <= 193 and re.fullmatch(r"[a-z_]{1,64}\.[a-z0-9_]{1,128}", val):
                    lines.append(f"    {key}: {val}")
                elif isinstance(val, list) and val and all(
                        isinstance(v, str) and re.fullmatch(r"sensor\.[a-z0-9_]{1,128}", v) for v in val):
                    lines.append(f"    {key}: {json.dumps(val)}")   # fasmätare, JSON är giltig YAML
            if hp_driver == "ha_entities" and not (hp.get("entities") or {}).get("room_target"):
                lines.append("    # room_target: number.XXX  # valfritt - pumpens rumsbörvärde, behövs för att EnergyWizard ska styra")
            if hp_driver == "ha_entities" and not (hp.get("entities") or {}).get("water_start"):
                # #938: varmvattenstyrning är opt-in via entiteterna; guiden förifyller dem när de hittas.
                lines.append("    # water_start: number.XXX  # valfritt - varmvattnets starttemperatur (NIBE Normal 47044)")
                lines.append("    # water_stop: number.XXX   # valfritt - varmvattnets stopptemperatur (NIBE Normal 47048)")
        elif hp_driver == "thermiq":
            _pfx = str(hp.get("prefix") or "")
            if not re.fullmatch(r"thermiq_mqtt_[a-z0-9_]{1,40}", _pfx):
                _pfx = "thermiq_mqtt_vp1  # FYLL I - början på ThermIQ-entiteterna (sensor.<detta>_outdoor_t)"
            lines += [f"  prefix: {_pfx}"]
        elif hp_driver == "heishamon":
            lines += ["  host: 192.168.1.XXX  # FYLL I - HeishaMon-kortets IP (dess webbsida visar /json)",
                      "  base_shift: 0       # din vanliga kurvförskjutning (-5..5); EnergyWizard flyttar relativt den",
                      "  indoor_from_z1: false  # true bara om zon 1 har en rumsgivare"]
        else:
            lines += ["  connection:", "    modbus_host: 192.168.1.XXX  # FYLL I - värmepumpens IP/gateway, kan inte upptäckas automatiskt",
                       "    modbus_port: 502", "    unit_id: 1"]
    else:
        lines += ["heat_pump:", "  enabled: false"]
    lines.append("")
    # Elvärmen skrivs som ett eget block längre ned (zoner, skugga tills control är true). Den avstängda kommentarlistan
    # (electric_heat.comment_block) skrivs inte längre ut, så att guiden inte ger två olika block.

    solar = sel.get("solar")
    _ftw = sel.get("ftw") if isinstance(sel.get("ftw"), dict) and re.fullmatch(r"[a-z0-9_\-]{1,40}", str((sel.get("ftw") or {}).get("driver") or "")) else None
    if _ftw and _ftw.get("solar"):                           # FTW-drivrutin direkt mot växelriktaren
        lines += ["solar:", "  enabled: true", "  driver: ftw", "  ftw:", f"    driver: {_ftw['driver']}",
                  f"    host: {str(_ftw.get('host') or '').strip() or '192.168.1.XXX  # FYLL I - växelriktarens IP'}",
                  f"    port: {int(_ftw.get('port') or 502)}", f"    unit_id: {int(_ftw.get('unit_id') or 1)}", ""]
        solar = None
    elif solar:
        lines += ["solar:", "  enabled: true", f"  driver: {solar.get('driver') or 'generic_number'}", "  entities:"]
        solar_entities = (solar.get("entities") or {}).copy()
        if solar.get("pv_power_entity"):
            solar_entities.setdefault("pv_power_w", solar["pv_power_entity"])
        if solar.get("today_kwh_entity"):
            solar_entities.setdefault("today_kwh", solar["today_kwh_entity"])
        for key, val in solar_entities.items():          # lista/ja-nej (sum_inverters) som JSON - giltig YAML
            lines.append(f"    {key}: {val if isinstance(val, str) else json.dumps(val)}")
    else:
        lines += ["solar:", "  enabled: false"]
    lines.append("")

    spa = sel.get("spa")
    if spa:
        lines += ["spa:", "  enabled: true", f"  driver: {spa.get('driver') or 'generic_spa'}", "  entities:"]
        import spa_entities
        _eid_ok = spa_entities.valid_entity_id          # linjär kontroll (inget reguljärt uttryck på användarens text)
        _ents = spa.get("entities") if isinstance(spa.get("entities"), dict) else {}
        if spa.get("driver") == "gecko" and _ents:
            # Gecko: climate (mål och aktuell temperatur), temperatursensorer, värmare och ekonomiläge (#570). En climate-entitet
            # är ingen temperatursensor (dess tillstånd är text), så current_temp skrivs bara när det är en riktig sensor.
            for _k in ("climate", "current_temp", "target_temp", "water_heater", "economy_mode"):
                _v = str(_ents.get(_k) or "")
                if _v and _eid_ok(_v) and (_k != "current_temp" or _v.startswith("sensor.")):
                    lines.append(f"    {_k}: {_v}")
        elif spa.get("driver") == "balboa" and _ents:
            # Officiell integration: climate. BWA (#715): water_heater plus temperaturområde, pumpar och ljus.
            for _k in ("climate", "water_heater", "range_select", "temp_scale", "pump1", "pump2", "light", "filter_switch"):
                _v = str(_ents.get(_k) or "")
                if _v and _eid_ok(_v):
                    lines.append(f"    {_k}: {_v}")
        elif spa.get("current_temp_entity"):
            _temp = str(spa["current_temp_entity"])
            _key = "water_heater" if _temp.startswith("water_heater.") else "climate"
            lines.append(f"    {_key}: {_temp}")
        if spa.get("power_entity") and not str(spa["power_entity"]).split(".", 1)[-1].startswith(("smartbox_", "energywizard_")):
            lines.append(f"    power_w: {spa['power_entity']}")
    else:
        lines += ["spa:", "  enabled: false"]
    lines.append("")

    ftw = sel.get("ftw") if isinstance(sel.get("ftw"), dict) else None
    if ftw and not re.fullmatch(r"[a-z0-9_\-]{1,40}", str(ftw.get("driver") or "")):
        ftw = None
    ftw_block = []
    if ftw:
        host = str(ftw.get("host") or "").strip()
        ftw_block = ["  ftw:", f"    driver: {ftw['driver']}", f"    host: {host or '192.168.1.XXX  # FYLL I - enhetens IP'}",
                     f"    port: {int(ftw.get('port') or 502)}", f"    unit_id: {int(ftw.get('unit_id') or 1)}",
                     "  # control_unverified: true   # styrning via FTW-drivrutinen på egen risk (overifierad) - börja i skuggläge"]
    battery = sel.get("battery")
    if ftw and ftw.get("battery"):                           # FTW-drivrutin direkt mot batteriet (ingen HA-integration)
        if ftw.get("control"):                               # styrning via FTW-drivrutinen, valt i guiden (overifierad)
            ctl = ["  control: styr        # EnergyWizard laddar billigt och laddar ur dyrt", "  control_unverified: true   # drivrutinen är inte provad på riktig hårdvara - börja i skuggläge"]
            fb = [x for x in ftw_block if "control_unverified" not in x]
        else:
            ctl = ["  control: samarbete   # läs bara; styrning kräver en verifierad FTW-drivrutin"]
            fb = ftw_block
        lines += ["battery:", "  enabled: true", "  driver: ftw", "  capacity_kwh: 10  # FYLL I - batteriets kapacitet i kWh"] + ctl + [
                  "  reserve_soc: 20", "  priority_soc: 50", "  max_power_w: 5000    # FYLL I"] + fb
        battery = None
    elif battery:
        gs = battery.get("generic_suggestion") or {}
        modes = battery.get("modes") or gs.get("modes")
        lines += ["battery:", "  enabled: true", f"  driver: {battery.get('driver') or 'generic'}",
                   "  capacity_kwh: 10  # FYLL I - batteriets kapacitet i kWh",
                   "  control: samarbete   # samarbete = läs bara (ett annat system styr) | styr = EnergyWizard styr | av",
                   "  reserve_soc: 20      # sparas alltid till strömavbrott (%)",
                   "  priority_soc: 50     # över detta får elbilen solöverskottet före batteriet (%)",
                   "  max_power_w: 5000    # FYLL I - batteriets max ladd-/urladdningseffekt (W)",
                   "  # max_charge_w: 3000      # valfritt tak för hur snabbt planen räknar med att ladda (W)",
                   "  # max_discharge_w: 5000   # valfritt tak för urladdning. Tomt = max_power_w och inlärd hållen effekt"]
        if gs.get("preset") and re.fullmatch(r"[a-z0-9_]{1,40}", str(gs["preset"])):
            lines.append(f"  preset: {gs['preset']}   # vilken förinställning lägena kommer från (för telemetrin)")
        if gs.get("keepalive_s"):
            lines.append(f"  keepalive_s: {int(gs['keepalive_s'])}     # skriv om laddkommandot så här ofta (växelriktarens fjärrstyrning släpper annars)")
        if "power_invert" in gs:
            lines.append("  power_invert: " + ("true" if gs["power_invert"] is True else "false"))
        if modes:
            lines.append(f"  modes:               # förifyllt för {gs.get('preset') or 'din integration'} - kontrollera mot HA")
            for intent, opt in modes.items():
                if isinstance(opt, list) or (isinstance(opt, dict) and any(not isinstance(v, str) for v in opt.values())):
                    lines.append(f"    {intent}: {json.dumps(opt, ensure_ascii=False)}")   # tjänsteanrop (t.ex. Huawei) - JSON är giltig YAML
                elif isinstance(opt, dict):
                    pairs = ", ".join(f'{k}: "{v}"' for k, v in opt.items())
                    lines.append(f"    {intent}: {{{pairs}}}")
                else:
                    lines.append(f'    {intent}: "{opt}"')
        else:
            lines += ["  # modes:              # krävs för 'styr' - exakt de alternativ batteriets select visar i HA",
                      "  #   auto: \"Maximize self-consumption\"",
                      "  #   hold: \"...\"", "  #   idle: \"...\"", "  #   charge: \"...\"", "  #   discharge: \"...\""]
            if battery.get("shadow_recipe") == "sofar_g3":
                lines.append("  shadow_recipe: sofar_g3   # #395 Sofar HYD, bara en loggrad. Skriver inga register.")
            if battery.get("shadow_recipe") == "growatt_hybrid":
                lines.append("  shadow_recipe: growatt_hybrid   # #395 Growatt hybrid, bara en loggrad. Skriver inga register.")
            if battery.get("shadow_recipe") == "saj_h2":
                lines.append("  shadow_recipe: saj_h2   # #395 SAJ H2, bara en loggrad. Skriver inga register.")
            if battery.get("shadow_recipe") == "alphaess_smile":
                lines.append("  shadow_recipe: alphaess_smile   # #395 AlphaESS SMILE, bara en loggrad. Skriver inga register.")
            if battery.get("shadow_recipe") == "foxess_h3":
                lines.append("  shadow_recipe: foxess_h3   # #395 FoxESS H3, bara en loggrad. Skriver inga register.")
            if battery.get("shadow_recipe") == "deye_hybrid":
                lines.append("  shadow_recipe: deye_hybrid   # #395 Deye hybrid och Sunsynk, bara en loggrad. Skriver inga register.")
            if battery.get("shadow_recipe") == "zendure_solarflow":
                lines.append("  shadow_recipe: zendure_solarflow   # #395 Zendure Solarflow, bara en loggrad. Skriver ingenting.")
        lines.append("  entities:")
        battery_entities = (battery.get("entities") or gs.get("entities") or {}).copy()
        if battery.get("soc_entity"):
            battery_entities.setdefault("soc", battery["soc_entity"])
        if battery.get("power_entity") and "power_charge" not in battery_entities:
            battery_entities.setdefault("power", battery["power_entity"])
        for key, val in battery_entities.items():
            if isinstance(val, list):                     # flera batteribankar (#86)
                lines.append(f"    {key}: [{', '.join(str(v) for v in val)}]")
            else:
                lines.append(f"    {key}: {val}")
        if isinstance(battery_entities.get("soc"), list):
            lines.append(f"    bank_kwh: [{', '.join('10' for _ in battery_entities['soc'])}]   # FYLL I - varje banks storlek i kWh, samma ordning")
    else:
        lines += ["battery:", "  enabled: false"]
    pm = sel.get("power_meter")
    if pm and pm.get("entities"):
        lines += ["", "power_meter:   # nätimport/-export och fasströmmar (effektvakt, säkringsskydd, solladdning)",
                  f"  driver: {pm.get('driver') or 'power_w'}", "  entities:"]
        for key, val in pm["entities"].items():
            lines.append(f"    {key}: {val}")
        if pm.get("driver") == "power_w":
            lines.append("    # power_w_invert: true   # om mätaren visar EXPORT som positivt")
        if pm.get("secondary_power_w") and re.fullmatch(r"sensor\.[a-z0-9_]+", str(pm["secondary_power_w"])):
            lines.append(f"  secondary_power_w: {pm['secondary_power_w']}   # annan byggnad - visas, styr inte säkringsskyddet")
    # Veckokoll 2026-12-30 punkt 2, rotorsaken: platshållaren 25 A
    # skrevs in i filen och räknades sedan som vald säkring. Ingen
    # storlek skrivs nu — bekräftelsekortet frågar ägaren, och tills
    # dess räknar planen med högst 16 A. Befintlig säkring i filen
    # behålls av merge_setup_config.
    lines += ["", "# fuse:",
              "#   main_fuse_a: 16  # FYLL I - din huvudsäkring i Ampere (står i elcentralen)"]
    heaters = []
    for item in sel.get("heaters") or []:
        if not isinstance(item, dict):
            continue
        entity = str(item.get("entity") or "")
        if not re.fullmatch(r"climate\.[a-z0-9_]{1,128}", entity):
            continue
        try:
            low, high = float(item.get("min_c")), float(item.get("max_c"))
        except (TypeError, ValueError):
            continue
        if not 5 <= low < high <= 35:
            continue
        name = str(item.get("name") or entity).replace("\n", " ").strip()[:40] or entity
        row = {"entity": entity, "name": name, "min_c": low, "max_c": high,
               "kind": "air_air" if str(item.get("kind") or "") == "air_air" else "direct"}
        room = str(item.get("room") or item.get("area") or "").replace("\n", " ").strip()[:40]
        if room:
            row["room"] = room
        try:
            rated = float(item.get("rated_w"))
        except (TypeError, ValueError):
            rated = None
        if rated is not None and 50 <= rated <= 20000:
            row["rated_w"] = rated
        power = str(item.get("power") or "")
        if re.fullmatch(r"sensor\.[a-z0-9_]{1,128}", power):
            row["power"] = power
        schedule = []
        for win in item.get("schedule") or []:
            if not isinstance(win, dict):
                continue
            start, end = str(win.get("start") or ""), str(win.get("end") or "")
            if not (re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", start)
                    and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", end) and start != end):
                continue
            try:
                temp = float(win.get("temp_c", high))
            except (TypeError, ValueError):
                continue
            days = [d for d in (win.get("days") or range(7))
                    if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6]
            if days:
                schedule.append({"start": start, "end": end,
                                 "temp_c": min(high, max(low, temp)), "days": days})
        if schedule:
            row["schedule"] = schedule[:4]
        heaters.append(row)
    if heaters:
        lines += ["", "electric_heat:   # direktel/luft-luft via climate. control false skriver inget (skuggläge)",
                  "  enabled: true", "  control: false",
                  "  # schedule under en zon går före priset (days 0=måndag … 6=söndag). Se house_config.example.yaml.",
                  "  zones:"]
        for row in heaters:
            lines.append(f"    - entity: {row['entity']}")
            lines.append(f"      name: {json.dumps(row['name'], ensure_ascii=False)}")
            lines.append(f"      kind: {row['kind']}   # direct = element/golvvärme, air_air = luft-luft")
            if row.get("room"):
                lines.append(f"      room: {json.dumps(row['room'], ensure_ascii=False)}")
            lines.append(f"      min_c: {row['min_c']:g}")
            lines.append(f"      max_c: {row['max_c']:g}")
            if row.get("rated_w"):
                lines.append(f"      rated_w: {row['rated_w']:g}   # märkeffekt, räknas mot effekttaket")
            if row.get("power"):
                lines.append(f"      power: {row['power']}")
            if row.get("schedule"):
                lines.append("      schedule:")
                for win in row["schedule"]:
                    lines.append(f"        - days: {json.dumps(win['days'])}")
                    lines.append(f"          start: {json.dumps(win['start'])}")
                    lines.append(f"          end: {json.dumps(win['end'])}")
                    lines.append(f"          temp_c: {win['temp_c']:g}")

    # Ett "entities:" utan rader under blir None i YAML - skriv en tom lista över givare i stället (#127)
    def _indent(t):
        return len(t) - len(t.lstrip())
    for i, ln in enumerate(lines):
        if ln.rstrip().endswith("entities:"):
            nxt = next((x for x in lines[i + 1:] if x.strip() and not x.strip().startswith("#")), "")
            if _indent(nxt) <= _indent(ln):
                lines[i] = ln.rstrip() + " {}"
    return "\n".join(lines) + "\n"


@app.get("/api/ftw-drivers")
async def ftw_drivers():
    """Sourcefuls FTW-drivrutiner som följer med (smartbox/ftw_drivers) och installationens egna (EW_FTW_USER_DRIVERS):
    namn, tillverkare, vad de kan, protokoll, och own för en egen."""
    import re as _re
    import plan_clock
    folder = os.path.join(os.path.dirname(plan_clock.__file__), "ftw_drivers")
    entries = [(f, os.path.join(folder, f), False) for f in sorted(os.listdir(folder)) if f.endswith(".lua")]
    try:
        from drivers import ftw_device
        entries += [(n + ".lua", ftw_device.resolve(n)[0], True) for n in ftw_device.user_drivers()]
    except Exception as e:   # en trasig egen mapp får inte ta bort de inbyggda ur listan
        print(f"⚠️ Egna FTW-drivrutiner: {type(e).__name__}: {e}")
    out = []
    for f, path, own in entries:
        try:
            full = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        drv_block = _re.search(r"^DRIVER\s*=\s*\{.*?\n\}", full, _re.M | _re.S)
        head = drv_block.group(0) if drv_block else full[:16000]
        # Batteristyrning: drivrutinen tar emot kommandot "battery" (driver_command), som pixii, deye, sigenergy
        _cmd = _re.search(r"^function driver_command\b.*?^end", full, _re.M | _re.S)
        can_control = bool(_cmd and '"battery"' in _cmd.group(0))
        g = lambda k: (_re.search(r'\b' + k + r'\s*=\s*"([^"]*)"', head) or [None, None])[1]
        caps = _re.search(r'capabilities\s*=\s*\{([^}]*)\}', head)
        found_caps = _re.findall(r'"([a-z0-9_-]+)"', caps.group(1)) if caps else []
        # Äldre drivrutiner saknar capabilities-tabell i DRIVER (#219 Solinteg, Sigenergy, Atmoce m.fl.):
        # härled från host.emit("pv"|"battery"|"meter"), dock inte exempelfilen hello.lua.
        if not found_caps and f != "hello.lua":
            found_caps = [c for c in ("pv", "battery", "meter") if f'host.emit("{c}"' in full]
        out.append({"id": f[:-4], "name": g("name") or f[:-4], "manufacturer": g("manufacturer") or "",
                    "protocol": (_re.search(r'^PROTOCOL\s*=\s*"([^"]+)"', full[:16000], _re.M) or [None, ""])[1],
                    "capabilities": found_caps,
                    "verification": g("verification_status") or "", "can_control": can_control, "own": own})
    return {"ok": True, "drivers": out}


@app.post("/api/generate-house-config")
async def api_generate_house_config(request: Request):
    sel = await request.json()
    yaml_text = _build_house_config_yaml(sel)
    # #869: nedladdningen tar med värmepump och säkring från filen motorn läser.
    import yaml
    generated = yaml.safe_load(yaml_text) or {}
    path = os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")
    if isinstance(generated, dict) and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as current:
                existing = yaml.safe_load(current) or {}
            if isinstance(existing, dict):
                merged = house_config.running_config_for_download(
                    existing, generated, heat_pump_selected=bool(sel.get("heat_pump")),
                    heat_pump_remove=bool(sel.get("heat_pump_remove")))
                yaml_text = yaml.safe_dump(merged, allow_unicode=True, sort_keys=False)
        except Exception:
            pass
    # Egenkontroll innan den lämnas ut: ska gå att läsa in och bygga drivrutiner
    # från, inte bara vara syntaktiskt rätt YAML - samma verktyg som redan finns.
    import tempfile
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=True) as f:
            f.write(yaml_text)
            f.flush()
            cfg = house_config.load_house_config(f.name)
            house_config.build_car_drivers(cfg)
            house_config.build_heat_pump_driver(cfg)
            house_config.build_solar_driver(cfg)
            house_config.build_spa_driver(cfg)
            house_config.build_battery_driver(cfg)
    except Exception as e:
        return JSONResponse({"ok": False, "error": "Den genererade filen gick inte att läsa in"}, status_code=500)
    return Response(content=yaml_text, media_type="text/yaml",
                     headers={"Content-Disposition": "attachment; filename=house_config.yaml"})


HOUSE_CONFIG_FILE = os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")


def _config_writable() -> bool:
    """Bara installationer som install.sh skapat sparar härifrån (HOUSE_CONFIG_WRITABLE=1
    och filen monterad skrivbar). En handskriven config skrivs aldrig över från webben."""
    return os.environ.get("HOUSE_CONFIG_WRITABLE") == "1" and os.access(HOUSE_CONFIG_FILE, os.W_OK)


def _config_present() -> bool:
    return os.path.isfile(HOUSE_CONFIG_FILE)


@app.get("/api/house-config-status")
async def api_house_config_status(request: Request):
    role, _ = AUTH.session(request)
    owner = role == "owner"
    writable = owner and _config_writable()
    reason = None if writable else ("not_owner" if not owner
                                     else "env_off" if os.environ.get("HOUSE_CONFIG_WRITABLE") != "1"
                                     else "file_readonly")
    return {"writable": writable, "reason": reason, "present": owner and _config_present()}


@app.get("/api/house-config/file")
async def api_house_config_file(request: Request):
    """#869: filen motorn faktiskt läser, oförändrad. Guidens skapade fil byggs från kryssen
    (med värmepump och säkring från den monterade filen), men är inte samma fil."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    try:
        with open(HOUSE_CONFIG_FILE, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return JSONResponse({"error": "Ingen house_config.yaml är monterad."}, status_code=404)
    except OSError:
        return JSONResponse({"error": "Kunde inte läsa house_config.yaml."}, status_code=500)
    return Response(content=text, media_type="text/yaml; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=house_config.yaml"})


def _configured_car_rows(configured, entities=None):
    cars = []
    for car in configured:
        if not isinstance(car, dict):
            continue
        ents = car.get("entities") if isinstance(car.get("entities"), dict) else {}
        row = {
            "id": car.get("id"),
            "name": house_config.car_display_name(car),
            "driver": car.get("driver"),
            "battery_kwh": car.get("battery_kwh"),
            "soc": ents.get("soc"),
            "plugged_in": ents.get("plugged_in"),
            "climate": ents.get("climate"),
            "phases": str((car.get("charger") or {}).get("phases") or "auto"),
            "manual": car.get("driver") == manual_car.DRIVER,
            "manual_soc": manual_car.manual_soc_value(car.get("manual_soc")),
            "charger_id": manual_car.charger_key(car.get("charger")) or None,
        }
        if entities is not None:
            row["soc_options"] = discovery.soc_options(entities, ents.get("soc") if isinstance(ents.get("soc"), str) else None)
        cars.append(row)
    return cars


@app.get("/api/house-config/cars")
async def api_configured_cars(request: Request):
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    want_choices = str(getattr(request, "query_params", {}).get("choices") or "") == "1"
    chargers = []
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        configured = cfg.get("evs") or []
        if not isinstance(configured, list):
            raise ValueError("evs must be a list")
        chargers = [{"id": manual_car.charger_key(ch), "driver": ch.get("driver")}
                    for ch in manual_car.unassigned_chargers(cfg)]
        entities = None
        if want_choices:
            try:
                entities = await asyncio.to_thread(discovery.read_all_entities)
            except Exception:
                entities = []
            if not isinstance(entities, list):
                entities = []
        cars = _configured_car_rows(configured, entities)
    except FileNotFoundError:
        cars = []
    except Exception:
        return JSONResponse({"error": "Kunde inte läsa bilar från house_config.yaml."}, status_code=500)
    return {"cars": cars, "chargers": chargers}


@app.get("/api/house-config/charger-phases-learned")
async def api_charger_phases_learned(request: Request):
    """#1025: laddfaserna mätta ur huvudmätarens fasströmmar senaste 14 dygnen. Bara förslag."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import phase_learn
    return {"ok": True, "learned": await asyncio.to_thread(phase_learn.suggest)}


@app.post("/api/house-config/car-phases")
async def api_set_car_phases(request: Request):
    """Fasval 1/3 för generic bil (Emil 2026-12-17: användaren väljer själv)."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan spara"}, status_code=403)
    if not _config_writable():
        return JSONResponse({"error": "Den här installationen sparar inte från webben."}, status_code=409)
    body = await request.json()
    phases = str(body.get("phases") or "")
    if phases not in ("1", "3", "auto"):
        return JSONResponse({"error": "Välj 1 fas, 3 fas eller Auto"}, status_code=400)
    import yaml as _yaml
    cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    car = next((c for c in (cfg.get("evs") or []) if isinstance(c, dict) and c.get("id") == body.get("id")), None)
    if car is None:
        return JSONResponse({"error": "Bilen finns inte."}, status_code=404)
    car.setdefault("charger", {})["phases"] = int(phases) if phases in ("1", "3") else "auto"
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
        _yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    return {"ok": True, "message": "Sparat. Motorn läser in fasvalet inom en minut."}


@app.get("/api/learned-house")
async def api_learned_house(request: Request):
    """#1025: vad huset lärt sig själv ur historiken — förslag med osäkerhet.

    Bara läsning och bara ägaren. Inlärning skriver aldrig över användarens
    val: förslaget visas som inlärningsförslag och en
    rättelse (POST) vinner alltid och föreslås aldrig tillbaka."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    import house_learning
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    cars = [c for c in (cfg.get("evs") or []) if isinstance(c, dict)]
    learned, configured = {}, {}
    try:
        with ENGINE.connect() as c:
            cols = {r[0] for r in c.execute(text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='sensor_log'")).fetchall()}
            if cars and "ev_power_kw" in cols:
                import car_log
                soc_col = car_log.car_log_column(cars[0].get("id"), "soc")
                if soc_col and soc_col in cols:
                    rows = c.execute(text(
                        f"SELECT extract(epoch FROM timestamp), ev_power_kw, {soc_col} "
                        "FROM sensor_log WHERE timestamp > now() - interval '60 days' "
                        "ORDER BY timestamp")).fetchall()
                    samples = [(float(r[0]), r[1], r[2]) for r in rows if r[0] is not None]
                    cap = house_learning.capacity_from_sessions(
                        house_learning.sessions_from_samples(samples))
                    learned["car_battery_kwh"] = cap
                    configured["car_battery_kwh"] = cars[0].get("battery_kwh")
            if {"indoor_temp", "outdoor_temp"} <= cols:
                rows = c.execute(text(
                    "SELECT avg(indoor_temp), avg(outdoor_temp) FROM sensor_log "
                    "WHERE timestamp > now() - interval '30 days' "
                    "GROUP BY date_trunc('hour', timestamp) "
                    "ORDER BY date_trunc('hour', timestamp)")).fetchall()
                learned["thermal_tau_h"] = house_learning.thermal_time_constant(
                    [(r[0], r[1]) for r in rows])
            if {"shelly_l1_a", "shelly_l2_a", "shelly_l3_a"} <= cols:
                rows = c.execute(text(
                    "SELECT shelly_l1_a, shelly_l2_a, shelly_l3_a FROM sensor_log "
                    "WHERE timestamp > now() - interval '14 days' "
                    "AND shelly_l1_a IS NOT NULL LIMIT 5000")).fetchall()
                learned["phase_balance"] = house_learning.phase_balance(
                    [tuple(r) for r in rows])
    except Exception:
        pass                      # ingen historik än: ärligt tomt, aldrig fel
    corrections = ew_settings.get("learned_house_corrections") or {}
    return {"ok": True, "learned": learned, "configured": configured,
            "corrections": corrections,
            "proposals": house_learning.proposals(learned, configured, corrections)}


@app.post("/api/learned-house/correction")
async def api_learned_house_correction(request: Request):
    """Användarens rättelse av en inlärd uppgift. Vinner alltid; inlärningen
    föreslår aldrig tillbaka över den. Ändrar ingen styrning."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan rätta"}, status_code=403)
    body = await request.json()
    key = str(body.get("key") or "")
    if key not in ("car_battery_kwh", "thermal_tau_h"):
        return JSONResponse({"error": "Okänd uppgift"}, status_code=400)
    try:
        value = float(body.get("value"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "Värdet måste vara en siffra"}, status_code=400)
    if not 0 < value <= 1000:
        return JSONResponse({"error": "Orimligt värde"}, status_code=400)
    corrections = dict(ew_settings.get("learned_house_corrections") or {})
    corrections[key] = value
    ew_settings.update(learned_house_corrections=corrections)
    return {"ok": True, "corrections": corrections}


@app.post("/api/house-config/car-soc")
async def api_set_car_soc(request: Request):
    """#596: byt bilens laddnivåsensor utan att skriva om resten av house_config.yaml."""
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"error": "Bara ägaren kan spara"}, status_code=403)
    if not _config_writable():
        return JSONResponse({"error": "Den här installationen sparar inte från webben. Ladda ner filen i stället."}, status_code=409)
    body = await request.json()
    car_id = body.get("id")
    soc = body.get("soc")
    if not isinstance(soc, str) or not re.fullmatch(r"sensor\.[a-z0-9_]{1,128}", soc):
        return JSONResponse({"error": "Ogiltig laddnivåsensor"}, status_code=400)
    try:
        with open(HOUSE_CONFIG_FILE, encoding="utf-8") as current:
            original = current.read()
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        cars = [car for car in (cfg.get("evs") or []) if isinstance(car, dict) and car.get("id") == car_id]
        if len(cars) != 1:
            return JSONResponse({"error": "Bilen finns inte."}, status_code=404)
        current_soc = (cars[0].get("entities") or {}).get("soc")
        if current_soc == soc:
            return {"ok": True, "message": "Laddnivån är redan vald."}
        entities = await asyncio.to_thread(discovery.read_all_entities)
        if not entities:
            return JSONResponse({"error": "Kunde inte läsa Home Assistant"}, status_code=409)
        allowed = {row["entity"] for row in discovery.soc_options(entities, current_soc if isinstance(current_soc, str) else None)}
        if soc not in allowed:
            return JSONResponse({"error": "Laddnivån finns inte bland bilens sensorer."}, status_code=400)
        updated = house_config.replace_car_soc(original, car_id, soc)
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", encoding="utf-8") as candidate:
            candidate.write(updated)
            candidate.flush()
            checked = house_config.load_house_config(candidate.name)
            house_config.build_car_drivers(checked)
    except Exception:
        return JSONResponse({"error": "Konfigurationen kunde inte uppdateras. Den befintliga filen har inte ändrats."}, status_code=409)
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as target:
        target.write(updated)
    return {"ok": True, "message": "Sparat. Motorn startar om och läser in den nya inställningen inom en minut."}


def _manual_car_save(request, mutate):
    """Gemensam väg för manuell bil: ägare + skrivbar config, validera hela
    den nya configen innan filen rörs, skriv på plats (Docker-monterad fil)."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren kan spara"}, status_code=403)
    if not _config_writable():
        return JSONResponse({"error": "Den här installationen sparar inte från webben."}, status_code=409)
    import yaml as _yaml
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except FileNotFoundError:
        cfg = {"evs": []}
    cfg.pop("_fuse_in_file", None)
    try:
        result = mutate(cfg)
        house_config.build_car_drivers(cfg)
        house_config.build_physical_charger_drivers(cfg)
    except KeyError:
        return JSONResponse({"error": "Bilen finns inte."}, status_code=404)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
        _yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    return result


@app.post("/api/house-config/manual-car")
async def api_add_manual_car(request: Request):
    """Bil utan HA-integration (t.ex. Zeekr): namn, kWh, manuell laddnivå och
    en laddare som redan finns i installationen. Laddningen styrs via laddaren."""
    body = await request.json()
    def mutate(cfg):
        car = manual_car.add_manual_car(
            cfg, name=body.get("name"), battery_kwh=body.get("battery_kwh"),
            manual_soc=body.get("manual_soc"), charger_id=body.get("charger_id") or None)
        return {"ok": True, "car": {"id": car["id"], "name": car["name"]},
                "message": "Bilen är tillagd. Motorn läser in den inom en minut."}
    return _manual_car_save(request, mutate)


@app.post("/api/house-config/manual-car-soc")
async def api_set_manual_car_soc(request: Request):
    body = await request.json()
    def mutate(cfg):
        manual_car.set_manual_soc(cfg, body.get("id"), body.get("manual_soc"))
        return {"ok": True, "message": "Laddnivån är sparad. Motorn läser in den inom en minut."}
    return _manual_car_save(request, mutate)


@app.post("/api/house-config/manual-car-remove")
async def api_remove_manual_car(request: Request):
    body = await request.json()
    def mutate(cfg):
        manual_car.remove_manual_car(cfg, body.get("id"))
        return {"ok": True, "message": "Bilen är borttagen. Laddaren finns kvar i installationen."}
    return _manual_car_save(request, mutate)


# Auto-hitta (Pavan 2026-12-19): systemet söker själv läsande i Home
# Assistant när appen öppnas och visar det som hittats men inte sparats som
# ett kort med verifieringsknapp på Översikt. Användaren ska aldrig behöva
# veta att hen ska skanna igen. Sökningen cachas 10 minuter så Översikt
# inte belastar HA; ingenting sparas förrän knappen trycks.
_auto_found_cache = {"at": 0.0, "result": None}


def _discovery_has_content(result) -> bool:
    """Hittade sökningen något alls? En tom sökning kan vara HA som just
    startade om (Pavan EW-FY37S: 502 i en minut) och får inte gömma
    verifieringskortet i 10 minuter."""
    if not isinstance(result, dict):
        return False
    return any(result.get(k) for k in
               ("cars", "chargers", "battery", "solar", "heat_pump",
                "power_meter", "spa", "radiators", "unknown_devices"))


def _auto_found_proposals(fresh: bool = False) -> list:
    import auto_found
    ttl = 600 if _discovery_has_content(_auto_found_cache["result"]) else 60
    if fresh or _auto_found_cache["result"] is None \
            or time.time() - _auto_found_cache["at"] > ttl:
        _auto_found_cache.update(at=time.time(), result=discovery.discover_house())
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
    except Exception:
        cfg = {}
    # Vilka entiteter svarar just nu? Bara då får auto_found föreslå
    # byte av en vald givare/solmätare som slutat svara; HA onåbar =
    # okänt (None), aldrig "död". Samma cache som övriga läsningar.
    live = None
    try:
        import homeassistant
        if homeassistant.configured() and homeassistant.update_states():
            states = homeassistant.states_snapshot(fetch=False)
            if states:
                live = {eid for eid, st in states.items()
                        if isinstance(st, dict)
                        and str(st.get("state") or "").strip().lower()
                        not in ("unavailable", "unknown", "none", "")}
    except Exception:
        live = None
    # Döda/frusna givare ur motorns tillstånd (punkt 3): en frusen
    # solmätare/innegivare ser levande ut i live, så bytet mot en
    # levande givare föreslogs aldrig för den. Motorn äger sanningen;
    # svarar givaren igen rensar den tillståndet och förslaget
    # försvinner av sig självt.
    dead = set()
    try:
        import dead_sensors
        _ds = dead_sensors.validate_public(
            ew_settings.get(dead_sensors.SETTING_KEY))
        dead = {r["entity"] for r in (_ds or {}).get("rows") or []
                if r.get("entity")}
    except Exception:
        dead = set()
    return auto_found.proposals(
        cfg, _auto_found_cache["result"],
        dismissed=ew_settings.get("auto_found_dismissed") or [],
        settings=ew_settings.load(), live=live, dead=dead)


@app.get("/api/auto-found")
async def api_auto_found(request: Request):
    """Hittat men inte sparat, med verkliga värden för verifieringskortet."""
    if AUTH.session(request)[0] != "owner":
        return {"ok": True, "proposals": []}
    try:
        found = await asyncio.to_thread(_auto_found_proposals)
    except Exception as e:
        # Kortet får aldrig fälla Översikt; HA nere = inget kort just nu.
        print(f"⚠️ Auto-hitta: {type(e).__name__}", flush=True)
        return {"ok": True, "proposals": [], "checked": False}
    return {"ok": True, "proposals": found, "checked": True,
            "writable": _config_writable()}


@app.post("/api/auto-found/accept")
async def api_auto_found_accept(request: Request):
    """Verifieringsknappen: räkna om förslaget ur en färsk sökning på
    servern (klientens kopia litas aldrig på) och spara det."""
    body = await request.json()
    try:
        found = await asyncio.to_thread(_auto_found_proposals, True)
    except Exception:
        return JSONResponse({"error": "Kunde inte läsa Home Assistant just nu. Försök igen om en stund."},
                            status_code=409)
    proposal = next((p for p in found if p["fingerprint"] == body.get("fingerprint")), None)
    if proposal is None:
        return JSONResponse({"error": "Det hittades inte längre i Home Assistant. Öppna enhetens app så laddnivån visas där, och försök igen."},
                            status_code=409)
    import auto_found
    if proposal.get("kind") == "attach_indoor_sensor":
        if AUTH.session(request)[0] != "owner":
            return JSONResponse({"error": "Bara ägaren kan spara"}, status_code=403)
        chosen = auto_found.apply({}, proposal)
        sensors = dict(ew_settings.get("sensors") or {})
        if sensors.get("indoor") and not proposal.get("replaces_dead"):
            return JSONResponse({"error": "Innegivare är redan vald."}, status_code=409)
        # replaces_dead är omräknat ur färsk sökning + live-states
        # ovan: den valda givaren svarar bevisligen inte just nu.
        sensors["indoor"] = [{"key": "in_1", "entity": chosen["entity"],
                              "label": str(chosen["label"])[:60]}]
        ew_settings.update(sensors=sensors)
        _auto_found_cache["result"] = None
        return {"ok": True, "message": "Klart. Innetemperaturen läses nu från givaren. Motorn använder den från nästa varv."}
    def mutate(cfg):
        car = auto_found.apply(cfg, proposal, battery_kwh=body.get("battery_kwh"))
        if proposal.get("kind") == "attach_meter":
            return {"ok": True, "message": "Klart. Elmätaren är sparad. Motorn läser in den inom en minut."}
        if proposal.get("kind") == "replace_solar_meter":
            return {"ok": True, "message": "Klart. Solmätaren är bytt. Motorn läser in den inom en minut."}
        return {"ok": True, "car": {"id": car.get("id"), "name": car.get("name")},
                "message": "Klart. Laddnivån hämtas nu automatiskt från Home Assistant. Motorn läser in det inom en minut."}
    result = _manual_car_save(request, mutate)
    if isinstance(result, dict) and result.get("ok"):
        _auto_found_cache["result"] = None
    return result


@app.post("/api/auto-found/dismiss")
async def api_auto_found_dismiss(request: Request):
    """Nej tack: kom ihåg valet för just den sensorn, tjata inte igen."""
    if AUTH.session(request)[0] != "owner":
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    body = await request.json()
    fingerprint = str(body.get("fingerprint") or "")
    if not re.fullmatch(r"[0-9a-f]{16}", fingerprint):
        return JSONResponse({"error": "Ogiltigt förslag"}, status_code=400)
    dismissed = list(ew_settings.get("auto_found_dismissed") or [])
    if fingerprint not in dismissed:
        ew_settings.update(auto_found_dismissed=(dismissed + [fingerprint])[-50:])
    return {"ok": True}


@app.get("/api/ocpp")
async def api_ocpp_status(request: Request):
    """Inbyggd OCPP-server: anslutna laddboxar + adressen att skriva i boxen.

    Kortet i Inställningar visas bara när det gäller huset: en box har
    kopplat upp sig, en OCPP-box är tillagd, eller ingen laddbox alls finns
    i installationen ännu (då är OCPP vägen in). Annars dolt - inget brus
    i ett färdigt hus (helhetskontroll 2026-12-18).
    """
    if AUTH.session(request)[0] != "owner" or ocpp_server is None:
        return JSONResponse({"error": "Bara ägaren"}, status_code=403)
    status = {}
    try:
        with open(ocpp_server.STATUS_PATH, encoding="utf-8") as f:
            status = json.load(f)
    except (OSError, ValueError):
        status = {}
    stations = status.get("stations") if isinstance(status.get("stations"), list) else []
    configured, has_charger = [], False
    try:
        cfg = house_config.load_house_config(HOUSE_CONFIG_FILE)
        for ch in list(cfg.get("chargers") or []) + [
                (ev or {}).get("charger") for ev in (cfg.get("evs") or []) if isinstance(ev, dict)]:
            if isinstance(ch, dict) and ch.get("id"):
                has_charger = True
                if ch.get("driver") == "ocpp":
                    configured.append(str(ch["id"]))
    except Exception:
        pass
    port = status.get("port") or ocpp_server.port_from_env()
    host = request.url.hostname or ""
    # Gammal statusfil = motorn rapporterar inte längre: visa aldrig
    # "Ansluten" ur en död fil (Pavan 2026-12-19).
    import time as _time
    updated_at = status.get("updated_at")
    stale = not isinstance(updated_at, (int, float)) or (_time.time() - updated_at) > 180
    if stale:
        stations = [{**st, "connected": False} if isinstance(st, dict) else st
                    for st in stations]
    seen = {str(st.get("id")): st for st in stations if isinstance(st, dict)}
    configured_offline = [
        {"id": cid, "last_seen": (seen.get(cid) or {}).get("last_seen")}
        for cid in configured
        if not (seen.get(cid) or {}).get("connected")]
    return {"port": port, "host": host,
            "address": f"ws://{host}:{port}/" if host else "",
            "stations": stations, "configured": configured,
            "configured_offline": configured_offline,
            "show": bool(stations or configured or not has_charger),
            "writable": _config_writable(),
            "engine_seen": bool(status) and not stale}


@app.post("/api/house-config/ocpp-charger")
async def api_add_ocpp_charger(request: Request):
    """Lägg till en uppkopplad OCPP-laddbox med ett tryck (ägaren)."""
    if ocpp_charger is None:
        return JSONResponse({"error": "OCPP stöds inte i den här versionen."}, status_code=409)
    body = await request.json()
    def mutate(cfg):
        entry = ocpp_charger.add_ocpp_charger(cfg, body.get("station_id"), phases=body.get("phases"))
        return {"ok": True, "charger": {"id": entry["id"], "driver": entry["driver"]},
                "message": "Laddboxen är tillagd. Motorn läser in den inom en minut. "
                           "Börja i skuggläge och verifiera innan skarp styrning."}
    return _manual_car_save(request, mutate)


@app.post("/api/save-house-config")
async def api_save_house_config(request: Request):
    role, _ = AUTH.session(request)
    if role != "owner":
        return JSONResponse({"ok": False, "error": "Bara ägaren kan spara"}, status_code=403)
    if not _config_writable():
        return JSONResponse({"ok": False, "error": "Den här installationen sparar inte från webben. Ladda ner filen i stället."},
                            status_code=409)
    resp = await api_generate_house_config(request)
    if not isinstance(resp, Response):
        return resp
    if getattr(resp, "status_code", 200) != 200:
        return resp
    import yaml
    try:
        with open(HOUSE_CONFIG_FILE, encoding="utf-8") as current:
            existing = yaml.safe_load(current) or {}
        if not isinstance(existing, dict):
            raise ValueError("Configuration must be a mapping")
        _sel = await request.json()
        merged = house_config.merge_setup_config(
            existing, yaml.safe_load(resp.body),
            heat_pump_remove=bool(isinstance(_sel, dict) and _sel.get("heat_pump_remove")))
        yaml_text = yaml.safe_dump(merged, allow_unicode=True, sort_keys=False)
        # Validate the actual merged document, not just the discovery template.
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", encoding="utf-8") as candidate:
            candidate.write(yaml_text)
            candidate.flush()
            cfg = house_config.load_house_config(candidate.name)
            for build in (house_config.build_car_drivers, house_config.build_heat_pump_driver,
                          house_config.build_solar_driver, house_config.build_spa_driver,
                          house_config.build_battery_driver):
                build(cfg)
    except Exception:
        return JSONResponse({"ok": False, "error": "Konfigurationen kunde inte uppdateras. Den befintliga filen har inte ändrats."}, status_code=409)
    # Skrivs på plats (samma fil, inte en ny): Docker monterar filen, och en ny fil syns inte i motorn.
    with open(HOUSE_CONFIG_FILE, "w", encoding="utf-8") as f:
        f.write(yaml_text)
    return {"ok": True, "message": "Sparat. Motorn startar om och läser in den nya inställningen inom en minut."}


import i18n_routes  # noqa: E402
i18n_routes.register(app)
import web_common  # noqa: E402
web_common.register(app, lambda r: AUTH.session(r)[0], lambda: not webauth.owner_password(), engine=ENGINE)
app.mount("/static", StaticFiles(directory="static"), name="static")


_INDEX_CACHE = {"key": None, "html": ""}


def _index_html() -> str:
    """index.html med versionsmärkta app.js/style.css/wd2 (?v=innehållets hash). #167: Home Assistant-appen på iOS visade en
    sparad, gammal style.css trots Cache-Control: no-cache - ett nytt filnamn per version hämtas alltid på nytt."""
    import hashlib
    assets = ("app.js", "charts.js", "news_systest.js", "style.css", "wd2/wd2.css", "wd2/wd2.js",
              "verification.css", "verification.js")
    shared = ("ew_common.js", "planclock.js", "planskyline.js", "liveflow.js",
              "journal.js", "ai_assistant.js", "driver_catalog.js")
    shared_dir = next((d for d in ("/opt/energywizard/smartbox/static", "/smartbox/static",
                                   "../smartbox/static") if os.path.isdir(d)), None)
    files = ("static/index.html", *(f"static/{name}" for name in assets),
             *([os.path.join(shared_dir, name) for name in shared] if shared_dir else []))
    key = tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in files)
    if _INDEX_CACHE["key"] != key:
        html = open(files[0], encoding="utf-8").read()
        for name in assets:
            v = hashlib.sha1(open(f"static/{name}", "rb").read()).hexdigest()[:10]
            html = html.replace(f'"static/{name}"', f'"static/{name}?v={v}"')
        if shared_dir:
            for name in shared:
                path = os.path.join(shared_dir, name)
                if os.path.exists(path):
                    v = hashlib.sha1(open(path, "rb").read()).hexdigest()[:10]
                    html = html.replace(f'"{name}"', f'"{name}?v={v}"')
        _INDEX_CACHE.update(key=key, html=html)
    return _INDEX_CACHE["html"]


@app.get("/wd2")
async def wd2_redirect():
    return RedirectResponse("./", status_code=307)


@app.get("/wd2/")
@app.get("/wd2/{sub:path}")
async def wd2_spa(sub: str = ""):
    return RedirectResponse("../", status_code=307)


@app.get("/{full_path:path}")
async def spa(full_path: str):
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-cache"})
