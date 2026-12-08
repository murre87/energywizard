"""Granskningen 2026-12-08 (Emil: rätta alla).

1) Kompressorlåset (Prio 8) låser LÄGET mot kortcykling, men skriver inte längre över börvärdet när läget är detsamma,
   och släpper för bortaläge, sommarläge, överhettningsskydd och kallhus-räddning.
2) Kallhus-räddningen (Prio 5) går via snabbrampen och kapacitetstaket (Emil valde "Snabbramp + kapacitetstak")."""
import os
import sys
from datetime import datetime, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager

T0 = datetime(2026, 12, 8, 3, 0)


def state(minutes=0, **kw):
    st = {"now": T0 + timedelta(minutes=minutes), "car_ids": [], "indoor_temp": 20.5, "indoor_min": 19.0, "indoor_max": 22.5,
          "temp_cheap": 22.0, "temp_expensive": 20.0, "current_price": 0.2, "dynamic_limit": 1.0, "hysteresis": 0.1,
          "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0}
    st.update(kw)
    return st


def locked_cheap():
    """Billig el: läget byts till CHEAP och låses i 60 min."""
    g = GlobalPriorityManager()
    a = g.evaluate(state())
    assert a["pump_mode"] == "CHEAP" and g.current_pump_mode == "CHEAP" and g.pump_mode_lock_until is not None
    return g


def test_prisbyte_under_laset_haller_lage_och_borvarde_som_forut():
    g = locked_cheap()
    a = g.evaluate(state(10, current_price=2.0))
    assert a["pump_mode"] == "CHEAP" and a["pump_target_temp"] == 22.0
    assert any("Låst i läge CHEAP" in l and "börvärde 22.0" in l for l in a["log"])


def test_bortalaget_vinner_over_laset():
    g = locked_cheap()
    a = g.evaluate(state(10, away_mode_active=True))
    assert a["pump_mode"] == "EXPENSIVE" and a["pump_target_temp"] == 15.0
    assert any("Låset släpper för bortaläget" in l for l in a["log"])
    assert g.current_pump_mode == "EXPENSIVE"


def test_overhettningsskyddet_vinner_over_laset():
    g = locked_cheap()
    a = g.evaluate(state(10, indoor_temp=23.0))
    assert a["pump_mode"] == "EXPENSIVE" and a["pump_target_temp"] < 20.0
    assert any("Låset släpper för överhettningsskyddet" in l for l in a["log"])


def test_sommarlaget_vinner_over_laset():
    g = locked_cheap()
    a = g.evaluate(state(10, outdoor_avg_5d=18.0))
    assert a["pump_mode"] == "EXPENSIVE"
    assert any("Låset släpper för sommarläget" in l for l in a["log"])


def test_kallhus_raddningen_vinner_over_laset_i_sparlage():
    g = locked_cheap()
    g.evaluate(state(61, current_price=2.0))                        # låset ute, dyrt: EXPENSIVE, låst 45 min
    assert g.current_pump_mode == "EXPENSIVE"
    a = g.evaluate(state(70, current_price=2.0, indoor_temp=18.5))
    assert a["pump_mode"] == "CHEAP" and a["pump_target_temp"] == 22.0
    assert any("Låset släpper för kallhus-räddningen" in l for l in a["log"])


def test_samma_lage_under_laset_behaller_reglernas_borvarde():
    """Förvärmning/solsänkning i CHEAP: låset skrev förut tillbaka temp_cheap. Nu står regelns börvärde kvar."""
    g = locked_cheap()
    a = g.evaluate(state(10, sun_day={"sunny": True, "kwh": 20}))
    assert a["pump_mode"] == "CHEAP" and a["pump_target_temp"] == 21.5
    assert not any("börvärde 22.0" in l for l in a["log"] if "Prio 8" in l)


def test_raddningen_rampar_snabbt_med_ramp_installd():
    g = GlobalPriorityManager()
    kw = dict(indoor_temp=18.5, heat_ramp_minutes=15, heat_ramp_step=1.0, pump_setpoint=17.0)
    a = g.evaluate(state(0, **kw))
    assert a["pump_target_temp"] == 19.0                            # 17 + 2 (snabbsteg), inte direkt 22
    assert any("Snabbramp" in l for l in a["log"])
    assert g.evaluate(state(5, **kw))["pump_target_temp"] == 19.0   # inte dags än
    assert g.evaluate(state(15, **kw))["pump_target_temp"] == 21.0
    assert g.evaluate(state(30, **kw))["pump_target_temp"] == 22.0  # framme vid temp_cheap


def test_raddningen_aldrig_under_indoor_min():
    g = GlobalPriorityManager()
    a = g.evaluate(state(0, indoor_temp=18.5, heat_ramp_minutes=15, heat_ramp_step=1.0, pump_setpoint=15.0))
    assert a["pump_target_temp"] == 19.0                            # 15 + 2 = 17 lyfts till indoor_min


def test_raddningen_respekterar_kapacitetstaket_nar_elen_kostar():
    a = GlobalPriorityManager().evaluate(state(0, indoor_temp=18.5, heat_cap_sp=20.0))
    assert a["pump_target_temp"] == 20.0 and any("Kapacitetstak" in l for l in a["log"])


def test_kapacitetstaket_galler_inte_vid_minuspris():
    a = GlobalPriorityManager().evaluate(state(0, indoor_temp=18.5, heat_cap_sp=20.0, current_price=-0.1))
    assert a["pump_target_temp"] == 22.0


def test_utan_ramp_och_tak_som_forut():
    a = GlobalPriorityManager().evaluate(state(0, indoor_temp=18.5))
    assert a["pump_mode"] == "CHEAP" and a["pump_target_temp"] == 22.0
