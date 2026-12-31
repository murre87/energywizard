"""Kontraktstester planerare<->kärna (steg 6 av 6).

Planeraren föreslår, kärnan validerar och bestämmer, säkerheten är
lokal. Samma fall (tests/fixtures/plan_contract_cases.json) körs av
planerarens repo mot dess kopia av plan_contract.py, och båda
sidorna kräver samma modul-hash — kontraktet kan inte glida isär
tyst. Inkompatibel eller gammal plan avvisas ärligt och den lokala
grunden styr varvet; en avvisad plan används aldrig delvis.
"""
import contextlib
import copy
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import contracts
import plan_contract
import planner_bridge
import planner_service
import planner_status

CASES = json.loads((ROOT / "tests/fixtures/plan_contract_cases.json")
                   .read_text(encoding="utf-8"))
NOW = datetime.fromisoformat(CASES["now"].replace("Z", "+00:00"))


class _Engine:
    def export_state(self):
        return {"k": 1}

    def evaluate(self, state):
        return {"pump_mode": "CHEAP", "log": ["lokal grund"]}


def _stamped(decision, wire, issued=None):
    req = (wire or {}).get("contract") or {}
    return plan_contract.stamp(decision, "1.0", contracts.API_VERSION,
                               req.get("request_id"), issued_at=issued)


def _bridge(post, **kw):
    return planner_bridge.Bridge(mode="remote", spawn=False, post=post,
                                 echo=lambda *a: None, **kw)


# ---- delade fall, samma på båda sidor --------------------------------

def test_module_and_schema_hash_match_the_shared_cases():
    assert plan_contract.module_hash() == CASES["plan_contract_sha256"]
    schema_bytes = (ROOT / "contracts/plan-envelope.schema.json").read_bytes()
    assert hashlib.sha256(schema_bytes).hexdigest() == \
        CASES["plan_envelope_schema_sha256"]
    schema = json.loads(schema_bytes)
    assert schema["x-api-version"] == contracts.API_VERSION == CASES["api_version"]
    assert schema["x-contract-version"] == plan_contract.CONTRACT_VERSION


def test_negotiate_cases():
    for case in CASES["negotiate_cases"]:
        chosen, error = plan_contract.negotiate(
            copy.deepcopy(case["request_contract"]))
        assert chosen == case["chosen"], case["name"]
        assert (error or {}).get("error") == case["error"], case["name"]
        if error:
            assert error["supported"] == list(plan_contract.SUPPORTED_CONTRACTS)


def test_validate_cases():
    for case in CASES["validate_cases"]:
        problems, category, valid_until = plan_contract.validate_response(
            copy.deepcopy(case["remote"]), CASES["request_id"], now=NOW)
        assert (not problems) == case["ok"], (case["name"], problems)
        assert category == case["category"], case["name"]
        assert (valid_until is not None) == case["ok"], case["name"]


def test_request_envelope_is_explicit_and_versioned():
    env = plan_contract.request_envelope(contracts.API_VERSION, "req-12345678", NOW)
    assert env["version"] == plan_contract.CONTRACT_VERSION
    assert env["accepts"] == list(plan_contract.SUPPORTED_CONTRACTS)
    assert env["core_version"] == contracts.API_VERSION
    assert env["request_id"] == "req-12345678"


# ---- bryggan: förslaget valideras, kärnan bestämmer -------------------

def test_bridge_sends_envelope_and_accepts_stamped_plan():
    seen = {}

    def post(path, wire):
        seen.update(wire)
        return _stamped({"pump_mode": "EXPENSIVE", "log": ["moln"]}, wire)

    br = _bridge(post)
    res = br.evaluate(_Engine(), {"now": NOW})
    assert res == {"pump_mode": "EXPENSIVE", "log": ["moln"]}  # kuvertet borta
    assert seen["contract"]["accepts"] == ["1.0"]
    assert seen["contract"]["core_version"] == contracts.API_VERSION
    assert br.stats["remote"] == 1 and br.stats["fallback"] == 0


def test_bridge_rejects_plan_without_envelope_and_falls_back_locally():
    # Gammal planerare: naket svar. Avvisas ärligt, lokal grund styr.
    br = _bridge(lambda p, w: {"pump_mode": "EXPENSIVE", "log": ["moln"]})
    res = br.evaluate(_Engine(), {"now": NOW})
    assert res == {"pump_mode": "CHEAP", "log": ["lokal grund"]}
    assert br.stats["invalid"] == 1 and br.stats["fallback"] == 1
    assert br.stats["remote"] == 0


def test_bridge_rejects_stale_and_incompatible_plans():
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    br = _bridge(lambda p, w: _stamped(
        {"pump_mode": "EXPENSIVE", "log": []}, w, issued=old))
    assert br.evaluate(_Engine(), {"now": NOW})["pump_mode"] == "CHEAP"
    assert br.stats["fallback"] == 1

    def incompatible(path, wire):
        out = _stamped({"pump_mode": "EXPENSIVE", "log": []}, wire)
        out["contract"]["version"] = "2.0"
        return out

    br = _bridge(incompatible)
    assert br.evaluate(_Engine(), {"now": NOW})["pump_mode"] == "CHEAP"
    assert br.stats["fallback"] == 1


def test_bridge_rejects_replayed_plan_with_wrong_request_id():
    def replay(path, wire):
        return plan_contract.stamp({"pump_mode": "EXPENSIVE", "log": []},
                                   "1.0", contracts.API_VERSION, "req-gammalt0")

    br = _bridge(replay)
    assert br.evaluate(_Engine(), {"now": NOW})["pump_mode"] == "CHEAP"
    assert br.stats["fallback"] == 1


def test_bridge_409_contract_incompatible_falls_back_honestly():
    import io
    import urllib.error

    def post(path, wire):
        body = json.dumps({"ok": False, "error": "contract_incompatible",
                           "supported": ["2.0"],
                           "planner_version": "9.9.9"}).encode()
        raise urllib.error.HTTPError(path, 409, "Conflict", {}, io.BytesIO(body))

    br = _bridge(post)
    assert br.evaluate(_Engine(), {"now": NOW})["pump_mode"] == "CHEAP"
    assert br.stats["fallback"] == 1 and br.stats["remote"] == 0


def test_cached_plan_is_never_reused_past_valid_until():
    calls = []
    t = [1000.0]

    def post(path, wire):
        calls.append(wire)
        # Plan som går ut om 60 s (utfärdad för 14 min sedan).
        issued = datetime.now(timezone.utc) - timedelta(seconds=840)
        return _stamped({"pump_mode": "EXPENSIVE", "log": []}, wire,
                        issued=issued)

    br = _bridge(post, clock=lambda: t[0], throttle="on")
    state = {"now": NOW}
    assert br.evaluate(_Engine(), state)["pump_mode"] == "EXPENSIVE"
    # Inom giltigheten och oförändrat läge: återanvändning utan anrop.
    assert br.evaluate(_Engine(), state)["pump_mode"] == "EXPENSIVE"
    assert len(calls) == 1
    # Efter giltighetens slut får den gamla planen aldrig förlängas:
    # kärnan anropar planeraren igen i stället för att återanvända.
    t[0] += 120.0
    assert br.evaluate(_Engine(), state)["pump_mode"] == "EXPENSIVE"
    assert len(calls) == 2


def test_cloud_silence_falls_back_to_local_plan():
    def boom(path, wire):
        raise TimeoutError("tyst moln")

    br = _bridge(boom)
    assert br.evaluate(_Engine(), {"now": NOW}) == \
        {"pump_mode": "CHEAP", "log": ["lokal grund"]}
    assert br.stats["fallback"] == 1


# ---- lokala planerartjänsten talar samma kontrakt ---------------------

@contextlib.contextmanager
def _gpm_patched():
    import gpm
    with patch.object(gpm.GlobalPriorityManager, "_restore_compressor_lock",
                      lambda self: None), patch("gpm.notifier"), \
            patch("gpm.logger"), \
            patch("gpm.learning.get_optimal_pi_params",
                  return_value=(0.5, 0.05)):
        yield


def test_local_service_stamps_when_asked_and_stays_bare_for_old_core():
    with _gpm_patched():
        _local_service_stamps()


def _local_service_stamps():
    planner = planner_service.Planner()
    import gpm_golden_gen as gen
    wire_input = contracts.planner_input_to_wire(
        dict(gen.scenarios(n=1, steps=1)[0][0]))
    bare = planner.decide({"input": wire_input, "state": {}})
    assert "contract" not in bare          # gammal kärna bryts aldrig
    env = plan_contract.request_envelope(contracts.API_VERSION, "req-12345678")
    stamped = planner.decide({"input": wire_input, "state": {},
                              "contract": env})
    problems, category, _ = plan_contract.validate_response(
        stamped, "req-12345678")
    assert problems == [] and category is None


def test_local_service_rejects_incompatible_contract_honestly():
    with _gpm_patched():
        _local_service_rejects()


def _local_service_rejects():
    planner = planner_service.Planner()
    import gpm_golden_gen as gen
    wire_input = contracts.planner_input_to_wire(
        dict(gen.scenarios(n=1, steps=1)[0][0]))
    try:
        planner.decide({"input": wire_input, "state": {},
                        "contract": {"version": "2.0", "accepts": ["2.0"],
                                     "request_id": "req-12345678"}})
        raise AssertionError("inkompatibelt kontrakt accepterades")
    except planner_service.ContractIncompatible as e:
        assert e.payload["error"] == "contract_incompatible"
        assert e.payload["supported"] == ["1.0"]


# ---- ärlig orsak i appen ----------------------------------------------

def test_fallback_why_categories_cover_contract_rejections():
    assert planner_status._why_category(
        "inkompatibel planerare (kontrakt 2.0)") == "incompatible"
    assert planner_status._why_category(
        "gammal plan avvisades") == "stale"
    assert planner_status._why_category("ogiltigt svar") == "invalid"
