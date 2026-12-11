"""Tester för #860: paus-vakt som aktivt skickar om 0 A om en bil laddar trots paus."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_unpaused():
    src = (ROOT / "smartbox/main.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn_node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_check_ev_unpaused")
    calls = []
    ns = {
        "_ev_unpaused": {},
        "EV_UNPAUSED_CURRENT_A": 1.5,
        "EV_UNPAUSED_RETRY_MIN": 2.0,
        "charger_set_limit": lambda cid, amps, reason=None: calls.append((cid, amps, reason)),
    }
    exec(compile(ast.Module(body=[fn_node], type_ignores=[]), "main.py", "exec"), ns)
    return ns["_check_ev_unpaused"], ns["_ev_unpaused"], calls, src


def test_pausvakt_skickar_om_0a_efter_2_minuter():
    fn, state, calls, src = _load_unpaused()
    assert "_check_ev_unpaused(" in src
    t0 = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)
    # Första gången: startar bara klockan, skickar inte direkt
    assert fn("nissan", 0, {"current_a": 10.0, "status": "charging"}, "easee_1", False, t0) is False
    assert calls == []
    # Efter 1 min: fortfarande inom nådatiden
    assert fn("nissan", 0, {"current_a": 10.0, "status": "charging"}, "easee_1", False, t0 + timedelta(minutes=1)) is False
    assert calls == []
    # Efter 2 min: skickar om 0 A aktivt
    assert fn("nissan", 0, {"current_a": 10.0, "status": "charging"}, "easee_1", False, t0 + timedelta(minutes=2, seconds=5)) is True
    assert calls == [("easee_1", 0, "paus-omförsök")]
    # Strax efter: throttlad (skickar inte varje 10s-loop)
    assert fn("nissan", 0, {"current_a": 10.0, "status": "charging"}, "easee_1", False, t0 + timedelta(minutes=2, seconds=30)) is False
    assert len(calls) == 1


def test_pausvakt_nollstalls_nar_laddning_upphor_eller_bestalls():
    fn, state, calls, _ = _load_unpaused()
    t0 = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)
    fn("tesla", 0, {"current_a": 11.0}, "easee_2", False, t0)
    assert state["tesla"] == t0
    # Strömmen sjunker till 0 A -> nollställs
    assert fn("tesla", 0, {"current_a": 0.0}, "easee_2", False, t0 + timedelta(minutes=1)) is False
    assert state["tesla"] is None
    # Fasbyte eller beställd ström > 0 -> nollställs och skickar inget
    fn("tesla", 0, {"current_a": 11.0}, "easee_2", False, t0)
    assert fn("tesla", 11, {"current_a": 11.0}, "easee_2", False, t0 + timedelta(minutes=3)) is False
    assert state["tesla"] is None
    assert calls == []
