"""Genomlysning varv 2 (2026-12-16 natt): motsägelser mellan API-fält."""
import pump_meter
import savings


def test_pulse_import_w_ar_huvudmatare():
    cfg = {"power_meter": {"driver": "tibber_pulse",
                           "entities": {"import_w": "sensor.tibber_pulse_effekt",
                                        "export_w": "sensor.tibber_pulse_export"}}}
    out = pump_meter.from_house_config(cfg)
    assert out["main"]["entities"] == ["sensor.tibber_pulse_effekt"]


def test_benefit_status_pending_error_ready(monkeypatch):
    monkeypatch.setitem(savings._benefit_cache, "val", None)
    monkeypatch.setitem(savings._refresh, "error", None)
    assert savings.benefit_status() == "pending"
    monkeypatch.setitem(savings._refresh, "error", "ValueError")
    assert savings.benefit_status() == "error"
    monkeypatch.setitem(savings._benefit_cache, "val", {"days": 40})
    assert savings.benefit_status() == "ready"


def test_hot_water_mode_thermia_ar_pump():
    import house_config
    cfg = {"heat_pump": {"enabled": True, "driver": "thermia_husdata"}}
    assert house_config.hot_water_mode(cfg) == "pump"
    assert house_config.hot_water_mode({}) == "off"
    nibe = {"heat_pump": {"enabled": True, "driver": "nibe_local",
                          "hot_water_control": {"enabled": True, "driver": "nibe_local"}}}
    assert house_config.hot_water_mode(nibe) == "boost"


def test_genomlysning_fangar_motsagelser():
    import genomlysning
    cfg = {"heat_pump": {"enabled": True, "driver": "thermia_husdata"}}
    found = genomlysning.check(cfg, claims={"hot_water_enabled": False,
                                            "temp_cheap": 21.0, "temp_expensive": 22.0,
                                            "peak_shaving_active": True,
                                            "peak_shaving_enabled": False})
    codes = {f["code"] for f in found}
    assert codes == {"hot_water_status_denies_control",
                     "temp_expensive_not_below_cheap",
                     "peak_shaving_active_while_disabled"}


def test_genomlysning_fangar_avvisade_kommandon():
    import genomlysning
    claims = {"rejected_commands": [{"service": "climate/set_temperature", "domain": "climate", "count": 76}]}
    found = genomlysning.check({}, claims=claims)
    assert any(f["code"] == "command_rejected_by_ha" and f["count"] == 76 for f in found)
    assert genomlysning.check({}, claims={"rejected_commands": []}) == []
