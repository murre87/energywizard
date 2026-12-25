"""Bortaläge 1–2 (idé från larsfrisks fork, AGPL-3.0; koden är vår egen):

1. "Kallt inomhus!"-larmet följer bortaläget: hemma 18 °C, borta sänkt tröskel
   (mål − 2, standard 13 °C) så frostskyddet inte falsklarmar men ett hus på
   väg mot frysning fortfarande larmar. Kallhus-räddningen är tyst borta.
2. Planklocka/plantext/dygnsgraf/HA-kort följer bortaläget: AWAY tills
   uppvärmningen inför hemkomst, AWAY_WARMUP fram till hemkomst, prisplan igen
   efter. Husets bortalägesmål, aldrig hårdkodat 15 i visningen.
"""
from datetime import datetime, timedelta, timezone

import pytest

import away_recovery
import plan_brief
import plan_clock
from gpm import GlobalPriorityManager

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


# --- 1. Larmtröskel -------------------------------------------------------

def test_larmtroskel_hemma_borta():
    assert away_recovery.cold_alert_threshold_c(False) == 18.0
    assert away_recovery.cold_alert_threshold_c(True) == 13.0          # standardmål 15
    assert away_recovery.cold_alert_threshold_c(True, 12.0) == 10.0    # husets mål styr
    assert away_recovery.cold_alert_threshold_c(True, None) == 13.0
    # Emils fall: 16 borta = inget larm, 12 borta = larm, 17 hemma = larm
    assert not 16.0 < away_recovery.cold_alert_threshold_c(True)
    assert 12.0 < away_recovery.cold_alert_threshold_c(True)
    assert 17.0 < away_recovery.cold_alert_threshold_c(False)


def _actions(**extra):
    st = {"now": datetime(2026, 12, 25, 12, 0), "car_ids": [], "indoor_temp": 14.0,
          "indoor_min": 19.0, "indoor_cold_confirmed": True,
          "outdoor_avg_5d": 2.0, "price": 3.6}
    st.update(extra)
    return GlobalPriorityManager().evaluate(st)


@pytest.mark.no_planner_input_guard
def test_kallhus_raddning_tyst_borta_hemkomst_som_forut():
    home = _actions()
    assert any("Kallt inne" in l for l in home["log"])                 # hemma: räddning som förut
    away = _actions(away_mode_active=True)
    assert not any("Kallt inne" in l for l in away["log"])             # borta: tyst
    assert away["pump_target_temp"] == 15.0                            # frostskydd standard
    assert any("frostskyddas (15°C)" in l for l in away["log"])
    custom = _actions(away_mode_active=True, away_target_temp=12.0)
    assert custom["pump_target_temp"] == 12.0                          # husets mål, inte hårdkodat
    warm = _actions(away_mode_active=True, away_recovering=True, away_ramp_target=16.5)
    assert not any("Kallt inne" in l for l in warm["log"])
    assert warm["pump_target_temp"] == 16.5                            # hemkomstvärmen som förut


# --- 2. Planen följer bortaläget ------------------------------------------

def _view(hours=30, target=15.0):
    return away_recovery.view(True, NOW + timedelta(hours=hours), target, 15.0, 21.0, NOW)


def test_plan_mode_at():
    v = _view()
    assert away_recovery.plan_mode_at(NOW, v) == "AWAY"
    assert away_recovery.plan_mode_at(NOW + timedelta(hours=29), v) == "AWAY_WARMUP"
    assert away_recovery.plan_mode_at(NOW + timedelta(hours=30), v) is None   # efter hemkomst: prisplan
    assert away_recovery.plan_mode_at(NOW, None) is None
    assert away_recovery.view(False, NOW + timedelta(hours=5), 15, 15, 21, NOW) is None
    assert away_recovery.view(True, NOW - timedelta(hours=1), 15, 15, 21, NOW) is None  # hemkomst passerad


def _prices(hours=48):
    return [(NOW + timedelta(hours=h), 1.0 + (h % 5) * 0.2) for h in range(hours)]


def _strategy(prices, cheap):
    return {"dynamic_limit": 1.4, "hysteresis": 0.05}


def test_plantext_borta_uppvarmning_prisplan_efter_hemkomst():
    items = plan_brief.heat_items(_prices(), NOW, _strategy, away=_view())
    modes = [i["mode"] for i in items]
    assert modes[0] == "AWAY" and "AWAY_WARMUP" in modes
    assert items[0]["active"] is True
    assert "15 °C" in items[0]["detail"]
    ret = NOW + timedelta(hours=30)
    for i in items:
        if i["mode"] in ("CHEAP", "EXPENSIVE", "COMFORT"):
            assert datetime.fromisoformat(i["start"]) >= ret           # ingen prisvärme före hemkomst
    # Utan hemkomstdatum: bara bortaläge, ingen prisplan alls
    v = away_recovery.view(True, None, 12.0, 12.0, 21.0, NOW)
    items = plan_brief.heat_items(_prices(), NOW, _strategy, away=v)
    assert [i["mode"] for i in items] == ["AWAY"]
    assert "12 °C" in items[0]["detail"]                               # husets mål i texten
    # Hemma: som förut
    items = plan_brief.heat_items(_prices(), NOW, _strategy)
    assert all(i["mode"] in ("CHEAP", "EXPENSIVE", "COMFORT") for i in items)


def test_planklocka_borta():
    out = plan_clock.build(NOW, _prices(30), heat_modes={NOW.replace(minute=0): "CHEAP"},
                           away=away_recovery.view(True, NOW + timedelta(hours=10), 15.0, 20.0, 21.0, NOW))
    heats = [s["heat"] for s in out["slots"]]
    assert heats[0] == "AWAY"
    assert "AWAY_WARMUP" in heats
    after = [s for s in out["slots"]
             if datetime.fromisoformat(s["t"]) >= NOW + timedelta(hours=10)]
    assert after and all(s["heat"] != "AWAY" for s in after)
    out = plan_clock.build(NOW, _prices(30))
    assert all(s["heat"] in (None, "CHEAP", "EXPENSIVE") for s in out["slots"])


def test_ha_kort_borta():
    import ha_card_feed
    pc = {"slots": [{"t": NOW.isoformat(), "price": 1.0, "spot": 0.5, "heat": "AWAY",
                     "sun_w": 0, "ev": {}, "bat_kw": None}],
          "away": {"target_c": 15.0, "return_at": None}}
    state, attrs = ha_card_feed.build({"nodes": [], "why": {}}, pc, now=NOW)
    assert attrs["slots"][0][3] == "A"
    assert attrs["away"]["target_c"] == 15.0
    assert state == "borta"
