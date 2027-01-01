"""AI-assistent med scope för EnergyWizard (Emil 2026-12-31, FTW-genomgången steg 1).

Kundens egen AI (ChatGPT/Claude/Cursor) ansluter via MCP (Streamable HTTP,
JSON-RPC) efter ägarens godkännande i appen. Egen implementation — inget
FTW-kod lyft, bara mönstret (scope-grindad AI-åtkomst).

Säkerhetsmodell:
- OAuth 2.1 authorization code + PKCE (S256 krävs), dynamisk klient-
  registrering (publik klient, exakt redirect_uri, https eller localhost).
- Samtycke bara av ägaren (ewapp-session, roll owner). Standard-scope är
  läsning (live/plan/historik/hälsa). Diagnostik och styrning är separata
  scope som ägaren aktivt kryssar i, med utgångstid och gränser
  (styråtgärder per dygn). Styrning får aldrig längre giltighet än 90 dygn.
- Inga befintliga tokens/lösenord lämnas ut: AI:n får en egen, scope-bunden
  token som bara lagras som SHA-256-hash. Återkallning i app/webb dödar
  access- och refresh-tokens direkt.
- Ingen godtycklig API-läsning: bara de namngivna verktygen nedan, med
  sanerad utdata (log_scrub + nyckelblocklista). Ingen SSH, inga entitets-
  hemligheter, inga inställningsvärden utöver det verktygen visar.
- Tillfällig styrning (bil start/stopp/auto) sker direkt inom gränserna.
  Bestående ändringar (skuggläge, temperaturer) blir bara ett förslag som
  ägaren bekräftar i appen — AI:n kan aldrig verkställa dem själv, och
  skuggläge respekteras: i skuggläge avvisas direktstyrning ärligt.
- Varje verktygsanrop loggas (audit) utan payload-hemligheter. Fel ljuger
  aldrig: nekad scope/gräns/utgången token sägs rakt ut.
"""
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlparse

from sqlalchemy import text

SCOPE_READ = "ew.read"
SCOPE_DIAGNOSTICS = "ew.diagnostics"
SCOPE_CONTROL = "ew.control"
ALL_SCOPES = (SCOPE_READ, SCOPE_DIAGNOSTICS, SCOPE_CONTROL)
DEFAULT_SCOPES = (SCOPE_READ,)

ACCESS_TTL_S = 3600
CODE_TTL_S = 600
AUTH_REQUEST_TTL_S = 900
PENDING_TTL_S = 7 * 86400
MAX_CONTROL_DAYS = 90
MAX_DAYS = 365
DEFAULT_MAX_CONTROL_PER_DAY = 10
HARD_MAX_CONTROL_PER_DAY = 50
RATE_LIMIT_PER_MIN = 120

# Verktyg: namn -> (scope, beskrivning för AI:n, inputSchema)
TOOLS = {
    "ew_get_live": (SCOPE_READ, "Live picture of the house right now: power flow (grid, solar, battery, cars, heat), car charge state and current prices. Read-only.", {"type": "object", "properties": {}, "additionalProperties": False}),
    "ew_get_plan": (SCOPE_READ, "The steering plan ahead in plain language: what EnergyWizard plans to do and why, plus cloud planner and shadow/active mode status. Read-only.", {"type": "object", "properties": {}, "additionalProperties": False}),
    "ew_get_history": (SCOPE_READ, "Energy history: totals and power over time for the chosen range. Read-only.", {"type": "object", "properties": {"range": {"type": "string", "enum": ["24h", "7d", "30d"], "default": "24h"}}, "additionalProperties": False}),
    "ew_get_health": (SCOPE_READ, "House health: missing/unavailable equipment, shadow or active steering, sharp-gate pauses. Read-only.", {"type": "object", "properties": {}, "additionalProperties": False}),
    "ew_get_diagnostics": (SCOPE_DIAGNOSTICS, "Diagnostics for troubleshooting: recent warnings/errors from the installation journal (scrubbed of secrets) and version. Requires the diagnostics scope the owner granted separately.", {"type": "object", "properties": {"hours": {"type": "number", "minimum": 1, "maximum": 72, "default": 24}}, "additionalProperties": False}),
    "ew_control_car": (SCOPE_CONTROL, "Temporary car charging control within the owner's limits: start charging now, stop, or back to automatic. Rejected honestly in shadow mode. Requires the control scope.", {"type": "object", "properties": {"car": {"type": "string"}, "action": {"type": "string", "enum": ["start", "stop", "auto"]}}, "required": ["car", "action"], "additionalProperties": False}),
    "ew_propose_change": (SCOPE_CONTROL, "Propose a persistent change. It is NOT applied: the owner confirms or rejects it in the EnergyWizard app. Kinds: shadow_mode {active: bool}, temperatures {temp_cheap, temp_expensive, indoor_min, indoor_max in °C}. Requires the control scope.", {"type": "object", "properties": {"kind": {"type": "string", "enum": ["shadow_mode", "temperatures"]}, "params": {"type": "object"}}, "required": ["kind", "params"], "additionalProperties": False}),
    "ew_get_proposal_status": (SCOPE_CONTROL, "Status of a proposed persistent change: pending, confirmed, rejected or expired.", {"type": "object", "properties": {"proposal_id": {"type": "string"}}, "required": ["proposal_id"], "additionalProperties": False}),
}

_TEMP_RULES = {"temp_cheap": (17.0, 25.0), "temp_expensive": (15.0, 24.0),
               "indoor_min": (15.0, 23.0), "indoor_max": (19.0, 27.0)}

# Nycklar som aldrig får lämna huset via AI-verktygen, oavsett källa.
_BLOCKED_KEYS = ("token", "password", "secret", "api_key", "apikey", "authorization",
                 "cookie", "house_id", "email", "setup_code", "pairing")


def _hash(raw):
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()


def _now():
    return int(time.time())


def scrub_payload(obj, _depth=0):
    """Sanera verktygsutdata: bort med hemlighetsnycklar, scrubba strängar."""
    if _depth > 8:
        return None
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if any(b in lk for b in _BLOCKED_KEYS):
                continue
            out[k] = scrub_payload(v, _depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [scrub_payload(v, _depth + 1) for v in obj[:500]]
    if isinstance(obj, str):
        try:
            import log_scrub
            return log_scrub.scrub_line(obj)[:2000]
        except Exception:
            return obj[:2000]
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    return str(obj)[:500]


_DDL = [
    """CREATE TABLE IF NOT EXISTS ai_clients (
        client_id TEXT PRIMARY KEY, name TEXT NOT NULL,
        redirect_uris TEXT NOT NULL, created_at BIGINT NOT NULL,
        client_secret_hash TEXT, auth_method TEXT NOT NULL DEFAULT 'none')""",
    """CREATE TABLE IF NOT EXISTS ai_auth_requests (
        id TEXT PRIMARY KEY, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL,
        state TEXT, code_challenge TEXT NOT NULL, scopes TEXT NOT NULL,
        nonce TEXT NOT NULL, created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ai_grants (
        id TEXT PRIMARY KEY, client_id TEXT NOT NULL, client_name TEXT NOT NULL,
        scopes TEXT NOT NULL, max_control_per_day INTEGER NOT NULL,
        created_by TEXT NOT NULL, created_at BIGINT NOT NULL,
        expires_at BIGINT NOT NULL, revoked_at BIGINT, revoked_by TEXT,
        last_used_at BIGINT)""",
    """CREATE TABLE IF NOT EXISTS ai_tokens (
        token_hash TEXT PRIMARY KEY, grant_id TEXT NOT NULL, kind TEXT NOT NULL,
        expires_at BIGINT NOT NULL, created_at BIGINT NOT NULL, used_at BIGINT)""",
    """CREATE TABLE IF NOT EXISTS ai_codes (
        code_hash TEXT PRIMARY KEY, grant_id TEXT NOT NULL, client_id TEXT NOT NULL,
        redirect_uri TEXT NOT NULL, code_challenge TEXT NOT NULL,
        expires_at BIGINT NOT NULL, used_at BIGINT)""",
    """CREATE TABLE IF NOT EXISTS ai_pending_changes (
        id TEXT PRIMARY KEY, grant_id TEXT NOT NULL, client_name TEXT NOT NULL,
        kind TEXT NOT NULL, params TEXT NOT NULL, status TEXT NOT NULL,
        created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL,
        decided_at BIGINT, decided_by TEXT, result TEXT)""",
    """CREATE TABLE IF NOT EXISTS ai_audit (
        id TEXT PRIMARY KEY, grant_id TEXT, client_name TEXT, tool TEXT NOT NULL,
        ok INTEGER NOT NULL, detail TEXT, ts BIGINT NOT NULL)""",
]


def ensure_tables(conn):
    for ddl in _DDL:
        conn.execute(text(ddl))
    # Migrering för befintliga installationer (konfidentiella klienter, 2027-01-01):
    # Muse m.fl. kräver client_secret-flöde, publika PKCE-klienter ska fortsätta funka.
    for col in ("client_secret_hash TEXT", "auth_method TEXT NOT NULL DEFAULT 'none'"):
        try:
            with conn.begin_nested():
                conn.execute(text(f"ALTER TABLE ai_clients ADD COLUMN {col}"))
        except Exception:
            pass  # kolumnen finns redan


def audit(conn, grant, tool, ok, detail=""):
    try:
        ensure_tables(conn)
        conn.execute(text(
            "INSERT INTO ai_audit (id, grant_id, client_name, tool, ok, detail, ts) "
            "VALUES (:i, :g, :n, :t, :ok, :d, :ts)"),
            {"i": secrets.token_hex(8), "g": (grant or {}).get("id"),
             "n": (grant or {}).get("client_name"), "t": str(tool)[:64],
             "ok": 1 if ok else 0, "d": str(detail)[:300], "ts": _now()})
    except Exception:
        pass  # audit får aldrig fälla verktyget, men skrivs alltid när DB lever


# ---------- OAuth: registrering, samtycke, token ----------

def _valid_redirect(uri):
    try:
        u = urlparse(str(uri))
    except Exception:
        return False
    if u.scheme == "https" and u.netloc:
        return True
    return u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")


AUTH_METHODS = ("none", "client_secret_basic", "client_secret_post")


def register_client(conn, body):
    ensure_tables(conn)
    uris = [str(u) for u in (body.get("redirect_uris") or []) if _valid_redirect(u)]
    if not uris:
        raise ValueError("redirect_uris must contain at least one https (or localhost) URI")
    name = str(body.get("client_name") or "AI-assistent")[:80]
    # RFC 7591: utelämnad metod = client_secret_basic. Vissa AI (Muse) vägrar
    # publik klient och kräver Klient-id manuellt om bara "none" erbjuds.
    method = str(body.get("token_endpoint_auth_method") or "client_secret_basic")
    if method not in AUTH_METHODS:
        raise ValueError(f"token_endpoint_auth_method must be one of {AUTH_METHODS}")
    cid = "ewai_" + secrets.token_urlsafe(18)
    secret = None if method == "none" else secrets.token_urlsafe(32)
    now = _now()
    conn.execute(text("INSERT INTO ai_clients (client_id, name, redirect_uris, created_at, "
                      "client_secret_hash, auth_method) VALUES (:c, :n, :u, :t, :h, :m)"),
                 {"c": cid, "n": name, "u": json.dumps(uris), "t": now,
                  "h": _hash(secret) if secret else None, "m": method})
    out = {"client_id": cid, "client_id_issued_at": now, "client_name": name,
           "redirect_uris": uris,
           "grant_types": ["authorization_code", "refresh_token"],
           "response_types": ["code"], "token_endpoint_auth_method": method,
           "scope": " ".join(parse_scopes(body.get("scope")) if body.get("scope")
                             else ALL_SCOPES)}
    if secret:
        out["client_secret"] = secret
        out["client_secret_expires_at"] = 0
    return out


def _check_client_auth(conn, client_id, form):
    """Konfidentiell klient måste visa sin secret (form eller Basic via form-fälten)."""
    row = conn.execute(text("SELECT client_secret_hash, auth_method FROM ai_clients "
                            "WHERE client_id = :c"), {"c": client_id or ""}).mappings().first()
    if not row:
        raise ValueError("invalid_client: unknown client_id")
    if row["auth_method"] != "none":
        given = str(form.get("client_secret") or "")
        if not given or not hmac.compare_digest(_hash(given), str(row["client_secret_hash"] or "")):
            raise ValueError("invalid_client: client authentication failed")


def parse_scopes(raw):
    asked = [s for s in str(raw or "").split() if s in ALL_SCOPES]
    return asked or list(DEFAULT_SCOPES)


def _fetch_cimd(client_id):
    """Client ID Metadata Document (Claude m.fl.): client_id är en https-URL
    till klientens metadata. Hämtas med SSRF-skydd, cachas som registrerad klient."""
    import ipaddress
    import socket
    import urllib.request
    u = urlparse(client_id)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise ValueError("unknown client_id")
    try:
        infos = socket.getaddrinfo(u.hostname, 443, proto=socket.IPPROTO_TCP)
    except Exception:
        raise ValueError("unknown client_id")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("unknown client_id")
    req = urllib.request.Request(client_id, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 - validerad https ovan
            doc = json.loads(r.read(65536).decode("utf-8"))
    except Exception:
        raise ValueError("unknown client_id")
    if doc.get("client_id") != client_id:
        raise ValueError("unknown client_id")
    uris = [str(x) for x in (doc.get("redirect_uris") or []) if _valid_redirect(x)]
    if not uris:
        raise ValueError("unknown client_id")
    method = str(doc.get("token_endpoint_auth_method") or "none")
    if method not in AUTH_METHODS:
        method = "none"
    return {"name": str(doc.get("client_name") or u.hostname)[:80],
            "redirect_uris": uris, "auth_method": method}


def _ensure_client(conn, client_id):
    row = conn.execute(text("SELECT name, redirect_uris FROM ai_clients WHERE client_id = :c"),
                       {"c": client_id or ""}).mappings().first()
    if row:
        return row
    if str(client_id or "").startswith("https://"):
        meta = _fetch_cimd(str(client_id))
        conn.execute(text("INSERT INTO ai_clients (client_id, name, redirect_uris, created_at, "
                          "client_secret_hash, auth_method) VALUES (:c, :n, :u, :t, NULL, :m)"),
                     {"c": client_id, "n": meta["name"], "u": json.dumps(meta["redirect_uris"]),
                      "t": _now(), "m": meta["auth_method"]})
        return {"name": meta["name"], "redirect_uris": json.dumps(meta["redirect_uris"])}
    return None


def create_auth_request(conn, params):
    """Validera authorize-anropet och lagra det för samtyckessidan."""
    ensure_tables(conn)
    if params.get("response_type") != "code":
        raise ValueError("response_type must be code")
    if params.get("code_challenge_method") != "S256" or not params.get("code_challenge"):
        raise ValueError("PKCE with S256 is required")
    row = _ensure_client(conn, params.get("client_id") or "")
    if not row:
        raise ValueError("unknown client_id")
    if params.get("redirect_uri") not in json.loads(row["redirect_uris"]):
        raise ValueError("redirect_uri does not match the registered client")
    rid = secrets.token_urlsafe(24)
    conn.execute(text(
        "INSERT INTO ai_auth_requests (id, client_id, redirect_uri, state, code_challenge, "
        "scopes, nonce, created_at, expires_at) VALUES (:i,:c,:r,:s,:cc,:sc,:n,:t,:e)"),
        {"i": rid, "c": params["client_id"], "r": params["redirect_uri"],
         "s": params.get("state") or "", "cc": params["code_challenge"],
         "sc": " ".join(parse_scopes(params.get("scope"))),
         "n": secrets.token_urlsafe(24), "t": _now(), "e": _now() + AUTH_REQUEST_TTL_S})
    return rid


def get_auth_request(conn, rid):
    ensure_tables(conn)
    row = conn.execute(text(
        "SELECT r.*, c.name AS client_name FROM ai_auth_requests r "
        "JOIN ai_clients c ON c.client_id = r.client_id WHERE r.id = :i"),
        {"i": rid}).mappings().first()
    if not row or int(row["expires_at"]) < _now():
        return None
    return dict(row)


def approve_auth_request(conn, rid, nonce, *, scopes, days, max_control_per_day, approved_by, issuer=None):
    """Ägarens samtycke -> grant + engångskod. Returnerar redirect-URL."""
    req = get_auth_request(conn, rid)
    if not req or not hmac.compare_digest(str(nonce or ""), str(req["nonce"])):
        raise ValueError("Samtycket har gått ut. Börja om i AI-appen.")
    granted = [s for s in scopes if s in ALL_SCOPES]
    if SCOPE_READ not in granted:
        granted.insert(0, SCOPE_READ)
    days = max(1, min(int(days or 30), MAX_DAYS))
    if SCOPE_CONTROL in granted:
        days = min(days, MAX_CONTROL_DAYS)
    limit = max(1, min(int(max_control_per_day or DEFAULT_MAX_CONTROL_PER_DAY),
                       HARD_MAX_CONTROL_PER_DAY))
    gid = secrets.token_urlsafe(18)
    conn.execute(text(
        "INSERT INTO ai_grants (id, client_id, client_name, scopes, max_control_per_day, "
        "created_by, created_at, expires_at) VALUES (:i,:c,:n,:s,:m,:b,:t,:e)"),
        {"i": gid, "c": req["client_id"], "n": req["client_name"],
         "s": " ".join(granted), "m": limit, "b": approved_by,
         "t": _now(), "e": _now() + days * 86400})
    code = secrets.token_urlsafe(32)
    conn.execute(text(
        "INSERT INTO ai_codes (code_hash, grant_id, client_id, redirect_uri, "
        "code_challenge, expires_at) VALUES (:h,:g,:c,:r,:cc,:e)"),
        {"h": _hash(code), "g": gid, "c": req["client_id"], "r": req["redirect_uri"],
         "cc": req["code_challenge"], "e": _now() + CODE_TTL_S})
    conn.execute(text("DELETE FROM ai_auth_requests WHERE id = :i"), {"i": rid})
    sep = "&" if "?" in req["redirect_uri"] else "?"
    url = f"{req['redirect_uri']}{sep}code={code}"
    from urllib.parse import quote
    if req.get("state"):
        url += f"&state={quote(str(req['state']))}"
    if issuer:
        url += f"&iss={quote(str(issuer), safe='')}"
    audit(conn, {"id": gid, "client_name": req["client_name"]}, "oauth_approve", True,
          " ".join(granted))
    return url


def deny_auth_request(conn, rid, nonce, issuer=None):
    req = get_auth_request(conn, rid)
    if not req or not hmac.compare_digest(str(nonce or ""), str(req["nonce"])):
        raise ValueError("Samtycket har gått ut. Börja om i AI-appen.")
    conn.execute(text("DELETE FROM ai_auth_requests WHERE id = :i"), {"i": rid})
    sep = "&" if "?" in req["redirect_uri"] else "?"
    url = f"{req['redirect_uri']}{sep}error=access_denied"
    from urllib.parse import quote
    if req.get("state"):
        url += f"&state={quote(str(req['state']))}"
    if issuer:
        url += f"&iss={quote(str(issuer), safe='')}"
    audit(conn, {"client_name": req["client_name"]}, "oauth_deny", False, "")
    return url


def _issue_tokens(conn, grant):
    access = "ewai_at_" + secrets.token_urlsafe(32)
    refresh = "ewai_rt_" + secrets.token_urlsafe(32)
    exp = min(_now() + ACCESS_TTL_S, int(grant["expires_at"]))
    for raw, kind, e in ((access, "access", exp), (refresh, "refresh", int(grant["expires_at"]))):
        conn.execute(text(
            "INSERT INTO ai_tokens (token_hash, grant_id, kind, expires_at, created_at) "
            "VALUES (:h,:g,:k,:e,:t)"),
            {"h": _hash(raw), "g": grant["id"], "k": kind, "e": e, "t": _now()})
    return {"access_token": access, "token_type": "Bearer",
            "expires_in": max(0, exp - _now()), "refresh_token": refresh,
            "scope": grant["scopes"]}


def _live_grant(conn, gid):
    row = conn.execute(text("SELECT * FROM ai_grants WHERE id = :i"), {"i": gid}).mappings().first()
    if not row or row["revoked_at"] or int(row["expires_at"]) < _now():
        return None
    return dict(row)


def exchange_code(conn, form):
    ensure_tables(conn)
    row = conn.execute(text("SELECT * FROM ai_codes WHERE code_hash = :h"),
                       {"h": _hash(form.get("code") or "")}).mappings().first()
    if not row or row["used_at"] or int(row["expires_at"]) < _now():
        raise ValueError("invalid_grant: code is invalid, used or expired")
    if form.get("client_id") != row["client_id"] or form.get("redirect_uri") != row["redirect_uri"]:
        raise ValueError("invalid_grant: client or redirect_uri mismatch")
    _check_client_auth(conn, row["client_id"], form)
    verifier = str(form.get("code_verifier") or "")
    import base64
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    if not verifier or not hmac.compare_digest(challenge, str(row["code_challenge"])):
        raise ValueError("invalid_grant: PKCE verification failed")
    conn.execute(text("UPDATE ai_codes SET used_at = :t WHERE code_hash = :h"),
                 {"t": _now(), "h": row["code_hash"]})
    grant = _live_grant(conn, row["grant_id"])
    if not grant:
        raise ValueError("invalid_grant: access was revoked or expired")
    return _issue_tokens(conn, grant)


def refresh_tokens(conn, form):
    ensure_tables(conn)
    row = conn.execute(text(
        "SELECT * FROM ai_tokens WHERE token_hash = :h AND kind = 'refresh'"),
        {"h": _hash(form.get("refresh_token") or "")}).mappings().first()
    if not row or row["used_at"] or int(row["expires_at"]) < _now():
        raise ValueError("invalid_grant: refresh token is invalid, used or expired")
    grant = _live_grant(conn, row["grant_id"])
    if not grant or form.get("client_id") not in (None, "", grant["client_id"]):
        raise ValueError("invalid_grant: access was revoked or expired")
    _check_client_auth(conn, grant["client_id"], form)
    conn.execute(text("UPDATE ai_tokens SET used_at = :t WHERE token_hash = :h"),
                 {"t": _now(), "h": row["token_hash"]})  # rotation: gammal dör
    return _issue_tokens(conn, grant)


def authenticate(conn, bearer):
    """Bearer -> grant eller None. Uppdaterar last_used (strypt av anroparen)."""
    if not bearer:
        return None
    ensure_tables(conn)
    row = conn.execute(text(
        "SELECT g.* FROM ai_tokens t JOIN ai_grants g ON g.id = t.grant_id "
        "WHERE t.token_hash = :h AND t.kind = 'access' AND t.expires_at > :now "
        "AND g.revoked_at IS NULL AND g.expires_at > :now"),
        {"h": _hash(bearer), "now": _now()}).mappings().first()
    if not row:
        return None
    grant = dict(row)
    grant["scope_list"] = grant["scopes"].split()
    if not grant.get("last_used_at") or _now() - int(grant["last_used_at"]) > 60:
        conn.execute(text("UPDATE ai_grants SET last_used_at = :t WHERE id = :i"),
                     {"t": _now(), "i": grant["id"]})
    return grant


# ---------- Ägarens hantering (app + webb) ----------

def list_grants(conn):
    ensure_tables(conn)
    rows = conn.execute(text(
        "SELECT id, client_name, scopes, max_control_per_day, created_at, expires_at, "
        "revoked_at, last_used_at FROM ai_grants ORDER BY created_at DESC LIMIT 50")).mappings()
    return [{"id": r["id"], "client_name": r["client_name"], "scopes": r["scopes"].split(),
             "max_control_per_day": r["max_control_per_day"], "created_at": r["created_at"],
             "expires_at": r["expires_at"], "revoked": bool(r["revoked_at"]),
             "expired": int(r["expires_at"]) < _now(), "last_used_at": r["last_used_at"]}
            for r in rows]


def revoke_grant(conn, gid, revoked_by):
    ensure_tables(conn)
    res = conn.execute(text(
        "UPDATE ai_grants SET revoked_at = :t, revoked_by = :b "
        "WHERE id = :i AND revoked_at IS NULL"),
        {"t": _now(), "b": revoked_by, "i": gid})
    if res.rowcount:
        conn.execute(text("DELETE FROM ai_tokens WHERE grant_id = :i"), {"i": gid})
        audit(conn, {"id": gid}, "oauth_revoke", True, revoked_by)
    return bool(res.rowcount)


def list_pending(conn):
    ensure_tables(conn)
    rows = conn.execute(text(
        "SELECT * FROM ai_pending_changes WHERE status = 'pending' AND expires_at > :now "
        "ORDER BY created_at DESC LIMIT 50"), {"now": _now()}).mappings()
    return [{"id": r["id"], "client_name": r["client_name"], "kind": r["kind"],
             "params": json.loads(r["params"]), "created_at": r["created_at"],
             "expires_at": r["expires_at"]} for r in rows]


def list_audit(conn, limit=50):
    ensure_tables(conn)
    rows = conn.execute(text(
        "SELECT client_name, tool, ok, detail, ts FROM ai_audit ORDER BY ts DESC LIMIT :l"),
        {"l": max(1, min(int(limit), 200))}).mappings()
    return [dict(r) for r in rows]


# ---------- Förslag på bestående ändringar ----------

def validate_proposal(kind, params):
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if kind == "shadow_mode":
        if not isinstance(params.get("active"), bool):
            raise ValueError("shadow_mode needs params.active (true = shadow, false = active steering)")
        return {"active": params["active"]}
    if kind == "temperatures":
        out = {}
        for k, (lo, hi) in _TEMP_RULES.items():
            if k in params:
                try:
                    v = float(params[k])
                except (TypeError, ValueError):
                    raise ValueError(f"{k} must be a number")
                if not lo <= v <= hi:
                    raise ValueError(f"{k} must be between {lo:g} and {hi:g} °C")
                out[k] = v
        if not out:
            raise ValueError("temperatures needs at least one of: " + ", ".join(_TEMP_RULES))
        if "temp_cheap" in out and "temp_expensive" in out and out["temp_expensive"] >= out["temp_cheap"]:
            raise ValueError("temp_expensive must be lower than temp_cheap")
        if "indoor_min" in out and "indoor_max" in out and out["indoor_min"] >= out["indoor_max"]:
            raise ValueError("indoor_min must be lower than indoor_max")
        return out
    raise ValueError("unknown proposal kind")


def create_proposal(conn, grant, kind, params):
    clean = validate_proposal(kind, params)
    pid = secrets.token_urlsafe(18)
    conn.execute(text(
        "INSERT INTO ai_pending_changes (id, grant_id, client_name, kind, params, status, "
        "created_at, expires_at) VALUES (:i,:g,:n,:k,:p,'pending',:t,:e)"),
        {"i": pid, "g": grant["id"], "n": grant["client_name"], "k": kind,
         "p": json.dumps(clean), "t": _now(), "e": _now() + PENDING_TTL_S})
    return {"proposal_id": pid, "status": "pending",
            "note": "Not applied. The owner must confirm it in the EnergyWizard app."}


def proposal_status(conn, grant, pid):
    row = conn.execute(text(
        "SELECT status, kind, expires_at, result FROM ai_pending_changes "
        "WHERE id = :i AND grant_id = :g"), {"i": pid, "g": grant["id"]}).mappings().first()
    if not row:
        raise ValueError("proposal not found for this grant")
    status = row["status"]
    if status == "pending" and int(row["expires_at"]) < _now():
        status = "expired"
    return {"proposal_id": pid, "kind": row["kind"], "status": status,
            "result": row["result"]}


def decide_proposal(conn, pid, *, approve, decided_by, apply_fn):
    """Ägaren bekräftar/avvisar i appen. apply_fn(kind, params) -> resultattext,
    kastar ValueError med ärligt fel om ändringen inte går (t.ex. verifiering)."""
    ensure_tables(conn)
    row = conn.execute(text("SELECT * FROM ai_pending_changes WHERE id = :i"),
                       {"i": pid}).mappings().first()
    if not row or row["status"] != "pending":
        raise ValueError("Förslaget finns inte eller är redan avgjort.")
    if int(row["expires_at"]) < _now():
        conn.execute(text("UPDATE ai_pending_changes SET status='expired' WHERE id=:i"), {"i": pid})
        raise ValueError("Förslaget har gått ut och tillämpades inte.")
    if not approve:
        conn.execute(text(
            "UPDATE ai_pending_changes SET status='rejected', decided_at=:t, decided_by=:b "
            "WHERE id=:i"), {"t": _now(), "b": decided_by, "i": pid})
        audit(conn, {"id": row["grant_id"], "client_name": row["client_name"]},
              "proposal_reject", True, row["kind"])
        return {"ok": True, "status": "rejected"}
    result = apply_fn(row["kind"], json.loads(row["params"]))  # kan kasta -> förblir pending
    conn.execute(text(
        "UPDATE ai_pending_changes SET status='confirmed', decided_at=:t, decided_by=:b, "
        "result=:r WHERE id=:i"),
        {"t": _now(), "b": decided_by, "r": str(result)[:300], "i": pid})
    audit(conn, {"id": row["grant_id"], "client_name": row["client_name"]},
          "proposal_confirm", True, row["kind"])
    return {"ok": True, "status": "confirmed", "result": result}


# ---------- Verktygsanrop ----------

_rate = {}


def _rate_ok(gid):
    now = time.time()
    hits = [t for t in _rate.get(gid, []) if now - t < 60]
    if len(hits) >= RATE_LIMIT_PER_MIN:
        _rate[gid] = hits
        return False
    hits.append(now)
    _rate[gid] = hits
    return True


def _control_count_today(conn, gid):
    since = _now() - 86400
    return int(conn.execute(text(
        "SELECT COUNT(*) FROM ai_audit WHERE grant_id = :g AND tool = 'ew_control_car' "
        "AND ok = 1 AND ts > :s"), {"g": gid, "s": since}).scalar() or 0)


_TITLES = {"ew_get_live": "Live house status", "ew_get_plan": "Steering plan",
           "ew_get_history": "Energy history", "ew_get_health": "House health",
           "ew_get_diagnostics": "Diagnostics", "ew_control_car": "Control car charging",
           "ew_propose_change": "Propose a change",
           "ew_get_proposal_status": "Proposal status"}


def tools_for(grant):
    # Annoteringar krävs av AI-katalogerna (Claude/OpenAI): läs/skriv ärligt märkt.
    out = []
    for name, (scope, desc, schema) in TOOLS.items():
        if scope not in grant["scope_list"]:
            continue
        read = scope != SCOPE_CONTROL or name == "ew_get_proposal_status"
        out.append({"name": name, "title": _TITLES.get(name, name),
                    "description": desc, "inputSchema": schema,
                    "annotations": {"title": _TITLES.get(name, name),
                                    "readOnlyHint": read,
                                    "destructiveHint": not read,
                                    "openWorldHint": False}})
    return out


def call_tool(conn, grant, name, args, providers):
    """providers: dict med callables live/plan/history/health/diagnostics/control_car.
    Returnerar (ok, payload). Nekanden är ärliga och specifika."""
    args = args if isinstance(args, dict) else {}
    if name not in TOOLS:
        audit(conn, grant, name, False, "unknown tool")
        return False, {"error": f"Unknown tool: {name}. Only the listed EnergyWizard tools exist; there is no general API access."}
    scope = TOOLS[name][0]
    if scope not in grant["scope_list"]:
        audit(conn, grant, name, False, f"missing scope {scope}")
        return False, {"error": f"Not allowed: this connection lacks the {scope} scope. "
                                "The owner must grant it separately in the EnergyWizard app."}
    if not _rate_ok(grant["id"]):
        audit(conn, grant, name, False, "rate limit")
        return False, {"error": "Rate limit reached. Wait a minute and try again."}
    try:
        if name == "ew_get_live":
            out = providers["live"]()
        elif name == "ew_get_plan":
            out = providers["plan"]()
        elif name == "ew_get_history":
            rng = args.get("range") or "24h"
            if rng not in ("24h", "7d", "30d"):
                raise ValueError("range must be 24h, 7d or 30d")
            out = providers["history"](rng)
        elif name == "ew_get_health":
            out = providers["health"]()
        elif name == "ew_get_diagnostics":
            hours = max(1.0, min(float(args.get("hours") or 24), 72.0))
            out = providers["diagnostics"](hours)
        elif name == "ew_control_car":
            used = _control_count_today(conn, grant["id"])
            if used >= int(grant["max_control_per_day"]):
                audit(conn, grant, name, False, "daily control limit")
                return False, {"error": f"Daily control limit reached ({grant['max_control_per_day']} actions per 24 h, set by the owner). Nothing was changed."}
            out = providers["control_car"](str(args.get("car") or ""), str(args.get("action") or ""))
        elif name == "ew_propose_change":
            out = create_proposal(conn, grant, str(args.get("kind") or ""), args.get("params"))
        elif name == "ew_get_proposal_status":
            out = proposal_status(conn, grant, str(args.get("proposal_id") or ""))
        else:  # pragma: no cover
            raise ValueError("unknown tool")
    except ValueError as e:
        audit(conn, grant, name, False, str(e))
        return False, {"error": str(e)}
    except Exception as e:
        audit(conn, grant, name, False, type(e).__name__)
        return False, {"error": "EnergyWizard could not complete this right now. Nothing was changed; try again later."}
    audit(conn, grant, name, True, "")
    return True, scrub_payload(out)


def mcp_handle(conn, grant, msg, providers):
    """En JSON-RPC-meny (MCP Streamable HTTP, stateless). None = notification."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method, mid = msg.get("method"), msg.get("id")
    if method and method.startswith("notifications/"):
        return None
    if method == "initialize":
        asked = (msg.get("params") or {}).get("protocolVersion")
        version = asked if asked in ("2025-03-26", "2025-06-18", "2024-11-05") else "2025-03-26"
        result = {"protocolVersion": version,
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "energywizard", "version": "1.0"},
                  "instructions": "EnergyWizard house access granted by the owner. "
                                  "Read tools show live/plan/history/health. Control and "
                                  "diagnostics only exist if the owner granted those scopes. "
                                  "Persistent changes are proposals the owner confirms in the app."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tools_for(grant)}
    elif method == "tools/call":
        params = msg.get("params") or {}
        ok, payload = call_tool(conn, grant, str(params.get("name") or ""),
                                params.get("arguments") or {}, providers)
        result = {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                  "structuredContent": payload, "isError": not ok}
    else:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}
