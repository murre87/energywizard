"""#1208: stillestånd som vakten ser i pausen efter varvet.

Sömnen sist i loopen är 10 s. Rapporten main.py <module> betyder att varvet tog
över 15 min. Sömnen ändras inte. Loggen ska namnge det långsammaste steget, och
ett databasfel får inte starta veckans MPC-backtest.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import loop_pace  # noqa: E402
import mpc  # noqa: E402


class _Clock:
    def __init__(self, t=0.0):
        self.t = float(t)

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += float(s)


@pytest.fixture(autouse=True)
def _reset_pace():
    loop_pace.reset_for_tests()
    mpc.invalidate_backtest_age_cache()
    yield
    loop_pace.reset_for_tests()
    mpc.invalidate_backtest_age_cache()


def test_sleep_at_end_of_loop_is_still_ten_seconds():
    main = (ROOT / "smartbox/main.py").read_text()
    loop = main.split("while True:")[1]
    assert "time.sleep(10)" in loop
    assert "loop_pace.begin()" in loop
    assert "loop_pace.end()" in loop
    assert 'loop_pace.mark("snabb")' in loop
    assert 'loop_pace.mark("minut")' in loop
    assert 'loop_pace.mark("mpc")' in loop
    stall = main.split("def _on_loop_stall")[1].split("def _on_loop_recover")[0]
    assert "loop_pace.stall_note()" in stall
    assert "os._exit" not in stall


def test_stall_during_sleep_names_the_slowest_section():
    clock = _Clock()
    loop_pace.reset_for_tests(clock)
    loop_pace.begin()
    loop_pace.mark("snabb")
    clock.advance(2)
    loop_pace.mark("minut")
    clock.advance(910)
    loop_pace.mark("mpc")
    clock.advance(1)
    total, slowest, slowest_s = loop_pace.end()
    assert slowest == "minut" and slowest_s == 910 and total == 913
    loop_pace.sleeping(True)
    note = loop_pace.stall_note()
    assert "pausen efter varvet" in note
    assert "minut" in note
    assert "910" in note


def test_stall_mid_iteration_names_the_section_still_running():
    clock = _Clock()
    loop_pace.reset_for_tests(clock)
    loop_pace.begin()
    loop_pace.mark("snabb")
    clock.advance(3)
    loop_pace.mark("last")
    clock.advance(40)
    note = loop_pace.stall_note()
    assert "last" in note
    assert "40" in note


def test_slow_iteration_prints_the_slowest_section(capsys):
    clock = _Clock()
    loop_pace.reset_for_tests(clock)
    loop_pace.begin()
    loop_pace.mark("kvart")
    clock.advance(75)
    loop_pace.end()
    out = capsys.readouterr().out
    assert "75 s" in out and "kvart" in out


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
    with pytest.raises(RuntimeError):
        mpc.invalidate_backtest_age_cache()
        mpc.last_backtest_age_days()


def test_empty_table_means_backtest_is_due(monkeypatch):
    calls = []
    _patch_db(monkeypatch, _Cur(row=(None,)), calls)
    assert mpc.last_backtest_age_days() is None
    assert mpc.weekly_backtest_due() is True


def test_main_uses_due_check_not_age_none():
    main = (ROOT / "smartbox/main.py").read_text()
    body = main.split("def _run_weekly_mpc_backtest")[1].split("while True:")[0]
    assert "weekly_backtest_due()" in body
    assert "last_backtest_age_days()" not in body
