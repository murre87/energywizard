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


def test_set_switch_read_timeout_ingen_direkt_retry_men_backoff():
    # Antons Balboa 2026-12-23: read-timeout = integrationen hänger (offline
    # enhet). Omedelbar omprövning fördubblar bara blockeringen; i stället
    # backoff 15/30/60 min och ett prov när pausen är slut. Snabba avbrott
    # (502/503/504, anslutningsfel) omprövas fortfarande direkt - testerna nedan.
    ha._states_cache["switch.spa_plug"] = {"entity_id": "switch.spa_plug",
                                           "state": "off", "attributes": {}}
    with patch.object(ha.requests, "post", side_effect=requests.ReadTimeout("timeout")) as post_mock, \
         patch.object(ha.time, "sleep"):
        assert ha.set_switch("switch.spa_plug", True) is False
        assert ha.set_switch("switch.spa_plug", True) is False   # under paus: avstår
    assert post_mock.call_count == 1
    assert ("switch.spa_plug", "switch/turn_on") in ha._cmd_backoff


def test_set_switch_retries_on_connection_error():
    ha._states_cache["switch.spa_plug"] = {"entity_id": "switch.spa_plug",
                                           "state": "off", "attributes": {}}
    calls = [requests.ConnectionError("reset"), _resp(200)]
    with patch.object(ha.requests, "post", side_effect=calls) as post_mock, \
         patch.object(ha.requests, "get", return_value=_resp(200, state="on")), \
         patch.object(ha.time, "sleep"):
        assert ha.set_switch("switch.spa_plug", True) is True
    assert post_mock.call_count == 2


def test_set_climate_temperature_retries_on_503():
    ha._states_cache["climate.spa"] = {"entity_id": "climate.spa", "state": "heat", "attributes": {}}
    calls = [_resp(503), _resp(200)]
    # Läs-före-skriv ser gamla börvärdet (37), återläsningen efter POST det nya (38).
    gets = [_resp(200, attrs={"temperature": 37.0}), _resp(200)]
    with patch.object(ha.requests, "post", side_effect=calls) as post_mock, \
         patch.object(ha.requests, "get", side_effect=gets), \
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
