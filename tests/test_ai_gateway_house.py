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


def test_gateway_client_requires_token_and_url(monkeypatch):
    monkeypatch.delenv("EW_PLANNER_TOKEN", raising=False)
    get = lambda k: None  # noqa: E731
    assert gw.mcp_url(get) == "https://energywizzard.profitalgos.com/planner/mcp"
    try:
        gw.request_pairing_code(get)
        raise AssertionError("no token must fail honestly")
    except gw.GatewayError as e:
        assert e.status == 409


# ---- halvor efter #1425 (2027-01-01): WD-import, env-token, autostart ----

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_app(name, relpath, chdir_rel):
    """Importera ewapp/WD app.py som test_natt_c gör (ingen bevakning)."""
    import importlib.util
    import os
    for key, value in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"),
                       ("POSTGRES_DB", "d"), ("DASHBOARD_PASSWORD", "test"),
                       ("EW_NO_WATCH", "1")):
        os.environ.setdefault(key, value)
    from starlette.staticfiles import StaticFiles
    original = StaticFiles.__init__
    StaticFiles.__init__ = lambda self, *a, **kw: original(
        self, *a, **{**kw, "check_dir": False})
    cwd = os.getcwd()
    os.chdir(ROOT / chdir_rel)
    try:
        spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def test_wd_ai_gateway_js_route_serves_file():
    """Halva 1: /ai_gateway.js i WD saknade import plan_clock -> 500,
    AI-kortet syntes aldrig i webben. Rutten ska ge den riktiga filen."""
    mod = _load_app("wd_ai_gateway_halvor", "webdashboard/app.py", "webdashboard")
    resp = mod.ai_gateway_js_wd()
    assert pathlib.Path(resp.path).name == "ai_gateway.js"
    assert pathlib.Path(resp.path).is_file()


def test_env_token_fallback_for_gateway_call_and_flag(monkeypatch):
    """Halva 2: adminhus har tenant-nyckeln bara i EW_PLANNER_TOKEN.
    _gateway_call ska använda den och cloud_planner-flaggan (samma
    planner_token-hjälpare) ska säga True — annars "inte kopplat" fast
    molnet styr. Sparad nyckel vinner; utan båda är det ärligt 409."""
    import urllib.request
    monkeypatch.setenv("EW_PLANNER_TOKEN", "env-nyckel")
    assert gw.planner_token(lambda k: None) == "env-nyckel"
    assert bool(gw.planner_token(lambda k: None)) is True     # cloud_planner
    assert gw.planner_token(lambda k: "sparad") == "sparad"
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, _n=-1):
            return b'{"grants": []}'

    def fake_urlopen(req, timeout=None):
        seen["auth"] = req.headers.get("Authorization")
        seen["url"] = req.full_url
        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert gw.list_grants(lambda k: None) == []
    assert seen["auth"] == "Bearer env-nyckel"
    assert seen["url"].endswith("/mcp/grants")
    monkeypatch.delenv("EW_PLANNER_TOKEN")
    assert gw.planner_token(lambda k: None) == ""
    # ewapp-kortets flagga läser samma hjälpare, inte bara inställningen
    ewapp_src = (ROOT / "ewapp" / "app.py").read_text(encoding="utf-8")
    assert '"cloud_planner": bool(_gw.planner_token(_gw_settings_get))' in ewapp_src
    # compose: ewapp får tokenen (annars död fallback), WD får den aldrig
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    ewapp_block = compose.split("\n  ewapp:\n", 1)[1].split("\n  webdashboard:\n", 1)[0]
    wd_block = compose.split("\n  webdashboard:\n", 1)[1].split("\n  ha-gateway:\n", 1)[0]
    assert "EW_PLANNER_TOKEN=${EW_PLANNER_TOKEN:-}" in ewapp_block
    assert "EW_PLANNER_TOKEN" not in wd_block


def test_snapshot_loop_autostarts_when_gateway_enabled(monkeypatch):
    """Halva 3: efter omstart förnyades snapshoten först när AI-kortet
    öppnades. Lifespan ska autostarta loopen när gatewayn är påslagen —
    och inte starta den när den är avslagen."""
    mod = _load_app("ewapp_ai_gateway_halvor", "ewapp/app.py", "ewapp")
    started = []
    monkeypatch.setattr(mod, "_gw_start", lambda: started.append(True))
    monkeypatch.setattr(mod, "_gw_settings_get",
                        lambda k: True if k == gw.ENABLED_SETTING else None)
    mod._gw_autostart()
    assert started == [True]
    monkeypatch.setattr(mod, "_gw_settings_get", lambda k: None)
    mod._gw_autostart()
    assert started == [True]          # avslagen: ingen ny start
    ewapp_src = (ROOT / "ewapp" / "app.py").read_text(encoding="utf-8")
    lifespan = ewapp_src.split("async def _lifespan", 1)[1].split("yield", 1)[0]
    assert "_gw_autostart()" in lifespan
