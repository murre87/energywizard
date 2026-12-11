"""Tester för #859: spabadets termiska buffert (förvärmning på billiga timmar + Eco vid topp)."""
from unittest.mock import patch

import gpm


def _eval(price, all_prices, spa_normal=37.0, spa_max=40.0):
    with patch.object(gpm.GlobalPriorityManager, "_restore_compressor_lock", return_value=None):
        mgr = gpm.GlobalPriorityManager()
    state = {
        "current_price": price,
        "all_prices": all_prices,
        "dynamic_limit": 1.2,
        "indoor_temp": 21.5,
        "outdoor_temp": 0.0,
        "avg_net_w": 1500.0,
        "has_spa": True,
        "spa_normal_temp": spa_normal,
        "spa_max_temp": spa_max,
        "car_ids": [],
    }
    return mgr.evaluate(state)


def test_spa_forvarmer_pa_billig_timme_med_prisspridning():
    prices = [0.50] * 6 + [1.20] * 6 + [1.80] * 6 + [2.60] * 6
    out = _eval(0.50, prices, spa_normal=37.0, spa_max=40.0)
    assert out["spa_target"] == 38.0
    assert out["spa_eco"] is False
    assert any("Förvärmer spabadet" in l for l in out["log"])


def test_spa_respekterar_spa_max_temp_vid_forvarmning():
    prices = [0.50] * 6 + [1.20] * 6 + [1.80] * 6 + [2.60] * 6
    out = _eval(0.50, prices, spa_normal=39.5, spa_max=40.0)
    assert out["spa_target"] == 40.0
    assert out["spa_eco"] is False


def test_spa_sanker_och_aktiverar_eco_pa_dyr_topp():
    prices = [0.50] * 6 + [1.20] * 6 + [1.80] * 6 + [2.60] * 6
    out = _eval(2.60, prices, spa_normal=37.0)
    assert out["spa_target"] == 35.0
    assert out["spa_eco"] is True


def test_spa_forvarmer_inte_pa_platt_prisdag():
    prices = [1.00] * 24
    out = _eval(1.00, prices, spa_normal=37.0)
    assert out["spa_target"] == 37.0
    assert out["spa_eco"] is False
