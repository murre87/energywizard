"""Bevisföring: facit i efterhand (hindsight.py) - ärlig definition, inget utan underlag."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import hindsight  # noqa: E402


def _day(prices, kwh_per_hour):
    return [(h, prices[h], kwh_per_hour[h], prices[h] * kwh_per_hour[h]) for h in range(24)]


PRICES = [0.2] * 6 + [2.0] * 18   # billig natt, dyr dag


def test_perfect_timing_scores_100():
    kwh = [4.0] * 6 + [0.0] * 18   # allt köpt billigaste timmarna
    r = hindsight.day_hindsight(_day(PRICES, kwh))
    assert r and r["pct"] == 100.0
    assert r["achieved_kr"] == r["potential_kr"]


def test_worst_timing_scores_0_not_hidden():
    kwh = [0.0] * 6 + [4.0] * 6 + [0.0] * 12   # allt köpt dyraste timmarna
    r = hindsight.day_hindsight(_day(PRICES, kwh))
    assert r and r["pct"] == 0.0
    assert r["achieved_kr"] < 0          # negativ tajmning döljs inte i kr


def test_insufficient_coverage_gives_no_number():
    hours = _day(PRICES, [1.0] * 24)[:10]
    assert hindsight.day_hindsight(hours) is None


def test_flat_prices_give_no_number():
    assert hindsight.day_hindsight(_day([1.0] * 24, [1.0] * 24)) is None


def test_hourly_cap_is_days_highest_hour():
    # 24 kWh totalt, högsta timme 2 kWh -> facit får använda högst 2 kWh/timme,
    # alltså 6 billiga timmar x 2 + 12 dyra x 1 = optimal kostnad begränsad.
    kwh = [1.0] * 22 + [2.0] + [0.0]
    r = hindsight.day_hindsight(_day(PRICES, kwh))
    assert r
    assert r["optimal_kr"] >= 6 * 2 * 0.2 + 12 * 1 * 2.0 - 0.01


def test_summarize_weighted_and_empty():
    assert hindsight.summarize([]) is None
    rows = [{"achieved_kr": 50, "potential_kr": 100, "kwh": 10},
            {"achieved_kr": 90, "potential_kr": 100, "kwh": 10}]
    s = hindsight.summarize(rows)
    assert s["pct"] == 70.0 and s["days"] == 2
