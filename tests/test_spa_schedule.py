"""Regression coverage for unavailable spa temperatures (#230)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import decisions


NOW = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo('Europe/Stockholm'))


def plan(temp):
    return decisions.check_spa_schedule_plan(
        NOW, NOW + timedelta(minutes=30), temp, 38.0,
        2.0, 0.0, 0.0, 0.02, 40.0, 5.0)


@pytest.mark.parametrize('temp', [None, '', 'unavailable', float('nan'), float('inf'), -float('inf')])
def test_unavailable_water_temperature_skips_plan(smartbox, capsys, temp):
    assert plan(temp) == (False, False)
    assert 'Fel i check_spa_schedule_plan' not in capsys.readouterr().out


@pytest.mark.parametrize('temp, should_heat', [(34.0, True), ('34.0', True), (0.0, True), (40.0, False)])
def test_valid_water_temperature_still_plans(smartbox, capsys, temp, should_heat):
    assert plan(temp) == (should_heat, False)
    assert 'Fel i check_spa_schedule_plan' not in capsys.readouterr().out


def test_uppvarmningen_anvander_prognosens_utetemperatur(smartbox, db, monkeypatch):
    """Granskningen 2026-12-08: uppvärmningstakten räknades med nuvarande utetemperatur i alla framtida kvartar."""
    import learning
    seen = []
    monkeypatch.setattr(learning, "predict_heating_rate", lambda out, ct, *a: seen.append(out) or 2.0)
    now = datetime(2026, 11, 10, 18, tzinfo=ZoneInfo('Europe/Stockholm'))
    with db.cursor() as cur:
        cur.executemany("INSERT INTO elpriser (time_start, sek_per_kwh) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                        [(now + timedelta(minutes=15 * i), 1.0) for i in range(16)])
        cur.executemany("INSERT INTO weather_forecast (timestamp, cloud_cover, temp) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                        [(now + timedelta(hours=h), 100, -10.0) for h in range(5)])
    decisions.check_spa_schedule_plan(now, now + timedelta(hours=3), 30.0, 38.0, 2.0, 0.0, 0.0, 0.02, 40.0, 8.0)
    assert seen and all(t == -10.0 for t in seen)
