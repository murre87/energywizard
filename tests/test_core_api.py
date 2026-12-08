"""Core:s API (steg 6a): av som standard, kräver token, bara läsning, publicering som aldrig kastar, och motorn kopplad till det."""
import json
import os
import sys
import urllib.error
import urllib.request

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import core_api

TOKEN = "t" * 24


def get(api, path, token=TOKEN, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:{api.port}{path}", method=method, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


@pytest.fixture
def api():
    now = [1000.0]
    a = core_api.CoreApi(TOKEN, port=0, clock=lambda: now[0]).start()
    a.now = now
    yield a
    a.close()


def test_av_som_standard_och_utan_token_startar_det_inte():
    assert core_api.from_env({}) is None
    assert core_api.from_env({"EW_CORE_API": "0"}) is None
    with pytest.raises(ValueError):
        core_api.from_env({"EW_CORE_API": "1"})
    with pytest.raises(ValueError):
        core_api.CoreApi("")


def test_health_kraver_ingen_token_resten_gor(api):
    code, body = get(api, "/v1/health", token=None)
    assert code == 200 and body["ok"] is True and body["api_version"] == core_api.API_VERSION and body["snapshots"] == []
    for path in ("/v1/snapshot", "/v1/snapshot/decision"):
        assert get(api, path, token=None)[0] == 401
        assert get(api, path, token="fel")[0] == 401
        assert get(api, path, token=TOKEN[:-1])[0] == 401


def test_publicera_och_las_med_ålder(api):
    assert api.publish("decision", {"pump_mode": "CHEAP", "log": ["å", "ä"]}) is True
    api.now[0] += 12.5
    code, snap = get(api, "/v1/snapshot/decision")
    assert code == 200 and snap["data"] == {"pump_mode": "CHEAP", "log": ["å", "ä"]} and snap["age_s"] == 12.5
    code, allsnaps = get(api, "/v1/snapshot")
    assert code == 200 and list(allsnaps["snapshots"]) == ["decision"]
    assert get(api, "/v1/health", token=None)[1]["snapshots"] == ["decision"]
    api.publish("decision", {"pump_mode": "EXPENSIVE"})                       # nytt värde ersätter, åldern börjar om
    assert get(api, "/v1/snapshot/decision")[1]["data"] == {"pump_mode": "EXPENSIVE"} and get(api, "/v1/snapshot/decision")[1]["age_s"] == 0.0


def test_okänd_bild_och_okänd_väg_ger_404(api):
    assert get(api, "/v1/snapshot/finns_inte")[0] == 404
    assert get(api, "/v1/snapshot/Ogiltigt-Namn")[0] == 404
    assert get(api, "/v1/annat")[0] == 404


def test_bara_läsning(api):
    for m in ("POST", "PUT", "DELETE", "PATCH"):
        req = urllib.request.Request(f"http://127.0.0.1:{api.port}/v1/snapshot/decision", method=m, data=b"{}", headers={"Authorization": f"Bearer {TOKEN}"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        assert e.value.code == 405


def test_publicering_kastar_aldrig_och_släpper_inte_in_skräp(api):
    assert api.publish("decision", object()) is False                         # går inte att serialisera
    assert api.publish("Bad Name", {"a": 1}) is False
    assert api.publish("", {"a": 1}) is False
    assert api.publish("x" * 80, {"a": 1}) is False
    assert get(api, "/v1/snapshot")[1]["snapshots"] == {}


def test_lyssnar_på_loopback_om_inget_annat_sägs():
    a = core_api.from_env({"EW_CORE_API": "1", "EW_CORE_API_TOKEN": TOKEN, "EW_CORE_API_PORT": "0"})
    try:
        assert a._server.server_address[0] == "127.0.0.1"
    finally:
        a.close()


def test_motorn_publicerar_beslutet_och_startar_det_bara_på_begäran():
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py"), encoding="utf-8").read()
    assert "_core_api = core_api.from_env()" in src
    assert '_core_api.publish("decision", contracts.decision_to_wire(actions))' in src and "_core_api_publish(gpm_actions) if _core_api else None" in src
    assert src.index("gpm_actions = _planner.evaluate(") < src.index("_core_api_publish(gpm_actions)")


def test_publicerad_ögonblicksbild_påverkas_inte_av_senare_ändring(api):
    payload = {"pump_mode": "CHEAP", "nested": [1, 2]}
    assert api.publish("decision", payload) is True
    payload["pump_mode"] = "MUTATED"
    payload["nested"].append(3)
    code, snap = get(api, "/v1/snapshot/decision")
    assert code == 200 and snap["data"] == {"pump_mode": "CHEAP", "nested": [1, 2]}
    assert api.snapshots()["decision"]["data"] == {"pump_mode": "CHEAP", "nested": [1, 2]}

