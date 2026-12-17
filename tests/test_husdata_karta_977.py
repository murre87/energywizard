"""#977: Husdata-kartvalidering i verifieringen + grind för overifierad modell."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import verification as v  # noqa: E402

CFG = {
    "_fuse_in_file": True,
    "fuse": {"main_fuse_a": 20},
    "power_meter": {"driver": "tibber_pulse"},
    "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
    "solar": {"enabled": False},
    "spa": {"enabled": False},
}


def _card(facts=None):
    items = v.build_items(CFG, {}, indoor_labels=["Hall"], facts=facts or {})
    return items, {i["id"]: i for i in items}["husdata_karta"]


def test_unreadable_map_blocks_sharp():
    items, card = _card()
    assert card["blocking"] and "overifierad" in card["title"]
    assert v.validate_answers(items, [i["id"] for i in items]) is not None


def test_unverified_report_blocks_with_problems():
    _, card = _card({"husdata": {"sharp_blocked": True, "status": "overifierad",
                                  "problems": ["register 4: gatewayen saknar det"]}})
    assert card["blocking"] and "register 4" in card["desc"]


def test_read_verified_variant_shows_map_values_and_missing_fields():
    items, card = _card({"husdata": {
        "sharp_blocked": False, "status": "lasverifierad",
        "variant": "förskjuten variant vald efter gatewayens lista (9 register flyttade)",
        "controller": "Thermia Diplomat", "firmware": "360801",
        "missing_names": ["brine in"], "values": {"ute": 6.0, "framledning": 34.0}}})
    assert not card["blocking"] and card["warn"]
    assert "förskjuten variant" in card["title"]
    assert "ute 6 °C" in card["desc"] and "brine in" in card["desc"]
    assert "inte 0" in card["desc"]
    assert v.validate_answers(items, [i["id"] for i in items]) is None


def test_verified_g3_no_warning():
    _, card = _card({"husdata": {"sharp_blocked": False, "status": "verifierad",
                                  "variant": "Diplomat Optimum G3",
                                  "controller": "Thermia Diplomat", "firmware": "360301",
                                  "missing_names": [], "values": {"ute": -2.0}}})
    assert not card["blocking"] and not card["warn"]


def test_no_card_without_husdata():
    cfg = {**CFG, "heat_pump": {"enabled": True, "driver": "shelly"}}
    ids = [i["id"] for i in v.build_items(cfg, {}, indoor_labels=["Hall"])]
    assert "husdata_karta" not in ids and len(ids) == 14
