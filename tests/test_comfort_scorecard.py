"""Pris & komfort-facit (smartbox/comfort_scorecard.py): betalt snittpris mot dygnsmedel och vanligt hushåll, och
komforten (komfortbandet, varmvatten, elpatron i dyr el) för samma dygn."""
import os
import sys
from datetime import date

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from comfort_scorecard import build_days, summarize


def _day(d, prices, kwh, aux=None, n_in=60, in_band=60, below=0, above=0, n_w=60, w_low=0):
    """24 timrader för ett dygn. aux: kumulativ tillsatsräknare per timme (lista) eller None."""
    rows = []
    for h, p in enumerate(prices):
        k = kwh[h]
        rows.append((d, h, p, k, k * p, n_in, in_band, below, above, n_w, w_low, aux[h] if aux else None))
    return rows


FLAT = [1.0] * 12 + [2.0] * 12          # dygnsmedel 1,5


def test_billig_el_ger_lagre_snittpris_an_dygnsmedel():
    rows = _day(date(2026, 12, 1), FLAT, [1.0] * 12 + [0.0] * 12)   # all el köpt i de billiga timmarna
    days = build_days(rows)
    s = summarize(days, "2026-12-02")["week"]
    assert s["days"] == 1
    assert s["paid_avg"] == 1.0 and s["flat_avg"] == 1.5
    assert s["below_flat_pct"] == 33.3
    assert s["profile_avg"] is not None and s["profile_avg"] > 1.0


def test_moms_laggs_pa_priserna():
    rows = _day(date(2026, 12, 1), FLAT, [1.0] * 24)
    s = summarize(build_days(rows, vat=1.25), "2026-12-02")["week"]
    assert s["paid_avg"] == 1.875 and s["flat_avg"] == 1.875 and s["below_flat_pct"] == 0.0


def test_komfort_och_varmvatten_raknas_i_timmar_och_procent():
    rows = _day(date(2026, 12, 1), FLAT, [1.0] * 24, in_band=45, below=15, w_low=6)
    s = summarize(build_days(rows), "2026-12-02")["week"]
    assert s["in_band_pct"] == 75.0
    assert s["below_h"] == 6.0             # 15 min per timme i 24 timmar
    assert s["above_h"] == 0.0
    assert s["water_low_h"] == 2.4


def test_elpatron_raknas_bara_i_timmar_over_dygnets_medel():
    aux = [0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3]   # +1 kl 02 (billigt), +1 kl 14, +1 kl 15
    rows = _day(date(2026, 12, 1), FLAT, [1.0] * 24, aux=aux)
    s = summarize(build_days(rows), "2026-12-02")["week"]
    assert s["aux_expensive_h"] == 2


def test_omstartad_tillsatsraknare_rakas_inte():
    aux = [500] * 12 + [0] * 12           # räknaren nollställd kl 12
    rows = _day(date(2026, 12, 1), FLAT, [1.0] * 24, aux=aux)
    assert summarize(build_days(rows), "2026-12-02")["week"]["aux_expensive_h"] == 0


def test_utan_tillsatsraknare_visas_streck():
    rows = _day(date(2026, 12, 1), FLAT, [1.0] * 24)
    assert summarize(build_days(rows), "2026-12-02")["week"]["aux_expensive_h"] is None


def test_perioderna_idag_raknas_inte_och_30_dagar_innan():
    rows = (_day(date(2026, 12, 8), FLAT, [1.0] * 24)       # idag: inte med
            + _day(date(2026, 12, 7), FLAT, [1.0] * 24)     # 7 och 30 dagar
            + _day(date(2026, 11, 1), FLAT, [1.0] * 24))    # 37 dygn bakåt: 30 dagar innan
    s = summarize(build_days(rows), "2026-12-08")
    assert s["week"]["days"] == 1 and s["month"]["days"] == 1 and s["before"]["days"] == 1


def test_tom_historik_ger_streck():
    s = summarize({}, "2026-12-08")
    assert s["week"]["paid_avg"] is None and s["week"]["in_band_pct"] is None and s["week"]["days"] == 0
