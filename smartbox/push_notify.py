"""push_notify.py - pushnotiser till EnergyWizard-appen (UnifiedPush/WebPush).

Bakgrund: aviseringar gick bara via Home Assistants notify-tjänst
(notifier.py). Ett rent Docker-hushåll utan HA-app på telefonen nåddes
aldrig - inte ens registreringsnotisen (portal_notify.py) eller
skugglägesrapporten (shadow.py). Den här modulen är den andra kanalen:
appen registrerar en UnifiedPush-endpoint (via en distributör som t.ex.
ntfy på telefonen) och motorn POSTar samma notis dit.

Vägval: FCM kräver ett Firebase-projekt, google-services.json i appen och
en tjänstekontonyckel på servern - externa konton/nycklar som varje
självhostare skulle behöva skaffa. UnifiedPush kräver ingenting externt:
VAPID-nyckelparet genereras lokalt första gången och sparas i
/data/energywizard.json (samma fil, samma 0600-skydd som lösenordet).
Transporten sparas per prenumeration. Sedan 2027-01-01 finns också
"fcm": appen registrerar sin Firebase-token och sändningen går via
planerarens relä (tjänstekontonyckeln bor bara där, aldrig i huset).
FCM är förstahandsvalet i appen - ingen ntfy behövs - och
UnifiedPush/ntfy är reserven för hus utan molnkoppling.

Säkerhet:
- Endpointen är en hemlighet (den som har den kan skicka notiser till
  telefonen). Den lagras bara i databasen, returneras aldrig via API:t
  (listning ger bara metadata) och loggas aldrig.
- Bara https-endpoints, inga användaruppgifter i URL:en, och värden får
  inte peka på privata/loopback-adresser (SSRF-vakt: motorn sitter i
  hemmanätet). En egen ntfy-server på LAN:et kan tillåtas med
  EW_PUSH_ALLOW_PRIVATE=1.
- Prenumerationen binds till enhetstokenen som registrerade den;
  återkallas tokenen slutar push att skickas dit.
- Payloaden krypteras med WebPush (RFC 8291, aes128gcm) när appen
  lämnat nycklar, så distributörsservern (t.ex. ntfy.sh) inte kan läsa
  titel/text. Saknas nycklar skickas klartext-JSON som reserv.

Anti-spam: samma notis (titel+text+kategori) skickas högst en gång per
minut via push, och notisens tagg används som WebPush-Topic så en ny
notis ersätter en olevererad äldre i stället för att staplas. Kategorier
och avstängning styrs av notify_prefs.py i notifier.send_emil, precis
som för HA-kanalen - den här modulen hittar inte på egna notiser.
"""
import base64
import hashlib
import ipaddress
import json
import os
import re
import socket
import time
from urllib.parse import urlparse

from sqlalchemy import text

TRANSPORT_UNIFIEDPUSH = "unifiedpush"
TRANSPORT_FCM = "fcm"
MAX_ENDPOINT_LEN = 1000          # UnifiedPush-specen: endpoint högst 1000 byte
MAX_MESSAGE_LEN = 1500
DEDUPE_SECONDS = 60
TTL_SECONDS = 86400              # en dag: larm är fortfarande relevanta efter en natt utan täckning
_HIGH_URGENCY = {"varmepump", "system", "effekt"}

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS push_subscriptions (
    id           TEXT PRIMARY KEY,
    transport    TEXT NOT NULL,
    endpoint     TEXT NOT NULL,
    p256dh       TEXT,
    auth         TEXT,
    user_name    TEXT NOT NULL,
    role         TEXT NOT NULL,
    token_id     TEXT,
    device_name  TEXT,
    created_at   BIGINT NOT NULL,
    updated_at   BIGINT NOT NULL,
    last_ok_at   BIGINT,
    fail_count   INTEGER NOT NULL DEFAULT 0
)
"""

_engine = None
_recent = {}                     # dedupe: hash -> tidpunkt (bara i minnet, per process)


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def subscription_id(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:32]


# --- endpoint-validering (SSRF-vakt) -------------------------------------------------

def _is_public_ip(ip) -> bool:
    return not (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def validate_endpoint(endpoint: str, *, resolver=None, allow_private=None) -> str:
    """Returnerar den rensade endpointen eller kastar ValueError med svensk text.

    resolver(host) -> lista med IP-strängar; injicerbar i tester. Utan den
    slås värden upp på riktigt och ALLA svar måste vara publika.
    """
    ep = str(endpoint or "").strip()
    if not ep or len(ep) > MAX_ENDPOINT_LEN:
        raise ValueError("Ogiltig push-endpoint")
    if any(ord(c) < 33 or ord(c) == 127 for c in ep):
        raise ValueError("Ogiltig push-endpoint")
    parsed = urlparse(ep)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("Push-endpointen måste vara en https-adress")
    if parsed.username or parsed.password:
        raise ValueError("Push-endpointen får inte innehålla användaruppgifter")
    if allow_private is None:
        allow_private = os.environ.get("EW_PUSH_ALLOW_PRIVATE", "") == "1"
    if allow_private:
        return ep
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith((".local", ".internal", ".lan", ".home")):
        raise ValueError("Push-endpointen pekar på hemmanätet")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public_ip(literal):
            raise ValueError("Push-endpointen pekar på en privat adress")
        return ep
    resolve = resolver or (lambda h: [info[4][0] for info in socket.getaddrinfo(h, 443, proto=socket.IPPROTO_TCP)])
    try:
        addresses = resolve(host)
    except Exception:
        raise ValueError("Kunde inte slå upp push-endpointens värd")
    if not addresses:
        raise ValueError("Kunde inte slå upp push-endpointens värd")
    for addr in addresses:
        try:
            if not _is_public_ip(ipaddress.ip_address(addr)):
                raise ValueError("Push-endpointen pekar på en privat adress")
        except ValueError as e:
            if "privat" in str(e):
                raise
            raise ValueError("Kunde inte slå upp push-endpointens värd")
    return ep


_FCM_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-:.]{20,4096}$")


def validate_fcm_token(token: str) -> str:
    """FCM-token: ogenomskinlig sträng från Firebase. Loggas aldrig."""
    tok = str(token or "").strip()
    if not _FCM_TOKEN_RE.match(tok):
        raise ValueError("Ogiltig FCM-token")
    return tok


def _validate_keys(p256dh, auth):
    """(p256dh, auth) som base64url-strängar eller (None, None). Fel längd = ValueError."""
    if not p256dh and not auth:
        return None, None
    try:
        pub = _b64u_decode(str(p256dh or ""))
        secret = _b64u_decode(str(auth or ""))
    except Exception:
        raise ValueError("Ogiltiga push-nycklar")
    if len(pub) != 65 or pub[0] != 0x04 or len(secret) != 16:
        raise ValueError("Ogiltiga push-nycklar")
    return _b64u(pub), _b64u(secret)


# --- lagring -------------------------------------------------------------------------

def ensure_table(conn) -> None:
    """Som device_tokens.ensure_table: ingen DDL i het väg när tabellen finns."""
    try:
        if conn.dialect.name == "postgresql":
            exists = conn.execute(text("SELECT to_regclass('push_subscriptions')")).scalar()
            if exists:
                return
    except Exception:
        pass
    conn.execute(text(_CREATE_TABLE_SQL))


def register(conn, *, endpoint, p256dh=None, auth=None, user_name, role,
             token_id=None, device_name=None, transport=TRANSPORT_UNIFIEDPUSH,
             now_ts=None, resolver=None) -> dict:
    """Registrerar/uppdaterar en prenumeration. Returnerar metadata UTAN endpoint/nycklar.

    transport="fcm": endpoint är telefonens FCM-token (ingen URL, inga
    WebPush-nycklar). Sändningen går via planerarens FCM-relä - tjänste-
    kontonyckeln kan inte ligga i varje självhostat hus.
    """
    if transport == TRANSPORT_FCM:
        ep = validate_fcm_token(endpoint)
        pub = secret = None
    elif transport == TRANSPORT_UNIFIEDPUSH:
        ep = validate_endpoint(endpoint, resolver=resolver)
        pub, secret = _validate_keys(p256dh, auth)
    else:
        raise ValueError("Okänd push-transport")
    if role not in ("owner", "family"):
        raise ValueError("Bara ägare och familj kan ta emot pushnotiser")
    ensure_table(conn)
    now = int(now_ts if now_ts is not None else time.time())
    sid = subscription_id(ep)
    name = str(device_name or "").strip()[:60] or None
    existing = conn.execute(text("SELECT id FROM push_subscriptions WHERE id = :id"),
                            {"id": sid}).first()
    if existing:
        conn.execute(text(
            "UPDATE push_subscriptions SET transport=:t, p256dh=:p, auth=:a, user_name=:u,"
            " role=:r, token_id=:tok, device_name=:d, updated_at=:now, fail_count=0 WHERE id=:id"),
            {"t": transport, "p": pub, "a": secret, "u": user_name, "r": role,
             "tok": token_id, "d": name, "now": now, "id": sid})
    else:
        conn.execute(text(
            "INSERT INTO push_subscriptions (id, transport, endpoint, p256dh, auth, user_name,"
            " role, token_id, device_name, created_at, updated_at)"
            " VALUES (:id,:t,:e,:p,:a,:u,:r,:tok,:d,:now,:now)"),
            {"id": sid, "t": transport, "e": ep, "p": pub, "a": secret, "u": user_name,
             "r": role, "tok": token_id, "d": name, "now": now})
    return {"id": sid, "transport": transport, "encrypted": bool(pub),
            "user": user_name, "role": role, "device_name": name}


def unregister(conn, *, endpoint, user_name=None, role=None) -> bool:
    """Tar bort prenumerationen för endpointen. En familjemedlem kan bara ta bort sin egen;
    ägaren kan ta bort alla."""
    ep = str(endpoint or "").strip()
    if not ep:
        return False
    ensure_table(conn)
    sid = subscription_id(ep)
    row = conn.execute(text("SELECT user_name FROM push_subscriptions WHERE id = :id"),
                       {"id": sid}).first()
    if not row:
        return False
    if role != "owner" and user_name is not None and row[0] != user_name:
        return False
    conn.execute(text("DELETE FROM push_subscriptions WHERE id = :id"), {"id": sid})
    return True


def list_meta(conn, user_name=None) -> list:
    """Metadata för inställningsvyn - aldrig endpoint eller nycklar."""
    ensure_table(conn)
    sql = ("SELECT id, transport, p256dh IS NOT NULL, user_name, role, device_name,"
           " created_at, updated_at, last_ok_at, fail_count FROM push_subscriptions")
    params = {}
    if user_name is not None:
        sql += " WHERE user_name = :u"
        params["u"] = user_name
    sql += " ORDER BY created_at"
    return [{"id": r[0], "transport": r[1], "encrypted": bool(r[2]), "user": r[3],
             "role": r[4], "device_name": r[5], "created_at": r[6],
             "updated_at": r[7], "last_ok_at": r[8], "fail_count": r[9]}
            for r in conn.execute(text(sql), params).fetchall()]


def _active_subscriptions(conn, user_name=None) -> list:
    """Prenumerationer som får skickas till: bundna till en enhetstoken som
    fortfarande gäller (återkallad/utgången token = ingen push)."""
    ensure_table(conn)
    sql = ("SELECT s.id, s.transport, s.endpoint, s.p256dh, s.auth, s.user_name, s.role"
           " FROM push_subscriptions s")
    params = {}
    try:
        has_tokens = conn.execute(text(
            "SELECT 1 FROM information_schema.tables WHERE table_name = 'device_tokens'"
            if conn.dialect.name == "postgresql" else
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='device_tokens'")).first()
    except Exception:
        has_tokens = None
    if has_tokens:
        sql += (" LEFT JOIN device_tokens t ON t.id = s.token_id"
                " WHERE (s.token_id IS NULL OR (t.id IS NOT NULL AND t.revoked_at IS NULL"
                " AND (t.expires_at IS NULL OR t.expires_at > :now)))")
        params["now"] = int(time.time())
    if user_name is not None:
        sql += (" AND" if has_tokens else " WHERE") + " s.user_name = :u"
        params["u"] = user_name
    return [dict(zip(("id", "transport", "endpoint", "p256dh", "auth", "user", "role"), r))
            for r in conn.execute(text(sql), params).fetchall()]


# --- VAPID (RFC 8292) ----------------------------------------------------------------

def _vapid_keypair():
    """(privat skalär som int, publik nyckel 65 byte). Genereras och sparas lokalt
    första gången - ingen extern tjänst eller nyckel från användaren behövs."""
    import ew_settings
    stored = ew_settings.get("push_vapid_private") or ""
    if stored:
        try:
            raw = _b64u_decode(stored)
            if len(raw) == 32:
                return int.from_bytes(raw, "big"), _public_bytes(int.from_bytes(raw, "big"))
        except Exception:
            pass
    from cryptography.hazmat.primitives.asymmetric import ec
    priv = ec.generate_private_key(ec.SECP256R1())
    scalar = priv.private_numbers().private_value
    ew_settings.update(push_vapid_private=_b64u(scalar.to_bytes(32, "big")))
    return scalar, _public_bytes(scalar)


def _public_bytes(scalar: int) -> bytes:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    priv = ec.derive_private_key(scalar, ec.SECP256R1())
    return priv.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def vapid_public_key() -> str:
    return _b64u(_vapid_keypair()[1])


def _vapid_authorization(endpoint: str, now_ts=None) -> str:
    """Authorization-headern för WebPush: vapid t=<JWT>, k=<publik nyckel>."""
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    from cryptography.hazmat.primitives import hashes
    scalar, pub = _vapid_keypair()
    parsed = urlparse(endpoint)
    aud = f"{parsed.scheme}://{parsed.netloc}"
    now = int(now_ts if now_ts is not None else time.time())
    header = _b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = _b64u(json.dumps(
        {"aud": aud, "exp": now + 12 * 3600, "sub": "https://github.com/murre87/energywizard"},
        separators=(",", ":")).encode())
    signing_input = f"{header}.{claims}".encode("ascii")
    priv = ec.derive_private_key(scalar, ec.SECP256R1())
    der = priv.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = utils.decode_dss_signature(der)
    jwt = f"{header}.{claims}.{_b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={jwt}, k={_b64u(pub)}"


# --- WebPush-kryptering (RFC 8291, aes128gcm) ----------------------------------------

def encrypt_payload(payload: bytes, p256dh: str, auth: str) -> bytes:
    """Krypterar enligt RFC 8291 med aes128gcm-innehållskodning (RFC 8188)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    ua_pub = _b64u_decode(p256dh)
    auth_secret = _b64u_decode(auth)
    as_priv = ec.generate_private_key(ec.SECP256R1())
    from cryptography.hazmat.primitives import serialization
    as_pub = as_priv.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    shared = as_priv.exchange(ec.ECDH(), ua_key)

    def hkdf(salt, ikm, info, length):
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)

    # RFC 8291 §3.3: IKM ur ECDH-hemligheten + auth-hemligheten
    ikm = hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_pub + as_pub, 32)
    salt = os.urandom(16)
    cek = hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    # RFC 8188-header: salt(16) + record size(4) + keyid-längd(1) + keyid (ephemeral publik nyckel)
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_pub)]) + as_pub + ciphertext


# --- sändning ------------------------------------------------------------------------

def build_payload(title: str, message: str, category: str | None, tag: str | None,
                  url: str | None = None) -> dict:
    payload = {"v": 1, "title": str(title or "")[:200],
               "message": str(message or "")[:MAX_MESSAGE_LEN],
               "category": category or "ovrigt", "tag": tag or "",
               "ts": int(time.time())}
    if url:
        # Djup-länk i dashboarden (t.ex. månadsrapportens månad, #954).
        # Äldre appar ignorerar fältet; WD öppnar rätt månad via hashen.
        payload["url"] = str(url)[:200]
    return payload


def _topic(tag: str | None, category: str | None) -> str:
    raw = re.sub(r"[^A-Za-z0-9_-]", "", str(tag or category or "energywizard"))
    return (raw or "energywizard")[:32]


def send_one(sub: dict, payload: dict, *, post=None, now_ts=None) -> str:
    """Skickar till en prenumeration. Returnerar "ok", "gone" (404/410: endpointen
    finns inte längre) eller "failed". Loggar aldrig endpointen."""
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {"TTL": str(TTL_SECONDS),
               "Urgency": "high" if payload.get("category") in _HIGH_URGENCY else "normal",
               "Topic": _topic(payload.get("tag"), payload.get("category"))}
    if sub.get("p256dh") and sub.get("auth"):
        body = encrypt_payload(body, sub["p256dh"], sub["auth"])
        headers["Content-Encoding"] = "aes128gcm"
        headers["Content-Type"] = "application/octet-stream"
        headers["Authorization"] = _vapid_authorization(sub["endpoint"], now_ts=now_ts)
    else:
        headers["Content-Type"] = "application/json; charset=utf-8"
    if post is None:
        import requests
        post = requests.post
    try:
        resp = post(sub["endpoint"], data=body, headers=headers, timeout=10)
    except Exception:
        return "failed"
    code = getattr(resp, "status_code", 0)
    if code in (404, 410):
        return "gone"
    return "ok" if 200 <= code < 300 else "failed"


def _planner_relay():
    """(bas-url, husnyckel) mot planerarens FCM-relä, eller (None, None).

    Samma källor som ai_gateway_house: EW_MCP_GATEWAY_URL/planner_url
    och planner_token/EW_PLANNER_TOKEN. Huset måste vara kopplat till
    molnplaneraren för FCM - annars finns ingen som kan hålla tjänste-
    kontonyckeln, och UnifiedPush/ntfy är vägen.
    """
    url = os.environ.get("EW_MCP_GATEWAY_URL", "").strip()
    token = ""
    try:
        import ew_settings
        if not url:
            url = str(ew_settings.get("planner_url") or "").strip()
        token = str(ew_settings.get("planner_token") or "").strip()
    except Exception:
        pass
    if not token:
        token = os.environ.get("EW_PLANNER_TOKEN", "").strip()
    if not token:
        return None, None
    return (url or "https://energywizzard.profitalgos.com/planner").rstrip("/"), token


def send_one_fcm(sub: dict, payload: dict, *, post=None) -> str:
    """Skickar via planerarens /push/send. "ok"/"gone"/"failed" som send_one.

    post(url, json_body, headers) -> (status, dict); injicerbar i tester.
    Tokenen loggas aldrig.
    """
    base, house_key = _planner_relay()
    if not base:
        return "failed"
    if post is None:
        import requests

        def post(url, json_body, headers):
            resp = requests.post(url, json=json_body, headers=headers, timeout=15)
            try:
                return resp.status_code, resp.json()
            except Exception:
                return resp.status_code, {}
    try:
        status, data = post(base + "/push/send",
                            {"fcm_token": sub["endpoint"], "payload": payload},
                            {"Authorization": f"Bearer {house_key}"})
    except Exception:
        return "failed"
    if status == 200 and data.get("ok"):
        return "ok"
    if status == 200 and data.get("gone"):
        return "gone"
    return "failed"


def _db_engine():
    global _engine
    if _engine is None:
        from sqlalchemy import URL, create_engine
        _engine = create_engine(
            URL.create("postgresql+psycopg", username=os.environ["POSTGRES_USER"],
                       password=os.environ["POSTGRES_PASSWORD"],
                       host=os.environ.get("POSTGRES_HOST", "postgres-smartbox"),
                       database=os.environ["POSTGRES_DB"]),
            # Samma tak som övriga motorer (hus 83189ec8): utan dem kunde en fastnad
            # anslutning hålla poolplatsen för alltid och blockera aviseringar.
            pool_pre_ping=True, pool_size=2, max_overflow=2, pool_timeout=5,
            connect_args={"connect_timeout": 10,
                          "options": "-c lock_timeout=5000 -c statement_timeout=30000 "
                                     "-c idle_in_transaction_session_timeout=120000"})
    return _engine


def send_all(title: str, message: str, category: str | None = None, tag: str | None = None,
             *, conn=None, post=None, fcm_post=None, user_name=None, now_ts=None, dedupe=True,
             url: str | None = None) -> dict:
    """Skickar notisen till alla aktiva prenumerationer (eller en användares, för testnotis).

    Returnerar {"sent": n, "failed": n, "gone": n, "subscriptions": n}.
    Kastar aldrig - en trasig pushkanal får inte stoppa motorn eller HA-notisen.
    """
    result = {"sent": 0, "failed": 0, "gone": 0, "subscriptions": 0}
    now = float(now_ts if now_ts is not None else time.time())
    if dedupe and user_name is None:
        key = hashlib.sha256(f"{category}\x00{title}\x00{message}".encode("utf-8")).hexdigest()
        if now - _recent.get(key, 0) < DEDUPE_SECONDS:
            return result
        _recent[key] = now
        for k in [k for k, t in _recent.items() if now - t > 3600]:
            _recent.pop(k, None)
    payload = build_payload(title, message, category, tag, url=url)
    own_conn = conn is None
    try:
        if own_conn:
            conn_ctx = _db_engine().begin()
            conn = conn_ctx.__enter__()
        try:
            subs = _active_subscriptions(conn, user_name=user_name)
            result["subscriptions"] = len(subs)
            for sub in subs:
                if sub.get("transport") == TRANSPORT_FCM:
                    outcome = send_one_fcm(sub, payload,
                                           post=fcm_post)
                elif sub.get("transport") == TRANSPORT_UNIFIEDPUSH:
                    outcome = send_one(sub, payload, post=post, now_ts=now)
                else:
                    continue            # okänd transport: skicka aldrig blint
                if outcome == "ok":
                    result["sent"] += 1
                    conn.execute(text("UPDATE push_subscriptions SET last_ok_at=:now,"
                                      " fail_count=0 WHERE id=:id"),
                                 {"now": int(now), "id": sub["id"]})
                elif outcome == "gone":
                    result["gone"] += 1
                    conn.execute(text("DELETE FROM push_subscriptions WHERE id=:id"),
                                 {"id": sub["id"]})
                else:
                    result["failed"] += 1
                    conn.execute(text("UPDATE push_subscriptions SET fail_count=fail_count+1"
                                      " WHERE id=:id"), {"id": sub["id"]})
        finally:
            if own_conn:
                conn_ctx.__exit__(None, None, None)
    except Exception as e:
        print(f"⚠️ Pushnotiser kunde inte skickas: {type(e).__name__}")
    return result
