"""#900: F730/F370-preset, shadow-opt-in, pumpmätare med källmärkning, mätareditor.

Idéerna kommer från hittepos fork (se issue #900), implementationen är egen.
"""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ew_settings  # noqa: E402
import pump_meter  # noqa: E402
import pump_shadow  # noqa: E402


@pytest.fixture(autouse=True)
def _settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    yield
    ew_settings._cache.update(mtime=None, data={})


# --- pumpmätare: strikt validering ---

def test_energy_counter_is_rejected():
    assert pump_meter.reading_w(12345.0, "kWh") is None
    assert pump_meter.reading_w(12345.0, "W", device_class="energy") is None
    assert pump_meter.reading_w(12345.0, "W", state_class="total_increasing") is None
    assert pump_meter.reading_w(12.0, "A") is None


def test_kw_and_zero_are_valid():
    assert pump_meter.reading_w(1.5, "kW") == 1500.0
    assert pump_meter.reading_w(0, "W") == 0.0
    assert pump_meter.sum_w([(0, "W", "power", "measurement")]) == 0.0


def test_phases_sum_only_when_complete():
    ok = [(500, "W", "power", None), (0.4, "kW", "power", None), (300, "W", "power", None)]
    assert pump_meter.sum_w(ok) == 1200.0
    missing = [(500, "W", "power", None), (None, "W", "power", None), (300, "W", "power", None)]
    assert pump_meter.sum_w(missing) is None
    assert pump_meter.sum_w([]) is None
    assert pump_meter.reading_w(-5, "W") is None
    assert pump_meter.reading_w(99999, "W") is None


def test_resolve_source_chain():
    assert pump_meter.resolve(900, 800, 2000, 1) == {"w": 900.0, "source": "elmätare"}
    assert pump_meter.resolve(None, 800, 2000, 1) == {"w": 800.0, "source": "drivrutin"}
    assert pump_meter.resolve(None, None, 2000, 1) == {"w": 2000.0, "source": "uppskattad"}
    assert pump_meter.resolve(None, None, 2000, None) == {"w": None, "source": "okänd"}
    assert pump_meter.resolve(0, 800, 2000, 0) == {"w": 0.0, "source": "elmätare"}


# --- mätareditor ---

def test_meter_editor_normalize_and_save():
    cfg = pump_meter.save({
        "pump": {"mode": "phases", "entities": ["sensor.pump_l1", "sensor.pump_l2", "sensor.pump_l3"]},
        "main": {"entities": ["sensor.huvud"]},
        "others": [{"name": "Garage", "entities": ["sensor.garage_w"]}]})
    assert pump_meter.pump_entities(cfg) == ["sensor.pump_l1", "sensor.pump_l2", "sensor.pump_l3"]
    assert pump_meter.main_entity(cfg) == "sensor.huvud"
    assert pump_meter.load()["others"][0]["name"] == "Garage"


def test_meter_editor_rejects_bad_input():
    with pytest.raises(pump_meter.MeterError):
        pump_meter.normalize({"pump": {"mode": "total", "entities": ["sensor.a", "sensor.b"]}})
    with pytest.raises(pump_meter.MeterError):
        pump_meter.normalize({"pump": {"mode": "phases", "entities": ["sensor.a"]}})
    with pytest.raises(pump_meter.MeterError):
        pump_meter.normalize({"others": [{"name": "", "entities": ["sensor.a"]}]})
    # ogiltiga entiteter tappas aldrig in tyst som mätare
    assert pump_meter.normalize({"main": {"entities": ["light.kok"]}})["main"]["entities"] == []


def test_meter_editor_defaults_from_house_config():
    cfg = pump_meter.load({"heat_pump": {"entities": {"power_w": ["sensor.p1", "sensor.p2"]}},
                           "power_meter": {"entities": {"power_w": "sensor.netto"}}})
    assert cfg["pump"] == {"mode": "phases", "entities": ["sensor.p1", "sensor.p2"]}
    assert cfg["main"]["entities"] == ["sensor.netto"]


# --- shadow-opt-in ---

HP = {"enabled": True, "driver": "ha_entities", "preset": "nibe_f730", "unverified": True,
      "entities": {"curve_offset": "number.heat_offset_s1_47011"}}


def test_unverified_pump_is_shadow_until_confirmed():
    assert pump_shadow.applies(HP)
    assert not pump_shadow.allowed(HP)
    with pytest.raises(ValueError):
        pump_shadow.confirm(exclusive=False)
    pump_shadow.confirm(exclusive=True)
    assert pump_shadow.allowed(HP)
    pump_shadow.back_to_shadow()
    assert not pump_shadow.allowed(HP)


def test_existing_installs_are_not_gated():
    assert pump_shadow.allowed({"enabled": True, "driver": "thermia_husdata"})
    assert pump_shadow.allowed({"enabled": True, "driver": "ha_entities"})
    assert not pump_shadow.applies({"enabled": False, "preset": "nibe_f730"})


def test_restart_reverts_and_resets_own_residual_offset():
    pump_shadow.confirm(exclusive=True)
    written = []
    result = pump_shadow.reset_on_start(HP, read_offset=lambda: 3,
                                        write_offset=lambda v: written.append(v) or True,
                                        log=lambda *_: None)
    assert result["was_confirmed"] and result["reset_offset"] and written == [0.0]
    assert not pump_shadow.allowed(HP)


def test_restart_warns_but_does_not_touch_foreign_offset():
    written = []
    result = pump_shadow.reset_on_start(HP, read_offset=lambda: 2,
                                        write_offset=lambda v: written.append(v) or True,
                                        log=lambda *_: None)
    assert result["warned"] and not result["reset_offset"] and written == []


# --- drivrutin: samma omräkning i journal som i kommando, strikt mätare ---

class _FakeHA:
    def __init__(self, states):
        self._states_cache = states
        self.sent = []

    def _get_numeric_state(self, ent):
        st = self._states_cache.get(ent) or {}
        try:
            return float(st.get("state"))
        except (TypeError, ValueError):
            return None

    def _get_raw_state(self, ent):
        return (self._states_cache.get(ent) or {}).get("state")

    def _get_numeric_attribute(self, ent, attr):
        return None

    def set_number(self, ent, v):
        self.sent.append((ent, v))
        return True


def _driver(states, cfg=None):
    from drivers import host
    from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver
    fake = _FakeHA(states)
    host.bind(homeassistant=fake)
    return HaEntitiesHeatPumpDriver(
        entities={"indoor_temp": "sensor.bt50", "curve_offset": "number.heat_offset_s1_47011",
                  "power_w": ["sensor.pump_l1", "sensor.pump_l2"]},
        cfg=cfg or {}), fake


def _states(power_attrs=None):
    attrs = power_attrs or {"unit_of_measurement": "W", "device_class": "power"}
    return {"sensor.bt50": {"state": "21.0", "attributes": {}},
            "sensor.pump_l1": {"state": "500", "attributes": attrs},
            "sensor.pump_l2": {"state": "0.4", "attributes": {"unit_of_measurement": "kW",
                                                              "device_class": "power"}}}


def test_driver_power_is_strict_and_source_labelled():
    from drivers import host
    try:
        drv, _ = _driver(_states())
        out = drv.read_sensors()
        assert out["compressor_power_w"] == 900.0
        assert out["compressor_power_source"] == "elmätare"
        drv2, _ = _driver(_states({"unit_of_measurement": "kWh", "device_class": "energy"}))
        out2 = drv2.read_sensors()
        assert out2["compressor_power_w"] is None
        assert out2["compressor_power_source"] == "okänd"
    finally:
        host.unbind()


def test_driver_shadow_journals_same_offset_as_command():
    from drivers import host
    recorded = []

    class FakeShadow:
        active = staticmethod(lambda: False)
        record = staticmethod(lambda what, detail="": recorded.append((what, detail)))

    try:
        drv, fake = _driver(_states(), cfg={"preset": "nibe_f730", "unverified": True})
        host.bind(shadow=FakeShadow)
        assert drv.set_room_temp(22.5) is True
        assert fake.sent == []                                   # inget skickat i skuggläge
        assert recorded == [("Värmepump (HA, kurva)", "number.heat_offset_s1_47011=4")]
        pump_shadow.confirm(exclusive=True)
        assert drv.set_room_temp(22.5) is True
        assert fake.sent == [("number.heat_offset_s1_47011", 4)]  # exakt samma värde skarpt
    finally:
        host.unbind()


# --- discovery-preset + genererad konfig ---

def test_discovery_marks_nibe_preset_and_candidates():
    import discovery
    ents = [
        {"e": "sensor.bt1_ute", "n": "BT1 Utetemperatur", "dc": "temperature", "u": "°C", "st": "-2"},
        {"e": "sensor.bt50_rum", "n": "BT50 Rumstemperatur", "dc": "temperature", "u": "°C", "st": "21"},
        {"e": "number.heat_offset_s1_47011", "n": "Heating offset climate system 1 (47011)", "st": "0"},
        {"e": "sensor.kompressorfrekvens", "n": "Kompressorfrekvens", "u": "Hz", "st": "40"},
    ]
    found = discovery.discover_house(ents)
    hp = found["heat_pump"]
    assert hp["preset"] == "nibe_f730" and hp["unverified"] is True
    assert hp["entities"]["curve_offset"] == "number.heat_offset_s1_47011"
    assert hp["entities"]["compressor"] == "sensor.kompressorfrekvens"
    assert found["heat_pump_candidates"]["number"][0]["entity"] == "number.heat_offset_s1_47011"
    assert len(found["heat_pump_candidates"]["temperature"]) == 2
