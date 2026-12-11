"""Regressionstester för #857: aktiva flottbuggar från telemetrin."""
import datetime
from unittest.mock import patch

import requests

import gpm
import homeassistant as ha
import nordpool


def test_planning_buy_price_hanterar_none_spot():
    now = datetime.datetime(2026, 12, 11, 12, 0, tzinfo=datetime.timezone.utc)
    assert nordpool.planning_buy_price(None, now) is None


import pytest


@pytest.mark.no_planner_input_guard
def test_gpm_evaluate_kraschar_inte_vid_none_pris_eller_grans():
    with patch.object(gpm.GlobalPriorityManager, "_restore_compressor_lock", return_value=None):
        mgr = gpm.GlobalPriorityManager()
    state = {
        "current_price": None,
        "dynamic_limit": None,
        "hysteresis": None,
        "predicted_cooling_rate": None,
        "indoor_temp": 21.0,
        "outdoor_temp": 0.0,
        "avg_net_w": 1200.0,
        "car_ids": [],
    }
    res = mgr.evaluate(state)
    assert isinstance(res, dict)
    assert "pump_target_temp" in res


def test_ha_400_system_not_ready_forblir_driftvarning(monkeypatch, capsys):
    monkeypatch.setattr(ha, "_BASE", "http://supervisor/core/api")
    ha._ha_fail["n"] = 0
    resp = requests.Response()
    resp.status_code = 400
    resp._content = b'{"result":"error","message":"System is not ready with state: setup"}'
    err = requests.HTTPError("400 Client Error: Bad Request", response=resp)

    with patch.object(ha.requests, "get", side_effect=err):
        for _ in range(60):
            assert ha.update_states() is False
    out = capsys.readouterr().out
    assert "⚠️ HA svarar inte" in out
    assert "❌ HA: Fel vid update_states" not in out
