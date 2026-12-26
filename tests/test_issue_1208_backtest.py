"""#1208: ett databasfel får inte starta veckans MPC-backtest.

last_backtest_age_days returnerade None vid fel, och None betydde "aldrig körd".
Då startade 30 dygns självtest om varje minut medan databasen strulade.
Stegmätningen för samma stillestånd ligger i #1259, gör inte om den här.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import mpc  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_age():
    mpc.invalidate_backtest_age_cache()
    yield
    mpc.invalidate_backtest_age_cache()


class _Cur:
    def __init__(self, row=None, error=None):
        self.row = row
        self.error = error
        self.sql = []

    def execute(self, sql, *args):
        self.sql.append(sql)
        if self.error and "mpc_backtest" in sql:
            raise self.error
        return self

    def fetchone(self):
        return self.row

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Conn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch_db(monkeypatch, cur, calls):
    def get_db(timeout=None):
        calls.append(timeout)
        return _Conn(cur)

    monkeypatch.setattr(mpc.sm_logger, "get_db", get_db)


def test_age_query_is_cached_and_uses_short_timeouts(monkeypatch):
    calls = []
    cur = _Cur(row=(2.5,))
    _patch_db(monkeypatch, cur, calls)
    assert mpc.last_backtest_age_days() == 2.5
    assert mpc.last_backtest_age_days() == 2.5
    assert calls == [2]
    assert any("statement_timeout" in s and "2s" in s for s in cur.sql)
    assert any("lock_timeout" in s and "1s" in s for s in cur.sql)
    assert mpc.weekly_backtest_due() is False


def test_missing_table_means_backtest_is_due(monkeypatch):
    err = Exception("missing")
    err.sqlstate = "42P01"
    calls = []
    _patch_db(monkeypatch, _Cur(error=err), calls)
    assert mpc.last_backtest_age_days() is None
    assert mpc.weekly_backtest_due() is True


def test_db_error_does_not_start_weekly_backtest(monkeypatch, capsys):
    calls = []
    _patch_db(monkeypatch, _Cur(error=RuntimeError("db nere")), calls)
    assert mpc.weekly_backtest_due() is False
    assert "hoppar över" in capsys.readouterr().out
    mpc.invalidate_backtest_age_cache()
    with pytest.raises(RuntimeError):
        mpc.last_backtest_age_days()


def test_empty_table_means_backtest_is_due(monkeypatch):
    calls = []
    _patch_db(monkeypatch, _Cur(row=(None,)), calls)
    assert mpc.last_backtest_age_days() is None
    assert mpc.weekly_backtest_due() is True


def test_old_backtest_is_due(monkeypatch):
    calls = []
    _patch_db(monkeypatch, _Cur(row=(7.0,)), calls)
    assert mpc.weekly_backtest_due() is True


def test_main_uses_due_check_not_age_none():
    main = (ROOT / "smartbox/main.py").read_text()
    body = main.split("def _run_weekly_mpc_backtest")[1].split("while True:")[0]
    assert "weekly_backtest_due()" in body
    assert "last_backtest_age_days()" not in body
    loop = main.split("while True:")[1]
    assert "time.sleep(10)" in loop
