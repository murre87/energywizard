"""#869: nedladdad house_config.yaml tar med värmepump och säkring från filen motorn läser."""
import house_config


def test_nedladdning_behaller_pump_och_sakring():
    existing = {
        "house_id": "keab",
        "heat_pump": {"enabled": True, "driver": "ha_entities", "entities": {"room_target": "number.rum"}},
        "fuse": {"main_fuse_a": 20, "load_side_a": 16},
        "evs": [{"id": "bil", "battery_kwh": 11.26}],
    }
    generated = {
        "house_id": "mitt-hus",
        "heat_pump": {"enabled": False},
        "fuse": {"main_fuse_a": 25},
        "evs": [{"id": "bil", "battery_kwh": 60}],
    }
    out = house_config.running_config_for_download(existing, generated, heat_pump_selected=False)
    assert out["house_id"] == "keab"
    assert out["heat_pump"]["driver"] == "ha_entities"
    assert out["heat_pump"]["enabled"] is True
    assert out["fuse"]["main_fuse_a"] == 20
    assert out["fuse"]["load_side_a"] == 16
    assert out["evs"][0]["battery_kwh"] == 11.26


def test_vald_pump_i_guiden_far_ersatta():
    existing = {"heat_pump": {"enabled": True, "driver": "old", "host": "10.0.0.2"}}
    generated = {"heat_pump": {"enabled": True, "driver": "ha_entities"}}
    out = house_config.running_config_for_download(existing, generated, heat_pump_selected=True)
    assert out["heat_pump"]["driver"] == "ha_entities"
    assert "host" not in out["heat_pump"]


def test_utan_fil_ar_guiden_oforandrad():
    generated = {"heat_pump": {"enabled": False}, "fuse": {"main_fuse_a": 25}}
    assert house_config.running_config_for_download(None, generated, heat_pump_selected=False) == generated
