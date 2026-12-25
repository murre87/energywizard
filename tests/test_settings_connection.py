"""#457: poolen ska inte lämna ut en anslutning som Postgres redan stängt.

Om läsningen ändå bryts mitt i frågan är det PR #523 som provar igen och behåller senast lästa
inställningar. Den här filen täcker bara kontrollen före frågan.
"""
import psycopg_pool

import logger
import settings


def test_settings_pool_checks_connection_before_use(monkeypatch):
    ping = psycopg_pool.ConnectionPool.check_connection
    seen = {}

    class Recording(psycopg_pool.ConnectionPool):
        def __init__(self, *args, **kwargs):
            seen["kwargs"] = kwargs

    monkeypatch.setattr(settings, "_pool", None)
    monkeypatch.setattr(settings, "ConnectionPool", Recording)
    settings.get_db_pool()
    assert seen["kwargs"]["check"] is ping
    assert seen["kwargs"]["open"] is True


def test_log_pool_checks_connection_before_use(monkeypatch):
    ping = psycopg_pool.ConnectionPool.check_connection
    seen = {}

    class Recording(psycopg_pool.ConnectionPool):
        def __init__(self, *args, **kwargs):
            seen["kwargs"] = kwargs

    monkeypatch.setattr(logger, "_pool", None)
    monkeypatch.setattr(logger, "ConnectionPool", Recording)
    logger.get_db_pool()
    assert seen["kwargs"]["check"] is ping
    assert seen["kwargs"]["open"] is True


def test_terminated_backend_is_replaced(db, monkeypatch):
    """Postgres stänger en ledig anslutning. Nästa lån ska få en ny, inte det fel som #457 rapporterar."""
    monkeypatch.setattr(settings, "_pool", None)
    monkeypatch.setattr(settings, "DB_HOST", f"{db.info.host} port={db.info.port}")
    monkeypatch.setattr(settings, "DB_USER", db.info.user)
    monkeypatch.setattr(settings, "DB_NAME", db.info.dbname)
    pool = settings.get_db_pool()
    try:
        with settings.get_db() as conn:
            pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
        assert db.execute("SELECT pg_terminate_backend(%s)", (pid,)).fetchone()[0] is True
        with settings.get_db() as conn:
            assert conn.execute("SELECT 1").fetchone() == (1,)
            assert conn.execute("SELECT pg_backend_pid()").fetchone()[0] != pid
    finally:
        pool.close()


# --- #723, #730-#733, #737, #738: en DB-fråga får inte blockera huvudloopen utan gräns ---

def test_connect_opts_bound_lock_wait_and_statement_time():
    from psycopg.conninfo import conninfo_to_dict
    opts = conninfo_to_dict(f"host=h user=u password=p dbname=d {settings.CONNECT_OPTS}")
    assert opts["connect_timeout"] == "10"
    assert "lock_timeout=5000" in opts["options"]          # låsväntan ger fel, inte stillestånd
    assert "statement_timeout=300000" in opts["options"]   # 5 min tak per fråga, under stilleståndsgränsen
    # Hus 83189ec8: en fastnad transaktion får inte hålla poolplatsen för alltid
    assert "idle_in_transaction_session_timeout=120000" in opts["options"]


class _FakeCursor:
    def __init__(self, executed):
        self.executed = executed

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.executed.append(str(sql))

    def fetchone(self):
        return ("db", "public")

    def fetchall(self):
        return []


class _FakeConn:
    def __init__(self, executed):
        self.executed = executed

    def cursor(self):
        return _FakeCursor(self.executed)

    def commit(self):
        pass


def test_schedule_reads_ensure_schema_only_once(monkeypatch):
    """DDL (CREATE/ALTER) tar exklusivt lås: det ska inte köras vid varje läsning i huvudloopen (#732, #733)."""
    from contextlib import contextmanager
    import pandas as pd
    executed = []

    @contextmanager
    def fake_get_db():
        yield _FakeConn(executed)

    monkeypatch.setattr(settings, "get_db", fake_get_db)
    monkeypatch.setattr(settings, "_schema_ensured", set())
    monkeypatch.setattr(settings.pd, "read_sql", lambda *a, **kw: pd.DataFrame())
    settings.get_ev_schedule(["bil"])
    settings.get_climate_schedule(["bil"])
    first = [s for s in executed if "CREATE TABLE" in s or "ALTER TABLE" in s]
    assert first, "första läsningen ska säkra schemat"
    executed.clear()
    settings.get_ev_schedule(["bil"])
    settings.get_climate_schedule(["bil"])
    assert not [s for s in executed if "CREATE TABLE" in s or "ALTER TABLE" in s]
