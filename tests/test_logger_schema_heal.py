"""#868: saknad kolumn i sensor_log (migreringen vid start föll, t.ex. på låskonkurrens).

Förr: log_status körde om migreringen högst var 10:e minut och loggade ❌ UndefinedColumn
varje minut däremellan - telemetrin gjorde ärenden av dem trots att felet var känt, och hela
minutraden gick förlorad. Nu sparas minuten utan den saknade kolumnen (⚠️), migreringen
provas igen strypt tills den går igenom, och init_log_db kör bara DDL för det som verkligen
saknas (katalogkoll utan tabellås - en no-op-ALTER tar ACCESS EXCLUSIVE och blockerar
läsningar i låskön, #788). Ingen riktig databas, felet simuleras.
"""
from contextlib import contextmanager

import psycopg
import pytest

import logger


def _log():
    logger.log_status(
        price=1.0, indoor=20, water=40, target_room=21, water_mode=0,
        forward=30, retur=25, calc_forward=30, outdoor=5,
        avg_l1=0, avg_l2=0, avg_l3=0, avg_tot=0,
        consumed_kwh=0, total_kwh=0,
        cloud_cover=0, wind_speed=0, net_power=0, wind_dir=0,
        solar_forecast_w=0, pump={},
    )


class FakeCursor:
    def __init__(self, handler, executed):
        self._handler = handler
        self._executed = executed
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._executed.append(sql)
        self._rows = self._handler(sql, params) or []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self, handler, executed):
        self._handler = handler
        self._executed = executed

    def cursor(self):
        return FakeCursor(self._handler, self._executed)

    def commit(self):
        pass


@pytest.fixture
def fake_db(monkeypatch):
    state = {"handler": lambda sql, params: [], "executed": []}

    @contextmanager
    def get_db(timeout=None):
        yield FakeConn(state["handler"], state["executed"])

    monkeypatch.setattr(logger, "get_db", get_db)
    monkeypatch.setattr(logger, "_car_columns_ok", set())
    monkeypatch.setattr(logger, "_bool_columns", set())
    monkeypatch.setattr(logger, "_missing_log_columns", set())
    monkeypatch.setattr(logger, "_schema_retry_at", 0.0)
    return state


def test_undefined_column_sparar_minuten_utan_kolumnen(fake_db, monkeypatch, capsys):
    """INSERT med hgw_running faller, minuten sparas ändå utan kolumnen, ingen ❌."""
    err = psycopg.errors.UndefinedColumn('column "hgw_running" of relation "sensor_log" does not exist')
    calls = []
    monkeypatch.setattr(logger, "init_log_db", lambda: calls.append(1) or False)  # heal föll (lås)

    def handler(sql, params):
        if sql.startswith("INSERT INTO sensor_log") and "hgw_running" in sql:
            raise err
        return []

    fake_db["handler"] = handler
    _log()
    out = capsys.readouterr().out
    assert calls == [1] and "⚠️" in out and "❌" not in out
    inserts = [s for s in fake_db["executed"] if s.startswith("INSERT INTO sensor_log")]
    assert len(inserts) == 2 and "hgw_running" not in inserts[1]     # minuten sparad utan kolumnen
    assert "hgw_running" in logger._missing_log_columns

    # Nästa minut inom heal-fönstret: inget nytt migreringsförsök, ingen ❌, kolumnen utelämnas direkt.
    fake_db["executed"].clear()
    _log()
    out = capsys.readouterr().out
    assert calls == [1] and "❌" not in out
    inserts = [s for s in fake_db["executed"] if s.startswith("INSERT INTO sensor_log")]
    assert len(inserts) == 1 and "hgw_running" not in inserts[0]


def test_lyckad_heal_tar_med_kolumnen_igen(fake_db, monkeypatch, capsys):
    err = psycopg.errors.UndefinedColumn('column "hgw_running" of relation "sensor_log" does not exist')
    monkeypatch.setattr(logger, "init_log_db", lambda: True)          # migreringen gick igenom

    def handler(sql, params):
        if sql.startswith("INSERT INTO sensor_log") and "hgw_running" in sql:
            raise err
        return []

    fake_db["handler"] = handler
    _log()
    assert "❌" not in capsys.readouterr().out
    assert logger._missing_log_columns == set()                       # nästa minut loggar kolumnen igen


def test_init_log_db_ingen_ddl_nar_allt_finns(fake_db):
    """Komplett schema: katalogkollerna ska inte ge en enda ALTER/CREATE/DROP (#868 låskön)."""
    all_cols = [(c,) for c, _ in logger._SENSOR_LOG_COLUMNS] + [("timestamp",)]

    def handler(sql, params):
        if "to_regclass" in sql and "pg_attribute" not in sql:
            return [("sensor_log",)]                                  # tabellen finns
        if "pg_attribute" in sql:
            return all_cols                                           # alla kolumner finns (även vyn)
        return []

    fake_db["handler"] = handler
    assert logger.init_log_db() is True
    ddl = [s for s in fake_db["executed"]
           if any(k in s for k in ("ALTER TABLE", "CREATE TABLE", "DROP VIEW", "CREATE VIEW"))]
    assert ddl == []


def test_init_log_db_altrar_bara_saknade_kolumner(fake_db):
    existing = [(c,) for c, _ in logger._SENSOR_LOG_COLUMNS if c != "hgw_running"] + [("timestamp",)]

    def handler(sql, params):
        if "to_regclass" in sql and "pg_attribute" not in sql:
            return [("sensor_log",)]
        if "pg_attribute" in sql:
            return existing
        return []

    fake_db["handler"] = handler
    assert logger.init_log_db() is True
    alters = [s for s in fake_db["executed"] if "ALTER TABLE sensor_log" in s]
    assert len(alters) == 1 and "hgw_running SMALLINT" in alters[0]
    assert alters[0].count("ADD COLUMN") == 1                         # bara den saknade, inte 129 st
    assert any("lock_timeout" in s for s in fake_db["executed"])      # kort väntan, blockerar inte kön


def test_init_log_db_lock_contention_is_warning(fake_db, capsys):
    def handler(sql, params):
        raise psycopg.errors.LockNotAvailable("lock timeout")

    fake_db["handler"] = handler
    assert logger.init_log_db() is False
    out = capsys.readouterr().out
    assert "⚠️ sensor_log" in out and "Kunde inte initiera sensor_log" not in out and "❌" not in out


def test_log_status_query_canceled_ar_varning(fake_db, capsys):
    def handler(sql, params):
        if sql.startswith("INSERT INTO sensor_log"):
            raise psycopg.errors.QueryCanceled("canceling statement due to statement timeout")
        return []

    fake_db["handler"] = handler
    _log()
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out
