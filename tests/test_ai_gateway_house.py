import json
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "smartbox"))
import ai_gateway_house as gw  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402


def conn():
    engine = create_engine("sqlite://")
    return engine, engine.begin()


def providers(**over):
    base = {
        "live": lambda: {"flow": {"grid_w": 100}, "cars": [{"name": "Bil"}],
                         "api_key": "hemlig", "note": "Bearer abcdefgh12345678"},
        "plan": lambda: {"summary": "ladda i natt", "house_id": "x"},
        "history": lambda r: {"range": r, "bought_kwh": 1.0, "email": "a@b.se"},
        "health": lambda: {"ok": True, "problems": [], "shadow_mode": False},
        "diagnostics": lambda h: {"version": "1", "errors": ["token=abc123456"]},
    }
    base.update(over)
    return base


def test_snapshot_scrubbed_same_sections():
    snap = gw.build_snapshot(providers(), shadow_mode=True, version="v1", now=1000)
    assert snap["shadow_mode"] is True and snap["ts"] == 1000
    assert set(snap["history"]) == {"24h", "7d", "30d"}
    blob = json.dumps(snap)
    assert "hemlig" not in blob and "abcdefgh12345678" not in blob
    assert "a@b.se" not in blob and "house_id" not in blob and "abc123456" not in blob


def test_snapshot_missing_section_honest():
    def boom():
        raise ValueError("no live")
    snap = gw.build_snapshot(providers(live=boom), False, "v1", now=1)
    assert "live" not in snap and snap["missing"] == ["live"]


def test_snapshot_size_cap():
    big = lambda: {"blob": "x" * 2000, "rows": list(range(500))}  # noqa: E731
    snap = gw.build_snapshot(providers(diagnostics=lambda h: {"rows": [big()] * 200}),
                             False, "v1", now=1)
    assert len(json.dumps(snap).encode()) <= gw.SNAPSHOT_MAX_BYTES
    assert "diagnostics" in snap.get("truncated", [])


def test_car_shadow_rejected_at_execution():
    called = []
    status, _ = gw.execute_car_command({"car": "Bil", "action": "start"},
                                       lambda c, a: called.append(c) or {"ok": True},
                                       shadow_active=lambda: True)
    assert status == "rejected_shadow" and called == []


def test_car_executed_and_failure_honest():
    ok, _ = gw.execute_car_command({"car": "Bil", "action": "stop"},
                                   lambda c, a: {"ok": True, "msg": "stoppad"},
                                   shadow_active=lambda: False)
    assert ok == "executed"
    bad, msg = gw.execute_car_command({"car": "Bil", "action": "start"},
                                      lambda c, a: {"ok": False, "msg": "svarar inte"},
                                      shadow_active=lambda: False)
    assert bad == "rejected" and "svarar inte" in msg
    inv, _ = gw.execute_car_command({"car": "", "action": "flyg"},
                                    lambda c, a: {"ok": True}, lambda: False)
    assert inv == "rejected"


def test_inbox_flow_car_proposal_results_dedupe():
    engine, ctx = conn()
    with ctx as c:
        gw.save_snapshot(c, {"shadow_mode": False, "ts": 10}, now=10)
        cmds = [{"id": "c1", "kind": "car", "payload": {"car": "Bil", "action": "start"},
                 "expires_at": 9999},
                {"id": "p1", "kind": "proposal",
                 "payload": {"kind": "temperatures", "params": {"temp_cheap": 23}},
                 "expires_at": 9999}]
        assert gw.ingest_commands(c, cmds, now=100) == 2
        assert gw.ingest_commands(c, cmds, now=101) == 0      # aldrig dubbelt
        assert gw.process_inbox(c, lambda car, a: {"ok": True, "msg": "ok"},
                                lambda: False, now=200) == 1
        assert [p["id"] for p in gw.pending_proposals(c)] == ["p1"]
        out = gw.decide_proposal(c, "p1", approve=True,
                                 apply_fn=lambda k, p: "Temperaturer uppdaterade", now=300)
        assert out["status"] == "confirmed"
        results = {r["id"]: r["status"] for r in gw.unsent_results(c)}
        assert results == {"c1": "executed", "p1": "confirmed"}
        body = {"input": {}}
        sent = gw.bridge_attach(body, c, now=400)
        assert body["ai_snapshot"]["ts"] == 10
        assert sorted(sent) == ["c1", "p1"]
        gw.mark_results_sent(c, sent)
        assert gw.unsent_results(c) == []


def test_proposal_rejected_by_owner_and_expired():
    engine, ctx = conn()
    with ctx as c:
        gw.ingest_commands(c, [
            {"id": "p1", "kind": "proposal",
             "payload": {"kind": "shadow_mode", "params": {"active": True}},
             "expires_at": 9999},
            {"id": "p2", "kind": "proposal",
             "payload": {"kind": "shadow_mode", "params": {"active": False}},
             "expires_at": 50}], now=10)
        assert gw.decide_proposal(c, "p1", False, lambda k, p: "x", now=20)["status"] == "rejected"
        try:
            gw.decide_proposal(c, "p2", True, lambda k, p: "x", now=100)
            raise AssertionError("expired proposal must fail")
        except ValueError:
            pass
        assert {r["id"]: r["status"] for r in gw.unsent_results(c)} == {
            "p1": "rejected", "p2": "rejected"}


def test_bridge_strips_commands_and_stale_snapshot_omitted():
    engine, ctx = conn()
    with ctx as c:
        gw.save_snapshot(c, {"ts": 1}, now=1)
        body = {}
        gw.bridge_attach(body, c, now=1 + gw.SNAPSHOT_FRESH_S + 1)
        assert "ai_snapshot" not in body and body["ai_command_results"] == []
        remote = {"log": [], "ai_commands": [
            {"id": "c9", "kind": "car", "payload": {"car": "Bil", "action": "auto"},
             "expires_at": 99999}]}
        assert gw.bridge_handle_response(remote, c) == 1
        assert "ai_commands" not in remote     # beslutet valideras utan extra nyckel


def test_expired_car_not_executed():
    engine, ctx = conn()
    with ctx as c:
        gw.ingest_commands(c, [{"id": "c1", "kind": "car",
                                "payload": {"car": "Bil", "action": "start"},
                                "expires_at": 50}], now=10)
        called = []
        gw.process_inbox(c, lambda car, a: called.append(car) or {"ok": True},
                         lambda: False, now=100)
        assert called == []
        assert gw.unsent_results(c)[0]["status"] == "rejected"


def test_gateway_client_requires_token_and_url():
    get = lambda k: None  # noqa: E731
    assert gw.mcp_url(get) == "https://energywizzard.profitalgos.com/planner/mcp"
    try:
        gw.request_pairing_code(get)
        raise AssertionError("no token must fail honestly")
    except gw.GatewayError as e:
        assert e.status == 409
