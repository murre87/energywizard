"""Nattloop varv 20: Antons spa max 10 °C får aldrig lämna eco/low.

2026-12-17 04:38 CET: säkringen gav bilen 0 A, GPM föll till normaldrift
med spa_normal_temp = spa_low_temp = spa_max_temp = 10 °C och skickade
Eco False + mål 10 °C. Balboa-drivern satte high-range, HA avvisade
börvärdet (high-range accepterar 26,5–40 °C) — och high-lägets gamla
börvärde hade kunnat värma badet över max 10 innan eco återställdes
minuten efter. Ett mål på/under eco-golvet ska alltid vara eco.
"""
import os
import sys
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import pytest

from gpm import GlobalPriorityManager


def _engine():
    with patch.object(GlobalPriorityManager, "_restore_compressor_lock", lambda self: None):
        return GlobalPriorityManager()


def _anton_state(**over):
    state = {"now": datetime(2026, 12, 17, 3, 38, tzinfo=timezone.utc),
             "current_price": 1.20, "all_prices": [1.20] * 24,
             "dynamic_limit": 1.46, "hysteresis": 0.1, "avg_net_w": 3000,
             "house_load_a": 5, "ev_actual_a": 0, "ev_power_kw": 0.0,
             "max_fuse_a": 25, "car_ids": [],
             "indoor_temp": 20.5, "indoor_min": 19.0, "indoor_max": 23.0,
             "outdoor_avg_5d": 0.0, "spa_temp": 10.0, "spa_max_temp": 10.0,
             "spa_normal_temp": 10.0, "spa_low_temp": 10.0, "has_spa": True}
    state.update(over)
    return state


@pytest.mark.no_planner_input_guard
def test_spa_max10_normaldrift_stannar_i_eco():
    a = _engine().evaluate(_anton_state())
    assert a["spa_target"] == 10.0
    assert a["spa_eco"] is True


@pytest.mark.no_planner_input_guard
def test_spa_mal_under_eco_golv_ar_alltid_eco():
    # Minuspris värmer mot spa_max; är max = eco-golvet (10) ska det
    # ändå vara eco/low, aldrig high-range med ogiltigt börvärde.
    a = _engine().evaluate(_anton_state(current_price=-0.50))
    assert a["spa_target"] == 10.0
    assert a["spa_eco"] is True


@pytest.mark.no_planner_input_guard
def test_spa_normalt_bad_far_fortfarande_high():
    # Vanligt bad (normal 34 > golv 15) ska inte tvingas till eco.
    a = _engine().evaluate(_anton_state(spa_temp=34.0, spa_max_temp=40.0,
                                        spa_normal_temp=34.0, spa_low_temp=15.0))
    assert a["spa_target"] == 34.0
    assert a["spa_eco"] is False
