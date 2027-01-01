"""Döda givare punkt 3 (veckokoll 2027-01-01): 26/69 riktiga hus med
unavailable/frusen givare — sol 11, värme 8, innetemp 5, laddbox 2.

Låser: upptäck per vald givare med exakt entitet/värde/ålder, väckning
läsande med nådatid + backoff, varning som rensas av sig själv när
givaren svarar med levande rörligt värde (och bara då), ärlig text om
vad som saknas, och byte-förslag även för frusen sol/inne.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import auto_found
import dead_sensors as ds

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)

CFG = {
    "_fuse_in_file": True, "fuse": {"main_fuse_a": 25},
    "solar": {"enabled": True, "driver": "generic_number",
              "entities": {"pv_power_w": "sensor.sol_effekt"}},
    "heat_pump": {"enabled": True, "driver": "ha_entities",
                  "entities": {"outdoor_temp": "sensor.pump_ute"}},
    "evs": [{"id": "bil", "name": "Bil",
             "charger": {"id": "box", "driver": "easee",
                         "entities": {"status": "sensor.easee_status"}}}],
}
INDOOR = [{"entity": "sensor.vardagsrum_temp", "label": "Vardagsrum"},
          {"entity": "sensor.sovrum_temp", "label": "Sovrum"}]


def state(value, unit=None, age_h=0.1):
    attrs = {"unit_of_measurement": unit} if unit else {}
    return {"state": str(value), "attributes": attrs,
            "last_changed": (NOW - timedelta(hours=age_h)).isoformat()}


def healthy():
    return {
        "sensor.sol_effekt": state(1200, "W"),
        "sensor.pump_ute": state(-2.0, "°C"),
        "sensor.vardagsrum_temp": state(21.5, "°C", age_h=2),
        "sensor.sovrum_temp": state(20.0, "°C", age_h=2),
        "sensor.easee_status": state("charging"),
    }


def find(states, cfg=None, indoor=None, **kw):
    return ds.find(cfg or CFG, states,
                   indoor_sensors=INDOOR if indoor is None else indoor,
                   now=NOW, **kw)


def test_friskt_hus_ger_ingen_varning():
    assert find(healthy()) == []
    assert ds.public_state([]) is None


def test_okant_lage_pastar_ingenting_och_rensar_ingenting():
    # Inga HA-states = vet inte. Varken varning eller rensning.
    assert find({}) is None
    watch = ds.WakeWatch()
    dead = find({**healthy(), "sensor.sol_effekt": state("unavailable")})
    watch.update(dead, now_ts=1000)
    out = watch.update(None, now_ts=2000)
    assert out["wake"] == [] and out["recovered"] == []
    # Spåret finns kvar: återkomst efter okänt läge beskedar en gång.
    out = watch.update([], now_ts=3000)
    assert len(out["recovered"]) == 1


def test_fyra_sorter_upptacks_med_exakt_entitet():
    states = healthy()
    states["sensor.sol_effekt"] = state("unavailable", age_h=50)
    states["sensor.pump_ute"] = state("unknown")
    states["sensor.vardagsrum_temp"] = state("unavailable", age_h=3)
    states["sensor.sovrum_temp"] = state("unavailable", age_h=3)
    states["sensor.easee_status"] = state("unavailable", age_h=5)
    rows = {r["type"]: r for r in find(states)}
    assert set(rows) == {"sol", "varme", "innetemp", "laddbox"}
    assert rows["sol"]["entity"] == "sensor.sol_effekt"
    assert rows["sol"]["age_hours"] == 50.0
    assert rows["varme"]["code"] == "unknown"
    msg = ds.message(rows["sol"], wake_attempts=1)
    assert "sensor.sol_effekt" in msg
    assert "2 dygn" in msg
    assert "solelssiffrorna kan saknas" in msg
    assert "svarar fortfarande inte" in msg
    assert "Inställningar" in msg
    # Alla innegivare döda: värmen är blind, säg det.
    assert "Ingen vald innegivare svarar" in ds.message(rows["innetemp"])


def test_en_dod_innegivare_bland_levande_ljuger_inte_om_varmen():
    states = healthy()
    states["sensor.vardagsrum_temp"] = state("unavailable", age_h=3)
    rows = find(states)
    assert len(rows) == 1 and rows[0]["type"] == "innetemp"
    assert "Övriga valda innegivare svarar" in ds.message(rows[0])


def test_frusen_upptacks_men_sol_natt_ar_ingen_dod_givare():
    states = healthy()
    states["sensor.sol_effekt"] = state(0, "W", age_h=10)   # en natt
    assert find(states) == []
    states["sensor.sol_effekt"] = state(0, "W", age_h=72)   # tre dygn
    rows = find(states)
    assert len(rows) == 1 and rows[0]["code"] == "frozen"
    assert "samma värde (0 W) i 3 dygn" in ds.message(rows[0])
    states = healthy()
    states["sensor.vardagsrum_temp"] = state(21.5, "°C", age_h=30)
    states["sensor.sovrum_temp"] = state(20.0, "°C", age_h=30)
    assert {r["code"] for r in find(states)} == {"frozen"}


def test_vackning_nadadid_backoff_och_aldrig_tat_loop():
    dead = find({**healthy(), "sensor.sol_effekt": state("unavailable")})
    watch = ds.WakeWatch()
    t0 = 1_000_000
    assert watch.update(dead, now_ts=t0)["wake"] == []          # nådatid
    assert watch.update(dead, now_ts=t0 + 14 * 60)["wake"] == []
    out = watch.update(dead, now_ts=t0 + 15 * 60)
    assert out["wake"] == ["sensor.sol_effekt"]                 # försök 1
    assert watch.update(dead, now_ts=t0 + 16 * 60)["wake"] == []
    out = watch.update(dead, now_ts=t0 + 30 * 60)
    assert out["wake"] == ["sensor.sol_effekt"]                 # +15 min
    assert watch.update(dead, now_ts=t0 + 31 * 60)["wake"] == []
    out = watch.update(dead, now_ts=t0 + 90 * 60)
    assert out["wake"] == ["sensor.sol_effekt"]                 # +1 h
    assert out["attempts"]["sol:sensor.sol_effekt"] == 3


def test_frusen_vacks_direkt_utan_nadadid():
    states = healthy()
    states["sensor.sol_effekt"] = state(0, "W", age_h=72)
    watch = ds.WakeWatch()
    out = watch.update(find(states), now_ts=5000)
    assert out["wake"] == ["sensor.sol_effekt"]


def test_varning_rensas_forst_nar_givaren_svarar_levande():
    dead = find({**healthy(), "sensor.sol_effekt": state("unavailable")})
    watch = ds.WakeWatch()
    watch.update(dead, now_ts=1000)
    watch.update(dead, now_ts=1000 + 15 * 60)   # väckförsök iväg
    # Samma frusna svar efter väckning är ingen återkomst.
    states = healthy()
    states["sensor.sol_effekt"] = state(0, "W", age_h=72)
    out = watch.update(find(states), now_ts=2000)
    assert out["recovered"] == []
    assert ds.public_state(find(states)) is not None
    # Levande rörligt värde: varningen rensas, besked en gång.
    out = watch.update(find(healthy()), now_ts=3000)
    assert len(out["recovered"]) == 1
    assert out["recovered"][0]["entity"] == "sensor.sol_effekt"
    assert watch.update([], now_ts=4000)["recovered"] == []
    assert ds.public_state([]) is None


def test_ocpp_och_husdata_sags_rakt_ut_utan_latsasvackning():
    cfg = {"_fuse_in_file": True, "fuse": {"main_fuse_a": 25},
           "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
           "chargers": [{"id": "box1", "driver": "ocpp"}]}
    rows = ds.find(cfg, {"sensor.annan": state(1)}, indoor_sensors=[],
                   now=NOW, ocpp_stations=[])
    by_type = {r["type"]: r for r in rows}
    assert by_type["laddbox"]["wakeable"] is False
    assert by_type["varme"]["wakeable"] is False
    assert "kan EnergyWizard inte väcka själv" in \
        ds.message(by_type["laddbox"])
    watch = ds.WakeWatch()
    assert watch.update(rows, now_ts=10**7)["wake"] == []


def test_public_state_filtrerar_trasigt():
    assert ds.validate_public(None) is None
    assert ds.validate_public({"rows": [{"type": "sol", "code": "x",
                                         "message": "hej"}]}) is None
    good = ds.public_state(find(
        {**healthy(), "sensor.sol_effekt": state("unavailable")}),
        {"sol:sensor.sol_effekt": 2}, ts=123)
    assert good["rows"][0]["wake_attempts"] == 2
    assert ds.validate_public(good)["rows"][0]["entity"] == \
        "sensor.sol_effekt"


DISCOVERY = {
    "cars": [],
    "indoor_sensors": [{"entity": "sensor.ny_temp", "name": "Hall",
                        "value": 21.4}],
    "solar": {"pv_power_entity": "sensor.sol_ny", "name": "Växelriktare",
              "maker": "Growatt", "power_w": 850},
}


def test_frusen_solmatare_far_byteforslag():
    # Frusen = värde finns, så den ser levande ut i live. Utan dead
    # föreslogs aldrig byte (sol 11 hus).
    cfg = {"solar": {"enabled": True, "driver": "generic_number",
                     "entities": {"pv_power_w": "sensor.sol_gammal"}}}
    live = {"sensor.sol_ny", "sensor.sol_gammal"}
    assert [p for p in auto_found.proposals(cfg, DISCOVERY, live=live)
            if p["kind"] == "replace_solar_meter"] == []
    props = auto_found.proposals(cfg, DISCOVERY, live=live,
                                 dead={"sensor.sol_gammal"})
    solar = [p for p in props if p["kind"] == "replace_solar_meter"]
    assert len(solar) == 1 and solar[0]["dead_entity"] == "sensor.sol_gammal"
    # Kandidaten själv död/frusen föreslås aldrig.
    props = auto_found.proposals(
        cfg, DISCOVERY, live=live,
        dead={"sensor.sol_gammal", "sensor.sol_ny"})
    assert [p for p in props if p["kind"] == "replace_solar_meter"] == []


def test_frusen_innegivare_far_byte_men_levande_behalls():
    settings = {"sensors": {"indoor": [
        {"entity": "sensor.gammal_temp", "label": "Hall"}]}}
    live = {"sensor.ny_temp", "sensor.gammal_temp"}
    props = auto_found.proposals({}, DISCOVERY, settings=settings,
                                 live=live, dead={"sensor.gammal_temp"})
    indoor = [p for p in props if p["kind"] == "attach_indoor_sensor"]
    assert len(indoor) == 1 and indoor[0]["replaces_dead"] is True
    # En levande vald bland flera: byt aldrig bort de levande.
    settings2 = {"sensors": {"indoor": [
        {"entity": "sensor.gammal_temp", "label": "Hall"},
        {"entity": "sensor.levande_temp", "label": "Kök"}]}}
    props = auto_found.proposals(
        {}, DISCOVERY, settings=settings2,
        live=live | {"sensor.levande_temp"}, dead={"sensor.gammal_temp"})
    assert [p for p in props if p["kind"] == "attach_indoor_sensor"] == []


def test_laddbox_i_vila_pa_0w_ar_inte_frusen():
    # Box utan bil visar 0 W i dygn: går inte att skilja från död
    # givare, så frusen påstås aldrig. Unavailable fångas ändå.
    cfg = {"_fuse_in_file": True, "fuse": {"main_fuse_a": 25},
           "chargers": [{"id": "box", "driver": "generic",
                         "entities": {"power_w": "sensor.box_effekt"}}]}
    states = {"sensor.box_effekt": state(0, "W", age_h=72)}
    assert ds.find(cfg, states, indoor_sensors=[], now=NOW) == []
    states = {"sensor.box_effekt": state("unavailable", age_h=72)}
    rows = ds.find(cfg, states, indoor_sensors=[], now=NOW)
    assert len(rows) == 1 and rows[0]["code"] == "unavailable"
