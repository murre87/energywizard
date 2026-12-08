"""Core:s eget API (steg 6a av uppdelningen, docs/uppdelning/PLAN.md). Läsdelen först: motorn publicerar vad den vet, och appen och webben kan
läsa det härifrån i stället för att räkna ut det var för sig mot databasen och Home Assistant.

    GET /v1/health                  {"ok": true, "api_version": "1.0.0", "uptime_s": N, "snapshots": [namn]}   (utan token)
    GET /v1/snapshot                alla ögonblicksbilder: {"snapshots": {namn: {"age_s": N, "ts": ISO, "data": ...}}}
    GET /v1/snapshot/<namn>         en ögonblicksbild, 404 om motorn ännu inte publicerat den

AV som standard. EW_CORE_API=1 slår på det, och då MÅSTE EW_CORE_API_TOKEN vara satt (annars startar det inte: ett API utan nyckel är
värre än inget). Alla vägar utom /v1/health kräver `Authorization: Bearer <token>`. Lyssnar på EW_CORE_API_HOST (standard 127.0.0.1, så att
bara ett medvetet val gör det nåbart från andra containrar) och EW_CORE_API_PORT (standard 8620). Bara läsning: andra metoder än GET ger 405.
Bara stdlib, som planner_service.py: inga nya beroenden. Publicering är aldrig blockerande för motorn och kastar aldrig. Felmeddelandena är på engelska: det är ett maskin-till-maskin-API, inte en text användaren ser."""
import hmac
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_VERSION = "1.0.0"
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


class CoreApi:
    def __init__(self, token, host="127.0.0.1", port=8620, clock=time.time):
        if not token:
            raise ValueError("EW_CORE_API_TOKEN saknas: Core-API:t startar inte utan nyckel")
        self._token, self._clock = str(token), clock
        self._snaps, self._lock, self._started = {}, threading.Lock(), clock()
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send_bytes(self, code, body):
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send(self, code, obj):
                self._send_bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

            def _authed(self):
                got = self.headers.get("Authorization", "")
                return got.startswith("Bearer ") and hmac.compare_digest(got[7:].encode(), api._token.encode())

            def do_GET(self):
                path = self.path.split("?", 1)[0].rstrip("/")
                if path == "/v1/health":
                    return self._send(200, api.health())
                if not self._authed():
                    return self._send(401, {"error": "unauthorized: missing or invalid token"})
                if path == "/v1/snapshot":
                    return self._send_bytes(200, api._snapshots_bytes())
                m = re.fullmatch(r"/v1/snapshot/([^/]+)", path)
                if m and _NAME.match(m.group(1)):
                    body = api._snapshot_bytes(m.group(1))
                    return self._send_bytes(200, body) if body is not None else self._send(404, {"error": "snapshot not found (yet)"})
                return self._send(404, {"error": "unknown path"})

            def _no(self):
                self._send(405, {"error": "read-only: only GET is supported"})
            do_POST = do_PUT = do_DELETE = do_PATCH = _no

        self._server = ThreadingHTTPServer((host, int(port)), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, name="core-api", daemon=True)

    def start(self):
        self._thread.start()
        return self

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def publish(self, name, data):
        """Lägger upp senaste värdet för name som oföränderlig JSON. Kastar aldrig och blockerar inte motorn."""
        try:
            if not _NAME.match(str(name)):
                return False
            data_json = json.dumps(data, ensure_ascii=False)     # serialiseras en gång: skyddar mot senare mutering och dubbel serialisering
            ts = self._clock()
            ts_iso = datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")
            with self._lock:
                self._snaps[name] = (ts, ts_iso, data_json)
            return True
        except Exception:
            return False

    def _snapshot_bytes(self, name):
        now = self._clock()
        with self._lock:
            entry = self._snaps.get(name)
        if entry is None:
            return None
        t, ts_iso, data_json = entry
        age = round(now - t, 1)
        return f'{{"age_s": {age}, "ts": {json.dumps(ts_iso)}, "data": {data_json}}}'.encode("utf-8")

    def _snapshots_bytes(self):
        now = self._clock()
        with self._lock:
            items = list(self._snaps.items())
        parts = []
        for n, (t, ts_iso, data_json) in items:
            age = round(now - t, 1)
            parts.append(f'{json.dumps(n)}: {{"age_s": {age}, "ts": {json.dumps(ts_iso)}, "data": {data_json}}}')
        return ('{"snapshots": {' + ", ".join(parts) + "}}").encode("utf-8")

    def snapshots(self):
        now = self._clock()
        with self._lock:
            items = list(self._snaps.items())
        return {n: {"age_s": round(now - t, 1), "ts": ts_iso, "data": json.loads(data_json)}
                for n, (t, ts_iso, data_json) in items}

    def health(self):
        with self._lock:
            names = sorted(self._snaps)
        return {"ok": True, "api_version": API_VERSION, "uptime_s": round(self._clock() - self._started), "snapshots": names}


def from_env(env=None):
    """None när det är avstängt (standard). Startar annars och returnerar API:t; kastar ValueError om token saknas."""
    env = os.environ if env is None else env
    if str(env.get("EW_CORE_API", "")).strip().lower() not in ("1", "true", "på", "yes"):
        return None
    return CoreApi(env.get("EW_CORE_API_TOKEN", ""), env.get("EW_CORE_API_HOST", "127.0.0.1"), int(env.get("EW_CORE_API_PORT", "8620") or 8620)).start()
