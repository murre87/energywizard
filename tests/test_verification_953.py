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
    assert len(items) >= 14  # main har fått fler kort sedan #996 skrevs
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
    assert "Temperaturen är 6 °C just nu" in items["utetemp"]["desc"]
    assert "Utegivaren visar 5 °C" in items["utetemp"]["desc"]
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

def _husdata_cfg():
    # Adress finns: de här testerna gäller registerkartan/gatewayen.
    # Pump utan adress är ett eget tillstånd (test_pumpadress_husdata.py).
    return {**FULL, "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                                  "connection": {"modbus_host": "192.168.1.50"},
                                  "entities": {"water_temp": "sensor.vv", "outdoor_temp": "sensor.ute"}}}


def _diplomat_snapshot():
    import pump
    from pathlib import Path
    page = v.husdata_page(
        (Path(__file__).parent / "fixtures" / "husdata_h66_home_thermia_diplomat.html").read_text(encoding="utf-8"))
    return v.snapshot_for_verification(page)


def test_husdata_visar_karta_och_varden_fore_skarp_styrning():
    """#977: vald karta och gatewayens värden syns på värmepumpsraden. Temperaturerna
    ligger i texten, inte i kvittots fingeravtryck."""
    snap = _diplomat_snapshot()
    items = v.build_items(_husdata_cfg(), {}, indoor_labels=["Hall"], facts={"husdata": snap})
    row = {i["id"]: i for i in items}["varmepump"]
    assert "Vald karta: Thermia Diplomat, firmware 360301, Diplomat Optimum G3." in row["desc"]
    assert "Framledning 43,0 °C" in row["desc"] and "Ute -1,0 °C" in row["desc"] and "Värmebör 36,0 °C" in row["desc"]
    assert row["warn"] is False and row["blocking"] is False
    assert len(items) >= 14  # main har fått fler kort sedan #996 skrevs
    warmer = {**snap, "readings": [
        {**r, "value": "41,0 °C"} if r["label"] == "Framledning" else r for r in snap["readings"]]}
    again = v.build_items(_husdata_cfg(), {}, indoor_labels=["Hall"], facts={"husdata": warmer})
    assert v.fingerprint(items) == v.fingerprint(again)
    assert "41,0 °C" in {i["id"]: i for i in again}["varmepump"]["desc"]


def test_husdata_utan_lista_varnar_och_gissar_inte():
    items = {i["id"]: i for i in v.build_items(_husdata_cfg(), {}, indoor_labels=["Hall"])}
    row = items["varmepump"]
    assert row["warn"] and "kunde inte läsas" in row["desc"]
    assert "Framledning" not in row["desc"] and row["blocking"] is False
    bad = {"trusted": False, "controller": "Rego 600", "firmware": "1", "variant": "",
           "readings": [{"label": "Framledning", "value": "10,0 °C"}], "problems": ["outdoor saknas"]}
    blocked = {i["id"]: i for i in v.build_items(
        _husdata_cfg(), {}, indoor_labels=["Hall"], facts={"husdata": bad})}["varmepump"]
    assert blocked["warn"] and "kunde inte väljas" in blocked["desc"]
    assert "Framledning" not in blocked["desc"] and blocked["blocking"] is False


def test_shelly_varmepump_ar_oforandrad():
    row = {i["id"]: i for i in v.build_items(FULL, {}, indoor_labels=[])}["varmepump"]
    assert "Shellyn" in row["desc"] and "Vald karta" not in row["desc"] and row["warn"] is False


def test_husdata_snapshot_anvander_miljon_fore_config(monkeypatch):
    import pump
    from pathlib import Path
    page = v.husdata_page(
        (Path(__file__).parent / "fixtures" / "husdata_h66_home_thermia_diplomat.html").read_text(encoding="utf-8"))
    seen = []
    monkeypatch.setattr(pump, "fetch_home_page", lambda ip, timeout=3.0: seen.append((ip, timeout)) or (
        None if ip == "10.9.9.9" else page))
    monkeypatch.delenv("PUMP_IP", raising=False)
    monkeypatch.delenv("PUMP_IP_FALLBACK", raising=False)
    cfg = {"heat_pump": {"enabled": True, "driver": "thermia_husdata",
                         "connection": {"modbus_host": "10.1.2.3"}}}
    snap = v.husdata_snapshot(cfg)
    assert seen == [("10.1.2.3", 2.0)] and snap["variant"] == "Diplomat Optimum G3"
    monkeypatch.setenv("PUMP_IP", "10.9.9.9")
    seen.clear()
    assert v.husdata_snapshot(cfg) is None and seen == [("10.9.9.9", 2.0)]
    monkeypatch.setenv("PUMP_IP_FALLBACK", "10.1.2.3")
    seen.clear()
    snap = v.husdata_snapshot(cfg)
    assert seen == [("10.9.9.9", 2.0), ("10.1.2.3", 2.0)] and snap["variant"] == "Diplomat Optimum G3"
    monkeypatch.delenv("PUMP_IP", raising=False)
    monkeypatch.delenv("PUMP_IP_FALLBACK", raising=False)
    assert v._husdata_hosts({"heat_pump": {"driver": "thermia_husdata",
                                           "connection": {"modbus_host": "192.168.1.XXX"}}}) == []
    assert v.husdata_snapshot({"heat_pump": {"driver": "shelly"}}) is None


def test_kvitto_galler_nar_ny_ickeblockerande_post_tillkommer():
    """Emil 2026-12-18: husdata_karta tillkom efter kvittot hos Emil+Anton,
    alla gamla poster oförändrade, ändå "Verifiera igen". Ny
    icke-blockerande post ogiltigförklarar inte; ny blockerande gör det;
    levande hälsodata/blocking på sparad post gör det inte."""
    items = v.build_items(FULL, {}, indoor_labels=["Hall"])
    r = v.receipt(items, "owner", 123)
    extra = items + [v._item("ny_post", "Styr", "Ny sak", "desc",
                             confirmed="Ny sak — bekräftad")]
    assert v.receipt_valid(r, extra)
    blocking = items + [v._item("ny_block", "Styr", "Blockerande", "desc",
                                confirmed="Blockerande", blocking=True)]
    assert not v.receipt_valid(r, blocking)
    sick = [dict(i, blocking=True, title=i["title"] + " (svarar inte)")
            if i["id"] == "lastmatare" else i for i in items]
    assert v.receipt_valid(r, sick)
    assert v.fingerprint(items) == v.fingerprint(sick)
    # Äldre kvitto utan answers: fingeravtryck på id+confirmed_as.
    assert v.receipt_valid({"fingerprint": v.fingerprint(items)}, items)


def test_husdata_kort_visar_vardena_i_kortet():
    """Bekräftelsekortet ska visa värdena det ber användaren bekräfta."""
    snap = {"trusted": True, "controller": "Thermia Diplomat", "firmware": "360801",
            "variant": "förskjuten karta efter gatewayens namn (31 register på andra index)",
            "readings": [{"label": "Framledning", "value": "44,0 °C"},
                         {"label": "Ute", "value": "3,0 °C"},
                         {"label": "Inne", "value": "20,0 °C"},
                         {"label": "Varmvatten", "value": "42,0 °C"}],
            "problems": []}
    items = v.build_items(_husdata_cfg(), {}, indoor_labels=["Hall"],
                          facts={"husdata": snap})
    card = {i["id"]: i for i in items}["husdata_karta"]
    assert "Framledning 44,0 °C" in card["desc"]
    assert "Varmvatten 42,0 °C" in card["desc"]
    assert not card["blocking"]
