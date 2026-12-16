"""#953 Verifiering A före skarp styrning: 14 poster, dubbel bil, blockering, kvitto."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import verification as v  # noqa: E402

FULL = {
    "_fuse_in_file": True,
    "fuse": {"main_fuse_a": 20},
    "power_meter": {"driver": "tibber_pulse"},
    "evs": [{"id": "a", "name": "Model Y", "charger": {"id": "box1"}},
            {"id": "b", "name": "Model Y", "charger": {"id": "box1"}}],
    "battery": {"enabled": True, "control": "styr"},
    "heat_pump": {"enabled": True, "driver": "shelly",
                  "entities": {"water_temp": "sensor.vv", "outdoor_temp": "sensor.ute"}},
    "solar": {"enabled": True},
    "spa": {"enabled": False},
}


def test_fourteen_items_in_three_groups():
    items = v.build_items(FULL, {"price_area": "SE3"}, indoor_labels=[])
    assert len(items) == 14
    assert [i["group"] for i in items] == ["Mäter"] * 4 + ["Styr"] * 6 + ["Skydd & avtal"] * 4
    ids = [i["id"] for i in items]
    assert ids == ["lastmatare", "innetemp", "utetemp", "solceller", "bilar", "laddbox",
                   "batteri", "varmepump", "varmvatten", "spabad", "sakring",
                   "elavtal", "effektavgift", "komfort"]


def test_double_car_flagged_and_missing_indoor_warns_but_allows():
    items = {i["id"]: i for i in v.build_items(FULL, {}, indoor_labels=[])}
    assert items["bilar"]["warn"] and "likadana" in items["bilar"]["warn_note"]
    assert items["innetemp"]["warn"] and items["innetemp"]["yes_label"] == "Okej, kör ändå"
    assert not items["innetemp"]["blocking"]
    assert "Pulse" in items["lastmatare"]["title"]
    assert "alltid på" in items["sakring"]["desc"]


def test_missing_meter_blocks_even_if_all_confirmed():
    cfg = {**FULL, "power_meter": {}}
    items = v.build_items(cfg, {}, indoor_labels=["Vardagsrum"])
    assert [i for i in items if i["id"] == "lastmatare"][0]["blocking"]
    assert v.validate_answers(items, [i["id"] for i in items]) is not None


def test_all_confirmed_required_and_receipt_fingerprint():
    items = v.build_items(FULL, {"price_area": "SE3"}, indoor_labels=["Vardagsrum"])
    assert v.validate_answers(items, [i["id"] for i in items[:-1]]) is not None
    assert v.validate_answers(items, [i["id"] for i in items]) is None
    r = v.receipt(items, "owner", 123)
    assert v.receipt_valid(r, items)
    changed = v.build_items({**FULL, "fuse": {"main_fuse_a": 25}},
                            {"price_area": "SE3"}, indoor_labels=["Vardagsrum"])
    assert not v.receipt_valid(r, changed)


def test_absence_confirmed_and_grid_rewards_named():
    items = {i["id"]: i for i in v.build_items(
        {"_fuse_in_file": True, "fuse": {"main_fuse_a": 25},
         "power_meter": {"driver": "power_w"}},
        {"price_area": "SE4", "capacity_tariff": {"enabled": True}},
        indoor_labels=["Hall"],
        grid_rewards={"opt_in": True, "devices": [{"id": "tesla", "owner": "tibber"}]})}
    assert items["spabad"]["yes_label"] == "Stämmer, inga"
    assert items["bilar"]["title"] == "Bilar: inga"
    assert "SE4" in items["elavtal"]["desc"] and "Tibber styr tesla" in items["elavtal"]["desc"]
    assert items["effektavgift"]["title"] == "Effektavgift: påslagen"
