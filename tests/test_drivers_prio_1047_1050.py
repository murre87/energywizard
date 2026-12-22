"""Driver-prio 2026-12-22: luckorna som återstod i #1047/#1048/#1049/#491.

Sigrin skrivtak ~12/dygn, Qvantum SmartControl-varning (exklusivitet),
HeishaMon skugggrind (overifierad, ingen preset), FTW läs/styr-etikett.
"""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import ftw_discovery  # noqa: E402
import house_config  # noqa: E402
import pump_shadow  # noqa: E402
from pump_write_guard import PumpWriteGuard  # noqa: E402


def test_sigrin_skrivtak_tolv_per_dygn_simulerat_raknas_inte():
    g = PumpWriteGuard(max_writes_per_day=12)
    t = 1_000_000.0
    for i in range(12):
        assert g.should_attempt(20.0 + i * 0.1, t + i * 60, has_pump=True)
        g.record(20.0 + i * 0.1, True, t + i * 60)
    assert not g.should_attempt(22.0, t + 13 * 60, has_pump=True)
    # Simulerade skrivningar i skuggläge äter aldrig taket.
    g2 = PumpWriteGuard(max_writes_per_day=12)
    for i in range(30):
        assert g2.should_attempt(20.0 + i * 0.1, t + i * 60, has_pump=True, simulated=True)
        g2.record(20.0 + i * 0.1, True, t + i * 60, simulated=True)
    assert g2.should_attempt(21.0, t + 100, has_pump=True)
    # Efter ett dygn släpper taket igen.
    assert g.should_attempt(22.0, t + 86401, has_pump=True)


def test_utan_skrivtak_oförändrat():
    g = PumpWriteGuard()
    t = 1_000_000.0
    for i in range(50):
        assert g.should_attempt(20.0 + i * 0.1, t + i * 60, has_pump=True)
        g.record(20.0 + i * 0.1, True, t + i * 60)


def test_qvantum_smartcontrol_upptacks_och_varnas_aldrig_skrivs():
    from discovery import _qvantum_entities
    ents = [
        {"e": "climate.qvantum_heating", "n": "Qvantum heating"},
        {"e": "switch.qvantum_smart_control", "n": "SmartControl"},
        {"e": "sensor.qvantum_bt2", "n": "BT2"},
    ]
    mapped = _qvantum_entities(ents)
    assert mapped["smart_control"] == "switch.qvantum_smart_control"
    assert mapped["indoor_temp"] == "sensor.qvantum_bt2"
    driver = house_config.build_heat_pump_driver({"heat_pump": {
        "enabled": True, "driver": "ha_entities", "preset": "qvantum_qe6",
        "unverified": True,
        "entities": {"room_target": "climate.qvantum_heating",
                     "smart_control": "switch.qvantum_smart_control"}}})
    with patch("house_config.homeassistant._get_raw_state", return_value="on"), \
            patch("house_config.homeassistant.set_switch") as set_switch, \
            patch("drivers.heatpump_ha_entities.homeassistant.set_climate_temperature",
                  return_value=True), \
            patch("shadow.active", return_value=False), \
            patch("pump_shadow.allowed", return_value=True), \
            patch("builtins.print") as printed:
        assert driver.set_room_temp(21.0) is True
        assert driver.set_room_temp(21.0) is True   # varnar bara en gång
    assert printed.call_count == 1
    assert "SmartControl" in str(printed.call_args)
    set_switch.assert_not_called()


def test_heishamon_skugggrind_utan_preset():
    cfg = {"heat_pump": {"enabled": True, "driver": "heishamon", "host": "192.0.2.60"}}
    assert pump_shadow.applies(cfg["heat_pump"])
    driver = house_config.build_heat_pump_driver(cfg)
    with patch.object(driver, "_command", return_value=True) as command, \
            patch("shadow.active", return_value=False), \
            patch("pump_shadow.allowed", return_value=False), \
            patch("shadow.record") as record:
        assert driver.set_room_temp(21.0) is True       # journalförs, skickas inte
        assert driver._write_curve_offset(2) is True
    command.assert_not_called()
    assert record.call_count == 2
    # Bekräftad ägare: skrivningen går igenom till drivrutinen.
    with patch("shadow.active", return_value=False), \
            patch("pump_shadow.allowed", return_value=True), \
            patch.object(house_config.HeishaMonHeatPumpDriver, "set_room_temp",
                         return_value=True) as sharp:
        assert driver.set_room_temp(21.0) is True
    sharp.assert_called_once()


def test_heishamon_control_false_helt_lasande():
    cfg = {"heat_pump": {"enabled": True, "driver": "heishamon",
                         "host": "192.0.2.60", "control": False}}
    driver = house_config.build_heat_pump_driver(cfg)
    with patch.object(driver, "_command", return_value=True) as command, \
            patch("pump_shadow.allowed", return_value=True):
        assert driver.set_room_temp(21.0) is True
        assert driver._write_paused(True) is True
    command.assert_not_called()


def test_ftw_ferroamp_lasstub_etikett_och_vag_till_ui():
    meta = next(m for m in ftw_discovery.catalog() if m["driver"] == "ferroamp_modbus")
    assert meta["read_only"] is True
    hit = {**meta, "host": "192.0.2.10", "found": ["battery"], "values": {"battery_soc_pct": 50},
           "score": 90, "strong": True}
    p = ftw_discovery.proposal(hit)
    assert p["read_only"] is True and p["control_label"] == "läser bara"
    assert "läser bara" in p["why"] and "Ferroamp-kortet" in p["why"]
    assert "Styrning är av tills du själv slår på den" not in p["why"]
