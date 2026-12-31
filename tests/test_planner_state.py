"""Steg 4d av uppdelningen: planeringens process styr (läget remote), och den får motorns tillstånd med varje anrop.

Orsaken till tillståndet: skuggläget visade skillnader efter varje omstart (kompressorspärren gick ut 14:30 i en motor och 14:34 i den andra), eftersom varje
motor återställer spärren ur databasen vid start och därför får olika värden. Lösningen är att planeringens process är en ren funktion av (indata,
tillstånd): Core äger tillståndet och skickar det med, och processens egen historik spelar ingen roll.

Bevisen: (1) listan med tillståndsfält är exakt de attribut motorn skriver; (2) en NY motor som får tillståndet fattar samma beslut som den som kört
hela scenariot, för alla 4 680 facit-steg; (3) testet blir rött om ett fält tas bort ur listan; (4) bryggans läge remote använder planeringens beslut,
faller tillbaka på den gamla vägen och går aldrig sönder."""
import ast
import copy
import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import contracts
import gpm_ext_gen as ext
import gpm_golden_gen as base
import parity
import planner_bridge as pb
import planner_service as ps
from test_planner_wire import _patches


def _engine():
    import gpm
    return gpm.GlobalPriorityManager()


# ---------- tillståndet ----------
def test_the_state_fields_are_exactly_the_attributes_the_engine_writes():
    import gpm
    tree = ast.parse(Path(gpm.__file__).read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "GlobalPriorityManager")
    written = set()
    for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef)):
        for n in ast.walk(fn):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AugAssign, ast.AnnAssign)) else []
            for t in targets:
                for tt in ast.walk(t):
                    if isinstance(tt, ast.Attribute) and isinstance(tt.value, ast.Name) and tt.value.id == "self":
                        written.add(tt.attr)
    assert written == set(gpm.GlobalPriorityManager.STATE_FIELDS)


def test_the_dynamic_fields_are_exactly_those_not_set_in_init():
    import gpm
    tree = ast.parse(Path(gpm.__file__).read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "GlobalPriorityManager")
    init = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
    in_init = {tt.attr for n in ast.walk(init) if isinstance(n, ast.Assign) for t in n.targets for tt in ast.walk(t)
               if isinstance(tt, ast.Attribute) and isinstance(tt.value, ast.Name) and tt.value.id == "self"}
    assert set(gpm.GlobalPriorityManager.DYNAMIC_STATE_FIELDS) == set(gpm.GlobalPriorityManager.STATE_FIELDS) - in_init


def test_the_schema_lists_exactly_the_state_fields_and_snapshots_validate():
    import gpm
    jsonschema = pytest.importorskip("jsonschema")
    sch = contracts.schema("planner-state")
    assert set(sch["properties"]) == set(gpm.GlobalPriorityManager.STATE_FIELDS) and sch["x-api-version"] == contracts.API_VERSION
    a, b, c, d = _patches()
    with a, b, c, d:
        eng = _engine()
        for seq in ext.scenarios()[:40]:
            for st in seq:
                eng.evaluate(dict(st))
                jsonschema.validate(json.loads(json.dumps(eng.export_state(), allow_nan=False)), sch)


def test_export_and_import_roundtrip_through_json_including_times_and_tuples():
    import gpm
    from datetime import datetime, timezone
    eng = _engine()
    eng.pump_mode_lock_until = datetime(2026, 11, 28, 14, 30, tzinfo=timezone.utc)
    eng.ev_charging_since = {"nissan": datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)}
    eng.avg_net_history = [(datetime(2026, 11, 28, 6, 1, tzinfo=timezone.utc), 1200.5)]
    eng.hw_solar_since = datetime(2026, 11, 28, 9, 0)
    snap = json.loads(json.dumps(eng.export_state(), allow_nan=False))
    other = gpm.GlobalPriorityManager()
    other.import_state(snap)
    assert other.pump_mode_lock_until == eng.pump_mode_lock_until and other.ev_charging_since == eng.ev_charging_since
    assert other.avg_net_history == eng.avg_net_history and other.hw_solar_since == eng.hw_solar_since
    assert not hasattr(gpm.GlobalPriorityManager(), "house_solar_since") and not hasattr(other, "house_solar_since")     # skapas först när grenen körs
    other.house_solar_since = datetime(2026, 11, 28, 10, 0)
    other.import_state(snap)                                                                                          # ett fält som saknas i bilden tas bort
    assert not hasattr(other, "house_solar_since")


def _fresh_engine_with_state_gives_same_decisions(scenarios, fields=None, stop_at_first=False):
    """Motor A kör scenariot som vanligt. För varje steg bygger vi en NY motor B (som i en planeringsprocess som just startat), ger den A:s tillstånd
    före steget (via JSON) och jämför besluten."""
    import gpm
    diffs, steps = [], 0
    a, b, c, d = _patches()
    with a, b, c, d:
        for si, seq in enumerate(scenarios):
            running = gpm.GlobalPriorityManager()
            for k, st in enumerate(seq):
                snap = json.loads(json.dumps(running.export_state(), allow_nan=False))
                if fields is not None:
                    snap = {f: v for f, v in snap.items() if f in fields}
                fresh = gpm.GlobalPriorityManager()
                fresh.import_state(snap)
                ra = contracts.decision_to_wire(running.evaluate(copy.deepcopy(dict(st))))
                rb = contracts.decision_to_wire(fresh.evaluate(copy.deepcopy(dict(st))))
                steps += 1
                for p, x, y in parity.diff(ra, rb):
                    diffs.append((si, k, p, x, y))
                if diffs and stop_at_first:
                    return steps, diffs
    return steps, diffs


def test_a_fresh_engine_with_the_state_decides_exactly_like_the_running_one_original_scenarios():
    steps, diffs = _fresh_engine_with_state_gives_same_decisions(base.scenarios())
    assert steps == 2600 and diffs == [], diffs[:5]


def test_a_fresh_engine_with_the_state_decides_exactly_like_the_running_one_extended_scenarios():
    steps, diffs = _fresh_engine_with_state_gives_same_decisions(ext.scenarios())
    assert steps == 2080 and diffs == [], diffs[:5]


def test_the_proof_is_sensitive_leaving_out_state_fields_makes_decisions_differ():
    import gpm
    everything = set(gpm.GlobalPriorityManager.STATE_FIELDS)
    for left_out in ("pump_mode_lock_until", "ev_solar_charge_active", "pi_integral_error"):
        steps, diffs = _fresh_engine_with_state_gives_same_decisions(ext.scenarios() + base.scenarios(), fields=everything - {left_out}, stop_at_first=True)
        assert diffs, f"inget test märkte att {left_out} saknades"


# ---------- tjänsten ----------
def test_the_service_imports_the_state_before_deciding_and_still_accepts_the_old_body():
    import gpm
    a, b, c, d = _patches()
    with a, b, c, d:
        seq = max(base.scenarios(), key=len)
        core = gpm.GlobalPriorityManager()
        planner = ps.Planner(silent=True)
        legacy = ps.Planner(silent=True)
        for st in seq:
            wire = contracts.planner_input_to_wire(dict(st))
            snap = json.loads(json.dumps(core.export_state(), allow_nan=False))
            want = contracts.decision_to_wire(core.evaluate(dict(st)))
            planner.reset()                                                 # processen har startat om: ingen historik
            assert planner.decide({"input": wire, "state": snap}) == want
            assert legacy.decide(wire) is not None                          # gamla formen (bara indata) fungerar som förut
        planner.reset()
        assert planner.decide({"input": contracts.planner_input_to_wire(dict(seq[0]))}) is not None      # tillstånd är valfritt


# ---------- bryggan i läget remote ----------
class StatefulEngine:
    def __init__(self, out=None):
        self.out, self.calls, self.exports = out or {"pump_mode": "CHEAP", "log": ["a"]}, 0, 0

    def export_state(self):
        self.exports += 1
        return {"current_pump_mode": "CHEAP"}

    def evaluate(self, state):
        self.calls += 1
        return dict(self.out)


def _stamped(decision, wire):
    """Fejkplaneraren stämplar kontraktkuvertet som den riktiga."""
    import plan_contract
    req = (wire or {}).get("contract") or {}
    return plan_contract.stamp(decision, "1.0", "1.8.0",
                               req.get("request_id"))


def _bridge(**kw):
    kw.setdefault("spawn", False)
    kw.setdefault("echo", lambda *a: None)
    return pb.Bridge(**kw)


def test_remote_uses_the_planners_decision_and_sends_input_and_state():
    sent = []
    eng = StatefulEngine()
    b = _bridge(mode="remote", post=lambda p, w: sent.append((p, w)) or _stamped({"pump_mode": "EXPENSIVE", "log": ["från planeringen"]}, w))
    out = b.evaluate(eng, {"car_ids": ["a"]})
    assert out == {"pump_mode": "EXPENSIVE", "log": ["från planeringen"]} and eng.calls == 1            # den gamla vägen körs ändå (håller tillståndet)
    assert sent[0][0] == "/decide"
    assert sent[0][1]["input"] == {"car_ids": ["a"]}
    assert sent[0][1]["state"] == {"current_pump_mode": "CHEAP"}
    assert sent[0][1]["contract"]["accepts"] == ["1.0"]
    assert b.stats["remote"] == 1 and b.stats["diffs"] == 1 and b.stats["fallback"] == 0
    assert "remote" in b.summary() and "1 beslut från planeringens process" in b.summary()


def test_remote_with_identical_answers_counts_them_and_returns_the_planners_object():
    eng = StatefulEngine()
    b = _bridge(mode="remote", post=lambda p, w: _stamped({"pump_mode": "CHEAP", "log": ["a"]}, w))
    out = b.evaluate(eng, {})
    assert out == eng.out and b.stats["identical"] == 1 and b.stats["diffs"] == 0


def test_remote_falls_back_to_the_old_decision_when_the_service_fails_times_out_or_answers_nonsense():
    def boom(p, w):
        raise TimeoutError("för långsam")
    eng = StatefulEngine()
    b = _bridge(mode="remote", post=boom)
    assert b.evaluate(eng, {}) == eng.out
    assert b.stats["fallback"] == 1 and b.stats["errors"] == 1 and b.stats["remote"] == 0
    b2 = _bridge(mode="remote", post=lambda p, w: _stamped({"annat": 1}, w))                                          # andra nycklar än den gamla vägens
    assert b2.evaluate(eng, {}) == eng.out and b2.stats["invalid"] == 1 and b2.stats["fallback"] == 1
    b3 = _bridge(mode="remote", post=lambda p, w: ["inte", "ett", "objekt"])
    assert b3.evaluate(eng, {}) == eng.out and b3.stats["invalid"] == 1
    b4 = _bridge(mode="remote", post=lambda p, w: _stamped({"pump_mode": "CHEAP"}, w))                                # saknar en nyckel
    assert b4.evaluate(eng, {}) == eng.out and b4.stats["invalid"] == 1


def test_remote_never_lets_a_bridge_bug_reach_the_main_loop_and_a_starting_service_is_not_an_error():
    eng = StatefulEngine()
    with patch.object(contracts, "planner_input_to_wire", side_effect=RuntimeError("bugg")):
        b = _bridge(mode="remote", post=lambda p, w: {})
        assert b.evaluate(eng, {}) == eng.out and eng.calls == 1 and b.stats["fallback"] == 1 and b.stats["errors"] == 1
    t = [0.0]

    class Proc:
        def poll(self):
            return None

        def terminate(self):
            pass

    def refused(p, w):
        raise ConnectionRefusedError("startar")
    b2 = pb.Bridge(mode="remote", spawn=True, clock=lambda: t[0], popen=lambda *a, **k: Proc(), post=refused, echo=lambda *a: None)
    assert b2.evaluate(eng, {}) == eng.out and b2.stats["errors"] == 0 and b2.stats["fallback"] == 1        # under starten: reserv, inget fel
    t[0] = 200.0
    assert b2.evaluate(eng, {}) == eng.out and b2.stats["errors"] == 1                                       # senare räknas det som fel
    b2.close()


def test_a_decision_is_always_from_the_snapshot_taken_before_the_engine_runs():
    order = []

    class E(StatefulEngine):
        def export_state(self):
            order.append("export")
            return super().export_state()

        def evaluate(self, state):
            order.append("evaluate")
            return super().evaluate(state)
    b = _bridge(mode="remote", post=lambda p, w: order.append("post") or _stamped({"pump_mode": "CHEAP", "log": ["a"]}, w))
    b.evaluate(E(), {})
    assert order == ["export", "evaluate", "post"]


def test_shadow_also_sends_the_state_and_local_stays_untouched():
    sent = []
    eng = StatefulEngine()
    b = _bridge(mode="shadow", warmup=0, post=lambda p, w: sent.append(w) or _stamped({"pump_mode": "CHEAP", "log": ["a"]}, w))
    assert b.evaluate(eng, {"x": 1}) == eng.out
    t0 = time.time()
    while not sent and time.time() - t0 < 3:
        time.sleep(0.01)
    assert sent[0]["input"] == {"x": 1}
    assert sent[0]["state"] == {"current_pump_mode": "CHEAP"}
    assert sent[0]["contract"]["accepts"] == ["1.0"]
    posts = []
    loc = _bridge(mode="local", post=lambda p, w: posts.append(p))
    eng2 = StatefulEngine()
    assert loc.evaluate(eng2, {}) == eng2.out and posts == [] and eng2.exports == 0                  # local: exakt den gamla vägen, inget export


def test_an_engine_without_export_state_sends_input_and_contract():
    class Plain:
        def evaluate(self, state):
            return {"pump_mode": "CHEAP", "log": []}
    sent = []
    b = _bridge(mode="remote", post=lambda p, w: sent.append(w) or _stamped({"pump_mode": "CHEAP", "log": []}, w))
    b.evaluate(Plain(), {"x": 1})
    assert sent[0]["input"] == {"x": 1} and "state" not in sent[0]
    assert sent[0]["contract"]["accepts"] == ["1.0"]


def test_the_service_started_by_the_bridge_follows_core_when_it_stops(monkeypatch):
    registered = []
    monkeypatch.setattr(pb.atexit, "register", lambda f: registered.append(f))
    pb.Bridge(mode="remote", spawn=True, post=lambda p, w: {}, echo=lambda *a: None)
    pb.Bridge(mode="local", spawn=True, echo=lambda *a: None)
    assert len(registered) == 1


# ---------- riktig underprocess i läget remote ----------
def test_a_real_planner_process_drives_the_decisions_in_remote_mode_and_a_killed_one_falls_back(db, smartbox):
    """Bryggan startar planeringens process själv, beslutet kommer därifrån, och dödas processen styr den gamla vägen utan att något går sönder."""
    import socket
    import gpm
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    said = []
    steps = list(base.scenarios(n=1, steps=40)[0])
    with patch("gpm.notifier"):
        engine = gpm.GlobalPriorityManager()
        shadow_engine = gpm.GlobalPriorityManager()                 # facit: samma indata genom en egen motor
        bridge = pb.Bridge(mode="remote", port=port, spawn=True, timeout=30.0, echo=said.append)
        try:
            t0, i, remote_steps = time.time(), 0, 0
            while time.time() - t0 < 150 and remote_steps < 4:
                st = steps[i % len(steps)]
                got = bridge.evaluate(engine, dict(st))
                want = shadow_engine.evaluate(dict(st))
                assert parity.diff(contracts.decision_to_wire(want), contracts.decision_to_wire(got)) == []      # remote och reserv ger samma beslut
                i += 1
                remote_steps = bridge.stats["remote"]
                time.sleep(0.2 if bridge.stats["remote"] else 1.0)
            assert remote_steps >= 4, f"planeringens process svarade aldrig: {said[-3:]}"
            assert bridge.stats["identical"] == bridge.stats["remote"] and bridge.stats["diffs"] == 0 and bridge.stats["invalid"] == 0
            bridge._proc.kill()
            bridge._proc.wait(timeout=10)
            before = bridge.stats["fallback"]
            st = steps[i % len(steps)]
            got = bridge.evaluate(engine, dict(st))
            want = shadow_engine.evaluate(dict(st))
            assert parity.diff(contracts.decision_to_wire(want), contracts.decision_to_wire(got)) == []
            assert bridge.stats["fallback"] == before + 1                                                    # det varvet styrde den gamla vägen
        finally:
            bridge.close()
