"""Pushnotiser till appen (UnifiedPush/WebPush, smartbox/push_notify.py).

Täcker: endpoint-validering med SSRF-vakt, registrering utan att endpoint/
nycklar någonsin läcker via metadata, VAPID, RFC 8291-kryptering (dekrypteras
oberoende i testet), sändning med headers, 404/410-städning, återkallad
enhetstoken, dedupe mot spam och att notifier.send_emil når pushkanalen även
utan HA-telefon (rent Docker-hushåll) men respekterar avstängda kategorier.
"""
import base64
import json
import os

import pytest
from sqlalchemy import create_engine, text

import push_notify


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def b64u_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@pytest.fixture()
def engine():
    eng = create_engine("sqlite+pysqlite:///:memory:", future=True)
    with eng.begin() as c:
        push_notify.ensure_table(c)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def settings_tmp(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    push_notify._recent.clear()
    yield
    ew_settings._cache.update(mtime=None, data={})


PUBLIC = lambda host: ["93.184.216.34"]          # noqa: E731 - publik testadress
ENDPOINT = "https://ntfy.sh/upAbC123xYz?up=1"


def make_keys():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, b64u(pub), b64u(os.urandom(16))


# --- endpoint-validering -------------------------------------------------------

@pytest.mark.parametrize("endpoint", [
    "http://ntfy.sh/up1",                          # klartext
    "https://user:pw@ntfy.sh/up1",                 # användaruppgifter
    "https://127.0.0.1/up1",
    "https://192.168.1.10/up1",
    "https://10.0.0.5/up1",
    "https://[::1]/up1",
    "https://localhost/up1",
    "https://nas.local/up1",
    "https://ntfy.sh/" + "x" * 1100,               # för lång
    "inte en url",
    "",
])
def test_validate_endpoint_rejects(endpoint):
    with pytest.raises(ValueError):
        push_notify.validate_endpoint(endpoint, resolver=PUBLIC)


def test_validate_endpoint_rejects_private_dns_answer():
    with pytest.raises(ValueError):
        push_notify.validate_endpoint(ENDPOINT, resolver=lambda h: ["192.168.1.5"])


def test_validate_endpoint_accepts_public_and_allow_private_override():
    assert push_notify.validate_endpoint(ENDPOINT, resolver=PUBLIC) == ENDPOINT
    assert push_notify.validate_endpoint(
        "https://192.168.1.10/up1", allow_private=True) == "https://192.168.1.10/up1"


# --- registrering / metadata -----------------------------------------------------

def test_register_never_leaks_endpoint_or_keys(engine):
    _priv, p256dh, auth = make_keys()
    with engine.begin() as c:
        meta = push_notify.register(c, endpoint=ENDPOINT, p256dh=p256dh, auth=auth,
                                    user_name="owner", role="owner", token_id="tok_1",
                                    device_name="Pixel", resolver=PUBLIC)
        listed = push_notify.list_meta(c)
    for blob in (str(meta), str(listed)):
        assert ENDPOINT not in blob and "upAbC123" not in blob
        assert p256dh not in blob and auth not in blob
    assert meta["encrypted"] is True and listed[0]["device_name"] == "Pixel"


def test_register_rejects_guest_and_bad_keys(engine):
    with engine.begin() as c:
        with pytest.raises(ValueError):
            push_notify.register(c, endpoint=ENDPOINT, user_name="g", role="guest",
                                 resolver=PUBLIC)
        with pytest.raises(ValueError):
            push_notify.register(c, endpoint=ENDPOINT, p256dh="AAAA", auth="AAAA",
                                 user_name="owner", role="owner", resolver=PUBLIC)


def test_reregister_updates_instead_of_duplicating(engine):
    with engine.begin() as c:
        push_notify.register(c, endpoint=ENDPOINT, user_name="elin", role="family",
                             resolver=PUBLIC, now_ts=1000)
        push_notify.register(c, endpoint=ENDPOINT, user_name="elin", role="family",
                             device_name="Ny telefon", resolver=PUBLIC, now_ts=2000)
        listed = push_notify.list_meta(c, user_name="elin")
    assert len(listed) == 1 and listed[0]["device_name"] == "Ny telefon"


def test_unregister_own_only_unless_owner(engine):
    with engine.begin() as c:
        push_notify.register(c, endpoint=ENDPOINT, user_name="elin", role="family",
                             resolver=PUBLIC)
        assert push_notify.unregister(c, endpoint=ENDPOINT, user_name="annan",
                                      role="family") is False
        assert push_notify.unregister(c, endpoint=ENDPOINT, user_name="elin",
                                      role="family") is True
        assert push_notify.list_meta(c) == []


# --- VAPID + kryptering -----------------------------------------------------------

def test_vapid_key_is_stable_and_public_part_is_65_bytes():
    first = push_notify.vapid_public_key()
    assert first == push_notify.vapid_public_key()
    assert len(b64u_decode(first)) == 65 and b64u_decode(first)[0] == 0x04


def test_vapid_authorization_jwt_verifies():
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    from cryptography.hazmat.primitives import hashes
    header = push_notify._vapid_authorization(ENDPOINT, now_ts=1_700_000_000)
    assert header.startswith("vapid t=")
    jwt, _, k = header[len("vapid t="):].partition(", k=")
    assert k == push_notify.vapid_public_key()
    h, claims, sig = jwt.split(".")
    assert json.loads(b64u_decode(claims))["aud"] == "https://ntfy.sh"
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64u_decode(k))
    raw = b64u_decode(sig)
    der = utils.encode_dss_signature(int.from_bytes(raw[:32], "big"),
                                     int.from_bytes(raw[32:], "big"))
    pub.verify(der, f"{h}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))  # kastar om fel


def decrypt_webpush(body: bytes, ua_priv, auth_b64: str) -> bytes:
    """Oberoende RFC 8291/8188-dekryptering, som distributören/appen gör."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives import serialization
    salt, record_size = body[:16], int.from_bytes(body[16:20], "big")
    keyid_len = body[20]
    as_pub = body[21:21 + keyid_len]
    ciphertext = body[21 + keyid_len:]
    assert record_size == 4096 and keyid_len == 65
    ua_pub = ua_priv.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = ua_priv.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))

    def hkdf(s, ikm, info, length):
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=s, info=info).derive(ikm)

    ikm = hkdf(b64u_decode(auth_b64), shared, b"WebPush: info\x00" + ua_pub + as_pub, 32)
    cek = hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


def test_encrypt_payload_roundtrip():
    priv, p256dh, auth = make_keys()
    body = push_notify.encrypt_payload("Hej åäö 🔔".encode(), p256dh, auth)
    assert decrypt_webpush(body, priv, auth) == "Hej åäö 🔔".encode()


# --- sändning ---------------------------------------------------------------------

class FakeResp:
    def __init__(self, code):
        self.status_code = code


def test_send_all_encrypted_headers_and_gone_cleanup(engine):
    priv, p256dh, auth = make_keys()
    gone_ep = "https://ntfy.sh/upGone123?up=1"
    with engine.begin() as c:
        push_notify.register(c, endpoint=ENDPOINT, p256dh=p256dh, auth=auth,
                             user_name="owner", role="owner", resolver=PUBLIC)
        push_notify.register(c, endpoint=gone_ep, user_name="elin", role="family",
                             resolver=PUBLIC)
    calls = []

    def post(url, data=None, headers=None, timeout=None):
        calls.append((url, data, headers))
        return FakeResp(410 if url == gone_ep else 201)

    with engine.begin() as c:
        result = push_notify.send_all("🚨 Larm", "Pumpen larmar", category="varmepump",
                                      tag="pump_alarm", conn=c, post=post, now_ts=5000)
        remaining = push_notify.list_meta(c)
    assert result == {"sent": 1, "failed": 0, "gone": 1, "subscriptions": 2}
    assert len(remaining) == 1 and remaining[0]["last_ok_at"] == 5000
    url, data, headers = calls[0]
    assert headers["Content-Encoding"] == "aes128gcm"
    assert headers["Urgency"] == "high" and headers["Topic"] == "pump_alarm"
    assert headers["Authorization"].startswith("vapid t=")
    payload = json.loads(decrypt_webpush(data, priv, auth))
    assert payload["title"] == "🚨 Larm" and payload["category"] == "varmepump"


def test_send_all_plain_fallback_without_keys(engine):
    with engine.begin() as c:
        push_notify.register(c, endpoint=ENDPOINT, user_name="owner", role="owner",
                             resolver=PUBLIC)
    seen = {}
    with engine.begin() as c:
        result = push_notify.send_all("Titel", "Text", category="pris", conn=c,
                                      post=lambda url, data=None, headers=None, timeout=None:
                                      seen.update(data=data, headers=headers) or FakeResp(200),
                                      now_ts=6000)
    assert result["sent"] == 1
    assert json.loads(seen["data"])["message"] == "Text"
    assert "Authorization" not in seen["headers"]


def test_send_all_dedupes_same_notification(engine):
    with engine.begin() as c:
        push_notify.register(c, endpoint=ENDPOINT, user_name="owner", role="owner",
                             resolver=PUBLIC)
    posts = []
    post = lambda *a, **k: posts.append(1) or FakeResp(200)   # noqa: E731
    with engine.begin() as c:
        push_notify.send_all("Samma", "Text", category="system", conn=c, post=post, now_ts=10000)
        again = push_notify.send_all("Samma", "Text", category="system", conn=c, post=post,
                                     now_ts=10030)
        later = push_notify.send_all("Samma", "Text", category="system", conn=c, post=post,
                                     now_ts=10000 + push_notify.DEDUPE_SECONDS + 1)
    assert len(posts) == 2 and again["sent"] == 0 and later["sent"] == 1


def test_revoked_device_token_stops_push(engine):
    import device_tokens
    with engine.begin() as c:
        raw, meta = device_tokens.create_token(c, name="Pixel", role="owner",
                                               created_by="owner", now_ts=1000)
        push_notify.register(c, endpoint=ENDPOINT, user_name="owner", role="owner",
                             token_id=meta["id"], resolver=PUBLIC)
        device_tokens.revoke_token(c, meta["id"], revoked_by="owner")
    posts = []
    with engine.begin() as c:
        result = push_notify.send_all("T", "M", category="system", conn=c,
                                      post=lambda *a, **k: posts.append(1) or FakeResp(200),
                                      now_ts=20000)
    assert result["subscriptions"] == 0 and posts == []


# --- notifier-integration -----------------------------------------------------------

def test_send_emil_reaches_push_without_ha_phone(monkeypatch):
    import notifier
    sent = {}
    monkeypatch.setattr(notifier, "recipients", lambda: [])
    monkeypatch.setattr(push_notify, "send_all",
                        lambda title, message, category=None, tag=None, url=None:
                        sent.update(title=title, category=category, tag=tag, url=url)
                        or {"sent": 1, "failed": 0, "gone": 0, "subscriptions": 1})
    assert notifier.send_emil("✨ Registrera", "Text",
                              {"tag": "portal_signup", "url": "#/historik"},
                              key="system") is True
    assert sent["category"] == "system" and sent["tag"] == "portal_signup"
    assert sent["url"] == "#/historik"          # djup-länk följer med (#954)


def test_send_emil_muted_category_sends_no_push(monkeypatch):
    import ew_settings
    import notifier
    ew_settings.update(notify_off=["system"])
    monkeypatch.setattr(notifier, "recipients", lambda: [])
    monkeypatch.setattr(push_notify, "send_all",
                        lambda *a, **k: pytest.fail("push skickades trots avstängd kategori"))
    assert notifier.send_emil("✨ Registrera", "Text", key="system") is False


def test_ewapp_push_endpoints_require_bearer_and_hide_endpoint():
    src = open(os.path.join(os.path.dirname(__file__), "..", "ewapp", "app.py"),
               encoding="utf-8").read()
    for route in ('@app.get("/api/mobile/push")', '@app.post("/api/mobile/push")',
                  '@app.post("/api/mobile/push/unregister")',
                  '@app.post("/api/mobile/push/test")'):
        assert route in src
    assert '"/api/mobile/push"' in src.split("role == \"family\"")[1].split("\n")[0]


# --- FCM-transport (2027-01-01: push utan ntfy) ---------------------------------
FCM_TOKEN = "dGVzdA:APA91b" + "x" * 100


def test_fcm_register_hides_token(engine):
    with engine.begin() as c:
        meta = push_notify.register(c, endpoint=FCM_TOKEN, user_name="Emil",
                                    role="owner", transport="fcm",
                                    device_name="Pixel")
        assert meta["transport"] == "fcm" and meta["encrypted"] is False
        listed = push_notify.list_meta(c)
    assert FCM_TOKEN not in json.dumps(listed)


def test_fcm_register_rejects_bad_token(engine):
    with engine.begin() as c:
        with pytest.raises(ValueError):
            push_notify.register(c, endpoint="https://ntfy.sh/x", user_name="Emil",
                                 role="owner", transport="fcm")
        with pytest.raises(ValueError):
            push_notify.register(c, endpoint=ENDPOINT, user_name="Emil",
                                 role="owner", transport="okand", resolver=PUBLIC)


def test_fcm_send_all_via_planner_relay(engine, monkeypatch):
    monkeypatch.setenv("EW_PLANNER_TOKEN", "husnyckel-test")
    calls = []

    def fcm_post(url, body, headers):
        calls.append((url, body, headers))
        return 200, {"ok": True, "gone": False}

    with engine.begin() as c:
        push_notify.register(c, endpoint=FCM_TOKEN, user_name="Emil",
                             role="owner", transport="fcm")
        result = push_notify.send_all("Larm", "Pumpen", category="varmepump",
                                      tag="pump", conn=c, fcm_post=fcm_post,
                                      dedupe=False)
    assert result["sent"] == 1 and result["subscriptions"] == 1
    url, body, headers = calls[0]
    assert url.endswith("/push/send")
    assert body["fcm_token"] == FCM_TOKEN
    assert body["payload"]["category"] == "varmepump"
    assert headers["Authorization"] == "Bearer husnyckel-test"


def test_fcm_gone_removes_subscription(engine, monkeypatch):
    monkeypatch.setenv("EW_PLANNER_TOKEN", "husnyckel-test")
    with engine.begin() as c:
        push_notify.register(c, endpoint=FCM_TOKEN, user_name="Emil",
                             role="owner", transport="fcm")
        result = push_notify.send_all(
            "Hej", "Text", conn=c, dedupe=False,
            fcm_post=lambda u, b, h: (200, {"ok": False, "gone": True}))
        assert result["gone"] == 1
        assert push_notify.list_meta(c) == []


def test_fcm_without_planner_key_fails_honestly(engine, monkeypatch):
    monkeypatch.delenv("EW_PLANNER_TOKEN", raising=False)
    with engine.begin() as c:
        push_notify.register(c, endpoint=FCM_TOKEN, user_name="Emil",
                             role="owner", transport="fcm")
        result = push_notify.send_all("Hej", "Text", conn=c, dedupe=False)
    assert result["sent"] == 0 and result["failed"] == 1
