import os
import math
import time
import requests
import urllib3
# Tysta varning om självsignerat HA-cert (verify=False) – samma mönster som homeassistant.py.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from datetime import datetime, timedelta
from contextlib import contextmanager
import zoneinfo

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

# Hemmets position: väderprognosen (moln -> solprognos) och bilarnas avstånd hem (GPS-hemkomst) räknas härifrån.
# Var hårdkodad till en ort i Småland för alla installationer, och låg 1,77 km från Emils egen hemzon - båda bilarna såg
# ut att vara "på väg hem" när de stod hemma (2026-11-15). Ordning: HOME_LATITUDE/HOME_LONGITUDE (miljö eller
# inställning) -> Home Assistants zone.home -> reservvärdet nedan (bara om inget annat finns, varnar en gång).
_FALLBACK_LAT, _FALLBACK_LON = 57.6797, 14.1293
LATITUDE, LONGITUDE = _FALLBACK_LAT, _FALLBACK_LON
LOCATION_SOURCE = "reserv"


def _valid(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0.0, 0.0) else None


def refresh_location():
    """Uppdaterar LATITUDE/LONGITUDE. Anropas när HA:s tillstånd lästs in; billig, kan anropas varje varv."""
    global LATITUDE, LONGITUDE, LOCATION_SOURCE
    pos, src = None, None
    try:
        import ew_settings
        pos = _valid(os.environ.get("HOME_LATITUDE") or ew_settings.get("home_latitude"),
                     os.environ.get("HOME_LONGITUDE") or ew_settings.get("home_longitude"))
        src = "inställning" if pos else None
    except Exception:
        pos = _valid(os.environ.get("HOME_LATITUDE"), os.environ.get("HOME_LONGITUDE"))
        src = "inställning" if pos else None
    if not pos:
        try:
            import homeassistant
            pos = _valid(homeassistant._get_numeric_attribute("zone.home", "latitude"),
                         homeassistant._get_numeric_attribute("zone.home", "longitude"))
            src = "zone.home" if pos else None
        except Exception:
            pos = None
    if pos:
        if (pos, src) != ((LATITUDE, LONGITUDE), LOCATION_SOURCE):
            print(f"📍 Hemmets position hämtad från {src}.")
        LATITUDE, LONGITUDE, LOCATION_SOURCE = pos[0], pos[1], src
    elif LOCATION_SOURCE == "reserv" and not getattr(refresh_location, "_warned", False):
        refresh_location._warned = True
        print("⚠️ Hemmets position okänd (ingen zone.home i Home Assistant, ingen HOME_LATITUDE/HOME_LONGITUDE) - "
              "väderprognos och GPS-hemkomst använder ett reservläge som kan vara långt från huset.")
    return LATITUDE, LONGITUDE


# Ortnamn till koordinaterna (#989, Emil 2026-12-17: gränssnittet ska skriva ut
# orten koordinaterna innebär, inte bara siffror). Uppslaget sker bara när
# orten ska visas (verifieringskortet), aldrig periodiskt: koordinaterna
# avrundas till de två decimaler som redan visas i gränssnittet innan de
# skickas, svaret cachas i inställningarna (30 dygn, misslyckande 1 timme)
# och appen identifierar sig mot tjänsten. EW_GEOCODING_URL kan peka på en
# egen Nominatim-instans i stället för OpenStreetMaps publika.
_PLACE_CACHE: dict = {}
_PLACE_TTL_S = 30 * 24 * 3600
_PLACE_FAIL_TTL_S = 3600


def _place_from_address(address) -> str | None:
    if not isinstance(address, dict):
        return None
    name = next((str(address[k]).strip() for k in
                 ("city", "town", "village", "hamlet", "suburb", "neighbourhood",
                  "municipality", "county", "state")
                 if str(address.get(k) or "").strip()), None)
    if not name:
        return None
    municipality = str(address.get("municipality") or "").strip()
    if municipality and municipality.lower() not in (name.lower(), f"{name.lower()}s kommun",
                                                     f"{name.lower()} kommun"):
        return f"{name}, {municipality}"
    return name


def _place_cache_fresh(entry, now: float) -> bool:
    if not isinstance(entry, dict):
        return False
    try:
        age = now - float(entry.get("ts"))
    except (TypeError, ValueError):
        return False
    return 0 <= age < (_PLACE_TTL_S if entry.get("name") else _PLACE_FAIL_TTL_S)


def place_name(lat, lon, lang=None) -> str | None:
    """Ortnamnet koordinaterna innebär, eller None om det inte går att slå upp.

    Visningstext bara — anroparen ska aldrig gissa en ort när detta ger None.
    """
    pos = _valid(lat, lon)
    if not pos:
        return None
    if not lang:
        try:
            import i18n_py
            lang = i18n_py.language()
        except Exception:
            lang = "sv"
    lang = str(lang or "sv").split("-")[0].lower()
    if not lang.isalpha() or len(lang) > 3:
        lang = "sv"
    lat_r, lon_r = round(pos[0], 2), round(pos[1], 2)
    key = f"{lat_r:.2f},{lon_r:.2f},{lang}"
    now = time.time()
    entry = _PLACE_CACHE.get(key)
    if _place_cache_fresh(entry, now):
        return entry.get("name") or None
    stored = {}
    try:
        import ew_settings
        stored = ew_settings.get("place_name_cache") or {}
        if not isinstance(stored, dict):
            stored = {}
        entry = stored.get(key)
        if _place_cache_fresh(entry, now):
            _PLACE_CACHE[key] = entry
            return entry.get("name") or None
    except Exception:
        stored = {}
    name = None
    try:
        response = requests.get(
            os.environ.get("EW_GEOCODING_URL") or "https://nominatim.openstreetmap.org/reverse",
            params={"lat": f"{lat_r:.2f}", "lon": f"{lon_r:.2f}", "format": "jsonv2",
                    "addressdetails": 1, "zoom": 12, "accept-language": lang},
            headers={"User-Agent": f"EnergyWizard/{os.environ.get('APP_VERSION') or 'dev'} "
                                   "(+https://github.com/murre87/energywizard)"},
            timeout=3)
        if response.status_code == 200:
            name = _place_from_address((response.json() or {}).get("address"))
    except Exception:
        name = None
    entry = {"name": name, "ts": now}
    _PLACE_CACHE[key] = entry
    try:
        import ew_settings
        stored[key] = entry
        # Bara de senaste svaren sparas; huset har en position, listan ska
        # inte växa av gamla koordinater/språk.
        recent = dict(sorted(stored.items(),
                             key=lambda kv: float((kv[1] or {}).get("ts") or 0)
                             if isinstance(kv[1], dict) else 0)[-20:])
        ew_settings.update(place_name_cache=recent)
    except Exception:
        pass
    return name

# SMHI rapporterar åska som en sannolikhet i procent (parametern "tstm").
# Över denna gräns betraktar vi det som åska.
THUNDER_PROB_THRESHOLD = 20.0

from logger import get_db, get_db_pool
import learning

def init_weather_db():
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS weather_forecast (
                        timestamp   TIMESTAMP WITH TIME ZONE PRIMARY KEY,
                        temp        NUMERIC,
                        cloud_cover NUMERIC,
                        wind_speed  NUMERIC,
                        wind_dir    NUMERIC,
                        precipitation_category NUMERIC,
                        rain_probability       NUMERIC,
                        thunder_probability    NUMERIC
                    )
                """)
            conn.commit()
        _add_precip_column()
        print("🌤️ Databas: Vädertabellen är redo.")
    except Exception as e:
        print(f"❌ Kunde inte initiera väder-databasen: {e}")

def _add_precip_column():
    """Lägger till nederbörds-, regn- och åskkolumnerna om de saknas (idempotent)."""
    try:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("ALTER TABLE weather_forecast ADD COLUMN IF NOT EXISTS precipitation_category NUMERIC")
            cur.execute("ALTER TABLE weather_forecast ADD COLUMN IF NOT EXISTS rain_probability NUMERIC")
            cur.execute("ALTER TABLE weather_forecast ADD COLUMN IF NOT EXISTS thunder_probability NUMERIC")
            cur.execute("ALTER TABLE weather_forecast ADD COLUMN IF NOT EXISTS snowfall_cm NUMERIC")
    except Exception: pass

# FIX (audit critical #1): SMHI:s gamla pmp3g-endpoint är nedlagd (404) sedan 2026-03-31,
# och HA:s SMHI-integration var 'unavailable'. Vi hämtar därför prognosen direkt från
# Open-Meteo (gratis, ingen API-nyckel, aktivt underhållen). DB-schema och publika
# funktioner är oförändrade.
def open_meteo_url():
    return OPEN_METEO_URL.format(lat=LATITUDE, lon=LONGITUDE)


OPEN_METEO_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat}&longitude={lon}"
    "&hourly=temperature_2m,cloudcover,windspeed_10m,winddirection_10m,"
    "precipitation,precipitation_probability,weathercode,snowfall"
    # past_days: snö som redan fallit behövs som bevis för snötäckta
    # paneler (solar_snow.py); prognosraderna skrivs över som förut.
    "&forecast_days=3&past_days=2&timezone=UTC&windspeed_unit=ms"
)

# WMO weathercode: regn/dugg/skurar (-> nederbördskategori 3) och åska.
_RAIN_WMO    = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
_SNOW_WMO    = {71, 73, 75, 77, 85, 86}   # snö är inte regn (is_raining_soon)
_THUNDER_WMO = {95, 96, 99}

def update_forecast():
    """Hämtar timväderprognos från Open-Meteo och skriver över gamla värden.

    DB-schemat (weather_forecast) och övriga publika funktioner är oförändrade.
    Tider kommer i UTC och konverteras till svensk tid.
    """
    try:
        _add_precip_column()
        response = requests.get(open_meteo_url(), timeout=15)
        if response.status_code != 200:
            # Ett enstaka svar utan prognos är tillfälligt (nästa försök brukar gå) - motorn larmar själv efter två
            # missar i rad, så det här är en varning, inte ett fel som telemetrin ska rapportera (#133)
            print(f"⚠️ Open-Meteo svarade HTTP {response.status_code} - försöker igen senare")
            return False

        h = response.json().get("hourly", {})
        times = h.get("time", [])
        temps = h.get("temperature_2m", [])
        clouds = h.get("cloudcover", [])
        winds = h.get("windspeed_10m", [])
        wind_dirs = h.get("winddirection_10m", [])
        precips = h.get("precipitation", [])
        snowfalls = h.get("snowfall", [])    # cm snö under timmen
        rain_probs = h.get("precipitation_probability", [])
        wcodes = h.get("weathercode", [])

        def _at(arr, i):
            return arr[i] if i < len(arr) else None

        records = []
        for i, t_raw in enumerate(times):
            temp = _at(temps, i)
            if temp is None:
                continue
            # Open-Meteo med timezone=UTC ger naiva UTC-tider ("2026-06-29T14:00").
            dt = datetime.fromisoformat(t_raw).replace(tzinfo=zoneinfo.ZoneInfo("UTC")).astimezone(_local_tz())

            cloud_pct = _at(clouds, i)            # redan procent (0–100)
            wind      = _at(winds, i)             # m/s (windspeed_unit=ms)
            wind_dir  = _at(wind_dirs, i)
            precip    = _at(precips, i)           # mm under timmen
            rain_prob = _at(rain_probs, i)        # procent (kan saknas)
            wcode     = _at(wcodes, i)

            snowfall_cm = _at(snowfalls, i)
            is_rain = (wcode in _RAIN_WMO) or (
                precip is not None and precip > 0 and wcode not in _SNOW_WMO
                and not (snowfall_cm is not None and snowfall_cm > 0
                         and temp is not None and temp <= 1.0))
            precip_cat = 3 if is_rain else 0      # behåller gamla SMHI-semantiken: 3 = regn
            if rain_prob is None:
                rain_prob = 100.0 if is_rain else 0.0
            thunder = 100.0 if wcode in _THUNDER_WMO else 0.0

            records.append((dt, temp, cloud_pct, wind, wind_dir, precip_cat, rain_prob, thunder,
                            snowfall_cm))

        if not records:
            print("⚠️ Open-Meteo: tom prognos - försöker igen senare")       # tillfälligt; larm efter två missar i rad
            return False

        with get_db() as conn:
            with conn.cursor() as cur:
                cur.executemany("""
                    INSERT INTO weather_forecast (timestamp, temp, cloud_cover, wind_speed, wind_dir, precipitation_category, rain_probability, thunder_probability, snowfall_cm)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (timestamp) DO UPDATE
                    SET temp        = EXCLUDED.temp,
                        cloud_cover = EXCLUDED.cloud_cover,
                        wind_speed  = EXCLUDED.wind_speed,
                        wind_dir    = EXCLUDED.wind_dir,
                        precipitation_category = EXCLUDED.precipitation_category,
                        rain_probability       = EXCLUDED.rain_probability,
                        thunder_probability    = EXCLUDED.thunder_probability,
                        snowfall_cm            = EXCLUDED.snowfall_cm
                """, records)
            conn.commit()
        clear_forecast_cache()
        print(f"📥 Väderprognos hämtad från Open-Meteo ({len(records)} timmar).")
        return True
    except requests.RequestException as e:
        # Avbrott, avhugget svar och ogiltig JSON är driftstörning. Oväntade fel (databas) är kvar som ❌.
        print(f"⚠️ Open-Meteo svarade inte ({type(e).__name__}) - försöker igen senare")
    except Exception as e:
        print(f"❌ Fel vid Open-Meteo väder-API: {e}")
    return False

# #1241: huvudloopen, solutsikten, planklockan och tidslinjen frågar
# get_weather_at en gång per timme. Varje anrop var en egen databasfråga.
# När databasen var långsam stod loopen still i get_weather_at
# (telemetri 2026-12-23). Prognosen läses nu i ett svep och återanvänds
# en minut; en misslyckad omläsning behåller senast kända rader.
_FORECAST_TTL_S = 60.0
_forecast_cache = {"at": 0.0, "rows": None}


def clear_forecast_cache():
    """Tömmer prognoscachen. Anropas efter en lyckad hämtning och i tester."""
    _forecast_cache["at"] = 0.0
    _forecast_cache["rows"] = None


def _forecast_key(dt):
    hour = dt.replace(minute=0, second=0, microsecond=0)
    if hour.tzinfo is None:
        hour = hour.replace(tzinfo=_local_tz())
    return int(hour.timestamp())


def _forecast_values(cloud, wind, temp, wind_dir):
    return (
        float(cloud) if cloud is not None else None,
        float(wind) if wind is not None else None,
        float(temp) if temp is not None else None,
        float(wind_dir) if wind_dir is not None else None,
    )


def _load_forecast_rows():
    with get_db(timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT timestamp, cloud_cover, wind_speed, temp, wind_dir FROM weather_forecast"
            )
            fetched = cur.fetchall()
    rows = {}
    for ts, cloud, wind, temp, wind_dir in fetched:
        if ts is None:
            continue
        rows[_forecast_key(ts)] = _forecast_values(cloud, wind, temp, wind_dir)
    return rows


def _forecast_rows():
    now = time.time()
    cached = _forecast_cache["rows"]
    if cached is not None and now - _forecast_cache["at"] < _FORECAST_TTL_S:
        return cached
    try:
        rows = _load_forecast_rows()
    except Exception:
        if cached is not None:
            # Behåll senast kända prognos och vänta en TTL till, så ett
            # databasfel inte blir en ny väntan per timme i samma varv.
            _forecast_cache["at"] = now
            return cached
        raise
    _forecast_cache["rows"] = rows
    _forecast_cache["at"] = now
    return rows


def get_weather_at(dt):
    try:
        row = _forecast_rows().get(_forecast_key(dt))
        if row:
            # FIX (ML-korrekthet): Applicera INTE väder-biasen här. Den loggade
            # Vi returnerar RÅ prognostemp (ingen bias-korrigering här). En ev. framtida
            # korrigering bör ske i en separat get_weather_at_corrected() hos de konsumenter
            # som vill ha den – inte här – annars riskeras en återkopplingsloop mot den egna
            # träningsdatan (forecast_temp loggas ju och används som träningssignal).
            return row
    except Exception as e:
        # Databasen svarar inte (QueryCanceled/PoolTimeout/brytaren pausar, hus 684a1da6): drift,
        # degradera ärligt till okänt väder med ⚠️ som nordpool/learning - inte ett ❌-ärende per modul.
        if type(e).__name__ in ("QueryCanceled", "LockNotAvailable", "PoolTimeout", "DatabaseBackoff",
                                "TooManyConnections") or getattr(e, "sqlstate", None) in ("57014", "55P03"):
            print(f"⚠️ Väderläsningen avbröts, databasen svarar inte ({type(e).__name__}) - vädret är okänt det här varvet.")
        else:
            print(f"❌ Fel vid läsning av väder från DB: {e}")
    # #800: ingen prognosrad är saknad data, inte klar himmel, vindstilla och 0 °C.
    return None, None, None, None

def get_current_weather():
    cloud, wind, temp, wind_dir = get_weather_at(datetime.now(_local_tz()))
    return cloud, wind, wind_dir, temp

def estimate_solar_w(cloud_cover_pct, dt):
    """
    Skräddarsydd modell för 16 kWp, 45° takvinkel, rakt söderläge.
    Helt utan skuggning.
    """
    month = dt.month
    hour = dt.hour + dt.minute / 60.0

    sun_times = {
        1: (8.5, 15.5), 2: (7.5, 17.0), 3: (6.2, 18.0), 4: (5.0, 20.0),
        5: (4.5, 21.5), 6: (4.0, 22.0), 7: (4.5, 21.7), 8: (5.5, 20.5),
        9: (6.5, 19.0), 10: (7.5, 17.5), 11: (8.0, 15.5), 12: (8.7, 15.0)
    }
    sunrise, sunset = sun_times[month]

    if hour < sunrise or hour >= sunset:
        return 0.0

    day_progress = (hour - sunrise) / (sunset - sunrise)

    monthly_efficiency = {
        1: 0.35, 2: 0.50, 3: 0.70, 4: 0.85,
        5: 0.95, 6: 1.00, 7: 0.95, 8: 0.85,
        9: 0.75, 10: 0.55, 11: 0.40, 12: 0.30,
    }
    peak_w = 16000 * monthly_efficiency[month]
    
    # Perfekt sinuskurva för sydligt läge
    clear_sky_prod = math.sin(day_progress * math.pi) * peak_w
    
    cloud_factor = 1.0 - (cloud_cover_pct / 100.0) * 0.85

    return round(clear_sky_prod * cloud_factor, 1)

def get_smart_solar_w(cloud_cover_pct, dt, solar_profile=None, *, use_external=True,
                      snow_guard=True):
    """Prefer configured HA intervals, then the learned profile/internal model.
    Okänt molntäcke utan extern prognos ger None (#800) - förut räknades det som
    klar himmel och planeringen väntade sig full solproduktion vid väderbortfall.
    Snötäckta paneler (solar_snow.py) ger 0 oavsett källa; snow_guard=False
    bara för solsken som värmer huset, inte panelernas prognos."""
    if snow_guard:
        import solar_snow
        if solar_snow.covered():
            return 0.0
    if use_external:
        import ha_solar_forecast
        external = ha_solar_forecast.power_at(dt)
        if external is not None:
            return external
    if cloud_cover_pct is None:
        return None
    if solar_profile is None:
        solar_profile = learning.get_solar_profile()
    if solar_profile:
        roof_max = solar_profile.get((dt.month, dt.hour))
        if roof_max is not None:
            return max(0.0, roof_max * (1.0 - (cloud_cover_pct / 100.0) * 0.85))
    return estimate_solar_w(cloud_cover_pct, dt)

def get_hourly_solar_w(cloud_cover_pct, dt, solar_profile=None, *, snow_guard=True):
    """Hourly consumers use a time-weighted mean of native Solcast intervals."""
    if snow_guard:
        import solar_snow
        if solar_snow.covered():
            return 0.0
    import ha_solar_forecast
    external = ha_solar_forecast.hourly_w(dt)
    if external is not None:
        return external
    return get_smart_solar_w(cloud_cover_pct, dt, solar_profile, use_external=False,
                             snow_guard=False)


SUNNY_RATIO = 0.55          # prognosen minst så här stor andel av klarväder = soligt
SUNNY_MIN_CLEAR_KWH = 1.5   # ... och det ska finnas sol att tala om (inte skymning eller vintermörker)


def sunny_verdict(forecast_kwh, clear_kwh):
    """True om en period väntas bli solig: prognosen är en stor del av vad en klar himmel hade gett."""
    return clear_kwh >= SUNNY_MIN_CLEAR_KWH and forecast_kwh >= SUNNY_RATIO * clear_kwh


def sun_outlook(start, hours):
    """{'kwh', 'clear_kwh', 'sunny'} för solskenet de kommande timmarna (väderprognos mot klarväder).
    Det här är solinstrålning, inte solel: den värmer huset genom fönstren även utan solceller (#734),
    så 'sunny' gäller alla hus. kwh är modellens mått på instrålningen och ska inte visas som
    väntad elproduktion för ett hus utan paneler."""
    profile = learning.get_solar_profile()
    kwh = clear = 0.0
    known = 0
    h0 = start.replace(minute=0, second=0, microsecond=0)
    for i in range(int(hours)):
        h = h0 + timedelta(hours=i)
        cloud, _, _, _ = get_weather_at(h)
        w = get_hourly_solar_w(cloud, h, profile, snow_guard=False)  # solsken värmer huset även med snö på panelerna
        if w is None:      # okänd timme räknas varken som sol eller mulet (#800)
            continue
        known += 1
        kwh += w / 1000.0
        clear += get_smart_solar_w(0.0, h, profile, use_external=False, snow_guard=False) / 1000.0
    if not known:
        return {"kwh": None, "clear_kwh": None, "sunny": False}
    return {"kwh": round(kwh, 1), "clear_kwh": round(clear, 1), "sunny": sunny_verdict(kwh, clear)}


def hourly_temps(start, hours=24):
    """Timvisa prognostemperaturer (°C) från innevarande timme, `hours` framåt.

    Lista med float|None där index 0 är timmen `start` ligger i — en timme
    utan prognosrad är None på sin position, aldrig borttagen (annars hamnar
    resten på fel timme mot priserna). Skickas som outdoor_forecast i
    planner-kontraktet (#9) så värmepumps-MPC:n ser köldknäppar i förväg.
    DB-fel ger [None]*hours: saknad prognos, inte 0 °C (#800)."""
    h0 = start.replace(minute=0, second=0, microsecond=0)
    if h0.tzinfo is None:
        h0 = h0.replace(tzinfo=_local_tz())
    out = [None] * int(hours)
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT timestamp, temp FROM weather_forecast WHERE timestamp >= %s AND timestamp < %s",
                    (h0, h0 + timedelta(hours=int(hours))),
                )
                rows = cur.fetchall()
    except Exception as e:
        print(f"⚠️ Kunde inte läsa timprognos från DB: {e}")
        return out
    base = int(h0.timestamp() // 3600)
    for ts, temp in rows:
        if ts is None or temp is None:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=_local_tz())
        i = int(ts.timestamp() // 3600) - base
        if 0 <= i < len(out):
            out[i] = float(temp)
    return out

def get_solar_forecast_now_and_next(has_solar=True):
    """Solprognos i W nu och nästa timme. Utan solceller är den 0 (#734) - modellen nedan antar
    annars en anläggning som inte finns. Solsken som värmer huset är sun_outlooks sak, inte den här."""
    if not has_solar:
        return 0.0, 0.0
    now       = datetime.now(_local_tz())
    next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    cloud_now,  _, _, _ = get_weather_at(now)
    cloud_next, _, _, _ = get_weather_at(next_hour)

    solar_now  = get_smart_solar_w(cloud_now,  now)
    solar_next = get_smart_solar_w(cloud_next, next_hour)

    return solar_now, solar_next

def is_raining_soon(hours_ahead=2):
    """
    Kollar om det regnar (eller kommer regna inom `hours_ahead` timmar).
    Returnerar True om regn (kategori 3, 4, 5, 6) detekteras.
    """
    try:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT 1 FROM weather_forecast
                WHERE timestamp >= NOW() AND timestamp < NOW() + (%s * INTERVAL '1 hour')
                AND precipitation_category >= 3
                LIMIT 1
            """, (hours_ahead,))
            return cur.fetchone() is not None
    except Exception:
        return False

def is_thundering_soon(hours_ahead=2):
    """
    Kollar om åska rapporteras nu eller inom `hours_ahead` timmar.
    Returnerar True om åsk-sannolikheten överstiger THUNDER_PROB_THRESHOLD.
    """
    try:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT 1 FROM weather_forecast
                WHERE timestamp >= NOW() AND timestamp < NOW() + (%s * INTERVAL '1 hour')
                AND thunder_probability >= %s
                LIMIT 1
            """, (hours_ahead, THUNDER_PROB_THRESHOLD))
            return cur.fetchone() is not None
    except Exception:
        return False
