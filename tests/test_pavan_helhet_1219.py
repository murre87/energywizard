"""Pavan-helheten (Perth) 2026-12-19: alla fel ur logg EW-XHJ8H i en profil.

Emil: "Du måste lösa allt. Så inte nya kommer hela tiden." Den här profilen
är regressionsskyddet: Zeekr via HA, Fox-laddbox via OCPP (offline efter
omstart), ingen värmepump, 37 °C ute. Varje deltest motsvarar ett verkligt
fel användaren såg.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import entity_health
import pump_write_guard
import system_check
import system_test

PERTH_CFG = {
    "heat_pump": {"enabled": False},
    "evs": [{"id": "zeekr", "name": "Zeekr 7X", "driver": "generic_ev",
             "battery_kwh": 100,
             "entities": {"soc": "sensor.zeekr_battery_level"},
             "charger": {"id": "fox-addbox", "driver": "ocpp"}}],
    "fuse": {"main_fuse_a": 63},
    "_fuse_in_file": True,
}


def test_perth_ingen_varmepump_ingen_maltemp():
    guard = pump_write_guard.PumpWriteGuard()
    # 22 °C-målet i 37 °C Perth ska aldrig ens försökas utan pump.
    assert guard.should_attempt(220, 0.0, has_pump=False) is False


def test_perth_offline_laddbox_varnar_med_atgard_och_helar():
    health = entity_health.collect(PERTH_CFG, {}, ocpp_stations=[])
    rows = [h for h in health if h["type"] == "laddbox"]
    assert rows and rows[0]["status"] == "warn"
    assert "offline" in rows[0]["messages"][0]
    health = entity_health.collect(
        PERTH_CFG, {}, ocpp_stations=[{"id": "fox-addbox", "connected": True}])
    rows = [h for h in health if h["type"] == "laddbox"]
    assert rows and rows[0]["status"] == "ok"


def test_perth_systemtest_offline_ar_inte_ingen_bil():
    class Clock:
        def __init__(self):
            self.t = 0.0

        def __call__(self):
            return self.t

        def sleep(self, s):
            self.t += s

    c = Clock()
    sent = []
    row = system_test.run_charger_test(
        "charger:fox-addbox", "Laddbox (Zeekr 7X)",
        lambda: {"status": "offline", "current_a": None, "connected": False},
        lambda a: sent.append(a) or True, lambda s: False,
        lambda v: None, lambda: None, c.sleep, c)
    assert row["ok"] is None and "offline" in row["note"] and sent == []


def test_perth_driverlasning_offline_ar_fel():
    group = system_check.driver_rows(
        "Laddbox (Zeekr 7X), drivrutinens läsning",
        {"status": "offline", "current_a": None, "power_kw": None},
        [("status", "Status"), ("current_a", "Ström"), ("power_kw", "Effekt")])
    assert group["worst"] == system_check.FAIL


def _gpm(**kw):
    from datetime import datetime
    from gpm import GlobalPriorityManager
    st = {"now": datetime(2026, 12, 19, 21, 40), "car_ids": [],
          "indoor_temp": None, "indoor_min": 19.0, "indoor_max": 22.5,
          "temp_cheap": 22.0, "temp_expensive": 20.0,
          "current_price": 0.33, "dynamic_limit": 0.5, "hysteresis": 0.05,
          "outdoor_avg_5d": None, "outdoor_temp": 37.0, **kw}
    return GlobalPriorityManager().evaluate(st)


def test_perth_gpm_ingen_pump_ingen_varmebestallning():
    a = _gpm(has_heat_pump=False)
    assert a["pump_target_temp"] is None
    assert a["water_target_temp"] is None
    assert not [l for l in a["log"] if "Prio 5" in l]


def test_perth_gpm_37_grader_ingen_varme_aven_med_pump():
    # AC sparad som värmepump får ingen 22 °C-beställning i 37 °C.
    a = _gpm(has_heat_pump=True)
    assert a["pump_target_temp"] is None


def test_svensk_vinter_opaverkad():
    a = _gpm(has_heat_pump=True, outdoor_temp=-5.0, outdoor_avg_5d=-2.0,
             indoor_temp=21.0)
    assert a["pump_target_temp"] is not None


def test_okant_ute_utan_varmebevis_ar_inte_sommar():
    a = _gpm(has_heat_pump=True, outdoor_temp=None, outdoor_forecast=None,
             indoor_temp=21.0)
    assert a["pump_target_temp"] is not None
