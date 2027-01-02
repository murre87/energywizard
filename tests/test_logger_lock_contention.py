"""#788/#789: LockNotAvailable i loggerns minutvägar är drift, inte programfel.

ALTER TABLE tar ACCESS EXCLUSIVE även när kolumnen redan finns, så DDL i het väg
(_ensure_car_column efter omstart, _ensure_load_breakdown varje minut) krockade med
webbens läsningar och föll med LockNotAvailable när lock_timeout (5 s) gick ut.
Fixen: katalogkoll utan tabellås när kolumnen/tabellen redan finns, och ⚠️ + hoppa
över minuten (försök igen nästa) när låset ändå är upptaget. Ingen riktig databas
här - låsfelet simuleras, SQL:en som skulle köras granskas i stället.
"""
from contextlib import contextmanager

import psycopg
import pytest

import logger


def lock_error():
    return psycopg.errors.LockNotAvailable("canceling statement due to lock timeout")


class FakeCursor:
    def __init__(self, handler, executed):
        self._handler = handler
        self._executed = executed
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._executed.append(sql)
        self._row = self._handler(sql, params)      # får kasta, t.ex. LockNotAvailable

    def fetchone(self):
        return self._row

    def fetchall(self):
        return []


class FakeConn:
    def __init__(self, handler, executed):
        self._handler = handler
        self._executed = executed
        self.commits = 0

    def cursor(self):
        return FakeCursor(self._handler, self._executed)

    def commit(self):
        self.commits += 1


@pytest.fixture
def fake_db(monkeypatch):
    """logger.get_db mot en fejk-anslutning; handler(sql, params) styr svar/fel per fråga."""
    state = {"handler": lambda sql, params: None, "executed": [], "conns": []}

    @contextmanager
    def get_db(timeout=None):
        conn = FakeConn(state["handler"], state["executed"])
        state["conns"].append(conn)
        yield conn

    monkeypatch.setattr(logger, "get_db", get_db)
    monkeypatch.setattr(logger, "_car_columns_ok", set())
    monkeypatch.setattr(logger, "_bool_columns", None)
    monkeypatch.setattr(logger, "_load_breakdown_schema_ok", False)
    return state


def ddl(executed):
    return [s for s in executed if "ALTER TABLE" in s or "CREATE TABLE" in s]


# --- #788: _ensure_car_column -------------------------------------------------

def test_befintlig_bilkolumn_ger_ingen_ddl(fake_db):
    fake_db["handler"] = lambda sql, params: (1,) if "pg_attribute" in sql else None
    assert logger._ensure_car_column("volvo_ex40_soc", "soc") is True
    assert ddl(fake_db["executed"]) == []            # ingen ALTER = inget ACCESS EXCLUSIVE att krocka med
    # Cachad: andra minuten rör inte ens databasen.
    fake_db["executed"].clear()
    assert logger._ensure_car_column("volvo_ex40_soc", "soc") is True
    assert fake_db["executed"] == []


def test_ny_bilkolumn_skapas_en_gang(fake_db):
    fake_db["handler"] = lambda sql, params: None    # saknas i katalogen
    assert logger._ensure_car_column("volvo_ex40_soc", "soc") is True
    assert len(ddl(fake_db["executed"])) == 1
    assert any("lock_timeout" in s for s in fake_db["executed"])   # kort väntan, inte 5 s i huvudloopen


def test_bilkolumn_last_upptaget_ar_varning_och_forsoker_igen_nasta_minut(fake_db, capsys):
    def handler(sql, params):
        if "ALTER TABLE" in sql:
            raise lock_error()
        return None                                  # kolumnen saknas ännu
    fake_db["handler"] = handler
    assert logger._ensure_car_column("volvo_ex40_soc", "soc") is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out           # drift: telemetrin gör inga ärenden av ⚠️
    assert "volvo_ex40_soc" not in logger._car_columns_ok
    # Nästa minut, låset ledigt: skapas och cachas.
    fake_db["handler"] = lambda sql, params: None
    assert logger._ensure_car_column("volvo_ex40_soc", "soc") is True
    assert "volvo_ex40_soc" in logger._car_columns_ok


def test_bilkolumn_annat_fel_ar_fortfarande_programfel(fake_db, capsys):
    def handler(sql, params):
        raise RuntimeError("något annat gick sönder")
    fake_db["handler"] = handler
    assert logger._ensure_car_column("volvo_ex40_soc", "soc") is False
    assert "❌" in capsys.readouterr().out


def test_minutraden_sparas_utan_bilkolumnen_vid_laskonkurrens(fake_db, capsys):
    """#788 hela vägen: låst ALTER får inte fälla hela 1-minutsloggen."""
    def handler(sql, params):
        if "ALTER TABLE" in sql:
            raise lock_error()
        return None                                  # pg_attribute: saknas; information_schema: fetchall=[]
    fake_db["handler"] = handler
    logger.log_status(price=1.0, indoor=20, water=40, target_room=21, water_mode=0,
                      forward=30, retur=25, calc_forward=30, outdoor=5,
                      avg_l1=0, avg_l2=0, avg_l3=0, avg_tot=0, consumed_kwh=0, total_kwh=0,
                      cloud_cover=0, wind_speed=0, net_power=100, wind_dir=0,
                      solar_forecast_w=0, pump={}, car_data={"Volvo_Ex40_soc": 42})
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out
    inserts = [s for s in fake_db["executed"] if s.startswith("INSERT INTO sensor_log")]
    assert len(inserts) == 1 and "volvo_ex40_soc" not in inserts[0]


def test_minutlogg_last_upptaget_ar_varning(fake_db, capsys):
    def handler(sql, params):
        if sql.startswith("INSERT INTO sensor_log"):
            raise lock_error()
        return None
    fake_db["handler"] = handler
    logger.log_status(price=1.0, indoor=20, water=40, target_room=21, water_mode=0,
                      forward=30, retur=25, calc_forward=30, outdoor=5,
                      avg_l1=0, avg_l2=0, avg_l3=0, avg_tot=0, consumed_kwh=0, total_kwh=0,
                      cloud_cover=0, wind_speed=0, net_power=100, wind_dir=0,
                      solar_forecast_w=0, pump={})
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


# --- #789: log_load_breakdown --------------------------------------------------

def test_load_breakdown_befintlig_tabell_ger_ingen_ddl(fake_db):
    # extra_w + timestamp-index finns redan (katalogsvaret) -> ingen DDL alls.
    fake_db["handler"] = lambda sql, params: (True, "load_breakdown_timestamp_idx") if "pg_attribute" in sql else None
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500, extra={"lamp": 20}) is True
    assert ddl(fake_db["executed"]) == []            # förut: CREATE+ALTER varje minut
    assert any(s.strip().startswith("INSERT INTO load_breakdown") for s in fake_db["executed"])


def test_load_breakdown_ddl_last_upptaget_hoppar_over_minuten(fake_db, capsys):
    def handler(sql, params):
        if "CREATE TABLE" in sql or "ALTER TABLE" in sql:
            raise lock_error()
        return None                                  # tabellen/extra_w saknas ännu
    fake_db["handler"] = handler
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out
    # Nästa minut, låset ledigt: tabellen skapas och raden loggas.
    fake_db["handler"] = lambda sql, params: None
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is True
    assert ddl(fake_db["executed"])


def test_load_breakdown_insert_last_upptaget_hoppar_over_minuten(fake_db, capsys):
    def handler(sql, params):
        if "INSERT INTO load_breakdown" in sql:
            raise lock_error()                       # någon annans DDL håller ACCESS EXCLUSIVE
        return (True, "load_breakdown_timestamp_idx") if "pg_attribute" in sql else None
    fake_db["handler"] = handler
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_load_breakdown_annat_fel_ar_fortfarande_programfel(fake_db, capsys):
    def handler(sql, params):
        raise RuntimeError("något annat gick sönder")
    fake_db["handler"] = handler
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is False
    assert "❌" in capsys.readouterr().out


def query_canceled():
    err = psycopg.errors.QueryCanceled("canceling statement due to statement timeout")
    return err


def test_load_breakdown_insert_har_kort_tidsgrans(fake_db):
    """#1219: INSERT:en får inte vänta anslutningens 5 min statement_timeout."""
    fake_db["handler"] = lambda sql, params: (True, "load_breakdown_timestamp_idx") if "pg_attribute" in sql else None
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is True
    executed = fake_db["executed"]
    insert_at = next(i for i, s in enumerate(executed) if "INSERT INTO load_breakdown" in s)
    before = executed[:insert_at]
    assert any("statement_timeout" in s and "2s" in s for s in before)
    assert any("lock_timeout" in s and "1000" in s for s in before)


def test_load_breakdown_andra_minuten_fragar_inte_katalogen(fake_db):
    fake_db["handler"] = lambda sql, params: (True, "load_breakdown_timestamp_idx") if "pg_attribute" in sql else None
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is True
    fake_db["executed"].clear()
    assert logger.log_load_breakdown(2100, 500, 700, 300, 500) is True
    assert not any("pg_attribute" in s for s in fake_db["executed"])
    assert any("INSERT INTO load_breakdown" in s for s in fake_db["executed"])


def test_load_breakdown_statement_timeout_hoppar_over_minuten(fake_db, capsys):
    def handler(sql, params):
        if "INSERT INTO load_breakdown" in sql:
            raise query_canceled()
        return (True, "load_breakdown_timestamp_idx") if "pg_attribute" in sql else None
    fake_db["handler"] = handler
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_load_breakdown_pool_timeout_ar_varning(fake_db, capsys, monkeypatch):
    from psycopg_pool import PoolTimeout

    @contextmanager
    def boom(timeout=None):
        raise PoolTimeout("pool exhausted")
        yield  # pragma: no cover

    monkeypatch.setattr(logger, "get_db", boom)
    assert logger.log_load_breakdown(2000, 500, 700, 300, 500) is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_init_load_breakdown_statement_timeout_ar_varning(fake_db, capsys):
    def handler(sql, params):
        raise query_canceled()
    fake_db["handler"] = handler
    logger.init_load_breakdown_db()
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_init_load_breakdown_last_upptaget_ar_varning(fake_db, capsys):
    def handler(sql, params):
        if "CREATE TABLE" in sql or "ALTER TABLE" in sql:
            raise lock_error()
        return None
    fake_db["handler"] = handler
    logger.init_load_breakdown_db()                  # första loggminuten försöker igen
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_sparad_minut_loggas_bara_efter_start_och_fel(fake_db, capsys, monkeypatch):
    """Raden varje minut dränkte loggen (larsfrisk 2026-12-28). Minuten sparas ändå, och ett fel syns."""
    monkeypatch.setattr(logger, "_minute_saved", False)

    def minute(handler):
        fake_db["handler"] = handler
        logger.log_status(price=1.0, indoor=20, water=40, target_room=21, water_mode=0,
                          forward=30, retur=25, calc_forward=30, outdoor=5,
                          avg_l1=0, avg_l2=0, avg_l3=0, avg_tot=0, consumed_kwh=0, total_kwh=0,
                          cloud_cover=0, wind_speed=0, net_power=100, wind_dir=0,
                          solar_forecast_w=0, pump={})
        return capsys.readouterr().out

    def locked(sql, params):
        if sql.startswith("INSERT INTO sensor_log"):
            raise lock_error()

    ok = lambda sql, params: None
    assert "1-minutslogg sparad" in minute(ok)              # efter start
    assert "1-minutslogg sparad" not in minute(ok)          # normal drift
    assert sum(q.startswith("INSERT INTO sensor_log") for q in fake_db["executed"]) == 2
    assert "⚠️" in minute(locked)
    assert "1-minutslogg sparad" in minute(ok)              # fungerar igen efter felet
