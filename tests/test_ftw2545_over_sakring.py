"""FTW srcfl/ftw#2545-mönstret: laddning över huvudsäkringen.

Scenario: 21 A huvudsäkring, 32 A laddare, 18 kWp sol. Nettotaket fasvis
(fuse_guard.ev_cap_a) räknar redan in solen (-11 A export/fas ger starttak
32 A), men plan/sol höll bilen <=21/<=16 A med bruttotak - och en order
över säkringen är bara säker om laddaren själv faller tillbaka till en
ström säkringen tål när styrningen dör. Därför grinden: explicit max_a +
verifierad fallback (fallback_a <= säkring - marginal) + färsk fasvis
mätdata, annars exakt dagens tak och en ärlig förklaring.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import fuse_guard
from fuse_guard import FuseThermalModel, fast_trip_limits

FUSE = 21
GATED = {"name": "Bil", "max_a": 32, "phases": "3", "max_a_explicit": True,
         "fallback_a": 16, "fallback_verified": True}
UNGATED = {"name": "Bil", "max_a": 32, "phases": "3", "max_a_explicit": True,
           "fallback_a": None, "fallback_verified": False}


# ---------- grinden ----------

def test_grinden_kraver_allt():
    assert fuse_guard.over_fuse_gate(GATED, FUSE, 0.0, True) == (True, "ok")
    assert fuse_guard.over_fuse_gate({**GATED, "max_a_explicit": False}, FUSE)[1] == "max_a_not_explicit"
    assert fuse_guard.over_fuse_gate({**GATED, "fallback_verified": False}, FUSE)[1] == "fallback_not_verified"
    assert fuse_guard.over_fuse_gate({**GATED, "fallback_a": None}, FUSE)[1] == "fallback_missing"
    assert fuse_guard.over_fuse_gate({**GATED, "fallback_a": 22}, FUSE)[1] == "fallback_over_fuse"
    # fallback exakt på säkringen minus marginal är ok, över är det inte
    assert fuse_guard.over_fuse_gate({**GATED, "fallback_a": 20}, FUSE, 1.0)[0]
    assert not fuse_guard.over_fuse_gate({**GATED, "fallback_a": 21}, FUSE, 1.0)[0]
    assert fuse_guard.over_fuse_gate(GATED, FUSE, 0.0, meter_fresh=False)[1] == "meter_stale"


def test_tak_per_bil_med_och_utan_grind():
    assert fuse_guard.per_car_ceiling_a(GATED, FUSE, 0.0, True) == 32
    assert fuse_guard.per_car_ceiling_a(UNGATED, FUSE, 0.0, True) == 21   # dagens tak
    assert fuse_guard.per_car_ceiling_a(GATED, FUSE, 0.0, False) == 21    # stale: aldrig över
    assert fuse_guard.per_car_ceiling_a({"max_a": 16}, 25) == 16


def test_forklaring_bara_nar_taket_binder():
    assert "fallback" in fuse_guard.over_fuse_explanation(UNGATED, FUSE)
    assert fuse_guard.over_fuse_explanation(GATED, FUSE, 0.0, True) == ""
    assert fuse_guard.over_fuse_explanation({"max_a": 16}, 25) == ""     # vanlig box: ingen varning
    assert "elmätaren" in fuse_guard.over_fuse_explanation(GATED, FUSE, 0.0, False)


def test_explicit_max_a_ur_installationen():
    import house_config
    base = {"evs": [{"id": "bil", "charger": {"id": "box", "phases": 3,
                                              "fallback_a": 16, "fallback_verified": True}}]}
    spec = house_config.car_specs(base)["bil"]
    assert spec["max_a"] == 16 and spec["max_a_explicit"] is False       # default räcker aldrig
    assert not fuse_guard.over_fuse_gate(spec, FUSE)[0]
    base["evs"][0]["charger"]["max_a"] = 32
    spec = house_config.car_specs(base)["bil"]
    assert spec["max_a_explicit"] is True and fuse_guard.over_fuse_gate(spec, FUSE)[0]


# ---------- nettotaket + bortfall ----------

def test_starttak_32_vid_export_11_per_fas():
    m = FuseThermalModel()
    m.update([-11, -11, -11], ts=1000.0)
    assert m.ev_cap_a(FUSE, [0, 0, 0], ts=1000.0) == 32


def test_sol_bortfall_fast_trip_32_till_21():
    m = FuseThermalModel()
    m.update([-11, -11, -11], ts=1000.0)
    assert m.ev_cap_a(FUSE, [0, 0, 0], ts=1000.0) == 32
    # solen försvinner, bilen drar 32 A: import 32 A > 1,2 x 21 -> nödbroms
    m.update([32, 32, 32], ts=1010.0)
    assert fast_trip_limits(m, FUSE, {"bil": 32}, ts=1010.0) == {"bil": 21}
    assert m.ev_cap_a(FUSE, [32, 32, 32], ts=1010.0) == 21


def test_fasvis_obalans_varsta_fasen_styr():
    m = FuseThermalModel()
    m.update([-20, -20, 10], ts=1000.0)   # två faser exporterar, en importerar
    assert m.ev_cap_a(FUSE, [0, 0, 0], ts=1000.0) == 11


def test_stale_matare_aldrig_over_sakringen():
    m = FuseThermalModel()
    m.update([-11, -11, -11], ts=1000.0)
    assert m.ev_cap_a(FUSE, [0, 0, 0], ts=1000.0 + 3600) is None
    assert fuse_guard.stale_ev_cap_a(FUSE, 1.0) <= 10
    assert fuse_guard.per_car_ceiling_a(GATED, FUSE, 0.0, meter_fresh=False) == FUSE


# ---------- slutklampen (alla vägar) ----------

def test_slutklamp_per_bil_och_summa():
    ceilings = {"a": 32, "b": 21}
    # force/gäst/GR/plan/sol: samma klamp oavsett väg hit
    out = fuse_guard.clamp_ev_limits_gated({"a": 32, "b": 32}, 58, ceilings)
    assert out == {"a": 32, "b": 21}
    # summan mot nettotaket: två grindade bilar delar 32 A
    out = fuse_guard.clamp_ev_limits_gated({"a": 32, "b": 32}, 32, {"a": 32, "b": 32})
    assert sum(out.values()) <= 32
    # stale-tak 10 A binder summan även för grindad bil
    out = fuse_guard.clamp_ev_limits_gated({"a": 32}, 10, {"a": 32})
    assert out["a"] <= 10


def test_switch_only_over_sakringen_kraver_grind():
    # 32 A switch-only på 21 A säkring, nettotak 32 just nu: utan grind nej
    assert fuse_guard.switch_only_decision(32, 32, fuse_a=FUSE) == (False, "over_fuse_gate")
    assert fuse_guard.switch_only_decision(32, 32, fuse_a=FUSE, over_fuse_allowed=True) == (True, "fits")
    # egen lastbalansering med nätgräns under säkringen är fortfarande ett undantag
    assert fuse_guard.switch_only_decision(32, 10, own_load_balancing=True,
                                           grid_limit_a=20, fuse_a=FUSE) == (True, "own_load_balancing")
    # inom säkringen: som förut
    assert fuse_guard.switch_only_decision(16, 20, fuse_a=FUSE) == (True, "fits")


# ---------- gpm: solladdning ----------

def _solar_state(spec, **extra):
    now = datetime(2026, 7, 4, 12, 0, tzinfo=timezone.utc)
    st = {"now": now, "current_price": 0.3, "all_prices": [0.3] * 24,
          "avg_net_w": -24000, "house_load_a": 2, "ev_actual_a": 0,
          "max_fuse_a": FUSE, "ev_fuse_cap_a": 32, "ev_fuse_cap_fresh": True,
          "car_ids": ["bil"], "car_specs": {"bil": spec},
          "bil_soc": 50, "bil_connected": True, "bil_phases": "ThreePhase"}
    st.update(extra)
    return st


def _engine():
    from unittest.mock import patch
    from gpm import GlobalPriorityManager
    with patch.object(GlobalPriorityManager, "_restore_compressor_lock", lambda self: None):
        return GlobalPriorityManager()


def test_gpm_sol_32a_med_grind():
    a = _engine().evaluate(_solar_state(GATED))
    assert a["bil_limit_a"] == 32, a["log"]


def test_gpm_sol_16a_utan_grind_som_idag_med_forklaring():
    a = _engine().evaluate(_solar_state(UNGATED))
    assert a["bil_limit_a"] == 16, a["log"]
    assert any("fallback" in line for line in a["log"]), a["log"]


def test_gpm_sol_stale_matare_stanger_grinden():
    # Utan färsk mätdata öppnas aldrig grinden: solladdningen hålls vid
    # dagens 16 A-tak i gpm, och slutklampen i main skär summan till
    # stale-taket (<=10 A) innan någon order skickas.
    a = _engine().evaluate(_solar_state(GATED, ev_fuse_cap_fresh=False, ev_fuse_cap_a=10))
    assert a["bil_limit_a"] == 16, a["log"]
    clamped = fuse_guard.clamp_ev_limits_gated(
        {"bil": a["bil_limit_a"]}, 10,
        {"bil": fuse_guard.per_car_ceiling_a(GATED, FUSE, 0.0, meter_fresh=False)})
    assert clamped["bil"] <= 10


def test_gpm_sol_lastside_tak_galler_alltid():
    a = _engine().evaluate(_solar_state(GATED, ev_load_cap_a=10))
    assert a["bil_limit_a"] == 10, a["log"]


def test_gpm_sol_nettottak_galler_vid_export():
    # Export > 500 W tog förut bort nätsidans tak helt (hela säkringen);
    # nu gäller det fasvisa nettotaket alltid.
    a = _engine().evaluate(_solar_state(GATED, ev_fuse_cap_a=11))
    assert a["bil_limit_a"] == 11, a["log"]


# ---------- decisions: laddplanen ----------

def _plan_max_kw(db, monkeypatch, spec):
    import zoneinfo
    import decisions
    from test_simulering import fyll_databas
    SWE = zoneinfo.ZoneInfo("Europe/Stockholm")
    start = datetime(2026, 7, 4, 8, 0, tzinfo=timezone.utc)   # 10:00 svensk sommartid
    with db.cursor() as cur:
        cur.execute("DELETE FROM elpriser")
        t = start
        while t < start + timedelta(hours=30):
            cur.execute("INSERT INTO elpriser (time_start, sek_per_kwh) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                        (t, 0.50))
            t += timedelta(minutes=15)
    fyll_databas(db, start - timedelta(hours=1), 30)
    monkeypatch.setattr(decisions, "safe_get_smart_solar_w", lambda cloud, dt: 18000.0)
    nu = start.astimezone(SWE).replace(tzinfo=None)
    dag = {"enabled": True, "target_time": "07:00", "target_soc": 90}
    schema = {"bil": {d: dict(dag) for d in range(7)}}
    plan = decisions.calculate_ev_charge_plan(
        nu, schema,
        {"bil_soc": 20.0, "bil_plugged_in": True, "bil_phases": "Three phases",
         "car_ids": ["bil"], "car_specs": {"bil": {**spec, "battery_kwh": 75}},
         "has_solar": True},
        {"peak_shaving_enabled": False, "fuse_size_a": FUSE})
    assert not plan.empty
    return float(plan["bil_kw"].max())


def test_plan_over_sakringen_bara_med_grind_och_sol(smartbox, db, monkeypatch):
    # 32 A 3-fas = 22,08 kW; 21 A = 14,49 kW. Solprognos 18 kW täcker överskottet.
    assert _plan_max_kw(db, monkeypatch, GATED) > FUSE * 0.69
    assert _plan_max_kw(db, monkeypatch, UNGATED) <= FUSE * 0.69 + 1e-9
