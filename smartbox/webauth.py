"""Delad autentisering för EnergyWizards webbgränssnitt (ewapp, webdashboard).

Flyttad hit från ewapp/app.py (EnergyWizard Open, Fas A) så den nya dator-
dashboarden kan återanvända samma roll-/cookie-system istället för att bygga
ett nytt - signerad HMAC-cookie, tre roller (owner/family/guest), inget
serversidigt sessionslager.

Varje app skapar sin egen Auth-instans med ett eget `salt` (håller cookien
skild mellan apparna). Sessionsnyckeln använder PBKDF2; byte från den äldre
SHA256-härledningen kräver ny inloggning. `family_write_prefixes` låter varje app bestämma vilka skriv-vägar
en "family"-användare (inte ägaren) får nå - det är appspecifikt routing, inte
generisk autentisering, så det ligger kvar som en parameter, inte hårdkodat här.
"""
import hashlib
import hmac
import ipaddress
import os
import time
from functools import lru_cache

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "")
GUEST_USER, GUEST_PASS = os.environ.get("GUEST_USER", ""), os.environ.get("GUEST_PASS", "")
EXTRA_USERS: dict = {}
EXTRA_ROLES: dict = {}
for _pair in os.environ.get("EW_USERS", "").split(","):
    _parts = _pair.strip().split(":")
    if len(_parts) >= 2 and _parts[0].strip() and _parts[1].strip():
        EXTRA_USERS[_parts[0].strip().lower()] = _parts[1].strip()
        EXTRA_ROLES[_parts[0].strip().lower()] = _parts[2].strip() if len(_parts) > 2 and _parts[2].strip() in ("owner", "family") else "family"


def is_https(request: Request) -> bool:
    """Faktisk https: proxyns X-Forwarded-Proto eller direkt scheme.
    Secure-kakor över vanlig http på LAN sparas aldrig av webbläsaren,
    så secure-flaggan måste följa detta (punkt 31)."""
    if request.headers.get("x-forwarded-proto", "").lower() == "https":
        return True
    return getattr(getattr(request, "url", None), "scheme", "") == "https"


# Gästrollen får titta, men inte läsa allt: inställningar, loggar,
# verifiering, tokens och installationer är ägarens (punkt 32 låg).
GUEST_DENIED_GET_PREFIXES = (
    "/api/settings", "/api/log", "/api/verification", "/api/tokens",
    "/api/installs", "/api/support", "/api/meter-editor",
    "/api/lamp-menu", "/api/control-owners", "/api/grid-rewards",
    "/api/house-config", "/api/discover", "/api/home-search",
    "/api/setup/ha", "/api/easee", "/api/export", "/api/ai",
)


def guest_may_read(path: str) -> bool:
    return not any(path.startswith(p) for p in GUEST_DENIED_GET_PREFIXES)


def _ct_eq(a, b) -> bool:
    """Konstanttidsjämförelse som tål icke-ASCII-text. hmac.compare_digest kastar TypeError på en str med å, ä eller ö, så en felaktig gissning med
    svenska tecken blev 500 i stället för 401."""
    import hmac
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def owner_password() -> str:
    """DASHBOARD_PASSWORD om den är satt, annars lösenordet från webbens startguide."""
    if PASSWORD:
        return PASSWORD
    try:
        import ew_settings
        return ew_settings.get("dashboard_password", "") or ""
    except Exception:
        return ""


@lru_cache(maxsize=8)
def session_key(password: str, purpose: str) -> bytes:
    """Password stretching for shared, purpose-separated session signing keys.

    v2 intentionally invalidates old SHA256-derived cookies. Cache only the
    configured credentials, never failed login attempts or submitted passwords.
    """
    return hashlib.pbkdf2_hmac("sha256", password.encode(),
                               ("EnergyWizard/session/v2/" + purpose).encode(), 600_000)


class Auth:
    def __init__(self, salt: str, family_write_prefixes: tuple = (), cookie: str = "ew", token_verifier=None):
        self._salt = salt
        # Kakans namn: webben och mobilappen ligger på samma domän med olika nycklar. Med samma namn ("ew") skrev
        # inloggningen i den ena över den andra, så man loggades ut hela tiden (2026-11-03).
        self.cookie = cookie
        self.family_write_prefixes = family_write_prefixes
        # Valfri Bearer-krok (#785): callable(request) -> (roll, användare) eller None.
        # Bara appar som uttryckligen kopplar in den accepterar enhetstokens;
        # den ger aldrig ew2/omverifiering, bara samma roller som kakan.
        self.token_verifier = token_verifier
        self._fails: dict = {}

    @property
    def secret(self) -> bytes:
        # Räknas om varje gång: när startguiden satt lösenordet gäller det direkt, och ett nytt
        # lösenord loggar ut alla gamla kakor.
        return session_key(owner_password(), self._salt)

    def sign(self, exp: int, role: str = "owner", user: str = "") -> str:
        user = (user or role).replace(".", "_")
        return f"{exp}.{role}.{user}.{hmac.new(self.secret, f'{exp}.{role}.{user}'.encode(), hashlib.sha256).hexdigest()}"

    # Home Assistant Ingress (issue #118): som tillägg öppnas webben inuti HA ("Öppna webbgränssnittet"), och HA har
    # redan loggat in användaren. Sådana anrop kommer från Supervisorns interna adress med X-Ingress-Path - adressen
    # går inte att förfalska från nätet (det är TCP-avsändaren, inte en header). Bara när vi kör som tillägg.
    INGRESS_PEER = "172.30.32.2"

    @classmethod
    def ingress_user(cls, request: Request):
        if not os.environ.get("SUPERVISOR_TOKEN"):
            return None
        peer = request.client.host if request.client else ""
        if peer != cls.INGRESS_PEER or not request.headers.get("x-ingress-path"):
            return None
        return (request.headers.get("x-remote-user-name") or "owner").replace(".", "_")[:40]

    def session(self, request: Request):
        """(roll, användare) ur kakan, eller (None, None). Via HA Ingress: ägaren (HA har redan loggat in)."""
        iu = self.ingress_user(request)
        if iu:
            return "owner", iu
        v = request.cookies.get(self.cookie, "")
        try:
            exp, role, user, sig = v.split(".", 3)
            if int(exp) > time.time() and role in ("owner", "family", "guest") and _ct_eq(sig, hmac.new(self.secret, f"{exp}.{role}.{user}".encode(), hashlib.sha256).hexdigest()):
                return role, user
        except Exception:
            pass
        if self.token_verifier is not None and request.headers.get("authorization"):
            # Cacha per anrop: databasen frågas en gång även om guard +
            # endpoint båda kollar sessionen.
            cached = getattr(request.state, "_ew_bearer_session", None)
            if cached is not None:
                return cached
            try:
                res = self.token_verifier(request)
            except Exception:
                res = None
            if res and res[0] in ("owner", "family", "guest"):
                request.state._ew_bearer_session = (res[0], res[1])
                return request.state._ew_bearer_session
            request.state._ew_bearer_session = (None, None)
        return None, None

    def role(self, request: Request):
        return self.session(request)[0]

    def ok(self, request: Request) -> bool:
        return self.role(request) is not None

    def user_password(self, user: str, role: str | None = None):
        """Lösenordet för den inloggade användaren (t.ex. för omverifiering vid känsliga åtgärder).
        Via Ingress är användarnamnet HA-namnet men rollen owner - då gäller ägarlösenordet."""
        if role == "owner" or user == "owner":
            return owner_password()
        return EXTRA_USERS.get(user.lower())

    @staticmethod
    def client_ip(request: Request) -> str:
        """Klientens IP. X-Forwarded-For litas bara när anropet kommer från vårt eget nät -
        annars kan klienten förfalska den och kringgå inloggningsspärren."""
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

    async def login(self, request: Request) -> JSONResponse:
        ip = self.client_ip(request)
        if self._fails.get(ip, (0, 0))[0] >= 8 and time.time() - self._fails[ip][1] < 600:
            raise HTTPException(429, "För många försök – vänta några minuter")
        body = await request.json()
        user, pw = str(body.get("user", "")).strip(), str(body.get("password", ""))
        role = who = None
        owner_pw = owner_password()
        if user.lower() in ("", "admin") and owner_pw and _ct_eq(pw, owner_pw):
            role, who = "owner", "owner"
        elif user.lower() in EXTRA_USERS and _ct_eq(pw, EXTRA_USERS[user.lower()]):
            canonical = next(name for name in EXTRA_USERS if name == user.lower())
            role, who = EXTRA_ROLES.get(canonical, "family"), canonical
        elif GUEST_USER and GUEST_PASS and _ct_eq(user.lower(), GUEST_USER.lower()) and _ct_eq(pw, GUEST_PASS):
            role, who = "guest", GUEST_USER.lower()
        if not role:
            n = self._fails.get(ip, (0, 0))[0] + 1
            self._fails[ip] = (n, time.time())
            raise HTTPException(401, "Fel användarnamn eller lösenord")
        self._fails.pop(ip, None)
        print(f"🔑 inloggning: {who} ({role})", flush=True)
        r = JSONResponse({"ok": True, "role": role, "user": who})
        days = 90 if role in ("owner", "family") else 30
        # secure=True krävs över HTTPS (den publika domänen, där nginx alltid sätter
        # X-Forwarded-Proto: https - bekräftat i proxy.conf) men webbläsare vägrar tyst
        # SPARA en Secure-kaka över vanlig HTTP (lokal IP:port utan nginx/TLS emellan) -
        # login såg ut att lyckas (200 OK) men nästa anrop blev 401, kakan fanns aldrig.
        r.set_cookie(self.cookie, self.sign(int(time.time()) + days * 86400, role, who), max_age=days * 86400, httponly=True, secure=is_https(request), samesite="lax", path="/")
        return r

    def logout(self) -> JSONResponse:
        r = JSONResponse({"ok": True})
        for k in (self.cookie, "ew2"):                  # bara den egna kakan - utloggning i webben loggar inte ut appen
            r.delete_cookie(k, path="/")
        return r

    def guard_response(self, request: Request):
        """None om anropet är tillåtet, annars ett JSONResponse-felsvar att returnera direkt."""
        p = request.url.path
        if not (p.startswith("/api/") and p not in ("/api/login", "/api/logout")) or p in OPEN_PATHS:
            return None
        role = self.role(request)
        if role is None:
            return JSONResponse({"detail": "Inte inloggad"}, status_code=401)
        if role == "guest" and request.method != "GET" and p not in ("/api/clienterr", "/api/mobile/session"):
            return JSONResponse({"detail": "Gästläge: du kan bara titta, inte ändra något"}, status_code=403)
        if role == "guest" and request.method == "GET" and not guest_may_read(p):
            return JSONResponse({"detail": "Gästläge: den här sidan är bara för ägaren"}, status_code=403)
        if role == "family" and request.method != "GET" and p != "/api/mobile/session" and not p.startswith(self.family_write_prefixes):
            return JSONResponse({"detail": "Det här kan bara administratören ändra"}, status_code=403)
        return None


# Startguiden: visar om något saknas, och sätter det första lösenordet (bara när inget finns).
OPEN_PATHS = ("/api/setup/status", "/api/setup/password", "/api/setup/language")

SECURITY_HEADERS = {
    # SAMEORIGIN, inte DENY: HA visar tillägg via Ingress i en ram på sin egen sida (samma ursprung) - DENY blockerade
    # "Öppna webbgränssnittet" helt (issue #118). Andra webbplatser kan fortfarande inte rama in sidan.
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}
