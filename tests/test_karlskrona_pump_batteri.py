"""Karlskrona 8741750c (2026-12-28): pump börvärde + batteri SvK.

Huset sparades med ha_entities-pump utan room_target och utan
curve_offset (logg EW-VSSND: "inget rumsbörvärde valt - läser bara,
styr inte") och hembatteri 10-15 kWh med FTW-drivrutinen
50-125k-svk (Solis S6 50-125 kW C&I för SvK FFR/FCR; loggen:
serial number INIT FAIL, registerblocken oläsbara). Ändå såg
utrustningen sparad/klart ut och nästa steg blev skarp styrning.

Här bevisas Karlskrona-formen exakt plus negativa fall: entydigt
rumsbörvärde kopplas i sökningen, tvetydigt/externt kopplas aldrig,
kurvförskjutning ensam fungerar som förut, SvK provas sist och blir
aldrig stark träff utan modellbevis, vanligt Solis föreslås först,
och äkta C&I-modell bevisad av enheten själv får fortfarande SvK.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import funnel  # noqa: E402
import ftw_discovery as fd  # noqa: E402
import onboarding_status  # noqa: E402
import verification  # noqa: E402
from discovery import _nibe_bt_entities, _nibe_control_note  # noqa: E402

# Karlskrona-formen: allt annat på plats, pump utan börvärde och
# hembatteri med C&I/SvK-drivrutin i samarbete.
KARLSKRONA = {
    "heat_pump": {"enabled": True, "driver": "ha_entities",
                  "entities": {"indoor_temp": "sensor.bt50",
                               "outdoor_temp": "sensor.bt1",
                               "forward_temp": "sensor.bt2"}},
    "battery": {"enabled": True, "driver": "ftw", "control": "samarbete",
                "capacity_kwh": 12,
                "ftw": {"driver": "50-125k-svk", "host": "192.0.2.5",
                        "port": 502, "unit_id": 1}},
    "power_meter": {"driver": "tibber_pulse"},
    "_fuse_in_file": True,
    "evs": [{"name": "Renault Zoe"}, {"name": "Volvo XC60"}],
}


def _ent(e, n, dc=None, u=None):
    return {"e": e, "n": n, "dc": dc, "u": u, "d": "dev", "m": "NIBE"}


NIBE_BASE = [
    _ent("sensor.f730_bt1", "Outdoor temperature (BT1)", "temperature", "°C"),
    _ent("sensor.f730_bt2", "Supply line (BT2)", "temperature", "°C"),
    _ent("sensor.f730_bt50", "Room temperature (BT50)", "temperature", "°C"),
]


def test_missing_namnger_pumpborvarde_och_batteridrivrutin():
    rows = onboarding_status.missing(KARLSKRONA, {}, has_indoor=True)
    assert {"id": "pumpborvarde", "blocking": True} in rows
    assert {"id": "batteridrivrutin", "blocking": False} in rows
    assert onboarding_status.pump_setpoint_missing(KARLSKRONA)
    assert onboarding_status.battery_driver_mismatch(KARLSKRONA)


def test_next_step_pumpborvarde_fore_turn_sharp():
    step = onboarding_status.next_step(KARLSKRONA, {"shadow_mode": True})
    assert step == {"id": "connect_pump_setpoint"}


def test_pump_med_borvarde_eller_kurva_ar_orord():
    for ents in ({"room_target": "number.rum"},
                 {"curve_offset": "number.offset_47011"}):
        cfg = {**KARLSKRONA,
               "heat_pump": {"enabled": True, "driver": "ha_entities",
                             "entities": ents}}
        assert not onboarding_status.pump_setpoint_missing(cfg)
        ids = [m["id"] for m in onboarding_status.missing(
            cfg, {}, has_indoor=True)]
        assert "pumpborvarde" not in ids


def test_akta_ci_batteri_jagas_inte():
    cfg = {**KARLSKRONA,
           "battery": {**KARLSKRONA["battery"], "capacity_kwh": 261}}
    assert not onboarding_status.battery_driver_mismatch(cfg)


def test_funnel_raknar_inte_lasbar_pump_eller_samarbete_batteri():
    cfg = {k: v for k, v in KARLSKRONA.items() if k != "evs"}
    assert not funnel.has_controllable(cfg)
    cfg["heat_pump"] = {"enabled": True, "driver": "ha_entities",
                        "entities": {"curve_offset": "number.o"}}
    assert funnel.has_controllable(cfg)


def test_verifieringen_sager_laser_bara_och_fel_drivrutin():
    items = verification.build_items(KARLSKRONA, {})
    pump = next(i for i in items if i["id"] == "varmepump")
    assert pump["warn"] and pump["blocking"]
    assert "kan inte styras" in pump["desc"]
    assert "läses bara" in pump["confirmed_as"]
    bat = next(i for i in items if i["id"] == "batteri")
    assert bat["warn"] and "SvK" in bat["desc"]


def test_sokningen_kopplar_47398_rumsborvarde():
    ents = NIBE_BASE + [
        _ent("number.f730_room_setpoint_47398", "Room setpoint (47398)")]
    got = _nibe_bt_entities(ents)
    assert got["room_target"] == "number.f730_room_setpoint_47398"
    assert "rumsbörvärde" in _nibe_control_note(got)


def test_sokningen_kopplar_namngivet_rumsborvarde_och_climate():
    ents = NIBE_BASE + [_ent("number.rumsborvarde", "Rumsbörvärde")]
    assert _nibe_bt_entities(ents)["room_target"] == "number.rumsborvarde"
    ents = NIBE_BASE + [_ent("climate.f730_heating", "F730 Heating")]
    assert _nibe_bt_entities(ents)["room_target"] == "climate.f730_heating"


def test_extern_givaringang_och_varmvatten_skrivs_aldrig():
    ents = NIBE_BASE + [
        _ent("number.room_temp_external", "Room temperature external"),
        _ent("number.hot_water_setpoint", "Hot water room setpoint"),
        _ent("climate.varmvatten", "Varmvatten"),
    ]
    got = _nibe_bt_entities(ents)
    assert "room_target" not in got
    assert "bara läsas" in _nibe_control_note(got)


def test_kurvforskjutning_ensam_fungerar_som_forut():
    ents = NIBE_BASE + [
        _ent("number.f730_heating_offset_47011",
             "Heating offset climate system 1")]
    got = _nibe_bt_entities(ents)
    assert got["curve_offset"] == "number.f730_heating_offset_47011"
    assert "room_target" not in got
    assert "kurvförskjutning" in _nibe_control_note(got)


def _meta(driver, **kw):
    base = {"driver": driver, "name": driver, "manufacturer": "Solis",
            "protocol": "modbus", "capabilities": ["battery"],
            "port": 502, "unit_id": 1, "setup_hint": "",
            "verification": "experimental", "description": "",
            "tested_models": [], "not_testable": None}
    base.update(kw)
    return base


def test_svk_provas_sist_for_vanlig_solis():
    metas = [_meta("50-125k-svk",
                   tested_models=["S6-GC3P50K", "S6-GC3P100K"]),
             _meta("solis_string"), _meta("solis")]
    ordered = [m["driver"] for m in fd.order_drivers(metas, ["Solis"])]
    assert ordered == ["solis", "solis_string", "50-125k-svk"]


def test_svk_namngiven_modell_far_provas_forst():
    metas = [_meta("50-125k-svk", tested_models=["S6-GC3P100K"]),
             _meta("solis")]
    ordered = [m["driver"] for m in fd.order_drivers(
        metas, ["Solis S6-GC3P100K"])]
    assert ordered[0] == "50-125k-svk"


def test_svk_utan_modellbevis_ar_aldrig_stark():
    meta = _meta("50-125k-svk", tested_models=["S6-GC3P100K"])
    emits = {"battery": {"soc": 62, "w": 800}}
    scored = fd.score_emits(emits, meta, {"make": "Solis",
                                          "model": "S6-EH3P10K"})
    assert not scored["strong"] and scored["score"] <= 44
    scored = fd.score_emits(emits, meta, {"make": "Solis"})
    assert not scored["strong"]


def test_svk_med_bevisad_ci_modell_far_stark_traff():
    meta = _meta("50-125k-svk", tested_models=["S6-GC3P100K"])
    scored = fd.score_emits({"battery": {"soc": 62, "w": 800}}, meta,
                            {"make": "Solis", "model": "S6-GC3P100K"})
    assert scored["strong"]


def test_vanlig_solis_stark_som_forut():
    meta = _meta("solis", manufacturer="Ginlong Solis",
                 capabilities=["pv", "battery", "meter"])
    scored = fd.score_emits(
        {"pv": {"w": -2500}, "battery": {"soc": 71, "w": -300}},
        meta, {"make": "Solis", "model": "S6-EH3P10K"})
    assert scored["strong"]


def test_katalogen_laser_tested_models():
    by = {m["driver"]: m for m in fd.catalog()}
    assert "S6-GC3P50K" in by["50-125k-svk"]["tested_models"]
    assert fd.is_ci_svk_driver("50-125k-svk")
    assert fd.is_ci_svk_driver("konja-261-svk")
    assert not fd.is_ci_svk_driver("deye-svk")
    assert not fd.is_ci_svk_driver("solis")
