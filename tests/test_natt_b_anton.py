"""Nattloop del B: Anton/odlan 2026-12-16.

1. Full Kia utan SOC planerades om efter omstart, spa blockerat av bilen.
2. Skanning dubbelräknade sol och föreslog generisk 60 kWh-bil.
3. Tre effekttotaler: U x I (skenbar) vs Pulse verklig vs schablon-total.
4. Legionella "tvingande till 60" var bara start 55, vatten 54, aldrig mätt.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import ev_completed
import health
import homeassistant as ha
import hot_water_hygiene
import house_config
import legionella_text
import planner_bridge
import water_setpoints
from discovery import discover_house

# --- 1. Bilen är klar -------------------------------------------------------

def test_completed_bevis_overlever_omstart():
    rec = ev_completed.record("completed", 0.0, 4867.66, 1.40, 1_000_000)
    # Efter omstart: status ready_to_charge, 0 kW, livstidsräknaren orörd.
    assert ev_completed.restore_ok(rec, "ready_to_charge", 0.0, 4867.66, 1_000_000 + 3600)
    # Livstidsräknaren har rört sig: ny laddning har skett, beviset gäller inte.
    assert not ev_completed.restore_ok(rec, "ready_to_charge", 0.0, 4870.0, 1_000_000 + 3600)
    # Bilen drar ström: inte klar.
    assert not ev_completed.restore_ok(rec, "charging", 3.3, 4867.66, 1_000_000 + 3600)
    # Urkopplad status återställer aldrig.
    assert not ev_completed.restore_ok(rec, "disconnected", 0.0, 4867.66, 1_000_000 + 3600)


def test_turn_on_blip_rensar_inte_completed():
    rec = ev_completed.record("completed", 0.0, 4867.66, 1.40, 1_000_000)
    # Anton: charging i 1-2 s med ~0 kW efter turn_on, sedan completed igen.
    assert not ev_completed.real_charging("charging", 0.0, 4867.66, rec)
    assert ev_completed.real_charging("charging", 3.3, 4867.66, rec)
    assert ev_completed.real_charging("charging", 0.0, 4868.0, rec)


def test_remote_logg_ljuger_inte_om_bil_eller_spa():
    actions = {"kia_optima_limit_a": 16, "spa_target": 10.0, "log": [
        "🚗 Prio 3 (EV Plan): Laddar enligt schema. Husets säkring tillåter 17A. Sätter Kia: 16A.",
        "🛁 Prio 4 (SPA): Elbil laddas och el köps från nätet. Blockerar spabadsvärme för att skydda effekttaket.",
    ]}
    state = {"car_ids": ["kia_optima"], "kia_optima_charge_completed": True, "ev_power_kw": 0.0}
    out = planner_bridge.honest_remote(actions, state)
    assert out["kia_optima_limit_a"] == 0
    assert out["spa_target"] == 10.0          # spa-målet höjs aldrig här
    assert "Elbil laddas" not in " ".join(out["log"])
    assert "klar enligt laddboxen" in out["log"][0]
    assert "blockeras inte av bilen" in out["log"][1]


def test_remote_logg_orord_nar_bilen_verkligen_laddar():
    actions = {"kia_optima_limit_a": 16, "log": [
        "🛁 Prio 4 (SPA): Elbil laddas och el köps från nätet. Blockerar spabadsvärme för att skydda effekttaket."]}
    state = {"car_ids": ["kia_optima"], "kia_optima_charge_completed": False, "ev_power_kw": 3.3}
    out = planner_bridge.honest_remote(actions, state)
    assert out["kia_optima_limit_a"] == 16 and "Elbil laddas" in out["log"][0]


# --- 2. Skanning: sol + bil -------------------------------------------------

def _ent(e, n, d=None, m=None, u="W", dc="power"):
    return {"e": e, "n": n, "a": None, "d": d, "dn": d, "m": m, "mo": None,
            "dc": dc, "u": u, "st": "0"}


def test_growatt_total_och_serial_dubbelraknas_aldrig():
    ents = [
        _ent("sensor.hus_total_uteffekt", "Hus Total Uteffekt", "dev_hus_total", "Growatt"),
        _ent("sensor.garage_total_uteffekt", "Garage Total Uteffekt", "dev_garage_total", "Growatt"),
        _ent("sensor.pzl0chp0nf_uteffekt", "HUS Uteffekt", "dev_pzl", "Growatt"),
        _ent("sensor.dfk0cf603e_uteffekt", "Garage Uteffekt", "dev_dfk", "Growatt"),
        _ent("sensor.hus_total_el_i_dag", "Hus Total El i dag", "dev_hus_total", "Growatt", "kWh", "energy"),
        _ent("sensor.garage_total_el_i_dag", "Garage Total El i dag", "dev_garage_total", "Growatt", "kWh", "energy"),
        _ent("sensor.pzl0chp0nf_systemproduktion_idag", "HUS Systemproduktion idag", "dev_pzl", "Growatt", "kWh", "energy"),
    ]
    sol = discover_house(ents)["solar"]
    assert sol["generic_suggestion"]["entities"]["pv_power_w"] == [
        "sensor.garage_total_uteffekt", "sensor.hus_total_uteffekt"]
    assert sol["generic_suggestion"]["entities"]["today_kwh"] == [
        "sensor.garage_total_el_i_dag", "sensor.hus_total_el_i_dag"]


def test_summasensor_ensam_bade_effekt_och_idag():
    ents = [
        _ent("sensor.solceller_total_effekt", "Solceller total effekt"),
        _ent("sensor.solceller_idag", "Solceller idag", u="kWh", dc="energy"),
        _ent("sensor.hus_total_uteffekt", "Hus Total Uteffekt", "dev_hus", "Growatt"),
        _ent("sensor.garage_total_uteffekt", "Garage Total Uteffekt", "dev_garage", "Growatt"),
        _ent("sensor.hus_total_el_i_dag", "Hus Total El i dag", "dev_hus", "Growatt", "kWh", "energy"),
    ]
    sol = discover_house(ents)["solar"]
    assert sol["pv_power_entity"] == "sensor.solceller_total_effekt"
    assert sol["today_kwh_entity"] == "sensor.solceller_idag"
    assert "sum_inverters" not in sol["generic_suggestion"]["entities"]


ANTON_CAR = {"evs": [{"id": "kia_optima", "driver": "generic_ev", "battery_kwh": 11.26,
                      "name": "Kia Optima SW PHEV 2019", "max_charge_kw": 3.3,
                      "entities": {"plugged_in": "binary_sensor.carport_kontakt"}}]}


def test_skanning_foreslar_aldrig_fel_bil_over_kia():
    # Samma id men generiska gissningar: befintlig bil vinner ändå.
    gen = {"evs": [{"id": "kia_optima", "driver": "generic_ev", "battery_kwh": 60,
                    "entities": {"soc": "sensor.optima_sw_phev_laddningsniva_soc",
                                 "plugged_in": "binary_sensor.optima_sw_phev_kontakt"}}]}
    car = house_config.merge_setup_config(ANTON_CAR, gen)["evs"][0]
    assert car["battery_kwh"] == 11.26 and car["name"] == "Kia Optima SW PHEV 2019"
    assert car["entities"] == {"plugged_in": "binary_sensor.carport_kontakt"}
    # Flera föreslagna generiska bilar: en rad, den befintliga.
    gen2 = {"evs": [{"id": "generic_ev", "driver": "generic_ev", "battery_kwh": 60},
                    {"id": "bil2", "driver": "generic_ev", "battery_kwh": 60}]}
    cars = house_config.merge_setup_config(ANTON_CAR, gen2)["evs"]
    assert len(cars) == 1 and cars[0]["id"] == "kia_optima" and cars[0]["battery_kwh"] == 11.26


# --- 3. Effekttotaler -------------------------------------------------------

PULSE = [f"sensor.tibber_pulse_{s}" for s in (
    "spanning_fas1", "spanning_fas2", "spanning_fas3",
    "strom_fas1", "strom_fas2", "strom_fas3",
    "effekt", "elproduktion", "genomsnittlig_effekt",
    "ackumulerad_forbrukning_under_aktuell_timme")]


def test_pulse_elproduktion_hittas_som_export():
    found = ha.detect_tibber_pulse(PULSE)
    assert found["import_w"] == "sensor.tibber_pulse_effekt"
    assert found["export_w"] == "sensor.tibber_pulse_elproduktion"


def test_befintlig_uxi_config_uppgraderas_till_verklig_effekt():
    entities = {f"voltage_l{n}": f"sensor.tibber_pulse_spanning_fas{n}" for n in (1, 2, 3)}
    entities |= {f"current_l{n}": f"sensor.tibber_pulse_strom_fas{n}" for n in (1, 2, 3)}
    ha.configure_power_meter(entities)
    states = {"sensor.tibber_pulse_spanning_fas1": 229.4, "sensor.tibber_pulse_spanning_fas2": 230.6,
              "sensor.tibber_pulse_spanning_fas3": 231.4, "sensor.tibber_pulse_strom_fas1": 3.4,
              "sensor.tibber_pulse_strom_fas2": 4.4, "sensor.tibber_pulse_strom_fas3": 4.5,
              "sensor.tibber_pulse_effekt": 2736, "sensor.tibber_pulse_elproduktion": 0}
    cache = {e: {"attributes": {"unit_of_measurement": "W"}} for e in PULSE}
    try:
        with patch.object(ha, "_get_numeric_state", states.get), \
                patch.object(ha, "_states_cache", cache):
            r = ha.read_power_meter()
    finally:
        ha.configure_power_meter({})
    # Verklig effekt 2736, inte U x I = 2836 skenbar.
    assert r["net_power_w"] == 2736 and r["l1_a"] == 3.4


def test_breakdown_total_ar_mataren_inte_schablonen():
    # Anton: pump-schablon 2760 + övrigt 44 = 2804, mätaren sa 2736.
    assert health.breakdown_total(2804, 2736) == 2736
    assert health.breakdown_total(2804, None) == 2804


# --- 4. Legionella ----------------------------------------------------------

def test_legionellamal_skriver_toph_stopp_normalmal_inte():
    # Thermia start-only: normalmål 55 skriver bara start, legionella 60
    # skriver även TOPH-stoppet (50-65) så elpatronen kan köra dit.
    assert water_setpoints.plan(55, True, (30, 55), (50, 65)) == (None, 50.0)
    assert water_setpoints.plan(60, True, (30, 55), (50, 65)) == (60.0, 55.0)
    assert water_setpoints.plan(70, True, (30, 55), (50, 65)) == (65.0, 55.0)


def test_nyinstallation_tvingas_inte_dag_ett():
    now = datetime(2026, 12, 17, 0, 30, tzinfo=timezone.utc)
    installed = (now - timedelta(hours=6)).isoformat()
    assert hot_water_hygiene.days_since(None, installed, now=now) < 1
    old = (now - timedelta(days=20)).isoformat()
    assert hot_water_hygiene.days_since(None, old, now=now) == 20
    assert hot_water_hygiene.days_since(None, None, now=now) == 999.0


def test_legionellatext_ar_arlig_om_bestalld_korning():
    old = "🦠 Prio 7 (LEGIONELLA): 14 dagar passerade -> Tvingande körning till 60°C."
    out = legionella_text.explain([old], 20, 14, 60.0, False, never=True)[0]
    assert "aldrig mätts på 60°C" in out
    assert "beställd; klar först när 60°C uppmätts" in out
    assert "Tvingande körning till" not in out
