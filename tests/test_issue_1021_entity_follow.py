"""#1021: namnbyte i HA följs via registrets stabila id, utan tyst unavailable."""
import os
import sys
from unittest.mock import patch

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import entity_follow as ef
import homeassistant as ha


def test_config_entities_are_collected_from_nested_config():
    cfg = {"heat_pump": {"entities": {"climate": "climate.pump"}},
           "solar": {"pv_power_entity": "sensor.a, sensor.b"}, "name": "Hus 1", "url": "http://x.y"}
    assert ef.config_entities(cfg) == {"climate.pump", "sensor.a", "sensor.b"}


def test_rename_is_detected_once_and_cleared_when_old_name_returns():
    known = {"sensor.pulse": "abc"}
    known, aliases, found = ef.detect({"sensor.pulse"}, {"sensor.tibber_pulse": "abc"}, known, {})
    assert found == [("sensor.pulse", "sensor.tibber_pulse")] and aliases == {"sensor.pulse": "sensor.tibber_pulse"}
    _, aliases2, found2 = ef.detect({"sensor.pulse"}, {"sensor.tibber_pulse": "abc"}, known, aliases)
    assert found2 == [] and aliases2 == aliases
    _, aliases3, _ = ef.detect({"sensor.pulse"}, {"sensor.pulse": "abc"}, known, aliases)
    assert aliases3 == {}


def test_unknown_entities_never_get_a_guessed_alias():
    _, aliases, found = ef.detect({"sensor.gone"}, {"sensor.other": "zzz"}, {}, {})
    assert aliases == {} and found == []


def test_tick_runs_at_most_hourly(monkeypatch):
    calls = []
    ef._state["at"] = 0
    monkeypatch.setattr("ew_settings.get", lambda k, d=None: {})
    monkeypatch.setattr("ew_settings.update", lambda **kw: None)
    ef.tick({}, now=10_000, fetch=lambda: calls.append(1) or [])
    ef.tick({}, now=10_100, fetch=lambda: calls.append(1) or [])
    assert len(calls) == 1


def test_reads_and_writes_follow_the_alias(monkeypatch):
    monkeypatch.setattr(ha, "_aliases", lambda: {"switch.old": "switch.new"})
    cache = {"switch.new": {"entity_id": "switch.new", "state": "on"}}
    ha._apply_aliases(cache)
    assert cache["switch.old"]["state"] == "on"
    from unittest.mock import MagicMock
    readback = MagicMock(status_code=200)
    readback.json.return_value = {"entity_id": "switch.new", "state": "on",
                                  "attributes": {}}
    with patch.object(ha.requests, "post") as post, \
         patch.object(ha.requests, "get", return_value=readback):
        post.return_value.raise_for_status.return_value = None
        assert ha._call_service("switch.old", "switch/turn_on", {"entity_id": "switch.old"}) is True
    assert post.call_args.kwargs["json"]["entity_id"] == "switch.new"
