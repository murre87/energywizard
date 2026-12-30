"""Tester för betalstatus i planner_bridge + planner_status (Stripe-sessioner)."""
from datetime import datetime, timedelta, timezone


def test_bridge_lagrar_och_rensar_betalstatus(tmp_path, monkeypatch):
    import ew_settings
    import planner_bridge

    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    bridge = planner_bridge.Bridge(
        mode="remote", spawn=False, echo=lambda *_: None,
        post=lambda path, wire: {
            "pump_mode": "CHEAP",
            "pump_target_temp": 21.0,
            "log": ["rad"],
            "trial_until": None,
            "trial_days_left": None,
            "trial_state": None,
            "paying": True,
            "billing_plan": "yearly",
            "current_period_end": 1893456000,
        },
    )
    dec = bridge._remote({}, {"pump_mode": "CHEAP", "pump_target_temp": 21.0, "log": []})
    assert "paying" not in dec and "billing_plan" not in dec and "current_period_end" not in dec
    assert ew_settings.get("planner_paying") is True
    assert ew_settings.get("planner_billing_plan") == "yearly"
    assert ew_settings.get("planner_period_end") == 1893456000

    # Om provperiod kommer tillbaka (t.ex. avslutad/ny trial) rensas betalstatus.
    bridge._post = lambda path, wire: {
        "pump_mode": "CHEAP",
        "pump_target_temp": 21.0,
        "log": ["rad"],
        "trial_until": 1893456000,
        "trial_days_left": 10,
        "trial_state": "active",
    }
    bridge._remote({}, {"pump_mode": "CHEAP", "pump_target_temp": 21.0, "log": []})
    assert ew_settings.get("planner_paying") is False
    assert ew_settings.get("planner_billing_plan") is None
    assert ew_settings.get("planner_period_end") is None


def test_cloud_status_tre_tillstand_och_vip():
    import planner_status

    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    base = {"planner_token": "tok", "planner_mode": "remote", "planner_status": "active"}

    # Betalande
    paying = planner_status.cloud_status(
        {**base, "planner_paying": True, "planner_billing_plan": "monthly",
         "planner_period_end": int((now + timedelta(days=25)).timestamp())}.get,
        environ={}, now=now,
    )
    assert paying["paying"] is True
    assert paying["billing_plan"] == "monthly"
    assert paying["current_period_end"] is not None
    assert paying["trial_state"] is None

    # VIP/owner ser aldrig betalande/säljkort
    vip = planner_status.cloud_status(
        {**base, "premium_admin": True, "planner_paying": True}.get,
        environ={}, now=now,
    )
    assert vip["entitled"] is True
    assert vip["paying"] is False

    # Opt-out ser aldrig betalande/säljkort
    opt_out = planner_status.cloud_status(
        {**base, "planner_opt_out": True, "planner_paying": True}.get,
        environ={}, now=now,
    )
    assert opt_out["opt_out"] is True
    assert opt_out["paying"] is False
