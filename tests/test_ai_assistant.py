"""AI-assistent med scope (Emil 2026-12-31): OAuth+PKCE, scope-grind,
gränser, skuggläge, förslag som ägaren bekräftar, återkallning, sanering."""
import base64
import hashlib
import os
import sys

import pytest
from sqlalchemy import create_engine

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))
import ai_assistant as ai  # noqa: E402


@pytest.fixture()
def conn():
    engine = create_engine("sqlite://")
    with engine.begin() as c:
        ai.ensure_tables(c)
        yield c


def _pkce():
    verifier = "test-verifier-0123456789-abcdefghijklmnopqrstuvwxyz"
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _grant(conn, scopes=("ew.read",), days=30, limit=2):
    client = ai.register_client(conn, {"client_name": "TestAI",
                                       "redirect_uris": ["https://ai.example/cb"],
                                       "token_endpoint_auth_method": "none"})
    _verifier, challenge = _pkce()
    rid = ai.create_auth_request(conn, {
        "response_type": "code", "client_id": client["client_id"],
        "redirect_uri": "https://ai.example/cb", "state": "xyz",
        "code_challenge": challenge, "code_challenge_method": "S256",
        "scope": " ".join(scopes)})
    req = ai.get_auth_request(conn, rid)
    url = ai.approve_auth_request(conn, rid, req["nonce"], scopes=list(scopes),
                                  days=days, max_control_per_day=limit,
                                  approved_by="owner")
    code = url.split("code=")[1].split("&")[0]
    tokens = ai.exchange_code(conn, {"code": code, "client_id": client["client_id"],
                                     "redirect_uri": "https://ai.example/cb",
                                     "code_verifier": _verifier})
    return client, tokens


def _providers(**over):
    base = {"live": lambda: {"flow": {"net_w": 100}, "house_id": "hemlig",
                             "nested": {"api_token": "x", "ok": 1}},
            "plan": lambda: {"items": []},
            "history": lambda r: {"range": r},
            "health": lambda: {"problems": []},
            "diagnostics": lambda h: {"errors": []},
            "control_car": lambda car, action: {"ok": True, "car": car, "action": action}}
    base.update(over)
    return base


def test_standard_scope_ar_bara_lasning(conn):
    _client, tokens = _grant(conn)
    grant = ai.authenticate(conn, tokens["access_token"])
    names = [t["name"] for t in ai.tools_for(grant)]
    assert names == ["ew_get_live", "ew_get_plan", "ew_get_history", "ew_get_health"]
    ok, out = ai.call_tool(conn, grant, "ew_control_car",
                           {"car": "a", "action": "start"}, _providers())
    assert not ok and "ew.control" in out["error"]
    ok, out = ai.call_tool(conn, grant, "ew_get_diagnostics", {}, _providers())
    assert not ok and "ew.diagnostics" in out["error"]


def test_ingen_godtycklig_api_lasning(conn):
    _client, tokens = _grant(conn, scopes=ai.ALL_SCOPES)
    grant = ai.authenticate(conn, tokens["access_token"])
    for tool in ("ew_get_settings", "get_state", "/api/settings", "ew_run_sql"):
        ok, out = ai.call_tool(conn, grant, tool, {}, _providers())
        assert not ok and "no general API" in out["error"]


def test_utdata_saneras(conn):
    _client, tokens = _grant(conn)
    grant = ai.authenticate(conn, tokens["access_token"])
    ok, out = ai.call_tool(conn, grant, "ew_get_live", {}, _providers())
    assert ok and "house_id" not in out and "api_token" not in out["nested"]


def test_pkce_och_engangskod(conn):
    client = ai.register_client(conn, {"redirect_uris": ["https://ai.example/cb"],
                                       "token_endpoint_auth_method": "none"})
    _v, challenge = _pkce()
    rid = ai.create_auth_request(conn, {
        "response_type": "code", "client_id": client["client_id"],
        "redirect_uri": "https://ai.example/cb", "code_challenge": challenge,
        "code_challenge_method": "S256"})
    req = ai.get_auth_request(conn, rid)
    url = ai.approve_auth_request(conn, rid, req["nonce"], scopes=["ew.read"],
                                  days=30, max_control_per_day=10, approved_by="owner")
    code = url.split("code=")[1]
    with pytest.raises(ValueError):
        ai.exchange_code(conn, {"code": code, "client_id": client["client_id"],
                                "redirect_uri": "https://ai.example/cb",
                                "code_verifier": "fel-verifier"})
    ai.exchange_code(conn, {"code": code, "client_id": client["client_id"],
                            "redirect_uri": "https://ai.example/cb",
                            "code_verifier": _v})
    with pytest.raises(ValueError):  # koden är förbrukad
        ai.exchange_code(conn, {"code": code, "client_id": client["client_id"],
                                "redirect_uri": "https://ai.example/cb",
                                "code_verifier": _v})


def test_redirect_och_pkce_kravs(conn):
    with pytest.raises(ValueError):
        ai.register_client(conn, {"redirect_uris": ["http://evil.example/cb"]})
    client = ai.register_client(conn, {"redirect_uris": ["https://ai.example/cb"]})
    with pytest.raises(ValueError):  # annan redirect än registrerad
        ai.create_auth_request(conn, {"response_type": "code",
                                      "client_id": client["client_id"],
                                      "redirect_uri": "https://evil.example/cb",
                                      "code_challenge": "x", "code_challenge_method": "S256"})
    with pytest.raises(ValueError):  # ingen PKCE
        ai.create_auth_request(conn, {"response_type": "code",
                                      "client_id": client["client_id"],
                                      "redirect_uri": "https://ai.example/cb"})


def test_styrning_hogst_90_dygn_och_dygnsgrans(conn):
    import time
    _client, tokens = _grant(conn, scopes=ai.ALL_SCOPES, days=365, limit=2)
    grant = ai.authenticate(conn, tokens["access_token"])
    assert grant["expires_at"] - int(time.time()) <= 90 * 86400 + 60
    for _ in range(2):
        ok, _out = ai.call_tool(conn, grant, "ew_control_car",
                                {"car": "a", "action": "start"}, _providers())
        assert ok
    ok, out = ai.call_tool(conn, grant, "ew_control_car",
                           {"car": "a", "action": "start"}, _providers())
    assert not ok and "limit" in out["error"]


def test_bestande_andring_ar_bara_forslag(conn):
    _client, tokens = _grant(conn, scopes=ai.ALL_SCOPES)
    grant = ai.authenticate(conn, tokens["access_token"])
    ok, out = ai.call_tool(conn, grant, "ew_propose_change",
                           {"kind": "temperatures", "params": {"temp_cheap": 23}},
                           _providers())
    assert ok and out["status"] == "pending" and "Not applied" in out["note"]
    applied = []
    res = ai.decide_proposal(conn, out["proposal_id"], approve=True,
                             decided_by="owner",
                             apply_fn=lambda k, p: applied.append((k, p)) or "klart")
    assert res["status"] == "confirmed" and applied == [("temperatures", {"temp_cheap": 23.0})]
    ok, st = ai.call_tool(conn, grant, "ew_get_proposal_status",
                          {"proposal_id": out["proposal_id"]}, _providers())
    assert ok and st["status"] == "confirmed"


def test_forslag_valideras(conn):
    _client, tokens = _grant(conn, scopes=ai.ALL_SCOPES)
    grant = ai.authenticate(conn, tokens["access_token"])
    for params in ({"temp_cheap": 99}, {"temp_cheap": 20, "temp_expensive": 21}, {}):
        ok, _out = ai.call_tool(conn, grant, "ew_propose_change",
                                {"kind": "temperatures", "params": params}, _providers())
        assert not ok
    ok, _out = ai.call_tool(conn, grant, "ew_propose_change",
                            {"kind": "unlock_door", "params": {}}, _providers())
    assert not ok


def test_aterkallning_dodar_tokens(conn):
    _client, tokens = _grant(conn, scopes=ai.ALL_SCOPES)
    grant = ai.authenticate(conn, tokens["access_token"])
    assert ai.revoke_grant(conn, grant["id"], "owner")
    assert ai.authenticate(conn, tokens["access_token"]) is None
    with pytest.raises(ValueError):
        ai.refresh_tokens(conn, {"refresh_token": tokens["refresh_token"]})


def test_refresh_roterar(conn):
    _client, tokens = _grant(conn)
    new = ai.refresh_tokens(conn, {"refresh_token": tokens["refresh_token"]})
    assert new["access_token"] != tokens["access_token"]
    with pytest.raises(ValueError):  # gamla refresh är förbrukad
        ai.refresh_tokens(conn, {"refresh_token": tokens["refresh_token"]})


def test_mcp_protokoll(conn):
    _client, tokens = _grant(conn)
    grant = ai.authenticate(conn, tokens["access_token"])
    init = ai.mcp_handle(conn, grant, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                       "params": {"protocolVersion": "2025-03-26"}},
                         _providers())
    assert init["result"]["serverInfo"]["name"] == "energywizard"
    assert ai.mcp_handle(conn, grant, {"method": "notifications/initialized"},
                         _providers()) is None
    call = ai.mcp_handle(conn, grant, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                       "params": {"name": "ew_get_health", "arguments": {}}},
                         _providers())
    assert call["result"]["isError"] is False
    bad = ai.mcp_handle(conn, grant, {"jsonrpc": "2.0", "id": 3, "method": "resources/read"},
                        _providers())
    assert bad["error"]["code"] == -32601


def test_http_flode_register_samtycke_token_mcp(tmp_path, monkeypatch):
    """Hela vägen över HTTP i ewapp: registrering, ägarens samtycke,
    tokenbyte med PKCE, MCP initialize/tools, gäst/utan token nekas."""
    import importlib
    import re
    import time as _time
    from urllib.parse import urlencode

    for k, v in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"),
                 ("POSTGRES_DB", "d"), ("EW_TEST_NO_TELEMETRY", "1")):
        os.environ.setdefault(k, v)
    monkeypatch.setenv("EW_AI_ASSISTANT", "1")  # flaggan: av som standard
    monkeypatch.syspath_prepend(os.path.join(ROOT, "ewapp"))
    sys.modules.pop("app", None)
    os.makedirs(os.path.join(ROOT, "ewapp", "static", "icons"), exist_ok=True)
    cwd = os.getcwd()
    os.chdir(os.path.join(ROOT, "ewapp"))
    try:
        mod = importlib.import_module("app")
    finally:
        os.chdir(cwd)
    from asgi_client import ASGIClient
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(mod, "ENGINE", create_engine(f"sqlite:///{tmp_path}/ai.db"))
    monkeypatch.setattr(mod, "_ENV_PASSWORD", "testlosen")
    monkeypatch.setattr(mod, "PASSWORD", "testlosen")
    from webauth import session_key
    monkeypatch.setattr(mod, "SECRET", session_key("testlosen", "ewapp"))
    client = ASGIClient(mod.app)
    owner = {"cookie": "ew=" + mod._sign(int(_time.time()) + 3600, "owner", "owner")}

    meta = client.get("/.well-known/oauth-authorization-server")
    assert meta.status_code == 200 and meta.json()["code_challenge_methods_supported"] == ["S256"]

    reg = client.post("/oauth/register", json={
        "client_name": "TestAI", "redirect_uris": ["https://ai.example/cb"],
        "token_endpoint_auth_method": "none"})
    assert reg.status_code == 201
    cid = reg.json()["client_id"]
    verifier, challenge = _pkce()
    q = urlencode({"response_type": "code", "client_id": cid,
                   "redirect_uri": "https://ai.example/cb", "state": "s1",
                   "code_challenge": challenge, "code_challenge_method": "S256",
                   "scope": "ew.read ew.control"})
    assert client.get(f"/oauth/authorize?{q}").status_code == 401  # ingen ägare
    page = client.get(f"/oauth/authorize?{q}", headers=owner)
    assert page.status_code == 200 and "TestAI" in page.text
    rid = re.search(r'name="rid" value="([^"]+)"', page.text).group(1)
    nonce = re.search(r'name="nonce" value="([^"]+)"', page.text).group(1)
    # Ägaren godkänner bara läsning (kryssar inte i styrning).
    resp = client.post("/oauth/authorize", headers=owner, data={
        "rid": rid, "nonce": nonce, "decision": "approve", "days": "30",
        "max_control": "5"})
    assert resp.status_code == 302
    loc = dict(resp.headers)["location"]
    code = loc.split("code=")[1].split("&")[0]
    tok = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": cid,
        "redirect_uri": "https://ai.example/cb", "code_verifier": verifier})
    assert tok.status_code == 200 and tok.json()["scope"] == "ew.read"
    bearer = {"authorization": "Bearer " + tok.json()["access_token"]}

    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1,
                                     "method": "tools/list"}).status_code == 401
    tools = client.post("/mcp", headers=bearer, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()
    names = [t["name"] for t in tools["result"]["tools"]]
    assert "ew_get_live" in names and "ew_control_car" not in names

    overview = client.get("/api/ai", headers=owner)
    assert overview.status_code == 200
    assert overview.json()["grants"][0]["client_name"] == "TestAI"
    assert client.get("/api/ai").status_code == 401
    guest = {"cookie": "ew=" + mod._sign(int(_time.time()) + 3600, "guest", "guest")}
    assert client.get("/api/ai", headers=guest).status_code == 403
    sys.modules.pop("app", None)  # webdashboard-testerna importerar sin egen app


def test_flaggan_av_som_standard():
    """Emils hus först: utan EW_AI_ASSISTANT=1 är kopplingen av."""
    src = open(os.path.join(ROOT, "ewapp", "app.py"), encoding="utf-8").read()
    assert 'os.environ.get("EW_AI_ASSISTANT"' in src
    assert "if not _ai_enabled():" in src
    # WD proxar MCP/OAuth till ewapp, annars når AI:n aldrig /mcp utifrån.
    wd = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    for route in ('"/mcp"', '"/oauth/authorize"', '"/oauth/token"',
                  '"/oauth/register"', '"/.well-known/oauth-protected-resource"'):
        assert route in wd, route


def test_dcr_konfidentiell_klient_utan_klientid_for_hand(conn):
    # Muse m.fl.: utelämnad metod = client_secret_basic med utfärdad secret (RFC 7591)
    c = ai.register_client(conn, {"client_name": "Muse",
                                  "redirect_uris": ["https://agent.meta.ai/cb"]})
    assert c["token_endpoint_auth_method"] == "client_secret_basic"
    assert c["client_secret"] and c["client_id_issued_at"] and c["scope"]
    verifier, challenge = _pkce()
    rid = ai.create_auth_request(conn, {
        "response_type": "code", "client_id": c["client_id"],
        "redirect_uri": "https://agent.meta.ai/cb", "state": "s",
        "code_challenge": challenge, "code_challenge_method": "S256", "scope": "ew.read"})
    req = ai.get_auth_request(conn, rid)
    url = ai.approve_auth_request(conn, rid, req["nonce"], scopes=["ew.read"], days=30,
                                  max_control_per_day=2, approved_by="owner",
                                  issuer="https://hus.example")
    assert "iss=https%3A%2F%2Fhus.example" in url
    code = url.split("code=")[1].split("&")[0]
    with pytest.raises(ValueError):
        ai.exchange_code(conn, {"code": code, "client_id": c["client_id"],
                                "redirect_uri": "https://agent.meta.ai/cb",
                                "code_verifier": verifier})
    tokens = ai.exchange_code(conn, {"code": code, "client_id": c["client_id"],
                                     "client_secret": c["client_secret"],
                                     "redirect_uri": "https://agent.meta.ai/cb",
                                     "code_verifier": verifier})
    assert tokens["access_token"]


def test_dcr_publik_klient_fortsatter_funka(conn):
    c = ai.register_client(conn, {"redirect_uris": ["https://ai.example/cb"],
                                  "token_endpoint_auth_method": "none"})
    assert c["token_endpoint_auth_method"] == "none" and "client_secret" not in c


def test_cimd_claude_identitet(conn, monkeypatch):
    cid = "https://claude.ai/oauth/claude-code-client-metadata"
    monkeypatch.setattr(ai, "_fetch_cimd", lambda u: {
        "name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
        "auth_method": "none"})
    _v, challenge = _pkce()
    rid = ai.create_auth_request(conn, {
        "response_type": "code", "client_id": cid,
        "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "state": "s",
        "code_challenge": challenge, "code_challenge_method": "S256", "scope": "ew.read"})
    assert ai.get_auth_request(conn, rid)["client_name"] == "Claude"
