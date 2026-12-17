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


def test_korten_visar_konkret_varde_att_bedoma():
    """Emil 2026-12-16: \"Hur vet jag att det stämmer med ort här?\" - korten ska visa
    ort/koordinater + prognostemp och givarnamn + värde. Värdena ligger i texten,
    inte i kvittots fingeravtryck (temperaturen ändras ju hela tiden)."""
    facts = {"place": "Home Assistants hemzon 57.68, 14.13", "forecast_temp": 6.0,
             "outdoor_value": 5.0, "indoor_values": {"Matkällare": 19.0, "Tvättstuga": 21.0}}
    items = {i["id"]: i for i in v.build_items(
        FULL, {}, indoor_labels=["Matkällare", "Tvättstuga"], facts=facts)}
    assert "57.68, 14.13" in items["utetemp"]["desc"]
    assert "säger 6 °C" in items["utetemp"]["desc"]
    assert "utegivaren visar 5 °C" in items["utetemp"]["desc"]
    assert "Matkällare 19 °C" in items["innetemp"]["desc"]
    assert "Tvättstuga 21 °C" in items["innetemp"]["desc"]
    warmer = {i["id"]: i for i in v.build_items(
        FULL, {}, indoor_labels=["Matkällare", "Tvättstuga"],
        facts={**facts, "forecast_temp": 9.0})}
    assert v.fingerprint(list(items.values())) == v.fingerprint(list(warmer.values()))


def test_delbekraftelser_kommas_ihag():
    """Emil 2026-12-16: valen på verifieringskorten ska överleva att man går ut
    och in igen. Per kort sedan nattloop 2026-12-17: ett ändrat kort
    nollställer bara sig självt, inte alla."""
    items = v.build_items(FULL, {}, indoor_labels=["Hall"])
    draft = v.make_draft(items, ["spabad", "sakring", "okand-post"], "owner", 123)
    assert v.draft_answers(draft, items) == ["spabad", "sakring"]
    changed = v.build_items({**FULL, "fuse": {"main_fuse_a": 25}}, {}, indoor_labels=["Hall"])
    assert v.draft_answers(draft, changed) == ["spabad"]   # sakring ändrad, spabad kvar
    # #980: bara det ändrade kortet (säkringen) nollställs, övriga kommas ihåg.
    assert v.draft_answers(draft, changed) == ["spabad"]
    assert v.draft_answers(None, items) == []


def test_skanning_skriver_aldrig_over_konfigurerad_bil():
    """#983: generisk 60 kWh-skanning över kia_optima 11,26 på odlan."""
    import house_config
    existing = {"evs": [{"id": "kia_optima", "driver": "generic_ev", "battery_kwh": 11.26,
                         "name": "Kia Optima SW PHEV 2019", "max_charge_kw": 3.3,
                         "entities": {"plugged_in": "binary_sensor.carport_kontakt"},
                         "charger": {"id": "EHZZS4RF", "driver": "easee"}}]}
    generated = {"evs": [{"id": "generic_ev", "driver": "generic_ev", "battery_kwh": 60,
                          "entities": {"soc": "sensor.optima_sw_phev_laddningsniva_soc",
                                       "plugged_in": "binary_sensor.optima_sw_phev_kontakt"}}]}
    car = house_config.merge_setup_config(existing, generated)["evs"][0]
    assert car["id"] == "kia_optima" and car["battery_kwh"] == 11.26
    assert car["entities"] == {"plugged_in": "binary_sensor.carport_kontakt"}
    assert car["charger"]["id"] == "EHZZS4RF" and car["max_charge_kw"] == 3.3


def test_tomt_batteriskal_ingen_styrning():
    """#984: enabled:true utan innehåll = inget batteri, inga inställningar."""
    import house_config
    assert house_config.battery_settings({"battery": {"enabled": True}})["control"] == "av"
    assert house_config.battery_settings(
        {"battery": {"enabled": True, "driver": "generic", "capacity_kwh": 10}})["control"] != "av"


def test_lamp_registrering_via_planner_token(monkeypatch):
    """Anton registrerad via planner-aktivering ska se lampmenyn direkt."""
    import ew_settings, portal_signup
    monkeypatch.setattr(ew_settings, "get",
                        lambda k, d=None: "tok" if k == "planner_token" else d)
    assert portal_signup.entitled() is True
    assert portal_signup.state()["registered"] is True


def test_balboa_current_temp_nyckel_lases():
    """Odlan 2026-12-16: config current_temp: climate.bp6013g1, sidan visade '-'
    eftersom drivrutinen bara läste entities.climate."""
    from drivers import spa_balboa
    from drivers.host import homeassistant
    orig_attr, orig_raw = homeassistant._get_numeric_attribute, homeassistant._get_raw_state
    homeassistant._get_numeric_attribute = lambda e, a: {"current_temperature": 10.0, "temperature": 10.0}[a]
    homeassistant._get_raw_state = lambda e: "heat"
    homeassistant.get_attribute = lambda e, a: "off"
    try:
        st = spa_balboa.BalboaSpaDriver({"current_temp": "climate.bp6013g1"}).read_state()
    finally:
        homeassistant._get_numeric_attribute, homeassistant._get_raw_state = orig_attr, orig_raw
    assert st["current_temp"] == 10.0 and st["target_temp"] == 10.0 and st["heater_state"] == "off"


def test_ortnamn_bredvid_koordinaterna(monkeypatch):
    """#989 (Emil 2026-12-17): gränssnittet ska skriva ut orten koordinaterna
    innebär, bredvid koordinaterna. Reservläget får inget ortnamn och
    ortnamnet ingår inte i kvittots fingeravtryck."""
    import homeassistant
    import weather
    monkeypatch.setattr(weather, "refresh_location", lambda: (57.68, 14.13))
    monkeypatch.setattr(weather, "get_current_weather", lambda: (None, None, None, 6.0))
    monkeypatch.setattr(homeassistant, "indoor_sensors", lambda: [])
    monkeypatch.setattr(weather, "LOCATION_SOURCE", "zone.home")
    monkeypatch.setattr(weather, "place_name", lambda lat, lon: "Jönköping")
    facts = v.collect_facts({})
    assert facts["place_name"] == "Jönköping"
    items = {i["id"]: i for i in v.build_items(FULL, {}, indoor_labels=["Hall"], facts=facts)}
    assert "Jönköping (Home Assistants hemzon 57.68, 14.13" in items["utetemp"]["desc"]
    assert "© OpenStreetMap" in items["utetemp"]["desc"]
    monkeypatch.setattr(weather, "place_name", lambda lat, lon: "Bankeryd, Jönköpings kommun")
    other = {i["id"]: i for i in v.build_items(
        FULL, {}, indoor_labels=["Hall"], facts=v.collect_facts({}))}
    assert v.fingerprint(list(items.values())) == v.fingerprint(list(other.values()))
    monkeypatch.setattr(weather, "LOCATION_SOURCE", "reserv")
    monkeypatch.setattr(weather, "place_name",
                        lambda lat, lon: (_ for _ in ()).throw(AssertionError("reservläge")))
    facts = v.collect_facts({})
    assert "place_name" not in facts and "reservläge" in facts["place"]
