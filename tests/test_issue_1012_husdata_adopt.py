"""#1012: hittad Husdata-pump sparas direkt, tar aldrig över en annan pump."""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import husdata_adopt as h


def test_saves_host_on_empty_config():
    cfg, msg = h.apply({"heat_pump": {"enabled": False}}, "192.168.1.227")
    assert cfg["heat_pump"] == {"enabled": True, "driver": "thermia_husdata",
                                "connection": {"modbus_host": "192.168.1.227", "modbus_port": 502, "unit_id": 1}}
    assert "192.168.1.227" in msg


def test_moves_existing_husdata_and_keeps_the_rest():
    before = {"heat_pump": {"enabled": True, "driver": "thermia_husdata", "indoor_min": 19,
                            "connection": {"modbus_host": "192.168.1.240", "unit_id": 2}}}
    cfg, msg = h.apply(before, "192.168.1.227")
    assert cfg["heat_pump"]["indoor_min"] == 19
    assert cfg["heat_pump"]["connection"] == {"modbus_host": "192.168.1.227", "modbus_port": 502, "unit_id": 2}
    assert "bytt" in msg


def test_never_takes_over_another_pump_driver():
    with pytest.raises(ValueError, match="other_driver"):
        h.apply({"heat_pump": {"enabled": True, "driver": "nibe_local"}}, "192.168.1.5")


@pytest.mark.parametrize("ip", ["8.8.8.8", "127.0.0.1", "nonsense", "", None])
def test_only_private_lan_addresses(ip):
    with pytest.raises(ValueError, match="invalid_ip"):
        h.apply({}, ip)


def test_web_offers_one_tap_instead_of_env():
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    assert "PUMP_IP=${f.ip}" not in js and 'postJSON("api/house-config/husdata"' in js
