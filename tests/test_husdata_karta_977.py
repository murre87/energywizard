"""#977: Husdata-kartvalidering i verifieringen + grind för overifierad modell."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import verification as v  # noqa: E402

CFG = {
    "_fuse_in_file": True,
    "fuse": {"main_fuse_a": 20},
    "power_meter": {"driver": "tibber_pulse"},
    # Adress finns: det här testet gäller registerkartan. Pump utan
    # adress är ett eget tillstånd (test_pumpadress_husdata.py).
    "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                  "connection": {"modbus_host": "192.168.1.50"}},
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


def test_compose_skickar_pump_ip_till_webben():
    """Emil 2026-12-18: PUMP_IP fanns bara i smartbox-tjänsten och
    modbus_host saknades i hans config, så webbprocessen kunde inte läsa
    H66:an, husdata_karta blev blockerande och "Verifiera igen" kom
    tillbaka trots giltigt kvitto. Webben (och appen) ska få samma
    pumpadress som motorn."""
    from pathlib import Path
    compose = (Path(__file__).parent.parent / "docker-compose.yml").read_text(encoding="utf-8")
    for service in ("smartbox", "ewapp", "webdashboard"):
        block = compose.split(f"\n  {service}:\n", 1)[1]
        block = block.split("\n  #", 1)[0]
        assert "PUMP_IP=${PUMP_IP" in block, service
        assert "PUMP_IP_FALLBACK=${PUMP_IP_FALLBACK" in block, service


def test_enkel_compose_skickar_pump_ip_till_containern():
    """Emil 2026-12-28: ewapp visade "värmepumpen saknar adress" trots att
    pumpen styrdes — PUMP_IP fanns i smartbox/webdashboard men inte i
    ewapp-processen. Huvud-composen är redan vaktad ovan; enkel-composen
    (en container för allt) släppte aldrig in PUMP_IP ur .env alls, så
    samma falska kort (och ostyrd pump) väntade där. Båda raderna ska
    finnas med tom default, så installationer utan pump inte bryts."""
    from pathlib import Path
    enkel = (Path(__file__).parent.parent
             / "docker-compose.enkel.yml").read_text(encoding="utf-8")
    assert "PUMP_IP=${PUMP_IP:-}" in enkel
    assert "PUMP_IP_FALLBACK=${PUMP_IP_FALLBACK:-}" in enkel
    compose = (Path(__file__).parent.parent
               / "docker-compose.yml").read_text(encoding="utf-8")
    ewapp = compose.split("\n  ewapp:\n", 1)[1].split("\n  #", 1)[0]
    assert "PUMP_IP=${PUMP_IP:-}" in ewapp
    assert "PUMP_IP_FALLBACK=${PUMP_IP_FALLBACK:-}" in ewapp
