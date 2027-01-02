"""Planner-lärdom 2+6 (Emil 2026-12-23).

2: bara återläst värde räknas som lyckat; upprepade fel stoppas med
backoff i stället för 170 försök; varning sist med orsak.
6: fallback synlig i appen med orsak även efter återhämtning;
planeraranrop var femte minut när läget är oförändrat, direkt vid
pris/SOC-ändring; A/B-flagga compare (skugga) / on / off.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import command_guard  # noqa: E402
import homeassistant as ha  # noqa: E402
import planner_bridge  # noqa: E402
import planner_status  # noqa: E402
import planner_throttle  # noqa: E402


# ---------- 2: guard ----------



def _stamped(decision, wire):
    """Fejkplaneraren stämplar kontraktkuvertet som den riktiga."""
    import plan_contract
    req = (wire or {}).get("contract") or {}
    return plan_contract.stamp(decision, "1.0", "1.8.0",
                               req.get("request_id"))

def test_guard_stops_after_threshold_not_170():
    now = [1000.0]
    g = command_guard.CommandGuard(clock=lambda: now[0])
    payload = {"entity_id": "select.batteri", "option": "Force Charge"}
    warnings = []
    sent = 0
    for _minute in range(170):          # Antons 170 timeouts, simulerade
        blocked, _left, _kind = g.blocked("select.batteri",
                                          "select/select_option", payload)
        if blocked:
            now[0] += 60
            continue
        sent += 1
        w = g.record_failure("select.batteri", "select/select_option",
                             payload, "timeout", "ReadTimeout")
        if w:
            warnings.append(w)
        now[0] += 60
    assert sent < 10                    # stopp + enstaka prov, inte 170
    assert len(warnings) >= 1
    assert "Slutar skicka" in warnings[0]
    assert "svarade inte" in warnings[0]     # orsak i varningen


def test_guard_invalid_stops_other_values_same_entity_but_timeout_does_not():
    g = command_guard.CommandGuard(clock=lambda: 0.0)
    for _ in range(3):
        g.record_failure("select.x", "select/select_option",
                         {"entity_id": "select.x", "option": "Fel"},
                         "invalid", "alternativet finns inte")
    blocked, _, kind = g.blocked("select.x", "select/select_option",
                                 {"entity_id": "select.x", "option": "Auto"})
    assert blocked and kind == "invalid"     # fel entitet: sluta skicka dit

    g2 = command_guard.CommandGuard(clock=lambda: 0.0)
    for _ in range(3):
        g2.record_failure("number.laddstrom", "number/set_value",
                          {"entity_id": "number.laddstrom", "value": "16"},
                          "timeout", "ReadTimeout")
    blocked, _, _ = g2.blocked("number.laddstrom", "number/set_value",
                               {"entity_id": "number.laddstrom", "value": "0"})
    assert not blocked          # nödstopp 0 A får alltid försöka


def test_guard_backoff_grows_and_success_recovers():
    now = [0.0]
    g = command_guard.CommandGuard(clock=lambda: now[0])
    payload = {"entity_id": "switch.x"}
    for _ in range(3):
        w = g.record_failure("switch.x", "switch/turn_on", payload, "rejected", "HTTP 404")
    assert w and "5 minuter" in w
    now[0] += 301
    # Provet efter stoppet är ett enda försök, sedan längre backoff.
    w = g.record_failure("switch.x", "switch/turn_on", payload, "rejected", "HTTP 404")
    assert w and "15 minuter" in w
    recovered = g.record_success("switch.x", "switch/turn_on", payload)
    assert recovered and "fungerar igen" in recovered
    assert not g.blocked("switch.x", "switch/turn_on", payload)[0]


# ---------- 2: återläsning i _call_service ----------

def _resp(status=200, state=None, attrs=None):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = {"entity_id": "select.batteri", "state": state,
                           "attributes": attrs or {}}
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(
            f"HTTP {status}", response=r)
    else:
        r.raise_for_status.return_value = None
    return r


def _fresh_guard(monkeypatch):
    monkeypatch.setattr(ha.command_guard, "GUARD",
                        command_guard.CommandGuard())
    monkeypatch.setattr(ha, "_BASE", "http://ha/api")
    monkeypatch.setattr(ha, "_shadow_active", lambda: False)
    receipts = []
    monkeypatch.setattr(ha, "_receipt",
                        lambda service, outcome: receipts.append(outcome))
    return receipts


def test_http200_without_readback_is_not_success(monkeypatch):
    receipts = _fresh_guard(monkeypatch)
    with patch.object(ha.requests, "post", return_value=_resp(200)), \
         patch.object(ha.requests, "get", return_value=_resp(200, state="Auto")), \
         patch.object(ha.time, "sleep"):
        ok = ha.set_select("select.batteri", "Force Charge", force=True)
    assert ok is False
    assert receipts == ["unverified"]       # aldrig "confirmed" på HTTP 200


def test_readback_value_is_success(monkeypatch):
    receipts = _fresh_guard(monkeypatch)
    with patch.object(ha.requests, "post", return_value=_resp(200)), \
         patch.object(ha.requests, "get",
                      return_value=_resp(200, state="Force Charge")), \
         patch.object(ha.time, "sleep"):
        ok = ha.set_select("select.batteri", "Force Charge", force=True)
    assert ok is True
    assert receipts == ["confirmed"]


def test_repeated_timeout_stops_sending(monkeypatch, capsys):
    _fresh_guard(monkeypatch)
    posts = [0]

    def boom(*a, **k):
        posts[0] += 1
        raise requests.ReadTimeout("timeout")

    with patch.object(ha.requests, "post", side_effect=boom), \
         patch.object(ha.requests, "get", return_value=_resp(200, state="Auto")), \
         patch.object(ha.time, "sleep"):
        for _ in range(20):
            assert ha.set_select("select.batteri", "Force Charge",
                                 force=True) is False
            # Anton-fixens paus (15/30/60 min) löper ut mellan varven:
            # ett prov per paus, aldrig omprövning direkt på read-timeout.
            for entry in ha._cmd_backoff.values():
                entry["until"] = 0
    # 3 prov (ett per paus) når guard-tröskeln, sedan stopp: 3 skickningar
    # på 20 varv i stället för 170.
    assert posts[0] == 3
    out = capsys.readouterr().out
    assert out.count("Slutar skicka") == 1   # varning en gång, sist


def test_shadow_never_counts_as_success_or_failure(monkeypatch):
    receipts = _fresh_guard(monkeypatch)
    monkeypatch.setattr(ha, "_shadow_active", lambda: True)
    with patch.object(ha.requests, "post", return_value=_resp(200)), \
         patch.object(ha.requests, "get") as get_mock, \
         patch.object(ha.time, "sleep"):
        assert ha.set_select("select.batteri", "Force Charge", force=True) is True
    # Ingen återläsning/kvitto i skugga (valideringshämtningen före
    # skrivningen är läsning och fanns redan).
    assert receipts == []
    assert ha.command_guard.GUARD.snapshot() == []


# ---------- 6: fallback synlig med orsak ----------

def test_fallback_visible_after_recovery_with_cause():
    now = datetime(2026, 12, 23, 7, 0, tzinfo=timezone.utc)
    settings = {
        "planner_token": "x", "planner_mode": "remote",
        "planner_last_fallback_at": (now - timedelta(hours=6, minutes=18)).isoformat(),
        "planner_last_fallback_mode": "remote",
        "planner_last_fallback_why": "timeout",
        "planner_last_ok_at": (now - timedelta(minutes=2)).isoformat(),
        "planner_last_ok_mode": "remote",
    }
    st = planner_status.cloud_status(settings.get, environ={}, now=now)
    assert st["state"] == "working"
    assert st["fallback_recent"] is True     # 00:42 syns fortfarande
    assert st["fallback_active"] is False
    assert st["last_fallback_why"] == "timeout"


def test_fallback_cause_categories():
    for why, cat in [("TimeoutError", "timeout"), ("URLError", "unreachable"),
                     ("HTTP 500", "http"), ("ogiltigt svar", "invalid"),
                     ("prenumeration inaktiv", "payment"),
                     ("tjänsten startar", "starting")]:
        saved = {}
        planner_status.record_evidence(
            "fallback", "remote", why=why,
            update=lambda **kw: saved.update(kw))
        assert saved["planner_last_fallback_why"] == cat, why


def test_old_fallback_not_shown_forever():
    now = datetime(2026, 12, 25, 7, 0, tzinfo=timezone.utc)
    settings = {
        "planner_token": "x", "planner_mode": "remote",
        "planner_last_fallback_at": (now - timedelta(days=2)).isoformat(),
        "planner_last_fallback_mode": "remote",
        "planner_last_fallback_why": "http",
        "planner_last_ok_at": (now - timedelta(minutes=1)).isoformat(),
        "planner_last_ok_mode": "remote",
    }
    st = planner_status.cloud_status(settings.get, environ={}, now=now)
    assert st["fallback_recent"] is False


# ---------- 6: glesare anrop, samma beslut ----------

class _Engine:
    def export_state(self):
        return {}

    def evaluate(self, state):
        return {"pump_mode": "CHEAP", "pump_target_temp": 21.0, "log": []}


def _state(**over):
    base = {"current_price": 1.50, "all_prices": [1.5] * 96,
            "battery_soc": 50.0, "car_ids": ["bil"], "bil_soc": 60.0,
            "indoor_temp": 21.0, "outdoor_temp": 0.0, "water_temp": 50.0}
    base.update(over)
    return base


def _bridge(throttle, clock, calls):
    def post(path, wire):
        calls.append(path)
        return _stamped({"pump_mode": "EXPENSIVE", "pump_target_temp": 20.0, "log": []}, wire)
    return planner_bridge.Bridge(mode="remote", spawn=False, post=post,
                                 clock=lambda: clock[0], echo=lambda *a: None,
                                 throttle=throttle)


def test_throttle_on_same_decision_fewer_calls():
    clock = [0.0]
    calls = []
    br = _bridge("on", clock, calls)
    decisions = []
    for minute in range(15):                # 15 varv, oförändrat läge
        decisions.append(br.evaluate(_Engine(), _state()))
        clock[0] += 60
    assert len(calls) == 3                  # minut 0, 5, 10 - inte 15
    assert all(d["pump_mode"] == "EXPENSIVE" for d in decisions)
    assert br.stats["throttle_reused"] == 12


def test_throttle_direct_on_price_and_soc_change():
    clock = [0.0]
    calls = []
    br = _bridge("on", clock, calls)
    br.evaluate(_Engine(), _state())
    clock[0] += 60
    br.evaluate(_Engine(), _state(current_price=2.50))   # pris ändrades
    assert len(calls) == 2
    clock[0] += 60
    br.evaluate(_Engine(), _state(current_price=2.50, bil_soc=61.0))
    assert len(calls) == 3                               # SOC ändrades
    clock[0] += 60
    br.evaluate(_Engine(), _state(current_price=2.50, bil_soc=61.4))
    assert len(calls) == 3               # tiondels procent är ingen ny plan


def test_throttle_compare_calls_every_time_and_proves_same():
    clock = [0.0]
    calls = []
    br = _bridge("compare", clock, calls)
    for _minute in range(11):
        br.evaluate(_Engine(), _state())
        clock[0] += 60
    assert len(calls) == 11                 # skugga: anropar ändå
    assert br.stats["throttle_would_skip"] == 8
    assert br.stats["throttle_compare_same"] == 8
    assert br.stats["throttle_compare_diff"] == 0


def test_throttle_off_is_unchanged_behaviour():
    clock = [0.0]
    calls = []
    br = _bridge("off", clock, calls)
    for _minute in range(5):
        br.evaluate(_Engine(), _state())
        clock[0] += 60
    assert len(calls) == 5


def test_throttle_flag_admin_shadow_first():
    assert planner_throttle.mode(environ={}, get=lambda k: None) == "off"
    assert planner_throttle.mode(
        environ={}, get=lambda k: True if k == "premium_admin" else None) == "compare"
    assert planner_throttle.mode(
        environ={"EW_PLANNER_THROTTLE": "on"},
        get=lambda k: None) == "on"
    assert planner_throttle.mode(
        environ={}, get=lambda k: "compare" if k == "planner_throttle_ab" else None) == "compare"
