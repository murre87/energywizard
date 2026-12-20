"""Alla märken styrbara i skuggläge (Emil 2026-12-20).

Batch 1 generiska vägar, batch 2 märkesprofiler, batch 3 adapterkontrakt
+ skuggläge först, batch 4 ärlig nivå genererad ur registret.
Ekosystemet återanvänds: integrationer installeras av användaren i HA,
EW kopierar ingen kod — varje märke namnger repo/integration.
"""
import pathlib

import adapter_contract
import brand_control
import discovery
import home_search


def ent(e, n="", u=None, options=None, m=None, st="0"):
    d = {"e": e, "n": n, "u": u, "st": st}
    if options is not None:
        d["options"] = options
    if m:
        d["m"] = m
    return d


# ------------------------------------------------------------- batch 4
def test_every_brand_has_honest_level_and_reuse():
    for brand, role, level, path, desc in brand_control.BRANDS:
        assert level in brand_control.LEVELS, (brand, role)
        assert desc
        repo, lic = brand_control.reuse_for(brand)
        assert repo and lic
    text = brand_control.markeslista_markdown()
    for brand, role, level, path, desc in brand_control.BRANDS:
        assert brand in text


def test_markeslista_doc_is_generated():
    root = pathlib.Path(__file__).resolve().parents[1]
    doc = (root / "docs" / "markeslista.md").read_text(encoding="utf-8")
    assert brand_control.markeslista_markdown() in doc
    assert brand_control.reuse_markdown() in doc
    assert "ingen fake-styrning" in doc


def test_closed_systems_are_read_only_honestly():
    rows = {(b, r): lv for b, r, lv, _p, _d in brand_control.BRANDS}
    for brand in ("SMA", "Felicity", "BYD", "Pylontech", "Pytes", "LG ESS",
                  "RCT Power", "1KOMMA5", "KSTAR"):
        assert rows[(brand, "battery")] == "lases", brand
    for brand in ("GivEnergy", "Zendure", "Sofar", "EcoFlow", "Anker Solix", "E3/DC", "Enphase", "Fenecon", "Kostal", "Tesla Powerwall", "Pixii"):
        assert rows[(brand, "battery")] == "styrbar_skugglage", brand


# ------------------------------------------------------------- batch 3
def test_every_brand_declaration_validates_shadow_first():
    for brand, role, level, _path, _desc in brand_control.BRANDS:
        decl = brand_control.declaration(brand, role)
        assert adapter_contract.validate_declaration(decl) == [], (brand, role)
        if level == "styrbar_skugglage":
            assert decl["shadow_first"] is True, (brand, role)
            assert decl["roles"][0]["writable"], (brand, role)
        if level == "lases":
            assert decl["roles"][0]["writable"] == [], (brand, role)


# ------------------------------------------------------------- batch 1+2
def test_givenergy_mode_select_maps():
    ents = [ent("select.givtcp_123_mode", "Mode", options=["Eco", "Timed Charge", "Timed Export"]),
            ent("number.givtcp_123_battery_charge_rate", "Battery Charge Rate", u="W"),
            ent("number.givtcp_123_battery_discharge_rate", "Battery Discharge Rate", u="W")]
    preset = brand_control.generic_battery_preset(ents, "GivEnergy")
    assert preset["modes"] == {"auto": "Eco", "charge": "Timed Charge",
                               "discharge": "Timed Export"}
    assert preset["shadow_first"] is True
    assert preset["entities"]["charge_power"].endswith("charge_rate")


def test_zendure_ecoflow_anker_sofar_modes():
    cases = [
        (["standby", "smart_matching", "quick charge", "quick discharge"],
         {"auto": "smart_matching", "charge": "quick charge"}),
        (["Automatic", "Hold", "Charge", "Discharge"],
         {"auto": "Automatic", "hold": "Hold", "charge": "Charge"}),
        (["Self Use", "Passive Mode", "Time of Use"],
         {"auto": "Self Use"}),
    ]
    for options, want in cases:
        ents = [ent("select.x_operation_mode", "Operation Mode", options=options)]
        preset = brand_control.generic_battery_preset(ents, "X")
        assert preset is not None, options
        for k, v in want.items():
            assert preset["modes"][k] == v


def test_battery_without_auto_path_is_not_proposed():
    ents = [ent("select.x_mode", "Mode", options=["Charge", "Discharge"])]
    assert brand_control.generic_battery_preset(ents) is None
    ents = [ent("select.x_mode", "Mode", options=["Auto", "Turbo"])]
    assert brand_control.generic_battery_preset(ents) is None


def test_force_switches_map_with_auto_release():
    ents = [ent("switch.x_force_charge", "Force Charge"),
            ent("switch.x_force_discharge", "Force Discharge")]
    preset = brand_control.generic_battery_preset(ents, "X")
    assert preset["modes"]["auto"][0]["service"] == "switch.turn_off"
    assert preset["modes"]["charge"][1]["service"] == "switch.turn_on"


def test_generic_charger_never_picks_eco_or_rfid():
    ents = [ent("sensor.alfen_status", "Status", st="charging"),
            ent("switch.alfen_eco_mode", "Eco Mode"),
            ent("switch.alfen_rfid", "RFID"),
            ent("switch.alfen_charging", "Charging"),
            ent("number.alfen_current_limit", "Current Limit", u="A"),
            ent("sensor.alfen_power", "Charging Power", u="W")]
    preset = brand_control.generic_charger_preset(ents, "Alfen")
    assert preset["entities"]["switch"] == "switch.alfen_charging"
    assert preset["entities"]["current_limit"] == "number.alfen_current_limit"
    assert preset["shadow_first"] is True


def test_generic_charger_mode_select():
    ents = [ent("sensor.keba_status", "Status", st="charging"),
            ent("select.keba_mode", "Mode", options=["On", "Off", "Schedule"])]
    preset = brand_control.generic_charger_preset(ents, "KEBA")
    assert preset["entities"]["mode_on"] == "On"
    assert preset["entities"]["mode_off"] == "Off"


def test_sg_ready_preset_and_driver_mapping():
    ents = [ent("select.pump_sg_ready", "SG Ready",
                options=["Block", "Normal", "Extra", "Max"])]
    preset = brand_control.sg_ready_preset(ents)
    assert preset["modes"] == {"block": "Block", "normal": "Normal",
                               "extra": "Extra", "max": "Max"}
    import sg_ready
    drv = sg_ready.SgReadyHeatPumpDriver(entities=preset["entities"],
                                         modes=preset["modes"], cfg={})
    import os
    os.environ["SHADOW_MODE"] = "true"
    try:
        assert drv.set_room_temp(18.0) is True and drv._mode == "block"
        assert drv.set_room_temp(20.5) is True and drv._mode == "normal"
        assert drv.set_room_temp(23.0) is True and drv._mode == "max"
    finally:
        os.environ.pop("SHADOW_MODE", None)


def test_heatpump_presets_named_brands():
    for brand, preset in (("IVT", "ivt_ha"), ("Bosch", "bosch_ha"),
                          ("Vaillant", "vaillant_ha"), ("Viessmann", "viessmann_ha"),
                          ("Stiebel Eltron", "stiebel_ha"), ("Toshiba", "toshiba_ha"),
                          ("Hitachi", "hitachi_ha"), ("Fujitsu", "fujitsu_ha"),
                          ("Mitsubishi Heavy", "mitsubishi_heavy_ha"),
                          ("Aira", "aira_ha")):
        got = discovery._heatpump_preset_for({"e": "climate.pump", "n": brand, "m": brand, "dn": brand, "mo": None})
        assert got and got["preset"] == preset, brand


def test_home_search_profiles_prioritized_brands():
    ids = {p["id"] for p in home_search.PROFILES}
    for pid in ("givenergy", "zendure", "ecoflow_powerocean", "anker_solix",
                "sofar", "sma_battery", "byd_battery", "pylontech", "ivt",
                "bosch_hp", "vaillant", "viessmann", "sg_ready",
                "ocpp_charger_brand", "zappi", "tesla_wall_connector",
                "generic_spa"):
        assert pid in ids, pid


def test_spa_generic_driver_registered():
    import house_config
    assert house_config.SPA_DRIVER_REGISTRY["generic"].__name__ == "GenericSpaDriver"
    assert house_config.HEAT_PUMP_DRIVER_REGISTRY["sg_ready"].__name__ == "SgReadyHeatPumpDriver"


def test_discovery_spa_generic_and_car_charge_limit():
    def e(eid, name, maker, dn, unit=None, state="heat"):
        return {"e": eid, "n": name, "a": None, "d": dn, "dn": dn, "m": maker,
                "mo": None, "dc": None, "u": unit, "st": state}
    entities = [
        e("climate.jacuzzi", "Jacuzzi", "Jacuzzi", "Jacuzzi J-475"),
        e("sensor.kia_soc", "Kia Battery Level", "Kia", "Kia EV6", unit="%", state="60"),
        e("number.kia_charge_limit", "Kia Charge Limit", "Kia", "Kia EV6", unit="%", state="80"),
        e("climate.kia", "Kia Climate", "Kia", "Kia EV6", state="off"),
    ]
    out = discovery.discover_house(entities)
    spa = out.get("spa") or {}
    assert spa.get("driver") == "generic" and spa.get("unverified") is True


def test_datadriven_profiles_complete():
    for prof in brand_control.profiles():
        assert prof["integration"] and prof["entity_patterns"]
        assert prof["restore"] and prof["pitfalls"]
        assert prof["verification"].startswith("provskrivning")
        if prof["level"] == "styrbar_skugglage":
            assert prof["shadow_first"] and prof["commands"]
            assert prof["test_house_needed"] is True
        if prof["level"] in ("lases", "saknas"):
            assert prof["commands"] == ()


def test_install_card_docker_honest_no_auto_install():
    card = brand_control.install_card("GivEnergy", "battery")
    assert card["link"].startswith("https://github.com/")
    assert card["auto_install"] is False
    assert any("HA-admin" in s for s in card["steps"])
    assert any("token" in s and "lokalt" in s for s in card["steps"])
    assert any("Sök i mitt hem igen" in s for s in card["steps"])
    assert card["enable_entities"]
    ocpp = brand_control.install_card("Alfen", "charger", has_ha=False)
    assert "OCPP 1.6J" in ocpp["steps"][0]
    closed = brand_control.install_card("Tesla Wall Connector", "charger", has_ha=False)
    assert "ingen styrväg" in closed["steps"][0]



def test_standards_no_ocpp_for_battery_heatpump():
    assert "OCPP gäller inte batterier" in brand_control.STANDARDS["battery"]
    assert "SG Ready" in brand_control.STANDARDS["heatpump"]
    assert "EEBus" in brand_control.STANDARDS["heatpump"]
    assert "OCPP 1.6J" in brand_control.STANDARDS["charger"]
