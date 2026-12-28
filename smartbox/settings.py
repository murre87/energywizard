import os
import psycopg
import pandas as pd
from contextlib import contextmanager

# Hämta inloggningsuppgifter från Docker-miljön
DB_HOST = os.environ.get("POSTGRES_HOST", "postgres-smartbox")  # Namnet på databastjänsten i docker-compose.yml
DB_USER = os.environ.get("POSTGRES_USER")
DB_PASS = os.environ.get("POSTGRES_PASSWORD")
DB_NAME = os.environ.get("POSTGRES_DB")

from psycopg_pool import ConnectionPool, PoolTimeout

_pool = None
# #716-#719: en anslutning som aldrig svarar (databasen nere, nätet borta) ska ge fel efter några sekunder, inte hänga
# huvudloopen tills operativsystemets TCP-gräns (flera minuter). Keepalive upptäcker en tyst död anslutning.
# #723/#730-#733/#737/#738: connect_timeout räcker inte - en fråga som väntar på ett lås (t.ex. DDL i schemaläsningen
# bakom en annan process transaktion) eller en fråga som själv går i minuter blockerade huvudloopen utan gräns, och
# stilleståndet rapporterades på frågans rad. lock_timeout ger fel efter 5 s låsväntan (anroparen faller tillbaka på
# senast kända/default), statement_timeout sätter ett tak på 5 min per fråga - långt över de tyngsta legitima
# frågorna (månadstoppar, 45 dygns lärdata) men under stilleståndsgränsens 15 min. Gäller båda poolerna (logger
# använder samma CONNECT_OPTS).
# idle_in_transaction_session_timeout (2026-12-25, hus 83189ec8): statement_timeout biter bara medan en fråga
# körs. En anslutning som lånats ut, öppnat en transaktion och sedan fastnat i Python (eller glömts) höll sin
# poolplats och sina lås för alltid - till slut var alla 20+20 platser borta i timmar och varje modul föll med
# PoolTimeout ("couldn't get a connection after 30 sec") + LoopStall i logger.get_db. Nu dödar Postgres en
# transaktion som legat stilla i 2 min mellan frågor, så poolen återhämtar sig själv. Inget legitimt get_db-block
# väntar på nät/sömn eller räknar i minuter mellan frågor (kontrollerat i hela smartbox/), så taket träffar bara
# fastnade anslutningar.
CONNECT_OPTS = ("connect_timeout=10 keepalives=1 keepalives_idle=60 keepalives_interval=10 keepalives_count=3 "
                "options='-c lock_timeout=5000 -c statement_timeout=300000 "
                "-c idle_in_transaction_session_timeout=120000'")


def _no_prepare(conn):
    """#585: efter fem likadana frågor förbereder psycopg dem på servern. Lägger en uppgradering till en kolumn
    (SELECT * FROM system_settings) felar frågan med "cached plan must not change result type" på varje
    anslutning som redan förberett den, tills anslutningen byts. Frågorna här är få och billiga: förbered aldrig."""
    conn.prepare_threshold = None


# #1286: poolens checkout-koll kör en tom fråga. getconn väntar högst poolens
# timeout, men själva kollen ligger utanför den väntan och ärvde frågetaket
# 5 min. En databas som tog emot anslutningen men inte svarade kunde därför
# hålla logger.get_db i flera minuter per lån, och huvudloopen stod still.
CHECK_STATEMENT_TIMEOUT = "2s"
QUERY_STATEMENT_TIMEOUT = "300s"


def check_connection_bounded(conn):
    """Som ConnectionPool.check_connection, men kollen får högst 2 s. Frågetaket
    återställs innan anslutningen lämnas ut, så tunga frågor har kvar 5 min."""
    autocommit = conn.autocommit
    try:
        if not autocommit:
            conn.autocommit = True
        conn.execute(f"SET statement_timeout = '{CHECK_STATEMENT_TIMEOUT}'")
        conn.execute("")
    finally:
        try:
            conn.execute(f"SET statement_timeout = '{QUERY_STATEMENT_TIMEOUT}'")
        except Exception:
            pass
        if not autocommit:
            try:
                conn.autocommit = False
            except Exception:
                pass


_SETTINGS_POOL_TIMEOUT_S = 10


def get_db_pool():
    global _pool
    if _pool is None:
        # #457: en anslutning som Postgres redan stängt (omstart, avbruten session) slängs innan frågan.
        # #815: begränsad pool-timeout så huvudloopen inte fastnar i 30 s per anrop om poolen är mättad.
        _pool = ConnectionPool(
            f"host={DB_HOST} user={DB_USER} password={DB_PASS} dbname={DB_NAME} " + CONNECT_OPTS,
            min_size=1, max_size=20, timeout=_SETTINGS_POOL_TIMEOUT_S, open=True,
            check=check_connection_bounded, configure=_no_prepare)
    return _pool

@contextmanager
def get_db(timeout=None):
    # Databasbrytaren (env_errors): svarade databasen inte nyss faller försöket direkt i stället för
    # att varje modul i huvudloopen väntar pool-timeouten var för sig (hus 684a1da6/556484fe).
    import env_errors
    if not env_errors.db_gate():
        raise env_errors.DatabaseBackoff(
            f"databasen svarade inte nyss, nytt försök om {env_errors.db_backoff_remaining():.0f} s")
    p = get_db_pool()
    eff_timeout = _SETTINGS_POOL_TIMEOUT_S if timeout is None else timeout
    try:
        with p.connection(timeout=eff_timeout) as conn:
            yield conn
    except BaseException as e:
        env_errors.db_failure(e)
        raise
    env_errors.db_success()


# Senast lyckade läsningen. En avbruten anslutning ska inte byta till fabriksvärden mitt i ett varv (#457).
_last_settings = None
_SETTINGS_RETRY_S = 2


def _connection_dropped(exc) -> bool:
    """Postgres stängde en anslutning poolen redan lämnat ut (#457: "consuming input failed: server closed the
    connection unexpectedly"). PoolTimeout är också OperationalError, men då finns ingen anslutning att prova om,
    och ett nytt försök skulle bara vänta poolens timeout en gång till."""
    if isinstance(exc, PoolTimeout):
        return False
    if not isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError)):
        return False
    msg = str(exc).lower()
    return (
        "server closed the connection" in msg
        or "consuming input failed" in msg
        or "connection is closed" in msg
        or "connection already closed" in msg
        or "ssl connection has been closed" in msg
        or getattr(exc, "sqlstate", None) in {"08003", "08006", "57P01"}
    )

def is_high_load_time(dt):
    """Effekttariffens höglasttid, ur inställningarna (#180, se nordpool.high_load_window). Var hårdkodad till
    Jönköping Energi (vardagar 07-20, nov-mars), som fortfarande är standard när inget är inställt."""
    import nordpool
    return nordpool.is_high_load_time(dt)

def init_settings_db():
    """Skapar inställningstabellen och lägger in standardvärden om den är tom."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS system_settings (
                        id INTEGER PRIMARY KEY,
                        cheap_hours_count INTEGER,
                        temp_cheap NUMERIC,
                        temp_expensive NUMERIC,
                        indoor_max NUMERIC,
                        indoor_min NUMERIC
                    )
                """)
                # Solprofilen (learning.get_solar_profile) sparas här. Kolumnerna skapas vid start: förut lades de till första gången profilen
                # lästes, och då väntade ett webbanrop med en öppen anslutning på sitt eget ALTER TABLE och hängde (ny installation).
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS solar_profile BYTEA, "
                            "ADD COLUMN IF NOT EXISTS solar_profile_time TIMESTAMPTZ")
                # Lägg in standardvärdena (id=1) om tabellen precis skapades
                cur.execute("""
                    INSERT INTO system_settings (id, cheap_hours_count, temp_cheap, temp_expensive, indoor_max, indoor_min)
                    VALUES (1, 8, 22.0, 20.0, 22.5, 19.0)
                    ON CONFLICT (id) DO NOTHING
                """)
                # Lägg till radiatorkolumner om de saknas (bakåtkompatibelt)
                for col, default in [
                    ("friggebod_target", 5.0),
                    ("friggebod_frost",  1.0),
                    ("garage_target",   12.0),
                    ("garage_frost",     4.0),
                    ("radiator_solar_w", 300),
                    ("spa_max_temp",    40.0),
                    ("spa_normal_temp", 34.0),
                    ("spa_low_temp",    15.0),
                    ("fuse_size_a",     25.0),
                ]:
                    cur.execute(f"""
                        ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS {col} NUMERIC DEFAULT {default}
                    """)
                    cur.execute(f"""
                        UPDATE system_settings SET {col} = {default} WHERE {col} IS NULL
                    """)

                for col in ["notify_spa_ready", "notify_ev_start", "notify_washer_start", "spa_force_heat", "notify_spa_open"]:
                    default_val = 'FALSE' if col == 'spa_force_heat' else 'TRUE'
                    cur.execute(f"ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS {col} BOOLEAN DEFAULT {default_val}")
                    cur.execute(f"UPDATE system_settings SET {col} = {default_val} WHERE {col} IS NULL")
                
                # Nya kolumner för spabad-schema
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_schedule_enabled BOOLEAN DEFAULT FALSE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_target_datetime TIMESTAMPTZ")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_target_temp NUMERIC")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_model_intercept NUMERIC")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_model_slope NUMERIC")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_cooling_model_intercept NUMERIC")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS spa_cooling_model_slope NUMERIC")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS power_limit_kw NUMERIC DEFAULT 10.0")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS power_limit_kw_bas NUMERIC DEFAULT 0.0")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS power_limit_kw_hog NUMERIC DEFAULT 0.0")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS ev_nissan_prio INTEGER DEFAULT 2")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS ev_tesla_prio INTEGER DEFAULT 1")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS away_mode_enabled BOOLEAN DEFAULT FALSE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS away_target_temp NUMERIC DEFAULT 15.0")
                cur.execute("UPDATE system_settings SET away_target_temp = 15.0 WHERE away_target_temp IS NULL")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS away_return_date TIMESTAMPTZ")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS away_lights_on_return TEXT DEFAULT ''")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS legionella_temp NUMERIC DEFAULT 60.0")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS legionella_days INTEGER DEFAULT 14")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS water_target_normal NUMERIC DEFAULT 50.0")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS peak_shaving_enabled BOOLEAN DEFAULT TRUE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS gemini_api_key TEXT DEFAULT ''")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS roi_hardware_cost NUMERIC DEFAULT 0.0")
                # Robotgräsklippare
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS mower_mowing_threshold_w NUMERIC DEFAULT 3.2")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS mower_charging_threshold_w NUMERIC DEFAULT 10.0")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS notify_mower_start BOOLEAN DEFAULT TRUE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS notify_mower_charging BOOLEAN DEFAULT TRUE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS notify_mower_idle BOOLEAN DEFAULT TRUE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS notify_mower_manual_toggle BOOLEAN DEFAULT TRUE")
                cur.execute("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS notify_mower_weather_toggle BOOLEAN DEFAULT TRUE")
                
                cur.execute("UPDATE system_settings SET notify_mower_start = TRUE WHERE notify_mower_start IS NULL")
                cur.execute("UPDATE system_settings SET notify_mower_charging = TRUE WHERE notify_mower_charging IS NULL")

            conn.commit()
        print("🗄️ Databas: Inställningstabellen är redo.")
    except Exception as e:
        print(f"❌ Kunde inte initiera inställnings-databasen: {e}")

def effective_indoor_max(indoor_max, temp_cheap) -> float:
    """Komforttaket som motorn faktiskt styr mot (#884).

    Taket får aldrig ligga under billigt-temperaturen + 1 °C: med billigt 23 °C och
    fabriks­taket 22,5 °C ligger huset normalt runt 23,5 °C, så överhettningsskyddet
    (gpm Prio 5) slog till dygnet runt trots att huset bara var 1 °C över önskat.
    Ett högre tak som användaren själv ställt in gäller som det är."""
    try:
        stored = float(indoor_max) if indoor_max is not None else 22.5
    except (TypeError, ValueError):
        stored = 22.5
    try:
        floor = float(temp_cheap) + 1.0 if temp_cheap is not None else 22.5
    except (TypeError, ValueError):
        floor = 22.5
    return max(stored, floor)


def effective_temp_pair(temp_cheap, temp_expensive) -> tuple:
    """(billigt, dyrt) som motorn faktiskt styr mot (nattloop 2026-12-17:
    lagrat par kunde vara omvänt, temp_cheap < temp_expensive, och UI
    visade det råa paret medan motorn klampade i tysthet). Dyrt klampas
    till billigt - 0,5 °C; samma regel i motor, webb och app."""
    try:
        cheap = float(temp_cheap) if temp_cheap is not None else 22.0
    except (TypeError, ValueError):
        cheap = 22.0
    try:
        expensive = float(temp_expensive) if temp_expensive is not None else 20.0
    except (TypeError, ValueError):
        expensive = 20.0
    if expensive >= cheap:
        expensive = cheap - 0.5
    return cheap, expensive


def get_settings(_retry=True):
    """Hämtar de aktuella inställningarna från databasen.

    En anslutning som Postgres redan stängt (#457) provas en gång till, med kort väntan. Misslyckas även det
    behålls senast lästa värden i stället för fabriksvärdena: annars kan ett varv styra med 25 A säkring och
    effekttaket på trots att huset ställt in något annat. Fabriksvärdena används bara när ingen läsning ännu
    lyckats. Andra fel (SQL, typomvandling) loggas som förut och ger fabriksvärden."""
    global _last_settings
    # Failsafe: Om databasen strular, använd dessa standardvärden
    defaults = {
        "cheap_hours_count":  8,
        "temp_cheap":         22.0,
        "temp_expensive":     20.0,
        "indoor_max":         22.5,
        "indoor_min":         19.0,
        "spa_max_temp":       40.0,
        "spa_normal_temp":    34.0,
        "notify_spa_ready":   True,
        "notify_ev_start":    True,
        "notify_washer_start":True,
        "notify_spa_open":    True,
        "spa_low_temp":       15.0,
        "spa_force_heat":     False,
        "spa_schedule_enabled": False,
        "spa_target_datetime": None,
        "spa_target_temp":    None,
        "spa_model_intercept": None,
        "spa_model_slope":    None,
        "power_limit_kw":     10.0,
        "power_limit_kw_bas": 0.0,
        "power_limit_kw_hog": 0.0,
        "fuse_size_a":        25.0,
        "ev_nissan_prio":     2,
        "ev_tesla_prio":      1,
        "away_mode_enabled":  False,
        "away_target_temp":   15.0,
        "away_return_date":   None,
        "away_lights_on_return": "",
        "peak_shaving_enabled": True,
        "gemini_api_key": "",
        "roi_hardware_cost": 0.0,
        "mower_mowing_threshold_w": 3.2,
        "mower_charging_threshold_w": 10.0,
        "notify_mower_start": True,
        "notify_mower_charging": True,
        "notify_mower_idle": True,
        "notify_mower_manual_toggle": True,
        "notify_mower_weather_toggle": True,
    }
    try:
        with get_db(timeout=None if _retry else _SETTINGS_RETRY_S) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT *
                    FROM system_settings WHERE id = 1
                """)
                row = cur.fetchone()
                db_settings = {}
                if row:
                    colnames = [desc[0] for desc in cur.description]
                    db_settings = dict(zip(colnames, row))

                # Använd värden från databasen, men fall tillbaka på defaults om en nyckel saknas
                result = defaults.copy()
                if db_settings:
                    for k, v in db_settings.items():
                        if v is not None:
                            result[k] = v
                
                # Vissa värden behöver typomvandlas för main.py
                result["cheap_hours_count"] = int(result["cheap_hours_count"])
                result["temp_cheap"]        = float(result["temp_cheap"])
                result["temp_expensive"]    = float(result["temp_expensive"])
                if result["temp_expensive"] >= result["temp_cheap"]:
                    # Inverterat par i DB (äldre installation): klampa defensivt
                    # så prisstyrningen aldrig går baklänges. Varna en gång per
                    # värdepar, inte vid varje läsning (20 ggr/7 min hos Emil).
                    _pair = (result["temp_cheap"], result["temp_expensive"])
                    if globals().get("_temp_pair_warned") != _pair:
                        globals()["_temp_pair_warned"] = _pair
                        print(f"⚠️ temp_expensive {result['temp_expensive']:g} >= temp_cheap "
                              f"{result['temp_cheap']:g} — klampas till {result['temp_cheap'] - 0.5:g}")
                    result["temp_cheap"], result["temp_expensive"] = effective_temp_pair(
                        result["temp_cheap"], result["temp_expensive"])
                result["indoor_max"]        = effective_indoor_max(result["indoor_max"], result["temp_cheap"])  # #884
                result["indoor_min"]        = float(result["indoor_min"])
                result["power_limit_kw"]    = float(result["power_limit_kw"])
                result["power_limit_kw_bas"]= float(result["power_limit_kw_bas"]) if result.get("power_limit_kw_bas") is not None else 0.0
                result["power_limit_kw_hog"]= float(result["power_limit_kw_hog"]) if result.get("power_limit_kw_hog") is not None else 0.0
                result["fuse_size_a"]       = float(result["fuse_size_a"]) if result.get("fuse_size_a") is not None else 25.0
                
                result["spa_target_temp"]   = float(result["spa_target_temp"]) if result.get("spa_target_temp") is not None else None
                result["spa_max_temp"]      = float(result["spa_max_temp"]) if result.get("spa_max_temp") is not None else 40.0
                result["spa_normal_temp"]   = float(result["spa_normal_temp"]) if result.get("spa_normal_temp") is not None else 34.0
                result["spa_low_temp"]      = float(result["spa_low_temp"]) if result.get("spa_low_temp") is not None else 15.0
                result["water_target_normal"]= float(result["water_target_normal"]) if result.get("water_target_normal") is not None else 50.0
                result["legionella_temp"]   = float(result["legionella_temp"]) if result.get("legionella_temp") is not None else 60.0
                result["ev_nissan_prio"]    = int(result.get("ev_nissan_prio", 2))
                result["ev_tesla_prio"]     = int(result.get("ev_tesla_prio", 1))
                result["away_mode_enabled"] = bool(result.get("away_mode_enabled", False))
                result["away_target_temp"]  = float(result["away_target_temp"]) if result.get("away_target_temp") is not None else 15.0
                result["away_return_date"]  = result.get("away_return_date")
                result["away_lights_on_return"] = result.get("away_lights_on_return", "")
                result["peak_shaving_enabled"] = bool(result.get("peak_shaving_enabled", True))
                result["gemini_api_key"] = db_settings.get("gemini_api_key", "")
                result["roi_hardware_cost"] = float(db_settings.get("roi_hardware_cost", 0.0)) if db_settings.get("roi_hardware_cost") is not None else 0.0
                result["mower_mowing_threshold_w"] = float(db_settings.get("mower_mowing_threshold_w", 3.2))
                result["mower_charging_threshold_w"] = float(db_settings.get("mower_charging_threshold_w", 10.0))
                result["notify_mower_start"] = bool(db_settings.get("notify_mower_start", True))
                result["notify_mower_charging"] = bool(db_settings.get("notify_mower_charging", True))
                result["notify_mower_idle"] = bool(db_settings.get("notify_mower_idle", True))
                result["notify_mower_manual_toggle"] = bool(db_settings.get("notify_mower_manual_toggle", True))
                result["notify_mower_weather_toggle"] = bool(db_settings.get("notify_mower_weather_toggle", True))
                
                _last_settings = dict(result)
                return result
    except Exception as e:
        if _retry and _connection_dropped(e):
            return get_settings(_retry=False)
        if not _retry and _last_settings is not None:
            print(f"⚠️ Fel vid läsning av inställningar, behåller senast lästa: {e}")
            return dict(_last_settings)
        if _last_settings is not None and type(e).__name__ in ("PoolTimeout", "DatabaseBackoff"):
            # Databasen svarar inte (poolen tom eller brytaren pausar): senast lästa värden gäller,
            # aldrig fabriksvärdena mitt i drift (25 A säkring). ❌ som förut: telemetrikroken
            # grupperar den som DatabaseUnavailable och aviserar användaren (env_errors).
            print(f"❌ Databasen svarar inte vid läsning av inställningar, behåller senast lästa: {e}")
            return dict(_last_settings)
        print(f"❌ Fel vid läsning av inställningar: {e}")

    return {**defaults, "indoor_max": effective_indoor_max(defaults["indoor_max"], defaults["temp_cheap"])}

def set_fuse_size_from_house_config(house_cfg: dict) -> None:
    """Huvudsäkringen ur installationen (fuse.main_fuse_a) gäller tills man ändrar den i appen (issue #129: filens
    16 A användes aldrig, motorn läste bara inställningen som börjar på 25 A). Körs vid start: står inställningen
    kvar på fabriksvärdet 25 A och filen anger något annat, skrivs filens värde in."""
    try:
        if not house_cfg.get("_fuse_in_file"):
            return
        want = float((house_cfg.get("fuse") or {}).get("main_fuse_a"))
        if not 6 <= want <= 200:
            return
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT fuse_size_a FROM system_settings LIMIT 1")
                row = cur.fetchone()
                if row is not None and (row[0] is None or float(row[0]) == 25.0) and want != 25.0:
                    cur.execute("UPDATE system_settings SET fuse_size_a = %s", (want,))
                    conn.commit()
                    print(f"⚡ Huvudsäkring: {want:.0f} A ur house_config.yaml (ändras sedan i appens inställningar).")
    except Exception as e:
        print(f"⚠️ Kunde inte läsa in huvudsäkringen ur installationen: {e}")


# Komfortbandets gränser, samma som ewapp:s SETTING_RULES (webb/app) - en sanning per yta, håll dem i synk.
INDOOR_MIN_RANGE = (15.0, 23.0)
INDOOR_MAX_RANGE = (19.0, 27.0)
_INDOOR_FACTORY = {"indoor_min": 19.0, "indoor_max": 22.5}


def set_comfort_band_from_house_config(house_cfg: dict) -> None:
    """Komfortbandet (#884) vid start, samma princip som säkringen (#129):

    - `heat_pump: indoor_min / indoor_max` i house_config.yaml skrivs in så länge
      inställningen står kvar på fabriksvärdet (19,0 / 22,5 °C) - det som ändrats
      i webben/appen vinner sedan och skrivs aldrig över av filen.
    - Taket lyfts till billigt-temperaturen + 1 °C om det ligger lägre (och sparas),
      så ett hus som redan ställt billigt 23 °C slipper överhettningsskydd dygnet
      runt utan att först behöva hitta den nya kontrollen. Motorn räknar dessutom
      alltid med effective_indoor_max(), så bandet håller även om databasen ändras
      för hand medan motorn kör."""
    try:
        hp = (house_cfg or {}).get("heat_pump") or {}
        want = {}
        for key, (lo, hi) in (("indoor_min", INDOOR_MIN_RANGE), ("indoor_max", INDOOR_MAX_RANGE)):
            if hp.get(key) is not None:
                v = float(hp[key])
                if lo <= v <= hi:
                    want[key] = v
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT indoor_min, indoor_max, temp_cheap FROM system_settings WHERE id = 1")
                row = cur.fetchone()
                if row is None:
                    return
                cur_min = float(row[0]) if row[0] is not None else _INDOOR_FACTORY["indoor_min"]
                cur_max = float(row[1]) if row[1] is not None else _INDOOR_FACTORY["indoor_max"]
                cheap = float(row[2]) if row[2] is not None else 22.0
                new_min = want.get("indoor_min", cur_min) if cur_min == _INDOOR_FACTORY["indoor_min"] else cur_min
                new_max = want.get("indoor_max", cur_max) if cur_max == _INDOOR_FACTORY["indoor_max"] else cur_max
                if new_min >= new_max:      # filen får aldrig vända bandet ut och in
                    print(f"⚠️ Komfortbandet i house_config.yaml ignoreras: lägst {new_min:g} °C måste vara under högst {new_max:g} °C.")
                    new_min, new_max = cur_min, cur_max
                lifted = effective_indoor_max(new_max, cheap)
                if (new_min, lifted) == (cur_min, cur_max):
                    return
                cur.execute("UPDATE system_settings SET indoor_min = %s, indoor_max = %s WHERE id = 1", (new_min, lifted))
                conn.commit()
                src = " ur house_config.yaml" if want else ""
                print(f"🌡️ Komfortband: {new_min:g}–{lifted:g} °C{src} (ändras sedan på Värmepump-sidan eller i appen).")
    except Exception as e:
        print(f"⚠️ Kunde inte läsa in komfortbandet: {e}")


def _migrate_schedule_car_id(cur, table_name):
    """Remove the legacy 20-character limit without changing configured car IDs (#232)."""
    cur.execute("""
        SELECT character_maximum_length FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s AND column_name = 'car_id'
    """, (table_name,))
    column = cur.fetchone()
    if column and column[0] is not None:
        cur.execute(psycopg.sql.SQL("ALTER TABLE {} ALTER COLUMN car_id TYPE TEXT").format(
            psycopg.sql.Identifier(table_name)))


# Schemat säkras en gång per (databas, schema) och process, inte vid varje läsning: get_ev_schedule/get_climate_schedule
# anropas i huvudloopens minut-/kvartsvarv, och CREATE/ALTER TABLE tar ett exklusivt lås även när tabellen redan finns.
# Bakom en annan process öppna transaktion väntade läsningen utan gräns och huvudloopen stod still (#732, #733; nu
# dessutom avgränsat av lock_timeout i CONNECT_OPTS). Nyckeln läses ur anslutningen så att ett annat schema (tester,
# återställd databas) säkras på nytt; försvinner tabellen ändå rensas nyckeln vid UndefinedTable nedan.
_schema_ensured: set = set()


def _ensure_schema_once(key, cur, ensure):
    cur.execute("SELECT current_database(), current_schema()")
    token = (key,) + tuple(cur.fetchone())
    if token not in _schema_ensured:
        ensure(cur)
        _schema_ensured.add(token)
    return token


def _ensure_climate_schedule(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS climate_schedule (
            car_id TEXT PRIMARY KEY,
            target_time TIME,
            target_temp NUMERIC,
            enabled BOOLEAN DEFAULT FALSE
        )
    """)
    cur.execute("ALTER TABLE climate_schedule ADD COLUMN IF NOT EXISTS hold_min INTEGER DEFAULT 0")
    _migrate_schedule_car_id(cur, "climate_schedule")
    _ensure_climate_week_table(cur)


def get_climate_schedule(car_ids=None):
    """Hämtar klimatschemat från databasen - en rad per bil i installationen (car_ids), inga fasta bilnamn."""
    import car_climate_schedule as _cc
    schedule = {c: {'enabled': False, 'target_time': '07:00', 'target_temp': 21.0, 'hold_min': 0, 'week': _cc.default_week()} for c in (car_ids or [])}
    token = None
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                token = _ensure_schema_once("climate_schedule", cur, _ensure_climate_schedule)
            conn.commit()
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM climate_schedule")
                rows = cur.fetchall()
                colnames = [desc[0] for desc in cur.description] if cur.description else []
            for row in rows:
                r = dict(zip(colnames, row))
                car = r['car_id']
                if car in schedule or car_ids is None:
                    schedule[car] = {
                        'enabled': r['enabled'],
                        'target_time': r['target_time'].strftime('%H:%M'),
                        'target_temp': float(r['target_temp']),
                        'hold_min': int(r['hold_min']) if 'hold_min' in r and r['hold_min'] == r['hold_min'] and r['hold_min'] is not None else 0
                    }
                    # Äldre installationer har bara en tid per bil: den gäller först alla dagar som första tiden
                    schedule[car]['week'] = _cc.default_week(bool(r['enabled']), schedule[car]['target_time'])
            with conn.cursor() as cur:
                cur.execute("SELECT car_id, day, slot, enabled, target_time FROM climate_schedule_week")
                for car, day, slot, en, tm in cur.fetchall():
                    if car in schedule and 0 <= day < 7 and 0 <= slot < 2:
                        if not schedule[car].get('_week_saved'):
                            schedule[car]['week'] = _cc.default_week()
                            schedule[car]['_week_saved'] = True
                        schedule[car]['week'][day][slot] = {'enabled': bool(en), 'time': tm.strftime('%H:%M')}
            for v in schedule.values():
                v.pop('_week_saved', None)
                v['enabled'] = _cc.week_enabled(v['week'])
    except Exception as e:
        if isinstance(e, psycopg.errors.UndefinedTable):
            _schema_ensured.discard(token)      # tabellen försvann: säkra schemat igen nästa läsning
        print(f"❌ Kunde inte ladda klimatschema: {e}")
    return schedule


def _ensure_climate_week_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS climate_schedule_week (
            car_id TEXT NOT NULL,
            day SMALLINT NOT NULL,
            slot SMALLINT NOT NULL,
            enabled BOOLEAN DEFAULT FALSE,
            target_time TIME,
            PRIMARY KEY (car_id, day, slot)
        )
    """)

def _empty_week():
    return {i: {'enabled': False, 'target_time': '07:00', 'target_soc': 100, 'panic_mode': False} for i in range(7)}

def get_ev_schedule(car_ids=None):
    """Hämtar laddningsschemat från databasen - en vecka per bil i installationen (car_ids). Förut fasta nycklarna
    nissan/tesla: andra bilars scheman ignorerades och "Nissan" syntes i hus utan Nissan."""
    schedule = {c: _empty_week() for c in (car_ids or [])}
    token = None
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                token = _ensure_schema_once("ev_charging_schedule", cur, _ensure_ev_charging_schedule)
            conn.commit()

            with conn.cursor() as cur:
                cur.execute("SELECT * FROM ev_charging_schedule")
                rows = cur.fetchall()
                colnames = [desc[0] for desc in cur.description] if cur.description else []
            for row in rows:
                r = dict(zip(colnames, row))
                car = r['car_id']
                day = r['day_of_week']
                if car_ids is None and car not in schedule:
                    schedule[car] = _empty_week()
                if car in schedule and 0 <= day <= 6:
                    schedule[car][day] = {
                        'enabled': r['enabled'],
                        'target_time': r['target_time'].strftime('%H:%M'),
                        'target_soc': int(r['target_soc']),
                        'panic_mode': bool(r.get('panic_mode', False))
                    }
    except psycopg.errors.UndefinedTable:
        # Tabellen finns inte, returnera default. Den skapas av app.py eller nästa körning.
        _schema_ensured.discard(token)
        print("⚠️ Tabellen ev_charging_schedule finns inte, använder standardschema.")
    except Exception as e:
        print(f"❌ Kunde inte ladda EV-schema: {e}")
    return schedule

def _ensure_ev_charging_schedule(cur):
    """Skapa tabell + migrera car_id/panic_mode innan sparning (#298)."""
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ev_charging_schedule (
            car_id TEXT,
            day_of_week INTEGER,
            target_time TIME,
            target_soc INTEGER DEFAULT 100,
            enabled BOOLEAN DEFAULT FALSE,
            panic_mode BOOLEAN DEFAULT FALSE,
            PRIMARY KEY (car_id, day_of_week)
        )
    """)
    _migrate_schedule_car_id(cur, "ev_charging_schedule")
    cur.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='ev_charging_schedule'
          AND column_name='panic_mode'
    """)
    if cur.fetchone() is None:
        cur.execute("ALTER TABLE ev_charging_schedule ADD COLUMN panic_mode BOOLEAN DEFAULT FALSE")


def save_ev_schedule_db(car_id, schedule_data):
    """Sparar en hel veckas EV-schema för en specifik bil."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                _ensure_ev_charging_schedule(cur)
                for day, data in schedule_data.items():
                    cur.execute("""
                        INSERT INTO ev_charging_schedule (car_id, day_of_week, target_time, enabled, target_soc, panic_mode)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (car_id, day_of_week) DO UPDATE SET
                            target_time = EXCLUDED.target_time,
                            enabled = EXCLUDED.enabled,
                            target_soc = EXCLUDED.target_soc,
                            panic_mode = EXCLUDED.panic_mode
                    """, (car_id, day, data['target_time'], data['enabled'], data['target_soc'], data.get('panic_mode', False)))
            conn.commit()
    except Exception as e:
        print(f"❌ Kunde inte spara schema för {car_id}: {e}")

def save_ev_schedule_day(car_id, day_of_week, target_time, target_soc, enabled, panic_mode=False):
    """Sparar eller uppdaterar en enskild dag i EV-schemat."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                _ensure_ev_charging_schedule(cur)
                cur.execute("""
                    INSERT INTO ev_charging_schedule (car_id, day_of_week, target_time, target_soc, enabled, panic_mode)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (car_id, day_of_week) DO UPDATE SET 
                        target_time = EXCLUDED.target_time, 
                        target_soc = EXCLUDED.target_soc, 
                        enabled = EXCLUDED.enabled,
                        panic_mode = EXCLUDED.panic_mode
                """, (car_id, day_of_week, target_time, target_soc, enabled, panic_mode))
            conn.commit()
    except Exception as e:
        print(f"❌ Fel vid auto-schema för {car_id}: {e}")

def save_climate_schedule_db(car_id, enabled, target_time, target_temp, hold_min=0, week=None):
    """Sparar klimatschemat för en elbil."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS climate_schedule (
                        car_id TEXT PRIMARY KEY,
                        target_time TIME,
                        target_temp NUMERIC,
                        enabled BOOLEAN DEFAULT FALSE
                    )
                """)
                cur.execute("ALTER TABLE climate_schedule ADD COLUMN IF NOT EXISTS hold_min INTEGER DEFAULT 0")
                _migrate_schedule_car_id(cur, "climate_schedule")
                cur.execute("""
                    INSERT INTO climate_schedule (car_id, target_time, target_temp, enabled, hold_min)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (car_id) DO UPDATE SET target_time = EXCLUDED.target_time, target_temp = EXCLUDED.target_temp,
                        enabled = EXCLUDED.enabled, hold_min = EXCLUDED.hold_min
                """, (car_id, target_time, target_temp, enabled, int(hold_min or 0)))
                import car_climate_schedule as _cc
                wk = week if week is not None else _cc.default_week(enabled, str(target_time)[:5])
                _ensure_climate_week_table(cur)
                for d, day in enumerate(wk):
                    for k, sl in enumerate(day):
                        cur.execute("""
                            INSERT INTO climate_schedule_week (car_id, day, slot, enabled, target_time) VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (car_id, day, slot) DO UPDATE SET enabled = EXCLUDED.enabled, target_time = EXCLUDED.target_time
                        """, (car_id, d, k, bool(sl["enabled"]), sl["time"]))
            conn.commit()
        return True
    except Exception as e:
        print(f"❌ Fel vid sparning av klimatschema för {car_id}: {e}")
        return False
