"""Granskningen 2026-12-08. (1) Emil valde "skala per valuta": styrningens fasta kronorsgränser räknas om till
installationens valuta, SEK exakt som förut. (2) Tajmningsbesparingen räknar med tidstariffen, som styrningen."""
import os
import sys
from datetime import date

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import nordpool
import savings


def test_sek_skalas_inte_och_okand_valuta_som_sek():
    assert nordpool.price_scale({"currency": "SEK"}) == 1.0
    assert nordpool.price_scale({"currency": "XYZ"}) == 1.0
    assert 0.08 < nordpool.price_scale({"currency": "EUR"}) < 0.1


def test_billig_dag_i_euro_ar_inte_alltid_billig():
    # En vanlig vinterdag i euro: snitt 0,10 €, spridning 0,15 €. Utan skalning: "billig dag" (0,50/0,30 i kronor).
    day = [0.05] * 48 + [0.20] * 48
    assert nordpool.calculate_day_strategy(day, 8, scale=1.0)["mode"] == "comfort"
    s = nordpool.calculate_day_strategy(day, 8, scale=nordpool.price_scale({"currency": "EUR"}))
    assert s["mode"] == "optimize" and 0.004 < s["hysteresis"] <= 0.0225


def test_sek_strategin_oforandrad():
    day = [0.3] * 48 + [1.5] * 48
    assert nordpool.calculate_day_strategy(day, 8) == nordpool.calculate_day_strategy(day, 8, scale=1.0)   # SE-standard
    assert nordpool.calculate_day_strategy(day, 8, scale=1.0)["hysteresis"] == 0.18


def test_tajmningen_utan_tidstariff_oforandrad(monkeypatch):
    base = dict(nordpool.cost_settings())
    base.update(tou_extra=0.0)
    monkeypatch.setattr(nordpool, "cost_settings", lambda: base)
    hours = [(h, 1.0, 1.0, 1.0) for h in range(24)]
    assert savings.with_tou(date(2026, 12, 7), hours) == hours


def test_tajmningen_med_tidstariff(monkeypatch):
    base = dict(nordpool.cost_settings())
    base.update(tou_extra=0.5, tou_hours=(6, 22), tou_months=(11, 3), tou_weekdays=True)
    monkeypatch.setattr(nordpool, "cost_settings", lambda: base)
    monkeypatch.setattr(nordpool, "prices_include_vat", lambda: True)
    hours = [(h, 1.0, 2.0, 2.0) for h in range(24)]
    out = savings.with_tou(date(2026, 12, 7), hours)              # måndag i december
    assert out[3] == (3, 1.0, 2.0, 2.0)                             # natt: ingen tariff
    assert out[12] == (12, 1.5, 2.0, 3.0)                           # dag: +0,50 på pris och 2 kWh × 0,50 på kostnaden
    assert savings.with_tou(date(2026, 12, 6), hours)[12] == (12, 1.0, 2.0, 2.0)    # söndag: ingen tariff
