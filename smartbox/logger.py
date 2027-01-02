from local_sql import local_sql
import json
import math
import re
import os
import hot_water_power
import energy_source_evidence
from psycopg.types.json import Jsonb
import threading
import psycopg
import pandas as pd
from datetime import datetime
from contextlib import contextmanager
import zoneinfo
import settings
import car_log

SWE_TZ = zoneinfo.ZoneInfo("Europe/Stockholm")


def _local_tz():
    try:
        import nordpool
        return nordpool.price_timezone()
    except Exception:
        return SWE_TZ

DB_HOST = os.environ.get("POSTGRES_HOST", "postgres-smartbox")
DB_USER = os.environ.get("POSTGRES_USER")
DB_PASS = os.environ.get("POSTGRES_PASSWORD")
DB_NAME = os.environ.get("POSTGRES_DB")

from psycopg_pool import ConnectionPool

_pool = None
_pool_lock = threading.Lock()
def _no_prepare(conn):
    """#585: se settings._no_prepare - SELECT * mot en tabell som en uppgradering ändrar får annars bestående fel."""
    conn.prepare_threshold = None


def get_db_pool():
    global _pool
    if _pool is None:
        # First use can race between background readers and log writers. Do not
        # allocate extra pools whose worker threads/connections would be orphaned.
        with _pool_lock:
            if _pool is None:
                # #457: samma kontroll som settings-poolen, så en död anslutning inte används till loggen.
                _pool = ConnectionPool(
                    f"host={DB_HOST} user={DB_USER} password={DB_PASS} dbname={DB_NAME} " + settings.CONNECT_OPTS,
                    min_size=1, max_size=20, timeout=10, open=True, check=ConnectionPool.check_connection,
                    configure=_no_prepare)
    return _pool

@contextmanager
def get_db(timeout=None):
    # Samma delade databasbrytare som settings.get_db (env_errors): en databas som inte svarar ska
    # ge direkt fallback, inte 10 s poolväntan per modul i huvudloopen (hus 684a1da6/556484fe).
    import env_errors
    if not env_errors.db_gate():
        raise env_errors.DatabaseBackoff(
            f"databasen svarade inte nyss, nytt försök om {env_errors.db_backoff_remaining():.0f} s")
    p = get_db_pool()
    try:
        with p.connection(timeout=timeout) as conn:
            yield conn
    except BaseException as e:
        env_errors.db_failure(e)
        raise
    env_errors.db_success()


def _is_lock_contention(e) -> bool:
    """#788/#789: lock_timeout (5 s, settings.CONNECT_OPTS) ger LockNotAvailable när en annan transaktion
    (webbens historikfrågor, årssammanställningar, en överlappande uppgradering) håller ett lås på tabellen.
    Det är drift, inte programfel: ⚠️ i stället för ❌ (telemetrin gör ärenden av ❌-rader), hoppa över
    minuten och försök igen nästa - låshållaren är klar då. Klassnamn/sqlstate som DiskFull-kollen nedan,
    så att det går att simulera i tester."""
    return e.__class__.__name__ == "LockNotAvailable" or getattr(e, "sqlstate", None) == "55P03"

def _is_undefined_column(e) -> bool:
    """En kolumn som koden skriver saknas i sensor_log (sqlstate 42703)."""
    return e.__class__.__name__ == "UndefinedColumn" or getattr(e, "sqlstate", None) == "42703"


def _is_query_canceled(e) -> bool:
    """statement_timeout (5 min, settings.CONNECT_OPTS) avbröt frågan (sqlstate 57014): databasen hann inte
    svara i tid, t.ex. bakom en lång låskö. Drift, inte programfel - samma klassning som LockNotAvailable."""
    return e.__class__.__name__ == "QueryCanceled" or getattr(e, "sqlstate", None) == "57014"


def _is_db_unavailable(e) -> bool:
    """Poolen var tom, brytaren pausar eller servern tar inte emot fler anslutningar. Drift, inte programfel."""
    return e.__class__.__name__ in ("PoolTimeout", "DatabaseBackoff", "TooManyConnections")


def _undefined_column_name(e) -> str | None:
    """Kolumnnamnet ur UndefinedColumn-felet (diag först, annars meddelandet), eller None."""
    name = getattr(getattr(e, "diag", None), "column_name", None)
    if name:
        return name
    m = re.search(r'column "([^"]+)"', str(e))
    return m.group(1) if m else None


# Migreringen i init_log_db körs bara vid start, i en enda transaktion. Föll den (t.ex. LockNotAvailable när webben
# läste sensor_log under uppgraderingen) saknades nya kolumner tills nästa omstart, och 1-minutsloggen föll varje
# minut med UndefinedColumn (hgw_running, 2026-12-12). log_status kör därför om migreringen, högst var 10:e minut.
SCHEMA_RETRY_S = 600
_schema_retry_at = 0.0


_missing_log_columns: set = set()
_minute_saved = False      # förra minuten sparades: då säger loggen inget om nästa (larsfrisk 2026-12-28)


def _heal_schema(now: float | None = None) -> bool:
    """Kör om migreringen om det inte gjorts nyss. True om migreringen lyckades den här gången.

    #868: förut returnerades True även när migreringen föll (t.ex. på låskonkurrens), och minuterna fram
    till nästa försök loggades som ❌ UndefinedColumn - telemetrin gjorde ärenden av dem trots att felet
    redan var känt och under åtgärd. Nu sparas minuten utan den saknade kolumnen (se log_status) och
    migreringen provas igen efter SCHEMA_RETRY_S tills den går igenom."""
    global _schema_retry_at
    import time as _time
    now = _time.time() if now is None else now
    if now < _schema_retry_at:
        return False
    _schema_retry_at = now + SCHEMA_RETRY_S
    if init_log_db():
        _missing_log_columns.clear()
        return True
    return False


# Alla kolumner log_status skriver (utöver bastabellens). Migreringen nedan lägger bara till dem som
# verkligen saknas: en ALTER TABLE tar ACCESS EXCLUSIVE på sensor_log även som no-op (#788), och en
# väntande exklusiv låsbegäran blockerar i Postgres låskö alla nya läsningar bakom sig - det var så
# webbens historikfrågor och motorns egna frågor föll med QueryCanceled/PoolTimeout (#868/#937/#871/#457)
# varje gång migreringen kördes om vid start eller heal. Katalogkollen tar inget lås på tabellen.
_SENSOR_LOG_COLUMNS = (
    ("forward_temp", "NUMERIC"), ("return_temp", "NUMERIC"), ("calc_forward_temp", "NUMERIC"), ("outdoor_temp", "NUMERIC"),
    ("avg_w_l1", "NUMERIC"), ("avg_w_l2", "NUMERIC"), ("avg_w_l3", "NUMERIC"), ("avg_w_tot", "NUMERIC"),
    ("consumed_kwh", "NUMERIC"), ("total_kwh", "NUMERIC"), ("cloud_cover", "NUMERIC"), ("wind_speed", "NUMERIC"),
    ("net_power", "NUMERIC"), ("wind_dir", "NUMERIC"), ("solar_forecast_w", "NUMERIC"), ("solar_limit_pct", "NUMERIC"),
    ("water_temp_mid", "NUMERIC"), ("water_temp_top", "NUMERIC"), ("water_temp_start_sensor", "NUMERIC"), ("hc_forward_temp", "NUMERIC"), ("brine_in_temp", "NUMERIC"), ("brine_out_temp", "NUMERIC"),
    ("hot_gas_temp", "NUMERIC"), ("suction_gas_temp", "NUMERIC"), ("compressor_temp", "NUMERIC"), ("drain_pan_temp", "NUMERIC"),
    ("compressor_power_kw", "NUMERIC"), ("compressor_speed_pct", "NUMERIC"), ("compressor_running", "SMALLINT"), ("pump_heat_running", "SMALLINT"),
    ("pump_radiator_running", "SMALLINT"), ("alarm_active", "SMALLINT"), ("alarm_code", "SMALLINT"), ("compr_kwh_total", "NUMERIC"),
    ("compr_kwh_heating", "NUMERIC"), ("compr_kwh_hotwater", "NUMERIC"), ("compressor_runtime_h", "NUMERIC"), ("compressor_starts", "NUMERIC"),
    ("water_setpoint", "NUMERIC"), ("cop", "NUMERIC"), ("pv_power_w", "NUMERIC"), ("pv_estimated", "SMALLINT"), ("battery_soc", "NUMERIC"),
    ("battery_power_w", "NUMERIC"), ("battery_plan_id", "TEXT"), ("battery_plan_rule", "TEXT"), ("inverter_status", "SMALLINT"),
    ("solar_today_kwh", "NUMERIC"), ("temp_matter_1", "NUMERIC"), ("temp_matter_2", "NUMERIC"), ("temp_matter_3", "NUMERIC"),
    ("temp_esp", "NUMERIC"), ("indoor_humidity", "NUMERIC"), ("hum_matter_1", "NUMERIC"), ("hum_matter_2", "NUMERIC"),
    ("hum_matter_3", "NUMERIC"), ("hum_esp", "NUMERIC"), ("ev_power_kw", "NUMERIC"), ("ev_current_a", "NUMERIC"),
    ("ev_dynamic_limit_a", "NUMERIC"), ("ev_session_kwh", "NUMERIC"), ("ev_status", "VARCHAR(50)"), ("ev_carport_power_kw", "NUMERIC"),
    ("ev_carport_status", "VARCHAR(50)"), ("nissan_soc", "NUMERIC"), ("tesla_soc", "NUMERIC"), ("tesla_soc_stale", "SMALLINT"),
    ("nissan_soc_stale", "SMALLINT"), ("tesla_climate_temp", "NUMERIC"), ("nissan_charge_completed", "SMALLINT"), ("tesla_charge_completed", "SMALLINT"),
    ("tesla_climate_state", "VARCHAR(50)"), ("nissan_climate_temp", "NUMERIC"), ("nissan_climate_state", "VARCHAR(50)"), ("shelly_l1_a", "NUMERIC"),
    ("shelly_l2_a", "NUMERIC"), ("shelly_l3_a", "NUMERIC"), ("ev_avail_a", "SMALLINT"), ("forecast_temp", "NUMERIC"),
    ("spa_temp", "NUMERIC"), ("spa_target", "NUMERIC"), ("spa_heater_running", "SMALLINT"), ("spa_power_w", "REAL"),
    ("ai_action_log", "TEXT"), ("operating_mode", "SMALLINT"), ("degree_minutes", "NUMERIC"), ("compressor_frequency_hz", "NUMERIC"),
    ("compressor_power_w", "NUMERIC"), ("pump_duty", "VARCHAR(16)"), ("compressor_power_source", "VARCHAR(16)"), ("hot_water_power_w", "NUMERIC"),
    ("hot_water_boost_active", "BOOLEAN"), ("hot_water_boost_sample_at", "DOUBLE PRECISION"), ("hot_water_power_sample_at", "DOUBLE PRECISION"), ("hot_water_power_basis", "TEXT"),
    ("hot_water_power_source", "TEXT"), ("energy_source_evidence", "JSONB"), ("heat_produced_kwh_1h", "NUMERIC"), ("electric_used_kwh_1h", "NUMERIC"),
    ("circ_pump_speed", "NUMERIC"), ("brine_pump_speed", "NUMERIC"), ("room_temp_setpoint", "NUMERIC"), ("heating_setpnt_start", "NUMERIC"),
    ("water_start_temp", "NUMERIC"), ("aux_runtime_h", "NUMERIC"), ("aux_runtime_2_h", "NUMERIC"), ("warm_water_runtime_h", "NUMERIC"),
    ("hotwater_valve", "SMALLINT"), ("add_heat_1", "SMALLINT"), ("add_heat_2", "SMALLINT"), ("add_heat_pct", "NUMERIC"),
    ("hgw_running", "SMALLINT"), ("hgw_estimated", "SMALLINT"), ("power_consumption_w", "NUMERIC"), ("accumulated_consumption_kwh", "NUMERIC"), ("active_mode", "VARCHAR(50)"),
    ("active_decision", "TEXT"), ("decision_summary", "TEXT"), ("price_forecast", "NUMERIC"), ("house_consumption_w", "NUMERIC"),
    ("pi_p_term", "NUMERIC"), ("pi_i_term", "NUMERIC"), ("peak_shaving_active", "SMALLINT"), ("force_heating_active", "SMALLINT"),
    ("watchdog_trips", "INTEGER"), ("predicted_cooling_rate", "NUMERIC"), ("expected_energy_wh", "NUMERIC"), ("current_target_limit", "NUMERIC"),
    ("predicted_base_load_kw", "NUMERIC"), ("allowed_kwh_now", "NUMERIC"), ("mower_status", "VARCHAR(50)"), ("mower_power_w", "NUMERIC"),
    ("temp_garage", "NUMERIC"), ("power_oven_w", "NUMERIC"), ("power_computer_w", "NUMERIC"),
    # Prisets verkliga källa/datum (punkt 19): actual/partial/fallback:yesterday:ÅÅÅÅ-MM-DD.
    # Äldre rader har NULL = källa okänd (de skrevs före märkningen).
    ("price_source", "VARCHAR(40)"),
)


def _existing_columns(cur, table: str) -> set:
    cur.execute("SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(%s) AND attnum > 0 "
                "AND NOT attisdropped", (table,))
    return {r[0] for r in cur.fetchall()}


def _ensure_table(cur, table: str, ddl: str) -> None:
    """CREATE TABLE bara om tabellen saknas (katalogkoll utan tabellås när den redan finns)."""
    cur.execute("SELECT to_regclass(%s)", (table,))
    if cur.fetchone()[0] is None:
        cur.execute(ddl)


def init_log_db() -> bool:
    """Säkra sensor_log m.fl. True om allt finns på plats efteråt, False om migreringen föll."""
    ok = True
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                # Laddplanen: skapas här så att den finns innan webben och appen läser den (förut skapades den först när motorn
                # sparade sin första plan, och Elbil-sidan gav "Internal server error" på en ny installation)
                _ensure_table(cur, "ev_plan_slots", """
                    CREATE TABLE ev_plan_slots (
                        car_id TEXT, t_slot TIMESTAMP, kw DOUBLE PRECISION, start_soc DOUBLE PRECISION, end_soc DOUBLE PRECISION,
                        updated_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY (car_id, t_slot))""")
                _ensure_table(cur, "sensor_log", """
                    CREATE TABLE sensor_log (
                        timestamp            TIMESTAMP WITH TIME ZONE PRIMARY KEY,
                        price                NUMERIC,
                        indoor_temp          NUMERIC,
                        water_temp           NUMERIC,
                        target_room_temp     NUMERIC,
                        water_mode           INTEGER
                    )
                """)
                existing = _existing_columns(cur, "sensor_log")
                missing = [(c, t) for c, t in _SENSOR_LOG_COLUMNS if c not in existing]
                if missing:
                    # Kort låsväntan: en väntande ACCESS EXCLUSIVE blockerar nya läsningar i låskön, så
                    # migreringen ska hellre falla snabbt och provas igen (heal) än stå och blockera webben.
                    cur.execute("SET LOCAL lock_timeout = '1000'")
                    cur.execute("ALTER TABLE sensor_log " + ", ".join(
                        f"ADD COLUMN IF NOT EXISTS {c} {t}" for c, t in missing))
                # Historik-sidans logg (skapades förut bara av familjeappen)
                _ensure_table(cur, "ew_log",
                              "CREATE TABLE ew_log (id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ DEFAULT NOW(), usr TEXT, txt TEXT)")
            conn.commit()
        print("🗄️ Databas: sensor_log är redo.")
    except Exception as e:
        ok = False
        if _is_lock_contention(e) or _is_query_canceled(e):
            # Drift, inte programfel: log_status kör om migreringen om en kolumn saknas.
            print(f"⚠️ sensor_log: databasen upptagen av en annan transaktion, migreringen görs om när loggningen "
                  f"behöver den ({e.__class__.__name__}).")
        else:
            print(f"❌ Kunde inte initiera sensor_log: {e}")

    # Separat transaktion för device_log så den inte påverkas av fel ovan
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                _ensure_table(cur, "device_log", """
                    CREATE TABLE device_log (
                        timestamp  TIMESTAMP WITH TIME ZONE,
                        device_id  VARCHAR(50),
                        power_w    NUMERIC,
                        total_wh   NUMERIC,
                        is_on      BOOLEAN,
                        PRIMARY KEY (timestamp, device_id)
                    )
                """)
            conn.commit()
        print("🗄️ Databas: device_log är redo.")
    except Exception as e:
        ok = False
        if _is_lock_contention(e) or _is_query_canceled(e):
            print(f"⚠️ device_log: databasen upptagen, försöker igen vid nästa start/heal ({e.__class__.__name__}).")
        else:
            print(f"❌ Kunde inte initiera device_log: {e}")

    # VIEW för digital tvilling - kombinerar sensor_log och device_log i en bred rad per minut.
    # Skapas bara om den saknas eller sensor_log fått nya kolumner sedan vyn gjordes: DROP VIEW tar
    # ACCESS EXCLUSIVE och ska inte köras vid varje start/heal när inget ändrats (#868).
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                if _existing_columns(cur, "twin_features") != _existing_columns(cur, "sensor_log"):
                    cur.execute("SET LOCAL lock_timeout = '1000'")
                    # DROP + CREATE i stället för CREATE OR REPLACE - undviker fel när sensor_log får nya
                    # kolumner (s.* expanderar annorlunda och PostgreSQL vägrar byta namn på befintliga
                    # vykolumner via OR REPLACE).
                    cur.execute("DROP VIEW IF EXISTS twin_features")
                    cur.execute("CREATE VIEW twin_features AS SELECT s.* FROM sensor_log s")
            conn.commit()
        print("🗄️ Databas: twin_features-vy är redo.")
    except Exception as e:
        ok = False
        if _is_lock_contention(e) or _is_query_canceled(e):
            print(f"⚠️ twin_features: databasen upptagen, vyn görs om vid nästa start/heal ({e.__class__.__name__}).")
        else:
            print(f"❌ Kunde inte skapa twin_features-vy: {e}")
    return ok


_CAR_COLUMN_TYPES = {"soc": "NUMERIC", "soc_stale": "SMALLINT", "charge_completed": "SMALLINT",
                     "climate_temp": "NUMERIC", "climate_state": "VARCHAR(50)"}
_car_columns_ok: set = set()


def _ensure_car_column(col: str, kind: str) -> bool:
    """True om kolumnen går att logga till den här minuten.

    #788: ALTER TABLE tar ACCESS EXCLUSIVE på sensor_log även när kolumnen redan finns (IF NOT EXISTS
    hjälper inte), så första minuten efter varje omstart - innan cachen fyllts - kunde vänta på webbens
    läsningar och falla med LockNotAvailable efter lock_timeout, om och om igen varje minut eftersom
    felet inte cachades. Kolla därför katalogen först (tar inget lås på sensor_log): finns kolumnen
    behövs ingen DDL alls. Bara en verkligt ny bilkolumn ALTER:as, med kort låsväntan så huvudloopen
    inte står stilla 5 s per kolumn; vid låskonkurrens hoppas kolumnen över den här minuten (resten av
    raden sparas) och nästa minut försöker igen."""
    if col in _car_columns_ok:
        return True
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('sensor_log') "
                            "AND attname = %s AND NOT attisdropped", (col,))
                if cur.fetchone() is None:
                    cur.execute("SET LOCAL lock_timeout = '1000'")
                    cur.execute(f"ALTER TABLE sensor_log ADD COLUMN IF NOT EXISTS {col} {_CAR_COLUMN_TYPES[kind]}")
            conn.commit()
        _car_columns_ok.add(col)
        return True
    except Exception as e:
        if _is_lock_contention(e):
            print(f"⚠️ Loggkolumnen {col}: databasen upptagen av en annan transaktion, "
                  f"hoppar över bilvärdet den här minuten och försöker igen nästa ({e.__class__.__name__}).")
        else:
            print(f"❌ Kunde inte skapa loggkolumnen {col}: {e}")
        return False


_bool_columns = None


def _coerce_bools(data: dict) -> dict:
    """True/False till 1/0 för kolumner som inte är boolean i databasen.

    Drivrutiner hos andra hus kan rapportera t.ex. compressor_running som bool; Postgres vägrar då hela raden
    (DatatypeMismatch: kolumnen är smallint/numeric men uttrycket boolean) och minutloggen går förlorad."""
    global _bool_columns
    if _bool_columns is None:
        try:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT column_name FROM information_schema.columns "
                                "WHERE table_name = 'sensor_log' AND data_type = 'boolean'")
                    _bool_columns = {r[0] for r in cur.fetchall()}
        except Exception:
            return {k: (int(v) if isinstance(v, bool) else v) for k, v in data.items()}
    return {k: (int(v) if isinstance(v, bool) and k not in _bool_columns else v) for k, v in data.items()}


def history_price(price, price_source=None, price_date=None):
    """(pris att lagra, källmärkning) för historiken (punkt 19).

    Gårdagens prisprofil är en approximation för styrningen när dagens
    priser saknas - den får aldrig skrivas som dagens verkliga pris.
    Fallback lagras därför som price=NULL (pengafrågorna hoppar över
    minuten ärligt i stället för att räkna på fel dag) med märkningen
    fallback:yesterday:<verkligt datum>. Partiell prisdag: det aktuella
    priset kommer ur ett verkligt intervall och lagras, märkt partial.
    Utan källa (äldre anrop) lagras priset som förut, omärkt.
    """
    src = str(price_source or "").strip().lower()
    if src.startswith("fallback"):
        label = "fallback:yesterday" + (f":{price_date}" if price_date else "")
        return None, label[:40]
    if src == "partial":
        return price, ("partial" + (f":{price_date}" if price_date else ""))[:40]
    if src == "actual":
        return price, "actual"
    return price, (src[:40] or None)


def log_status(
    price, indoor, water, target_room, water_mode,
    forward, retur, calc_forward, outdoor,
    avg_l1, avg_l2, avg_l3, avg_tot,
    consumed_kwh, total_kwh,
    cloud_cover, wind_speed, net_power, wind_dir,
    solar_forecast_w,
    pump: dict,
    solar: dict = None,
    ha_temps: dict = None,   # Rumstemperaturer från Home Assistant
    ev: dict = None,         # Easee elbilsladdare från Home Assistant
    mower_data: dict = None, # Robotgräsklippare
    cop: float = None,       # Beräknad COP (kompressoreffekt / elmätareffekt)
    pump_operating_mode: int = None, # Pumpens faktiska driftläge
    ev_carport: dict = None, # Easee (Carport)
    car_data: dict = None,   # SOC från bilar
    shelly_l1_a: float = None,   # Fasström L1 (A) från Shelly 3EM
    shelly_l2_a: float = None,   # Fasström L2 (A) från Shelly 3EM
    shelly_l3_a: float = None,   # Fasström L3 (A) från Shelly 3EM
    ev_avail_a: int = None,      # Beräknad tillgänglig laddström (A) skickad till Easee
    forecast_temp: float = None, # Prognostemperatur från SMHI (°C) – jämför mot outdoor_temp
    gecko: dict = None,          # Spabad
    spa_power_w: float = None,   # Uppmätt spa-effekt (3-fas Shelly 'Spabad', total W)
    ai_action_log: str = None,   # Text som beskriver vad AI:n skulle ha gjort
    active_mode: str = None,     # Det aktiva driftläget (t.ex. EXPENSIVE)
    active_decision: str = None, # Den senaste beslutstexten
    decision_summary: str = None, # JSON: vad görs nu och varför, per enhet (decision_summary.py)
    price_forecast: float = None,
    house_consumption_w: float = None,
    pi_p_term: float = None,
    pi_i_term: float = None,
    peak_shaving_active: int = 0,
    force_heating_active: int = 0,
    watchdog_trips: int = 0,
    predicted_cooling_rate: float = None,
    expected_energy_wh: float = None,
    current_target_limit: float = None,
    predicted_base_load_kw: float = None,
    allowed_kwh_now: float = None,
    energy_evidence: dict = None,
    price_source: str = None,
    price_date: str = None
):
    global _minute_saved
    try:
        now = datetime.now(_local_tz())
        p   = pump     or {}
        raw_evidence = energy_source_evidence.log_value(energy_evidence)
        s   = solar    or {}
        t   = ha_temps or {}
        e   = ev       or {}
        g   = gecko    or {}
        ec  = ev_carport or {}
        mower = mower_data or {}
        cd  = car_data or {}

        se_status_map = {
            "I_STATUS_OFF": 0, "I_STATUS_SLEEPING": 1, "I_STATUS_WAKEUP": 2,
            "I_STATUS_MPPT": 4, "I_STATUS_THROTTLED": 5, "I_STATUS_SHUTTING_DOWN": 6,
            "I_STATUS_FAULT": 7, "I_STATUS_STANDBY": 8
        }
        raw_inv = s.get("status")
        if isinstance(raw_inv, str):
            if raw_inv.isdigit():
                inv_status = int(raw_inv)
            else:
                inv_status = se_status_map.get(raw_inv)   # okänd status är NULL, inte OFF=0 (#800)
        else:
            inv_status = raw_inv

        # Skapa en ordlista (dictionary) där nyckeln är kolumnens namn i databasen
        # Python kommer dynamiskt bygga SQL-frågan utifrån detta, så det alltid matchar perfekt.
        stored_price, stored_price_source = history_price(price, price_source, price_date)
        data = {
            "timestamp": now,
            "price": stored_price,
            "price_source": stored_price_source,
            "indoor_temp": indoor,
            "water_temp": water,
            "target_room_temp": target_room,
            "water_mode": water_mode,
            "forward_temp": forward,
            "return_temp": retur,
            "calc_forward_temp": calc_forward,
            "outdoor_temp": outdoor,
            "avg_w_l1": avg_l1,
            "avg_w_l2": avg_l2,
            "avg_w_l3": avg_l3,
            "avg_w_tot": avg_tot,
            "consumed_kwh": consumed_kwh,
            "total_kwh": total_kwh,
            "cloud_cover": cloud_cover,
            "wind_speed": wind_speed,
            "net_power": net_power,
            "wind_dir": wind_dir,
            "solar_forecast_w": solar_forecast_w,
            "water_temp_mid": p.get("water_temp_mid"),
            "water_temp_top": p.get("water_temp_top"),
            # BT5 startgivare (#945) - temperatur, inte startbörvärdet (water_start_temp nedan).
            "water_temp_start_sensor": p.get("water_temp_start"),
            "hc_forward_temp": p.get("hc_forward_temp"),
            "compressor_frequency_hz": p.get("compressor_frequency_hz"),
            "compressor_power_w": p.get("compressor_power_w"),
            "pump_duty": p.get("pump_duty") if p.get("pump_duty") in ("heat", "hot_water", "other") else None,
            "compressor_power_source": p.get("compressor_power_source") if p.get("compressor_power_source") in ("elmätare", "drivrutin", "uppskattad", "okänd") else None,
            **hot_water_power.log_fields(p),
            "hot_water_boost_active": p.get('hot_water_boost_active') if type(p.get('hot_water_boost_active')) is bool else None,
            "hot_water_boost_sample_at": p.get('hot_water_boost_sample_at'),
            "energy_source_evidence": Jsonb(raw_evidence) if raw_evidence is not None else None,
            "heat_produced_kwh_1h": p.get("heat_produced_kwh_1h"),
            "electric_used_kwh_1h": p.get("electric_used_kwh_1h"),
            "brine_in_temp": p.get("brine_in_temp"),
            "brine_out_temp": p.get("brine_out_temp"),
            "hot_gas_temp": p.get("hot_gas_temp"),
            "suction_gas_temp": p.get("suction_gas_temp"),
            "compressor_temp": p.get("compressor_temp"),
            "drain_pan_temp": p.get("drain_pan_temp"),
            "compressor_power_kw": p.get("compressor_power_kw"),
            "compressor_speed_pct": p.get("compressor_speed_pct"),
            "compressor_running": p.get("compressor_running"),
            "pump_heat_running": p.get("pump_heat_running"),
            "pump_radiator_running": p.get("pump_radiator_running"),
            "alarm_active": p.get("alarm_active"),
            "alarm_code": p.get("alarm_code"),
            "compr_kwh_total": p.get("compr_kwh_total"),
            "compr_kwh_heating": p.get("compr_kwh_heating"),
            "compr_kwh_hotwater": p.get("compr_kwh_hotwater"),
            "compressor_runtime_h": p.get("compressor_runtime_h"),
            "compressor_starts": p.get("compressor_starts"),
            "pv_power_w": s.get("pv_power_w"),
            "pv_estimated": 1 if s.get("pv_estimated") else 0,
            "solar_limit_pct": s.get("limit_pct"),       # SolarEdges exportgräns (%), för PI-autotuningen i learning.get_optimal_pi_params
            "battery_soc": s.get("battery_soc"),
            "battery_power_w": s.get("battery_power_w"),
            "battery_plan_id": s.get("battery_plan_id"),
            "battery_plan_rule": s.get("battery_plan_rule"),
            "inverter_status": inv_status,
            "solar_today_kwh": s.get("today_kwh"),
            "temp_garage": t.get("garage"),
            "temp_matter_1": t.get("matter_1"),
            "temp_matter_2": t.get("matter_2"),
            "temp_matter_3": t.get("matter_3"),
            "temp_esp": t.get("esp"),
            "indoor_humidity": t.get("indoor_humidity"),
            "hum_matter_1": t.get("hum_matter_1"),
            "hum_matter_2": t.get("hum_matter_2"),
            "hum_matter_3": t.get("hum_matter_3"),
            "hum_esp": t.get("hum_esp"),
            "ev_power_kw": e.get("power_kw"),
            "ev_current_a": e.get("current_a"),
            "ev_dynamic_limit_a": e.get("dynamic_limit_a"),
            "ev_session_kwh": e.get("session_kwh"),
            "ev_status": e.get("status"),
            "ev_carport_power_kw": ec.get("power_kw"),
            "mower_power_w": mower.get("power_w"),
            "mower_status": mower.get("status"),
            "ev_carport_status": ec.get("status"),
            "water_setpoint": p.get("water_setpoint"),
            "cop": cop,
            "shelly_l1_a": shelly_l1_a,
            "shelly_l2_a": shelly_l2_a,
            "shelly_l3_a": shelly_l3_a,
            "ev_avail_a": ev_avail_a,
            "forecast_temp": forecast_temp,
            "spa_temp": g.get("current_temp"),
            "spa_target": g.get("target_temp"),
            "spa_power_w": spa_power_w,
            # Prefer den 3-fas-MÄTTA effekten för värmar-status; fall tillbaka på Gecko-state.
            "spa_heater_running": (1 if (spa_power_w is not None and spa_power_w > 500)
                                   else (1 if str(g.get("heater_state", "")).lower() == "heating" else 0)),
            "ai_action_log": ai_action_log,
            # Thermias heltalskod; en generisk climate-pump rapporterar text ("auto") - den hör inte hemma i
            # den här SMALLINT-kolumnen (issue #112: loggningen föll varje minut).
            "operating_mode": pump_operating_mode if isinstance(pump_operating_mode, int) and not isinstance(pump_operating_mode, bool) else None,
            "degree_minutes": p.get("degree_minutes"),
            "circ_pump_speed": p.get("circ_pump_speed"),
            "brine_pump_speed": p.get("brine_pump_speed"),
            "room_temp_setpoint": p.get("room_temp_setpoint"),
            "heating_setpnt_start": p.get("heating_setpnt_start"),
            "water_start_temp": p.get("water_start_temp"),
            "aux_runtime_h": p.get("aux_runtime_h"),
            "aux_runtime_2_h": p.get("aux_runtime_2_h"),
            "warm_water_runtime_h": p.get("warm_water_runtime_h"),
            "hotwater_valve": p.get("hotwater_valve"),
            "add_heat_1": p.get("add_heat_1"),
            "add_heat_2": p.get("add_heat_2"),
            "add_heat_pct": p.get("add_heat_pct"),
            # HGW (hetgasvarmvatten, #587): drivrutinen rapporterar hgw_running 0/1 när registret är
            # kartlagt på riktig hårdvara; tills dess saknas fältet och kolumnen blir NULL (okänt, inte av).
            "hgw_running": (1 if p.get("hgw_running") else 0) if p.get("hgw_running") is not None else None,
            "hgw_estimated": (1 if p.get("hgw_estimated") else 0) if p.get("hgw_estimated") is not None else None,
            "power_consumption_w": p.get("power_consumption_w"),
            "accumulated_consumption_kwh": p.get("accumulated_consumption_kwh"),
            "active_mode": active_mode,
            "active_decision": active_decision,
            "decision_summary": decision_summary,
            "price_forecast": price_forecast,
            "house_consumption_w": house_consumption_w,
            "pi_p_term": pi_p_term,
            "pi_i_term": pi_i_term,
            "peak_shaving_active": peak_shaving_active,
            "force_heating_active": force_heating_active,
            "watchdog_trips": watchdog_trips,
            "predicted_cooling_rate": float(predicted_cooling_rate) if predicted_cooling_rate is not None else None,
            "expected_energy_wh": expected_energy_wh,
            "current_target_limit": current_target_limit,
            "predicted_base_load_kw": predicted_base_load_kw,
            "allowed_kwh_now": allowed_kwh_now
        }
        
        # Generera strängarna dynamiskt oavsett mängden data.
        # Bilarnas kolumner per bil-id (<bil>_soc, _soc_stale, ...). Id med versaler
        # eller andra tecken (Volvo_Ex40) vekas till ett giltigt namn (#293).
        # Emils befintliga kolumner har samma namn som förut.
        for col, (kind, v) in car_log.car_log_fields(cd).items():
            # #788: gick kolumnen inte att säkerställa (låskonkurrens) utelämnas den den här minuten -
            # annars fäller en saknad kolumn hela minutraden i INSERT:en nedan.
            if _ensure_car_column(col, kind):
                data[col] = v

        data = _coerce_bools(data)
        # #186: "inf"/"nan" från en givare (#171) sparades och gjorde att historiken inte gick att visa (JSON tål inte
        # oändliga tal). Ogiltiga tal sparas som tomt.
        data = {k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in data.items()}
        # #868: kolumner som migreringen ännu inte fått på plats (heal föll på låskonkurrens) utelämnas
        # tills migreringen gått igenom, i stället för att hela minuten faller med UndefinedColumn.
        for col in _missing_log_columns:
            data.pop(col, None)
        while True:
            columns = ", ".join(data.keys())
            placeholders = ", ".join(["%s"] * len(data))
            try:
                with get_db() as conn:
                    with conn.cursor() as cur:
                        cur.execute(f"INSERT INTO sensor_log ({columns}) VALUES ({placeholders})",
                                    tuple(data.values()))
                    conn.commit()
                break
            except Exception as e:
                col = _undefined_column_name(e) if _is_undefined_column(e) else None
                if col is None or col not in data:
                    raise
                # Saknad kolumn: spara minuten utan den, kör om migreringen (strypt) och låt nästa minut
                # ta med kolumnen igen om migreringen lyckades. Bilkolumn: glöm cachen så _ensure_car_column
                # skapar den på nytt nästa minut.
                _missing_log_columns.add(col)
                _car_columns_ok.discard(col)
                data.pop(col)
                healed = _heal_schema()
                print(f"⚠️ 1-minutsloggen: kolumnen {col} saknas i sensor_log, sparar minuten utan den"
                      f"{' och migreringen är omkörd' if healed else ', migreringen provas igen senare'}.")
                if healed:
                    _missing_log_columns.discard(col)
        # Bara första gången efter start och efter ett fel: raden varje minut dränkte resten av loggen.
        if not _minute_saved:
            print("💾 1-minutslogg sparad.")
        _minute_saved = True
    except Exception as e:
        _minute_saved = False
        # DiskFull är värdproblem, inte programfel (#250) — ⚠️ så Admin inte räknar det rött.
        if e.__class__.__name__ == "DiskFull" or getattr(e, "sqlstate", None) == "53100":
            print(f"⚠️ Disken full – hoppar över 1-minutsloggen ({e.__class__.__name__}).")
            try:
                import env_errors
                env_errors.note("DiskFull")       # användaren får veta (högst var sjätte timme)
                env_errors.should_report_db("DiskFull")   # markera: databasfel närmaste dygnet beror på disken
            except Exception:
                pass
        elif _is_lock_contention(e) or _is_query_canceled(e):
            # #788/#868: samma låskonkurrens kan träffa själva INSERT:en (någon annans DDL på sensor_log),
            # eller statement_timeout avbryter den bakom en låskö. Drift, inte programfel - hoppa över
            # minuten, nästa försöker igen.
            print("⚠️ Databasen upptagen av en annan transaktion – hoppar över 1-minutsloggen den här minuten.")
        elif _is_undefined_column(e):
            # Okänd kolumn (inte en log_status skriver): kör om migreringen strypt och varna. Kända
            # kolumner hanteras i INSERT-loopen ovan och når aldrig hit.
            _heal_schema()
            print(f"⚠️ 1-minutsloggen: en kolumn saknades i sensor_log, migreringen körs om ({e.__class__.__name__}).")
        else:
            print(f"❌ Fel vid loggning till databas: {e}")




def downsample_old_data(months_old=6):
    """Rensar upp gammal data (behåller bara 15-minutersintervall) för att spara utrymme.

    Pengasummeringarna tidsviktar varje rad (row_weight.py), så en behållen
    kvartstidsrad står för sin kvart och äldre kWh/kr inte faller till 1/15.
    Gallringen i sig förstör fortfarande minutdetaljen - den körs bara på
    rader äldre än months_old, som förut."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(f"""
                    DELETE FROM sensor_log
                    WHERE timestamp < NOW() - INTERVAL '{months_old} months'
                      AND EXTRACT(MINUTE FROM timestamp) NOT IN (0, 15, 30, 45)
                """)
                deleted = cur.rowcount
            conn.commit()
        if deleted > 0:
            print(f"🧹 Databas-städning: Rensade {deleted} gamla 1-minutsrader (äldre än {months_old} månader).")
    except Exception as e:
        print(f"❌ Fel vid databas-gallring: {e}")

    # De nya minut-logg-tabellerna (1 rad/min) saknade retention → skulle växa obegränsat.
    # Rensa rader äldre än months_old i EGNA transaktioner (ett fel poisonar inte det ovan).
    for _tbl in ("spa_phase_log", "load_breakdown"):
        try:
            with get_db() as conn, conn.cursor() as cur:
                # #189: tabellen skapas först när huset har något att logga där (t.ex. inget spabad -> ingen spa_phase_log)
                cur.execute("SELECT to_regclass(%s)", (_tbl,))
                if cur.fetchone()[0] is None:
                    continue
                cur.execute(f"DELETE FROM {_tbl} WHERE timestamp < NOW() - INTERVAL '{months_old} months'")
                conn.commit()
        except Exception as e:
            print(f"❌ Gallring av {_tbl}: {e}")

def init_overrides_db():
    """Skapar overrides-tabellen och seedar standardvärden (auto) om den inte finns."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                _ensure_table(cur, "overrides", """
                    CREATE TABLE overrides (
                        device     VARCHAR(200) PRIMARY KEY,
                        mode       TEXT NOT NULL DEFAULT 'auto',
                        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                    )
                """)
                # 2026-10-30: 10 räckte inte för tidsstämplar. 2026-11-07: 64 räckte inte heller (gästladdningens JSON
                # ~85 tecken, långa enhetsnamn för bilar med långa id) - StringDataRightTruncation i telemetrin (Hus 5).
                # ALTER TYPE bara om typen verkligen är för trång: DDL tar ACCESS EXCLUSIVE även som no-op (#868).
                cur.execute("SELECT column_name, data_type, character_maximum_length FROM information_schema.columns "
                            "WHERE table_schema = current_schema() AND table_name = 'overrides'")
                types = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
                if types.get("mode", ("text", None))[0] != "text":
                    cur.execute("SET LOCAL lock_timeout = '1000'")
                    cur.execute("ALTER TABLE overrides ALTER COLUMN mode TYPE TEXT")
                dev = types.get("device", ("character varying", 200))
                if dev[0] != "character varying" or (dev[1] is not None and dev[1] < 200):
                    cur.execute("SET LOCAL lock_timeout = '1000'")
                    cur.execute("ALTER TABLE overrides ALTER COLUMN device TYPE VARCHAR(200)")
                cur.execute("""
                    INSERT INTO overrides (device, mode) VALUES
                        ('heat',             'auto'),
                        ('hotwater',         'auto'),
                        ('pump_operating_mode', 'auto'),
                        ('notify_solar_limit', 'true')
                    ON CONFLICT (device) DO NOTHING
                """)
            conn.commit()
        print("🗄️ Databas: overrides är redo.")
    except Exception as e:
        if _is_lock_contention(e) or _is_query_canceled(e):
            print(f"⚠️ overrides: databasen upptagen, försöker igen vid nästa start ({e.__class__.__name__}).")
        else:
            print(f"❌ Kunde inte initiera overrides: {e}")


def log_comfort_event(event_type: str, detail: str = "", indoor_temp=None,
                      outdoor_temp=None, price=None, active_mode=None):
    """#3-förberedelse: loggar en KOMFORT-signal (användaren tvingar värme, justerar temp,
    byter läge osv) + kontext, så vi senare kan LÄRA oss personliga komfortgränser per rum/tid.
    Skapar tabellen vid behov. Sväljer fel tyst – får aldrig störa styrningen."""
    try:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS comfort_events (
                    id           SERIAL PRIMARY KEY,
                    timestamp    TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    event_type   VARCHAR(60) NOT NULL,
                    detail       TEXT,
                    indoor_temp  REAL, outdoor_temp REAL, price REAL, active_mode VARCHAR(20)
                )
            """)
            cur.execute("""
                INSERT INTO comfort_events (event_type, detail, indoor_temp, outdoor_temp, price, active_mode)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (event_type, detail, indoor_temp, outdoor_temp, price, active_mode))
            conn.commit()
        return True
    except Exception as e:
        print(f"❌ log_comfort_event: {e}")
        return False


def log_spa_phase(phase_a_w, phase_b_w, phase_c_w, activities: dict):
    """Loggar per-fas-effekt + spabadets aktiviteter varje minut → underlag för fas-INLÄRNINGEN
    (vilken fas driver värmare/pump/blåsare/…). Skapar tabellen vid behov, sväljer fel tyst."""
    try:
        a = activities or {}
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS spa_phase_log (
                    id BIGSERIAL PRIMARY KEY,
                    timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    phase_a_w REAL, phase_b_w REAL, phase_c_w REAL,
                    heating BOOLEAN, circ_pump BOOLEAN, pump1 BOOLEAN,
                    blower BOOLEAN, waterfall BOOLEAN, lights BOOLEAN, ozone BOOLEAN
                )
            """)
            cur.execute("""
                INSERT INTO spa_phase_log
                    (phase_a_w, phase_b_w, phase_c_w, heating, circ_pump, pump1, blower, waterfall, lights, ozone)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (phase_a_w, phase_b_w, phase_c_w,
                  a.get('heating'), a.get('circ_pump'), a.get('pump1'),
                  a.get('blower'), a.get('waterfall'), a.get('lights'), a.get('ozone')))
            conn.commit()
        return True
    except Exception as e:
        print(f"❌ log_spa_phase: {e}")
        return False


# #1219: huvudloopen stod still på INSERT INTO load_breakdown. Anslutningens statement_timeout är 5 min,
# så en långsam databas kunde hålla minutloggen över stilleståndsgränsen. 2 s räcker för en rad.
_LOAD_BREAKDOWN_WRITE_TIMEOUT = "2s"
_LOAD_BREAKDOWN_POOL_TIMEOUT_S = 2
_load_breakdown_schema_ok = False


def _load_breakdown_busy(e) -> bool:
    return _is_lock_contention(e) or _is_query_canceled(e) or _is_db_unavailable(e)


def _ensure_load_breakdown(cur):
    """Skapa tabellen/extra_w bara om de saknas.

    #789: förut kördes CREATE + ALTER varje minut före INSERT:en, och ALTER TABLE tar ACCESS EXCLUSIVE
    även som no-op - det krockar med dashboardens/HA-publicerarens läsningar av samma tabell och gav
    LockNotAvailable när en läsning höll låset längre än lock_timeout. Katalogkollen tar inget lås på
    load_breakdown, så i drift (tabellen finns sedan länge) är det här en billig SELECT och ingen DDL.
    DDL:en som verkligen behövs får kort låsväntan i stället för att bromsa huvudloopen i 5 s.
    #1219: när tabellen och indexet redan setts frågas katalogen inte igen varje minut."""
    global _load_breakdown_schema_ok
    if _load_breakdown_schema_ok:
        return
    # timestamp-index: utan det seq-scannar + sorterar varje historikfråga
    # (consumption-year, senaste uppdelning) hela minuttabellen. Samma
    # katalogkoll som extra_w, så ingen DDL körs i drift när båda finns.
    cur.execute("SELECT EXISTS (SELECT 1 FROM pg_attribute "
                "WHERE attrelid = to_regclass('load_breakdown') "
                "AND attname = 'extra_w' AND NOT attisdropped), "
                "to_regclass('load_breakdown_timestamp_idx')")
    row = cur.fetchone() or ()
    has_extra = bool(row and row[0])
    has_index = bool(len(row) > 1 and row[1])
    if has_extra and has_index:
        _load_breakdown_schema_ok = True
        return
    cur.execute("SET LOCAL lock_timeout = '1000'")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS load_breakdown (
            id BIGSERIAL PRIMARY KEY,
            timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
            total_w REAL, ev_w REAL, pump_w REAL, spa_w REAL, unexplained_w REAL
        )
    """)
    cur.execute("ALTER TABLE load_breakdown ADD COLUMN IF NOT EXISTS extra_w TEXT")
    if not has_index:
        cur.execute("CREATE INDEX IF NOT EXISTS load_breakdown_timestamp_idx "
                    "ON load_breakdown (timestamp)")
    _load_breakdown_schema_ok = True


def init_load_breakdown_db():
    """Create the publisher's load table before the first successful main-loop cycle."""
    try:
        with get_db() as conn, conn.cursor() as cur:
            _ensure_load_breakdown(cur)
            conn.commit()
    except Exception as e:
        if _load_breakdown_busy(e):
            # #789/#1219: drift - första log_load_breakdown-minuten försöker igen.
            print("⚠️ init_load_breakdown_db: databasen upptagen av en annan transaktion, försöker igen vid första loggningen.")
        else:
            print(f"❌ init_load_breakdown_db: {e}")


def log_load_breakdown(total_w, ev_w, pump_w, spa_w, unexplained_w, extra=None):
    """Loggar last-nedbrytningen varje minut → dashboarden visar 'vad drar just nu' + historik,
    och den oförklarade lasten kan larmas på. Skapar tabellen vid behov, sväljer fel tyst."""
    global _load_breakdown_schema_ok
    try:
        with get_db(timeout=_LOAD_BREAKDOWN_POOL_TIMEOUT_S) as conn, conn.cursor() as cur:
            if not _load_breakdown_schema_ok:
                # Katalog/DDL får anslutningens vanliga tak; CREATE INDEX på en stor tabell kan ta mer än 2 s.
                _ensure_load_breakdown(cur)
            cur.execute(f"SET LOCAL statement_timeout = '{_LOAD_BREAKDOWN_WRITE_TIMEOUT}'")
            cur.execute("SET LOCAL lock_timeout = '1000'")
            cur.execute("""
                INSERT INTO load_breakdown (total_w, ev_w, pump_w, spa_w, unexplained_w, extra_w)
                VALUES (%s,%s,%s,%s,%s,%s)
            """, (total_w, ev_w, pump_w, spa_w, unexplained_w, json.dumps(extra) if extra else None))
            conn.commit()
        return True
    except Exception as e:
        if getattr(e, "sqlstate", None) == "42P01" or e.__class__.__name__ == "UndefinedTable":
            _load_breakdown_schema_ok = False
        if _load_breakdown_busy(e):
            # #789/#1219: lås, statement_timeout eller en databas som inte svarar är drift.
            # Hoppa över minuten, nästa försöker igen. Huvudloopen väntar inte ut 5 min.
            print("⚠️ log_load_breakdown: databasen upptagen av en annan transaktion, hoppar över den här minuten.")
        else:
            print(f"❌ log_load_breakdown: {e}")
        return False


def get_override(device: str) -> str:
    """Returnerar aktuellt läge ('auto', 'on', 'off') för en enhet."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT mode FROM overrides WHERE device = %s", (device,))
                row = cur.fetchone()
                return row[0] if row else "auto"
    except Exception as e:
        print(f"❌ get_override({device}): {e}")
        return "auto"

def get_all_overrides() -> dict:
    """Hämtar alla överstyrningar i en enda databasfråga."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT device, mode FROM overrides")
                return {row[0]: row[1] for row in cur.fetchall()}
    except Exception as e:
        print(f"❌ get_all_overrides(): {e}")
        return {}


def set_override(device: str, mode: str):
    """Sätter överstyrningsläge ('auto', 'on', 'off') för en enhet."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO overrides (device, mode, updated_at)
                    VALUES (%s, %s, NOW())
                    ON CONFLICT (device) DO UPDATE SET mode = EXCLUDED.mode, updated_at = NOW()
                """, (device, mode))
            conn.commit()
    except Exception as e:
        print(f"❌ set_override({device}, {mode}): {e}")


def get_storage_info():
    """
    Returnerar disk- och databasstatistik.

    disk_pct        : Diskfyllnad i procent (0–100)
    disk_used_gb    : Använt utrymme (GB)
    disk_free_gb    : Ledigt utrymme (GB)
    disk_total_gb   : Total diskstorlek (GB)
    db_total_gb     : Total databasstorlek (GB)
    sensor_log_gb   : Storleken på sensor_log-tabellen (GB)
    """
    import shutil
    disk            = shutil.disk_usage("/")
    disk_total_gb   = disk.total / 1e9
    disk_used_gb    = disk.used  / 1e9
    disk_free_gb    = disk.free  / 1e9
    disk_pct        = disk.used  / disk.total * 100

    db_total_gb     = None
    sensor_log_gb   = None
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_database_size(current_database())")
                db_total_gb = cur.fetchone()[0] / 1e9
                cur.execute("SELECT pg_total_relation_size('sensor_log')")
                sensor_log_gb = cur.fetchone()[0] / 1e9
    except Exception as e:
        print(f"❌ Kunde inte hämta DB-storlek: {e}")

    return {
        "disk_pct":      disk_pct,
        "disk_used_gb":  disk_used_gb,
        "disk_free_gb":  disk_free_gb,
        "disk_total_gb": disk_total_gb,
        "db_total_gb":   db_total_gb,
        "sensor_log_gb": sensor_log_gb,
    }


def get_outdoor_temp_avg_5d():
    """Returnerar 5-dygnsmedel av utomhustemperaturen (°C) eller None vid fel."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT AVG(outdoor_temp)
                    FROM sensor_log
                    WHERE timestamp >= NOW() - INTERVAL '5 days'
                    AND outdoor_temp BETWEEN -40 AND 50
                """)
                row = cur.fetchone()
                return float(row[0]) if row and row[0] is not None else None
    except Exception as e:
        print(f"❌ Kunde inte hämta 5-dygnsmedel för utetemp: {e}")
        return None

def get_spa_temp_ago(minutes: int):
    """Hämtar spabadets temperatur för cirka X minuter sedan."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT spa_temp 
                    FROM sensor_log 
                    WHERE timestamp <= NOW() - INTERVAL '1 minute' * %s
                      AND timestamp >= NOW() - INTERVAL '1 minute' * (%s + 30)
                      AND spa_temp IS NOT NULL 
                    ORDER BY timestamp DESC 
                    LIMIT 1
                """, (minutes, minutes))
                row = cur.fetchone()
                return float(row[0]) if row else None
    except Exception as e:
        print(f"❌ Fel vid hämtning av spa temp historik: {e}")
        return None

_cached_monthly_peaks = None
_cached_monthly_peaks_time = None
_monthly_peaks_refresh_inflight = False
_monthly_peaks_lock = threading.Lock()


def _peaks_cache_fresh(now: datetime, cached_at: datetime | None, ttl_s: float = 900.0) -> bool:
    if cached_at is None:
        return False
    if cached_at.tzinfo is None and now.tzinfo is not None:
        cached_at = cached_at.replace(tzinfo=now.tzinfo)
    elif cached_at.tzinfo is not None and now.tzinfo is None:
        now = now.replace(tzinfo=cached_at.tzinfo)
    return (now - cached_at).total_seconds() < ttl_s


def _compute_monthly_power_peaks(now: datetime) -> dict:
    """Beräknar månadens effekttoppar utan att blockera anroparen längre än nödvändigt (#812)."""
    with get_db() as conn:
        df_peaks = pd.read_sql(local_sql("""
            WITH hourly_data AS (
                SELECT 
                    DATE_TRUNC('hour', timestamp AT TIME ZONE __EW_TIMEZONE__) as hour_ts,
                    DATE(timestamp AT TIME ZONE __EW_TIMEZONE__) as day_date,
                    AVG(GREATEST(net_power, 0)) / 1000.0 as hr_consumed
                FROM sensor_log
                WHERE timestamp >= DATE_TRUNC('month', NOW() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__
                  AND net_power IS NOT NULL
                GROUP BY 1, 2
            )
            SELECT * FROM hourly_data
        """), conn)

    res = {'bas_p1': 0.0, 'bas_p2': 0.0, 'hog_p1': 0.0, 'hog_p2': 0.0}
    if not df_peaks.empty:
        df_peaks['hour_ts'] = pd.to_datetime(df_peaks['hour_ts']).dt.tz_localize(None)
        df_peaks['dow'] = df_peaks['hour_ts'].dt.dayofweek
        df_peaks['hour'] = df_peaks['hour_ts'].dt.hour
        df_peaks['month'] = df_peaks['hour_ts'].dt.month

        # Baslast (året runt, dygnet runt)
        idx_bas = df_peaks.groupby('day_date')['hr_consumed'].idxmax()
        max_bas = df_peaks.loc[idx_bas].sort_values('hr_consumed', ascending=False)
        if len(max_bas) > 0: res['bas_p1'] = float(max_bas.iloc[0]['hr_consumed'])
        if len(max_bas) > 1: res['bas_p2'] = float(max_bas.iloc[1]['hr_consumed'])

        # Höglast (Nov-Mar, Mån-Fre 07-20)
        mask_hog = df_peaks['hour_ts'].apply(settings.is_high_load_time)
        df_hog = df_peaks[mask_hog]
        if not df_hog.empty:
            idx_hog = df_hog.groupby('day_date')['hr_consumed'].idxmax()
            max_hog = df_hog.loc[idx_hog].sort_values('hr_consumed', ascending=False)
            if len(max_hog) > 0: res['hog_p1'] = float(max_hog.iloc[0]['hr_consumed'])
            if len(max_hog) > 1: res['hog_p2'] = float(max_hog.iloc[1]['hr_consumed'])

    return res


def _refresh_monthly_peaks_in_bg(snap_now: datetime) -> None:
    global _cached_monthly_peaks, _cached_monthly_peaks_time, _monthly_peaks_refresh_inflight
    try:
        res = _compute_monthly_power_peaks(snap_now)
        with _monthly_peaks_lock:
            _cached_monthly_peaks = res
            _cached_monthly_peaks_time = datetime.now(_local_tz())
    except Exception as e:
        print(f"❌ Fel vid hämtning av månadstoppar: {e}")
    finally:
        with _monthly_peaks_lock:
            _monthly_peaks_refresh_inflight = False


def get_monthly_power_peaks():
    """
    Hämtar månadens två officiella effektoppar (från två olika dagar)
    enligt Jönköping Energis regelverk.
    Returnerar dict med de olika topparna (Baslast och Höglast).
    """
    global _cached_monthly_peaks, _cached_monthly_peaks_time, _monthly_peaks_refresh_inflight
    now = datetime.now(_local_tz())

    with _monthly_peaks_lock:
        if _cached_monthly_peaks and _peaks_cache_fresh(now, _cached_monthly_peaks_time):
            return dict(_cached_monthly_peaks)
        if _cached_monthly_peaks:
            if not _monthly_peaks_refresh_inflight:
                _monthly_peaks_refresh_inflight = True
                threading.Thread(target=_refresh_monthly_peaks_in_bg, args=(now,), daemon=True,
                                 name="ew-monthly-peaks").start()
            return dict(_cached_monthly_peaks)

    try:
        res = _compute_monthly_power_peaks(now)
        with _monthly_peaks_lock:
            _cached_monthly_peaks = res
            _cached_monthly_peaks_time = now
        return dict(res)
    except Exception as e:
        print(f"❌ Fel vid hämtning av månadstoppar: {e}")
        with _monthly_peaks_lock:
            if _cached_monthly_peaks:
                return dict(_cached_monthly_peaks)
    return {'bas_p1': 0.0, 'bas_p2': 0.0, 'hog_p1': 0.0, 'hog_p2': 0.0}


