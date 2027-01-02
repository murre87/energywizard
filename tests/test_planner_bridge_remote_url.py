"""Tester för EW_PLANNER_URL + EW_PLANNER_TOKEN i smartbox/planner_bridge.py."""
import json
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import plan_contract
import planner_bridge


class _FakeEngine:
    def export_state(self):
        return {"k": 1}

    def evaluate(self, state):
        return {"pump_mode": "CHEAP", "target_room_temp": 21.0, "log": []}


def test_remote_url_sends_bearer_token_and_never_spawns():
    seen = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen["path"] = self.path
            seen["auth"] = self.headers.get("Authorization")
            n = int(self.headers.get("Content-Length") or 0)
            seen["body"] = json.loads(self.rfile.read(n).decode("utf-8"))
            decision = plan_contract.stamp(
                {"pump_mode": "CHEAP", "target_room_temp": 21.0, "log": []},
                "1.0", "1.8.0",
                (seen["body"].get("contract") or {}).get("request_id"))
            resp = json.dumps(decision).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    spawned = []
    try:
        br = planner_bridge.Bridge(
            mode="remote",
            url=f"http://127.0.0.1:{srv.server_address[1]}",
            token="hemlig-saas-nyckel",
            popen=lambda *a, **k: spawned.append(a),
            echo=lambda *a: None,
        )
        assert br.spawn is False
        res = br.evaluate(_FakeEngine(), {"now": datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)})
        assert res["pump_mode"] == "CHEAP"
        assert spawned == []
        assert seen["path"] == "/decide"
        assert seen["auth"] == "Bearer hemlig-saas-nyckel"
        assert seen["body"]["state"] == {"k": 1}
        assert br.stats["remote"] == 1
        assert br.stats["identical"] == 1
        assert br.stats["fallback"] == 0
    finally:
        srv.shutdown()


def test_remote_url_unauthorized_falls_back_to_local():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.send_response(401)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        br = planner_bridge.Bridge(
            mode="remote",
            url=f"http://127.0.0.1:{srv.server_address[1]}",
            token="fel-nyckel",
            echo=lambda *a: None,
        )
        res = br.evaluate(_FakeEngine(), {"now": datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)})
        assert res["pump_mode"] == "CHEAP"
        assert br.stats["fallback"] == 1
        assert br.stats["remote"] == 0
    finally:
        srv.shutdown()


def test_saved_config_heals_rotated_portal_key(tmp_path, monkeypatch):
    # Hus som la till e-post före fixen: nya nyckeln i portal_signup,
    # gammal död i planner_token. Bryggan ska använda den nyaste.
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    ew_settings.update(planner_token="gammal-dod", planner_mode="remote",
                       portal_signup={"api_key": "ny-giltig", "email": "a@b.se"})
    mode, url, tok = planner_bridge._saved_remote_config()
    assert tok == "ny-giltig"
    # Opt-out vinner alltid: ingen självläkning tillbaka på.
    ew_settings.update(planner_opt_out=True)
    assert planner_bridge._saved_remote_config() is None
    ew_settings._cache.update(mtime=None, data={})
