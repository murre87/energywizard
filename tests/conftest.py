"""Tester för smartbox: en riktig Postgres (i GitHub som tjänst, lokalt i en behållare) och inga mockade databasanrop,
så att samma SQL som körs i drift också körs här."""
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))
sys.path.insert(0, str(ROOT / "tests"))
# Databasvariablerna först: moduler som logger och settings läser dem vid import, och vakten nedan importerar dem.
os.environ.setdefault("POSTGRES_USER", "postgres")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_DB", "smartbox_test")
# Enhetstesterna mockar HA-svar och förutsätter ett kopplat hus. Utan adress
# gör homeassistant numera inga nätverksförsök alls (EW-NSW4R), så testmiljön
# får en giltig låtsasadress; tester för okopplat läge sätter om fälten själva.
os.environ.setdefault("HA_URL", "http://ha.local:8123")
os.environ.setdefault("HA_TOKEN", "test-token")
from contract_guard import _contract_guard_install, contract_guard  # noqa: E402,F401  (kontraktsvakten: autouse-fixturer, se tests/contract_guard.py)
try:                                             # installeras redan här: testmoduler som gör "from battery_control import decide" ska få den vaktade funktionen
    import contract_guard as _cg
    _cg.install()
except Exception:                                # saknas något beroende är vakten bara av, inte ett fel för resten av sviten
    pass

@pytest.fixture(autouse=True)
def _restore_ha_globals():
    """homeassistant.reconfigure() skriver globaler (_BASE m.fl.) som
    monkeypatch inte återställer. Utan detta läcker ett tests okopplade
    läge (_BASE="") till efterföljande tester i full svit (EW-NSW4R)."""
    try:
        import homeassistant as ha
    except Exception:
        yield
        return
    orig = (ha._BASE, ha._HEADERS, ha._VERIFY, ha.HA_URL, ha.HA_TOKEN,
            ha._unconfigured_warned)
    rejected = dict(ha._rejected)
    # States-cachen är processglobal: ett test som lämnar t.ex. climate.spa
    # (utan min_temp) där får nästa tests cache-miss-validering att se en
    # träff och skicka ovaliderat (PR #1236: test_ha_retry_866 läckte till
    # test_issue_629_invalid_values). Isolera som backoff-dictarna nedan.
    saved_cache = ha._states_cache
    saved_items = dict(saved_cache)
    saved_cache.clear()
    for d in (ha._cmd_backoff, ha._offline_episode, ha._offline_checked_at, ha._refused_until,
              ha._fail_episodes, ha._read_backoff):
        d.clear()
    # _ha_fail["at"] inom 30 s stänger av läs-före-skriv (_already) - ett test
    # som simulerat HA-bortfall fick nästa tests set_select att skriva trots
    # samma värde (CI #1236, test_generic_drivers). Isolera den också.
    saved_ha_fail = dict(ha._ha_fail)
    ha._ha_fail.clear()
    ha._ha_fail["n"] = 0
    yield
    ha._states_cache = saved_cache
    saved_cache.clear()
    saved_cache.update(saved_items)
    for d in (ha._cmd_backoff, ha._offline_episode, ha._offline_checked_at, ha._refused_until,
              ha._fail_episodes, ha._read_backoff):
        d.clear()
    ha._ha_fail.clear()
    ha._ha_fail.update(saved_ha_fail)
    (ha._BASE, ha._HEADERS, ha._VERIFY, ha.HA_URL, ha.HA_TOKEN,
     ha._unconfigured_warned) = orig
    ha._rejected.clear()
    ha._rejected.update(rejected)


@pytest.fixture(autouse=True)
def _reset_db_breaker():
    """Databasbrytaren (env_errors) är processglobal med flit i drift. Ett test som simulerar
    databasbortfall via riktiga get_db öppnar den, och utan återställning faller efterföljande
    tester med DatabaseBackoff mot en frisk testdatabas (PR #1151: fem sådana fel)."""
    try:
        import env_errors
    except Exception:
        yield
        return
    env_errors._breaker.update(failures=[], opened_until=0.0,
                               backoff=env_errors.BREAKER_BASE_S, probe=False, probe_at=0.0)
    yield
    env_errors._breaker.update(failures=[], opened_until=0.0,
                               backoff=env_errors.BREAKER_BASE_S, probe=False, probe_at=0.0)


DB_HOST = os.environ.get("TEST_DB_HOST", "localhost")

SCHEMA = """
CREATE TABLE IF NOT EXISTS elpriser (time_start TIMESTAMPTZ PRIMARY KEY, sek_per_kwh NUMERIC);
CREATE TABLE IF NOT EXISTS weather_forecast (
    timestamp TIMESTAMPTZ PRIMARY KEY, temp NUMERIC, cloud_cover NUMERIC, wind_speed NUMERIC, wind_dir NUMERIC,
    precipitation_category NUMERIC, rain_probability NUMERIC, thunder_probability NUMERIC);
"""


@pytest.fixture(scope="session")
def db():
    """Anslutning till testdatabasen; skapar den om den saknas."""
    admin = psycopg.connect(f"host={DB_HOST} user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']} dbname=postgres", autocommit=True)
    if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (os.environ["POSTGRES_DB"],)).fetchone():
        admin.execute(f"CREATE DATABASE {os.environ['POSTGRES_DB']}")
    admin.close()
    conn = psycopg.connect(f"host={DB_HOST} user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']} dbname={os.environ['POSTGRES_DB']}", autocommit=True)
    conn.execute(SCHEMA)
    # Planning calls the learning code, which expects the settings table created
    # by production startup. Use that initializer on this same test connection.
    import settings

    @contextmanager
    def settings_connection():
        yield conn

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "get_db", settings_connection)
        settings.init_settings_db()
    # The initializer catches DB errors in production; make setup failures fatal here.
    assert conn.execute("SELECT id FROM system_settings WHERE id = 1").fetchone() == (1,)
    yield conn
    conn.close()


@pytest.fixture()
def smartbox(db, monkeypatch):
    """smartbox-moduler pekade mot testdatabasen (databasvärden är konstanter i modulerna)."""
    import logger

    monkeypatch.setattr(logger, "DB_HOST", DB_HOST)
    monkeypatch.setattr(logger, "_pool", None)
    logger.init_log_db()  # skapar sensor_log m.fl. som i drift
    db.execute("TRUNCATE elpriser, weather_forecast")
    yield logger
    if logger._pool is not None:
        logger._pool.close()
        logger._pool = None


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """I GitHub Actions: namnge fallerande tester som annotationer, så felet syns
    utan att öppna hela loggen (2026-12-17 föll pytest på main utan synlig orsak)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for report in terminalreporter.stats.get("failed", []) + terminalreporter.stats.get("error", []):
        detail = str(report.longrepr)[:1500].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        terminalreporter.write_line(f"::error title=pytest::{report.nodeid} :: {detail}")


@pytest.fixture(autouse=True)
def _weather_forecast_cache_isolering():
    """Vädercachen (#1241) får inte läcka mellan tester: en inläst prognos
    från ett test skulle annars dölja nästa tests INSERT i weather_forecast."""
    try:
        import weather
        weather.clear_forecast_cache()
    except Exception:
        pass
    yield
    try:
        import weather
        weather.clear_forecast_cache()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _funnel_pending_isolering():
    """Kommandokvittots minnesräknare får inte läcka mellan tester: ett bekräftat
    kommando i ett test blev first_command_ok i telemetritestet i CI (2026-12-17)."""
    try:
        import funnel
        funnel._pending.clear()
    except Exception:
        pass
    yield
    try:
        import funnel
        funnel._pending.clear()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _command_guard_isolering():
    """Kommandostoppets minne (command_guard) får inte läcka mellan tester:
    tre simulerade fel i ett test skulle annars stoppa samma kommando i
    nästa. I drift är minnet processglobalt med flit."""
    try:
        import command_guard
        command_guard.GUARD.reset()
    except Exception:
        pass
    yield
    try:
        import command_guard
        command_guard.GUARD.reset()
    except Exception:
        pass
