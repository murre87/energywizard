"""Tester för #866: retry i set_switch / set_climate_temperature / call_service och mjukare 500 i press_button."""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import homeassistant as ha  # noqa: E402


def _resp(status=200, state="on", attrs=None):
    r = MagicMock()
    r.status_code = status
    # Återläsningen (planner-lärdom 2): entiteten står på värdet efter skrivning.
    r.json.return_value = {"entity_id": "switch.spa_plug", "state": state,
                           "attributes": attrs or {"temperature": 38.0}}
    if status >= 400:
        err = requests.HTTPError(f"HTTP {status}", response=r)
        r.raise_for_status.side_effect = err
    else:
        r.raise_for_status.return_value = None
    return r


def test_set_switch_retries_on_timeout():
    calls = [requests.ReadTimeout("timeout"), _resp(200)]
    with patch.object(ha.requests, "post", side_effect=calls) as post_mock, \
         patch.object(ha.requests, "get", return_value=_resp(200, state="on")), \
         patch.object(ha.time, "sleep"):
        assert ha.set_switch("switch.spa_plug", True) is True
    assert post_mock.call_count == 2


def test_set_climate_temperature_retries_on_503():
    calls = [_resp(503), _resp(200)]
    with patch.object(ha.requests, "post", side_effect=calls) as post_mock, \
         patch.object(ha.requests, "get", return_value=_resp(200)), \
         patch.object(ha.time, "sleep"):
        assert ha.set_climate_temperature("climate.spa", 38.0) is True
    assert post_mock.call_count == 2


def test_call_service_retries_on_connection_error():
    calls = [requests.ConnectionError("reset"), _resp(200)]
    with patch.object(ha.requests, "post", side_effect=calls) as post_mock, \
         patch.object(ha.time, "sleep"):
        assert ha.call_service("modbus", "write_register", {"address": 15, "value": 200}) is True
    assert post_mock.call_count == 2


def test_press_button_500_is_warning_not_fail():
    with patch.object(ha.requests, "post", return_value=_resp(500)), \
         patch.object(ha, "_fail") as fail_mock:
        assert ha.press_button("button.leaf_update_data") is False
    assert fail_mock.call_count == 0
