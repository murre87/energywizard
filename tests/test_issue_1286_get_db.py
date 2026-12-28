"""#1286: huvudloopen stod still i logger.get_db.

På 0c4b84f väntade poolen 30 s per lån, och checkout-kollen ärvde frågetaket
5 min. Flera lån i samma varv räckte för LoopStall på get_db. Poolväntan är
nu 10 s som settings.get_db, och kollen har ett eget tak på 2 s. Frågetaket
5 min gäller fortfarande efter att anslutningen lämnats ut.
"""
import os
import sys
import time

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import logger
import settings


class _DummyConn:
    def cursor(self):
        return self

    def execute(self, *args, **kwargs):
        return self

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_logger_get_db_defaults_to_bounded_pool_timeout(monkeypatch):
    seen = []

    class _FakePool:
        def connection(self, timeout=None):
            seen.append(timeout)
            return _DummyConn()

    monkeypatch.setattr(logger, "get_db_pool", lambda: _FakePool())
    monkeypatch.setattr(logger, "_pool", object())
    import env_errors
    monkeypatch.setattr(env_errors, "db_gate", lambda now=None: True)
    monkeypatch.setattr(env_errors, "db_success", lambda: None)
    with logger.get_db():
        pass
    with logger.get_db(timeout=2):
        pass
    assert seen == [logger._LOGGER_POOL_TIMEOUT_S, 2]


def test_bada_poolerna_anvander_den_korta_kollen():
    src_logger = open(os.path.join(ROOT, "smartbox", "logger.py"), encoding="utf-8").read()
    src_settings = open(os.path.join(ROOT, "smartbox", "settings.py"), encoding="utf-8").read()
    assert "check=settings.check_connection_bounded" in src_logger
    assert "check=check_connection_bounded" in src_settings
    assert "check=ConnectionPool.check_connection" not in src_logger
    assert "check=ConnectionPool.check_connection" not in src_settings


class _RecordingConn:
    def __init__(self, hang=False):
        self.autocommit = False
        self.sql = []
        self.hang = hang

    def execute(self, sql, *args, **kwargs):
        self.sql.append(sql)
        if self.hang and sql == "":
            time.sleep(5)
            raise TimeoutError("check hung")
        return self


def test_kollen_satter_kort_tak_och_aterstaller_fragetaket():
    conn = _RecordingConn()
    settings.check_connection_bounded(conn)
    assert conn.sql[0] == "SET statement_timeout = '2s'"
    assert conn.sql[1] == ""
    assert conn.sql[-1] == "SET statement_timeout = '300s'"
    assert conn.autocommit is False


def test_kollen_med_riktig_databas_lamnar_fragetaket_kvar(db):
    logger_pool = logger.get_db_pool()
    settings_pool = settings.get_db_pool()
    assert logger_pool._check is settings.check_connection_bounded
    assert settings_pool._check is settings.check_connection_bounded
    with logger.get_db() as conn:
        shown = conn.execute("SHOW statement_timeout").fetchone()[0]
    assert shown in ("5min", "300s", "300000ms")
