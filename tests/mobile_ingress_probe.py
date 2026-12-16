"""Sond för /mobile/-proxyn (#784), körs i egen process av test_mobile_ingress_784.py.

Laddar webdashboard-appen utan databas (create_engine är lat, lösenordet
kommer från miljön) och stubbar requests mot ewapp, så auth-, roll-,
cookie- och strömningsbeteendet kan provas exakt som i drift.
"""
import asyncio
import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.update(POSTGRES_USER="x", POSTGRES_PASSWORD="y", POSTGRES_DB="z",
                  DASHBOARD_PASSWORD="testpw", SUPERVISOR_TOKEN="tok",
                  EWAPP_URL="http://127.0.0.1:8502", TELEMETRY_STATS_URL="")
sys.path[:0] = [str(ROOT / "webdashboard"), str(ROOT / "smartbox")]
os.chdir(ROOT / "webdashboard")

import app as dash          # noqa: E402
import requests             # noqa: E402
import webauth              # noqa: E402

CALLS = []


class FakeUpstream:
    def __init__(self, status=200, headers=(), chunks=(b"ok",)):
        self.status_code = status
        self._headers = list(headers)
        self._chunks = chunks
        self.raw = type("R", (), {"headers": type("H", (), {"items": lambda s: list(self._headers)})()})()
        self.headers = {}

    def iter_content(self, chunk_size=1):
        yield from self._chunks

    def close(self):
        pass


NEXT = {"resp": FakeUpstream()}


def fake_request(method, url, headers=None, data=None, **kw):
    CALLS.append({"method": method, "url": url, "headers": headers or {}, "data": data})
    if NEXT["resp"] is None:
        raise requests.ConnectionError("ewapp nere")
    return NEXT["resp"]


dash.requests.request = fake_request


def call(method, path, headers=None, body=b"", client="192.168.1.50"):
    hdrs = [(b"host", b"test"), (b"content-length", str(len(body)).encode())]
    hdrs += [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    path_only, _, query = path.partition("?")
    scope = {"type": "http", "http_version": "1.1", "method": method, "scheme": "http",
             "path": path_only, "raw_path": path_only.encode(), "query_string": query.encode(),
             "headers": hdrs, "client": (client, 1234), "server": ("test", 80)}
    sent = [False]
    out = {"status": None, "headers": [], "body": b""}

    async def receive():
        if not sent[0]:
            sent[0] = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.sleep(3600)   # ingen disconnect: annars avbryter StreamingResponse strömmen

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = [(k.decode(), v.decode()) for k, v in msg["headers"]]
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")

    asyncio.run(dash.app(scope, receive, send))
    out["header"] = lambda name: [v for k, v in out["headers"] if k.lower() == name]
    return out


def ew_cookie_ok(cookie_header, role, user):
    pair = [p.strip() for p in cookie_header.split(";") if p.strip().startswith("ew=")][0][3:]
    exp, r, u, sig = pair.split(".", 3)
    secret = webauth.session_key("testpw", "ewapp")
    return (r, u) == (role, user) and int(exp) > time.time() and hmac.compare_digest(
        sig, hmac.new(secret, f"{exp}.{r}.{u}".encode(), hashlib.sha256).hexdigest())


# Utan session proxas ingenting: navigering -> inloggningen, API -> 401.
r = call("GET", "/mobile/")
assert r["status"] == 307 and r["header"]("location") == ["../"], r
r = call("GET", "/mobile/api/state")
assert r["status"] == 401 and not CALLS, r
# Android-appens WebView ska inte hamna på dashboarden: 401 så appen bootstrapar om.
r = call("GET", "/mobile/", headers={"User-Agent": "Mozilla/5.0 (Linux; Android 15) EnergyWizardAndroid/0.3.2"})
assert r["status"] == 401 and not CALLS, r
# Navigering utan session ska aldrig ge rå JSON i appen (2026-12-15):
# begriplig HTML-sida med instruktion, fortfarande 401 så appen bootstrapar om.
assert b"text/html" in r["header"]("content-type")[0].encode(), r["headers"]
assert "Inte inloggad".encode() in r["body"] and b'"detail"' not in r["body"], r["body"]
r = call("GET", "/mobile")
assert r["status"] == 307 and r["header"]("location") == ["mobile/"], r

# Via HA Ingress: HA-användaren blir owner i ewapp, ramen tillåts (SAMEORIGIN).
NEXT["resp"] = FakeUpstream(headers=[("Content-Type", "text/html"),
                                     ("X-Frame-Options", "DENY"),
                                     ("Set-Cookie", "ew2=123.sig; Path=/; HttpOnly; Secure; SameSite=lax")],
                            chunks=(b"<html>mobil</html>",))
r = call("GET", "/mobile/", headers={"X-Ingress-Path": "/api/hassio_ingress/TOK",
                                     "X-Remote-User-Name": "lars",
                                     "Cookie": "ew=forfalskad; ew_web=forfalskad",
                                     "Authorization": "Bearer hemlig"},
         client="172.30.32.2")
assert r["status"] == 200 and r["body"] == b"<html>mobil</html>", r
assert r["header"]("x-frame-options") == ["SAMEORIGIN"], r["headers"]
up = CALLS[-1]
assert up["url"] == "http://127.0.0.1:8502/", up
assert ew_cookie_ok(up["headers"]["cookie"], "owner", "owner")   # kanonisk owner, inte HA-namnet (se /api/secure), up
assert "forfalskad" not in up["headers"]["cookie"]
assert "authorization" not in {k.lower() for k in up["headers"]}
# ew2-kakan scopas till Ingress-prefixet och Secure släpps över http.
sc = r["header"]("set-cookie")
assert sc and "Path=/api/hassio_ingress/TOK/mobile" in sc[0] and "Path=/api/hassio_ingress/TOK/mobile/" not in sc[0] and "Secure" not in sc[0], sc

# Family-session förblir family i ewapp (ingen owner-uppgradering), ew2 följer med.
fam = dash.AUTH.sign(int(time.time()) + 3600, "family", "elin")
NEXT["resp"] = FakeUpstream(headers=[("Content-Type", "application/json")], chunks=(b'{"ok":true}',))
r = call("POST", "/mobile/api/settings?x=1",
         headers={"Cookie": f"ew_web={fam}; ew2=999.abc", "Content-Type": "application/json"},
         body=b'{"a":1}')
assert r["status"] == 200, r
up = CALLS[-1]
assert up["url"] == "http://127.0.0.1:8502/api/settings?x=1" and up["data"] == b'{"a":1}', up
assert ew_cookie_ok(up["headers"]["cookie"], "family", "elin"), up
assert "ew2=999.abc" in up["headers"]["cookie"], up

# SSE strömmas igenom med rätt innehållstyp.
NEXT["resp"] = FakeUpstream(headers=[("Content-Type", "text/event-stream"),
                                     ("Cache-Control", "no-cache")],
                            chunks=(b"retry: 3000\n\n", b'data: {"v": 1}\n\n'))
r = call("GET", "/mobile/api/stream", headers={"Cookie": f"ew_web={fam}"})
assert r["status"] == 200 and b"data:" in r["body"], r
assert r["header"]("content-type") == ["text/event-stream"], r["headers"]

# Redirect från ewapp pekar tillbaka under prefixet; Secure behålls över https.
NEXT["resp"] = FakeUpstream(status=307, headers=[("Location", "/api/state"),
                                                 ("Set-Cookie", "ew=1.owner.owner.sig; Path=/; Secure")],
                            chunks=())
r = call("GET", "/mobile/api/state", headers={"Cookie": f"ew_web={fam}",
                                              "X-Forwarded-Proto": "https"})
assert r["status"] == 307 and r["header"]("location") == ["/mobile/api/state"], r
assert "Secure" in r["header"]("set-cookie")[0], r["headers"]

# Appens Bearer-bootstrap av sessionkakan: Path ska utelämnas, servern vet
# inte reverse proxyns prefix (/wd/mobile) och Path=/mobile matchar aldrig
# /wd/mobile/ - appen fick 401 "Inte inloggad" trots lyckad bootstrap.
class _FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


dash.ENGINE = type("E", (), {"begin": lambda s: _FakeConn()})()
dash.device_tokens.verify_token = lambda conn, raw, client_ip=None: {"role": "owner", "user": "owner"}
NEXT["resp"] = FakeUpstream(
    headers=[("Content-Type", "application/json"),
             ("Set-Cookie", "ew=1.owner.owner.sig; Path=/; HttpOnly; Secure; SameSite=lax")],
    chunks=(b'{"ok":true}',))
r = call("POST", "/mobile/api/mobile/session",
         headers={"Authorization": "Bearer ewt_test", "X-Forwarded-Proto": "https",
                  "User-Agent": "EnergyWizardAndroid/0.3.3"},
         body=b"{}")
assert r["status"] == 200, r
sc = r["header"]("set-cookie")
assert sc and "Path=" not in sc[0] and "Secure" in sc[0] and "HttpOnly" in sc[0], sc
assert CALLS[-1]["headers"].get("authorization") == "Bearer ewt_test", CALLS[-1]

# ewapp nere -> ärlig 502, inte 500.
NEXT["resp"] = None
r = call("GET", "/mobile/api/state", headers={"Cookie": f"ew_web={fam}"})
assert r["status"] == 502 and json.loads(r["body"])["detail"], r

print("mobile-ingress-probe ok")
