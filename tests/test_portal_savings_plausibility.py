"""Portalfixen 2026-12-16: period/vintertakt-märkning, ingen årstakt före
365 dygn, köpta/EV-kWh i telemetrin för kr/kWh-rimlighet i portalen."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "smartbox"))
import savings  # noqa: E402


class _DummyConn:
    def execute(self, *a, **k):
        raise RuntimeError("no db")

    def rollback(self):
        pass


def _benefit(days, counted):
    savings._benefit_cache.update(t=0.0, day=None, val=None)
    savings._all_cache.update(day="2026-12-16", rows=[{"day": d} for d in counted])
    timing = {"saved_kr": 1000.0, "kwh": 5000.0, "days": days, "since": counted[0][:7]}
    with patch.object(savings, "all_time", return_value=timing), \
         patch.object(savings, "_remember_support", return_value=None):
        return savings.total_benefit(_DummyConn(), "2026-12-16")


def test_winter_period_labelled_and_no_yearly_before_365():
    val = _benefit(39, ["2026-11-07", "2026-12-15"])
    assert val["period"] == "2026-11..2026-12"
    assert val["winter_rate"] is True
    assert "steering_yearly_estimated_kr" not in val
    assert val["steering_monthly_estimated_kr"] > 0


def test_yearly_only_at_365_days():
    val = _benefit(365, ["2026-01-01", "2026-12-31"])
    assert val["winter_rate"] is False
    assert val["yearly_kr"] > 0 and val["steering_yearly_kr"] > 0


def test_summary_carries_ev_kwh():
    rows = [savings.build_day("2026-12-01", 100, 1.0, 0.5, ev_kwh=40),
            savings.build_day("2026-12-02", 80, 1.0, 0.5, ev_kwh=30)]
    s = savings._summary(rows)
    assert s["kwh"] == 180 and s["ev_kwh"] == 70
