"""Entitetshälsa A i verifieringen: hälsopoäng per vald entitet på de
befintliga korten (#953/#980), klartextvarningar, ovald säkring blockerar,
anonym telemetri med bara typ/felkod ur fasta listor."""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import entity_health as eh  # noqa: E402
import verification as v  # noqa: E402

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)

CFG = {
    "_fuse_in_file": False,
    "fuse": {"main_fuse_a": 25},
    "power_meter": {"driver": "tibber_pulse",
                    "entities": {"current_l1": "sensor.pulse_strom_fas1"}},
    "solar": {"enabled": True, "entities": {"pv_power_w": "sensor.sol_effekt"}},
    "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
    "evs": [{"id": "bil", "name": "Bil",
             "charger": {"id": "box", "driver": "easee",
                         "entities": {"status": "sensor.easee_status"}}}],
}
INDOOR = [{"entity": "sensor.vardagsrum_temp", "label": "Vardagsrum"}]


def state(value, unit=None, age_h=0.1, name=None):
    attrs = {}
    if unit:
        attrs["unit_of_measurement"] = unit
    if name:
        attrs["friendly_name"] = name
    return {"state": str(value), "attributes": attrs,
            "last_changed": (NOW - timedelta(hours=age_h)).isoformat()}


def healthy_states():
    return {
        "sensor.pulse_strom_fas1": state(6.2, "A"),
        "sensor.vardagsrum_temp": state(21.5, "°C", age_h=2),
        "sensor.sol_effekt": state(1200, "W"),
        "sensor.easee_status": state("charging"),
    }


def collect(states, cfg=None, **kw):
    return eh.collect(cfg or CFG, states, indoor_sensors=INDOOR,
                      husdata={"values": {"framledning": 35.0}},
                      now=NOW, **kw)


def by_type(rows):
    return {r["type"]: r for r in rows}


def test_sex_poster_med_konkret_varde_och_halsa():
    rows = collect(healthy_states())
    assert [r["type"] for r in rows] == ["lastmatare", "innetemp", "sol",
                                         "varme", "laddbox", "sakring"]
    r = by_type(rows)
    assert r["lastmatare"]["label"] == "Pulse i elmätaren"
    assert r["lastmatare"]["value_text"] == "6,2 A" and r["lastmatare"]["status"] == "ok"
    assert r["innetemp"]["value_text"] == "21,5 °C" and r["innetemp"]["status"] == "ok"
    assert r["varme"]["label"] == "Thermia" and "svarar" in r["varme"]["messages"][0]
    assert r["laddbox"]["label"] == "Easee" and r["laddbox"]["status"] == "ok"
    # Säkringen är standardvärdet 25 A som ingen valt: blockerande.
    assert r["sakring"]["status"] == "blocking"
    assert r["sakring"]["codes"] == ["default_unconfirmed"]
    assert "25 A" in r["sakring"]["messages"][0]


def test_vald_sakring_blockerar_inte():
    r = by_type(collect(healthy_states(), fuse_chosen=20))
    assert r["sakring"]["status"] == "ok" and r["sakring"]["value_text"] == "20 A"
    cfg = {**CFG, "_fuse_in_file": True, "fuse": {"main_fuse_a": 16}}
    assert by_type(collect(healthy_states(), cfg))["sakring"]["status"] == "ok"


def test_sol_0w_i_3_dygn_och_prognos_varnar_i_klartext():
    states = healthy_states()
    states["sensor.sol_effekt"] = state(0, "W", age_h=72, name="Forecast.Solar")
    sol = by_type(collect(states))["sol"]
    assert sol["status"] == "warn"  # varning, inte blockerande
    assert "frozen" in sol["codes"] and "forecast_as_meter" in sol["codes"]
    assert any("0 W i 3 dygn — är det rätt entitet?" in m for m in sol["messages"])


def test_easee_unavailable_varnar_men_blockerar_inte():
    states = healthy_states()
    states["sensor.easee_status"] = state("unavailable")
    easee = by_type(collect(states))["laddbox"]
    assert easee["status"] == "warn" and easee["codes"] == ["unavailable"]


def test_dod_elmatare_blockerar():
    states = healthy_states()
    states["sensor.pulse_strom_fas1"] = state("unknown")
    pulse = by_type(collect(states))["lastmatare"]
    assert pulse["status"] == "blocking" and pulse["codes"] == ["unknown"]


def test_fel_enhet_orimligt_och_fryst():
    states = healthy_states()
    states["sensor.sol_effekt"] = state(12345, "kWh")
    sol = by_type(collect(states))["sol"]
    assert sol["codes"] == ["wrong_unit"] and "energigivare" in sol["messages"][0]

    states["sensor.sol_effekt"] = state(-800, "W")
    sol = by_type(collect(states))["sol"]
    assert "unreasonable" in sol["codes"]

    states["sensor.vardagsrum_temp"] = state(85, "°C", age_h=30)
    inne = by_type(collect(states))["innetemp"]
    assert "unreasonable" in inne["codes"] and "frozen" in inne["codes"]
    assert inne["status"] == "warn"


def test_halsan_bor_pa_befintliga_kort_och_starta_inaktiv_vid_blockering():
    husdata = {"sharp_blocked": False, "status": "verifierad",
               "values": {"framledning": 35.0}}
    facts = {"entity_health": collect(healthy_states()), "husdata": husdata}
    items = v.build_items(CFG, {}, indoor_labels=["Vardagsrum"], facts=facts)
    # Ingen parallell verifiering: samma kort som förut (14 + Husdata-kartan).
    assert len(items) == 15 and "husdata_karta" in {i["id"] for i in items}
    by_id = {i["id"]: i for i in items}
    assert by_id["lastmatare"]["health"][0]["status"] == "ok"
    assert by_id["solceller"]["health"][0]["value_text"] == "1 200 W"
    assert by_id["sakring"]["blocking"] and by_id["sakring"]["no_label"] == "Välj storlek"
    # Godkänn/Starta inaktiv tills blockerande löst, även om allt bekräftas.
    assert v.validate_answers(items, [i["id"] for i in items]) is not None

    facts = {"entity_health": collect(healthy_states(), fuse_chosen=25),
             "fuse_chosen_a": 25, "husdata": husdata}
    items = v.build_items(CFG, {}, indoor_labels=["Vardagsrum"], facts=facts)
    by_id = {i["id"]: i for i in items}
    assert not by_id["sakring"]["blocking"]
    assert v.validate_answers(items, [i["id"] for i in items]) is None


def test_sakringsval_valideras():
    assert v.clean_fuse_choice({"a": 20}) == 20
    for bad in ({"a": 17}, {"a": "x"}, {}, None):
        try:
            v.clean_fuse_choice(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def test_telemetri_bara_typ_och_felkod_ur_fast_lista():
    states = healthy_states()
    states["sensor.sol_effekt"] = state(0, "W", age_h=72, name="Forecast.Solar")
    states["sensor.easee_status"] = state("unavailable")
    tags = eh.telemetry_tags(collect(states))
    assert "entityhealth:sol:frozen" in tags
    assert "entityhealth:sol:forecast_as_meter" in tags
    assert "entityhealth:laddbox:unavailable" in tags
    assert "entityhealth:sakring:default_unconfirmed" in tags
    for tag in tags:  # ingen entitetsdata: bara fasta typ/felkoder
        _prefix, type_, code = tag.split(":")
        assert type_ in eh.TYPES and code in eh.ERROR_CODES
    assert eh.telemetry_tags([{"type": "sensor.hemlig", "codes": ["frozen"]}]) == []
    assert eh.telemetry_tags([{"type": "sol", "codes": ["sensor.hemlig"]}]) == []


def test_ocpp_laddbox_offline_varnar_och_ansluten_ar_ok():
    cfg = {"chargers": [{"id": "fox-addbox", "driver": "ocpp"}],
           "fuse": {"main_fuse_a": 25}, "_fuse_in_file": True}
    health = eh.collect(cfg, {}, ocpp_stations=[])
    rows = [h for h in health if h["type"] == "laddbox"]
    assert rows and rows[0]["status"] == "warn" and "offline" in rows[0]["messages"][0]
    health = eh.collect(
        cfg, {}, ocpp_stations=[{"id": "fox-addbox", "connected": True}])
    rows = [h for h in health if h["type"] == "laddbox"]
    assert rows and rows[0]["status"] == "ok"
    # Hus utan OCPP får ingen laddboxrad av detta
    health = eh.collect({"fuse": {"main_fuse_a": 25},
                                    "_fuse_in_file": True}, {}, ocpp_stations=[])
    assert not [h for h in health if h["type"] == "laddbox"]
