"""Vem styr vad? — ägarval per sak, sparas direkt (Emil 2026-12-16)."""
import pytest

import control_owners as co
import grid_rewards as gr

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def settings(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    yield
    ew_settings._cache.update(mtime=None, data={})


def test_defaults_are_ew_and_battery_mode_unset():
    cfg = co.load()
    assert cfg == {"pump": "ew", "hotwater": "ew", "spa": "ew", "lamps": "ew",
                   "battery_mode": None}
    assert not co.pump_self() and not co.hotwater_off()
    assert not co.spa_off() and not co.lamps_off()
    assert co.battery_mode() is None


def test_pump_self_also_leaves_hot_water_alone():
    co.set_choice("pump", "self")
    assert co.pump_self() and co.hotwater_off()
    co.set_choice("pump", "ew")
    co.set_choice("hotwater", "off")
    assert not co.pump_self() and co.hotwater_off()


def test_invalid_choice_rejected_and_nothing_saved():
    with pytest.raises(co.ControlOwnersError):
        co.set_choice("pump", "tibber")
    with pytest.raises(co.ControlOwnersError):
        co.set_choice("garage", "off")
    assert co.load()["pump"] == "ew"


def test_battery_mode_roundtrip():
    co.set_choice("battery_mode", "samarbete")
    assert co.battery_mode() == "samarbete"
    co.set_choice("battery_mode", "av")
    assert co.load()["battery_mode"] == "av"


def test_none_owner_never_written_and_battery_off():
    cfg = gr.set_owner(gr.normalize({}), "tesla", "car", "Tesla Model Y", "none")
    assert cfg["opt_in"] is True
    assert gr.effective_owner(cfg, "tesla", NOW) == "none"
    assert gr.may_write(cfg, "tesla", NOW) is False
    assert gr.tibber_owned(cfg, NOW) == []
    bat = gr.set_owner(gr.normalize({}), "battery", "battery", "Husbatteriet", "none")
    assert gr.battery_control_override("styr", bat, NOW) == "av"
    assert gr.status(bat, NOW)["devices"][0]["may_write"] is False


def test_set_owner_prefills_and_keeps_advanced_fields():
    cfg = gr.normalize({"opt_in": True, "devices": [
        {"id": "tesla", "kind": "car", "owner": "tibber", "label": "Tesla",
         "target_soc": 90, "deadline": "06:30"}]})
    cfg = gr.set_owner(cfg, "tesla", "car", "Tesla Model Y", "ew")
    dev = gr.device(cfg, "tesla")
    assert dev["owner"] == "ew" and dev["target_soc"] == 90
    assert dev["deadline"] == "06:30" and dev["label"] == "Tesla Model Y"
    # Ny enhet förifylls ur installationens namn, ingen formulärifyllnad.
    cfg = gr.set_owner(cfg, "leaf", "car", "Nissan Leaf", "tibber")
    assert gr.device(cfg, "leaf")["label"] == "Nissan Leaf"
    assert gr.effective_owner(cfg, "leaf", NOW) == "tibber"
    with pytest.raises(gr.GridRewardsError):
        gr.set_owner(cfg, "leaf", "car", "Nissan Leaf", "manual")


def test_menu_and_advanced_heading_in_wd():
    js = open("webdashboard/static/app.js", encoding="utf-8").read()
    assert "Vem styr vad?" in js and "mountControlOwners" in js
    assert "Avancerat: Tibber Grid Rewards" in js
    assert "Säkringsskyddet är alltid på" in js
    assert "stänger du också av det i Tibber-appen" in js
    assert "håller tills du väljer Auto igen" not in js
    assert "högst 6 timmar" in js


def test_engine_gates_exist():
    main = open("smartbox/main.py", encoding="utf-8").read()
    assert "control_owners.pump_self" in main
    assert "control_owners.hotwater_off" in main
    assert "control_owners.spa_off" in main
    assert "control_owners.lamps_off" in main
    assert "reset_curve_offset" in main
