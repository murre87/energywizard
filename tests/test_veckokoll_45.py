"""Veckokoll 2026-12-30 punkt 4+5 (huvudchattens numrering).

4. Skarp-grind mot trasig grunddata: skarp styrning utan mätare eller
   med död/frusen innegivare pausas till skugga för berörd styrning
   tills givaren lever igen, med ärlig orsak. Skarp utan första
   kommando ger konkret nästa steg (fix_sensor före systemtest när
   grinden pausar). Lokal säkerhet/grund fortsätter; en levande givare
   bland flera pausar aldrig huset (Emil: 7 givare, en unavailable).
5. Givar-sanity vid val: rökdetektor (Verisure), telefon/dator/
   SmartShunt som bil, Tibber Price Sensor som mätare och
   Forecast.Solar som sol föreslås aldrig som rekommenderat;
   befintliga felval flaggas med byt-knapp; suspect_room får konkret
   åtgärd.
"""
from datetime import datetime, timedelta, timezone

import discovery
import entity_health
import meter_choice
import onboarding_status
import planner_sanity as sanity
import sharp_gate

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
NOW_TS = NOW.timestamp()


def _state(value, age_s=60, unit=None, name=None):
    attrs = {}
    if unit:
        attrs["unit_of_measurement"] = unit
    if name:
        attrs["friendly_name"] = name
    return {"state": str(value), "attributes": attrs,
            "last_changed": (NOW - timedelta(seconds=age_s)).isoformat()}


HEAT_CFG = {
    "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                  "entities": {"indoor_temp": "sensor.pump_inne"}},
    "power_meter": {"driver": "tibber_pulse",
                    "entities": {"power_w": "sensor.pulse_effekt"}},
    "battery": {"enabled": True, "control": "styr"},
    "evs": [{"id": "tesla", "name": "Tesla", "driver": "tesla",
             "entities": {"soc": "sensor.tesla_battery_level"},
             "charger": {"id": "easee1", "driver": "easee"}}],
    "spa": {"enabled": True, "driver": "balboa"},
}
LIVE_STATES = {
    "sensor.pulse_effekt": _state(1200, unit="W"),
    "sensor.vardagsrum": _state(21.5, unit="°C"),
    "sensor.pump_inne": _state(21.0, unit="°C"),
}
INDOOR = [{"entity": "sensor.vardagsrum", "label": "Vardagsrum"}]


def _assess(cfg=None, states=None, indoor=None, dead_since=None,
            now_ts=None, chosen=1):
    return sharp_gate.assess(
        cfg or HEAT_CFG, LIVE_STATES if states is None else states,
        INDOOR if indoor is None else indoor, now=NOW,
        dead_since={} if dead_since is None else dead_since,
        now_ts=NOW_TS if now_ts is None else now_ts,
        indoor_chosen=chosen)


# ------------------------------------------------------------- punkt 4

def test_frisk_grund_pausar_ingenting():
    assert _assess()["paused"] == {}


def test_utan_matare_pausar_all_laststyrning():
    cfg = {**HEAT_CFG, "power_meter": {}}
    out = _assess(cfg=cfg)
    assert out["paused"] == {"heat": "meter_missing",
                             "battery": "meter_missing",
                             "ev": "meter_missing",
                             "spa": "meter_missing"}
    assert "säkringsskyddet är blint" in out["reasons"][0]["text"]
    assert "grundstyrning fortsätter" in out["reasons"][0]["text"]


def test_dod_matare_pausar_forst_efter_nadatid_och_slipper():
    states = {**LIVE_STATES,
              "sensor.pulse_effekt": _state("unavailable", unit="W")}
    dead = {}
    # Glapp (HA-omstart) pausar inte.
    assert _assess(states=states, dead_since=dead)["paused"] == {}
    # Efter nådatiden pausas laststyrningen.
    out = _assess(states=states, dead_since=dead,
                  now_ts=NOW_TS + sharp_gate.DEAD_GRACE_S + 1)
    assert out["paused"]["battery"] == "meter_dead"
    assert out["paused"]["ev"] == "meter_dead"
    # Mätaren lever igen: pausen släpper av sig själv.
    assert _assess(dead_since=dead,
                   now_ts=NOW_TS + sharp_gate.DEAD_GRACE_S + 2)["paused"] == {}
    assert dead == {}


def test_frusen_matare_pausar_direkt():
    states = {**LIVE_STATES, "sensor.pulse_effekt": _state(
        1200, age_s=sharp_gate.METER_FROZEN_S + 60, unit="W")}
    assert _assess(states=states)["paused"]["heat"] == "meter_frozen"


def test_prissensor_som_matare_pausar_med_orsak():
    cfg = {**HEAT_CFG, "power_meter": {
        "driver": "power_w",
        "entities": {"power_w": "sensor.tibber_price_sensor"}}}
    states = {**LIVE_STATES,
              "sensor.tibber_price_sensor": _state(1.42, unit="SEK/kWh")}
    out = _assess(cfg=cfg, states=states)
    assert out["paused"]["battery"] == "meter_wrong"
    assert "prissensor" in out["reasons"][0]["text"]


def test_dod_innegivare_pausar_bara_varmen():
    states = {**LIVE_STATES,
              "sensor.vardagsrum": _state("unavailable", unit="°C")}
    dead = {"indoor": NOW_TS - sharp_gate.DEAD_GRACE_S - 1}
    out = _assess(states=states, dead_since=dead)
    assert out["paused"] == {"heat": "indoor_dead"}
    assert "Övrig styrning påverkas inte" in out["reasons"][0]["text"]


def test_en_levande_givare_bland_flera_pausar_inte():
    # Emil: 7 innegivare, en unavailable — huset styrs som vanligt.
    indoor = [{"entity": f"sensor.rum{i}", "label": f"Rum {i}"}
              for i in range(7)]
    states = dict(LIVE_STATES)
    for i in range(7):
        states[f"sensor.rum{i}"] = _state(
            "unavailable" if i == 0 else 21.0, unit="°C")
    dead = {"indoor": NOW_TS - 86400}
    assert _assess(states=states, indoor=indoor,
                   dead_since=dead, chosen=7)["paused"] == {}


def test_frusen_och_orimlig_innegivare_pausar_varmen():
    frozen = {**LIVE_STATES, "sensor.vardagsrum": _state(
        21.5, age_s=sharp_gate.INDOOR_FROZEN_S + 60, unit="°C")}
    assert _assess(states=frozen)["paused"] == {"heat": "indoor_frozen"}
    wrong = {**LIVE_STATES,
             "sensor.vardagsrum": _state(85, unit="°C")}
    assert _assess(states=wrong)["paused"] == {"heat": "indoor_wrong"}


def test_vald_men_bortraknad_givare_pausar_varmen():
    # Enda valda givaren är en obekräftad rökdetektor: den räknas
    # inte in (indoor_sensors tom) och värmen har inget att styra
    # efter — paus med orsak, inte tyst styrning på ingenting.
    cfg = {**HEAT_CFG, "heat_pump": {"enabled": True,
                                     "driver": "thermia_husdata",
                                     "entities": {}}}
    out = _assess(cfg=cfg, indoor=[], chosen=1)
    assert out["paused"] == {"heat": "indoor_wrong"}


def test_ingen_vald_givare_pausar_inte_kurvvarme():
    cfg = {**HEAT_CFG, "heat_pump": {"enabled": True,
                                     "driver": "thermia_husdata",
                                     "entities": {}}}
    assert _assess(cfg=cfg, indoor=[], chosen=0)["paused"] == {}


def test_samarbete_batteri_och_bil_utan_laddbox_pausas_inte():
    cfg = {**HEAT_CFG, "power_meter": {},
           "battery": {"enabled": True, "control": "samarbete"},
           "evs": [{"id": "tesla", "name": "Tesla", "driver": "tesla",
                    "entities": {"soc": "sensor.tesla_battery_level"}}]}
    paused = _assess(cfg=cfg)["paused"]
    assert "battery" not in paused and "ev" not in paused
    assert paused["heat"] == "meter_missing"


def test_okant_lage_pausar_ingenting():
    # Inga HA-states alls (motorn nyss startad): påstå ingenting.
    assert _assess(states={})["paused"] == {}


def test_grinden_persisterar_och_loggar_overgangar():
    gate = sharp_gate.Gate()
    saved, logs = [], []
    cfg = {**HEAT_CFG, "power_meter": {}}
    gate.refresh(cfg, LIVE_STATES, INDOOR, now=NOW, now_ts=NOW_TS,
                 save=saved.append, log=logs.append, indoor_chosen=1)
    assert gate.paused("heat") == "meter_missing"
    assert saved and saved[-1]["paused"]["heat"] == "meter_missing"
    assert any("Skarp-grind" in line for line in logs)
    gate.refresh(HEAT_CFG, LIVE_STATES, INDOOR, now=NOW,
                 now_ts=NOW_TS + 60, save=saved.append,
                 log=logs.append, indoor_chosen=1)
    assert gate.paused("heat") is None
    assert saved[-1]["paused"] == {}
    assert sharp_gate.telemetry_tags(
        {"paused": {"heat": "meter_dead", "x": "y"}}) == [
        "sharpgate:heat:meter_dead"]
    # Globalt skuggläge nollar även persisterat (telemetri/banderoll
    # får inte ljuga om gammal paus), men skriver bara vid ändring.
    gate.refresh(cfg, LIVE_STATES, INDOOR, now=NOW, now_ts=NOW_TS + 120,
                 save=saved.append, log=logs.append, indoor_chosen=1)
    assert saved[-1]["paused"]
    gate.clear(save=saved.append, now_ts=NOW_TS + 180)
    assert gate.paused("heat") is None and saved[-1]["paused"] == {}
    n = len(saved)
    gate.clear(save=saved.append, now_ts=NOW_TS + 240)
    assert len(saved) == n


def test_nasta_steg_fix_sensor_fore_systemtest():
    settings = {"sharp_verification": {"ts": 1},
                "sharp_gate_state": {
                    "paused": {"heat": "indoor_dead"},
                    "reasons": [{"control": "heat", "code": "indoor_dead",
                                 "text": sharp_gate.TEXTS["indoor_dead"]}]}}
    cfg = {**HEAT_CFG, "heat_pump": {"enabled": True,
                                     "driver": "generic_climate",
                                     "entities": {
                                         "climate": "climate.pump",
                                         "indoor_temp": "sensor.pump_inne"}},
           "_fuse_in_file": True, "fuse": {"main_fuse_a": 25}}
    step = onboarding_status.next_step(
        cfg, settings,
        funnel_steps={"sharp": NOW_TS - 90000}, now=NOW_TS)
    assert step["id"] == "fix_sensor"
    assert step["paused"] == ["heat"]
    assert "Innegivaren svarar inte" in step["text"]


def test_skarp_utan_forsta_kommando_ger_konkret_steg():
    # Redan byggt (verify_sharp/system_test) — låst här så punkt 4:s
    # "konkret nästa steg, inte tystnad" inte regressar.
    cfg = {**HEAT_CFG, "heat_pump": {"enabled": True,
                                     "driver": "generic_climate",
                                     "entities": {
                                         "climate": "climate.pump",
                                         "indoor_temp": "sensor.pump_inne"}},
           "_fuse_in_file": True, "fuse": {"main_fuse_a": 25}}
    unverified = onboarding_status.next_step(
        cfg, {}, funnel_steps={}, now=NOW_TS)
    assert unverified["id"] == "verify_sharp"
    verified = onboarding_status.next_step(
        cfg, {"sharp_verification": {"ts": 1}},
        funnel_steps={"sharp": NOW_TS - 90000}, now=NOW_TS)
    assert verified["id"] == "system_test"


# ------------------------------------------------------------- punkt 5

def _codes(questions):
    return [q["code"] for q in questions]


def test_rokdetektor_flaggas_med_bytknapp_och_raknas_inte_in():
    settings = {"sensors": {"indoor": [
        {"key": "in_1", "entity": "sensor.verisure_rokdetektor_vardagsrum",
         "label": "Rökdetektor vardagsrum"}]}}
    questions = sanity.questions({}, settings)
    assert _codes(questions) == ["indoor_smoke_detector"]
    q = questions[0]
    assert q["fix_actions"][0]["id"] == "replace_indoor_from_scan"
    assert "räknas inte in" in q["desc"]
    assert not sanity.indoor_smoke_confirmed(
        settings, settings["sensors"]["indoor"])
    # Bekräftad givare räknas in och frågan tystnar för just den.
    confirmed = {**settings, sanity.CONFIRMED_KEY: [q["fingerprint"]]}
    assert sanity.indoor_smoke_confirmed(
        confirmed, settings["sensors"]["indoor"])
    assert sanity.questions({}, confirmed)[0]["confirmed"] is True


def test_suspect_room_far_konkret_atgard_men_raknas_in():
    settings = {"sensors": {"indoor": [
        {"key": "in_1", "entity": "sensor.garage_temperatur",
         "label": "Garage"}]}}
    questions = sanity.questions({}, settings)
    assert _codes(questions) == ["indoor_suspect_room"]
    q = questions[0]
    assert q["fix_actions"][0]["id"] == "replace_indoor_from_scan"
    assert q["yes_label"] == "Ja, rummet är uppvärmt"
    assert "räknas in" in q["desc"]


def test_telefon_dator_smartshunt_som_bil_flaggas():
    cfg = {"evs": [
        {"id": "nokia", "name": "Nokia G42", "driver": "generic_ev",
         "entities": {"soc": "sensor.nokia_g42_battery_level"},
         "charger": {"id": "easee1", "driver": "easee"}},
        {"id": "awow", "name": "AWOW dator", "driver": "generic_ev",
         "entities": {"soc": "sensor.awow_battery_level"}},
        {"id": "shunt", "name": "SmartShunt", "driver": "generic_ev",
         "entities": {"soc": "sensor.victron_smartshunt_soc"}},
        {"id": "tesla", "name": "Tesla", "driver": "tesla",
         "entities": {"soc": "sensor.tesla_battery_level"},
         "charger": {"id": "easee2", "driver": "easee"}},
    ]}
    questions = [q for q in sanity.questions(cfg, {})
                 if q["code"] == "car_not_a_car"]
    assert len(questions) == 3
    assert all(q["fix_actions"][0]["id"] == "remove_wrong_car"
               for q in questions)
    assert all("laddboxen" in q["desc"] for q in questions)


def test_prissensor_matare_och_prognos_sol_flaggas():
    cfg = {"power_meter": {"driver": "power_w", "entities": {
               "power_w": "sensor.tibber_price_sensor"}},
           "solar": {"enabled": True, "driver": "generic_number",
                     "entities": {
                         "pv_power_w":
                             "sensor.forecast_solar_power_production_now"}}}
    questions = sanity.questions(cfg, {})
    assert _codes(questions) == ["meter_price_sensor", "solar_forecast"]
    assert questions[0]["fix_actions"][0]["id"] == \
        "replace_meter_from_scan"
    assert questions[1]["fix_actions"][0]["id"] == \
        "replace_solar_from_scan"


def test_rent_hus_far_inga_felvalskort():
    settings = {"sensors": {"indoor": INDOOR}}
    cfg = {**HEAT_CFG,
           "solar": {"enabled": True, "driver": "generic_number",
                     "entities": {"pv_power_w": "sensor.sol_effekt"}}}
    assert sanity.questions(cfg, settings) == []


def test_entitetshalsa_prissensor_blockerar_matare():
    entry = entity_health.assess(
        "lastmatare", "Elmätare", "sensor.tibber_price_sensor",
        _state(1.42, unit="SEK/kWh"), "power_w", NOW, noun="elmätare")
    assert entry["status"] == "blocking"
    assert "price_as_meter" in entry["codes"]
    assert "entityhealth:lastmatare:price_as_meter" in \
        entity_health.telemetry_tags([entry])


def test_matarval_prissensor_ar_fel_aldrig_rekommenderad():
    verdict = meter_choice.classify(
        "sensor.tibber_price_sensor", "Price Sensor", "measurement",
        None, "Tibber")
    assert verdict["verdict"] == "wrong"


def _ent(entity, name, dc=None, unit=None, state="50", maker="",
         model="", device="", tracker=False):
    return {"e": entity, "n": name, "dc": dc, "u": unit, "st": state,
            "m": maker, "mo": model, "dn": device, "d": device or entity,
            "a": None, "sc": "measurement"}


def test_skanningen_foreslar_aldrig_fel_sak_som_bil():
    entities = []
    # Nokia-telefon med HA-app: batteri + tracker + laddningsgivare.
    entities += [
        _ent("sensor.nokia_battery_level", "Nokia Battery level",
             "battery", "%", "80", maker="Nokia", device="nokia"),
        _ent("device_tracker.nokia", "Nokia", device="nokia"),
        _ent("binary_sensor.nokia_is_charging", "Nokia Is charging",
             device="nokia"),
    ]
    # AWOW-dator med batteri + tracker.
    entities += [
        _ent("sensor.awow_battery_level", "AWOW Battery level",
             "battery", "%", "60", maker="AWOW", device="awow"),
        _ent("device_tracker.awow", "AWOW", device="awow"),
        _ent("sensor.awow_charging_power", "AWOW Charging power",
             "power", "W", "45", device="awow"),
    ]
    # Victron SmartShunt: SOC-% men ingen bil.
    entities += [
        _ent("sensor.victron_smartshunt_soc", "SmartShunt SOC",
             "battery", "%", "75", maker="Victron", device="shunt"),
        _ent("device_tracker.smartshunt", "SmartShunt", device="shunt"),
        _ent("sensor.smartshunt_charging_current", "Charging current",
             "current", "A", "10", device="shunt"),
    ]
    found = discovery.discover_house(entities)
    assert found["cars"] == []


def test_skanningen_foreslar_aldrig_rokdetektor_som_innegivare():
    entities = [
        _ent("sensor.verisure_rokdetektor_vardagsrum_temperatur",
             "Rökdetektor vardagsrum Temperatur", "temperature", "°C",
             "22", maker="Verisure", device="verisure"),
        _ent("sensor.vardagsrum_temperatur", "Vardagsrum Temperatur",
             "temperature", "°C", "21", maker="Aqara", device="aqara"),
    ]
    found = discovery.discover_house(entities)
    indoor = [s["entity"] for s in found["indoor_sensors"]]
    assert indoor == ["sensor.vardagsrum_temperatur"]
    # Samma i ett-tryck-bytet.
    candidate = sanity.indoor_candidate([
        {"e": "sensor.verisure_rokdetektor_vardagsrum", "n": "Rökdetektor vardagsrum",
         "dc": "temperature", "u": "°C", "st": "22"},
        {"e": "sensor.sovrum", "n": "Sovrum", "dc": "temperature",
         "u": "°C", "st": "20"},
    ])
    assert candidate["entity"] == "sensor.sovrum"


# ------------------------------------- Android-halvan: pausen i appen
# ewapps /api/shadow bär samma sharp_gate-fält som webdashboarden, så
# den native Android-appen visar pausen med orsak (paritet). Formen
# ägs av sharp_gate.public_state — en sanning för alla ytor.

def _gate_state(paused, code="meter_dead"):
    return {"paused": paused,
            "reasons": [{"control": "all", "code": code,
                         "text": sharp_gate.TEXTS[code]}],
            "ts": 123}


def test_public_state_dod_matare_pausar_all_laststyrning():
    out = sharp_gate.public_state(
        _gate_state({"heat": "meter_dead", "battery": "meter_dead",
                     "ev": "meter_dead", "spa": "meter_dead"}),
        shadow_active=False)
    assert out["paused"] == ["heat", "battery", "ev", "spa"]
    assert out["reasons"][0]["code"] == "meter_dead"
    assert "grundstyrning fortsätter" in out["reasons"][0]["text"]
    assert out["ts"] == 123


def test_public_state_dod_innegivare_pausar_bara_varmen():
    out = sharp_gate.public_state(
        _gate_state({"heat": "indoor_dead"}, code="indoor_dead"),
        shadow_active=False)
    assert out["paused"] == ["heat"]
    assert out["reasons"][0]["code"] == "indoor_dead"


def test_public_state_doljs_i_skugglage_och_utan_paus():
    gate = _gate_state({"heat": "indoor_dead"}, code="indoor_dead")
    assert sharp_gate.public_state(gate, shadow_active=True) is None
    assert sharp_gate.public_state(None, shadow_active=False) is None
    assert sharp_gate.public_state({}, shadow_active=False) is None
    assert sharp_gate.public_state(
        {"paused": {}, "reasons": []}, shadow_active=False) is None
    # Trasigt/okänt tillstånd påstår ingenting.
    assert sharp_gate.public_state(
        {"paused": {"garage": "meter_dead"}}, shadow_active=False) is None
    assert sharp_gate.public_state("skräp", shadow_active=False) is None


def test_public_state_okand_kod_blir_unknown_inte_tystnad():
    gate = _gate_state({"heat": "framtida_kod"}, code="meter_dead")
    gate["reasons"] = [{"control": "heat", "code": "framtida_kod",
                        "text": "Något är fel."}]
    out = sharp_gate.public_state(gate, shadow_active=False)
    assert out["paused"] == ["heat"]
    assert out["reasons"][0]["code"] == "unknown"


def test_ewapp_shadow_bar_skarp_grinden_som_webdashboarden():
    # Android-appen läser ewapps /api/shadow med enhetstoken; fältet
    # måste finnas där, inte bara i webdashboarden.
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    ewapp = (root / "ewapp" / "app.py").read_text(encoding="utf-8")
    wd = (root / "webdashboard" / "app.py").read_text(encoding="utf-8")
    assert '"sharp_gate": sharp_gate_state' in ewapp
    assert "sharp_gate.public_state" in ewapp
    assert "sharp_gate.public_state" in wd
    # Nästa-steg-kortet visar serverns ärliga orsak (text), inte bara
    # den allmänna reservtexten.
    js = (root / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
    assert "step.text || step.detail" in js
