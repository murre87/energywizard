"""EnergyWizard Mobil (ewapp): lättviktig mobilsida för laddning. Delar HA-, databas- och överstyrningslogik med smartbox (paketeras med bilden).
Serveras under /m/ (nginx tar bort prefixet). Allt kräver inloggning med samma lösenord som dashboarden. Bil-knapparna skriver samma överstyrningar som dashboarden (overrides) och slår på/av laddaren direkt."""
import base64, gzip, hashlib, hmac, ipaddress, json, math, os, re, sys, time, datetime as dt
from zoneinfo import ZoneInfo
from contextlib import asynccontextmanager

# Image updates must not import shared helpers from an older host checkout.
sys.path.insert(0, "/opt/energywizard/smartbox" if os.path.isdir("/opt/energywizard/smartbox") else "/smartbox")
import requests
from fastapi import FastAPI, HTTPException, Request
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, text

import homeassistant as H
try:
    import device_tokens
    import qr_svg
    import widget_summary
except ImportError:                   # äldre smartbox/ på värden: mobil-API:t (#785) är av, resten som förut
    device_tokens = qr_svg = widget_summary = None
try:
    import push_notify
except ImportError:                   # äldre smartbox/ på värden: push är av, resten som förut
    push_notify = None
from webauth import session_key
from local_sql import local_sql
try:
    from local_sql import installation_timezone
except ImportError:                   # äldre smartbox/ på värden: svensk tid som förut
    installation_timezone = None
import timed_override   # #397: varmvatten "Till" med tid

def tz():
    """Installationens tidszon (elprisområdets, via installation_timezone ur local_sql-modulen) - läses vid
    varje anrop, så ett byte i inställningarna slår igenom utan omstart. Svensk tid som reserv."""
    if installation_timezone is not None:
        try:
            return installation_timezone()
        except Exception:
            pass
    return ZoneInfo("Europe/Stockholm")


try:
    import ew_settings
except ImportError:                   # äldre smartbox/ på värden: bara DASHBOARD_PASSWORD, som förut
    ew_settings = None
_ENV_PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "")
PASSWORD = _ENV_PASSWORD or (ew_settings.get("dashboard_password", "") if ew_settings else "") or ""
SECRET = session_key(PASSWORD, "ewapp")


def _sync_password():
    """Lösenordet från webbens startguide gäller direkt, utan omstart (bara när det inte
    kommer från DASHBOARD_PASSWORD)."""
    global PASSWORD, SECRET
    if _ENV_PASSWORD or ew_settings is None:
        return
    pw = ew_settings.get("dashboard_password", "") or ""
    if pw != PASSWORD:
        PASSWORD, SECRET = pw, session_key(pw, "ewapp")
from sqlalchemy import URL as _SA_URL
ENGINE = create_engine(_SA_URL.create("postgresql+psycopg", username=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'], host=os.environ.get('POSTGRES_HOST', 'postgres-smartbox'), database=os.environ['POSTGRES_DB']), pool_pre_ping=True, pool_size=3, max_overflow=2, pool_timeout=5, connect_args={"connect_timeout": 10, "options": "-c lock_timeout=5000 -c statement_timeout=120000 -c idle_in_transaction_session_timeout=120000"})  # tak, se database_engine.py

# Bilarna och deras laddboxar kommer från installationen (house_config.yaml, evs[]) - inga bilar eller entiteter är
# inbyggda (2026-11-04). Valfria entiteter (lås, luckor, knappar, räckvidd ...) visas bara om de är valda.
import house_config as HC

HOUSE_CONFIG_PATH = os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")


def _load_cars():
    try:
        cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
    except Exception as e:
        print(f"⚠️ Kunde inte läsa {HOUSE_CONFIG_PATH}: {e}", flush=True)
        cfg = {}
    drivers = HC.build_charger_drivers(cfg)
    specs = HC.car_specs(cfg)
    cars = {}
    for ev in cfg.get("evs") or []:
        cid = ev.get("id")
        if not cid:
            continue
        e = ev.get("entities") or {}
        ch = ev.get("charger") or {}
        ce = ch.get("entities") or {}
        cars[cid] = {
            "name": HC.car_display_name(ev), "charger": getattr(drivers.get(cid), "id", "") or "",
            "status": ce.get("status"), "power": ce.get("power_kw") or ce.get("power"), "online": ce.get("online"),
            # #1123: alla laddboxentiteter för dataåldern - en färsk rapport
            # från effekt/gräns/switch bevisar att integrationen lever även
            # när statussträngen stått oförändrad sedan pausen.
            "charger_entities": [e for e in ce.values() if isinstance(e, str) and e],
            "soc": e.get("soc"), "tracker": e.get("tracker"), "plugged_in": ev.get("plugged_in") or e.get("plugged_in"), "cap_kwh": float(ev.get("battery_kwh") or 60),
            "phases": 1 if specs.get(cid, {}).get("phases") == "1" else 3, "fixed_phases": specs.get(cid, {}).get("phases") == "1",
            "max_a": int(ch["max_a"]) if ch.get("max_a") else None,      # installationens maxström (#182), annars inlärd/16
            "arrival": e.get("arrival_time"), "dist": e.get("distance_to_arrival"), "destination": e.get("destination_tracker"),
            "climate": e.get("climate"), "inside": e.get("inside_temp"), "shift": e.get("shift_state"),
            "lock": e.get("lock"), "trunk": e.get("trunk"), "frunk": e.get("frunk"),
            "facts": {k: e.get(k) for k in ("range", "outside_temp", "daily_distance") if e.get(k)},
            "tpms": [x for x in (e.get("tpms") or []) if x],
            "buttons": {k: e.get(f"{k}_button") for k in ("flash", "horn", "wake", "refresh", "start_charge") if e.get(f"{k}_button")},
            "notify": ev.get("notify"),           # vilka användares telefoner som får bilens aviseringar (tomt = alla)
            "sleeps": bool(e.get("wake_button") or e.get("update_button")),  # bilen somnar/hämtar bara på begäran - larma inte i onödan
        }
    return cars, drivers


CARS, CHARGER_DRV = _load_cars()


def _load_house_parts():
    """Sol, spabad och väder ur installationen (house_config.yaml) - inga husspecifika entitetsnamn i appen."""
    try:
        cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
    except Exception:
        cfg = {}
    sol = cfg.get("solar") or {}
    on = bool(sol.get("enabled"))
    se = (sol.get("entities") or {}) if on else {}
    is_se = on and sol.get("driver") == "solaredge"

    def chain(own, defaults):
        own = H._as_list(own)
        return own + ([d for d in defaults if d not in own] if is_se else [])
    try:
        drv = HC.build_solar_driver(cfg) if on else None
    except Exception as e:
        print(f"⚠️ Soldrivrutinen: {e}", flush=True)
        drv = None
    solar = {"pv": chain(se.get("pv_power_w"), H.SOLAREDGE_DEFAULT_PV), "today": chain(se.get("today_kwh"), H.SOLAREDGE_DEFAULT_TODAY),
             "status": chain(se.get("status"), H.SOLAREDGE_DEFAULT_STATUS),
             "limit": (sol.get("curtailment") or {}).get("entity") or se.get("limit") or (H.SOLAREDGE_DEFAULT_LIMIT if is_se else None),
             "can_limit": HC.solar_can_limit_export(cfg) if on else False,
             "driver": drv}
    spa = cfg.get("spa") or {}
    spa_e = (spa.get("entities") or {}) if spa.get("enabled") else {}
    ents = set()

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", x):
            ents.add(x)
    walk(cfg)
    return solar, spa_e, cfg.get("weather_entity"), ents


SOLAR, SPA_E, WEATHER_CFG, CFG_ENTITIES = _load_house_parts()

_CFG_MTIME = None
_CFG_CHECK_AT = 0.0


def _maybe_reload_config():
    """house_config.yaml ändrad (ny bil/enhet vald i wd) slår igenom utan
    omstart: ladda om bilar/husdelar när filens mtime ändrats. Högst en
    kontroll var 5:e sekund; fel behåller gamla värden."""
    global CARS, CHARGER_DRV, SOLAR, SPA_E, WEATHER_CFG, CFG_ENTITIES, _CFG_MTIME, _CFG_CHECK_AT
    now = time.time()
    if now - _CFG_CHECK_AT < 5:
        return
    _CFG_CHECK_AT = now
    try:
        mtime = os.path.getmtime(HOUSE_CONFIG_PATH)
    except OSError:
        return
    if _CFG_MTIME is None:
        _CFG_MTIME = mtime
        return
    if mtime == _CFG_MTIME:
        return
    _CFG_MTIME = mtime
    try:
        CARS, CHARGER_DRV = _load_cars()
        SOLAR, SPA_E, WEATHER_CFG, CFG_ENTITIES = _load_house_parts()
        print("♻️ house_config.yaml omladdad", flush=True)
    except Exception as e:
        print(f"⚠️ Kunde inte ladda om house_config: {e}", flush=True)


def first_num(st: dict, ents):
    for e in ents or []:
        v = num(st, e)
        if v is not None:
            return v
    return None


def attr_num(st: dict, e, a):
    try:
        # resolve_entity definieras längre ned; suffixvarianten (_2) gäller även attribut.
        resolved = resolve_entity(st, e) if e else None
        v = ((st.get(resolved) or {}).get("attributes") or {}).get(a) if resolved else None
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def spa_temps(st: dict):
    """(vattentemp, måltemp, värmarens läge) ur spa.entities."""
    e = SPA_E
    temp = num(st, e["current_temp"]) if e.get("current_temp") else None
    target = num(st, e["target_temp"]) if e.get("target_temp") else None
    # Balboa: current_temp/target_temp pekar på climate-entiteten (state
    # "heat", temperaturerna i attribut) — appen visade null (odlan 2026-12-16).
    _clim = e.get("climate") or next((x for x in (e.get("current_temp"), e.get("target_temp"))
                                      if isinstance(x, str) and x.startswith("climate.")), None)
    if _clim:
        e = {**e, "climate": _clim}
    if e.get("climate"):
        temp = temp if temp is not None else attr_num(st, e["climate"], "current_temperature")
        t = attr_num(st, e["climate"], "temperature")
        target = t if t is not None else target
    return temp, target, (val(st, e["water_heater"]) if e.get("water_heater") else None)


def weather_entity(st: dict):
    """Väderentiteten: weather_entity i installationen, annars den första weather.* i Home Assistant."""
    if WEATHER_CFG:
        return WEATHER_CFG
    return next((e for e in sorted(st) if e.startswith("weather.")), None)
WATCH_AFTER_S = {c["soc"]: 48 * 3600 for c in CARS.values() if c["sleeps"] and c["soc"]}
WATCH = [x for c in CARS.values() for x in (c["status"], c["soc"]) if x]

def _ct_eq(a, b) -> bool:
    """Konstanttidsjämförelse som tål icke-ASCII-text. hmac.compare_digest kastar TypeError på en str med å, ä eller ö, så en felaktig gissning med
    svenska tecken blev 500 i stället för 401."""
    import hmac
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


@asynccontextmanager
async def _lifespan(_app):
    _start_watch()
    _gw_autostart()      # definierad längre ned; anropas först vid uppstart
    yield


try:
    import update_trial as _update_trial
    _update_trial.boot_self_check(os.environ.get("APP_VERSION", ""))
except Exception:
    pass

app = FastAPI(title="EnergyWizard Mobil", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=_lifespan)
app.add_middleware(GZipMiddleware, minimum_size=500)
try:
    import ew_journal
    ew_journal.install("app")                  # installationens logg (smartbox/ew_journal.py)
except Exception as _je:
    print(f"⚠️ Loggen startade inte: {_je}")
_cache = {"t": 0.0, "states": {}}


# -- inloggning ------------------------------------------------------------------------------------------------------
GUEST_USER, GUEST_PASS = os.environ.get("GUEST_USER", ""), os.environ.get("GUEST_PASS", "")
EXTRA_USERS = {}                                   # EW_USERS="elin:713803:family,namn2:lösen2": egna konton. Roll family (standard) = bil, schema, ljus; owner = allt
EXTRA_ROLES = {}
for _pair in os.environ.get("EW_USERS", "").split(","):
    _parts = _pair.strip().split(":")
    if len(_parts) >= 2 and _parts[0].strip() and _parts[1].strip():
        EXTRA_USERS[_parts[0].strip().lower()] = _parts[1].strip()
        EXTRA_ROLES[_parts[0].strip().lower()] = _parts[2].strip() if len(_parts) > 2 and _parts[2].strip() in ("owner", "family") else "family"


def _sign(exp: int, role: str = "owner", user: str = "") -> str:
    user = (user or role).replace(".", "_")
    return f"{exp}.{role}.{user}.{hmac.new(SECRET, f'{exp}.{role}.{user}'.encode(), hashlib.sha256).hexdigest()}"


def _bearer_info(request: Request):
    """Verifierad enhetstoken (#785) som dict, eller None. Cachas per anrop.

    Ger bara samma roller som kakan – aldrig ew2: lås/upplåsning/luckor
    kräver alltid lösenordsomverifiering via /api/secure.
    """
    cached = getattr(request.state, "_ew_bearer_info", "unset")
    if cached != "unset":
        return cached
    info = None
    if device_tokens is not None:
        raw = device_tokens.extract_bearer(request.headers.get("authorization"))
        if raw:
            try:
                with ENGINE.begin() as conn:
                    info = device_tokens.verify_token(conn, raw, client_ip=client_ip(request))
            except Exception:
                info = None
    request.state._ew_bearer_info = info
    return info


def _session(request: Request):
    """(roll, användare) ur kakan eller Bearer-token, eller (None, None)."""
    v = request.cookies.get("ew", "")
    try:
        exp, role, user, sig = v.split(".", 3)
        if int(exp) > time.time() and role in ("owner", "family", "guest") and _ct_eq(sig, hmac.new(SECRET, f"{exp}.{role}.{user}".encode(), hashlib.sha256).hexdigest()):
            return role, user
    except Exception:
        pass
    if request.headers.get("authorization"):
        info = _bearer_info(request)
        if info:
            return info["role"], info["user"]
    return None, None


def _role(request: Request):
    return _session(request)[0]


def _ok(request: Request) -> bool:
    return _role(request) is not None


def _user_password(user: str):
    """Lösenordet för den inloggade användaren (används för omverifiering vid upplåsning av bilen)."""
    if user == "owner":
        return PASSWORD
    return EXTRA_USERS.get(user.lower())


def _is_https(request: Request) -> bool:
    return (request.headers.get("x-forwarded-proto", "").lower() == "https"
            or request.url.scheme == "https")


def client_ip(request: Request) -> str:
    """Klientens IP. X-Forwarded-For litas bara när anropet kommer från vår egen proxy (privat nät): annars kan klienten förfalska den och kringgå inloggningsspärren."""
    peer = request.client.host if request.client else "?"
    try:
        # Bara loopback eller uttryckligt angiven proxy litas på för
        # X-Forwarded-For. Hela LAN:et är privat - en angripare där kunde
        # annars förfalska headern och kringgå inloggningsspärren.
        trusted = ipaddress.ip_address(peer).is_loopback or peer in {
            x.strip() for x in os.environ.get("EW_TRUSTED_PROXIES", "").split(",") if x.strip()}
    except ValueError:
        trusted = False
    xff = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    return xff[-1] if (xff and trusted) else peer


_fails: dict = {}


@app.post("/api/login")
async def login(request: Request):
    ip = client_ip(request)
    if _fails.get(ip, (0, 0))[0] >= 8 and time.time() - _fails[ip][1] < 600:
        raise HTTPException(429, "För många försök – vänta några minuter")
    body = await request.json()
    user, pw = str(body.get("user", "")).strip(), str(body.get("password", ""))
    role = who = None
    if user.lower() in ("", "admin") and PASSWORD and _ct_eq(pw, PASSWORD):
        role, who = "owner", "owner"
    elif user.lower() in EXTRA_USERS and _ct_eq(pw, EXTRA_USERS[user.lower()]):
        canonical = next(name for name in EXTRA_USERS if name == user.lower())
        role, who = EXTRA_ROLES.get(canonical, "family"), canonical
    elif GUEST_USER and GUEST_PASS and _ct_eq(user.lower(), GUEST_USER.lower()) and _ct_eq(pw, GUEST_PASS):
        role, who = "guest", GUEST_USER.lower()
    if not role:
        n = _fails.get(ip, (0, 0))[0] + 1
        _fails[ip] = (n, time.time())
        raise HTTPException(401, "Fel användarnamn eller lösenord")
    _fails.pop(ip, None)
    print(f"🔑 ewapp inloggning: {who} ({role})", flush=True)
    r = JSONResponse({"ok": True, "role": role, "user": who})
    days = 90 if role in ("owner", "family") else 30
    # Punkt 31: secure följer faktisk https - över http på LAN sparas
    # en Secure-kaka aldrig och inloggningen loopade.
    r.set_cookie("ew", _sign(int(time.time()) + days * 86400, role, who), max_age=days * 86400, httponly=True, secure=_is_https(request), samesite="lax", path="/")
    return r


@app.post("/api/logout")
async def logout():
    r = JSONResponse({"ok": True})
    for k in ("ew", "ew2"):
        r.delete_cookie(k, path="/")
    return r


@app.middleware("http")
async def guard(request: Request, call_next):
    _sync_password()
    _maybe_reload_config()
    p = request.url.path
    if p.startswith("/api/") and p not in ("/api/login", "/api/logout"):
        role = _role(request)
        if role is None:
            return JSONResponse({"detail": "Inte inloggad"}, status_code=401)
        if role == "guest" and request.method != "GET" and p not in ("/api/clienterr", "/api/mobile/session"):
            return JSONResponse({"detail": "Gästläge: du kan bara titta, inte ändra något"}, status_code=403)
        if role == "guest" and request.method == "GET" and p.startswith(
                ("/api/settings", "/api/log", "/api/tokens", "/api/installs", "/api/ai",
                 "/api/support", "/api/export", "/api/easee")):
            return JSONResponse({"detail": "Gästläge: den här sidan är bara för ägaren"}, status_code=403)
        if role == "family" and request.method != "GET" and p != "/api/mobile/session" and not (p.startswith(("/api/car/", "/api/tesla/", "/api/lights", "/api/trip", "/api/schedule", "/api/secure", "/api/clienterr", "/api/mobile/push"))):
            return JSONResponse({"detail": "Det här kan bara administratören ändra"}, status_code=403)
    resp = await call_next(request)
    resp.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Strict-Transport-Security": "max-age=31536000",
                         "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()"})
    if p.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"            # styrdata ska aldrig ligga kvar i en cache
    return resp


# -- statiska filer: gzip + cache (laddtid 2026-12-22) ---------------------------------------------------------------
# app.js+style.css+delade skript var ~320 kB okomprimerat med no-cache vid varje
# kallstart. Nu: gzip när klienten accepterar det (app.js 187 -> ~58 kB), ETag/
# 304 annars, och lång immutable-cache BARA för URL:er med ?v=<VERSION> (index
# sätter den; VERSION är en innehållshash av alla statiska filer, så en ny
# version ger nya URL:er och gammal kod kan aldrig fastna). Utan ?v= (gamla
# länkar, service workerns precache) gäller no-cache som förut.
_STATIC_CACHE = {}


def _static_entry(path):
    st = os.stat(path)
    key = os.path.abspath(path)
    hit = _STATIC_CACHE.get(key)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2], hit[3], hit[4]
    with open(path, "rb") as f:
        raw = f.read()
    gz = gzip.compress(raw, compresslevel=6) if len(raw) > 1024 else None
    etag = hashlib.sha256(raw).hexdigest()[:32]
    _STATIC_CACHE[key] = (st.st_mtime_ns, st.st_size, raw, gz, etag)
    return raw, gz, etag


def _accepts_gzip(request):
    ae = request.headers.get("accept-encoding", "") if request is not None else ""
    return bool(re.search(r"(^|,)\s*(gzip|\*)(\s*;\s*q=(?!0(\.0+)?\s*(,|$))[^,]*)?\s*(,|$)", ae))


def _static_response(request, path, media_type, extra_headers=None, force_no_cache=False):
    raw, gz, etag = _static_entry(path)
    return _bytes_response(request, raw, gz, etag, media_type, extra_headers, force_no_cache)


def _bytes_response(request, raw, gz, etag, media_type, extra_headers=None, force_no_cache=False):
    versioned = not force_no_cache and request is not None and request.query_params.get("v") == VERSION
    use_gz = bool(gz) and _accepts_gzip(request)
    tag = f'"{etag}-gz"' if use_gz else f'"{etag}"'
    headers = {"Cache-Control": "public, max-age=31536000, immutable" if versioned else "no-cache",
               "ETag": tag, "Vary": "Accept-Encoding"}
    if extra_headers:
        headers.update(extra_headers)
    inm = request.headers.get("if-none-match", "") if request is not None else ""
    if tag in [t.strip() for t in inm.split(",")]:
        return Response(status_code=304, headers=headers)
    if use_gz:
        headers["Content-Encoding"] = "gzip"
        return Response(gz, media_type=media_type, headers=headers)
    return Response(raw, media_type=media_type, headers=headers)


# -- mobil-API och enhetstokens (#785) --------------------------------------------------------------------------------
def _require_owner(request: Request) -> str:
    role, user = _session(request)
    if role != "owner":
        raise HTTPException(403, "Det här kan bara administratören ändra")
    if device_tokens is None:
        raise HTTPException(503, "Mobil-API:t är inte tillgängligt i den här versionen")
    return user


@app.get("/api/mobile/ping")
async def mobile_ping(request: Request):
    role, user = _session(request)
    return {"ok": True, "v": 1, "role": role, "user": user, "server": "energywizard",
            "version": os.environ.get("APP_VERSION", "dev")}


@app.post("/api/mobile/session")
async def mobile_session(request: Request):
    """Växlar en giltig Bearer-token mot en 24 h ew-kaka för WebViewn. Sätter aldrig ew2."""
    info = _bearer_info(request)
    if not info:
        raise HTTPException(401, "Inte inloggad")
    r = JSONResponse({"ok": True, "role": info["role"], "user": info["user"], "expires_in": 86400})
    r.set_cookie("ew", _sign(int(time.time()) + 86400, info["role"], info["user"]),
                 max_age=86400, httponly=True, secure=_is_https(request), samesite="lax", path="/")
    return r


# -- pushnotiser till appen (UnifiedPush, smartbox/push_notify.py) ------------------------------------------------------
# Endpointen är en hemlighet: den tas emot vid registrering och returneras aldrig.
# Registrering kräver Bearer-token (inte bara kaka) så prenumerationen kan bindas
# till enhetstokenen och sluta gälla när tokenen återkallas. Gäst får inte push.
_push_test_last = {}


def _push_bearer(request: Request):
    if push_notify is None:
        raise HTTPException(503, "Pushnotiser är inte tillgängliga i den här versionen")
    info = _bearer_info(request)
    if not info:
        raise HTTPException(401, "Inte inloggad")
    if info["role"] not in ("owner", "family"):
        raise HTTPException(403, "Bara ägare och familj kan ta emot pushnotiser")
    return info


def _push_test_user(request: Request):
    """#957: testnotisen går till den som är inloggad, med kaka eller Bearer.
    Registrering kräver fortfarande Bearer, så prenumerationen kan knytas till enhetstoken."""
    if push_notify is None:
        raise HTTPException(503, "Pushnotiser är inte tillgängliga i den här versionen")
    role, user = _session(request)
    if not user or role not in ("owner", "family"):
        raise HTTPException(401 if role is None else 403,
                            "Inte inloggad" if role is None else "Bara ägare och familj kan ta emot pushnotiser")
    return {"role": role, "user": user}


@app.get("/api/mobile/push")
async def mobile_push_info(request: Request):
    """VAPID-nyckeln appen registrerar sig med + egna prenumerationer (metadata, aldrig endpoint)."""
    info = _push_bearer(request)
    with ENGINE.begin() as conn:
        mine = push_notify.list_meta(conn, user_name=info["user"])
    return {"ok": True, "transport": push_notify.TRANSPORT_UNIFIEDPUSH,
            "transports": [push_notify.TRANSPORT_FCM,
                           push_notify.TRANSPORT_UNIFIEDPUSH],
            "vapid_public_key": push_notify.vapid_public_key(), "subscriptions": mine}


@app.post("/api/mobile/push")
async def mobile_push_register(request: Request):
    info = _push_bearer(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    keys = body.get("keys") or {}
    try:
        with ENGINE.begin() as conn:
            transport = str(body.get("transport") or push_notify.TRANSPORT_UNIFIEDPUSH)
            meta = push_notify.register(
                conn,
                endpoint=(body.get("fcm_token") or body.get("endpoint", ""))
                if transport == push_notify.TRANSPORT_FCM else body.get("endpoint", ""),
                p256dh=keys.get("p256dh") or body.get("p256dh"),
                auth=keys.get("auth") or body.get("auth"),
                user_name=info["user"], role=info["role"], token_id=info.get("id"),
                device_name=body.get("device_name"), transport=transport)
    except ValueError as e:
        raise HTTPException(400, str(e))
    logact(request, f"Pushnotiser påslagna för en telefon ({info['user']})")
    return {"ok": True, "subscription": meta}


@app.post("/api/mobile/push/unregister")
async def mobile_push_unregister(request: Request):
    info = _push_bearer(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    with ENGINE.begin() as conn:
        removed = push_notify.unregister(conn, endpoint=body.get("endpoint", ""),
                                         user_name=info["user"], role=info["role"])
    if removed:
        logact(request, f"Pushnotiser avstängda för en telefon ({info['user']})")
    return {"ok": True, "removed": removed}


@app.post("/api/mobile/push/test")
async def mobile_push_test(request: Request):
    """Testnotis till den egna användarens telefoner, högst en per minut."""
    info = _push_test_user(request)
    now = time.time()
    if now - _push_test_last.get(info["user"], 0) < 60:
        raise HTTPException(429, "Vänta en minut mellan testnotiser")
    _push_test_last[info["user"]] = now
    with ENGINE.begin() as conn:
        result = push_notify.send_all(
            "🔔 Testnotis från EnergyWizard",
            "Pushnotiser fungerar på den här telefonen. Kategorier stänger du av under Inställningar → Notiser.",
            category="system", tag="push_test", conn=conn, user_name=info["user"], dedupe=False)
    return {"ok": result["sent"] > 0, **result}


@app.get("/api/widget/summary")
async def widget_summary_endpoint(request: Request):
    role, _user = _session(request)
    if widget_summary is None:
        raise HTTPException(503, "Mobil-API:t är inte tillgängligt i den här versionen")
    cars_extra = []
    try:
        st, ov = states(), overrides()
        for key, c in CARS.items():
            status = (val(st, c["status"]) or "unknown").lower()
            p = num(st, c["power"]) or 0.0
            cars_extra.append({
                "key": key, "name": c["name"], "soc": num(st, c["soc"]),
                "charging": status == "charging" or (p / 1000.0 if p > 100 else p) > 0.3,
                "plugged": status not in ("disconnected", "offline", "unknown"),
                "power_kw": round(p / 1000.0 if p > 100 else p, 1),
                "mode": "hold" if ov.get(f"{key}_hold") == "on" else ("manual" if intval(ov.get(f"{key}_force_amps")) > 0 else "auto"),
            })
    except Exception:
        cars_extra = []
    with ENGINE.connect() as conn:
        return widget_summary.load_widget_summary(
            conn, house_config_path=HOUSE_CONFIG_PATH, role=role, cars_extra=cars_extra)


@app.get("/api/onboarding-reminder")
async def onboarding_reminder_get(request: Request):
    _require_owner(request)
    try:
        import onboarding_reminder
        cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
        return {"ok": True, **onboarding_reminder.status(cfg)}
    except Exception:
        return {"ok": False, "due": False}


# Godkänn/spara i appen (Emil 2026-12-24 punkt 6): samma godkänn-kort
# som Översikt, proxat till webdashboarden som äger sparflödet
# (house_config-byggaren bor där). Förut sa appen "Tryck Sök i mitt
# hem" utan att knappen fanns — en återvändsgränd. Server-till-server
# med egen signerad ägarkaka, exakt som webdashboarden proxar hit.
def _wd_cookie() -> str:
    _sync_password()
    exp = int(time.time()) + 60
    payload = f"{exp}.owner.owner"
    key = session_key(PASSWORD, "webdash")
    return f"{payload}.{hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()}"


def _wd_proxy(method: str, path: str, body: dict | None = None):
    bases = [os.environ.get("EW_WD_URL", "").rstrip("/"),
             "http://webdashboard:8503", "http://127.0.0.1:8503"]
    last_error = None
    for base in [b for b in bases if b]:
        try:
            r = requests.request(method, f"{base}{path}",
                                 cookies={"ew_web": _wd_cookie()},
                                 json=body, timeout=90)
        except requests.RequestException as e:
            last_error = e
            continue
        try:
            data = r.json()
        except ValueError:
            data = {"ok": False, "error": "Webdashboarden svarade oväntat."}
        return JSONResponse(data, status_code=r.status_code)
    return JSONResponse(
        {"ok": False,
         "error": "Nådde inte webdashboarden, så ingenting sparades. "
                  "Öppna EnergyWizard i webbläsaren och godkänn där."},
        status_code=502)


@app.get("/api/approve-card")
async def approve_card_get(request: Request):
    """Godkänn-planen ur senaste sökningen, eller ok:false om ingen
    sökning körts än (då kör appen auto-skanningen via approve-scan)."""
    _require_owner(request)
    return _wd_proxy("GET", "/api/home-search/last")


@app.post("/api/approve-scan")
async def approve_scan_post(request: Request):
    """Auto-skanning (bara Home Assistant, läsande) från appen."""
    _require_owner(request)
    return _wd_proxy("POST", "/api/home-search", {"ha_only": True})


@app.post("/api/approve-all")
async def approve_all_post(request: Request):
    """Ett tryck sparar allt och startar aktiv styrning som standard
    (Emil 2026-12-27), eller i skuggläge om ägaren valde det —
    samma endpoint och bevis som Översikt. Raderna byggs ur senaste
    sökningen på servern, så appen aldrig skickar egna enhetsdata."""
    _require_owner(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    mode = (body or {}).get("mode")
    if mode not in ("active", "shadow"):
        mode = None
    last = _wd_proxy("GET", "/api/home-search/last")
    try:
        data = json.loads(last.body)
    except Exception:
        data = {}
    plan = (data.get("approval") or {}) if isinstance(data, dict) else {}
    rows = [{"id": r.get("id"), "owner": r.get("owner"),
             "sources": r.get("sources"), "kind": r.get("kind"),
             "name": r.get("name")}
            for r in plan.get("recommended") or []
            if not r.get("already_saved")]
    if not rows:
        return JSONResponse(
            {"ok": False,
             "error": "Inga rekommenderade enheter att godkänna. "
                      "Sök igen eller välj själv i webdashboarden."},
            status_code=409)
    return _wd_proxy("POST", "/api/home-search/approve-all",
                     {"devices": rows, "mode": mode})


@app.post("/api/approve-owner")
async def approve_owner_post(request: Request):
    """Spara ändå i skuggläge för EN osäker enhet, direkt i appen.
    Förut pekade appen osäker-enda-hus till webdashboarden — ingen
    knapp här = fastnat osparat. Raden byggs ur senaste sökningen
    på servern (bara id från appen), samma sparflöde/bevis som WD."""
    _require_owner(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    device_id = str((body or {}).get("device_id") or "")[:32]
    last = _wd_proxy("GET", "/api/home-search/last")
    try:
        data = json.loads(last.body)
    except Exception:
        data = {}
    plan = (data.get("approval") or {}) if isinstance(data, dict) else {}
    row = next((r for key in ("uncertain", "recommended")
                for r in plan.get(key) or []
                if r.get("id") == device_id and not r.get("already_saved")),
               None)
    if row is None:
        return JSONResponse(
            {"ok": False,
             "error": "Enheten finns inte i senaste sökningen. "
                      "Sök igen och godkänn på nytt."},
            status_code=409)
    return _wd_proxy("POST", "/api/home-search/owner", {
        "device_id": row.get("id"), "owner": row.get("owner"),
        "sources": row.get("sources"), "kind": row.get("kind"),
        "name": row.get("name")})


@app.post("/api/pump-search")
async def pump_search_post(request: Request):
    """Sök Husdata på nätverket från appen (pumpadress-kortet):
    proxat till webdashboardens befintliga Modbus-sökning, bara
    ägaren. Läsande probe, sparar inget i sig."""
    _require_owner(request)
    return _wd_proxy("POST", "/api/discover-modbus", {})


@app.post("/api/pump-address")
async def pump_address_post(request: Request):
    """Spara Husdata-boxens adress från appen: proxat till
    webdashboarden som validerar och skriver house_config."""
    _require_owner(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    ip = str((body or {}).get("ip") or "")[:64]
    return _wd_proxy("POST", "/api/house-config/husdata", {"ip": ip})


@app.post("/api/approve-undo")
async def approve_undo_post(request: Request):
    _require_owner(request)
    return _wd_proxy("POST", "/api/home-search/restore", {})


@app.post("/api/planner/opt-out")
async def planner_opt_out_post(request: Request):
    """Stäng av molnplaneringen från appen: proxat till webdashboarden
    som äger inställningen, bara ägaren (Emil 2026-12-26)."""
    _require_owner(request)
    return _wd_proxy("POST", "/api/planner/opt-out", {})


@app.post("/api/planner/opt-in")
async def planner_opt_in_post(request: Request):
    """Slå på molnplaneringen igen från appen, samma proxy och
    ägarkrav som avstängningen."""
    _require_owner(request)
    return _wd_proxy("POST", "/api/planner/opt-in", {})

@app.post("/api/planner/next-step-dismiss")
async def planner_next_step_dismiss_post(request: Request):
    _require_owner(request)
    return _wd_proxy("POST", "/api/planner/next-step-dismiss", {})


@app.post("/api/onboarding-reminder/dismiss")
async def onboarding_reminder_dismiss(request: Request):
    _require_owner(request)
    import onboarding_reminder
    onboarding_reminder.dismiss()
    return {"ok": True}


@app.post("/api/onboarding-reminder/reply")
async def onboarding_reminder_reply(request: Request):
    _require_owner(request)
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
        cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
    except Exception:
        cfg = {}
    try:
        st = onboarding_reminder.status(cfg)
        ref = telemetry.send_support_bundle(
            "", cfg, message=message,
            context=f"onboarding-reminder reason={st.get('reason') or '-'} "
                    f"missing={','.join(st.get('missing') or []) or '-'}",
            source="ewapp")
    except Exception:
        return JSONResponse({"error": "Kunde inte skicka svaret"}, status_code=502)
    onboarding_reminder.mark_sent()
    return {"ok": True, "ref": ref}


@app.get("/api/tokens")
async def list_device_tokens(request: Request, include_revoked: bool = False):
    _require_owner(request)
    with ENGINE.begin() as conn:
        return {"ok": True, "tokens": device_tokens.list_tokens(conn, include_revoked=bool(include_revoked))}


@app.post("/api/tokens")
async def create_device_token(request: Request):
    user = _require_owner(request)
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
    logact(request, f"Enhetstoken skapad: {result['meta']['name']} ({result['meta']['role']})")
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@app.delete("/api/tokens/{token_id}")
async def delete_device_token(token_id: str, request: Request):
    user = _require_owner(request)
    with ENGINE.begin() as conn:
        revoked = device_tokens.revoke_token(conn, token_id, revoked_by=user)
    if not revoked:
        raise HTTPException(404, "Token hittades inte eller är redan återkallad")
    logact(request, "Enhetstoken återkallad")
    return {"ok": True}


# -- AI-assistent med scope (MCP + OAuth, Emil 2026-12-31) ------------------------------------
# Kundens egen AI (ChatGPT/Claude/Cursor) ansluter till /mcp efter ägarens
# samtycke på /oauth/authorize. Kärnan (scope, gränser, audit, förslag) ligger
# i smartbox/ai_assistant.py; här bara HTTP + husets datakällor. Ingen
# godtycklig API-läsning, inga befintliga tokens ut, ingen SSH.
def _ai_enabled() -> bool:
    """AI-kopplingen är av som standard och slås på per hus med
    EW_AI_ASSISTANT=1 (Emils hus först, Emil 2026-12-31). Utan flaggan
    svarar alla AI-vägar 503 och kortet döljs i app/webb."""
    return os.environ.get("EW_AI_ASSISTANT", "").strip().lower() in ("1", "true", "yes", "on")


try:
    import ai_assistant
except ImportError:                   # äldre smartbox/ på värden: AI-assistenten är av
    ai_assistant = None
if not _ai_enabled():
    ai_assistant = None


def _ai_base(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
    if host.split(":")[0] in ("ewapp", "webdashboard", "smartbox", "localhost", "127.0.0.1"):
        # Intern containeradress når aldrig kundens AI (film 2027-01-01).
        # Utan publik värd: säg det ärligt i stället för en död adress.
        return os.environ.get("EW_PUBLIC_BASE_URL", "").rstrip("/")
    return f"{proto}://{host}{prefix}"


def _ai_providers():
    def live():
        import read_services
        with ENGINE.connect() as c:
            res = read_services.compute_flow(c, house_config_path=HOUSE_CONFIG_PATH,
                                             include_battery_plan=True)
        if isinstance(res, dict):
            raise ValueError("No live data yet in this house.")
        out, _row = res
        st = state(_FakeReq())
        return {"flow": out, "cars": st.get("cars") or [], "price": st.get("price") or {},
                "solar_w": st.get("solar_w"), "health": st.get("health") or [],
                "ts": st.get("ts")}

    def health():
        import shadow
        st = state(_FakeReq())
        return {"ok": st.get("ok"), "problems": st.get("health") or [],
                "shadow_mode": shadow.active(),
                "steering": "shadow (plans only, sends nothing)" if shadow.active() else "active"}

    def diagnostics(hours):
        import ew_journal
        with ENGINE.connect() as c:
            rows = ew_journal.read(c, since_h=hours, lvl="fel", limit=100)
            warns = ew_journal.read(c, since_h=hours, lvl="varning", limit=100)
        return {"version": os.environ.get("APP_VERSION", "dev"),
                "errors": rows, "warnings": warns, "hours": hours}

    def control_car(car, action):
        import shadow
        if action not in ("start", "stop", "auto"):
            raise ValueError("action must be start, stop or auto")
        if car not in CARS:
            raise ValueError("Unknown car. Known cars: " + ", ".join(sorted(CARS)) or "none")
        if shadow.active():
            raise ValueError("Shadow mode is on: EnergyWizard plans but sends nothing to "
                             "equipment, so AI control is rejected. The owner can turn on "
                             "active steering in the app.")
        try:
            out = car_command(car, action, {})
        except HTTPException as e:
            raise ValueError(str(e.detail))
        if not out or not out.get("ok"):
            raise ValueError((out or {}).get("msg") or "The charger did not answer. Nothing was changed.")
        return {"ok": True, "car": car, "action": action, "msg": out.get("msg")}

    return {"live": live, "plan": plan_api, "history": energyhistory,
            "health": health, "diagnostics": diagnostics, "control_car": control_car}


class _FakeReq:
    """state() vill ha en request för rollen; AI-vägen visar aldrig kronor/roll."""
    cookies = {}
    headers = {}


def _ai_apply_change(kind, params):
    """Ägarens bekräftelse i appen verkställer förslaget — samma regler som
    appens egna knappar (verifieringsgrind för skarp styrning, komfortband)."""
    if kind == "shadow_mode":
        active = params["active"] is True
        if not active:
            import verification
            if os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"):
                raise ValueError(verification.LEAVE_SHADOW_ERROR["sv"])
            err = verification.gate_error("sv", HOUSE_CONFIG_PATH)
            if err:
                raise ValueError(err)
        if ew_settings is None:
            raise ValueError("Inställningarna är inte tillgängliga i den här versionen")
        was = bool(ew_settings.get("shadow_mode", False))
        ew_settings.update(shadow_mode=True if active else None,
                           shadow_choice={"mode": "shadow" if active else "active",
                                          "via": "ai_proposal_confirmed",
                                          "at": int(time.time()), "explicit": True})
        if active and not was:
            import shadow_report
            shadow_report.start_period()
        if not active:
            try:
                import planner_auto
                planner_auto.ensure_on_sharp()
            except Exception:
                pass
        return "Skuggläge på" if active else "Skarp styrning på"
    if kind == "temperatures":
        cfg = get_settings_row()
        merged = {k: params.get(k, cfg.get(k)) for k in
                  ("temp_cheap", "temp_expensive", "indoor_min", "indoor_max")}
        cheap = float(merged["temp_cheap"] if merged["temp_cheap"] is not None else 22.0)
        exp = float(merged["temp_expensive"] if merged["temp_expensive"] is not None else 20.0)
        lo = float(merged["indoor_min"] if merged["indoor_min"] is not None else 19.0)
        hi = float(merged["indoor_max"]) if merged["indoor_max"] is not None else _effective_indoor_max(cfg)
        if exp >= cheap:
            raise ValueError("Dyrt-temperaturen måste vara lägre än billigt-temperaturen")
        if lo >= hi or hi < cheap + 1.0:
            raise ValueError("Komfortbandet går inte ihop: lägst under högst, och högst minst billigt + 1 °C")
        with ENGINE.begin() as c:
            for k, v in params.items():
                c.execute(SETTING_UPDATES[k], {"v": float(v)})
        return "Temperaturer uppdaterade: " + ", ".join(f"{k}={v:g} °C" for k, v in params.items())
    raise ValueError("Okänd ändring")


@app.get("/.well-known/oauth-authorization-server")
def ai_oauth_metadata(request: Request):
    base = _ai_base(request)
    return {"issuer": base, "authorization_endpoint": base + "/oauth/authorize",
            "token_endpoint": base + "/oauth/token",
            "registration_endpoint": base + "/oauth/register",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "authorization_response_iss_parameter_supported": True,
            "client_id_metadata_document_supported": True,
            "token_endpoint_auth_methods_supported": ["none", "client_secret_basic", "client_secret_post"],
            "scopes_supported": list(ai_assistant.ALL_SCOPES) if ai_assistant else []}


@app.get("/.well-known/oauth-protected-resource")
@app.get("/.well-known/oauth-protected-resource/mcp")
def ai_resource_metadata(request: Request):
    base = _ai_base(request)
    return {"resource": base + "/mcp", "authorization_servers": [base],
            "scopes_supported": list(ai_assistant.ALL_SCOPES) if ai_assistant else [],
            "bearer_methods_supported": ["header"]}


@app.post("/oauth/register")
async def ai_register(request: Request):
    if ai_assistant is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        with ENGINE.begin() as conn:
            return JSONResponse(ai_assistant.register_client(conn, body or {}), status_code=201)
    except ValueError as e:
        return JSONResponse({"error": "invalid_client_metadata", "error_description": str(e)},
                            status_code=400)


@app.get("/oauth/authorize")
def ai_authorize(request: Request):
    if ai_assistant is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    if _ai_cookie_owner(request) is None:
        return Response("<!doctype html><meta charset=utf-8><title>EnergyWizard</title>"
                        "<p>Logga in som ägare i EnergyWizard-appen först och öppna sedan "
                        "länken från din AI igen.</p>", media_type="text/html", status_code=401)
    try:
        with ENGINE.begin() as conn:
            rid = ai_assistant.create_auth_request(conn, dict(request.query_params))
            req = ai_assistant.get_auth_request(conn, rid)
    except ValueError as e:
        return Response(f"<!doctype html><meta charset=utf-8><p>{_esc(str(e))}</p>",
                        media_type="text/html", status_code=400)
    import i18n_py
    lang = i18n_py.language()
    tr = lambda s: _esc(i18n_py.tr(s, lang))  # noqa: E731
    asked = req["scopes"].split()
    name = _esc(req["client_name"])
    html = f"""<!doctype html><html lang="{_esc(lang)}"><head><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{tr("AI-assistent")}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:560px;margin:24px auto;padding:0 16px;line-height:1.5}}
label{{display:block;margin:12px 0}}button{{min-height:48px;padding:0 20px;font-size:1rem;border-radius:12px}}
.note{{opacity:.75}}</style></head><body>
<h1>{tr("AI-assistent")}</h1>
<p><b>{name}</b> {tr("vill ansluta till ditt EnergyWizard-hus.")}</p>
<p class="note">{tr("Standard är bara läsning: live, plan, historik och hälsa. Diagnostik och styrning är separata tillstånd som du aktivt kryssar i. Bestående ändringar bekräftar du alltid själv i appen. Du kan återkalla åtkomsten när som helst i appen eller på webben.")}</p>
<form method="post" action="authorize">
<input type="hidden" name="rid" value="{_esc(rid)}">
<input type="hidden" name="nonce" value="{_esc(req['nonce'])}">
<label><input type="checkbox" checked disabled> {tr("Läsa live, plan, historik och hälsa")}</label>
<label><input type="checkbox" name="scope_diagnostics" {"checked" if ai_assistant.SCOPE_DIAGNOSTICS in asked else ""}> {tr("Läsa diagnostik (fel och varningar ur loggen, sanerade)")}</label>
<label><input type="checkbox" name="scope_control" {"checked" if ai_assistant.SCOPE_CONTROL in asked else ""}> {tr("Styra tillfälligt (bil start/stopp/auto) och föreslå bestående ändringar som du bekräftar i appen")}</label>
<label>{tr("Gäller i")} <select name="days">
<option value="7">7 {tr("dygn")}</option><option value="30" selected>30 {tr("dygn")}</option>
<option value="90">90 {tr("dygn")}</option><option value="365">365 {tr("dygn")}</option></select>
<span class="note">{tr("Styrning gäller högst 90 dygn.")}</span></label>
<label>{tr("Högst styråtgärder per dygn")} <input type="number" name="max_control" value="10" min="1" max="50"></label>
<p><button name="decision" value="approve">{tr("Godkänn")}</button>
<button name="decision" value="deny">{tr("Avvisa")}</button></p>
</form></body></html>"""
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-store"})


def _ai_form(body: bytes) -> dict:
    """application/x-www-form-urlencoded utan python-multipart (finns inte i bilden)."""
    from urllib.parse import parse_qs
    return {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}


def _ai_cookie_owner(request: Request):
    """Ägare via sessionskakan bara — en enhetstoken (Bearer) får aldrig
    godkänna AI-åtkomst eller hantera den."""
    v = request.cookies.get("ew", "")
    try:
        exp, role, user, sig = v.split(".", 3)
        if int(exp) > time.time() and role == "owner" and _ct_eq(
                sig, hmac.new(SECRET, f"{exp}.{role}.{user}".encode(), hashlib.sha256).hexdigest()):
            return user
    except Exception:
        pass
    return None


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


@app.post("/oauth/authorize")
async def ai_authorize_post(request: Request):
    if ai_assistant is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    user = _ai_cookie_owner(request)
    if user is None:
        raise HTTPException(401, "Logga in som ägare först")
    form = _ai_form(await request.body())
    try:
        with ENGINE.begin() as conn:
            if form.get("decision") == "approve":
                scopes = [ai_assistant.SCOPE_READ]
                if form.get("scope_diagnostics"):
                    scopes.append(ai_assistant.SCOPE_DIAGNOSTICS)
                if form.get("scope_control"):
                    scopes.append(ai_assistant.SCOPE_CONTROL)
                url = ai_assistant.approve_auth_request(
                    conn, form.get("rid"), form.get("nonce"), scopes=scopes,
                    days=int(form.get("days") or 30),
                    max_control_per_day=int(form.get("max_control") or 10),
                    approved_by=user, issuer=_ai_base(request))
            else:
                url = ai_assistant.deny_auth_request(conn, form.get("rid"), form.get("nonce"), issuer=_ai_base(request))
    except ValueError as e:
        return Response(f"<!doctype html><meta charset=utf-8><p>{_esc(str(e))}</p>",
                        media_type="text/html", status_code=400)
    logact(request, "AI-assistent: samtycke " + ("godkänt" if form.get("decision") == "approve" else "avvisat"))
    return Response(status_code=302, headers={"Location": url, "Cache-Control": "no-store"})


@app.post("/oauth/token")
async def ai_token(request: Request):
    if ai_assistant is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    form = _ai_form(await request.body())
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        import base64 as _b64
        from urllib.parse import unquote_plus as _uq
        try:
            cid, _, sec = _b64.b64decode(auth[6:]).decode().partition(":")
            form.setdefault("client_id", _uq(cid))
            form["client_secret"] = _uq(sec)
        except Exception:
            pass
    try:
        with ENGINE.begin() as conn:
            if form.get("grant_type") == "authorization_code":
                out = ai_assistant.exchange_code(conn, form)
            elif form.get("grant_type") == "refresh_token":
                out = ai_assistant.refresh_tokens(conn, form)
            else:
                raise ValueError("unsupported_grant_type")
    except ValueError as e:
        return JSONResponse({"error": "invalid_grant", "error_description": str(e)}, status_code=400)
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


@app.post("/mcp")
async def ai_mcp(request: Request):
    if ai_assistant is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    auth = request.headers.get("authorization", "")
    bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    with ENGINE.begin() as conn:
        grant = ai_assistant.authenticate(conn, bearer)
    if grant is None:
        base = _ai_base(request)
        return JSONResponse(
            {"error": "invalid_token",
             "error_description": "No valid AI access. The owner must approve this AI in EnergyWizard."},
            status_code=401,
            headers={"WWW-Authenticate":
                     f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource"'})
    try:
        msg = await request.json()
    except Exception:
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
    providers = _ai_providers()
    with ENGINE.begin() as conn:
        if isinstance(msg, list):
            out = [r for r in (ai_assistant.mcp_handle(conn, grant, m, providers) for m in msg)
                   if r is not None]
            return JSONResponse(out, headers={"Cache-Control": "no-store"})
        out = ai_assistant.mcp_handle(conn, grant, msg, providers)
    if out is None:
        return Response(status_code=202)
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


@app.get("/mcp")
def ai_mcp_get():
    return JSONResponse({"error": "method_not_allowed",
                         "error_description": "Use POST (Streamable HTTP, stateless)."},
                        status_code=405)


def _ai_owner(request: Request) -> str:
    user = _ai_cookie_owner(request)
    if user is None:
        raise HTTPException(403, "Det här kan bara administratören ändra")
    if ai_assistant is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    return user


@app.get("/api/driver-catalog")
def driver_catalog_api(request: Request):
    # Katalogen genereras vid anrop ur registren (brand_control +
    # FTW-drivrutiner + simulatorbevis) — samma data som sajtens
    # genererade JSON, aldrig en handskriven lista som ruttnar.
    # Publik information om stöd, så även gäst får se den före
    # installation; inloggning krävs som för resten av appen.
    import driver_catalog
    return driver_catalog.build_catalog()


@app.get("/api/ai")
def ai_overview(request: Request):
    _ai_owner(request)
    with ENGINE.begin() as conn:
        base = _ai_base(request)
        return {"ok": True, "mcp_url": (base + "/mcp") if base else "",
                "grants": ai_assistant.list_grants(conn),
                "pending": ai_assistant.list_pending(conn),
                "audit": ai_assistant.list_audit(conn)}


@app.post("/api/ai/revoke")
async def ai_revoke(request: Request):
    user = _ai_owner(request)
    body = await request.json()
    with ENGINE.begin() as conn:
        ok = ai_assistant.revoke_grant(conn, str(body.get("id") or ""), user)
    if not ok:
        raise HTTPException(404, "Åtkomsten hittades inte eller är redan återkallad")
    logact(request, "AI-assistent: åtkomst återkallad")
    return {"ok": True}


@app.post("/api/ai/decide")
async def ai_decide(request: Request):
    user = _ai_owner(request)
    body = await request.json()
    try:
        with ENGINE.begin() as conn:
            out = ai_assistant.decide_proposal(
                conn, str(body.get("id") or ""), approve=body.get("approve") is True,
                decided_by=user, apply_fn=_ai_apply_change)
    except ValueError as e:
        raise HTTPException(409, str(e))
    logact(request, "AI-förslag " + ("bekräftat" if body.get("approve") else "avvisat"))
    return out


# -- Gemensam MCP-gateway: husets sida (2027-01-01) -----------------------------------
# Samma AI-kort i ewapp och WD (smartbox/static/ai_gateway.js). Ägaren slår på
# gatewayn, hämtar parningskod och hanterar grants här; huset begär koden från
# planeraren med sin tenant-nyckel (nyckeln lämnar aldrig huset). Snapshot upp
# och kommandokö ned går via decide (planner_bridge + ai_gateway_house);
# verkställande sker här via samma car_command/förslagsväg som appen.
try:
    import ai_gateway_house as _gw
except ImportError:                   # äldre smartbox/: gatewayn är av, ärligt
    _gw = None

_gw_thread_started = False


def _gw_settings_get(key):
    return ew_settings.get(key) if ew_settings is not None else None


def _gw_owner(request: Request):
    user = _ai_cookie_owner(request)
    if user is None:
        raise HTTPException(403, "Det här kan bara administratören ändra")
    if _gw is None:
        raise HTTPException(503, "AI-assistenten är inte tillgänglig i den här versionen")
    return user


def _gw_loop():
    """Snapshot var 60:e s (bara påslagen) + bilkommandon var 5:e s.
    Fel loggas kort och fäller aldrig appen; inget verkställs i skuggläge."""
    import shadow as _shadow_mod
    n = 0
    while True:
        try:
            if _gw.gateway_enabled(_gw_settings_get):
                if n % 12 == 0:
                    snap = _gw.build_snapshot(_ai_providers(), _shadow_mod.active(),
                                              os.environ.get("APP_VERSION", "dev"))
                    with ENGINE.begin() as conn:
                        _gw.save_snapshot(conn, snap)
                with ENGINE.begin() as conn:
                    _gw.process_inbox(conn, _ai_providers()["control_car"],
                                      _shadow_mod.active)
        except Exception as e:
            print(f"AI-gateway: {type(e).__name__}: {str(e)[:120]}", flush=True)
        n += 1
        time.sleep(5)


def _gw_start():
    global _gw_thread_started
    if _gw is None or _gw_thread_started or os.environ.get("EW_NO_WATCH") == "1":
        return
    _gw_thread_started = True
    import threading
    threading.Thread(target=_gw_loop, daemon=True, name="ew-ai-gateway").start()


def _gw_autostart():
    """Vid uppstart: är gatewayn påslagen ska snapshot-loopen igång direkt,
    utan att ägaren först öppnar AI-kortet — annars förnyas snapshoten
    aldrig efter en omstart och AI:n läser gammalt/ingenting."""
    try:
        if _gw is not None and _gw.gateway_enabled(_gw_settings_get):
            _gw_start()
    except Exception as e:
        print(f"AI-gateway autostart: {type(e).__name__}: {str(e)[:120]}", flush=True)


@app.get("/api/ai/gateway")
def ai_gateway_overview(request: Request):
    _gw_owner(request)
    _gw_start()
    enabled = _gw.gateway_enabled(_gw_settings_get)
    out = {"ok": True, "enabled": enabled, "mcp_url": _gw.mcp_url(_gw_settings_get),
           "cloud_planner": bool(_gw.planner_token(_gw_settings_get)),
           "grants": [], "grants_error": None, "pending": [], "snapshot_ts": None}
    with ENGINE.begin() as conn:
        _gw.ensure_tables(conn)
        out["pending"] = _gw.pending_proposals(conn)
        _snap, out["snapshot_ts"] = _gw.read_snapshot(conn, max_age_s=10 ** 9)
    if out["cloud_planner"]:
        try:
            out["grants"] = _gw.list_grants(_gw_settings_get)
        except _gw.GatewayError as e:
            out["grants_error"] = str(e)     # ärligt fel i kortet, ingen tom lista som sanning
    return out


@app.post("/api/ai/gateway/enable")
async def ai_gateway_enable(request: Request):
    _gw_owner(request)
    body = await request.json()
    if ew_settings is None:
        raise HTTPException(503, "Inställningarna är inte tillgängliga i den här versionen")
    ew_settings.update(**{_gw.ENABLED_SETTING: True if body.get("enabled") is True else None})
    _gw_start()
    logact(request, "AI-gateway: " + ("påslagen" if body.get("enabled") else "avslagen"))
    return {"ok": True, "enabled": body.get("enabled") is True}


@app.post("/api/ai/gateway/pairing")
async def ai_gateway_pairing(request: Request):
    _gw_owner(request)
    if not _gw.gateway_enabled(_gw_settings_get):
        raise HTTPException(409, "Slå på AI-anslutningen först")
    try:
        out = _gw.request_pairing_code(_gw_settings_get)
    except _gw.GatewayError as e:
        raise HTTPException(e.status, str(e))
    logact(request, "AI-gateway: parningskod begärd")
    return {"ok": True, "pairing_code": out.get("pairing_code"),
            "expires_in": out.get("expires_in"), "mcp_url": _gw.mcp_url(_gw_settings_get)}


@app.post("/api/ai/gateway/revoke")
async def ai_gateway_revoke(request: Request):
    _gw_owner(request)
    body = await request.json()
    try:
        _gw.revoke_grant(_gw_settings_get, str(body.get("id") or ""))
    except _gw.GatewayError as e:
        raise HTTPException(e.status, str(e))
    logact(request, "AI-gateway: åtkomst återkallad")
    return {"ok": True}


@app.post("/api/ai/gateway/decide")
async def ai_gateway_decide(request: Request):
    _gw_owner(request)
    body = await request.json()
    try:
        with ENGINE.begin() as conn:
            out = _gw.decide_proposal(conn, str(body.get("id") or ""),
                                      approve=body.get("approve") is True,
                                      apply_fn=_ai_apply_change)
    except ValueError as e:
        raise HTTPException(409, str(e))
    logact(request, "AI-förslag (gateway) " + ("bekräftat" if body.get("approve") else "avvisat"))
    return out

# -- data --------------------------------------------------------------------------------------------------------------
def states() -> dict:
    if not H._BASE:
        H.reconfigure()   # startguiden kan ha sparat anslutningen sedan start
        if not H._BASE:
            raise ConnectionError("Home Assistant är inte kopplat (adress saknas eller är ogiltig)")
    if time.time() - _cache["t"] < 3:
        return _cache["states"]
    last = None
    for attempt in range(2):                           # Home Assistant tappar ibland en TLS-handskakning: försök en gång till
        try:
            r = requests.get(f"{H._BASE}/states", headers=H._HEADERS, timeout=8, verify=False)
            r.raise_for_status()
            _cache.update(t=time.time(), states={s["entity_id"]: s for s in r.json()})
            return _cache["states"]
        except Exception as e:
            last = e
            time.sleep(0.4)
    if _cache["states"] and time.time() - _cache["t"] < 180:
        return _cache["states"]                        # hellre lite gamla värden än ett fel i appen
    raise last


def _usable(s) -> bool:
    return s is not None and s.get("state") not in (None, "unavailable", "unknown", "")


def resolve_entity(st: dict, e: str):
    """Entitets-id som faktiskt finns i HA. HA döper om en återskapad entitet
    till <id>_2 (sedan _3 ...) när det gamla id:t redan är upptaget — då visade
    Hem bara streck för effekt fast värdet fanns under _2-namnet (Emil
    2026-12-17). Exakt id med användbart värde vinner alltid; suffixvarianten
    används bara när exakt id saknas eller är unavailable/unknown. Saknas
    båda returneras None, så anroparen kan visa ett ärligt fel."""
    if not e:
        return None
    if _usable(st.get(e)):
        return e
    for n in range(2, 21):
        cand = f"{e}_{n}"
        if _usable(st.get(cand)):
            return cand
    if e in st:
        return e
    for n in range(2, 21):
        cand = f"{e}_{n}"
        if cand in st:
            return cand
    return None


def val(st: dict, e: str):
    resolved = resolve_entity(st, e)
    s = st.get(resolved) if resolved else None
    return None if not _usable(s) else s["state"]


def num(st: dict, e: str):
    v = val(st, e)
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def attr_str(st: dict, e, a):
    resolved = resolve_entity(st, e) if e else None
    v = ((st.get(resolved) or {}).get("attributes") or {}).get(a) if resolved else None
    return v if isinstance(v, str) else None


def climate_mode(st: dict, c: dict, is_driving: bool):
    """Bilklimatets riktning ärligt: "heat" | "cool" | "climate" | None.

    Allt utom off kallades förut värme, så en bil som kyler kupén en varm
    dag visades som "Värmen är på" (larsfrisk-idé 2026-12-29). Riktningen
    tas från bilens eget hvac_action/state. heat_cool/auto säger inget om
    riktningen - då avgör bara en tydlig marginal mot måltemperaturen
    (>= 2 grader), annars neutralt "climate" i stället för en gissning."""
    if is_driving or not c.get("climate"):
        return None
    state = (val(st, c["climate"]) or "").lower()
    if state in ("", "off", "unavailable", "unknown"):
        return None
    action = (attr_str(st, c["climate"], "hvac_action") or "").lower()
    if action in ("heating", "preheating", "defrosting"):
        return "heat"
    if action == "cooling":
        return "cool"
    if state in ("heat", "cool"):
        return state
    inside, target = cabin_c(st, c.get("inside"), c["climate"]), attr_num(st, c["climate"], "temperature")
    if inside is not None and target is not None:
        if inside - target >= 2:
            return "cool"
        if target - inside >= 2:
            return "heat"
    return "climate"


CLIMATE_PENDING_MAX_S = 12 * 60   # samma gräns som car_climate_watch ger upp efter


def climate_pending(ov: dict, key: str, cmode, is_driving: bool, now_s=None):
    """Vänteläge efter värmeknappen: "on" (bilen väcks) | "off" (stänger av) | None.

    Läses ur samma överstyrning som smartbox/car_climate_watch följer upp,
    plus tidsstämpeln appen sätter vid trycket. Utan färsk stämpel (gammal
    överstyrning, schemavärme) visas inget vänteläge, och efter 12 minuter
    försvinner det alltid - statusen får aldrig fastna i "väcks" om bilen
    inte svarar. Bevisat på/av (cmode) vinner alltid över vänteläget."""
    if is_driving:
        return None
    want = ov.get(f"{key}_climate")
    if want in (None, "", "off"):
        return None
    at = intval(ov.get(f"{key}_climate_at"))
    now_s = time.time() if now_s is None else now_s
    if not at or not 0 <= now_s - at <= CLIMATE_PENDING_MAX_S:
        return None
    if want == "off_pending":
        return "off" if cmode is not None else None
    try:
        float(want)
    except (TypeError, ValueError):
        return None
    return "on" if cmode is None else None


def cabin_c(st: dict, inside_entity, climate_entity):
    """Kupétemperaturen under Bil (#610). Egen givare går före. Annars climate-entitetens
    current_temperature, så temperaturen syns även när kupévärmen är av. Saknas båda: None."""
    v = num(st, inside_entity)
    if v is not None:
        return v
    return attr_num(st, climate_entity, "current_temperature")


def overrides() -> dict:
    try:
        with ENGINE.connect() as c:
            return {r[0]: r[1] for r in c.execute(text("SELECT device, mode FROM overrides"))}
    except Exception:
        return {}


def _guest_of(ov: dict, key: str):
    """Gästbil på bilens laddbox (smartbox/guest_charge.py): {kwh, until} eller None."""
    try:
        d = json.loads(ov.get(f"guest_{key}") or "null")
        return {"kwh": d.get("kwh"), "until": d.get("until")} if isinstance(d, dict) and d.get("kwh") else None
    except ValueError:
        return None


@app.post("/api/car/{car}/guest")
async def car_guest(car: str, request: Request):
    """Gästbil på den här bilens laddbox: {"kwh": 20, "until": "07:00" | null} eller {"off": true} (#131)."""
    if car not in CARS:
        raise HTTPException(400, "Okänd bil")
    b = await request.json()
    if b.get("off"):
        set_override(f"guest_{car}", "off")
        logact(request, f"Gästbil på {CARS[car]['name']}s laddbox: avslutad")
        return {"ok": True, "msg": "Gästläget avslutat"}
    kwh = max(1.0, min(100.0, float(intval(b.get("kwh")) or 0) or 0))
    if not b.get("kwh"):
        raise HTTPException(400, "Ange hur många kWh")
    until = None
    if b.get("until"):
        try:
            hh = dt.datetime.strptime(str(b["until"]), "%H:%M").time()
        except ValueError:
            raise HTTPException(400, "Ogiltig tid")
        now = dt.datetime.now(tz())
        u = dt.datetime.combine(now.date(), hh, tzinfo=tz())
        until = (u if u > now else u + dt.timedelta(days=1)).isoformat()
    set_override(f"guest_{car}", json.dumps({"kwh": kwh, "until": until, "set_at": dt.datetime.now(tz()).isoformat()}))
    logact(request, f"Gästbil på {CARS[car]['name']}s laddbox: {kwh:.0f} kWh" + (f" klar {b['until']}" if until else " direkt"))
    return {"ok": True, "msg": f"Gästbil: {kwh:.0f} kWh" + (f", klar {b['until']} (billigaste timmarna)" if until else ", laddar direkt")}


def _next_midnight_ts() -> float:
    """Nästa midnatt (lokal tid) som unix-tid - spabadets tvångsvärme gäller dit (#877)."""
    now = dt.datetime.now(tz())
    return dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time.min, tzinfo=tz()).timestamp()


def set_override(device: str, mode: str) -> None:
    with ENGINE.begin() as c:
        c.execute(text("INSERT INTO overrides (device, mode, updated_at) VALUES (:d, :m, NOW()) ON CONFLICT (device) DO UPDATE SET mode = EXCLUDED.mode, updated_at = NOW()"), {"d": device, "m": mode})


def intval(x) -> int:
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def plan_segments(car: str, soc, cap_kwh: float) -> list:
    """Planerad laddning ur smartboxens plan (ev_plan_slots): sammanhängande block med start, slut, snittkW och batterinivå före/efter (räknad från nuvarande nivå, 90 % verkningsgrad)."""
    now = dt.datetime.now(tz()).replace(tzinfo=None)
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("SELECT t_slot, kw FROM ev_plan_slots WHERE car_id = :c AND t_slot >= :n ORDER BY t_slot"), {"c": car, "n": now - dt.timedelta(minutes=15)}).fetchall()
    except Exception:
        return []
    segs, cur_soc = [], (float(soc) if soc is not None else None)
    for t, kw in rows:
        kw = float(kw)
        gain = (kw * 0.25 * 0.9 / cap_kwh * 100.0) if cap_kwh else 0.0
        if not segs or (t - segs[-1]["_end"]).total_seconds() > 120 * 60:
            segs.append({"_start": t, "_end": t + dt.timedelta(minutes=15), "kws": [kw], "soc0": None if cur_soc is None else round(cur_soc)})
        else:
            segs[-1]["_end"] = t + dt.timedelta(minutes=15); segs[-1]["kws"].append(kw)
        if cur_soc is not None:
            cur_soc = min(100.0, cur_soc + gain)
        segs[-1]["soc1"] = None if cur_soc is None else round(cur_soc)
    out = []
    for g in segs[:2]:
        day = "idag" if g["_start"].date() == now.date() else ("imorgon" if g["_start"].date() == now.date() + dt.timedelta(days=1) else g["_start"].strftime("%a"))
        out.append({"start": g["_start"].strftime("%H:%M"), "end": g["_end"].strftime("%H:%M"), "day": day, "kw": round(sum(g["kws"]) / len(g["kws"]), 1), "soc0": g["soc0"], "soc1": g["soc1"]})
    return out


def plan_blocks_ui(car: str, soc, cap_kwh: float) -> dict:
    """ALLA laddblock i planen (sammanhängande kvartsslots) för appens laddplan: dag, start, slut, kWh, snitt-kW och batterinivå före/efter,
    samt vad bilen beräknas ha kl 06:00 (golvet) - {blocks: [...], kwh, floor: {soc, ok, time}}."""
    now = dt.datetime.now(tz()).replace(tzinfo=None)
    morning = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if morning <= now:
        morning += dt.timedelta(days=1)
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("SELECT t_slot, kw FROM ev_plan_slots WHERE car_id = :c AND t_slot >= :n AND kw > 0 ORDER BY t_slot"), {"c": car, "n": now - dt.timedelta(minutes=15)}).fetchall()
    except Exception:
        return {"blocks": [], "kwh": 0.0, "floor": None}
    cur = float(soc) if soc is not None else None
    blocks, at_morning = [], cur
    for t, kw in rows:
        kw = float(kw)
        gain = (kw * 0.25 * 0.9 / cap_kwh * 100.0) if cap_kwh else 0.0
        if not blocks or (t - blocks[-1]["_end"]).total_seconds() > 60:
            blocks.append({"_start": t, "_end": t, "kws": [], "soc0": None if cur is None else round(cur)})
        blocks[-1]["_end"] = t + dt.timedelta(minutes=15); blocks[-1]["kws"].append(kw)
        if cur is not None:
            cur = min(100.0, cur + gain)
        blocks[-1]["soc1"] = None if cur is None else round(cur)
        if t + dt.timedelta(minutes=15) <= morning:
            at_morning = cur
    out, total = [], 0.0
    for g in blocks:
        kwh = sum(g["kws"]) * 0.25; total += kwh
        day = "idag" if g["_start"].date() == now.date() else ("imorgon" if g["_start"].date() == now.date() + dt.timedelta(days=1) else g["_start"].strftime("%a"))
        out.append({"day": day, "start": g["_start"].strftime("%H:%M"), "end": g["_end"].strftime("%H:%M"), "kwh": round(kwh, 1), "kw": round(sum(g["kws"]) / len(g["kws"]), 1),
                    "soc0": g["soc0"], "soc1": g["soc1"], "before_morning": g["_end"] <= morning})
    summary = None
    if out:
        summary = {"day": out[0]["day"], "start": out[0]["start"], "end": out[-1]["end"], "soc0": out[0]["soc0"], "soc1": out[-1]["soc1"], "kwh": round(total, 1), "n": len(out)}
    floor = None if at_morning is None else {"soc": round(at_morning), "ok": at_morning >= 49.5, "time": "06:00", "day": "idag" if morning.date() == now.date() else "imorgon"}
    return {"blocks": out, "kwh": round(total, 1), "floor": floor, "summary": summary}


def solar_info(ov: dict) -> dict:
    return {"active": ov.get("solar_ev_active") == "on", "amps": intval(ov.get("solar_ev_amps")), "phases": intval(ov.get("solar_ev_phases")), "last_start": ov.get("solar_ev_last_start"), "last_end": ov.get("solar_ev_last_end")}


def age_h(st: dict, e: str):
    """Timmar sedan entiteten senast skrevs av Home Assistant (None om okänd). Teslan sover när den står stilla: då står siffrorna kvar långt efter att de slutat stämma."""
    s = st.get(e)
    try:
        return round((dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(s["last_updated"])).total_seconds() / 3600.0, 1)
    except Exception:
        return None


def _charger_age_h(st: dict, entities):
    """Timmar sedan laddboxen senast rapporterade något (#802). Minsta ålder
    över laddboxens entiteter (status/effekt/online/gräns/switch, #1123):
    en oförändrad statussträng i timmar är normalt och betyder inte gammal
    data (genomlysning 2026-12-16). last_reported är rapporttiden, inte
    ändringstiden - statusen kan stå stilla fast boxen rapporterar."""
    if isinstance(entities, str):
        entities = [entities]
    ages = []
    for e in entities:
        s = st.get(resolve_entity(st, e) or e) or {}
        try:
            stamp = s.get("last_reported") or s["last_updated"]
            ages.append(max(0.0, (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(stamp)).total_seconds()) / 3600.0)
        except Exception:
            pass
    return round(min(ages), 2) if ages else None


def _stop_note(raw):
    """Motorns stoppnotis (#802, ev_stop.py) som dict, eller None. Bara kända fält släpps vidare."""
    try:
        d = json.loads(raw or "")
    except Exception:
        return None
    if not isinstance(d, dict) or not d.get("text"):
        return None
    return {"kind": d.get("kind") if d.get("kind") in ("stop", "waiting") else "waiting",
            "at": d.get("at"), "text": str(d["text"])[:300],
            "diag": str(d["diag"])[:200] if d.get("diag") else None, "stale": bool(d.get("stale"))}


def car_facts(key: str, st: dict) -> list:
    """Validerade nyckeltal för första sidan (bara sådant som har ett giltigt, färskt värde och som är valt i installationen)."""
    c, out = CARS[key], []
    f = c["facts"]
    rng = num(st, f["range"]) if f.get("range") else None
    tp = [x for x in (num(st, e) for e in c["tpms"]) if x is not None]
    tmp = num(st, f["outside_temp"]) if f.get("outside_temp") else None
    dd = num(st, f["daily_distance"]) if f.get("daily_distance") else None
    if rng is not None: out.append(f"Räckvidd {rng:.0f} km")
    if tp: out.append(f"Däck {min(tp) * 0.0689476:.1f} bar".replace(".", ","))     # psi -> bar
    if tmp is not None: out.append(f"Ute {_deg(tmp)}")
    if dd is not None and (age_h(st, f["daily_distance"]) or 0) < 3: out.append(f"Idag {dd:.0f} km")
    return out


_CAR_MEM: dict = {}          # senast kända värden per bil: {key: {"soc": x, "home": bool, "t": datetime}}; sparas också i databasen (överlever omstart)
_CAR_MEM_MAX_H = 48
_car_mem_ready = False


def _car_mem_load() -> None:
    """Läser senast kända batterinivå/plats ur databasen en gång (tabellen skapas vid behov)."""
    global _car_mem_ready
    if _car_mem_ready:
        return
    _car_mem_ready = True
    try:
        with ENGINE.begin() as c:
            c.execute(text("CREATE TABLE IF NOT EXISTS ew_car_memory (car text PRIMARY KEY, soc real, home boolean, updated timestamptz NOT NULL DEFAULT now())"))
            for car, soc, home, t in c.execute(text("SELECT car, soc, home, updated FROM ew_car_memory")).fetchall():
                _CAR_MEM[car] = {"soc": soc, "home": home, "t": t}
    except Exception as e:
        print(f"⚠️ bilminne: {type(e).__name__}", flush=True)


def _car_mem_save(key: str, soc, home) -> None:
    """Sparar live-värdena (högst var 10:e minut, eller direkt vid ändrad plats)."""
    now = dt.datetime.now(dt.timezone.utc)
    m = _CAR_MEM.get(key)
    if m and m.get("soc") == soc and m.get("home") == home and (now - m["t"]).total_seconds() < 600:
        return
    _CAR_MEM[key] = {"soc": soc, "home": home, "t": now}
    try:
        with ENGINE.begin() as c:
            c.execute(text("INSERT INTO ew_car_memory (car, soc, home, updated) VALUES (:c, :s, :h, now()) ON CONFLICT (car) DO UPDATE SET soc = EXCLUDED.soc, home = EXCLUDED.home, updated = now()"), {"c": key, "s": soc, "h": home})
    except Exception as e:
        print(f"⚠️ bilminne (spara): {type(e).__name__}", flush=True)


def car_state(key: str, st: dict, ov: dict) -> dict:
    c = CARS[key]
    status = (val(st, c["status"]) or "unknown").lower()
    plugged = status not in ("disconnected", "offline", "unknown")
    if (val(st, c.get("plugged_in")) or "").lower() == "on":
        plugged = True
    tracker = (val(st, c["tracker"]) or "unknown").lower()
    p = num(st, c["power"]) or 0.0
    power_kw = p / 1000.0 if p > 100 else p
    # Inkopplad i hemmaladdboxen (eller laddande) = hemma, även utan GPS-tracker
    # (Kia Optima på odlan 2026-12-16: appen sa "Inte hemma" under laddning).
    home = tracker == "home" or plugged or power_kw > 0.3
    soc = num(st, c["soc"])
    # En sovande bil eller en HA-omstart ger "unknown": visa då senast kända värden i stället för "–" och "borta" (högst 48 h gamla).
    _car_mem_load()
    mem = _CAR_MEM.get(key)
    fresh_mem = bool(mem) and (dt.datetime.now(dt.timezone.utc) - mem["t"]).total_seconds() < _CAR_MEM_MAX_H * 3600
    soc_stale = False
    if soc is None and fresh_mem and mem.get("soc") is not None:
        soc, soc_stale = float(mem["soc"]), True
    if power_kw > 0.3 or status == "charging":
        plugged = True
        home = True
    if tracker in ("unknown", "unavailable") and fresh_mem and mem.get("home") is not None \
            and not plugged and power_kw <= 0.3:
        # Minnet får aldrig skriva över levande kabel/laddning.
        home = bool(mem["home"])
    elif tracker not in ("unknown", "unavailable") and soc is not None and not soc_stale:
        _car_mem_save(key, soc, home)
    amps, phases = intval(ov.get(f"{key}_force_amps")), intval(ov.get(f"{key}_force_phases"))
    charge_now_target = intval(ov.get(f"{key}_charge_now_target")) if amps > 0 else 0       # #394
    hold = ov.get(f"{key}_hold") == "on"
    mode = ("manual" if amps > 0 else ("hold" if hold else "auto")) if (home and plugged) else ("hold" if hold else "auto")
    charging = status == "charging" or power_kw > 0.3
    eta = None
    if charging and soc is not None and power_kw > 0.5:
        hours = c["cap_kwh"] * (100 - soc) / 100.0 * 1.1 / power_kw
        eta = (dt.datetime.now(tz()) + dt.timedelta(hours=hours)).strftime("%H:%M")
    away = None
    if not home and c["arrival"]:
        a = val(st, c["arrival"])
        try:
            hz = (st.get("zone.home") or {}).get("attributes", {})
            hlat, hlon = hz.get("latitude"), hz.get("longitude")
            trk = (st.get(c["tracker"]) or {}).get("attributes", {})
            dst = (st.get(c["destination"]) or {}).get("attributes", {}) if c["destination"] else {}

            def km(la, lo):
                if None in (la, lo, hlat, hlon):
                    return None
                p1, p2 = math.radians(la), math.radians(hlat)
                dl, dg = p2 - p1, math.radians(hlon - lo)
                x = math.sin(dl / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dg / 2) ** 2
                return 6371.0 * 2 * math.asin(math.sqrt(x))
            d_dest, d_car = km(dst.get("latitude"), dst.get("longitude")), km(trk.get("latitude"), trk.get("longitude"))
            arr = dt.datetime.fromisoformat(a.replace("Z", "+00:00")) if a else None
            fresh = arr is not None and arr > dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=2) and (age_h(st, c["arrival"]) or 99) < 1.0      # en gammal ankomsttid betyder att bilen redan är framme
            arrived = arr is not None and not fresh
            away = {"arrival": arr.astimezone(tz()).strftime("%H:%M") if fresh else None, "arrived": arrived, "km": round(num(st, c["dist"]) or 0),
                    "dest_home": None if d_dest is None else d_dest < 1.5, "dest_km_from_home": None if d_dest is None else round(d_dest), "car_km_from_home": None if d_car is None else round(d_car)}
        except Exception:
            away = None
    try:
        import trip_plan
        _trip = trip_plan.parse(ov.get(f"{key}_trip"), dt.datetime.now(tz()))
    except Exception:
        _trip = None
    _drv = driving(st, c)
    _cmode = climate_mode(st, c, _drv)
    return {"key": key, "name": c["name"], "charge_now_target": charge_now_target or None,
            # #877: när den manuella överstyrningen går ut och planen tar över (syns i appen).
            "mode_until": (intval(ov.get(f"{key}_hold_until")) or None) if hold else
                          ((intval(ov.get(f"{key}_charge_now_until")) or None) if amps > 0 else None),
            "trip": {"at": _trip[0].isoformat(), "soc": _trip[1]} if _trip else None,
            "limit_note": (ov.get(f"{key}_limit_note") or None) if plugged else None,     # #385, #876 (väntar på säkringsutrymme)
            "goal_risk": (ov.get(f"{key}_goal_risk") or None) if plugged else None,
            # #802: senaste laddstoppets skäl / varför bilen väntar (motorn, ev_stop.py). Visas bara
            # inkopplad och inte laddande - ett gammalt stopp ska inte se ut som nuvarande läge.
            "stop_note": _stop_note(ov.get(f"{key}_stop_note")) if plugged and not charging else None,
            "charger_age_h": _charger_age_h(st, c.get("charger_entities") or [c.get("status"), c.get("power"), c.get("online")]) if plugged else None,   # pilotdata-utgång (#802, #1123)
            "soc": None if soc is None else round(soc), "soc_stale": soc_stale, "status": status, "plugged": plugged, "home": home, "charging": charging, "power_kw": round(power_kw, 1),
            "mode": mode, "amps": amps, "phases": phases, "eta": eta, "away": away, "online": (val(st, c["online"]) or "off") == "on", "default_phases": c["phases"],
            # Klimatet är igång när man kör - det är inte "förvärmning". Visas hemma och borta, bara inte i körläge.
            "driving": _drv,
            "climate_on": _cmode is not None, "climate_mode": _cmode,
            "climate_pending": climate_pending(ov, key, _cmode, _drv),
            "has_climate": bool(c.get("climate")), "inside": cabin_c(st, c["inside"], c.get("climate")),
            "age_h": age_h(st, c["soc"]), "facts": car_facts(key, st), "plan": plan_segments(key, soc, c["cap_kwh"]), "plan_all": plan_blocks_ui(key, soc, c["cap_kwh"]), "plan_slots": plan_slots(key), "solar": solar_info(ov),
            "guest": _guest_of(ov, key),
            "access": ({"locked": val(st, c["lock"]) == "locked", "trunk": bool(c["trunk"]) and val(st, c["trunk"]) == "open",
                        "frunk": bool(c["frunk"]) and val(st, c["frunk"]) == "open", "has_trunk": bool(c["trunk"]), "has_frunk": bool(c["frunk"])}
                       if c["lock"] else None)}


PRICE_WINDOW_H = 24      # timmar framåt i pris- och laddplansgrafen (framtida dygnspriser finns först efter ca 13:00)

def plan_slots(car: str) -> list:
    """Planerade laddkvartar [{t, kw}] (t = epoch-ms) för laddplansgrafen, samma tidsaxel som prices().hours[].ts."""
    now = dt.datetime.now(tz()).replace(tzinfo=None)
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("SELECT t_slot, kw FROM ev_plan_slots WHERE car_id = :c AND t_slot >= :n AND kw > 0 ORDER BY t_slot"), {"c": car, "n": now - dt.timedelta(minutes=15)}).fetchall()
    except Exception:
        return []
    return [{"t": int(t.replace(tzinfo=tz()).timestamp() * 1000), "kw": round(float(kw), 1)} for t, kw in rows]

def solar_forecast_w(hours: list) -> dict:
    """Hourly PV power (epoch milliseconds -> W) from HA or the learned model.

    Use time-weighted external intervals where covered; retain the existing
    learned/weather fallback elsewhere, including when HA is unavailable.
    """
    import pickle
    import ha_solar_forecast
    external = {}
    for h in hours:
        value = ha_solar_forecast.hourly_w(h)
        if value is not None:
            external[int(h.timestamp() * 1000)] = round(value)
    try:
        with ENGINE.connect() as c:
            r = c.execute(text("SELECT solar_profile FROM system_settings WHERE id = 1")).fetchone()
            prof = pickle.loads(bytes(r[0])) if r and r[0] else {}
            if not prof or not hours:
                return external
            rows = c.execute(text("SELECT timestamp, cloud_cover FROM weather_forecast WHERE timestamp >= :a AND timestamp <= :b"), {"a": hours[0], "b": hours[-1]}).fetchall()
    except Exception:
        return external
    cloud = {t.astimezone(tz()).replace(minute=0, second=0, microsecond=0): float(cc) for t, cc in rows if cc is not None}
    out = {}
    for h in hours:
        cc, roof = cloud.get(h), prof.get((h.month, h.hour))
        if cc is not None and roof is not None:
            out[int(h.timestamp() * 1000)] = round(max(0.0, roof * (1.0 - cc / 100.0 * 0.85)))
    out.update(external)
    return out

def prices() -> dict:
    now = dt.datetime.now(tz())
    h0 = now.replace(minute=0, second=0, microsecond=0)
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= :a AND time_start < :b ORDER BY time_start"), {"a": h0, "b": h0 + dt.timedelta(hours=PRICE_WINDOW_H)}).fetchall()
    except Exception:
        rows = []
    byh: dict = {}
    for t, p in rows:
        byh.setdefault(t.astimezone(tz()).replace(minute=0, second=0, microsecond=0), []).append(float(p))
    hours = [{"t": h.strftime("%H"), "p": round(sum(v) / len(v), 2), "now": h == h0, "ts": int(h.timestamp() * 1000)} for h, v in sorted(byh.items())]
    sun = solar_forecast_w(sorted(byh))
    for h in hours:
        if h["ts"] in sun:
            h["sun"] = sun[h["ts"]]
    cur = next((h["p"] for h in hours if h["now"]), None)
    allp = sorted(h["p"] for h in hours) or [0]
    lvl = None if cur is None else ("billigt" if cur <= allp[len(allp) // 3] else ("dyrt" if cur >= allp[2 * len(allp) // 3] else "normalt"))
    return {"now": cur, "level": lvl, "hours": hours}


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


@app.get("/api/monthly-reports/{month}")
def api_monthly_report(month: str):
    """#957: notisen om månadsrapporten öppnar just den månaden i appen."""
    import monthly_report
    try:
        rep = monthly_report.archived(month)
        if rep is None:
            with ENGINE.connect() as c:
                rep = monthly_report.get_or_generate(c, month)
    except monthly_report.MonthlyReportError as e:
        raise HTTPException(404, str(e))
    return {"ok": True, "report": rep}


@app.get("/api/update-status")
def api_update_status():
    """Finns en nyare EnergyWizard eller Android-app? (smartbox/update_check.py) - samma i appen och webben."""
    import update_check
    return {"ok": True, "status": update_check.status(block=True), "android": update_check.android_status(block=True)}


# --- Provkörning med automatisk återgång (Emil 2026-12-31, steg 2) ---------
# Samma API i appen och webben. Bara ägaren (kaka eller ägar-enhetstoken,
# t.ex. Android-appen) får starta/avbryta; familj/gäst ser ingenting.

@app.get("/api/update-trial")
def api_update_trial(request: Request):
    import update_trial
    if _role(request) != "owner":
        return {"ok": True, "enabled": False}
    return {"ok": True, **update_trial.public_status()}


@app.post("/api/update-trial-start")
async def api_update_trial_start(request: Request):
    import update_check
    import update_trial
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan uppdatera")
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    st = update_check.status() or {}
    trial, err = update_trial.start(st.get("running"), st.get("latest"),
                                    drill=bool((body or {}).get("drill")))
    if err:
        raise HTTPException(409, err)
    if trial["kind"] == "addon" and not trial["drill"]:
        ok, err = update_trial.addon_start_update()
        if not ok:
            update_trial.transition("failed", err)
            raise HTTPException(409, err)
    return {"ok": True, **update_trial.public_status()}


@app.post("/api/update-trial-auto")
async def api_update_trial_auto(request: Request):
    """Autouppdatering på som standard (opt-out). Bara ägaren ändrar.
    Android-appen triggar samma API; servern/vakten gör själva jobbet."""
    import update_trial
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan ändra autouppdatering")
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
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan avbryta uppdateringen")
    _trial, err = update_trial.request_rollback()
    if err:
        raise HTTPException(409, err)
    return {"ok": True, **update_trial.public_status()}


@app.get("/api/control-journal")
def api_control_journal(back: int = 1):
    """Höll vi planen? Per enhet för ett dygn (0 = idag, 1 = igår), smartbox/control_journal.py - samma i appen och webben."""
    import control_journal
    back = max(0, min(29, int(back)))
    with ENGINE.connect() as c:
        return {"ok": True, "back": back, "devices": control_journal.day_summary(c, back)}


@app.get("/api/flow")
def api_flow(request: Request):
    """Hemskärmens "Just nu": vad som ger och drar el, samma bild som webbens Översikt (read_services.py / live_flow.py). Inloggning: mellanlagret."""
    import read_services
    with ENGINE.connect() as c:
        res = read_services.compute_flow(c, house_config_path=HOUSE_CONFIG_PATH, include_battery_plan=False, ts_slice=(11, 16))
    if isinstance(res, dict):
        return {"ok": False}
    out, _row = res
    return out


@app.get("/api/state")
def state(request: Request):
    import nordpool
    c = nordpool.cost_settings()
    currency = {"currency": c["currency"], "currency_symbol": c["symbol"]}
    try:
        st = states()
    except Exception as e:
        return {**currency, "ok": False, "role": _role(request), "error": "Kan inte nå Home Assistant", "cars": [], "price": {}, "health": ["Home Assistant svarar inte"]}
    ov = overrides()
    health = []
    for e in WATCH:
        v = val(st, e)
        if v is None:
            health.append(("Saknas i Home Assistant: " if e not in st else "Otillgänglig: ") + e)
    # Döda givare (punkt 3): samma varning som webdashboardens Översikt,
    # ur motorns persisterade tillstånd — appen räknar aldrig om själv,
    # och varningen försvinner här samtidigt som på webben när givaren
    # svarar igen. Bara ägaren: entitets-id och åtgärd är ägarens sak.
    if _session(request)[1] == "owner" and ew_settings is not None:
        try:
            import dead_sensors
            _ds = dead_sensors.validate_public(
                ew_settings.get(dead_sensors.SETTING_KEY))
            for _row in (_ds or {}).get("rows") or []:
                if _row["message"] not in health:
                    health.append(_row["message"])
        except Exception:
            pass
    return {**currency, "ok": True, "role": _role(request), "user": _session(request)[1], "ts": int(time.time()), "version": os.environ.get("APP_VERSION", "dev"), "cars": [car_state(k, st, ov) for k in CARS], "price": prices(), "health": health,
            "solar_w": first_num(st, SOLAR["pv"])}


def driving(st: dict, c: dict) -> bool:
    """Kör bilen? Växelläget (entities.shift_state: D/R/N) om bilen har det."""
    return str(val(st, c.get("shift")) or "").upper() in ("D", "R", "N", "DRIVE", "REVERSE", "NEUTRAL") if c.get("shift") else False


def car_max_a(car: str) -> int:
    """Maxström för bilens laddning: installationens charger.max_a, annars det motorn lärt sig av laddningarna
    (ev_limits.py, bara om lägre), annars 16 A."""
    c = CARS.get(car) or {}
    if c.get("max_a"):
        return max(6, int(c["max_a"]))
    try:
        import ev_limits
        learned = ev_limits.LimitLearner(ew_settings.get("learned_ev")).max_a(car)
        if learned and 6 <= int(learned) < 16:
            return int(learned)
    except Exception:
        pass
    return 16


def car_command(car: str, kind: str, body: dict | None = None) -> dict | None:
    """Laddknapparnas logik (start/max/set/stop/auto) på ett ställe: används av appens knappar OCH av Home Assistant-väljaren (input_select.<bilnamn>_laddlage), så att båda ger exakt samma överstyrning.
    Returnerar svaret, eller None om kind inte är en laddåtgärd."""
    body = body or {}
    c = CARS[car]
    st = states()
    status = (val(st, c["status"]) or "unknown").lower()
    if kind in ("start", "max", "set") and status in ("disconnected", "unknown", "offline"):
        raise HTTPException(409, "Laddkabeln är inte ansluten till laddaren")
    if kind in ("start", "max", "set"):
        top = car_max_a(car)                          # #182: bilens/laddboxens maxström, inte fasta 16 A
        amps = top if kind == "max" else max(min(6, top), min(top, intval(body.get("amps") or top)))
        phases = intval(body.get("phases")) if intval(body.get("phases")) in (1, 3) else 0
        if c.get("fixed_phases"):                      # laddboxen/bilen klarar bara 1-fas
            phases = 1
        # #394: "Ladda nu till X %" avslutas av sig själv (motorn, charge_now.py). Utan mål: tills man stoppar.
        target = intval(body.get("target_soc")) if kind == "start" else 0
        if target:
            if not 1 <= target <= 100:
                raise HTTPException(400, "Målet ska vara 1–100 %")
            soc = num(st, c["soc"]) if c.get("soc") else None
            if soc is None:                             # sovande bil: senast kända värde, som appen visar
                _car_mem_load()
                soc = (_CAR_MEM.get(car) or {}).get("soc")
            if soc is None:
                raise HTTPException(409, "Bilens laddnivå är okänd – välj Tills jag stoppar")
            if soc >= target:
                raise HTTPException(409, f"Bilen har redan {round(soc)} %")
        set_override(f"{car}_hold", "off")
        set_override(f"{car}_hold_until", "")
        set_override(f"{car}_force_amps", str(amps))
        set_override(f"{car}_force_phases", str(phases))
        set_override(f"{car}_charge_now_target", str(target) if target else "")
        # #877: högst 24 h även utan mål - en glömd tvångsladdning går tillbaka till planen.
        set_override(f"{car}_charge_now_until", str(int(time.time() + 24 * 3600)))
        drv = CHARGER_DRV.get(car)
        if drv is not None and getattr(drv, "switch_only", False):
            # #876: laddaren kan bara slås på/av och drar då full ström. Appen slår inte på
            # den direkt - motorn startar den när hela strömmen ryms inom säkringstaket
            # (eller laddaren balanserar själv med egen strömtång).
            until = f" till {target} %, sedan tar planen över" if target else ""
            return {"ok": True, "msg": "Laddboxen kan bara slås på/av och drar då full ström – motorn startar "
                                       "laddningen när hela strömmen ryms inom säkringen" + until}
        # Manuellt kommando från användaren går igenom även i skuggläge (Emil 2026-12-16):
        # skuggläget spärrar automatisk styrning, inte ägarens egna tryck.
        import shadow as _shadow
        with _shadow.bypass():
            ok = drv.set_limit_a(amps) if drv else False
            if drv and status in ("awaiting_start", "paused", "off", "ready_to_charge", "completed"):
                drv.turn_on()
        until = f" till {target} %, sedan tar planen över" if target else ""
        return {"ok": bool(ok), "msg": (f"Startar laddning, {amps} A" + (f" ({phases}-fas)" if phases else "") + until + " – det kan ta en halv minut innan bilen börjar") if ok else "Laddaren svarade inte – försök igen"}
    if kind in ("stop", "auto"):
        set_override(f"{car}_charge_now_target", "")
        set_override(f"{car}_charge_now_until", "")
    if kind == "stop":
        set_override(f"{car}_force_amps", "0")
        set_override(f"{car}_force_phases", "0")
        set_override(f"{car}_hold", "on")
        set_override(f"{car}_hold_until", str(int(time.time() + 24 * 3600)))   # #877: pausen går ut efter 24 h
        drv = CHARGER_DRV.get(car)
        if drv:
            import shadow as _shadow
            with _shadow.bypass():   # manuellt stopp går igenom även i skuggläge
                drv.set_limit_a(0)
                drv.turn_off()
        return {"ok": True, "msg": "Laddning stoppad (paus i 24 h, sedan tar planen över – välj Auto för att släppa tidigare)"}
    if kind == "auto":
        set_override(f"{car}_hold", "off")
        set_override(f"{car}_hold_until", "")
        set_override(f"{car}_force_amps", "0")
        set_override(f"{car}_force_phases", "0")
        set_override("force_ev_recalc", "true")
        return {"ok": True, "msg": "Auto – AI:n styr igen"}
    return None


def battery_control_mode() -> str:
    """Hur batteriet används enligt installationen: styr / samarbete / av (#396)."""
    try:
        return HC.battery_settings(HC.load_house_config(HOUSE_CONFIG_PATH))["control"]
    except Exception:
        return "av"


def battery_plan_view(soc_pct=None):
    """\"Så räknar planen\": planens batteriantaganden med källa per värde,
    samma kedja som motorn och webben (smartbox/battery_plan_view.py)."""
    try:
        import battery_plan_view as _bpv
        ew = ew_settings.load() if ew_settings else {}
        return _bpv.plan_view(HC.load_house_config(HOUSE_CONFIG_PATH), ew, soc_pct=soc_pct)
    except Exception:
        return None


@app.post("/api/battery/topup")
async def battery_topup(request: Request):
    """#396: "Toppa husbatteriet nu till X %" (0 = avbryt). Motorn laddar inom säkringen tills målet eller 6 h."""
    if _role(request) in (None, "guest"):
        raise HTTPException(403, "Inte tillåtet")
    body = await request.json()
    target = intval(body.get("target"))
    if target and not 10 <= target <= 100:
        raise HTTPException(400, "Målet ska vara 10–100 %")
    if target and battery_control_mode() != "styr":
        raise HTTPException(409, "EnergyWizard styr inte batteriet - välj Styr under batteriet i installationen")
    logact(request, f"Batteri: toppa till {target} %" if target else "Batteri: avbryt toppning")
    set_override("battery_topup_target", str(target) if target else "")
    set_override("battery_topup_until", str(int(time.time() + 6 * 3600)) if target else "")
    return {"ok": True, "msg": f"Toppar batteriet till {target} % - startar inom en minut" if target else "Toppningen avbruten - planen tar över"}


@app.post("/api/battery/full-charge")
async def battery_full_charge(request: Request):
    """Periodisk full laddning: av eller var 14:e/30:e/90:e dag (ägaren)."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan ändra full laddning")
    if ew_settings is None:
        raise HTTPException(503, "Inställningar saknas")
    body = await request.json()
    v = body.get("interval_days")
    if isinstance(v, bool) or v not in (0, 14, 30, 90):
        raise HTTPException(400, "Full laddning ska vara av eller var 14:e, 30:e eller 90:e dag")
    if v and battery_control_mode() != "styr":
        raise HTTPException(409, "EnergyWizard styr inte batteriet - välj Styr under batteriet i installationen")
    ew_settings.update(battery_full_charge_interval_days=int(v))
    logact(request, f"Batteri: full laddning {'av' if not v else f'var {v}:e dag'}")
    return {"ok": True, "interval_days": int(v),
            "msg": "Full laddning avstängd" if not v else "Sparat - gäller från nästa plan (inom 15 min)"}


@app.post("/api/car/{car}/action")
async def action(car: str, request: Request):
    if car in CARS:
        _b = await request.json()
        logact(request, f"{CARS[car]['name']}: {_b.get('kind')}" + (f" {_b.get('amps')} A" if _b.get("amps") else ""))
    if car not in CARS:
        raise HTTPException(404, "Okänd bil")
    body = await request.json()
    kind = body.get("kind")
    c = CARS[car]
    st = states()
    status = (val(st, c["status"]) or "unknown").lower()
    r = car_command(car, kind, body)
    if r is not None:
        return r
    if kind in ("heat_on", "heat_off"):
        on = kind == "heat_on"
        if not c["climate"]:
            raise HTTPException(409, "Ingen värme vald för bilen - välj bilens klimatentitet i installationen")
        ok = H.set_car_climate(c["climate"], "heat_cool" if on else "off", 21.0 if on else None)
        set_override(f"{car}_climate", "21.0" if on else "off_pending")   # smartbox/car_climate_watch.py följer upp tills bilen värmer/stängt av
        # Tidsstämpel för "Bilen väcks…"-vänteläget i appen. Bara vid lyckat
        # kommando: ett fel ska aldrig visas som att bilen håller på att vakna.
        set_override(f"{car}_climate_at", str(int(time.time())) if ok else "")
        _cache["t"] = 0.0
        if not ok:
            raise HTTPException(502, "Bilen svarade inte på klimatkommandot")
        return {"ok": True, "msg": ("Värmekommando skickat (21 °C). EnergyWizard kollar att bilen startar värmen. "
                                    "Hemma värmer den igen om kupén svalnat 10 min efter att den gått av (i en timme). "
                                    "Borta drar värmen ur bilbatteriet och värms inte igen automatiskt."
                                    if on else "Stoppkommando skickat")}
    raise HTTPException(400, "Okänd åtgärd")


_unlock_fails: dict = {}


def _secure_ok(request: Request) -> bool:
    v = request.cookies.get("ew2", "")
    try:
        exp, sig = v.split(".", 1)
        return int(exp) > time.time() and _ct_eq(sig, hmac.new(SECRET, ("sec" + exp).encode(), hashlib.sha256).hexdigest())
    except Exception:
        return False


@app.post("/api/secure")
async def secure(request: Request):
    """Lås upp och öppna luckor kräver lösenordet igen (10 minuters fönster): den som bara har telefonen upplåst kommer inte åt bilen."""
    ip = client_ip(request)
    if _unlock_fails.get(ip, (0, 0))[0] >= 5 and time.time() - _unlock_fails[ip][1] < 900:
        raise HTTPException(429, "För många försök – vänta en stund")
    body = await request.json()
    expected = _user_password(_session(request)[1] or "")
    if not expected or not _ct_eq(str(body.get("password", "")), expected):
        _unlock_fails[ip] = (_unlock_fails.get(ip, (0, 0))[0] + 1, time.time())
        raise HTTPException(401, "Fel lösenord")
    _unlock_fails.pop(ip, None)
    exp = int(time.time()) + 600
    r = JSONResponse({"ok": True, "until": exp})
    r.set_cookie("ew2", f"{exp}." + hmac.new(SECRET, ("sec" + str(exp)).encode(), hashlib.sha256).hexdigest(), max_age=600, httponly=True, secure=_is_https(request), samesite="lax", path="/")
    return r


def _ha_call(domain: str, service: str, entity: str):
    r = requests.post(f"{H._BASE}/services/{domain}/{service}", headers=H._HEADERS, json={"entity_id": entity}, timeout=25, verify=False)
    r.raise_for_status()


@app.post("/api/car/{car}/access")
async def car_access(car: str, request: Request):
    """Bilens lås och luckor (om de är valda i installationen). what: lock | unlock | trunk | frunk.
    Allt utom 'lock' kräver /api/secure (lösenord) de senaste 10 minuterna. Alla anrop loggas."""
    if car not in CARS:
        raise HTTPException(404, "Okänd bil")
    c = CARS[car]
    body = await request.json()
    what = body.get("what")
    if what not in ("lock", "unlock", "trunk", "frunk"):
        raise HTTPException(400, "Okänd åtgärd")
    ent = c["lock"] if what in ("lock", "unlock") else c[what]
    if not ent:
        raise HTTPException(409, "Den här bilen har ingen sådan entitet vald i installationen")
    if what != "lock" and not _secure_ok(request):
        raise HTTPException(403, "secure")                     # appen ber om lösenord och försöker igen
    st = states()
    try:
        if what in ("lock", "unlock"):
            _ha_call("lock", what, ent); msg = "Bilen låst" if what == "lock" else "Bilen upplåst"
        else:
            is_open = val(st, ent) == "open"
            _ha_call("cover", "close_cover" if is_open else "open_cover", ent)
            msg = ("Baklucka" if what == "trunk" else "Framlucka") + (" stängs" if is_open else " öppnas")
    except Exception as e:
        print(f"🔐 {c['name']} {what} MISSLYCKADES: {e}", flush=True)
        raise HTTPException(502, "Bilen svarade inte (den kan sova – försök igen om en stund)")
    print(f"🔐 {c['name']} {what} OK ({request.headers.get('x-forwarded-for', '?').split(',')[0]})", flush=True)
    logact(request, f"{c['name']}: {msg}")
    _cache["t"] = 0.0
    return {"ok": True, "msg": msg}


# -- Hus: värme, varmvatten, spabad, effekt ----------------------------------------------------------------
SETTING_RULES = {  # kolumn: (typ, min, max, steg)
    "peak_shaving_enabled": ("bool",), "power_limit_kw": ("float", 3.0, 25.0, 0.5), "fuse_size_a": ("float", 16.0, 63.0, 1.0),
    "temp_cheap": ("float", 17.0, 25.0, 0.5), "temp_expensive": ("float", 15.0, 24.0, 0.5), "spa_normal_temp": ("float", 10.0, 40.0, 0.5), "spa_max_temp": ("float", 10.0, 40.0, 0.5), "spa_low_temp": ("float", 10.0, 30.0, 0.5),
    # Komfortbandet (#884): golvet tvingar värme oavsett pris, taket slår på överhettningsskyddet.
    # Gränserna hålls i synk med smartbox/settings.py INDOOR_MIN/MAX_RANGE.
    "indoor_min": ("float", 15.0, 23.0, 0.5), "indoor_max": ("float", 19.0, 27.0, 0.5),
    "legionella_days": ("int", 3, 60, 1), "legionella_temp": ("float", 55.0, 65.0, 1.0),
    "notify_spa_ready": ("bool",), "notify_ev_start": ("bool",), "notify_washer_start": ("bool",), "notify_spa_open": ("bool",),
}
SETTING_UPDATES = {column: text(f"UPDATE system_settings SET {column} = :v WHERE id = 1")
                   for column in SETTING_RULES}


def get_settings_row() -> dict:
    with ENGINE.connect() as c:
        row = c.execute(text("SELECT " + ", ".join(SETTING_RULES) + ", spa_force_heat, spa_schedule_enabled, spa_target_datetime, spa_target_temp, away_mode_enabled, away_return_date, away_target_temp FROM system_settings WHERE id = 1")).mappings().first()
    return dict(row) if row else {}


def net_now():
    """Nettoeffekt mot elnätet i W: plus = köper, minus = säljer (senaste raden i smartboxens logg)."""
    try:
        with ENGINE.connect() as c:
            r = c.execute(text("SELECT net_power FROM sensor_log WHERE net_power IS NOT NULL AND timestamp > NOW() - INTERVAL '10 minutes' ORDER BY timestamp DESC LIMIT 1")).first()
        return None if r is None else float(r[0])
    except Exception:
        return None


def _spa_bath_listing():
    try:
        import spa_bath
        return spa_bath.listing(ew_settings.get("spa_bath_windows") if ew_settings else None)
    except Exception:
        return []


def _spa_bath_suggestion():
    """Förslag på badtider ur de bad som loggats (smartbox/spa_bath_learn.py)."""
    try:
        import spa_bath_learn
        return spa_bath_learn.suggest(ew_settings.get("spa_bath_log") if ew_settings else None, dt.datetime.now(tz()).replace(tzinfo=None))
    except Exception:
        return None


@app.post("/api/spa_bath")
def spa_bath_set(request: Request, body: dict):
    """Badtider för spabadet (smartbox/spa_bath.py, samma som webben). Bara ägaren."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan ändra badtiderna")
    import spa_bath
    try:
        mode = "nobath" if body.get("mode") == "nobath" else "bath"
        saved = spa_bath.clean(body.get("windows"), mode)
    except ValueError as e:
        raise HTTPException(400, str(e))
    ew_settings.update(spa_bath_windows=saved, spa_bath_mode=mode)
    return {"ok": True, "msg": spa_bath.summary(saved, mode)}


def _away_why(ov: dict) -> str:
    """Samma orsak som MQTT-väljaren: manuellt driftläge, annars skuggläge, annars tomt. Får inte fälla Hus-sidan."""
    try:
        import mqtt_bridge
        import shadow
        return mqtt_bridge.away_block(ov, shadow.active())
    except Exception:
        return ""


def _aux_heat():
    """Värmepumpens tillsats (elpatron) ur sensor_log: {on, steps, pct, today_min} eller None om pumpen inte rapporterar den."""
    try:
        with ENGINE.connect() as c:
            r = c.execute(text("SELECT add_heat_1, add_heat_2, add_heat_pct FROM sensor_log WHERE add_heat_1 IS NOT NULL "
                               "AND timestamp > now() - interval '10 minutes' ORDER BY timestamp DESC LIMIT 1")).fetchone()
            if r is None:
                return None
            today = c.execute(text(local_sql("SELECT count(*) FROM sensor_log WHERE (add_heat_1 > 0 OR add_heat_2 > 0) AND "
                                             "timestamp >= date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__"))).scalar()
            week = c.execute(text("SELECT count(*) FROM sensor_log WHERE (add_heat_1 > 0 OR add_heat_2 > 0) AND timestamp > now() - interval '7 days'")).scalar()
        steps = [i + 1 for i, v in enumerate((r[0], r[1])) if v and float(v) > 0]
        return {"on": bool(steps), "steps": steps, "pct": None if r[2] is None else round(float(r[2])), "today_min": int(today or 0),
                "week_min": int(week or 0)}
    except Exception:
        return None


def _spa_eco_actual(st: dict):
    """Badets faktiska eco-läge ur spa.entities.economy_mode (switch on/off,
    Balboa low/high) eller None när det inte går att läsa. Motorns
    automatiska eco syns här — den manuella Eco-knappen är eco_manual."""
    ent = SPA_E.get("economy_mode")
    if not ent:
        return None
    raw = val(st, ent)
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in ("on", "true", "1", "1.0", "low", "eco", "economy"):
        return True
    if s in ("off", "false", "0", "0.0", "high", "normal"):
        return False
    return None


def _peak_fields(cfg: dict, total_w) -> dict:
    """Effektvakten ärligt separerad (nattloop 2026-12-17): enabled är
    inställningen, near_limit är läget just nu. Förut delade de en flagga
    ("peak") så UI sa "Effektvakt av" hos Anton fast vakten var på men
    effekten låg. peak behålls = near_limit för äldre klienter."""
    enabled = bool(cfg.get("peak_shaving_enabled"))
    limit = float(cfg.get("power_limit_kw") or 0)
    near = bool(enabled and limit > 0 and total_w is not None
                and float(total_w) >= 0.9 * limit * 1000)
    return {"peak_enabled": enabled, "peak_near_limit": near, "peak": near}


def _power_error(st: dict):
    """Ärligt fel i stället för tyst streck när effekten saknas i HA.
    None när värdet finns (även under _2-namn)."""
    total = num(st, "sensor.smartbox_effekt_total")
    if total is not None:
        return None
    resolved = resolve_entity(st, "sensor.smartbox_effekt_total")
    if resolved is None:
        return ("Effekten saknas i Home Assistant: sensor.smartbox_effekt_total "
                "(eller samma namn med _2-suffix) finns inte. Kontrollera att "
                "EnergyWizard publicerar till HA.")
    return (f"Effekten svarar inte i Home Assistant: {resolved} är "
            f"{(st.get(resolved) or {}).get('state') or 'okänd'} just nu.")


@app.get("/api/home")
def home():
    st = states()
    ov = overrides()
    cfg = get_settings_row()
    _eco_manual = timed_override.spa_eco_manual(ov, time.time())
    return {"ok": True, "has_spa": bool((HC.load_house_config(HOUSE_CONFIG_PATH).get("spa") or {}).get("enabled")),
            "away": bool(cfg.get("away_mode_enabled")), "away_target": float(cfg["away_target_temp"]) if cfg.get("away_target_temp") is not None else 15.0, "away_why": _away_why(ov), "away_hw_block": ew_settings.get("away_hw_block_status") if ew_settings else None, "away_return": (cfg["away_return_date"].astimezone(tz()).strftime("%Y-%m-%dT%H:%M") if cfg.get("away_return_date") else None),
            "heat": {"inside": num(st, "sensor.smartbox_inomhustemp"), "target": num(st, "sensor.smartbox_maltemperatur"), "outside": num(st, "sensor.smartbox_utetemperatur"), "mode": ov.get("heat", "auto"),
                     "pump_w": num(st, "sensor.smartbox_effekt_varmepump"), "price_mode": val(st, "sensor.smartbox_lage"), "cop": num(st, "sensor.smartbox_cop"), "temp_cheap": _effective_temp_pair(cfg)[0], "temp_expensive": _effective_temp_pair(cfg)[1], "aux": _aux_heat(),
                     "until": intval(ov.get("heat_until")) or None if ov.get("heat") in ("on", "off") else None},
            "water": {"temp": num(st, "sensor.smartbox_varmvatten"), "mode": ov.get("hotwater", "auto"),
                      "until": intval(ov.get("hotwater_until")) or None if ov.get("hotwater") in ("on", "off") else None},
            "spa": {"bath_suggestion": _spa_bath_suggestion(), "bath_windows": _spa_bath_listing(), "bath_mode": (ew_settings.get("spa_bath_mode") if ew_settings else None) or "bath", "temp": spa_temps(st)[0], "target": spa_temps(st)[1], "heater": spa_temps(st)[2],
                    "force_heat": bool(cfg.get("spa_force_heat")), "eco": _eco_manual, "eco_manual": _eco_manual,
                    "eco_actual": _spa_eco_actual(st),
                    "force_heat_until": intval(ov.get("spa_force_heat_until")) or None if cfg.get("spa_force_heat") else None,
                    "force_temp": timed_override.spa_force_temp(ov) if cfg.get("spa_force_heat") else None,
                    "max_temp": float(cfg["spa_max_temp"]) if cfg.get("spa_max_temp") is not None else 40.0,
                    "eco_until": intval(ov.get("spa_force_eco_until")) or None if _eco_manual else None,
                    "ready_at": (cfg["spa_target_datetime"].astimezone(tz()).strftime("%a %H:%M") if cfg.get("spa_schedule_enabled") and cfg.get("spa_target_datetime") else None), "ready_temp": cfg.get("spa_target_temp") if cfg.get("spa_schedule_enabled") else None, "power_w": num(st, "sensor.smartbox_effekt_spa"), "error": (lambda e: e if e and str(e).lower() not in ("unavailable", "unknown", "none", "ok", "no error") else None)(val(st, SPA_E["error"]) if SPA_E.get("error") else None)},
            "power": {"total_w": num(st, "sensor.smartbox_effekt_total"), "error": _power_error(st), "ev_w": num(st, "sensor.smartbox_effekt_elbil"), "limit_kw": cfg.get("power_limit_kw"),
                      **_peak_fields(cfg, num(st, "sensor.smartbox_effekt_total")),
                      "solar_w": first_num(st, SOLAR["pv"]), "solar_forecast_w": num(st, "sensor.smartbox_solprognos"), "saving_today": num(st, "sensor.smartbox_besparing_idag"),
                      "net_w": net_now(), "solar_limit_pct": num(st, SOLAR["limit"]) if SOLAR["limit"] else None, "price_now": prices().get("now")}}


@app.post("/api/home/{what}")
async def home_action(what: str, request: Request):
    body = await request.json()
    v = body.get("value")
    logact(request, f"Hus: {what} → {v}")
    if what in ("heat", "hotwater"):
        if v not in ("auto", "on", "off"):
            raise HTTPException(400, "Ogiltigt läge")
        set_override(what, v)
        # #397/#877: värme och varmvatten med tid - motorn går tillbaka till Auto när tiden
        # gått ut (timed_override.py). Vald tid (15 min-6 h) eller standard 6 h; ingen
        # överstyrning gäller tills vidare längre.
        mins = timed_override.minutes(body.get("minutes")) if v != "auto" else None
        if v != "auto" and mins is None:
            mins = timed_override.DEFAULT_MIN[what]
        set_override(f"{what}_until", str(int(time.time() + mins * 60)) if mins else "")
        dur = "" if not mins else (f" i {mins // 60} h" if mins % 60 == 0 else f" i {mins} min")
        return {"ok": True, "msg": {"auto": "Auto", "on": "Tvingar PÅ", "off": "Tvingar FRÅN"}[v] + (" – värme" if what == "heat" else " – varmvatten") + dur}
    if what == "spa_heat":
        # Vald tillfällig temp + sluttid (Emil 2026-12-30); utan val äldre
        # beteende: max-temp till midnatt. Valideras mot enhetens max.
        temp = until = None
        if v:
            try:
                temp, until = timed_override.spa_force_plan(
                    body.get("temp"), body.get("until"), body.get("minutes"),
                    time.time(), get_settings_row().get("spa_max_temp"))
            except ValueError as e:
                raise HTTPException(400, str(e))
        with ENGINE.begin() as c:
            c.execute(text("UPDATE system_settings SET spa_force_heat = :v WHERE id = 1"), {"v": bool(v)})
        set_override("spa_force_temp", f"{temp:g}" if (v and temp is not None) else "")
        set_override("spa_force_heat_until",
                     str(until or int(_next_midnight_ts())) if v else "")
        if not v:
            return {"ok": True, "msg": "Spabad: tvångsvärme av – Auto igen"}
        _end = dt.datetime.fromtimestamp(until or _next_midnight_ts(), tz()).strftime("%H:%M")
        return {"ok": True, "msg": (f"Spabad: tvångsvärme till {temp:g} °C, slutar {_end} – sedan Auto"
                                    if temp is not None else
                                    f"Spabad: värmer nu (slutar {_end}, sedan Auto)")}
    if what == "spa_auto":                                   # Auto = följer sitt eget schema (HA/smartboxen styr): inget tvång, ingen Eco-överstyrning
        with ENGINE.begin() as c:
            c.execute(text("UPDATE system_settings SET spa_force_heat = FALSE WHERE id = 1"))
        set_override("spa_force_eco", "auto")
        set_override("spa_force_eco_until", "")
        set_override("spa_force_heat_until", "")
        set_override("spa_force_temp", "")
        return {"ok": True, "msg": "Spabad: Auto – följer sitt schema"}
    if what == "spa_eco":
        set_override("spa_force_eco", "on" if v else "auto")
        set_override("spa_force_eco_until", str(int(time.time() + 24 * 3600)) if v else "")   # #877
        return {"ok": True, "msg": "Spabad: Eco på (24 h, sedan Auto)" if v else "Spabad: Eco av"}
    if what in ("away", "away_return"):
        import away_recovery
        return_at = body.get("return_at")  # ISO eller tomt/None = inget datum
        try:
            parsed = away_recovery.validate_future_return(
                (dt.datetime.fromisoformat(return_at).replace(tzinfo=tz())
                 if isinstance(return_at, str) and return_at and dt.datetime.fromisoformat(return_at).tzinfo is None
                 else return_at), dt.datetime.now(tz()))
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e) or "Ogiltigt hemkomstdatum")
        if what == "away_return":
            with ENGINE.begin() as c:
                c.execute(text("UPDATE system_settings SET away_return_date = :v WHERE id = 1"), {"v": parsed})
            return {"ok": True, "msg": "Hemkomst sparad: huset värms upp i tid" if parsed else "Hemkomst borttagen"}
        if v not in ("home", "away"):
            raise HTTPException(400, "Ogiltigt läge")
        with ENGINE.begin() as c:
            if v == "away" and "return_at" in body:
                c.execute(text("UPDATE system_settings SET away_mode_enabled = TRUE, away_return_date = :v WHERE id = 1"), {"v": parsed})
            elif v == "away":
                # Datumstädning: ett passerat datum från förra resan rensas, så det inte
                # stänger av det nya bortaläget direkt.
                c.execute(text("UPDATE system_settings SET away_mode_enabled = TRUE, "
                               "away_return_date = CASE WHEN away_return_date <= NOW() THEN NULL ELSE away_return_date END WHERE id = 1"))
            else:
                c.execute(text("UPDATE system_settings SET away_mode_enabled = FALSE WHERE id = 1"))
        _t = get_settings_row().get("away_target_temp")
        return {"ok": True, "msg": f"Borta: huset frostskyddas till {float(_t) if _t is not None else 15.0:g} °C" if v == "away" else "Hemma: planen styr igen"}
    raise HTTPException(404, "Okänd åtgärd")


# nordpool_vat_enabled lagras ALDRIG i system_settings - sanningen finns bara på ett ställe
# (HA:s egen nordpool-integration), annars riskerar vårt UI visa ett inaktuellt värde.
SETTING_RULES_HA_BACKED = {"nordpool_vat_enabled": ("bool",)}


# -- Tibber Grid Rewards (#930) + skuggläge (#953) i mobilen ------------------
# Samma grindar som webben: opt-in/ägarskap är öppen grund för ägaren,
# samordning/detektion kräver registrering, och skuggläget lämnas aldrig
# utan giltigt verifieringskvitto — inte heller härifrån.
def _gr_state() -> dict:
    import grid_rewards
    import portal_signup
    cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
    config = grid_rewards.load_with_fallback(HC.grid_rewards_config(cfg))
    st = portal_signup.state()
    devices = [{"id": cid, "kind": "car", "label": c["name"]} for cid, c in CARS.items()]
    if (cfg.get("battery") or {}).get("enabled"):
        devices.append({"id": "battery", "kind": "battery",
                        "label": (cfg.get("battery") or {}).get("name") or "Husbatteriet"})
    status = grid_rewards.status(config, time.time(), st["entitled"])
    by_id = {d["id"]: d for d in status["devices"]}
    for d in devices:
        row = by_id.get(d["id"]) or {}
        d.update(owner=row.get("owner", "ew"), may_write=row.get("may_write", True),
                 warning=row.get("warning", ""), handover_cap_a=row.get("handover_cap_a"),
                 detection=row.get("detection"), ha=row.get("ha"))
    shift = None
    try:
        raw = overrides().get("grid_rewards_status")
        shift = (json.loads(raw) or {}).get("shift") if raw else None
    except Exception:
        shift = None
    return {"ok": True, "opt_in": bool(config.get("opt_in")),
            "entitled": st["entitled"], "registered": st["registered"],
            "admin": st["admin"], "devices": devices, "shift": shift,
            "info": grid_rewards.opt_in_info(config, st["entitled"]),
            "events": grid_rewards.events()[-10:]}


@app.post("/api/portal/register")
async def portal_register(request: Request):
    """Mejl/konto-steget i premiumkortet: samma registrering som WD
    (portal_signup.register), bara ägaren. Ingen ny auth-väg."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import portal_signup
    body = await request.json() or {}
    try:
        return {"ok": True, **portal_signup.register(body.get("email"))}
    except portal_signup.PortalError as e:
        raise HTTPException(400, portal_signup.public_error_message(e))


@app.post("/api/billing/checkout")
async def billing_checkout(request: Request):
    """Köpknapp: checkout-session kopplad till huset via planeraren."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import portal_signup
    body = await request.json() or {}
    return portal_signup.billing_checkout(
        body.get("interval"), body.get("success_url"), body.get("cancel_url"))


@app.post("/api/billing/portal")
async def billing_portal(request: Request):
    """Kundportalknapp: portal-session direkt för huset, utan e-postkod."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import portal_signup
    body = await request.json() or {}
    return portal_signup.billing_portal(body.get("return_url"))


@app.get("/api/grid-rewards")
def grid_rewards_get(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    return _gr_state()


@app.post("/api/grid-rewards")
async def grid_rewards_post(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import grid_rewards
    body = await request.json() or {}
    cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
    config = grid_rewards.load_with_fallback(HC.grid_rewards_config(cfg))
    try:
        if body.get("action") == "opt_in":
            config = grid_rewards.normalize({**config, "opt_in": body.get("opt_in") is True})
        elif body.get("action") == "owner":
            devices = {cid: ("car", c["name"]) for cid, c in CARS.items()}
            if (cfg.get("battery") or {}).get("enabled"):
                devices["battery"] = ("battery", (cfg.get("battery") or {}).get("name") or "Husbatteriet")
            if body.get("device") not in devices:
                raise HTTPException(404, "Okänd enhet")
            kind, label = devices[body["device"]]
            config = grid_rewards.set_owner(config, body["device"], kind, label,
                                            body.get("owner"))
        elif body.get("action") in ("takeover", "hand_back"):
            if body["action"] == "hand_back":
                config, event = grid_rewards.hand_back(config, body.get("device"), time.time())
            else:
                config, event = grid_rewards.manual_takeover(
                    config, body.get("device"), time.time(), body.get("minutes") or 120)
            grid_rewards.save(config)
            grid_rewards.append_events([event])
            logact(request, event["text"])
            return _gr_state()
        else:
            raise HTTPException(400, "Okänd åtgärd")
    except grid_rewards.GridRewardsError as e:
        raise HTTPException(400, str(e))
    grid_rewards.save(config)
    logact(request, "Grid Rewards opt-in sparad" if config["opt_in"]
           else "Grid Rewards opt-in avstängd")
    return _gr_state()


@app.get("/api/shadow")
def shadow_get(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import shadow
    import verification
    _items, _saved, valid = verification.current_state(HOUSE_CONFIG_PATH)
    try:
        import house_config
        _house = house_config.load_house_config(HOUSE_CONFIG_PATH)
        scopes = shadow.scoped_controls(_house)
        # #1121: pumpen kan vara skuggad (obekräftad overifierad pump)
        # fast huset styrs skarpt i övrigt - motsatsen till scoped_controls.
        shadowed = shadow.shadowed_controls(_house)
    except Exception:
        scopes = None          # okänt påstås aldrig vara "inget styrs"
        shadowed = None
    try:
        import planner_status
        planner_cloud = planner_status.cloud_status(
            ew_settings.get if ew_settings else (lambda k, d=None: d),
            shadow_house=shadow.active())
    except Exception:
        planner_cloud = None
    # Skarp-grinden (veckokoll punkt 4, Android-halvan): samma
    # paustillstånd med orsak som webdashboardens banderoll, så den
    # native Android-appen visar pausen — död elmätare pausar all
    # laststyrning, död innegivare bara värmen, pausen släpper av sig
    # själv när givaren lever. Läses ur motorns persisterade
    # tillstånd, räknas aldrig om här; döljs i skuggläge.
    try:
        import sharp_gate
        sharp_gate_state = sharp_gate.public_state(
            ew_settings.get("sharp_gate_state") if ew_settings else None,
            shadow.active())
    except Exception:
        sharp_gate_state = None
    return {"ok": True, "active": shadow.active(), "verified": valid,
            "no_equipment": any(i["id"] == "utrustning" for i in _items),
            "scoped_controls": scopes,
            "shadowed_controls": shadowed,
            "sharp_gate": sharp_gate_state,
            "planner_cloud": planner_cloud,
            "forced_by_env": os.environ.get("SHADOW_MODE", "").lower()
            in ("1", "true", "ja", "yes")}


@app.post("/api/shadow")
async def shadow_post(request: Request):
    """Slå på skuggläge går alltid. Stänga av (skarp styrning) kräver samma
    giltiga verifieringskvitto som webben — mobilen kan inte kringgå det."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import verification
    body = await request.json() or {}
    active = body.get("active") is True
    lang = str(body.get("lang") or "sv")[:2]
    if not active:
        if os.environ.get("SHADOW_MODE", "").lower() in ("1", "true", "ja", "yes"):
            raise HTTPException(409, verification.LEAVE_SHADOW_ERROR.get(
                lang, verification.LEAVE_SHADOW_ERROR["sv"]))
        err = verification.gate_error(lang, HOUSE_CONFIG_PATH)
        if err:
            raise HTTPException(409, err)
    if ew_settings is None:
        raise HTTPException(503, "Inställningarna är inte tillgängliga i den här versionen")
    was_active = bool(ew_settings.get("shadow_mode", False))
    ew_settings.update(
        shadow_mode=True if active else None,
        shadow_choice={"mode": "shadow" if active else "active",
                       "via": "ewapp_shadow_toggle",
                       "at": int(time.time()), "explicit": True})
    if active and not was_active:
        import shadow_report
        shadow_report.start_period()   # utgångsdatum om 14 dygn: beslutskort + notis
    if not active:
        # Skarpt på = molnstyrning på direkt (Emil 2026-12-27).
        # Uttrycklig avstängning respekteras i planner_auto.
        try:
            import planner_auto
            planner_auto.ensure_on_sharp()
        except Exception:
            pass
    logact(request, "Skuggläge på (mobilen)" if active else "Skarp styrning på (mobilen)")
    return {"ok": True, "active": active}


def _effective_temp_pair(cfg) -> tuple:
    """(billigt, dyrt) som motorn styr mot (samma regel som
    smartbox/settings.effective_temp_pair): ett lagrat omvänt par
    (temp_cheap < temp_expensive) visas klampat, inte rått."""
    cheap = float(cfg["temp_cheap"]) if cfg.get("temp_cheap") is not None else 22.0
    expensive = float(cfg["temp_expensive"]) if cfg.get("temp_expensive") is not None else 20.0
    return cheap, (cheap - 0.5 if expensive >= cheap else expensive)


def _effective_indoor_max(cfg) -> float:
    """Taket motorn styr mot (#884, samma regel som smartbox/settings.effective_indoor_max):
    aldrig under billigt-temperaturen + 1 °C, annars slår överhettningsskyddet till
    dygnet runt i ett hus som bara håller sin billigt-temperatur."""
    stored = float(cfg["indoor_max"]) if cfg.get("indoor_max") is not None else 22.5
    cheap = float(cfg["temp_cheap"]) if cfg.get("temp_cheap") is not None else 22.0
    return max(stored, cheap + 1.0)


@app.get("/api/settings")
def get_settings():
    cfg = get_settings_row()
    values = {k: cfg.get(k) for k in SETTING_RULES}
    if cfg:   # visa taket som gäller, inte ett lägre lagrat värde motorn ändå lyfter (#884)
        values["indoor_max"] = _effective_indoor_max(cfg)
        values["temp_cheap"], values["temp_expensive"] = _effective_temp_pair(cfg)
        if values.get("indoor_min") is None:
            values["indoor_min"] = 19.0
    # Nuvarande VAT-läge går inte att läsa tillbaka från HA på något sätt (varken config
    # entry eller sensorattribut avslöjar det) - alltid None/"okänt" i gränssnittet,
    # aldrig en gissning. Se homeassistant.get_nordpool_config().
    try:
        import nordpool as _np
        values["nordpool_vat_enabled"] = _np.prices_include_vat()
    except Exception:
        values["nordpool_vat_enabled"] = None
    # Grid Rewards-fliken visas bara när Tibber faktiskt finns i huset
    # (Pulse-mätare, opt-in eller enhet som Tibber äger) — annars döljs den.
    has_tibber = False
    try:
        import grid_rewards as _gr
        _cfg = HC.load_house_config(HOUSE_CONFIG_PATH)
        _pm = _cfg.get("power_meter") or {}
        _grc = _gr.load_with_fallback(HC.grid_rewards_config(_cfg))
        has_tibber = bool(_pm.get("driver") == "tibber_pulse" or _grc.get("opt_in")
                          or any((d or {}).get("owner") in ("tibber", "manual")
                                 for d in (_grc.get("devices") or [])))
    except Exception:
        has_tibber = False
    return {"values": values, "has_tibber": has_tibber, "rules": {k: list(v) for k, v in {**SETTING_RULES, **SETTING_RULES_HA_BACKED}.items()}}


@app.post("/api/settings")
async def set_setting(request: Request):
    body = await request.json()
    key, v = body.get("key"), body.get("value")
    if key == "nordpool_vat_enabled":
        v = bool(v)
        if not H.set_nordpool_vat(v):
            raise HTTPException(502, "Kunde inte ändra momsinställningen i Home Assistant - "
                                      "nordpool-integrationen kan behöva läggas till manuellt igen")
        print(f"⚙️ ewapp: nordpool_vat_enabled = {v} (via HA:s nordpool-integration)", flush=True)
        logact(request, f"Inställning: moms (Nord Pool) = {v}")
        return {"ok": True, "value": v, "msg": f"Moms {'på' if v else 'av'} i Nord Pool-priserna"}
    rule = SETTING_RULES.get(key)
    if not rule:
        raise HTTPException(400, "Okänd inställning")
    if rule[0] == "bool":
        v = bool(v)
    else:
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise HTTPException(400, "Ogiltigt värde")
        if not (rule[1] <= v <= rule[2]):
            raise HTTPException(400, f"Måste vara mellan {rule[1]} och {rule[2]}")
        if rule[0] == "int":
            v = int(round(v))
    if key == "power_limit_kw" and not get_settings_row().get("peak_shaving_enabled"):
        raise HTTPException(409, "Effektgränsen gäller bara när effektvakten är på")
    extra, msg = {}, None
    if key in ("temp_cheap", "temp_expensive"):
        # Dyrt-temperaturen måste ligga under billigt-temperaturen, annars
        # inverteras prisstyrningen (genomlysning 2026-12-16: 21,0 < 22,0).
        cfg = get_settings_row()
        cheap = v if key == "temp_cheap" else (float(cfg["temp_cheap"]) if cfg.get("temp_cheap") is not None else 22.0)
        exp = v if key == "temp_expensive" else (float(cfg["temp_expensive"]) if cfg.get("temp_expensive") is not None else 20.0)
        if exp >= cheap:
            raise HTTPException(400, f"Dyrt-temperaturen ({exp:g} °C) måste vara lägre än billigt-temperaturen ({cheap:g} °C), annars värmer huset mer när elen är dyr")
    if key in ("temp_cheap", "indoor_min", "indoor_max"):
        # Komfortbandet (#884) valideras som helhet: golvet under taket, och taket
        # minst billigt + 1 °C. Höjs billigt-temperaturen över taket lyfts taket med
        # (och sägs rakt ut i svaret) i stället för att överhettningsskyddet ska slå
        # till dygnet runt; ett tak som sätts för lågt avvisas med förklaring.
        cfg = get_settings_row()
        cheap = v if key == "temp_cheap" else (float(cfg["temp_cheap"]) if cfg.get("temp_cheap") is not None else 22.0)
        lo = v if key == "indoor_min" else (float(cfg["indoor_min"]) if cfg.get("indoor_min") is not None else 19.0)
        hi = v if key == "indoor_max" else _effective_indoor_max(cfg)
        if key == "indoor_max" and hi < cheap + 1.0:
            raise HTTPException(400, f"Komforttaket måste vara minst {cheap + 1.0:g} °C (billigt-temperaturen {cheap:g} °C + 1 °C), annars slår överhettningsskyddet till hela tiden")
        if lo >= hi:
            raise HTTPException(400, f"Komfortgolvet ({lo:g} °C) måste vara lägre än komforttaket ({hi:g} °C)")
        if hi < cheap + 1.0:   # bara temp_cheap kan hamna här: taket lyfts med
            hi = cheap + 1.0
            extra["indoor_max"] = hi
            msg = f"Komforttaket höjdes till {hi:g} °C (billigt-temperaturen + 1 °C)"
    with ENGINE.begin() as c:
        c.execute(SETTING_UPDATES[key], {"v": v})
        for k, val in extra.items():
            c.execute(SETTING_UPDATES[k], {"v": val})
    print(f"⚙️ ewapp: {key} = {v}" + (f", {extra}" if extra else ""), flush=True)
    logact(request, f"Inställning: {key} = {v}" + (f" ({msg})" if msg else ""))
    out = {"ok": True, "value": v}
    if extra:
        out["values"] = extra
    if msg:
        out["msg"] = msg
    return out


# -- Laddschema ----------------------------------------------------------------------------------------------------------
@app.get("/api/schedule")
def get_schedule():
    out = {k: {d: {"enabled": False, "time": "07:00", "soc": 100} for d in range(7)} for k in CARS}
    with ENGINE.connect() as c:
        for car, day, t, soc, en in c.execute(text("SELECT car_id, day_of_week, target_time, target_soc, enabled FROM ev_charging_schedule")):
            if car in out and 0 <= day <= 6:
                out[car][day] = {"enabled": bool(en), "time": t.strftime("%H:%M"), "soc": int(soc)}
    return out


def save_schedule_row(car: str, day: int, t: str, enabled: bool, soc: int) -> None:
    """Ett laddschema (klar kl T, mål soc %, per veckodag och bil): används av appens schema OCH av Home Assistant (Familjetavlan) så att båda slår igenom i smartboxen."""
    with ENGINE.begin() as c:
        c.execute(text("""INSERT INTO ev_charging_schedule (car_id, day_of_week, target_time, enabled, target_soc, panic_mode) VALUES (:c, :d, :t, :e, :s, FALSE)
                          ON CONFLICT (car_id, day_of_week) DO UPDATE SET target_time = EXCLUDED.target_time, enabled = EXCLUDED.enabled, target_soc = EXCLUDED.target_soc"""),
                  {"c": car, "d": day, "t": t, "e": bool(enabled), "s": max(20, min(100, int(soc)))})
    set_override("force_ev_recalc", "true")                    # smartbox räknar om laddplanen direkt


@app.post("/api/car/{key}/trip")
async def car_trip(key: str, request: Request):
    """Resplan: engångsmål idag/imorgon med laddnivå (trip_plan.py). {"clear": true} tar bort den."""
    import trip_plan
    if key not in CARS:
        raise HTTPException(404, "Okänd bil")
    b = await request.json()
    if b.get("clear"):
        set_override(f"{key}_trip", "")
        logact(request, f"Resplan {key}: borttagen")
        return {"ok": True, "msg": "Resplanen är borttagen"}
    try:
        when = trip_plan.make(dt.datetime.now(tz()), intval(b.get("day")), str(b.get("time") or "07:00"), None)
    except (TypeError, ValueError):
        raise HTTPException(400, "Ogiltig tid")
    soc = max(20, min(100, intval(b.get("soc") or 80)))
    set_override(f"{key}_trip", trip_plan.encode(when, soc))
    logact(request, f"Resplan {key}: {when:%Y-%m-%d %H:%M} {soc} %")
    return {"ok": True, "msg": f"Klar {when:%d/%m %H:%M} med {soc} %", "trip": {"at": when.isoformat(), "soc": soc}}


@app.post("/api/schedule")
async def set_schedule(request: Request):
    b = await request.json()
    car = b.get("car")
    days = b.get("days") if isinstance(b.get("days"), list) else [b.get("day")]     # "days": flera dagar på en gång (#142)
    days = [intval(d) for d in days]
    if car not in CARS or not days or not all(0 <= d <= 6 for d in days):
        raise HTTPException(400, "Ogiltigt")
    t = str(b.get("time", "07:00"))
    try:
        dt.datetime.strptime(t, "%H:%M")
    except ValueError:
        raise HTTPException(400, "Ogiltig tid")
    soc = max(20, min(100, intval(b.get("soc") or 100)))
    for day in days:
        save_schedule_row(car, day, t, bool(b.get("enabled")), soc)
    logact(request, f"Schema {car} dag {','.join(str(d) for d in days)}: {'på' if b.get('enabled') else 'av'} {t} {soc} %")
    return {"ok": True}


@app.get("/api/schedule/climate")
def get_climate_schedule():
    """Kupévärme till ett klockslag (#233). Samma climate_schedule som motorn läser."""
    import settings
    import car_climate_schedule as cc
    saved = settings.get_climate_schedule(list(CARS))
    return {cid: cc.view(saved.get(cid), bool(spec.get("climate"))) for cid, spec in CARS.items()}


@app.post("/api/schedule/climate")
async def set_climate_schedule(request: Request):
    import settings
    import car_climate_schedule as cc
    b = await request.json()
    car = b.get("car")
    if car not in CARS:
        raise HTTPException(400, "Ogiltig bil")
    if not CARS[car].get("climate"):
        raise HTTPException(409, "Ingen värme vald för bilen - välj bilens klimatentitet i installationen")
    try:
        week = cc.normalize_week(b["week"]) if b.get("week") is not None else None      # två tider per dag (#598)
        first = next((s for day in (week or []) for s in day if s["enabled"]), None)
        row = cc.normalize(cc.week_enabled(week) if week is not None else b.get("enabled"),
                           first["time"] if first else b.get("time"), b.get("temp"), b.get("hold_min"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if not settings.save_climate_schedule_db(car, row["enabled"], row["time"], row["temp"], row["hold_min"], week):
        raise HTTPException(502, "Kunde inte spara värmeschemat")
    logact(request, f"Kupévärme {car}: {'på' if row['enabled'] else 'av'} {row['time']} {row['temp']} °C, håll {row['hold_min']} min")
    return {"ok": True, **row, "week": week if week is not None else cc.default_week(row["enabled"], row["time"])}


# -- Grafer ----------------------------------------------------------------------------------------------------------------
@app.get("/api/energyhistory")
def energyhistory(range: str = "24h"):
    """Historik-fliken: energisummor + effekt över tid (smartbox/energy_history.py, samma som webben)."""
    import energy_history
    with ENGINE.connect() as c:
        return energy_history.history_payload(c, range)


def _hidden_loads_payload(request: Request):
    """Samma insikt som webben (#1174). Kronor bara för ägaren."""
    import hidden_loads
    import nordpool
    nordpool.set_cost_settings_override(nordpool.cost_settings())
    try:
        with ENGINE.connect() as c:
            data = hidden_loads.payload(c, tz=tz(), price_fn=nordpool.full_buy_cost)
    finally:
        nordpool.set_cost_settings_override(None)
    if _role(request) != "owner":
        for key in ("step", "always_on"):
            row = data.get(key)
            if isinstance(row, dict):
                row["est_money_per_year"] = None
                row["money_per_year"] = None
    return data


@app.get("/api/hidden-loads")
def hidden_loads_api(request: Request):
    """Dolda laster på Historik (#1174): kliv mot utetemperatur och alltid-på.
    Bara läsning ur historiken, fungerar i skuggläge, styr ingenting."""
    return _hidden_loads_payload(request)


@app.post("/api/hidden-loads/marks")
async def hidden_loads_marks(request: Request):
    """Ägaren namnger eller avfärdar en insikt. Sparas lokalt, styr ingenting."""
    if _role(request) != "owner":
        raise HTTPException(403, "Det här kan bara administratören ändra")
    import hidden_loads
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "Ogiltig begäran")
    with ENGINE.begin() as c:
        marks = hidden_loads.write_marks(c, body)
    return {"ok": True, "marks": marks}


@app.get("/api/savings")
def savings_api(request: Request):
    """Hem-fliken: besparing Idag/7 dagar/Månad (read_services.py / savings.py, samma formel som webben).
    Bara för ägaren - familj och gäster ser inga kronor."""
    if _role(request) != "owner":
        return {"ok": False, "hidden": True}
    import contracts
    import core_read
    import read_services
    tz = read_services.local_tz()

    def local(now=None):
        with ENGINE.connect() as c:
            return read_services.compute_savings(c, now or dt.datetime.now(tz), include_days=True)
    base = core_read.serve("savings", "savings", local, plain=contracts.plain)
    battery = None
    with ENGINE.connect() as c:
        try:                                       # #398: mot batteriet i självförbrukningsläge (bara med husbatteri)
            bcfg = HC.battery_settings(HC.load_house_config(HOUSE_CONFIG_PATH))
            if bcfg.get("control") != "av":
                import battery_baseline
                battery = battery_baseline.periods(c, bcfg, dt.datetime.now(tz).date(), tz)
        except Exception as e:
            print(f"⚠️ Jämförelse mot självförbrukning: {e}")
            c.rollback()
    # Skugglägesrapporten (shadow_report.py) på Hem: beslutet efter 14 dygn
    # (simulering med intervall), sedan 30/60-rapporten - samma siffror som Sparat.
    report = None
    try:
        import shadow
        import shadow_report
        if shadow.active():
            per = shadow_report.ensure_period()
            daily = None
            if per["due_reached"]:
                with ENGINE.connect() as c:
                    daily = shadow_report.fetch_daily_kr(c, per["shadow_since_ts"])
            report = shadow_report.state(base.get("benefit"), daily_kr=daily)
    except Exception:
        report = None
    import electricity_support as _es
    _rule, _rule_err = _es.rule_or_error()
    # Exakt nästa steg (veckokoll punkt 3), samma räkning som webben.
    next_step = None
    try:
        import funnel
        import onboarding_status
        import planner_next_step
        next_step = onboarding_status.next_step(
            HC.load_house_config(HOUSE_CONFIG_PATH), ew_settings.load(),
            funnel_steps=(funnel._load().get("steps") or {}),
            planner_waiting=planner_next_step.due())
        if next_step and next_step.get("id") == "connect_planner":
            planner_next_step.mark_shown()
    except Exception:
        next_step = None
    # Auto-skarpt om 7 dagar (auto_sharp.py): nedräkningskortet på Hem,
    # samma persisterade tillstånd som webdashboarden visar.
    auto_sharp_state = None
    try:
        import auto_sharp
        auto_sharp_state = auto_sharp.public_state()
    except Exception:
        auto_sharp_state = None
    return {"ok": True, "today": base.get("today"), "periods": base.get("periods"),
            "money": base.get("money"), "shadow_report": report,
            "auto_sharp": auto_sharp_state,
            "next_step": next_step,
            "electricity_support_rule": _rule, "electricity_support_rule_error": _rule_err,
            "battery_vs_selfuse": battery, "benefit": base.get("benefit"),
            "hindsight": base.get("hindsight")}


@app.get("/api/why")
def why_api(request: Request):
    """Varför gjorde huset så här? Beslut per enhet + senaste växlingarna."""
    if _role(request) != "owner":
        return {"ok": False, "hidden": True}
    import read_services
    with ENGINE.connect() as c:
        return read_services.compute_why(c)


@app.get("/api/electricity-support-rule")
def electricity_support_rule_get(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import electricity_support as es
    rule, err = es.rule_or_error()
    return {"ok": True, "rule": rule, "error": err, "default": es.DEFAULT_RULE}


@app.post("/api/electricity-support-rule")
async def electricity_support_rule_set(request: Request):
    """Ägaren ändrar elstödsregeln (tröskel/tak/månader) utan ny release. Ogiltigt avvisas."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import electricity_support as es
    body = await request.json()
    if isinstance(body, dict) and body.get("reset"):
        ew_settings.update(**{es.SETTING_KEY: None})
        return {"ok": True, "rule": es.active_rule(), "msg": "Elstödsregeln är återställd till förslaget"}
    try:
        clean = es.validate_rule(body)
    except ValueError as e:
        raise HTTPException(400, str(e))
    ew_settings.update(**{es.SETTING_KEY: clean})
    return {"ok": True, "rule": clean, "msg": "Elstödsregeln är sparad"}


# ---- Lampgrupper (appens Inställningar → Lampor): samma konfig och regler som webbens lampmeny ----
def _lamp_owner(request: Request):
    import lamp_menu
    if (bad := lamp_menu.authorize(_role(request))) is not None:
        raise HTTPException(*bad)
    return lamp_menu


@app.get("/api/lamp-menu")
def lamp_menu_get(request: Request):
    """Oregistrerad ägare ser sina grupper men kan inte ändra dem."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import lamp_menu
    import portal_signup
    return {"ok": True, "entitled": portal_signup.state()["entitled"], "config": lamp_menu.load()}


@app.get("/api/lamp-menu/entities")
def lamp_menu_entities(request: Request):
    lamp_menu = _lamp_owner(request)
    import discovery
    return {"ok": True, **lamp_menu.choices(discovery.read_all_entities())}


@app.post("/api/lamp-menu")
async def lamp_menu_save(request: Request):
    lamp_menu = _lamp_owner(request)
    body = await request.json()
    try:
        return {"ok": True, "config": lamp_menu.save((body or {}).get("config"))}
    except lamp_menu.LampError as e:
        raise HTTPException(400, str(e))


@app.post("/api/shadow-report/dismiss")
def shadow_report_dismiss(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan klicka bort rapporten")
    import shadow_report
    return {"ok": True, **shadow_report.dismiss()}


@app.post("/api/shadow-report/extend")
def shadow_report_extend(request: Request):
    """'Stanna i skuggläge 14 dygn till' från mobilen: samma utgångsdatum
    som webben flyttas fram, beslutet återkommer då."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan förlänga skuggläget")
    import shadow_report
    return {"ok": True, **shadow_report.extend()}


@app.post("/api/auto-sharp/opt-out")
def auto_sharp_opt_out(request: Request):
    """'Stanna i skuggläge' i nedräkningskortet (auto_sharp.py):
    permanent opt-out, samma tillstånd som webben."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan stanna i skuggläge")
    import auto_sharp
    return {"ok": True, **auto_sharp.opt_out("ewapp")}


@app.post("/api/auto-sharp/activate-now")
def auto_sharp_activate_now(request: Request):
    """'Slå på skarpt nu' i nedräkningskortet: motorn kör
    provskrivning + påslag vid nästa tick om kraven håller
    (appen har ingen egen verifieringsväg att kringgå)."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan starta skarp styrning")
    import auto_sharp
    return {"ok": True, **auto_sharp.request_activate()}


@app.get("/api/plan")
def plan_api():
    """Hem- och Plan-fliken: planen framåt i klartext (smartbox/plan_brief.py, samma som webben). Räknas i smartbox/plan_service.py, och kan läsas från
    Core-API:t i stället (steg 6b: EW_CORE_READ_PLAN=shadow|on, av som standard, med den gamla vägen som reserv)."""
    import contracts
    import core_read
    import plan_service

    def local(now=None):
        with ENGINE.connect() as c:
            return plan_service.compute(c, now)
    out = {"ok": True, **core_read.serve("plan", "plan", local, plain=contracts.plain)}
    try:                       # #1119: premiumplaneringens ärliga läge, samma som webben
        import planner_status
        import shadow
        out["planner_cloud"] = planner_status.cloud_status(
            ew_settings.get if ew_settings else (lambda k, d=None: d),
            shadow_house=shadow.active())
    except Exception:
        out["planner_cloud"] = None
    return out


@app.get("/api/journal")
def journal_api(request: Request, hours: float = 6, lvl: str = "", q: str = ""):
    """Installationens logg (smartbox/ew_journal.py) - bara ägaren."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan läsa loggen")
    import ew_journal
    with ENGINE.connect() as c:
        return {"ok": True, "rows": ew_journal.read(c, since_h=max(0.1, min(hours, 336)), lvl=lvl or None, q=q.strip() or None, limit=300)}


@app.post("/api/support/send")
async def support_send(request: Request):
    """Skicka felrapport (Emil 2026-12-21, bygger på #559): samma flöde
    som WD/Homey — frivilligt meddelande + kontakt, felkontext från
    felstället, sanerad logg (2 dygn) bara med ägarens kryss, EW-kod
    som kvitto. Bara ägaren."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan skicka loggen")
    import ew_journal
    import telemetry
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    try:
        hc = HC.load_house_config(HOUSE_CONFIG_PATH)
    except Exception:
        hc = {}
    try:
        text = ""
        if body.get("include_log", True):
            with ENGINE.connect() as c:
                text = ew_journal.export_text(c, 2)
        ref = telemetry.send_support_bundle(
            text, hc, message=str(body.get("message") or "")[:2000],
            contact=str(body.get("contact") or "")[:200],
            context=str(body.get("context") or "")[:1000], source="app")
        return {"ok": True, "ref": ref}
    except Exception:
        raise HTTPException(502, "Kunde inte skicka felrapporten") from None


@app.get("/api/support/log-text")
def support_log_text(request: Request):
    """Kopiera logg-fallbacken: exakt den sanerade text felrapporten
    skulle ha skickat. Bara ägaren."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan läsa loggen")
    import ew_journal
    import telemetry
    try:
        hc = HC.load_house_config(HOUSE_CONFIG_PATH)
    except Exception:
        hc = {}
    with ENGINE.connect() as c:
        text = ew_journal.export_text(c, 2)
    return {"ok": True, "text": telemetry.scrub_support_text(text, hc)}


@app.get("/api/support-approval")
def support_approval_get(request: Request):
    """#559: om en begärd fullständig logg ska fråga ägaren, och om en begäran väntar."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan se det här")
    import support_bundle
    return {"ok": True, "approval_required": support_bundle.approval_required(), "pending": support_bundle.pending()}


@app.post("/api/support-approval")
async def support_approval_set(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan ändra det här")
    import support_bundle
    body = await request.json()
    support_bundle.set_approval_required(bool(body.get("approval_required")))
    return {"ok": True, "approval_required": support_bundle.approval_required(), "pending": support_bundle.pending()}


@app.post("/api/support/request")
async def support_request_answer(request: Request):
    """Ägaren skickar eller avvisar en begärd fullständig logg. Avvisa skickar ingen text."""
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan svara på begäran")
    import telemetry
    body = await request.json()
    try:
        hc = HC.load_house_config(HOUSE_CONFIG_PATH)
    except Exception:
        hc = {}
    try:
        return telemetry.answer_log_request(hc, str(body.get("decision") or ""))
    # Fasta texter: undantagets egen text skickas aldrig till klienten (CodeQL py/stack-trace-exposure).
    except telemetry.NoPendingLogRequest:
        raise HTTPException(409, "Ingen begäran väntar") from None
    except telemetry.InvalidLogDecision:
        raise HTTPException(409, "Ogiltigt svar") from None
    except Exception:
        raise HTTPException(502, "Kunde inte svara på begäran") from None


# ---- Veckobrevet (news_signup.py): valfri anmälan med e-post, bara ägaren ----
@app.get("/api/news/issues")
def news_issues(request: Request, lang: str = "sv"):
    """Fliken Nyheter: de utskickade veckobreven. Publikt innehåll, så alla inloggade roller får se det."""
    if not _ok(request):
        raise HTTPException(401, "Inte inloggad")
    import news_feed
    return {"ok": True, "issues": news_feed.issues(lang)}


@app.get("/api/news")
def news_state(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import news_signup
    return {"ok": True, **news_signup.state(refresh=True)}


@app.post("/api/news/subscribe")
async def news_subscribe(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import news_signup
    body = await request.json()
    try:
        return {"ok": True, **news_signup.subscribe((body or {}).get("email"), (body or {}).get("lang"))}
    except news_signup.NewsError as e:
        raise HTTPException(400, news_signup.public_error_message(e)) from None


@app.post("/api/news/cancel")
def news_cancel(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import news_signup
    try:
        return {"ok": True, **news_signup.cancel()}
    except news_signup.NewsError as e:
        raise HTTPException(502, news_signup.public_error_message(e)) from None


@app.post("/api/news/dismiss")
def news_dismiss(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren")
    import news_signup
    return {"ok": True, **news_signup.dismiss()}


@app.get("/api/journal/download")
def journal_download(request: Request, days: float = 2):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan läsa loggen")
    import ew_journal
    with ENGINE.connect() as c:
        body = ew_journal.export_text(c, days)
    return Response(content=body, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=energywizard-logg-{dt.datetime.now(tz()).strftime('%Y%m%d-%H%M')}.txt"})


@app.get("/api/notify-prefs")
def notify_prefs_get():
    import notify_prefs
    return {"ok": True, "categories": notify_prefs.listing()}


@app.post("/api/notify-prefs")
async def notify_prefs_set(request: Request):
    if _role(request) != "owner":
        raise HTTPException(403, "Bara ägaren kan ändra notiserna")
    import notify_prefs
    on = (await request.json()).get("on") or {}
    off = [k for k in notify_prefs.KEYS if on.get(k) is False or (k not in on and k in notify_prefs.disabled())]
    notify_prefs.set_disabled(off)
    return {"ok": True, "categories": notify_prefs.listing()}


@app.get("/api/planclock")
def planclock_api():
    """Den dragbara planklockan: en rad per kvart 24 h framåt (read_services.py / plan_clock.py, samma som webben)."""
    import read_services
    with ENGINE.connect() as c:
        return read_services.compute_planclock(c, cars=[{"id": k, "name": v["name"]} for k, v in CARS.items()])


@app.get("/ew_common.js")
def ew_common_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "ew_common.js"),
                            "application/javascript")


@app.get("/planclock.js")
def planclock_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "planclock.js"),
                            "application/javascript")


@app.get("/journal.js")
def journal_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "journal.js"),
                            "application/javascript")


@app.get("/driver_catalog.js")
def driver_catalog_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "driver_catalog.js"),
                            "application/javascript")


@app.get("/ai_gateway.js")
def ai_gateway_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "ai_gateway.js"),
                            "application/javascript")


@app.get("/ai_assistant.js")
def ai_assistant_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "ai_assistant.js"),
                            "application/javascript")


@app.get("/liveflow.js")
def liveflow_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "liveflow.js"),
                            "application/javascript")


@app.get("/planskyline.js")
def planskyline_js(request: Request):
    import plan_clock
    return _static_response(request, os.path.join(os.path.dirname(plan_clock.__file__), "static", "planskyline.js"),
                            "application/javascript")


@app.get("/api/timeline")
def timeline_api():
    """Historik → Elpris: uppmätt 24 h bakåt och elpriserna framåt så långt leverantören har publicerat."""
    import live_flow
    import timeline
    try:
        cars, has_spa, has_heat = live_flow.house_parts(HC.load_house_config(HOUSE_CONFIG_PATH))
    except Exception:
        cars, has_spa, has_heat = None, None, None
    with ENGINE.connect() as c:
        return timeline.load(c, cars=cars, has_spa=has_spa, has_heat=has_heat)


@app.get("/api/history")
def history(hours: int = 24):
    hours = max(6, min(hours, 72))
    with ENGINE.connect() as c:
        rows = c.execute(text("""SELECT date_trunc('hour', timestamp) h, avg(house_consumption_w), avg(indoor_temp), avg(outdoor_temp), avg(price), avg(ev_power_kw + COALESCE(ev_carport_power_kw, 0)), avg(pv_power_w), avg(avg_w_tot), avg(spa_power_w), avg(power_oven_w), avg(power_computer_w)
                                 FROM sensor_log WHERE timestamp >= NOW() - make_interval(hours => :n) GROUP BY 1 ORDER BY 1"""), {"n": hours}).fetchall()
    f = lambda x, d=1: None if x is None else round(float(x), d)
    kw = lambda x: f(float(x or 0) / 1000.0, 2)
    return {"t": [r[0].astimezone(tz()).strftime("%H") for r in rows], "total_kw": [kw(r[1]) for r in rows], "indoor": [f(r[2]) for r in rows], "outdoor": [f(r[3]) for r in rows],
            "price": [f(r[4], 2) for r in rows], "ev_kw": [f(r[5], 2) for r in rows], "solar_kw": [kw(r[6]) for r in rows], "pump_kw": [kw(r[7]) for r in rows], "spa_kw": [kw(r[8]) for r in rows],
            "oven_kw": [kw(r[9]) for r in rows], "computer_kw": [kw(r[10]) for r in rows]}


GROUPS = [("Batteri & laddning", ("battery", "charg", "energy", "soc", "state_of_charge", "plugged", "range", "charge_time", "scheduled_charging", "charge_limit", "charge_port")), ("Klimat & temperatur", ("climate", "temperature", "heated", "overheat", "hvac")),
          ("Plats", ("location", "tracker", "arrival", "destination", "distance_to")), ("Lås & luckor", ("lock", "frunk", "trunk", "door", "window", "valet", "sentry", "charger_door")),
          ("Körning & däck", ("odometer", "tpms", "shift", "parking", "speed", "trip", "efficiency", "user_present", "daily", "monthly")), ("System", ("update", "polling", "asleep", "online", "last_", "data_last"))]
_DEV_ENTS: dict = {}


def _car_device_entities(car: str) -> list:
    """Alla entiteter på bilens enhet i Home Assistant (samma enhet som bilens batterisensor) - inga namnprefix."""
    hit = _DEV_ENTS.get(car)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    soc = CARS[car]["soc"] or CARS[car]["climate"]
    ents = []
    if soc:
        try:
            r = requests.post(f"{H._BASE}/template", headers=H._HEADERS, verify=False, timeout=8,
                              json={"template": "{{ device_entities(device_id('%s')) | tojson }}" % soc})
            r.raise_for_status()
            ents = json.loads(r.text)
        except Exception as e:
            print(f"⚠️ Bilens entiteter ({car}): {e}", flush=True)
    _DEV_ENTS[car] = (time.time(), ents)
    return ents


def _group(eid: str) -> str:
    n = eid.split(".", 1)[1]
    for g, keys in GROUPS:
        if any(k in n for k in keys):
            return g
    return "Övrigt"


@app.get("/api/car/{car}/entities")
def car_entities(car: str):
    """Alla Home Assistant-entiteter för en bil, grupperade, med validering (giltigt värde + färskhet). Visas bara på begäran (Alla data); nyckeltal på första sidan kommer ur de validerade."""
    if car not in CARS:
        raise HTTPException(404, "Okänd bil")
    st = states()
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    dev_ents = set(_car_device_entities(car))
    for eid, s_ in st.items():
        dom, name = eid.split(".", 1)
        if dom not in ("sensor", "binary_sensor", "switch", "button", "lock", "cover", "climate", "number", "select", "device_tracker", "update") or eid not in dev_ents:
            continue
        try:
            age = (now - dt.datetime.fromisoformat(s_["last_updated"].replace("Z", "+00:00"))).total_seconds() / 3600
        except Exception:
            age = None
        state = s_["state"]
        valid = state not in ("unavailable",) and not (state == "unknown" and dom not in ("button", "update"))
        stale = dom == "sensor" and age is not None and age > 24
        rows.append({"id": eid, "name": (s_["attributes"].get("friendly_name") or eid), "state": state if len(state) < 40 else state[:38] + "…", "unit": s_["attributes"].get("unit_of_measurement") or "", "valid": bool(valid and not stale),
                     "why": "otillgänglig" if state == "unavailable" else ("inte uppdaterad på " + str(round(age)) + " h" if stale else ("okänt värde" if not valid else "")), "group": _group(eid), "age_h": None if age is None else round(age, 1)})
    rows.sort(key=lambda r: (r["group"], r["name"]))
    return {"car": car, "rows": rows, "valid": sum(1 for r in rows if r["valid"]), "total": len(rows), "buttons": list(CARS[car]["buttons"])}


@app.post("/api/car/{car}/press")
async def car_press(car: str, request: Request):
    """Bilens knappar (blinka, tuta, väck, uppdatera data, start laddning i bilen). Fjärrstart/övrigt kräver inte lösenord; lås/luckor har egen spärr."""
    if car not in CARS:
        raise HTTPException(404, "Okänd bil")
    which = (await request.json()).get("button")
    ent = CARS[car]["buttons"].get(which)
    if not ent:
        raise HTTPException(400, "Okänd knapp")
    try:
        _ha_call("button", "press", ent)
    except Exception as e:
        raise HTTPException(502, "Bilen svarade inte (den kan sova – försök igen om en stund)")
    print(f"🔘 {car} {which}", flush=True)
    return {"ok": True, "msg": {"flash": "Blinkar", "horn": "Tutar", "wake": "Väcker bilen", "refresh": "Uppdaterar bilens data", "start_charge": "Startar laddning i bilen"}[which]}


def _version() -> str:
    """Innehållshash av ALLT statiskt appen laddar (egen static/, delade skript
    och ordlistorna i smartbox/i18n/). Den är ?v=-parametern i index och
    /api/version: ändras någon fil ändras hashen, så immutable-cachen nedan
    kan aldrig servera gammal kod under en ny URL."""
    h = hashlib.sha256()
    roots = ["static"]
    try:
        sb = os.path.dirname(os.path.abspath(H.__file__))
        roots += [os.path.join(sb, "static"), os.path.join(sb, "i18n")]
    except Exception:
        pass
    for root in roots:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for name in names:
            if not name.endswith((".js", ".css", ".html", ".json", ".webmanifest")):
                continue
            try:
                with open(os.path.join(root, name), "rb") as f:
                    h.update(name.encode())
                    h.update(f.read())
            except OSError:
                pass
    return h.hexdigest()[:10]


VERSION = _version()


@app.get("/api/version")
def version():
    return {"v": VERSION}


# -- Energi: sol, nät, exportbegränsning, effekttoppar ------------------------------------------------------------------------
SE_STATUS = {"I_STATUS_OFF": "Avstängd", "I_STATUS_SLEEPING": "Vilar (natt)", "I_STATUS_WAKEUP": "Startar", "I_STATUS_MPPT": "Producerar", "I_STATUS_THROTTLED": "Begränsad", "I_STATUS_SHUTTING_DOWN": "Stänger av", "I_STATUS_FAULT": "Fel", "I_STATUS_STANDBY": "Standby"}


def month_peaks() -> list:
    """De tre högsta timmedelvärdena av husets effekt den här månaden (kW, tid)."""
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("""SELECT h, p FROM (SELECT date_trunc('hour', timestamp) h, avg(avg_w_tot) p FROM sensor_log WHERE timestamp >= date_trunc('month', NOW()) GROUP BY 1) t ORDER BY p DESC LIMIT 3""")).fetchall()
        return [{"kw": round(float(p) / 1000.0, 1), "t": h.astimezone(tz()).strftime("%d/%m %H:%M")} for h, p in rows]
    except Exception:
        return []


def insights(st: dict, ov: dict, pr: dict) -> list:
    """Det som är intressant just nu, på vanlig svenska: elpris och billigaste fönstret, vad AI:n faktiskt gör, planerad laddning, sol och besparing. Rader som bara säger att något är avstängt tas inte med."""
    out = []
    import nordpool
    symbol = nordpool.cost_settings()["symbol"]
    hrs = pr.get("hours") or []
    if pr.get("now") is not None:
        t = f"Elpriset är {pr['now']:.2f} {symbol}/kWh ({pr.get('level') or '–'})."
        fut = [h for h in hrs if not h["now"]]
        if fut and len(hrs) >= 4:
            m = min(fut, key=lambda h: h["p"])
            i = fut.index(m)
            j = i
            while j + 1 < len(fut) and fut[j + 1]["p"] <= m["p"] + 0.08:
                j += 1
            t += f" Billigast {m['t']}–{(int(fut[j]['t']) + 1) % 24:02d} ({m['p']:.2f} {symbol})." if m["p"] < pr["now"] else " Det blir inte billigare de närmaste timmarna."
        out.append({"i": "⚡", "t": t})
    log = val(st, "sensor.smartbox_beslut") or ""
    try:
        with ENGINE.connect() as c:
            log = c.execute(text("SELECT ai_action_log FROM sensor_log WHERE ai_action_log IS NOT NULL ORDER BY timestamp DESC LIMIT 1")).scalar() or log
    except Exception:
        pass
    ai = []
    for blk in str(log).split("\n\n"):
        b = blk.strip()
        if not b or any(k in b for k in ("inaktiverat av", "Normaldrift", "Skyddar ej")):
            continue
        b = re.sub(r"^\S+\s*Prio [\d.]+ \([^)]*\):\s*", "", b)
        b = re.sub(r"^\S+\s*Grundläge:\s*", "", b)
        ai.append(b[:110])
    for b in ai[:2]:
        out.append({"i": "🤖", "t": b})
    for key in CARS:
        c = CARS[key]
        seg = plan_segments(key, num(st, c["soc"]), c["cap_kwh"])
        if seg:
            g = seg[0]
            out.append({"i": "🔌", "t": f"{c['name'].split()[0]} laddas {g['day']} {g['start']}–{g['end']}" + (f" ({g['soc0']}→{g['soc1']} %)" if g.get("soc0") is not None else "") + "."})
            break
    sol = num(st, "sensor.smartbox_solprognos")
    today = first_num(st, SOLAR["today"])
    ev_sun = num(st, "sensor.smartbox_elbil_solel")
    if today is not None or sol is not None:
        t = (f"Solen har gett {today:.0f} kWh idag" if today is not None else "Sol") + (f", prognos nu {sol / 1000:.1f} kW" if sol is not None else "")
        if ev_sun:
            t += f". Elbilarna har laddats {ev_sun:.0f} kWh på solel"
        out.append({"i": "☀️", "t": t + "."})
    sv = num(st, "sensor.smartbox_besparing_idag")
    if sv is not None and sv > 0.5:
        out.append({"i": "💰", "t": f"EnergyWizard har sparat {sv:.1f} {symbol} idag jämfört med ett vanligt hushåll utan styrning (inkl. moms)."})
    return out[:5]


def safe_insights(st, ov, pr):
    try:
        return insights(st, ov, pr)
    except Exception as e:                                   # ett fel i de dagliga tipsen får aldrig fälla hela energisidan
        print(f"⚠️ insights: {e}", flush=True)
        return []


@app.get("/api/energy")
def energy():
    import nordpool

    st = states()
    ov = overrides()
    pr = prices()
    raw_lim = val(st, SOLAR["limit"]) if SOLAR["limit"] else None
    # Motorns egna loggade värden (från vilken soldrivrutin som helst) - reserv när solentiteterna saknas
    # (märken som läses via Modbus eller tjänsteanrop i stället för entiteter).
    now_items, sl, house, battery = [], {}, None, None
    spot_price, total_purchase_price = None, None
    try:
        with ENGINE.connect() as c:
            r = c.execute(text("SELECT decision_summary, pv_power_w, solar_limit_pct, solar_today_kwh, indoor_temp, target_room_temp, "
                               "water_temp, active_mode, compressor_running, battery_power_w, battery_soc, price, timestamp FROM sensor_log "
                               "WHERE timestamp > now() - interval '10 minutes' ORDER BY timestamp DESC LIMIT 1")).fetchone()
        if r:
            now_items = json.loads(r[0]) if r[0] else []
            sl = {"w": r[1], "limit": r[2], "today": r[3]}
            # Hemskärmens rutor (2026-11-06): inne, värmepump, varmvatten och husbatteri ur motorns senaste minut
            fl = lambda v: None if v is None else round(float(v), 1)
            house = {"inside": fl(r[4]), "target": fl(r[5]), "water": fl(r[6]), "mode": r[7],
                     "running": None if r[8] is None else bool(float(r[8]))}
            if r[9] is not None or r[10] is not None:
                battery = {"w": None if r[9] is None else round(float(r[9])), "soc": None if r[10] is None else round(float(r[10]))}
            if r[11] is not None:
                spot_price = float(r[11])
                total_purchase_price = nordpool.full_buy_cost(spot_price, r[12])
    except Exception:
        pass
    fb = lambda v, k: v if v is not None else (float(sl[k]) if sl.get(k) is not None else None)
    return {"ok": True, "now": now_items,
            "solar": {"w": fb(first_num(st, SOLAR["pv"]), "w"), "today_kwh": fb(first_num(st, SOLAR["today"]), "today"), "forecast_w": num(st, "sensor.smartbox_solprognos"), "status": (lambda v: SE_STATUS.get(v, v))(next((val(st, e) for e in SOLAR["status"] if val(st, e) is not None), None)),
                      "limit_pct": fb(None if raw_lim is None else num(st, SOLAR["limit"]), "limit"), "ai_limit": str(ov.get("ai_solar_limit_active", "false")).lower() == "true",
                      "can_limit": SOLAR.get("can_limit", False), "export_price_floor": float(ov.get("solar_export_price_limit", -1.0) or -1.0), "notify": str(ov.get("notify_solar_limit", "true")).lower() == "true"},
            "grid": {"net_w": net_now(), "price": pr.get("now"), "level": pr.get("level"),
                     "spot_price": spot_price, "total_purchase_price": total_purchase_price},
            "peaks": month_peaks(), "today_kwh": num(st, "sensor.smartbox_forbrukning_idag"), "saving_today": num(st, "sensor.smartbox_besparing_idag"), "decision": val(st, "sensor.smartbox_beslut"),
            "solar_ev_kwh": num(st, "sensor.smartbox_elbil_solel"), "insights": safe_insights(st, ov, pr), "log": val(st, "sensor.smartbox_beslut"),
            "alerts": control_alerts(ov), "house": house,
            "battery": battery and {**battery, "control": battery_control_mode(), "topup_target": intval(ov.get("battery_topup_target")) or None,
                                    "full_charge": _full_charge_status(ov),
                                    "plan": battery_plan_view(battery.get("soc"))}}


def _full_charge_status(ov: dict) -> dict:
    try:
        status = json.loads(ov.get("battery_full_charge") or "{}") or {}
    except (TypeError, ValueError):
        status = {}
    interval = ew_settings.get("battery_full_charge_interval_days") if ew_settings else None
    if interval is None:
        try:
            interval = HC.battery_settings(
                HC.load_house_config(HOUSE_CONFIG_PATH)).get("full_charge_interval_days", 0)
        except Exception:
            interval = 0
    return {"interval_days": interval, "state": status.get("state"),
            "text": status.get("text") or "", "target_soc": status.get("target_soc"),
            "last_full_at": status.get("last_full_at"),
            "next_due_at": status.get("next_due_at"),
            "next_attempt_at": status.get("next_attempt_at")}


def control_alerts(ov: dict) -> list:
    """Enheter som inte gör det EnergyWizard säger åt dem (smartbox/control_alerts.py, samma som webben)."""
    import control_alerts as _ca
    return _ca.build(ov)


@app.post("/api/energy/{what}")
async def energy_action(what: str, request: Request):
    v = (await request.json()).get("value")
    logact(request, f"Energi: {what} → {v}")
    if what == "limit":
        pct = max(0, min(100, intval(v)))
        auto = str(overrides().get("solar_auto_export", "true")).lower() != "false"
        with ENGINE.connect() as c:
            r = c.execute(text("SELECT price FROM sensor_log WHERE price IS NOT NULL ORDER BY timestamp DESC LIMIT 1")).first()
        price = r[0] if r else None
        if auto and price is not None and float(price) < 0:
            raise HTTPException(409, "Automatiken styr exportgränsen just nu (minuspris). Stäng av automatiken för att styra själv.")
        drv = SOLAR["driver"]
        if drv is None or not drv.supports_curtailment():
            raise HTTPException(409, "Solcellerna i installationen går inte att begränsa")
        if not drv.set_export_limit_pct(pct):
            raise HTTPException(502, "Växelriktaren svarade inte")
        return {"ok": True, "msg": f"Exportgräns satt till {pct} %"}
    if what == "floor":
        f = round(max(-1.0, min(5.0, float(v))), 2)
        set_override("solar_export_price_limit", str(f))
        import nordpool
        return {"ok": True, "msg": f"Begränsar export under {f:.2f} {nordpool.cost_settings()['symbol']}/kWh"}
    if what == "auto":
        set_override("solar_auto_export", "true" if v else "false")
        return {"ok": True, "msg": "Automatisk exportstyrning " + ("på" if v else "av")}
    if what == "notify":
        set_override("notify_solar_limit", "true" if v else "false")
        return {"ok": True, "msg": "Avisering " + ("på" if v else "av")}
    raise HTTPException(404, "Okänd åtgärd")


@app.get("/api/rooms")
def rooms():
    """Rummen = de valda innegivarna, live ur HA (homeassistant.room_temps) - inga fasta rum i koden."""
    try:
        with ENGINE.connect() as c:
            hum = c.execute(text("SELECT indoor_humidity FROM sensor_log ORDER BY timestamp DESC LIMIT 1")).scalar()
    except Exception:
        hum = None
    return {"rows": H.room_temps(), "humidity": None if hum is None else round(float(hum)), "ts": dt.datetime.now(tz()).strftime("%H:%M")}


# -- Hälsning, väder och dagens peppord ----------------------------------------------------------------------------------------
COND = {"clear-night": "Klart", "cloudy": "Molnigt", "fog": "Dimma", "hail": "Hagel", "lightning": "Åska", "lightning-rainy": "Åska och regn", "partlycloudy": "Halvklart", "pouring": "Spöregn", "rainy": "Regn", "snowy": "Snö",
        "snowy-rainy": "Snöblandat regn", "sunny": "Soligt", "windy": "Blåsigt", "windy-variant": "Blåsigt", "exceptional": "Extremt väder"}
# Namn och personliga peppfraser är husets egna (ew_settings "names" och "pep": {användare: {"sv": [...], "en": [...]}})
# - inget i koden. Utan egna fraser: ordspråk och dagsaktuella kommentarer.
def _names() -> dict:
    n = (ew_settings.get("names") if ew_settings else None) or {}
    return n if isinstance(n, dict) else {}


def _pep(user, lang) -> list:
    p = ((ew_settings.get("pep") if ew_settings else None) or {}).get(user or "") or {}
    v = p.get(lang) if isinstance(p, dict) else None
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def _family_user():
    return next((u for u, r in EXTRA_ROLES.items() if r == "family"), "familj")


PROVERBS = ["Det som inte dödar dig gör dig starkare – men dyr el gör dig bara fattigare.", "Borta bra men hemma bäst.", "Den som väntar på något gott väntar ofta på billig el.", "Ordning och reda ger laddade batterier.",
            "Små steg varje dag tar en långt.", "Gör det du kan, med det du har, där du är.", "Lyckan ler mot den som laddar på natten.", "Bättre en sparad kilowattimme än tio planerade."]


COND_EN = {"clear-night": "Clear", "cloudy": "Cloudy", "fog": "Fog", "hail": "Hail", "lightning": "Thunder", "lightning-rainy": "Thunder and rain", "partlycloudy": "Partly cloudy", "pouring": "Pouring rain", "rainy": "Rain", "snowy": "Snow",
           "snowy-rainy": "Sleet", "sunny": "Sunny", "windy": "Windy", "windy-variant": "Windy", "exceptional": "Extreme weather"}
PROVERBS_EN = ["What doesn't kill you makes you stronger – but expensive electricity just makes you poorer.", "Away is good but home is best.", "Those who wait for something good often wait for cheap electricity.", "Order and tidiness give charged batteries.",
               "Small steps every day take you far.", "Do what you can, with what you have, where you are.", "Luck smiles on those who charge at night.", "Better one saved kilowatt hour than ten planned."]


def pump_outdoor(max_age_min: int = 15):
    """Pumpens egen utegivare (senaste raden i sensor_log), None om den saknas eller är äldre än max_age_min."""
    try:
        with ENGINE.connect() as c:
            r = c.execute(text("SELECT outdoor_temp FROM sensor_log WHERE outdoor_temp IS NOT NULL AND timestamp > NOW() - make_interval(mins => :m) ORDER BY timestamp DESC LIMIT 1"), {"m": max_age_min}).first()
        return float(r[0]) if r else None
    except Exception:
        return None


def _deg(v) -> str:
    """Grader utan decimal, aldrig "-0°": f"{-0.3:.0f}" ger "-0" (minustecken på en nolla), round() ger 0. Används för väder- och bilradens temperaturer."""
    return f"{round(float(v))}°"


def _display_name(user, role=None, en=False) -> str:
    """Hälsningens namn (nattloop 2026-12-17: Anton fick "Hej, du!").
    names kan vara nycklat på användaren, på "owner" (ägaren innan ett eget
    konto lades till, t.ex. odlan) eller med annan versalisering. Saknas
    namn används användarnamnet — aldrig "du" för en känd användare."""
    names = _names()
    lowered = {str(k).lower(): v for k, v in names.items() if isinstance(v, str) and v.strip()}
    u = str(user or "").strip()
    if u.lower() in lowered:
        return lowered[u.lower()]
    if role == "owner" and "owner" in lowered:
        return lowered["owner"]
    if role == "guest" or u.lower() in ("gäst", "guest"):
        return "guest" if en else "gäst"
    if u and u.lower() not in ("owner", "familj", "family"):
        return u[:1].upper() + u[1:]
    return "you" if en else "du"


def _forecast_for_day(forecast, today):
    """Dagens post ur HA:s dygnsprognos. forecast[0] är inte alltid idag
    (på kvällen/natten kan första posten vara imorgon) — då visades fel
    väderspann. Poster utan datum: första, som förut. Daterade poster som
    ingen matchar idag: None (inget spann hellre än fel spann)."""
    rows = [f for f in (forecast or []) if isinstance(f, dict)]
    if not rows:
        return None
    dated = []
    for f in rows:
        raw = str(f.get("datetime") or "")
        try:
            parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00")) if raw else None
            day = (parsed.astimezone(tz()).date() if parsed.tzinfo else parsed.date()) if parsed else None
        except ValueError:
            day = None
        if day is not None:
            dated.append((day, f))
    if not dated:
        return rows[0]
    return next((f for day, f in dated if day == today), None)


def _wind_ms(wa: dict):
    """Vind i m/s ur HA:s väderattribut. Enheten står i wind_speed_unit
    (m/s, km/h eller mph beroende på HA-inställning) — att alltid dela
    med 3,6 gav fel vind där enheten redan var m/s."""
    v = wa.get("wind_speed")
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    unit = str(wa.get("wind_speed_unit") or "km/h").strip().lower()
    if unit in ("m/s", "ms", "mps"):
        return v
    if unit in ("mph", "mi/h"):
        return v * 0.44704
    return v / 3.6          # km/h (HA:s standard) och okänd enhet


def forecast_today(st: dict):
    we = weather_entity(st)
    if not we:
        return None, None, None
    try:
        r = requests.post(f"{H._BASE}/services/weather/get_forecasts?return_response", headers=H._HEADERS, json={"entity_id": we, "type": "daily"}, timeout=8, verify=False)
        f = _forecast_for_day(r.json()["service_response"][we]["forecast"],
                              dt.datetime.now(tz()).date())
        if not f:
            return None, None, None
        hi, lo = f.get("temperature"), f.get("templow")
        if hi is not None and lo is not None and float(lo) > float(hi):
            hi, lo = lo, hi          # spannet visas alltid lägst–högst
        return hi, lo, f.get("precipitation")
    except Exception:
        return None, None, None


@app.get("/api/greeting")
def greeting(request: Request):
    role, user = _session(request)
    if role == "owner" and request.query_params.get("as") == "family":      # ägarens förhandsvisning av familjens vy
        role, user = "family", _family_user()
    elif role == "owner" and request.query_params.get("as") == "guest":
        role, user = "guest", "gäst"
    now = dt.datetime.now(tz())
    en = request.query_params.get("lang") == "en"
    name = _display_name(user, role, en)
    part = ("Good night" if now.hour < 5 else "Good morning" if now.hour < 10 else "Hello" if now.hour < 17 else "Good evening") if en else ("God natt" if now.hour < 5 else "God morgon" if now.hour < 10 else "Hej" if now.hour < 17 else "God kväll")
    st = states()
    w = st.get(weather_entity(st) or "") or {}
    wa = w.get("attributes", {})
    hi, lo, rain = forecast_today(st)
    _cond = (COND_EN if en else COND).get(w.get("state"))
    bits = [_cond] if _cond else []  # unavailable/unknown visas aldrig rakt ut (genomlysning 2026-12-17)
    _po = pump_outdoor()                      # pumpens utegivare går före väderentitetens siffra
    _tnow = _po if _po is not None else wa.get("temperature")
    if _tnow is not None:
        bits.append(_deg(_tnow) + (f" ({round(float(lo))}–{_deg(hi)})" if hi is not None and lo is not None else ""))
    _wind = _wind_ms(wa)
    if _wind is not None:
        bits.append(f"{'wind' if en else 'vind'} {_wind:.0f} m/s")
    if rain:
        bits.append(f"{'rain' if en else 'regn'} {rain:.0f} mm")
    pool = (_pep(user, "en") + PROVERBS_EN) if en else (_pep(user, "sv") + PROVERBS)
    pr = prices()
    net = net_now()
    data_quips = []
    if net is not None and net < -500:
        data_quips.append(f"We're selling {abs(net) / 1000:.1f} kW of solar right now – cha-ching!" if en else f"Vi säljer {abs(net) / 1000:.1f} kW solel just nu – kassakon!")
    if pr.get("level") == "billigt":
        data_quips.append("Electricity is cheap now – take the chance to charge." if en else "Elen är billig nu – passa på att ladda.")
    elif pr.get("level") == "dyrt":
        data_quips.append("Expensive electricity right now – let the car wait." if en else "Dyr el just nu – låt bilen vänta.")
    pool = pool + data_quips * 2                                  # dagsaktuella kommentarer får lite extra vikt
    block = int(time.time() // 600)                               # ny mening var 10:e minut
    line = pool[int(hashlib.sha256(f"{user}|{block}".encode()).hexdigest(), 16) % len(pool)]
    anon = name in ("du", "you")      # inget namn: "God morgon!" i stället för "God morgon, du!"
    return {"hello": f"{part}!" if anon else f"{part}, {name}!", "weather": " · ".join(b for b in bits if b), "line": line}


# -- Familjelogg ------------------------------------------------------------------------------------------------------------
def _who(request: Request) -> str:
    role, u = _session(request)
    u = u or "?"
    name = _display_name(u, role)
    return "Ägaren" if name == "du" else name


def logact(request: Request, txt: str) -> None:
    try:
        with ENGINE.begin() as c:
            c.execute(text("CREATE TABLE IF NOT EXISTS ew_log (id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ DEFAULT NOW(), usr TEXT, txt TEXT)"))
            c.execute(text("INSERT INTO ew_log (usr, txt) VALUES (:u, :t)"), {"u": _who(request), "t": txt[:200]})
    except Exception as e:
        print(f"⚠️ logg: {e}", flush=True)


@app.post("/api/clienterr")
async def clienterr(request: Request):
    try:
        b = await request.json()
        msg = f"{str(b.get('m'))[:300]} @ {str(b.get('s'))[:300]} | {str(b.get('ua'))[:80]}"
    except Exception:
        return {"ok": False}
    _role_user = _session(request)[1] or "?"
    print(f"⚠️ klientfel ({_role_user}): {msg}", flush=True)
    try:
        logact(request, "JS-fel: " + msg[:200])
    except Exception:
        pass
    return {"ok": True}


@app.get("/api/log")
def get_log():
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("SELECT ts, usr, txt FROM ew_log ORDER BY id DESC LIMIT 40")).fetchall()
    except Exception:
        rows = []
    return {"rows": [{"t": r[0].astimezone(tz()).strftime("%d/%m %H:%M"), "who": r[1], "txt": r[2]} for r in rows]}


# -- Ljus: fönsterlampor och godnatt - bara de lampor man själv valt ---------------------------------------------------------------
# "lights" i /data/energywizard.json: {"windows_group": "light.x" (grupp eller lampa), "up": ["light.a", ...],
# "night_skip": {"entity": "light.y", "from": 18, "to": 8}, "skip": ["light.z"]}. windows_group får också vara en lista
# (grupper och enskilda lampor/reläer, t.ex. ett Shelly-relä som switch.*). Grupper expanderas i alla nivåer; "skip" =
# lampor i grupperna som inte längre används (ersatta, bortkopplade). Utan val: inga lampknappar och ingen lampbevakning
# (#134: förut bevakades ägarens egna lampor i alla hus och larmade "lampa offline" hos andra).
def _lights_cfg() -> dict:
    c = (ew_settings.get("lights") if ew_settings else None) or {}
    return c if isinstance(c, dict) else {}


def _windows_group():
    return _lights_cfg().get("windows_group") or None


def _up_lights() -> list:
    return [e for e in (_lights_cfg().get("up") or []) if isinstance(e, str) and e.startswith(("light.", "switch."))]


def _members(st: dict, group) -> list:
    """Lamporna bakom en grupp, en lista eller en enskild lampa - grupper i grupper expanderas (2026-11-08: Charlies
    lampa låg i en undergrupp, så nattregeln och offline-bevakningen nådde den aldrig). Utan "skip"-lamporna."""
    skip = set(_lights_cfg().get("skip") or [])
    out, seen = [], set()

    def walk(e, depth=0):
        if not isinstance(e, str) or e in seen or depth > 5:
            return
        seen.add(e)
        sub = (st.get(e) or {}).get("attributes", {}).get("entity_id")
        if isinstance(sub, list) and sub:
            for x in sub:
                walk(x, depth + 1)
        elif e not in skip:
            out.append(e)
    for g in (group if isinstance(group, list) else [group] if group else []):
        walk(g)
    return out


def _light_summary(st: dict, ents: list) -> dict:
    on = sum(1 for e in ents if (st.get(e) or {}).get("state") == "on")
    off = sum(1 for e in ents if (st.get(e) or {}).get("state") == "off")
    bad = [((st.get(e) or {}).get("attributes", {}).get("friendly_name") or e) for e in ents if (st.get(e) or {}).get("state") in (None, "unavailable", "unknown")]
    return {"on": on, "off": off, "total": len(ents), "offline": bad}


def _app_buttons(st) -> list:
    """Grupper valda som knappar i appen (Lampor-fliken i wd, lamp_menu.app_buttons).
    Utan menyval gäller gamla beteendet: fönster + uppe ur lights-konfigen."""
    try:
        import lamp_menu
        cfg = lamp_menu.load()
    except Exception:
        cfg = {"groups": [], "app_buttons": []}
    by_id = {g["id"]: g for g in cfg.get("groups") or []}
    out = []
    for gid in cfg.get("app_buttons") or []:
        g = by_id.get(gid)
        if g and g.get("entities"):
            out.append({"id": gid, "name": g["name"],
                        **_light_summary(st, _members(st, g["entities"]))})
    return out


@app.get("/api/lights")
def lights():
    st = states()
    buttons = _app_buttons(st)
    return {"configured": bool(_windows_group() or _up_lights() or buttons),
            "has_windows": bool(_windows_group()), "has_up": bool(_up_lights()),
            "windows": _light_summary(st, _members(st, _windows_group())),
            "up": _light_summary(st, _up_lights()), "buttons": buttons}


def _lights_work(a, who_req_log):
    OFFLINE = (None, "unavailable", "unknown")
    wg, up = _windows_group(), _up_lights()
    plan = {"windows_on": (_members(states(), wg), "turn_on", "Fönsterlampor tända"), "windows_off": (_members(states(), wg), "turn_off", "Fönsterlampor släckta"),
            "up_on": (up, "turn_on", "Tänt uppe"), "goodnight": (up, "turn_off", "Godnatt – släckt uppe")}.get(a)
    if plan is None and isinstance(a, str) and a.startswith("group:"):
        # Vald gruppknapp från Lampor-fliken: group:<id>:on|off
        parts = a.split(":")
        if len(parts) == 3 and parts[2] in ("on", "off"):
            try:
                import lamp_menu
                cfg = lamp_menu.load()
            except Exception:
                cfg = {"groups": []}
            g = next((x for x in cfg.get("groups") or [] if x["id"] == parts[1]), None)
            if g:
                on = parts[2] == "on"
                plan = (_members(states(), g["entities"]), "turn_on" if on else "turn_off",
                        f"{g['name']} {'tända' if on else 'släckta'}")
    if not plan:
        raise HTTPException(400, "Okänd åtgärd")
    ents, svc, msg = plan
    if not ents:
        raise HTTPException(409, "Inga lampor valda för det här")
    ns = _lights_cfg().get("night_skip") or {}
    if (a == "windows_on" or (isinstance(a, str) and a.endswith(":on"))) and ns.get("entity"):          # en lampa som inte ska tändas nattetid (t.ex. ett barnrum)
        h, f, t = dt.datetime.now(tz()).hour, int(ns.get("from", 18)), int(ns.get("to", 8))
        if (h >= f or h < t) if f > t else (f <= h < t):
            ents = [e for e in ents if e != ns["entity"]]
    want = "on" if svc == "turn_on" else "off"
    cur = lambda e: (states().get(e) or {}).get("state")
    for attempt in range(3):                                   # Zigbee tappar ibland kommandon: kontrollera och försök igen på de som inte följt med (sista försöket en och en)
        todo = [e for e in ents if cur(e) not in (want, *OFFLINE)]
        if not todo:
            break
        try:
            for batch in ([todo] if attempt < 2 else [[e] for e in todo]):
                # homeassistant.turn_on/off: fungerar för både lampor och reläer (switch.*, t.ex. Shelly) i samma anrop
                requests.post(f"{H._BASE}/services/homeassistant/{svc}", headers=H._HEADERS, json={"entity_id": batch}, timeout=15, verify=False).raise_for_status()
        except Exception as e:
            raise HTTPException(502, "Home Assistant svarade inte")
        for _ in range(8):
            time.sleep(0.8)
            _cache["t"] = 0.0
            if all(cur(e) in (want, *OFFLINE) for e in todo):
                break
        _cache["t"] = 0.0
    st = states()
    ok = [e for e in ents if (st.get(e) or {}).get("state") == want]
    bad = [e for e in ents if (st.get(e) or {}).get("state") not in (want, *OFFLINE)]
    off = [((st.get(e) or {}).get("attributes", {}).get("friendly_name") or e) for e in ents if (st.get(e) or {}).get("state") in OFFLINE]
    who_req_log(f"{msg} ({len(ok)}/{len(ents)})")
    extra = (f" – {len(bad)} svarade inte" if bad else "") + (f" · offline: {', '.join(n.replace('Fönsterlampa - ', '') for n in off)}" if off else "")
    return {"ok": not bad, "msg": f"{msg} ({len(ok)} av {len(ents)}){extra}"}


@app.post("/api/lights")
async def lights_action(request: Request):
    import asyncio
    a = (await request.json()).get("action")
    return await asyncio.to_thread(_lights_work, a, lambda t: logact(request, t))               # väntan på Zigbee ska inte blockera övriga anrop (liveströmmen)


# -- Resplan: 'klar kl X till Y %' -> laddschema för rätt dag ------------------------------------------------------------------
@app.post("/api/trip")
async def trip(request: Request):
    b = await request.json()
    car = b.get("car")
    if car not in CARS:
        raise HTTPException(400, "Okänd bil")
    try:
        dt.datetime.strptime(str(b.get("time")), "%H:%M")
    except ValueError:
        raise HTTPException(400, "Ogiltig tid")
    soc = max(20, min(100, intval(b.get("soc") or 80)))
    when = dt.datetime.now(tz()) + (dt.timedelta(days=1) if b.get("day") == "tomorrow" else dt.timedelta())
    wd = when.weekday()
    with ENGINE.begin() as c:
        c.execute(text("""INSERT INTO ev_charging_schedule (car_id, day_of_week, target_time, enabled, target_soc, panic_mode) VALUES (:c, :d, :t, TRUE, :s, FALSE)
                          ON CONFLICT (car_id, day_of_week) DO UPDATE SET target_time = EXCLUDED.target_time, enabled = TRUE, target_soc = EXCLUDED.target_soc"""), {"c": car, "d": wd, "t": b["time"], "s": soc})
    set_override("force_ev_recalc", "true")
    logact(request, f"Resplan {CARS[car]['name']}: klar {b['time']} {'imorgon' if b.get('day') == 'tomorrow' else 'idag'} till {soc} %")
    return {"ok": True, "msg": f"Klar kl {b['time']} {'imorgon' if b.get('day') == 'tomorrow' else 'idag'} – {soc} %"}


# -- Veckorapport ---------------------------------------------------------------------------------------------------------------
@app.get("/api/report")
def report():
    with ENGINE.connect() as c:
        rows = c.execute(text(local_sql("""SELECT date_trunc('day', timestamp AT TIME ZONE __EW_TIMEZONE__) d, sum(COALESCE(house_consumption_w, 0)) / 60000.0, sum(COALESCE(pv_power_w, 0)) / 60000.0, sum(COALESCE(ev_power_kw, 0) + COALESCE(ev_carport_power_kw, 0)) / 60.0,
                                        sum(COALESCE(house_consumption_w, 0) * price) / 60000.0, avg(price)
                                 FROM sensor_log WHERE timestamp >= NOW() - INTERVAL '7 days' AND house_consumption_w IS NOT NULL GROUP BY 1 ORDER BY 1"""))).fetchall()
    f = lambda x: 0.0 if x is None else float(x)
    days = [{"d": r[0].strftime("%a %d/%m"), "use": round(f(r[1]), 1), "sun": round(f(r[2]), 1), "ev": round(f(r[3]), 1), "cost": round(f(r[4]), 1)} for r in rows]
    tot = {"use": round(sum(d["use"] for d in days), 1), "sun": round(sum(d["sun"] for d in days), 1), "ev": round(sum(d["ev"] for d in days), 1), "cost": round(sum(d["cost"] for d in days), 1),
           "price": round(float(sum(f(r[5]) for r in rows) / len(rows)), 2) if rows else None}
    return {"days": days, "total": tot}


# -- Spabad: klart till en viss tid -------------------------------------------------------------------------------------------
@app.post("/api/home/spa_ready")
async def spa_ready(request: Request):
    b = await request.json()
    with ENGINE.begin() as c:
        if b.get("off"):
            c.execute(text("UPDATE system_settings SET spa_schedule_enabled = FALSE WHERE id = 1"))
            msg = "Spabadets tidsstyrning av"
        else:
            when = dt.datetime.strptime(str(b.get("when")), "%Y-%m-%dT%H:%M").replace(tzinfo=tz())
            temp = max(20.0, min(40.0, float(b.get("temp") or 38.0)))
            c.execute(text("UPDATE system_settings SET spa_schedule_enabled = TRUE, spa_target_datetime = :w, spa_target_temp = :t WHERE id = 1"), {"w": when, "t": temp})
            msg = f"Spabadet klart {when.strftime('%a %H:%M')} – {temp:.1f}°"
    logact(request, msg)
    return {"ok": True, "msg": msg}


# -- Liveström: servern säger till när något ändrats (SSE), så appen uppdateras direkt i stället för att fråga var femte sekund ---------
def _stream_sig() -> str:
    st = states()
    parts = []
    for e, s in sorted(st.items()):
        if e.startswith(("light.", "switch.")) or e.startswith("sensor.smartbox") or e in CFG_ENTITIES:
            v = s.get("state")
            try:
                v = str(round(float(v), 1 if "soc" in e or "battery" in e or "temp" in e else 0 if abs(float(v)) > 50 else 1))      # brus under mätnoggrannheten ska inte ge ny uppdatering
            except (TypeError, ValueError):
                v = str(v)
            parts.append(f"{e}={v}")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


@app.get("/api/stream")
async def stream(request: Request):
    import asyncio
    from fastapi.responses import StreamingResponse

    async def gen():
        last, idle, t0 = None, 0, time.time()
        yield "retry: 3000\n\n"
        while time.time() - t0 < 600 and not await request.is_disconnected():          # klienten ansluter om själv efter 10 min (EventSource gör det automatiskt)
            try:
                sig = await asyncio.to_thread(_stream_sig)
            except Exception:
                sig = last
            if sig != last:
                last, idle = sig, 0
                yield f"data: {json.dumps({'v': sig, 't': int(time.time())})}\n\n"
            else:
                idle += 1
                if idle % 10 == 0:
                    yield ": ping\n\n"                                               # håller anslutningen levande genom nginx
            await asyncio.sleep(2)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# -- Bevakning: pushnotiser till telefonerna via Home Assistant (laddning klar, kabel lossnar, saknade sensorer) -----------------------
def _phones() -> dict:
    """Användare -> telefon i Home Assistant (notify.<tjänst>), sparat som "phones" i /data/energywizard.json,
    t.ex. {"owner": "mobile_app_pixel", "elin": "mobile_app_iphone"}. Utan val: telefonen motorn hittar."""
    p = (ew_settings.get("phones") if ew_settings else None) or {}
    if not p:
        try:
            import notifier
            t = notifier.target()
            p = {"owner": t} if t else {}
        except Exception:
            p = {}
    return p
_prev: dict = {"status": {}, "bad": {}}


def push(targets: list, title: str, msg: str, key: str | None = None) -> None:
    try:
        import notify_prefs
        if not notify_prefs.enabled(key, title):        # kategorin avstängd under Inställningar -> Notiser
            _nlog(title, msg, "muted", None, key)
            return
    except Exception:
        pass
    try:                                                 # "bara den som är hemma" - samma regel som motorn (notifier.py)
        import notifier as _nf
        if _nf.home_only():
            _svcs = {t: _phones().get(t) for t in targets if _phones().get(t)}
            _keep = set(_nf.pick_home(list(_svcs.values())))
            targets = [t for t, s in _svcs.items() if s in _keep]
    except Exception:
        pass
    sent_to = 0
    for t in targets:
        _svc = None
        try:
            _svc = _phones().get(t)
            if not _svc:
                continue
            sent_to += 1
            # #202: samma översättning som motorns aviseringar (notifier._localized_payload), på installationens språk
            try:
                import notifier as _nf2
                _pl = _nf2._localized_payload(title, msg, None)
            except Exception:
                _pl = {"title": title, "message": msg}
            requests.post(f"{H._BASE}/services/notify/{_svc}", headers=H._HEADERS, json={"title": _pl["title"], "message": _pl["message"]}, timeout=8, verify=False).raise_for_status()
            _nlog(title, msg, "sent", _svc, key)
        except Exception as e:
            print(f"⚠️ push {t}: {e}", flush=True)
            try:
                import notify_log
                _nlog(title, msg, "failed", _svc, key, notify_log.short_error(e))
            except Exception:
                pass
    if not sent_to:
        _nlog(title, msg, "none", None, key, "Ingen telefon vald, eller ingen hemma med \"bara den som är hemma\"")


def _nlog(title, msg, status, recipient=None, key=None, detail=None):
    """Aviseringshistoriken (smartbox/notify_log.py), samma tabell som motorns aviseringar."""
    try:
        import notify_log
        notify_log.add(title, msg, status, recipient, key, detail, src="appen")
    except Exception:
        pass


def watch_once():
    st = states()
    for key in CARS:
        c = CARS[key]
        cur = (val(st, c["status"]) or "unknown").lower()
        prev = _prev["status"].get(key)
        _prev["status"][key] = cur
        if prev is None:
            continue
        soc = num(st, c["soc"])
        to = c.get("notify") or list(_phones())
        if prev == "charging" and cur in ("completed", "ready_to_charge"):
            push(to, f"{c['name']} är fulladdad", f"Batteri {soc:.0f} %." if soc is not None else "Laddningen är klar.", key="elbil")
        elif prev == "charging" and cur == "disconnected":
            push(to, f"{c['name']}: kabeln lossnade", "Laddningen avbröts – laddkabeln verkar ha kopplats ur.", key="elbil")
    now = time.time()
    _wg = _windows_group()
    for e in list(dict.fromkeys(list(_members(st, _wg)) + _up_lights())):
        key = "light:" + e
        if (st.get(e) or {}).get("state") in (None, "unavailable", "unknown"):
            first = _prev["bad"].setdefault(key, now)
            if now - first > 1800 and _prev["bad"].get(key + "_sent") is None:
                _prev["bad"][key + "_sent"] = now
                push(["owner"], "EnergyWizard: lampa offline", f"{(st.get(e) or {}).get('attributes', {}).get('friendly_name', e)} har varit onåbar i över 30 minuter.", key="lampor")
        else:
            _prev["bad"].pop(key, None); _prev["bad"].pop(key + "_sent", None)
    for e in WATCH:
        bad = val(st, e) is None
        if bad:
            first = _prev["bad"].setdefault(e, now)
            # En sovande Tesla ger inget batterivärde: smartboxen räknar då med senast kända nivå (högst 48 h) och väcker bilen när det är dags. Larma först när det gått längre än så.
            if now - first > WATCH_AFTER_S.get(e, 900) and _prev["bad"].get(e + "_sent") is None:
                _prev["bad"][e + "_sent"] = now
                push(["owner"], "EnergyWizard: sensor saknas", f"{e} har saknat värde i över 15 minuter.", key="system")
        else:
            _prev["bad"].pop(e, None); _prev["bad"].pop(e + "_sent", None)


def _watch_loop():
    import threading
    time.sleep(20)
    warned = False
    while True:
        if not H.configured():
            H.reconfigure()   # plocka upp startguidens anslutning utan omstart
            if not H.configured():
                if not warned:
                    warned = True
                    print("⚠️ bevakning: Home Assistant är inte kopplat än - väntar på startguiden.", flush=True)
                time.sleep(60)
                continue
        warned = False
        try:
            watch_once()
        except Exception as e:
            print(f"⚠️ bevakning: {e}", flush=True)
        time.sleep(60)


# -- Home Assistant-bryggan: laddplan och laddläge som vanliga HA-entiteter (för Familjetavlan och andra) -----------------------------------
# Avtalet (samma för alla smartstyrningar, se Familjetavlans docs/SMART-LADDNING.md):
#   sensor.<bilnamn>_laddplan  tillstånd = text ("Laddar nu", "Planerad 01:15", "Pausad", "Ingen plan");
#                              attribut: slots = [{start, end, kw}] (ISO 8601 med tidszon, sammanhängande block), mode, soc, soc_after_plan, planned_kwh
#   input_select.<bilnamn>_laddlage  Auto | Ladda nu | Pausa  (skrivs av Familjetavlan; ger samma överstyrning som appens knappar)
MODE_OPTS = {"auto": "Auto", "now": "Ladda nu", "hold": "Pausa"}


def slug(car: str) -> str:
    """Entitets-id av bilens namn: "Tesla Model Y" -> tesla_model_y."""
    return re.sub(r"[^a-z0-9]+", "_", CARS[car]["name"].lower()).strip("_")


def ew_mode(car: str, ov: dict) -> str:
    if str(ov.get(f"{car}_hold", "off")).lower() == "on":
        return MODE_OPTS["hold"]
    if intval(ov.get(f"{car}_force_amps")) > 0:
        return MODE_OPTS["now"]
    return MODE_OPTS["auto"]


def plan_blocks(car: str) -> list:
    """Planerad laddning som sammanhängande block [{start, end, kw}] i ISO 8601 med tidszon (kvartsslots ur ev_plan_slots)."""
    now = dt.datetime.now(tz()).replace(tzinfo=None)
    try:
        with ENGINE.connect() as c:
            rows = c.execute(text("SELECT t_slot, kw FROM ev_plan_slots WHERE car_id = :c AND t_slot >= :n ORDER BY t_slot"), {"c": car, "n": now - dt.timedelta(minutes=15)}).fetchall()
    except Exception:
        return []
    blocks = []
    for t, kw in rows:
        kw = float(kw)
        if blocks and (t - blocks[-1]["_end"]).total_seconds() <= 60:
            b = blocks[-1]; b["_end"] = t + dt.timedelta(minutes=15); b["_kws"].append(kw)
        else:
            blocks.append({"_start": t, "_end": t + dt.timedelta(minutes=15), "_kws": [kw]})
    return [{"start": b["_start"].replace(tzinfo=tz()).isoformat(timespec="minutes"), "end": b["_end"].replace(tzinfo=tz()).isoformat(timespec="minutes"),
             "kw": round(sum(b["_kws"]) / len(b["_kws"]), 1)} for b in blocks]


def schedule_rows(car: str) -> list:
    """Laddschemat för bilen: sju rader {day 0=måndag, time, soc, enabled} (som i appen)."""
    rows = {d: {"day": d, "time": "07:00", "soc": 100, "enabled": False} for d in range(7)}
    try:
        with ENGINE.connect() as c:
            for day, t, soc, en in c.execute(text("SELECT day_of_week, target_time, target_soc, enabled FROM ev_charging_schedule WHERE car_id = :c"), {"c": car}):
                if 0 <= day <= 6:
                    rows[day] = {"day": day, "time": t.strftime("%H:%M"), "soc": int(soc), "enabled": bool(en)}
    except Exception:
        pass
    return [rows[d] for d in range(7)]


def solar_forecast_attr() -> list:
    """Solprognos per timme kommande dygn [{start (ISO), w}] som valfritt attribut på laddplanssensorn (för grafen i Familjetavlan)."""
    h0 = dt.datetime.now(tz()).replace(minute=0, second=0, microsecond=0)
    hrs = [h0 + dt.timedelta(hours=i) for i in range(PRICE_WINDOW_H)]
    sun = solar_forecast_w(hrs)
    return [{"start": h.isoformat(), "w": sun[int(h.timestamp() * 1000)]} for h in hrs if int(h.timestamp() * 1000) in sun]

def publish_plan(car: str, st: dict, ov: dict) -> tuple:
    c = CARS[car]
    soc = num(st, c["soc"])
    blocks = plan_blocks(car)
    pa = plan_blocks_ui(car, soc, c["cap_kwh"])
    by_start = {(b["day"], b["start"]): b for b in pa["blocks"]}
    now0 = dt.datetime.now(tz())
    for b in blocks:      # batterinivå före/efter per block (valfria fält i avtalet), matchade på starttid
        t0 = dt.datetime.fromisoformat(b["start"])
        day = "idag" if t0.date() == now0.date() else ("imorgon" if t0.date() == now0.date() + dt.timedelta(days=1) else t0.strftime("%a"))
        m = by_start.get((day, t0.strftime("%H:%M")))
        if m and m["soc0"] is not None:
            b["soc_start"], b["soc_end"] = m["soc0"], m["soc1"]
    mode = ew_mode(car, ov)
    status = (val(st, c["status"]) or "unknown").lower()
    charging = status in ("charging",)
    now = dt.datetime.now(tz())
    if mode == MODE_OPTS["hold"]:
        state = "Pausad"
    elif charging:
        state = "Laddar nu"
    elif blocks:
        b0 = blocks[0]
        t0 = dt.datetime.fromisoformat(b0["start"])
        state = "Planerad " + (t0.strftime("%H:%M") if t0.date() == now.date() else ("imorgon " if t0.date() == now.date() + dt.timedelta(days=1) else ["mån", "tis", "ons", "tors", "fre", "lör", "sön"][t0.weekday()] + " ") + t0.strftime("%H:%M"))
    else:
        state = "Ingen plan"
    kwh = round(sum(b["kw"] * (dt.datetime.fromisoformat(b["end"]) - dt.datetime.fromisoformat(b["start"])).total_seconds() / 3600 for b in blocks), 1)
    after = None if (soc is None or not blocks or not c["cap_kwh"]) else round(min(100.0, soc + kwh * 0.9 / c["cap_kwh"] * 100.0))      # 90 % verkningsgrad, som i appens plan
    attrs = {"friendly_name": f"{c['name']} laddplan", "icon": "mdi:ev-station", "slots": blocks, "mode": mode, "charging": charging, "soc": None if soc is None else round(soc),
             "soc_after_plan": after, "planned_kwh": kwh, "source": "EnergyWizard", "solar_forecast": solar_forecast_attr(),
             "morning_check": ({"time": pa["floor"]["time"], "soc": pa["floor"]["soc"], "min": 50} if pa.get("floor") else None), "schedule": schedule_rows(car), "schedule_car": car, "updated": now.isoformat(timespec="seconds")}
    return f"sensor.{slug(car)}_laddplan", (state, attrs)


def _ha_get(entity: str):
    r = requests.get(f"{H._BASE}/states/{entity}", headers=H._HEADERS, timeout=4, verify=False)
    return r.json().get("state") if r.status_code == 200 else None


def _ha_select(entity: str, option: str) -> None:
    requests.post(f"{H._BASE}/services/input_select/select_option", headers=H._HEADERS, json={"entity_id": entity, "option": option}, timeout=4, verify=False)


_bridge_last: dict = {}


def _spa_force_heat() -> bool:
    try:
        with ENGINE.connect() as c:
            return bool(c.execute(text("SELECT spa_force_heat FROM system_settings WHERE id = 1")).scalar())
    except Exception:
        return False


def _spa_apply(option: str) -> None:
    """Spabadets lägen (exklusiva): Auto = följer sitt schema, Värm nu = tvångsvärme, Eco = Eco-överstyrning."""
    with ENGINE.begin() as c:
        c.execute(text("UPDATE system_settings SET spa_force_heat = :v WHERE id = 1"), {"v": option == "Värm nu"})
    set_override("spa_force_heat_until", str(int(_next_midnight_ts())) if option == "Värm nu" else "")
    set_override("spa_force_temp", "")
    set_override("spa_force_eco", "on" if option == "Eco" else "auto")
    set_override("spa_force_eco_until", str(int(time.time() + 24 * 3600)) if option == "Eco" else "")


def _house_channels() -> list:
    """Husets lägen som Home Assistant-väljare. Alla har Auto först = följer sitt eget schema (smartstyrningen), samma som knapparna i appen."""
    def three(key, labels):
        names = {"auto": "Auto", "on": labels[0], "off": labels[1]}
        inv = {v: k for k, v in names.items()}
        def _set(opt, key=key, inv=inv):
            set_override(key, inv[opt])
            # #877: HA-väljaren får samma tidsgräns som appknapparna (standard 6 h).
            mins = timed_override.DEFAULT_MIN[key] if inv[opt] != "auto" else None
            set_override(f"{key}_until", str(int(time.time() + mins * 60)) if mins else "")
        return (lambda ov: names.get(str(ov.get(key, "auto")).lower(), "Auto"), _set, ["Auto", labels[0], labels[1]])
    heat, hw = three("heat", ("Varm", "Sänkt")), three("hotwater", ("Till", "Från"))
    return [("input_select.energywizard_varme", "Värme inne läge", *heat),
            ("input_select.energywizard_varmvatten", "Varmvatten läge", *hw),
            ("input_select.energywizard_spabad", "Spabad läge", lambda ov: "Värm nu" if _spa_force_heat() else ("Eco" if timed_override.spa_eco_manual(ov, time.time()) else "Auto"), _spa_apply, ["Auto", "Värm nu", "Eco"])]


def _channels() -> list:
    """(entitet, namn, läs-funktion, skriv-funktion, alternativ) för bilarna och huset."""
    out = []
    for car in CARS:
        kinds = {"Auto": "auto", "Ladda nu": "start", "Pausa": "stop"}

        def setcar(opt, car=car):
            car_command(car, kinds[opt], {})
        out.append((f"input_select.{slug(car)}_laddlage", f"{CARS[car]['name']} laddläge", lambda ov, car=car: ew_mode(car, ov), setcar, ["Auto", "Ladda nu", "Pausa"]))
    return out + _house_channels()


SCHEDULE_CMD = "input_text.energywizard_laddschema_kommando"


def schedule_command() -> bool:
    """Familjetavlan (eller annan app) ändrar laddschemat genom att skriva JSON i input_text.energywizard_laddschema_kommando:
    {"car": "tesla", "day": 0-6, "time": "07:00", "soc": 80, "enabled": true}. Vi sparar raden som appens schema (slår igenom i smartboxen) och kvitterar genom att tömma fältet."""
    raw = _ha_get(SCHEDULE_CMD)
    if not raw or raw in ("unknown", "unavailable"):
        return False
    try:
        b = json.loads(raw)
        car, day, t = b.get("car"), intval(b.get("day")), str(b.get("time", "07:00"))
        dt.datetime.strptime(t, "%H:%M")
        if car not in CARS or not 0 <= day <= 6:
            raise ValueError("bil eller dag")
        save_schedule_row(car, day, t, bool(b.get("enabled")), intval(b.get("soc") or 100))
        print(f"HA-brygga: laddschema {car} dag {day} {t} {'på' if b.get('enabled') else 'av'}", flush=True)
    except Exception as e:
        print(f"HA-brygga: ogiltigt laddschemakommando ({type(e).__name__})", flush=True)
    requests.post(f"{H._BASE}/services/input_text/set_value", headers=H._HEADERS, json={"entity_id": SCHEDULE_CMD, "value": ""}, timeout=4, verify=False)
    return True


def bridge_tick(publish: bool) -> None:
    """Ett varv: (1) om en Home Assistant-väljare ändrats av någon annan (t.ex. Familjetavlan), gör samma sak som appens knapp; (2) om appen ändrats, uppdatera väljaren; (3) publicera laddplanen."""
    ov = overrides()
    if schedule_command():
        publish = True
    for ent, name, getf, setf, opts in _channels():
        sel = _ha_get(ent)
        mine = getf(ov)
        last = _bridge_last.get(ent)
        if sel in opts and sel != mine and sel != last and last is not None:   # ändrad i Home Assistant: tillämpa som appens knapp (första varvet efter start: appen gäller, väljaren följer)
            try:
                setf(sel)
                print(f"HA-brygga: {ent} -> {sel}", flush=True)
            except HTTPException as e:
                print(f"HA-brygga: {ent} -> {sel} nekades: {e.detail}", flush=True)
            except Exception as e:
                print(f"HA-brygga: {ent} -> {sel} misslyckades: {type(e).__name__}", flush=True)
            ov = overrides(); mine = getf(ov); publish = True
        if sel is not None and sel != mine:
            _ha_select(ent, mine)                                            # appen (eller smartboxen) ändrade: håll väljaren i takt
        _bridge_last[ent] = mine
    if publish:
        st = states()
        H.publish_states(dict(publish_plan(car, st, ov) for car in CARS))


def _bridge_loop():
    n = 0
    warned = False
    while True:
        if not H.configured():
            # EW-NSW4R: HA_IP=none gav ett fel var 5:e sekund (89 % av loggen).
            # Ingen/ogiltig adress: en tydlig rad, sedan väntan - och plocka upp
            # startguidens anslutning när den sparas, utan omstart.
            H.reconfigure()
            if not H.configured():
                if not warned:
                    warned = True
                    bad = H.invalid_env_address()
                    extra = f" ({bad['var']}={bad['value']} i .env räknas som inte ifylld)" if bad else ""
                    print(f"HA-brygga: Home Assistant är inte kopplat än{extra} - väntar på startguiden.", flush=True)
                time.sleep(60)
                continue
        warned = False
        try:
            bridge_tick(publish=(n % 12 == 0))                              # väljaren var 5:e sekund, planen var minut
        except Exception as e:
            print(f"HA-brygga: {type(e).__name__}: {str(e)[:100]}", flush=True)
        n += 1
        time.sleep(5)


def _start_watch():
    import threading
    if os.environ.get("EW_NO_WATCH") == "1":         # testkopia: inga bevakningar, inga notiser, ingen HA-brygga
        return
    threading.Thread(target=_watch_loop, daemon=True, name="ew-watch").start()
    threading.Thread(target=_bridge_loop, daemon=True, name="ew-ha-bridge").start()


@app.get("/api/ping")
def ping():
    return {"ok": True}


app.mount("/icons", StaticFiles(directory="static/icons"), name="icons")


def _manifest() -> dict:
    """PWA-manifest med genvägar ur installationen (#779): en laddgenväg per bil i house_config.yaml
    (evs[]), ljusgenvägar bara när lamporna är valda, generisk "Ladda nu" utan bilar. Den statiska
    filen är bara mall (namn/ikoner/färger) - inga bilnamn eller personliga scener i den."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "manifest.webmanifest"), encoding="utf-8") as f:
            m = json.load(f)
    except Exception:
        m = {"name": "EnergyWizard", "short_name": "EnergyWizard", "start_url": "./?pwa=1", "scope": "./", "display": "standalone"}
    # Manifestet hämtas utan inloggning: inga bilnamn, bil-id eller
    # hushållsscener här. Genvägarna är generiska; bilen väljs i appen
    # efter inloggning.
    shortcuts = [{"name": "Ladda nu", "short_name": "Ladda nu", "url": "./?pwa=1"}]
    m["shortcuts"] = shortcuts
    return m


@app.get("/manifest.webmanifest")
def manifest():
    # Utan inloggning: webbläsaren hämtar manifestet utan cookies, så det
    # innehåller ingenting om hushållet (inga bilnamn/scener).
    return JSONResponse(_manifest(), media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def sw(request: Request):
    # "/" (inte hårdkodat "/m/") - ewapp nås nu under flera olika prefix (nginx stripper
    # prefixet innan det når appen, se /m/ och /energywizard/mobil/), så ett smalare omfång
    # skulle göra service workern verkningslös/trasig under vilket prefix som helst förutom
    # just /m/. En bredare scope än det faktiska sidans path är alltid giltig för webbläsaren.
    return _static_response(request, "static/sw.js", "application/javascript", {"Service-Worker-Allowed": "/"}, force_no_cache=True)


# Delade översättningar och sponsring ligger i smartbox/ (monterad från värden i compose-driften).
# En äldre kopia av smartbox/ på värden får inte krascha appen: då blir den bara svensk.
try:
    import i18n_routes  # noqa: E402
    i18n_routes.register(app)
    import web_common  # noqa: E402
    web_common.register(app, _role, engine=ENGINE)
except ImportError as _ie:
    print(f"⚠️ Språk/sponsring avstängt (äldre smartbox/ på värden, kör git pull): {_ie}", flush=True)


@app.get("/app.js")
def appjs(request: Request):
    return _static_response(request, "static/app.js", "application/javascript")


@app.get("/stram.js")
def stramjs(request: Request):
    return _static_response(request, "static/stram.js", "application/javascript")


@app.get("/stram.css")
def stramcss(request: Request):
    return _static_response(request, "static/stram.css", "text/css")


@app.get("/style.css")
def css(request: Request):
    return _static_response(request, "static/style.css", "text/css")


@app.get("/")
def index(request: Request):
    # Index självt cachas aldrig (no-cache); det pekar ut statiska filer med
    # ?v=VERSION, och bara de URL:erna får lång immutable-cache. En ny
    # version = ny index = nya URL:er, så uppdateringar slår igenom direkt
    # (checkVersion laddar dessutom om sidan när VERSION bytts).
    with open("static/index.html", encoding="utf-8") as f:
        html = f.read()
    for asset in ("style.css", "stram.css", "stram.js", "i18n/i18n.js", "ew_common.js", "planclock.js",
                  "planskyline.js", "liveflow.js", "journal.js", "driver_catalog.js", "app.js"):
        html = html.replace(f'"{asset}"', f'"{asset}?v={VERSION}"')
    raw = html.encode("utf-8")
    gz = gzip.compress(raw, compresslevel=6) if len(raw) > 1024 else None
    etag = hashlib.sha256(raw).hexdigest()[:32]
    return _bytes_response(request, raw, gz, etag, "text/html", force_no_cache=True)
