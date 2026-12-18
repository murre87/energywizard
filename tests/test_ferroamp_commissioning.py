"""#1049: Ferroamp-styrning nåbar från webben, med samma intyg som YAML-vägen."""
import ferroamp_commissioning as fc
import house_config


def _form(**kw):
    base = {"host": "192.168.1.50", "transport": "modbus", "control": "samarbete"}
    base.update(kw)
    return base


def test_offer_only_when_ferroamp_found_in_the_house():
    # Plug-and-play (Emil 2026-12-18): "inget batteri" är inte ett fynd.
    # Hus utan Ferroamp ska aldrig se märket; kortet nås via
    # "Lägg till utrustning" för den som faktiskt har en EnergyHub.
    assert fc.status({})["offer"] is False
    assert fc.status({"battery": {"enabled": True, "driver": "huawei"}})["offer"] is False
    assert fc.status({"solar": {"driver": "ferroamp_modbus"}})["offer"] is True


def test_read_only_without_attestations():
    cfg, err = fc.apply({}, _form())
    assert err is None
    bat = cfg["battery"]
    assert bat["driver"] == "ferroamp_modbus" and bat["control"] == "samarbete"
    assert bat["modbus"] == {"host": "192.168.1.50", "port": 502, "unit_id": 1}
    assert bat["live_control_confirmed"] is False
    st = fc.status(cfg)
    assert st["present"] and not st["can_control"] and st["hardware_verified"] is False


def test_control_refused_without_both_attestations():
    _, err = fc.apply({}, _form(control="styr", default_mode_verified=True))
    assert err and "annat system" in err
    _, err = fc.apply({}, _form(control="styr", exclusive_owner_confirmed=True))
    assert err
    _, err = fc.apply({}, _form(control="styr", transport="mqtt", mqtt_host="10.0.0.2",
                                default_mode_verified=True, exclusive_owner_confirmed=True))
    assert err and "MQTT" in err


def test_control_with_attestations_builds_driver_in_shadow_gate():
    cfg, err = fc.apply({}, _form(control="styr", default_mode_verified=True, exclusive_owner_confirmed=True))
    assert err is None
    assert fc.status(cfg)["can_control"] is True
    # Skarpt i skuggläge är aldrig ett kortval.
    assert cfg["battery"]["live_control_confirmed"] is False


def test_keeps_existing_ferroamp_fields_and_solar_host():
    old = {"battery": {"enabled": True, "driver": "ferroamp_modbus", "control": "styr", "capacity_kwh": 15,
                       "live_control_confirmed": True, "default_mode_verified": True,
                       "exclusive_owner_confirmed": True, "modbus": {"host": "10.0.0.9", "port": 5020, "unit_id": 3}},
           "solar": {"enabled": True, "driver": "ferroamp_modbus", "modbus": {"host": "10.0.0.9"}}}
    cfg, err = fc.apply(old, _form(host="10.0.0.10", control="samarbete"))
    assert err is None
    bat = cfg["battery"]
    assert bat["capacity_kwh"] == 15 and bat["modbus"]["port"] == 5020 and bat["modbus"]["unit_id"] == 3
    assert bat["modbus"]["host"] == "10.0.0.10" and bat["live_control_confirmed"] is False
    assert cfg["solar"]["modbus"]["host"] == "10.0.0.10"
    assert old["battery"]["modbus"]["host"] == "10.0.0.9"   # indata orörd


def test_never_takes_over_another_battery():
    cfg = {"battery": {"enabled": True, "driver": "generic", "capacity_kwh": 10}}
    out, err = fc.apply(cfg, _form())
    assert err and out["battery"]["driver"] == "generic"


def test_bad_host_rejected():
    for host in ("", "192.168.1.XXX", "a b", "http://x"):
        _, err = fc.apply({}, _form(host=host))
        assert err, host


def test_written_config_builds_ferroamp_driver(tmp_path, monkeypatch):
    import yaml
    cfg, err = fc.apply({}, _form(control="styr", default_mode_verified=True, exclusive_owner_confirmed=True))
    assert err is None
    p = tmp_path / "house.yaml"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    loaded = house_config.load_house_config(str(p))
    import battery_limits, ew_settings
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    drv = house_config.build_battery_driver(loaded)
    assert type(drv).__name__ == "FerroampBatteryDriver"
    assert drv._enabled is True and drv._live_in_shadow is False
