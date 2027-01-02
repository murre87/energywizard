"""#1241: get_weather_at frågade databasen en gång per timme. Solutsikt,
planklocka och tidslinje blev tiotals väntor i samma varv, och när databasen
var långsam stod huvudloopen still i weather.get_weather_at."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import weather


def _aware(hour):
    return datetime(2026, 12, 23, hour, 15, tzinfo=timezone.utc)


class _Cur:
    def __init__(self, rows, counter):
        self._rows = rows
        self._counter = counter

    def execute(self, *_a, **_k):
        self._counter["n"] += 1

    def fetchall(self):
        return list(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class _Conn:
    def __init__(self, rows, counter):
        self._rows = rows
        self._counter = counter

    def cursor(self):
        return _Cur(self._rows, self._counter)


def _fake_db(rows, counter):
    @contextmanager
    def get_db(timeout=None):
        yield _Conn(rows, counter)

    return get_db


def test_manga_timmar_laser_prognosen_en_gang(monkeypatch):
    weather.clear_forecast_cache()
    start = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    rows = [
        (start + timedelta(hours=i), 40.0, 3.0, 5.0 + i, 180.0)
        for i in range(24)
    ]
    counter = {"n": 0}
    monkeypatch.setattr(weather, "get_db", _fake_db(rows, counter))

    first = weather.get_weather_at(_aware(10))
    later = [weather.get_weather_at(start + timedelta(hours=i, minutes=20)) for i in range(24)]

    assert first == (40.0, 3.0, 5.0, 180.0)
    assert later[0] == first
    assert later[7] == (40.0, 3.0, 12.0, 180.0)
    assert counter["n"] == 1


def test_saknad_timme_ar_okand_utan_ny_fraga(monkeypatch):
    weather.clear_forecast_cache()
    start = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    counter = {"n": 0}
    monkeypatch.setattr(weather, "get_db", _fake_db([(start, 10.0, 1.0, 2.0, 90.0)], counter))

    assert weather.get_weather_at(start) == (10.0, 1.0, 2.0, 90.0)
    assert weather.get_weather_at(start + timedelta(hours=3)) == (None, None, None, None)
    assert counter["n"] == 1


def test_databasfel_behaller_senast_kanda_prognosen(monkeypatch, capsys):
    weather.clear_forecast_cache()
    start = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    counter = {"n": 0}
    monkeypatch.setattr(weather, "get_db", _fake_db([(start, 10.0, 1.0, 2.0, 90.0)], counter))
    assert weather.get_weather_at(start) == (10.0, 1.0, 2.0, 90.0)

    weather._forecast_cache["at"] = 0.0

    import env_errors

    def boom(timeout=None):
        raise env_errors.DatabaseBackoff("databasen svarade inte nyss")

    monkeypatch.setattr(weather, "get_db", boom)
    assert weather.get_weather_at(start) == (10.0, 1.0, 2.0, 90.0)
    # Andra anropet inom samma TTL frågar inte igen.
    assert weather.get_weather_at(start) == (10.0, 1.0, 2.0, 90.0)
    out = capsys.readouterr().out
    assert "❌" not in out


def test_forsta_lasningen_utan_databas_ar_okand(monkeypatch, capsys):
    weather.clear_forecast_cache()

    def boom(timeout=None):
        raise RuntimeError("postgres nere")

    monkeypatch.setattr(weather, "get_db", boom)
    assert weather.get_weather_at(_aware(8)) == (None, None, None, None)
    out = capsys.readouterr().out
    assert "❌" in out and "postgres nere" in out
