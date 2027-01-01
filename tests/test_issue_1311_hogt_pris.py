"""#1311: notisen Extremt högt elpris gick vid 3,4 öre för att 3,4 är mer än
dubbelt mot 2 öre. Relativ skillnad räcker inte när det absoluta priset
fortfarande är billigt."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import decisions
import nordpool


# Rapportens dygn: snitt 1 öre, larmgräns 2 öre, aktuellt pris 3,4 öre.
CHEAP_DAY = [0.010] * 96
REPORTED_PRICE = 0.034


def test_rapportens_3_4_ore_ar_inte_extremt_hogt():
    assert decisions.is_price_high(REPORTED_PRICE, CHEAP_DAY) is False
    assert decisions.is_price_low(REPORTED_PRICE) is True


def test_atta_ore_mot_tre_ore_ar_inte_extremt_hogt():
    assert decisions.is_price_high(0.08, [0.03] * 96) is False


def test_verkligt_hogt_pris_larmar_fortfarande():
    day = [0.80] * 96
    assert decisions.is_price_high(1.80, day) is True
    assert decisions.is_price_high(1.50, day) is False  # under 2× snittet


def test_pris_under_billig_dag_golvet_larmar_inte():
    # 45 öre är mer än dubbelt mot 15 öre, men under 50-öresgolvet.
    assert decisions.is_price_high(0.45, [0.15] * 96) is False
    assert decisions.is_price_high(0.50, [0.20] * 96) is True


def test_tom_prislista_ar_inte_hog():
    assert decisions.is_price_high(2.0, []) is False
    assert decisions.is_price_high(None, [1.0]) is False


def test_euro_skalar_golvet(monkeypatch):
    monkeypatch.setattr(nordpool, "cost_settings", lambda: {"currency": "EUR"})
    monkeypatch.setattr(nordpool, "prices_include_vat", lambda: False)
    scale = nordpool.price_scale({"currency": "EUR"})
    floor = decisions.PRICE_HIGH_FLOOR * scale
    cheap = floor * 0.6
    day = [cheap / 3.0] * 96
    assert cheap < floor
    assert decisions.is_price_high(cheap, day) is False
    high = max(floor, 0.04) * 2.2
    assert decisions.is_price_high(high, [high / 2.5] * 96) is True
