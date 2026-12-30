"""Veckokoll 2026-12-30 punkt 6+7: SOC-mål/ready-by-taggar i telemetrin
och konkret nästa steg för planner-väntande hus.

Bevisar: bara målprocent/tid-typ (aldrig klockslag/namn/entitet),
collector-vitlistan tappar allt annat, kortet kräver ett dygns väntan
och respekterar opt-out/nej/avstått, och visningen stämplas en gång
för aktiveringsmätningen."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import onboarding_status  # noqa: E402
import planner_next_step as pns  # noqa: E402
import soc_targets  # noqa: E402


def test_car_schedule_target_and_ready_type():
    cfg = {"evs": [{"id": "car1", "name": "Hemliga bilen"}]}
    schedule = {"car1": {0: {"enabled": True, "target_soc": 80,
                             "target_time": "07:15"},
                         1: {"enabled": True, "target_soc": 100,
                             "target_time": "06:30"},
                         2: {"enabled": False, "target_soc": 60}}}
    tags = soc_targets.tags(cfg, schedule, {}, {})
    assert "soc_target:car_80" in tags
    assert "soc_target:car_100" in tags
    assert "soc_target:car_60" not in tags
    assert "ready_by:car_schedule" in tags
    assert not any("07" in t or "Hemliga" in t for t in tags)


def test_car_open_and_floor_and_guess():
    cfg = {"evs": [{"id": "a"}, {"id": "b"}]}
    rules = {"a": {"open_soc": 90, "floor_soc": 50, "ready_by": "07:00"},
             "b": {"open_soc": None, "floor_soc": 100, "ready_by": None}}
    tags = soc_targets.tags(cfg, {}, rules, {})
    assert "soc_target:car_open_90" in tags
    assert "ready_by:car_user" in tags
    assert "soc_target:car_floor_100" in tags  # alltid-100 syns
    assert "ready_by:car_guess" in tags


def test_car_ready_entity():
    cfg = {"evs": [{"id": "a", "entities": {"ready_by": "input_datetime.x"}}]}
    tags = soc_targets.tags(cfg, {}, {"a": {"floor_soc": 50}}, {})
    assert "ready_by:car_entity" in tags
    assert not any("input_datetime" in t for t in tags)


def test_battery_explicit_and_default_and_balance():
    cfg = {"battery": {"enabled": True, "driver": "x", "capacity_kwh": 10,
                       "control": "styr", "reserve_soc": 20,
                       "max_soc": 100, "normal_max_soc": 85,
                       "balance": {"enabled": True, "target_soc": 100}}}
    tags = soc_targets.tags(cfg, {}, {}, {})
    assert "soc_target:battery_85_explicit" in tags
    assert "soc_target:battery_max_100" in tags
    assert "soc_target:battery_balance_100" in tags
    cfg["battery"] = {"enabled": True, "driver": "x", "capacity_kwh": 10,
                      "control": "samarbete", "reserve_soc": 20}
    tags = soc_targets.tags(cfg, {}, {}, {})
    assert "soc_target:battery_100_default" in tags
    # Webbval vinner över config
    tags = soc_targets.tags(cfg, {}, {}, {"battery_normal_max_soc": 80})
    assert "soc_target:battery_80_explicit" in tags
    assert soc_targets.tags({"battery": {"enabled": False}}, {}, {}, {}) == []


def test_collector_whitelist(monkeypatch, tmp_path):
    # Ladda collectorn via filväg som test_funnel_collector: ett naket
    # "import app" kan i full svit träffa ewapp/webdashboard i stället.
    import importlib.util
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    path = os.path.join(ROOT, "telemetry-collector", "app.py")
    spec = importlib.util.spec_from_file_location("collector_soc_test", path)
    collector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collector)
    ok = ["soc_target:car_80", "soc_target:car_open_90",
          "soc_target:car_floor_100", "soc_target:battery_85_explicit",
          "soc_target:battery_100_default", "soc_target:battery_max_100",
          "soc_target:battery_balance_100", "ready_by:car_schedule",
          "ready_by:car_user", "ready_by:car_guess", "ready_by:car_entity",
          "ready_by:car_none", "planner:next_step_shown", "mode:shadow"]
    for tag in ok:
        assert collector._clean_soc_tag(tag) == tag, tag
    bad = ["soc_target:car_101", "soc_target:car_07:15",
           "soc_target:car_80_extra", "soc_target:bil_80",
           "ready_by:07:15", "ready_by:car_0700",
           "planner:next_step_shown_2026", "soc_target:battery_80_kanske"]
    for tag in bad:
        assert collector._clean_soc_tag(tag) is None, tag


def _store():
    data = {}
    return data, (lambda k, d=None: data.get(k, d)), data.update


def test_next_step_requires_a_day_of_waiting():
    data, get, update = _store()
    assert pns.due(now=1000, get=get, update=update, environ={}) is False
    assert data["planner_waiting_since"] == 1000
    assert pns.due(now=1000 + 3600, get=get, update=update, environ={}) is False
    assert pns.due(now=1000 + 25 * 3600, get=get, update=update, environ={}) is True


def test_next_step_respects_no_and_dismissed():
    for settings in ({"planner_opt_out": True},
                     {"planner_token": "hemlig"},
                     {"portal_signup": {"dismissed": True},
                      "shadow_mode": True},
                     {"planner_next_step_dismissed": True,
                      "planner_waiting_since": 0}):
        data, get, update = _store()
        data.update(settings)
        assert pns.due(now=10**9, get=get, update=update, environ={}) is False
    data, get, update = _store()
    assert pns.due(now=10**9, get=get, update=update,
                   environ={"EW_PLANNER_MODE": "local"}) is False


def test_shown_stamped_once():
    data, get, update = _store()
    assert pns.shown(get=get) is False
    pns.mark_shown(now=123, get=get, update=update)
    pns.mark_shown(now=456, get=get, update=update)
    assert data["planner_next_step_shown_at"] == 123
    assert pns.shown(get=get) is True


def test_onboarding_next_step_connect_planner_before_turn_sharp():
    cfg = {"battery": {"enabled": True, "driver": "x", "capacity_kwh": 10,
                       "control": "styr"},
           "power_meter": {"entities": {"power": "sensor.p"}},
           "fuse": {"main_fuse_a": 25}, "indoor": {"entity": "sensor.t"}}
    settings = {"shadow_mode": True, "fuse_choice": {"a": 25}}
    assert onboarding_status.next_step(
        cfg, settings, planner_waiting=True) == {"id": "connect_planner"}
    assert onboarding_status.next_step(
        cfg, settings, planner_waiting=False) == {"id": "turn_sharp"}
