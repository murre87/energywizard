"""Open-Meteo: nätverksfel och trasigt svar är varning, inte programfel."""
from unittest.mock import MagicMock

import requests

import weather


def _hourly():
    return {
        "time": ["2026-06-29T14:00"],
        "temperature_2m": [18.0],
        "cloudcover": [40],
        "windspeed_10m": [3.0],
        "winddirection_10m": [180],
        "precipitation": [0.0],
        "precipitation_probability": [10],
        "weathercode": [1],
    }


def test_avbrott_och_trasigt_svar_ar_varning(monkeypatch, capsys):
    monkeypatch.setattr(weather, "_add_precip_column", lambda: None)
    errors = [
        requests.Timeout("timed out"),
        requests.ConnectionError("reset"),
        requests.exceptions.ChunkedEncodingError("connection broken"),
        requests.exceptions.JSONDecodeError("Expecting value", "<html>", 0),
    ]

    def get(*_a, **_k):
        err = errors.pop(0)
        if isinstance(err, requests.exceptions.JSONDecodeError):
            response = MagicMock()
            response.status_code = 200
            response.json.side_effect = err
            return response
        raise err

    monkeypatch.setattr(weather.requests, "get", get)
    for _ in range(4):
        assert weather.update_forecast() is False
    out = capsys.readouterr().out
    assert out.count("⚠️") == 4
    assert "❌" not in out
    assert "Timeout" in out and "ChunkedEncodingError" in out and "JSONDecodeError" in out


def test_databasfel_ar_fortfarande_programfel(monkeypatch, capsys):
    monkeypatch.setattr(weather, "_add_precip_column", lambda: None)
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {"hourly": _hourly()}
    monkeypatch.setattr(weather.requests, "get", lambda *_a, **_k: response)

    def db_boom():
        raise RuntimeError("postgres nere")

    monkeypatch.setattr(weather, "get_db", db_boom)
    assert weather.update_forecast() is False
    out = capsys.readouterr().out
    assert "❌" in out and "postgres nere" in out
    assert "⚠️" not in out


def test_hourly_temps_positions_and_holes(monkeypatch):
    """#9: outdoor_forecast till planeringen — index 0 = innevarande timme,
    saknad timme är None på sin position (aldrig komprimerad)."""
    from contextlib import contextmanager
    from datetime import datetime, timedelta, timezone

    start = datetime(2026, 12, 15, 12, 40, tzinfo=timezone.utc)
    h0 = start.replace(minute=0, second=0, microsecond=0)
    rows = [(h0, -2.0), (h0 + timedelta(hours=2), -5.5), (h0 + timedelta(hours=30), 99.0)]

    class _Cur:
        def execute(self, *_a):
            pass

        def fetchall(self):
            return rows

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    class _Conn:
        def cursor(self):
            return _Cur()

    @contextmanager
    def fake_db():
        yield _Conn()

    monkeypatch.setattr(weather, "get_db", fake_db)
    out = weather.hourly_temps(start, 24)
    assert len(out) == 24
    assert out[0] == -2.0 and out[1] is None and out[2] == -5.5
    assert all(v is None for v in out[3:])


def test_hourly_temps_db_error_is_missing_not_zero(monkeypatch):
    from datetime import datetime, timezone

    def db_boom():
        raise RuntimeError("postgres nere")

    monkeypatch.setattr(weather, "get_db", db_boom)
    out = weather.hourly_temps(datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc), 24)
    assert out == [None] * 24
