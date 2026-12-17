"""Nattloop varv 12 del A: Antons Kia, planerarens 500 och diff.

Läge 01:05 CET 2026-12-17: Easee ready_to_charge, 0 kW sedan 20:47,
SOC saknas, inget sparat completed-bevis (completed sågs 20:48-21:00
före persistensen fanns - historik är inte bevis i motorn, och ingen
seed får låtsas vara det). Ändå sa UI/logg "Laddar enligt schema 16A"
samtidigt som ev_power_kw var 0, stall-vakten tvingade turn_on var
~9:e minut (58 gånger) utan att 25-minuterslarmet någonsin nåddes,
och molnplanerarens HTTP 500 loggades som "(skugga)" utan svarskropp.
"""
import os
import sys
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import pytest

import ev_stall
import planner_bridge
from gpm import GlobalPriorityManager


def _engine():
    with patch.object(GlobalPriorityManager, "_restore_compressor_lock", lambda self: None):
        return GlobalPriorityManager()


def _kia_state(ev_power_kw, soc=None, completed=False):
    import pandas as pd
    now = datetime(2026, 12, 17, 1, 2, tzinfo=timezone.utc)
    slot = now.replace(minute=0, tzinfo=None)
    plan = pd.DataFrame([{"t_slot": slot, "kia_optima_kw": 3.3}])
    return {"now": now, "current_price": 1.10, "all_prices": [1.10] * 24,
            "dynamic_limit": 1.46, "hysteresis": 0.1, "avg_net_w": 3000,
            "house_load_a": 5, "ev_actual_a": 0, "ev_power_kw": ev_power_kw,
            "max_fuse_a": 25, "ev_plan": plan, "car_ids": ["kia_optima"],
            "car_specs": {"kia_optima": {"name": "Kia Optima SW PHEV 2019",
                                         "max_a": 16, "phases": "1", "max_charge_kw": 3.3}},
            "kia_optima_soc": soc, "kia_optima_connected": True,
            "kia_optima_charge_completed": completed, "kia_optima_prio": 1,
            "indoor_temp": 20.5, "indoor_min": 19.0, "indoor_max": 23.0,
            "outdoor_avg_5d": 0.0, "spa_temp": 10.0, "spa_max_temp": 10.0,
            "spa_normal_temp": 10.0, "spa_low_temp": 10.0, "has_spa": True}


# --- Texten får inte påstå laddning vid 0 kW --------------------------------

@pytest.mark.no_planner_input_guard
def test_gpm_sager_laddfonster_inte_laddar_vid_0kw_utan_soc():
    a = _engine().evaluate(_kia_state(ev_power_kw=0.0))
    ev = [l for l in a["log"] if "Prio 3 (EV Plan)" in l]
    assert ev and "Laddfönster enligt schema" in ev[0]
    assert "drar ingen ström just nu (SOC saknas, kan vara full)" in ev[0]
    assert "Laddar enligt schema" not in " ".join(a["log"])
    # Utan completed-bevis beställs fortfarande ström: vi påstår inte full.
    assert a["kia_optima_limit_a"] >= 6


@pytest.mark.no_planner_input_guard
def test_gpm_sager_laddar_nar_bilen_verkligen_drar():
    a = _engine().evaluate(_kia_state(ev_power_kw=3.3, soc=40))
    assert any("Laddar enligt schema" in l for l in a["log"])


@pytest.mark.no_planner_input_guard
def test_gpm_fulladdad_utan_soc_ar_inte_none_procent():
    a = _engine().evaluate(_kia_state(ev_power_kw=0.0, completed=True))
    assert "None%" not in " ".join(a["log"])
    assert any("klar enligt laddboxen, SOC saknas" in l for l in a["log"])
    assert a["kia_optima_limit_a"] == 0


def test_remote_text_arlig_vid_0kw_utan_completed():
    actions = {"kia_optima_limit_a": 16, "spa_target": 10.0, "log": [
        "🚗 Prio 3 (EV Plan): Laddar enligt schema. Husets säkring tillåter 20A. Sätter Kia: 16A.",
        "🛁 Prio 4 (SPA): Elbil laddas och el köps från nätet. Blockerar spabadsvärme för att skydda effekttaket.",
    ]}
    state = {"car_ids": ["kia_optima"], "kia_optima_charge_completed": False,
             "kia_optima_soc": None, "ev_power_kw": 0.0}
    out = planner_bridge.honest_remote(actions, state)
    assert "Laddfönster enligt schema, men bilen drar ingen ström just nu (SOC saknas, kan vara full)" in out["log"][0]
    assert "Elbil laddas" not in " ".join(out["log"])
    # Inget completed-bevis: ordern står kvar, spa-målet höjs aldrig här.
    assert out["kia_optima_limit_a"] == 16 and out["spa_target"] == 10.0


def test_remote_text_orord_nar_bilen_drar():
    actions = {"kia_optima_limit_a": 16, "log": [
        "🚗 Prio 3 (EV Plan): Laddar enligt schema. Husets säkring tillåter 20A. Sätter Kia: 16A."]}
    state = {"car_ids": ["kia_optima"], "kia_optima_charge_completed": False,
             "kia_optima_soc": None, "ev_power_kw": 3.3}
    out = planner_bridge.honest_remote(actions, state)
    assert "Laddar enligt schema" in out["log"][0]


# --- Stall-vakten: backoff och larm som faktiskt nås -------------------------

def test_stall_backoff_och_larm():
    w = ev_stall.StallWatch()
    t0 = 1_000_000.0
    assert w.check(t0) == (False, False)
    assert w.check(t0 + 7 * 60) == (False, False)
    assert w.check(t0 + 8 * 60) == (True, False)      # första turn_on
    assert w.check(t0 + 9 * 60) == (False, False)     # inte var 9:e minut
    assert w.check(t0 + 22 * 60) == (False, False)
    assert w.check(t0 + 23 * 60) == (True, False)     # 15 min efter förra
    assert w.check(t0 + 25 * 60) == (False, True)     # larm en gång vid 25
    assert w.check(t0 + 26 * 60) == (False, False)
    assert w.check(t0 + 38 * 60) == (True, False)
    w.reset()
    assert w.check(t0 + 100 * 60) == (False, False)   # ny episod börjar om


# --- Planeraren: feltext med kropp och rätt läge -----------------------------

def test_http_feltext_innehaller_svarskropp():
    import io
    import urllib.error
    e = urllib.error.HTTPError("https://x/decide", 500, "err", {},
                               io.BytesIO(b'{"detail":"boom in planner"}'))
    assert planner_bridge._http_error_text(e) == 'HTTPError: HTTP 500: {"detail":"boom in planner"}'


def test_fellogg_namnger_laget_inte_skugga():
    said = []
    b = planner_bridge.Bridge(mode="remote", url="https://example.invalid/planner",
                              token="x", spawn=False, echo=said.append)
    b._error("HTTPError: HTTP 500: boom")
    assert said and said[0].startswith("⚠️ Planerare (remote): HTTPError: HTTP 500")
