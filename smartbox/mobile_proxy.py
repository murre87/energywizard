"""Mobilappen (ewapp) under webdashboardens sökväg /mobile/ (#784).

Home Assistant stöder bara en Ingress-port per tillägg, och den är redan
webdashboardens (8503, #118). Mobilappen (8502) serveras därför som en
sökväg under dashboarden: webdashboard proxar /mobile/<rest> till ewapp
internt, så samma Ingress-panel (och Nabu Casa) når båda gränssnitten utan
extra portöppning. Port 8502 finns kvar för direkt åtkomst.

Det går för att ewapp-frontenden redan använder relativa anrop överallt
("api/...", "style.css", EventSource("api/stream"), manifest med
start_url "./") - under /mobile/ löser webbläsaren dem mot prefixet, och
under Ingress mot /api/hassio_ingress/<token>/mobile/.

Säkerhetsmodellen, medvetet:
- Proxyn kräver en dashboard-session (HA Ingress-användaren eller
  dashboardens egen kaka). Utan den proxas ingenting.
- Till ewapp skickas en kortlivad, serversignerad "ew"-kaka med SAMMA
  roll/användare som dashboard-sessionen - aldrig en uppgradering till
  owner för family/guest, och webbläsarens egna kakor (ew, ew_web,
  Authorization, X-Ingress-*/X-Remote-User-*) vidareskickas inte.
- Undantaget är "ew2" (omverifiering för bil-lås/luckor): den är samma
  hemlighet/formel i båda apparna och måste följa med, annars går lås
  inte att öppna via mobilvyn. ewapp kontrollerar den fortfarande själv.
- Svarens Set-Cookie skrivs om till prefixet (/mobile/, eller
  Ingress-prefixet + /mobile/) så ewapps kakor inte läcker till hela
  HA-domänen, och Secure sätts efter den verkliga anslutningen (ewapp
  sätter alltid Secure, vilket webbläsaren tyst vägrar spara över
  vanlig http - då hade låsupplåsningen aldrig fastnat lokalt).
- ewapps X-Frame-Options: DENY skrivs om till SAMEORIGIN, annars
  blockerar webbläsaren mobilvyn i HA:s Ingress-ram (samma skäl som
  dashboardens egen header, #118).
"""
import hashlib
import hmac
import re
import time

PREFIX = "mobile"

# HA:s Ingress-prefix, t.ex. /api/hassio_ingress/<token>. Bara den formen
# litas på när kak-/redirect-prefix byggs - en påhittad X-Ingress-Path från
# nätet ska aldrig kunna styra var kakor sätts.
_INGRESS_RE = re.compile(r"^/api/hassio_ingress/[A-Za-z0-9._~-]+$")

# Förfråganshuvuden som får följa med till ewapp. Allt annat (Cookie,
# Authorization, X-Ingress-*, X-Remote-User-*, X-Forwarded-*, Host) stannar
# här: ewapp ska se en intern server-till-server-anrop med mintad kaka,
# inte webbläsarens identitetshuvuden.
_FORWARD_REQUEST = ("accept", "accept-language", "content-type",
                    "if-none-match", "if-modified-since", "range")

# Svarshuvuden som får följa med tillbaka. Content-Length/Encoding släpps:
# requests packar upp kroppen och Starlette sätter egna längder vid strömning.
_FORWARD_RESPONSE = ("content-type", "cache-control", "etag", "last-modified",
                     "expires", "content-disposition", "x-accel-buffering",
                     "service-worker-allowed", "vary", "retry-after")


def clean_path(path: str):
    """Sökvägen efter /mobile/, eller None om den försöker lämna prefixet."""
    p = (path or "").strip("/")
    if not p:
        return ""
    if "\\" in p or any(ord(c) < 32 for c in p):
        return None
    if any(seg in ("", ".", "..") for seg in p.split("/")):
        return None
    return p


def browser_prefix(ingress_path: str | None) -> str:
    """Prefixet webbläsaren ser mobilappen under, med avslutande snedstreck."""
    if ingress_path and _INGRESS_RE.match(ingress_path.rstrip("/")):
        return ingress_path.rstrip("/") + f"/{PREFIX}/"
    return f"/{PREFIX}/"


def is_https(headers, scheme: str = "") -> bool:
    """Samma bedömning som webauth.login: X-Forwarded-Proto från proxyn framför."""
    proto = (headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https" or (not proto and scheme == "https")


def ewapp_cookie(role: str, user: str, secret: bytes, ttl: int = 120) -> str:
    """Kortlivad ew-kaka med dashboard-sessionens roll - samma formel som
    ewapp._sign() (salt "ewapp"), mintad server-till-server."""
    exp = int(time.time()) + ttl
    user = (user or role).replace(".", "_")
    payload = f"{exp}.{role}.{user}"
    return f"{payload}.{hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()}"


def verify_ewapp_cookie(cookie_val: str, secret: bytes):
    """Verifierar en ew-kaka (exp.role.user.sig) signerad med samma hemlighet som ewapp."""
    if not cookie_val:
        return None, None
    try:
        exp, role, user, sig = cookie_val.split(".", 3)
        if int(exp) <= time.time() or role not in ("owner", "family", "guest"):
            return None, None
        expected = hmac.new(secret, f"{exp}.{role}.{user}".encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig.encode("utf-8"), expected.encode("utf-8")):
            return role, user
    except Exception:
        return None, None
    return None, None


def upstream_headers(headers, role: str, user: str, secret: bytes,
                     ew2: str = "", client_ip: str = "", proto: str = "http",
                     forward_authorization: str = "") -> dict:
    out = {k: headers[k] for k in _FORWARD_REQUEST if headers.get(k)}
    out["accept-encoding"] = "identity"      # okomprimerat: strömning + längder blir rätt
    cookies = [f"ew={ewapp_cookie(role, user, secret)}"]
    ew2 = (ew2 or "").strip()
    if ew2 and ";" not in ew2 and not any(c.isspace() for c in ew2):
        cookies.append(f"ew2={ew2}")
    out["cookie"] = "; ".join(cookies)
    if forward_authorization:
        # Bara när webdashboard redan verifierat en giltig enhetstoken (Bearer ewt_...):
        # ewapp behöver headern för /api/mobile/session som växlar token mot ew-kaka.
        out["authorization"] = forward_authorization
    if client_ip:
        # Egen beräkning (webauth.client_ip), aldrig webbläsarens XFF rakt av:
        # ewapp litar på XFF från privata avsändare för inloggningsspärren.
        out["x-forwarded-for"] = client_ip
    out["x-forwarded-proto"] = proto
    # Publik värd/prefix vidare (Emils film 2027-01-01: MCP-adressen blev
    # https://ewapp:8502/mcp, den interna containeradressen, eftersom
    # mobilproxyn tappade Host). ewapp bygger AI/MCP-adressen ur dessa.
    host = headers.get("x-forwarded-host") or headers.get("host")
    if host:
        out["x-forwarded-host"] = host
    prefix = (headers.get("x-forwarded-prefix") or headers.get("x-ingress-path") or "").rstrip("/")
    if prefix:
        out["x-forwarded-prefix"] = prefix
    return out


def rewrite_set_cookie(value: str, prefix: str, secure: bool, omit_path: bool = False) -> str:
    parts = [p.strip() for p in value.split(";")]
    kept = [parts[0]]
    for part in parts[1:]:
        low = part.lower()
        if low.startswith("path=") or low == "secure":
            continue
        kept.append(part)
    if omit_path:
        # Android-appens session-bootstrap: appen sätter kakan manuellt mot
        # sin bas-URL (CookieManager.setCookie) och servern vet inte vilket
        # prefix en reverse proxy framför den använder - hos Emil /wd/mobile,
        # där Path=/mobile aldrig matchar /wd/mobile/ och appen fick 401
        # "Inte inloggad" trots lyckad bootstrap (2026-12-16). Utan Path
        # härleder WebViewn default-path ur bas-URL:en (/wd för
        # .../wd/mobile, / för .../mobile), som alltid matchar appens
        # egna anrop. Bara för Bearer-bootstrapen, aldrig webbläsarflöden:
        # där skulle default-path bli /mobile/api/... och kakan missa /mobile/.
        pass
    else:
        # Utan avslutande snedstreck: Android-appen sätter kakan manuellt mot
        # bas-URL:en ".../mobile" (CookieManager.setCookie) och WebViewn
        # vägrade då spara en kaka med Path=/mobile/ - sessionen bootstrappades
        # ok (ping/session 200) men GET /mobile/ kom ändå utan kaka och fick
        # 401 rå JSON i appen (2026-12-15). Path=/mobile matchar både /mobile
        # och /mobile/... och läcker fortfarande inte till resten av domänen.
        kept.append(f"Path={prefix.rstrip('/') or '/'}")
    if secure:
        kept.append("Secure")
    return "; ".join(kept)


def rewrite_location(value: str, prefix: str) -> str:
    """ewapps absoluta redirect (/api/...) ska peka tillbaka under prefixet."""
    if value.startswith("/") and not value.startswith("//"):
        return prefix + value.lstrip("/")
    return value


def response_headers(items, prefix: str, secure: bool, omit_cookie_path: bool = False):
    """(namn, värde)-par från ewapp, filtrerade och omskrivna för webbläsaren.

    items är en iterabel av par så att flera Set-Cookie överlever.
    """
    out = []
    for name, value in items:
        low = name.lower()
        if low == "set-cookie":
            out.append((name, rewrite_set_cookie(value, prefix, secure,
                                                 omit_path=omit_cookie_path)))
        elif low == "location":
            out.append((name, rewrite_location(value, prefix)))
        elif low == "x-frame-options":
            out.append((name, "SAMEORIGIN"))   # HA visar Ingress i en ram (#118)
        elif low in _FORWARD_RESPONSE:
            out.append((name, value))
    return out
