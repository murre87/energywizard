"""Anton-fynd 2026-12-19: Förklaring-balk, Sök-kort, Entitetsföljaren, planner-diff."""
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import entity_follow as ef
import nordpool
import planner_bridge


def test_entity_follow_tick_accepts_datetime(monkeypatch):
    calls = []
    ef._state["at"] = 0
    monkeypatch.setattr("ew_settings.get", lambda k, d=None: {})
    monkeypatch.setattr("ew_settings.update", lambda **kw: None)
    now = datetime(2026, 12, 19, 11, 0, tzinfo=timezone.utc)
    ef.tick({}, now=now, fetch=lambda: calls.append(1) or [])
    ef.tick({}, now=now, fetch=lambda: calls.append(1) or [])
    assert len(calls) == 1  # timspärren sattes, inget TypeError varje minut


def test_premium_heat_diff_is_expected():
    bridge = planner_bridge.Bridge.__new__(planner_bridge.Bridge)
    diffs = [("heat_feedback_for_mode", "EXPENSIVE", "CHEAP"),
             ("pump_target_temp", 21.0, 20.0),
             ("space_heat_price_high", True, False)]
    assert bridge._unexpected(diffs) == []
    assert bridge._unexpected([("spa_target", 10.0, 34.0)]) != []


def test_cost_settings_override_from_wire():
    nordpool.set_cost_settings_override({"country": "SE", "buy_extra": 0.5, "currency": "SEK"})
    try:
        assert nordpool.cost_settings()["buy_extra"] == 0.5
    finally:
        nordpool.set_cost_settings_override(None)
    assert nordpool.cost_settings()["buy_extra"] != 0.5


def test_explain_bar_sits_above_bottom_nav_and_search_card_is_plain():
    app = open(os.path.join(ROOT, "webdashboard/static/app.js"), encoding="utf-8").read()
    assert "bottom:${bnavH}px" in app
    assert "Ja, sök i mitt lokala nätverk" in app
    assert "98 FTW-drivrutinerna" not in app.split("homesearchcard")[1].split("</div>")[0]
    assert "syncConsent" in app


def test_dhw_pro_water_diff_is_expected_only_with_pro_log():
    # Anton 2026-12-25: 45 oväntade diffar, alla water_target_temp 40 != 55
    # när molnets varmvatten-PRO laddade tanken billigaste timmarna.
    bridge = planner_bridge.Bridge.__new__(planner_bridge.Bridge)
    diffs = [("water_target_temp", 40.0, 55.0),
             ("log", ["lokal"], ["🚿 Prio 4.4 (VARMVATTEN, PRO): Mål 55 °C"])]
    remote = {"water_target_temp": 55.0,
              "log": ["🚿 Prio 4.4 (VARMVATTEN, PRO): Mål 55 °C – dygnets billigaste timmar"]}
    assert bridge._unexpected(diffs, remote) == []
    # Utan PRO-förklaringen ska varmvatten-diff fortfarande synas.
    assert bridge._unexpected(diffs, {"log": ["annat"]}) != []
    assert bridge._unexpected(diffs) != []
    # PRO får inte dölja en sänkning under lokala målet.
    lowered = [("water_target_temp", 60.0, 40.0)]
    assert bridge._unexpected(lowered, remote) != []
