"""Planner-lärdom 1+5 (Emil 2026-12-23).

1. Givar/SOC-sanity: Antons innegivare Matkällare + Tvättstuga och Kia
   PHEV:s målladdningsentitet som SOC (alltid 100 %) flaggas och
   används inte förrän ägaren bekräftat eller bytt med ett tryck.
   Emils givare/bil flaggas inte.
5. Motsägelser blir fråga med ett tryck att rätta, aldrig tyst ändring.
   Emil har ingen effektavgift — den förblir av; hans två motsägelser
   (effektvakt av + höglastfönster på, spa inga-bad + badtider) fångas.
"""
import copy

import auto_found
import discovery
import ew_settings
import homeassistant as ha
import planner_sanity as sanity
import verification

ANTON_CFG = {"evs": [{
    "id": "kia_optima", "name": "Kia Optima SW PHEV", "driver": "generic_ev",
    "battery_kwh": 11.26,
    "entities": {"soc": "sensor.kia_optima_malladdning",
                 "plugged_in": "binary_sensor.carport_kontakt"},
    "charger": {"id": "easee1", "driver": "easee"},
}]}
ANTON_SETTINGS = {"sensors": {"indoor": [
    {"key": "in_1", "entity": "sensor.matkallare_temperatur",
     "label": "Matkällare"},
    {"key": "in_2", "entity": "sensor.tvattstuga_temperatur",
     "label": "Tvättstuga"},
]}}

EMIL_CFG = {"evs": [{
    "id": "tesla", "name": "Tesla", "driver": "tesla", "battery_kwh": 75,
    "entities": {"soc": "sensor.tesla_battery_level"},
    "charger": {"id": "easee2", "driver": "easee"},
}]}
EMIL_SETTINGS = {
    "sensors": {"indoor": [
        {"key": "in_1", "entity": "sensor.vardagsrum_temperatur",
         "label": "Vardagsrum"},
        {"key": "in_2", "entity": "sensor.hall_temperatur", "label": "Hall"},
    ]},
    # Emils två motsägelser + ingen effektavgift (förblir rätt).
    "power_high_enabled": True, "power_high_hours": "7-20",
    "spa_bath_mode": "nobath",
    "spa_bath_windows": [{"on": True, "from": "17:00", "to": "21:00"}]
                        + [{"on": False}] * 6,
    "capacity_tariff": {"enabled": False},
}
EMIL_DB = {"peak_shaving_enabled": False,
           "power_limit_kw_hog": 0, "power_limit_kw_bas": 0}


def _codes(questions):
    return [q["code"] for q in questions]


def test_anton_flaggas_givare_och_malladdning():
    questions = sanity.questions(ANTON_CFG, ANTON_SETTINGS)
    assert _codes(questions) == ["indoor_cold_room", "car_soc_target"]
    assert all(not q["confirmed"] for q in questions)
    assert "Matkällare" in questions[0]["title"]
    assert "Tvättstuga" in questions[0]["title"]
    assert questions[0]["fix_actions"][0]["id"] == "replace_indoor_from_scan"
    assert questions[1]["fix_actions"][0]["id"] == \
        "replace_car_soc_from_scan"


def test_emil_flaggas_inte_for_givare_eller_soc():
    questions = sanity.questions(EMIL_CFG, EMIL_SETTINGS, db_settings=EMIL_DB)
    assert "indoor_cold_room" not in _codes(questions)
    assert "car_soc_target" not in _codes(questions)
    assert "car_soc_always_full" not in _codes(questions)
    # Ingen effektavgift och inget tak: ingen fråga om det.
    assert "capacity_off_cap_on" not in _codes(questions)


def test_emils_tva_motsagelser_blir_fraga_inte_tyst_andring():
    settings = copy.deepcopy(EMIL_SETTINGS)
    questions = sanity.questions(EMIL_CFG, settings, db_settings=EMIL_DB)
    assert _codes(questions) == ["peak_off_high_on", "spa_nobath_windows"]
    # Frågan ändrar ingenting i sig.
    assert settings == EMIL_SETTINGS
    peak, spa = questions
    assert [a["id"] for a in peak["fix_actions"]] == ["peak_on", "high_off"]
    assert [a["id"] for a in spa["fix_actions"]] == \
        ["spa_bath_mode", "spa_clear_windows"]


def test_effektavgift_av_med_tak_fragar_utan_att_sla_pa_avgift():
    settings = {"capacity_tariff": {"enabled": False, "target_kw": 10}}
    questions = sanity.questions({}, settings, db_settings={})
    assert _codes(questions) == ["capacity_off_cap_on"]
    # Rättningen tar bort taket; inget alternativ slår på avgiften.
    assert [a["id"] for a in questions[0]["fix_actions"]] == ["cap_off"]
    # Tak via höglastgränsen i motorns rad fångas också, standardtaket
    # (power_limit_kw) gör det inte.
    questions = sanity.questions(
        {}, {"capacity_tariff": {"enabled": False}},
        db_settings={"power_limit_kw": 10, "power_limit_kw_hog": 8})
    assert _codes(questions) == ["capacity_off_cap_on"]
    assert sanity.questions(
        {}, {"capacity_tariff": {"enabled": False}},
        db_settings={"power_limit_kw": 10}) == []
    # Påslagen effektavgift med tak är ingen motsägelse.
    assert sanity.questions(
        {}, {"capacity_tariff": {"enabled": True, "target_kw": 10}},
        db_settings={"power_limit_kw_hog": 8}) == []


def test_bekraftelse_tystar_fragan_men_ny_givare_fragar_igen():
    questions = sanity.questions(ANTON_CFG, ANTON_SETTINGS)
    settings = {**ANTON_SETTINGS,
                sanity.CONFIRMED_KEY: [q["fingerprint"] for q in questions]}
    again = sanity.questions(ANTON_CFG, settings)
    assert all(q["confirmed"] for q in again)
    changed = copy.deepcopy(ANTON_SETTINGS)
    changed["sensors"]["indoor"][0]["entity"] = "sensor.kallare_ny"
    changed[sanity.CONFIRMED_KEY] = settings[sanity.CONFIRMED_KEY]
    indoor = sanity.questions(ANTON_CFG, changed)[0]
    assert not indoor["confirmed"]


def test_anton_givare_raknas_inte_in_forran_bekraftad(monkeypatch, tmp_path):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "s.json"))
    ew_settings._cache.update(mtime=None, data={})
    ew_settings.update(sensors=ANTON_SETTINGS["sensors"])
    assert ha.indoor_sensors() == []
    questions = sanity.questions(ANTON_CFG, ew_settings.load())
    ew_settings.update(**{sanity.CONFIRMED_KEY:
                          [questions[0]["fingerprint"]]})
    assert [s["label"] for s in ha.indoor_sensors()] == \
        ["Matkällare", "Tvättstuga"]


def test_emil_givare_raknas_in_som_forut(monkeypatch, tmp_path):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "s.json"))
    ew_settings._cache.update(mtime=None, data={})
    ew_settings.update(sensors=EMIL_SETTINGS["sensors"])
    assert [s["label"] for s in ha.indoor_sensors()] == \
        ["Vardagsrum", "Hall"]


def test_skanningen_valjer_aldrig_malladdning_som_laddniva():
    ents = [
        {"e": "sensor.kia_target_charge_level", "n": "Target charge level",
         "d": "kia", "dc": "battery", "u": "%", "st": "100"},
        {"e": "sensor.kia_ev_battery_level", "n": "EV battery level",
         "d": "kia", "dc": "battery", "u": "%", "st": "64"},
        {"e": "sensor.kia_malladdning", "n": "Målladdning",
         "d": "kia", "dc": "battery", "u": "%", "st": "100"},
    ]
    assert discovery._car_soc_sensor(ents)["e"] == \
        "sensor.kia_ev_battery_level"
    options = discovery.soc_options(ents, "sensor.kia_malladdning")
    candidate = sanity.soc_candidate(options,
                                     current="sensor.kia_malladdning")
    assert candidate["entity"] == "sensor.kia_ev_battery_level"
    assert candidate["state"] == 64


def test_malladdning_lases_som_okand_laddniva_forran_bekraftad():
    soc, suspect = sanity.sane_soc(
        "kia_optima", "sensor.kia_optima_malladdning", 100.0, settings={})
    assert soc is None and suspect
    questions = sanity.questions(ANTON_CFG, {})
    settings = {sanity.CONFIRMED_KEY: [questions[0]["fingerprint"]]}
    soc, suspect = sanity.sane_soc(
        "kia_optima", "sensor.kia_optima_malladdning", 100.0,
        settings=settings)
    assert soc == 100.0 and not suspect
    # Riktig entitet rörs aldrig.
    assert sanity.sane_soc("tesla", "sensor.tesla_battery_level", 64.0,
                           settings={}) == (64.0, False)


def test_alltid_100_flaggas_forst_efter_en_vecka():
    assert not sanity.always_full(
        {"samples": 500, "days": 2, "min": 100})
    assert not sanity.always_full(
        {"samples": 500, "days": 14, "min": 82})
    assert sanity.always_full({"samples": 500, "days": 14, "min": 100})
    facts = {"car_soc_history": {
        "tesla": {"samples": 500, "days": 14, "min": 100}}}
    questions = sanity.questions(EMIL_CFG, {}, facts=facts)
    assert _codes(questions) == ["car_soc_always_full"]
    # Bevakningen i drivrutinen: en helg full räcker inte, en vecka gör.
    watch, suspect = sanity.soc_watch_step(
        None, "sensor.tesla_battery_level", 100.0, 0)
    for day in range(1, 8):
        watch, suspect = sanity.soc_watch_step(
            watch, "sensor.tesla_battery_level", 100.0, day * 86400)
        for _ in range(3):
            watch, suspect = sanity.soc_watch_step(
                watch, "sensor.tesla_battery_level", 100.0, day * 86400)
    assert suspect
    watch, suspect = sanity.soc_watch_step(
        watch, "sensor.tesla_battery_level", 63.0, 8 * 86400)
    assert watch is None and not suspect


def test_auto_hitta_foreslar_byte_inte_ny_bil():
    found = {"cars": [{
        "device_name": "Kia Optima", "maker": "Kia", "model": "Optima PHEV",
        "soc_entity": "sensor.kia_ev_battery_level", "soc_state": "64",
        "plugged_in_entity": "binary_sensor.kia_plugged",
        "climate_entity": None, "driver": "generic_ev",
        "battery_kwh_suggestion": 11.26,
    }]}
    cfg = copy.deepcopy(ANTON_CFG)
    proposals = auto_found.proposals(cfg, copy.deepcopy(found))
    assert len(proposals) == 1
    assert proposals[0]["kind"] == "replace_soc"
    assert proposals[0]["target_id"] == "kia_optima"
    car = auto_found.apply(cfg, proposals[0])
    assert car["entities"]["soc"] == "sensor.kia_ev_battery_level"
    # Bara laddnivån byttes: kontakt och laddbox behålls.
    assert car["entities"]["plugged_in"] == "binary_sensor.carport_kontakt"
    assert car["charger"]["id"] == "easee1"
    assert auto_found.proposals(cfg, copy.deepcopy(found)) == []


def test_indoor_candidate_bara_vistelserum():
    entities = [
        {"e": "sensor.matkallare", "n": "Matkällare", "dc": "temperature",
         "u": "°C", "st": "12"},
        {"e": "sensor.sovrum", "n": "Sovrum", "dc": "temperature",
         "u": "°C", "st": "20.5"},
        {"e": "sensor.vardagsrum", "n": "Vardagsrum", "dc": "temperature",
         "u": "°C", "st": "21.5"},
        {"e": "sensor.hall_fukt", "n": "Hall fukt", "dc": "humidity",
         "u": "%", "st": "40"},
    ]
    candidate = sanity.indoor_candidate(entities)
    assert candidate["entity"] == "sensor.vardagsrum"
    assert candidate["value"] == 21.5
    assert sanity.indoor_candidate(entities[:1]) is None


def test_verifieringen_visar_fragorna_och_bakgrunden_vantar():
    cfg = {**ANTON_CFG, "_fuse_in_file": True,
           "fuse": {"main_fuse_a": 20},
           "power_meter": {"driver": "tibber_pulse"}}
    items = verification.build_items(
        cfg, {**ANTON_SETTINGS, **{k: EMIL_SETTINGS[k] for k in
                                   ("power_high_enabled", "spa_bath_mode",
                                    "spa_bath_windows")}},
        indoor_labels=[], db_settings=EMIL_DB)
    sanity_items = [i for i in items if i.get("sanity_code")]
    assert [i["sanity_code"] for i in sanity_items] == [
        "indoor_cold_room", "car_soc_target",
        "peak_off_high_on", "spa_nobath_windows"]
    assert all(i["warn"] and i["fix_actions"] for i in sanity_items)
    background = verification.background_status(items)
    assert background["state"] == "attention"
    assert {r["id"] for r in background["attention"]} >= \
        {i["id"] for i in sanity_items}
    # Bekräftade frågor varnar inte och kvittots fingeravtryck står
    # stilla över själva svaret.
    settings = {**ANTON_SETTINGS,
                sanity.CONFIRMED_KEY: [i["sanity_fingerprint"]
                                       for i in sanity_items]}
    confirmed_items = verification.build_items(
        cfg, settings, indoor_labels=[], db_settings=EMIL_DB)
    # Motsägelserna försvinner ur settings ovan, så jämför bara
    # givare/SOC-korten: samma id + bekräftad text + identitet.
    before = {i["id"]: i for i in sanity_items}
    after = {i["id"]: i for i in confirmed_items if i.get("sanity_code")}
    for item_id in ("sanity_indoor_cold_room",
                    "sanity_car_soc_target_kia_optima"):
        assert not after[item_id]["warn"]
        assert after[item_id]["confirmed_as"] == \
            before[item_id]["confirmed_as"]
        assert after[item_id]["identity"] == before[item_id]["identity"]


def test_ett_tryck_vagen_ar_kopplad_och_agarkontrollerad():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    app = (root / "webdashboard/app.py").read_text(encoding="utf-8")
    endpoint = app.split("/api/verification/sanity", 1)[1] \
        .split("/api/verification/draft", 1)[0]
    assert 'role != "owner"' in endpoint
    # Frågan räknas om på servern; klientens värden litas aldrig på.
    assert "_verification_state()" in endpoint
    assert "sanity_fingerprint" in endpoint
    js = (root / "webdashboard/static/verification.js").read_text(
        encoding="utf-8")
    assert "fix_actions" in js and "api/verification/sanity" in js
    assert 'action: "confirm"' in js


def test_rent_hus_far_inga_sanity_kort():
    cfg = {**EMIL_CFG, "_fuse_in_file": True, "fuse": {"main_fuse_a": 25},
           "power_meter": {"driver": "tibber_pulse"}}
    settings = {"sensors": EMIL_SETTINGS["sensors"],
                "capacity_tariff": {"enabled": False}}
    items = verification.build_items(
        cfg, settings, indoor_labels=["Vardagsrum", "Hall"],
        db_settings={"peak_shaving_enabled": True,
                     "power_limit_kw_hog": 0, "power_limit_kw_bas": 0})
    assert not [i for i in items if i.get("sanity_code")]
