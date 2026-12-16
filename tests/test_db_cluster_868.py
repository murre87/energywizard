"""DB-klustret #868/#937/#871/#457: DDL i het väg + låskö + QueryCanceled per modul.

Rotorsak: migreringar körde ALTER/CREATE TABLE även som no-op (ACCESS EXCLUSIVE), en väntande
exklusiv låsbegäran blockerar nya läsningar i Postgres låskö, och frågorna bakom föll med
QueryCanceled (statement_timeout) eller PoolTimeout i den modul som råkade fråga - ett
telemetriärende per modul. Fixen: katalogkoll utan tabellås och DDL bara för det som saknas,
schema säkrat en gång per process där det anropas varje varv (nordpool.init_db), aggregering
i SQL med eget timeout-tak (learning), och QueryCanceled/LockNotAvailable klassade som
databasen-svarar-inte (env_errors) så de grupperas som DatabaseUnavailable (#457).
Ingen riktig databas här - SQL:en som skulle köras granskas, felen simuleras.
"""
from contextlib import contextmanager

import psycopg
import pytest

import env_errors
import ew_journal
import learning
import nordpool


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


def _fake_get_db(state):
    @contextmanager
    def get_db(timeout=None):
        yield FakeConn(state["handler"], state["executed"])
    return get_db


# --- #937: nordpool.init_db ---------------------------------------------------

@pytest.fixture
def nordpool_db(monkeypatch):
    state = {"handler": lambda sql, params: [], "executed": []}
    monkeypatch.setattr(nordpool, "get_db", _fake_get_db(state))
    monkeypatch.setattr(nordpool, "_init_db_done", set())
    monkeypatch.setattr(nordpool, "_init_db_retry_at", {})
    return state


def _elpriser_finns(sql, params):
    if "current_database" in sql:
        return [("db", "public")]
    if "to_regclass" in sql:
        return [("elpriser",)]
    if "pg_attribute" in sql:
        return [(1,)]                                    # time_end finns
    return []


def test_nordpool_init_db_ingen_ddl_nar_tabellen_finns(nordpool_db):
    nordpool_db["handler"] = _elpriser_finns
    assert nordpool.init_db() is True
    ddl = [s for s in nordpool_db["executed"] if "ALTER TABLE" in s or "CREATE TABLE" in s]
    assert ddl == []                                     # förut: CREATE+DO/ALTER varje prisvarv
    # Andra varvet: schemat redan säkrat för den här databasen, bara nyckelkollen körs.
    nordpool_db["executed"].clear()
    assert nordpool.init_db() is True
    assert len(nordpool_db["executed"]) == 1 and "current_database" in nordpool_db["executed"][0]


def test_nordpool_init_db_saknad_time_end_altrar_en_gang(nordpool_db):
    def handler(sql, params):
        if "current_database" in sql:
            return [("db", "public")]
        if "pg_attribute" in sql:
            return []                                    # time_end saknas (gammal tabell)
        if "to_regclass" in sql:
            return [("elpriser",)]
        return []

    nordpool_db["handler"] = handler
    assert nordpool.init_db() is True
    alters = [s for s in nordpool_db["executed"] if "ALTER TABLE elpriser" in s]
    assert len(alters) == 1 and "time_end" in alters[0]
    assert any("lock_timeout" in s for s in nordpool_db["executed"])


def test_nordpool_init_db_query_canceled_ar_varning_och_strypt(nordpool_db, capsys):
    def handler(sql, params):
        if "current_database" in sql:
            return [("db", "public")]
        raise psycopg.errors.QueryCanceled("canceling statement due to statement timeout")

    nordpool_db["handler"] = handler
    assert nordpool.init_db() is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out               # drift, inget telemetriärende (#937)
    # Strypt: nästa prisvarv ska inte skicka en ny DDL-begäran mot den låsta databasen.
    nordpool_db["executed"].clear()
    assert nordpool.init_db() is False
    assert not any("to_regclass" in s for s in nordpool_db["executed"])


# --- #871: learning._hot_water_habit_compute ----------------------------------

@pytest.fixture
def learning_db(monkeypatch):
    state = {"handler": lambda sql, params: [], "executed": []}
    monkeypatch.setattr(learning.sm_logger, "get_db", _fake_get_db(state))
    return state


def test_hot_water_habit_aggregerar_i_sql(learning_db):
    def handler(sql, params):
        if "avg(is_draw)" in sql:
            return [(0, 7, 0.5), (4, 19, 1.0)]          # (dow, hour, p_slot)
        return []

    learning_db["handler"] = handler
    prof = learning._hot_water_habit_compute()
    assert prof[(0, 7)] == pytest.approx(1 - 0.5 ** 4)   # 1-(1-p_slot)^4 som förut
    assert prof[(4, 19)] == 1.0
    sql = " ".join(learning_db["executed"])
    assert "lag(water_temp)" in sql and "60 days" in sql  # råserien stannar i databasen
    assert "statement_timeout = '30s'" in sql             # eget tak, poolanslutningen släpps snabbt


def test_hot_water_habit_query_canceled_ar_varning(learning_db, capsys):
    def handler(sql, params):
        if "avg(is_draw)" in sql:
            raise psycopg.errors.QueryCanceled("canceling statement due to statement timeout")
        return []

    learning_db["handler"] = handler
    assert learning._hot_water_habit_compute() == {}
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out               # drift, inget telemetriärende (#871)


# --- #457: klassningen ----------------------------------------------------------

def test_db_timeouts_ar_miljofel_som_grupperas():
    for t in ("QueryCanceled", "LockNotAvailable"):
        assert env_errors.is_env(t)
        assert env_errors.is_env_key(f"nordpool.init_db: {t}")
    assert env_errors.is_env(None, psycopg.errors.QueryCanceled("x"))
    assert env_errors.is_env(None, psycopg.errors.LockNotAvailable("x"))
    assert ew_journal.level_of("❌ Fel: canceling statement due to statement timeout") == "varning"
    assert ew_journal.level_of("❌ något annat") == "fel"
