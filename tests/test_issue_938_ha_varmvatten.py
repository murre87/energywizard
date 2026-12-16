"""#938: varmvattenstyrning via ha_entities (NIBE F-serien, t.ex. F1245 via nibe_heatpump).

Start/stopp per komfortläge (Normal 47044/47048, Economy 47045/47049, Luxury 47043/47047),
komfortläge 47041 läses bara, periodisk höjning 47046 rörs aldrig, BT7 (topp) och BT6
(laddning) är separata givare. Ej verifierad mot riktig F1245 - testaren i issuen får
skuggläge först (preset/unverified), som kurvstyrningen (#900)."""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import homeassistant  # noqa: E402
import water_setpoints as ws  # noqa: E402
from discovery import _nibe_bt_entities  # noqa: E402
from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver  # noqa: E402


def ent(e, n, dc=None, u=None, st="1"):
    return {"e": e, "n": n, "a": None, "d": "dev_f1245", "dn": "F1245", "m": "NIBE",
            "mo": None, "dc": dc, "u": u, "st": st}


F1245 = [
    ent("sensor.bt1_outdoor_temperature_40004", "BT1 Outdoor temperature (40004)", "temperature", "°C", "2"),
    ent("sensor.bt2_supply_line_40008", "BT2 Supply line (40008)", "temperature", "°C", "35"),
    ent("sensor.bt6_hw_load_40014", "BT6 HW load (40014)", "temperature", "°C", "48"),
    ent("sensor.bt7_hw_top_40013", "BT7 HW top (40013)", "temperature", "°C", "52"),
    ent("number.start_temperature_hw_luxury_47043", "Start temperature HW Luxury", st="55"),
    ent("number.start_temperature_hw_normal_47044", "Start temperature HW Normal", st="50"),
    ent("number.start_temperature_hw_economy_47045", "Start temperature HW Economy", st="45"),
    ent("number.stop_temperature_periodic_hw_47046", "Stop temperature Periodic HW", st="65"),
    ent("number.stop_temperature_hw_luxury_47047", "Stop temperature HW Luxury", st="60"),
    ent("number.stop_temperature_hw_normal_47048", "Stop temperature HW Normal", st="55"),
    ent("number.stop_temperature_hw_economy_47049", "Stop temperature HW Economy", st="50"),
    ent("select.hot_water_comfort_mode_47041", "Hot water comfort mode", st="Normal"),
]

ENTS = {
    "water_temp_top": "sensor.bt7_hw_top_40013", "water_temp_mid": "sensor.bt6_hw_load_40014",
    "water_start": "number.start_temperature_hw_normal_47044",
    "water_stop": "number.stop_temperature_hw_normal_47048",
    "water_start_economy": "number.start_temperature_hw_economy_47045",
    "water_stop_economy": "number.stop_temperature_hw_economy_47049",
    "water_start_luxury": "number.start_temperature_hw_luxury_47043",
    "water_stop_luxury": "number.stop_temperature_hw_luxury_47047",
    "water_comfort_mode": "select.hot_water_comfort_mode_47041",
}


def test_guiden_kopplar_bt6_bt7_och_start_stopp_per_komfortlage():
    got = _nibe_bt_entities(F1245)
    for key, entity in ENTS.items():
        assert got[key] == entity, key
    assert got["water_temp"] == ENTS["water_temp_top"]          # huvudgivare: topp före laddning
    assert "47046" not in " ".join(got.values())                # periodisk höjning kopplas aldrig


def test_guiden_kopplar_aven_utan_registernummer_i_namnet():
    ents = [ent("sensor.bt1", "Outdoor (BT1)", "temperature", "°C"),
            ent("sensor.bt7", "HW top (BT7)", "temperature", "°C"),
            ent("number.vv_start_normal", "Start temperature HW Normal", st="50"),
            ent("number.vv_stopp_normal", "Stop temperature HW Normal", st="55"),
            ent("number.vv_stopp_periodisk", "Stop temperature Periodic HW", st="65")]
    got = _nibe_bt_entities(ents)
    assert got["water_start"] == "number.vv_start_normal"
    assert got["water_stop"] == "number.vv_stopp_normal"


def _driver(states, cfg=None, entities=None):
    d = HaEntitiesHeatPumpDriver(entities or ENTS, cfg=cfg or {})
    return d, states


def test_bt6_bt7_lases_var_for_sig_och_start_stopp_loggas():
    states = {ENTS["water_temp_top"]: 52.0, ENTS["water_temp_mid"]: 48.0,
              ENTS["water_start"]: 50.0, ENTS["water_stop"]: 55.0}
    d, _ = _driver(states)
    with patch.object(homeassistant, "_get_numeric_state", side_effect=lambda e: states.get(e)), \
            patch.object(homeassistant, "_get_raw_state", return_value="Normal"):
        s = d.read_sensors()
    assert s["water_temp_top"] == 52.0 and s["water_temp_mid"] == 48.0
    assert s["water_temp"] == 52.0                              # topp = tillgängligt varmvatten
    assert s["water_start_temp"] == 50.0 and s["water_setpoint"] == 55.0
    assert s["water_comfort_mode"] == "normal"


def test_samma_varden_skrivs_till_alla_komfortlagen():
    states = {e: 50.0 for e in ENTS.values()}
    d, _ = _driver(states)
    with patch.object(homeassistant, "_get_numeric_state", side_effect=lambda e: states.get(e)), \
            patch.object(homeassistant, "_get_raw_state", return_value="Economy"), \
            patch("homeassistant.set_number", return_value=True) as sn, \
            patch("shadow.active", return_value=False):
        assert d.set_water_stop_temp(40.0)
        assert d.set_water_start_temp(35.0)
    written = {(c.args[0], c.args[1]) for c in sn.call_args_list}
    for suffix in ("", "_economy", "_luxury"):
        assert (ENTS[f"water_stop{suffix}"], 40.0) in written
        assert (ENTS[f"water_start{suffix}"], 35.0) in written
    assert not any("47046" in e for e, _ in written)            # legionella orörd


def test_sankning_flyttar_starten_fore_stoppet_sa_pumpen_inte_avvisar():
    # Pumpen står på start 50/stopp 55; nytt stopp 40 korsar gamla starten.
    states = {ENTS["water_start"]: 50.0, ENTS["water_stop"]: 55.0}
    d, _ = _driver(states, entities={"water_start": ENTS["water_start"], "water_stop": ENTS["water_stop"]})
    order = []
    with patch.object(homeassistant, "_get_numeric_state", side_effect=lambda e: states.get(e)), \
            patch("homeassistant.set_number", side_effect=lambda e, v: order.append((e, v)) or True), \
            patch("shadow.active", return_value=False):
        assert d.set_water_stop_temp(40.0)
    assert order == [(ENTS["water_start"], 35.0), (ENTS["water_stop"], 40.0)]


def test_utan_mappade_entiteter_skrivs_ingenting_som_forut():
    d = HaEntitiesHeatPumpDriver({"water_temp": "sensor.bt7"})
    with patch("homeassistant.set_number") as sn, patch("shadow.active", return_value=False):
        assert d.set_water_stop_temp(40.0) is False
        assert d.set_water_start_temp(35.0) is False
    sn.assert_not_called()
    assert d.read_water_setpoints() is None


def test_entitetens_egna_granser_klammer_och_planeras():
    cache = {ENTS["water_start"]: {"attributes": {"min": 35, "max": 60, "step": 1}},
             ENTS["water_stop"]: {"attributes": {"min": 40, "max": 65, "step": 1}}}
    d, _ = _driver({}, entities={"water_start": ENTS["water_start"], "water_stop": ENTS["water_stop"]})
    with patch.object(homeassistant, "_states_cache", cache), \
            patch.object(homeassistant, "_get_numeric_state", return_value=50.0), \
            patch("homeassistant.set_number", return_value=True) as sn, \
            patch("shadow.active", return_value=False):
        assert d.WATER_START_RANGE == (35.0, 60.0)
        assert d.WATER_STOP_RANGE == (40.0, 65.0)
        # Bortamål 10 °C planeras inom entiteternas golv i stället för att avvisas varje kvart.
        assert ws.plan(10.0, False, d.WATER_START_RANGE, d.WATER_STOP_RANGE) == (40.0, 35.0)
        assert d.set_water_stop_temp(10.0) and sn.call_args.args[1] == 40.0


def test_overifierad_pump_far_skugga_inte_skarp_skrivning():
    d, _ = _driver({}, cfg={"preset": "nibe_f730", "unverified": True})
    records = []
    with patch.object(homeassistant, "_get_numeric_state", return_value=50.0), \
            patch.object(homeassistant, "_get_raw_state", return_value="Normal"), \
            patch("homeassistant.set_number") as sn, \
            patch("shadow.active", return_value=False), \
            patch("shadow.record", side_effect=lambda *a: records.append(a)):
        assert d.set_water_stop_temp(40.0) is True              # journalförs, skickas inte
    sn.assert_not_called()
    assert any(ENTS["water_stop"] in str(r) for r in records)


def test_komfortlage_utan_mappat_par_varnar_en_gang(capsys):
    d, _ = _driver({}, entities={"water_start": ENTS["water_start"], "water_stop": ENTS["water_stop"],
                                 "water_comfort_mode": ENTS["water_comfort_mode"]})
    with patch.object(homeassistant, "_get_numeric_state", return_value=50.0), \
            patch.object(homeassistant, "_get_raw_state", return_value="Luxury"), \
            patch("homeassistant.set_number", return_value=True), \
            patch("shadow.active", return_value=False):
        assert d.set_water_stop_temp(40.0)
        assert d.set_water_start_temp(35.0)
    out = capsys.readouterr().out
    assert out.count("komfortläge luxury") == 1
    assert "water_start_luxury" in out


def test_tillbakalasning_kraver_att_alla_par_stammer():
    states = {ENTS["water_start"]: 35.0, ENTS["water_stop"]: 40.0,
              ENTS["water_start_economy"]: 45.0, ENTS["water_stop_economy"]: 50.0}
    ents = {k: ENTS[k] for k in ("water_start", "water_stop", "water_start_economy", "water_stop_economy")}
    d, _ = _driver(states, entities=ents)
    s = ws.WaterSetpoints()
    with patch.object(homeassistant, "_get_numeric_state", side_effect=lambda e: states.get(e)), \
            patch.object(homeassistant, "_get_raw_state", return_value="Normal"), \
            patch("homeassistant.set_number", return_value=True), \
            patch("shadow.active", return_value=False):
        assert s.apply(d, 40.0) is False                        # skrivet, kontrolleras nästa kvart
        assert s.apply(d, 40.0) is False                        # Economy-paret fäste inte än
        states[ENTS["water_start_economy"]] = 35.0
        states[ENTS["water_stop_economy"]] = 40.0
        assert s.apply(d, 40.0) is True


def test_plan_med_stoppintervall_och_start_under_stopp():
    assert ws.plan(40) == (40.0, 35.0)                          # som förut utan intervall
    assert ws.plan(10, False, (35.0, 60.0), (40.0, 65.0)) == (40.0, 35.0)
    assert ws.plan(70, False, (35.0, 60.0), (40.0, 65.0)) == (65.0, 60.0)
