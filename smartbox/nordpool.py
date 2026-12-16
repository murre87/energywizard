import os
import math
import time
import requests
import psycopg
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
import zoneinfo

SWE_TZ = zoneinfo.ZoneInfo("Europe/Stockholm")

DB_HOST = os.environ.get("POSTGRES_HOST", "postgres-smartbox")
DB_USER = os.environ.get("POSTGRES_USER")
DB_PASS = os.environ.get("POSTGRES_PASSWORD")
DB_NAME = os.environ.get("POSTGRES_DB")

# Val av priskälla: "elprisetjustnu" (default, oförändrat) eller "ha_nordpool"
# (läs Home Assistants egen nordpool-integration istället för att hämta själva).
# Opt-in - installationer utan PRICE_SOURCE satt påverkas inte alls.
PRICE_SOURCE = os.environ.get("PRICE_SOURCE", "elprisetjustnu").strip().lower()
NORDPOOL_HA_ENTITY = os.environ.get("NORDPOOL_HA_ENTITY", "sensor.nordpool").strip()

from logger import get_db

# Verklig köp-/säljkostnad kr/kWh - EN plats för formeln som annars var duplicerad i
# gpm.py, mpc.py, pump_runtime.py och smartdashboard/app.py (källoberoende konstanter:
# nätavgift+skatt+elhandlarens avgift är redan momsinklusive, oavsett vilken bas spotpriset
# har). Sälj: ingen moms på sålt solöverskott (svenska skatteregler för mikroproduktion).
BUY_FIXED_KR = 0.62675        # Sverige (standard): nätöverföring + energiskatt + elhandlarens påslag, inkl. moms
SELL_FIXED_KR = 0.02125
VAT_FACTOR = 1.25

# ---- Elpris och avgifter per land (2026-11-03) ----------------------------------------------------------------
# Allt som gör spotpriset till en verklig kostnad går att ställa in: i webben (Inställningar -> Elpris och avgifter,
# sparas i /data/energywizard.json), med miljövariabler (PRICE_COUNTRY, PRICE_AREA, PRICE_VAT_PCT, PRICE_BUY_EXTRA,
# PRICE_SELL_EXTRA, PRICE_SELL_VAT, PRICE_CURRENCY) eller inte alls (= Sverige, exakt som förut).
# Landet ger bara standardmoms, valuta och elområden - nätavgift, energiskatt och påslag står på elräkningen och
# skiljer sig mellan nätbolag, så de skrivs in av användaren (0 om inget anges, utom Sverige).
# Momssatserna är de allmänna för hushållsel; kontrollera mot elräkningen (t.ex. är Nordnorge momsfritt).
COUNTRIES = {
    "SE": {"name": "Sverige", "vat_pct": 25.0, "currency": "SEK", "areas": ["SE1", "SE2", "SE3", "SE4"],
           "buy_extra": BUY_FIXED_KR, "sell_extra": SELL_FIXED_KR},
    "NO": {"name": "Norge", "vat_pct": 25.0, "currency": "NOK", "areas": ["NO1", "NO2", "NO3", "NO4", "NO5"]},
    "DK": {"name": "Danmark", "vat_pct": 25.0, "currency": "DKK", "areas": ["DK1", "DK2"]},
    "FI": {"name": "Finland", "vat_pct": 25.5, "currency": "EUR", "areas": ["FI"]},
    "EE": {"name": "Estland", "vat_pct": 24.0, "currency": "EUR", "areas": ["EE"]},
    "LV": {"name": "Lettland", "vat_pct": 21.0, "currency": "EUR", "areas": ["LV"]},
    "LT": {"name": "Litauen", "vat_pct": 21.0, "currency": "EUR", "areas": ["LT"]},
    "DE": {"name": "Tyskland", "vat_pct": 19.0, "currency": "EUR", "areas": ["DE-LU"]},
    "NL": {"name": "Nederländerna", "vat_pct": 21.0, "currency": "EUR", "areas": ["NL"]},
    "BE": {"name": "Belgien", "vat_pct": 6.0, "currency": "EUR", "areas": ["BE"]},
    "AT": {"name": "Österrike", "vat_pct": 20.0, "currency": "EUR", "areas": ["AT"]},
    "FR": {"name": "Frankrike", "vat_pct": 20.0, "currency": "EUR", "areas": ["FR"]},
    "PL": {"name": "Polen", "vat_pct": 23.0, "currency": "PLN", "areas": ["PL"]},
    "CZ": {"name": "Tjeckien", "vat_pct": 21.0, "currency": "CZK", "areas": ["CZ"], "timezone": "Europe/Prague"},
    "GB": {"name": "Storbritannien", "vat_pct": 5.0, "currency": "GBP", "areas": ["GB"]},
    "AU": {"name": "Australia", "vat_pct": 10.0, "currency": "AUD", "areas": ["AU"],
           "timezone": "Australia/Sydney"},
}
CURRENCY_SYMBOL = {"SEK": "kr", "NOK": "kr", "DKK": "kr", "EUR": "€", "PLN": "zł", "GBP": "£", "CZK": "Kč", "AUD": "A$"}

# Ungefärligt värde i SEK för en enhet av valutan (Emil 2026-12-08: "skala per valuta"). Styrningens fasta prisgränser
# (billig dag, hysteres, kylningstillägg, elbilens poängvikter) är kalibrerade i kronor; i en annan valuta delas de med
# faktorn så att de betyder ungefär lika mycket. Det är storleksordningen som räknas, inte dagskursen. SEK = 1: exakt som förut.
SEK_PER_UNIT = {"SEK": 1.0, "NOK": 0.95, "DKK": 1.5, "EUR": 11.2, "PLN": 2.6, "GBP": 13.2, "CZK": 0.45, "AUD": 6.9}


def price_scale(c=None) -> float:
    """Faktor som en gräns i kronor multipliceras med för installationens valuta (1,0 för SEK och okänd valuta)."""
    c = c or cost_settings()
    return 1.0 / SEK_PER_UNIT.get(str(c.get("currency") or "SEK").upper(), 1.0)


def _setting(key, env, default=None):
    try:
        import ew_settings
        v = ew_settings.get(key)
    except Exception:
        v = None
    if v in (None, ""):
        v = os.environ.get(env, "").strip() or None
    return default if v in (None, "") else v


def _num(v, default):
    try:
        value = float(str(v).replace(",", "."))
        return value if math.isfinite(value) else default
    except (TypeError, ValueError):
        return default


def cost_settings() -> dict:
    """Gällande land, elområde, moms och avgifter. Utan inställningar: Sverige SE3 med dagens värden."""
    country = str(_setting("price_country", "PRICE_COUNTRY", "SE")).upper()
    preset = COUNTRIES.get(country, COUNTRIES["SE"] if country == "SE" else {"vat_pct": 0.0, "currency": "EUR", "areas": []})
    area = str(_setting("price_area", "PRICE_AREA", "SE3" if country == "SE" else (preset.get("areas") or [""])[0])).upper()
    currency = str(_setting("price_currency", "PRICE_CURRENCY", preset.get("currency", "EUR"))).upper()
    return {
        "country": country, "area": area, "currency": currency, "symbol": CURRENCY_SYMBOL.get(currency, currency),
        "timezone": price_timezone_name(country),
        "vat_pct": _num(_setting("price_vat_pct", "PRICE_VAT_PCT"), preset.get("vat_pct", 0.0)),
        "buy_extra": _num(_setting("price_buy_extra", "PRICE_BUY_EXTRA"), preset.get("buy_extra", 0.0)),
        "sell_extra": _num(_setting("price_sell_extra", "PRICE_SELL_EXTRA"), preset.get("sell_extra", 0.0)),
        "sell_factor": _sell_factor("price_sell_factor", "PRICE_SELL_FACTOR"),
        "sell_negative_factor": _sell_factor("price_sell_negative_factor", "PRICE_SELL_NEGATIVE_FACTOR"),
        "buy_mode": str(_setting("price_buy_mode", "PRICE_BUY_MODE", "spot")),
        "buy_fixed": _num(_setting("price_buy_fixed", "PRICE_BUY_FIXED"), None),
        "buy_nt": _num(_setting("price_buy_nt", "PRICE_BUY_NT"), None),
        "buy_vt": _num(_setting("price_buy_vt", "PRICE_BUY_VT"), None),
        "hdo_price_source": str(_setting("price_hdo_price_source", "PRICE_HDO_PRICE_SOURCE", "manual")),
        "sell_mode": str(_setting("price_sell_mode", "PRICE_SELL_MODE", "spot")),
        "sell_fixed": _num(_setting("price_sell_fixed", "PRICE_SELL_FIXED"), None),
        "hdo_entity": str(_setting("price_hdo_entity", "PRICE_HDO_ENTITY", "")),
        "distribution_nt": _num(_setting("price_distribution_nt", "PRICE_DISTRIBUTION_NT"), None),
        "distribution_vt": _num(_setting("price_distribution_vt", "PRICE_DISTRIBUTION_VT"), None),
        "sell_vat": str(_setting("price_sell_vat", "PRICE_SELL_VAT", "false")).lower() in ("1", "true", "ja", "yes"),
        # Tidstariff (issue #98): extra nätavgift per kWh (inkl. moms) under höglasttid, t.ex. Ellevio/E.ON/Vattenfall
        # vardagar 06-22 november-mars. 0 = ingen tidstariff (som förut).
        "tou_extra": _num(_setting("price_tou_extra", "PRICE_TOU_EXTRA"), 0.0),
        "tou_hours": _span_setting(_setting("price_tou_hours", "PRICE_TOU_HOURS", "6-22"), (6, 22), 0, 24),
        "tou_months": _span_setting(_setting("price_tou_months", "PRICE_TOU_MONTHS", "11-3"), (11, 3), 1, 12),
        "tou_weekdays": str(_setting("price_tou_weekdays", "PRICE_TOU_WEEKDAYS", "true")).lower() not in ("0", "false", "nej", "no"),
    }


def price_timezone_name(country=None):
    country = country or str(_setting("price_country", "PRICE_COUNTRY", "SE")).upper()
    default = COUNTRIES.get(country, {}).get("timezone", "Europe/Stockholm")
    name = str(_setting("price_timezone", "PRICE_TIMEZONE", default))
    try:
        zoneinfo.ZoneInfo(name)
    except (ValueError, zoneinfo.ZoneInfoNotFoundError):
        return default
    return name


def price_timezone():
    return zoneinfo.ZoneInfo(price_timezone_name())


def price_final_mode():
    """auto detects Amber forecasts; true freezes published prices, false refreshes them."""
    value = str(_setting("price_final", "PRICE_FINAL", "auto")).lower()
    return value if value in ("true", "false") else "auto"


HA_REFRESH_SECONDS = 300
_ha_refresh_state = {}


def _ha_source_key():
    c = cost_settings()
    return (tuple(_price_entities()), c["country"], c["area"], c["timezone"], price_final_mode(),
            str(_setting("price_current_entity", "PRICE_CURRENT_ENTITY", "")))


def _span_setting(v, default, lo, hi):
    """"6-22" -> (6, 22). Ogiltigt -> standard."""
    try:
        a, b = (int(x) for x in str(v).replace("–", "-").split("-"))
        if lo <= a <= hi and lo <= b <= hi:
            return (a, b)
    except (TypeError, ValueError):
        pass
    return default


def _in_span(x, span, wrap_inclusive):
    a, b = span
    if a <= b:
        return a <= x <= b if wrap_inclusive else a <= x < b
    return x >= a or (x <= b if wrap_inclusive else x < b)


def tou_extra_at(t, c=None) -> float:
    """Tidstariffens tillägg för timmen som börjar vid t (svensk tid). 0 utan tid eller utan tidstariff.
    Timmar: start <= timme < slut (6-22 = 06:00-21:59). Månader: båda inklusive (11-3 = nov-mars)."""
    c = c or cost_settings()
    if not c["tou_extra"] or t is None:
        return 0.0
    from zoneinfo import ZoneInfo
    lt = t.astimezone(ZoneInfo(c.get("timezone", "Europe/Stockholm"))) if getattr(t, "tzinfo", None) else t
    if c["tou_weekdays"] and lt.weekday() >= 5:
        return 0.0
    if not _in_span(lt.month, c["tou_months"], True) or not _in_span(lt.hour, c["tou_hours"], False):
        return 0.0
    return c["tou_extra"]


# Nord Pools öppna dataportal (samma som Home Assistants inbyggda Nord Pool-integration använder): day-ahead
# per elområde i vald valuta, utan nyckel (#392). Täcker Norden, Baltikum, NL, BE, FR, DE, AT, PL och
# Storbritannien (N2EX, timpriser). Inte Tjeckien och Australien - där gäller HA-sensorn som förut.
NORDPOOL_API = "https://dataportal-api.nordpoolgroup.com/api/DayAheadPrices"
NORDPOOL_API_AREA = {"DE-LU": "GER", "GB": "UK"}
NORDPOOL_API_CURRENCIES = ("EUR", "SEK", "NOK", "DKK", "PLN", "GBP")
NORDPOOL_API_COUNTRIES = ("SE", "NO", "DK", "FI", "EE", "LV", "LT", "DE", "NL", "BE", "AT", "FR", "PL", "GB")


def nordpool_api_supported(c=None) -> bool:
    c = c or cost_settings()
    return (c["country"] in NORDPOOL_API_COUNTRIES and c["area"] in COUNTRIES.get(c["country"], {}).get("areas", [])
            and c["currency"] in NORDPOOL_API_CURRENCIES)


def price_source() -> str:
    """Sverige: elprisetjustnu.se. Vald prissensor i HA: den (med Nord Pools portal som reserv). Andra länder
    utan vald sensor: Nord Pools portal där den täcker landet, annars HA:s prissensor."""
    if "PRICE_SOURCE" in os.environ:
        return PRICE_SOURCE
    try:
        import ew_settings
        if ew_settings.get("price_ha_entity"):          # vald prissensor i HA (Inställningar / installationen)
            return "ha_nordpool"
    except Exception:
        pass
    if cost_settings()["country"] == "SE":
        return PRICE_SOURCE
    if nordpool_api_supported():
        return "nordpool_api"
    return "ha_nordpool"


def _vat_factor() -> float:
    return 1.0 + cost_settings()["vat_pct"] / 100.0


def prices_include_vat() -> bool:
    """True om elpriser.sek_per_kwh redan är momsinklusive. Prissensorer i HA: enligt inställningen
    (Nord Pool i HA har moms som standard, ENTSO-e/EPEX oftast inte, Octopus/Amber alltid)."""
    if price_source() != "ha_nordpool":
        return False
    default = "false" if cost_settings()["country"] == "CZ" else "true"
    try:
        import ew_settings
        explicit = ew_settings.get("price_includes_vat") is not None or "PRICE_INCLUDES_VAT" in os.environ
    except Exception:
        explicit = True
    if not explicit and not explicit_price_entity():
        kind = auto_price_entity()[1]                 # automatiskt vald sensor: integrationens vanliga format
        if kind in AUTO_PRICE_VAT:
            default = "true" if AUTO_PRICE_VAT[kind] else "false"
    return str(_setting("price_includes_vat", "PRICE_INCLUDES_VAT", default)).lower() not in ("0", "false", "nej", "no")


def high_load_window() -> dict:
    """Effekttariffens höglasttid (#180). Tidigare hårdkodad till Jönköping Energi (vardagar 07-20, nov-mars).
      - power_high_enabled = true: egna tider (power_high_hours / _months / _weekdays), source "egen"
      - power_high_enabled = false: ingen höglasttid alls, source "av"
      - inte satt + tidstariff inställd: tidstariffens tider (nätbolagets höglast), source "tidstariff"
      - inte satt alls: den klassiska svenska höglasttiden 07-20 vardagar nov-mars, source "standard" (visas inte
        på Översikt, men effektvaktens bas/höglastgränser fungerar som förut för befintliga installationer)."""
    en = _setting("power_high_enabled", "POWER_HIGH_ENABLED")
    if en is not None and str(en).lower() in ("0", "false", "no", "nej"):
        return {"source": "av", "hours": (0, 0), "months": (1, 12), "weekdays": True}
    if en is not None:
        return {"source": "egen",
                "hours": _span_setting(_setting("power_high_hours", "POWER_HIGH_HOURS", "7-20"), (7, 20), 0, 24),
                "months": _span_setting(_setting("power_high_months", "POWER_HIGH_MONTHS", "11-3"), (11, 3), 1, 12),
                "weekdays": str(_setting("power_high_weekdays", "POWER_HIGH_WEEKDAYS", "true")).lower() not in ("0", "false", "no")}
    c = cost_settings()
    if c.get("tou_extra"):
        return {"source": "tidstariff", "hours": c["tou_hours"], "months": c["tou_months"], "weekdays": c["tou_weekdays"]}
    return {"source": "standard", "hours": (7, 20), "months": (11, 3), "weekdays": True}


def is_high_load_time(dt, w=None) -> bool:
    """Är timmen dt (svensk tid) höglasttid för effekttariffen? Se high_load_window()."""
    w = w or high_load_window()
    if w["source"] == "av" or dt is None:
        return False
    lt = dt.astimezone(price_timezone()) if getattr(dt, "tzinfo", None) else dt
    if w["weekdays"] and lt.weekday() >= 5:
        return False
    return _in_span(lt.month, w["months"], True) and _in_span(lt.hour, w["hours"], False)


def tou_spot_extra(t, c=None) -> float:
    """Tidstariffens tillägg uttryckt i spotprisets bas (samma enhet som elpriser-tabellen), så att det kan läggas
    på spotpriset när kvartar rangordnas och jämförs (#179). Tariffen anges inklusive moms."""
    extra = tou_extra_at(t, c)
    if not extra:
        return 0.0
    return extra if prices_include_vat() else extra / _vat_factor()


def planning_buy_price(spot, t, c=None):
    """Purchase price in the spot-price scale used by the priority engine."""
    if spot is None:
        return None
    c = c or cost_settings()
    if c.get("buy_mode", "spot") == "spot" and not (c.get("country") == "CZ" and c.get("hdo_entity")):
        extra = tou_spot_extra(t, c)
        return spot + extra if extra else spot
    scale = 1.0 if prices_include_vat() else _vat_factor()
    return (full_buy_cost(spot, t) - c["buy_extra"]) / scale


def full_buy_cost(spot: float, t=None) -> float:
    """Verklig köpkostnad per kWh inkl moms, nätöverföring och skatt (i landets valuta). Dubbelräknar aldrig
    moms oavsett vilken bas spotpriset har. Med t (timmens start) räknas tidstariffen in."""
    c = cost_settings()
    if c["country"] == "CZ" and c["buy_mode"] == "hdo":
        from distribution_tariff import purchase_at
        return purchase_at(t, c)
    from distribution_tariff import distribution_at
    extra = c["buy_extra"] + tou_extra_at(t, c) + distribution_at(t, c)
    if c["buy_mode"] == "fixed":
        return c["buy_fixed"] + extra
    if prices_include_vat():
        return spot + extra
    return spot * _vat_factor() + extra


def _sell_factor(key, env):
    value = _num(_setting(key, env), 1.0)
    return value if 0 <= value <= 10 else 1.0


def full_sell_income(spot: float) -> float:
    """Verklig försäljningsintäkt per kWh vid export. Sverige: ingen moms på sålt överskott (mikroproduktion)."""
    c = cost_settings()
    if c["sell_mode"] == "fixed":
        return c["sell_fixed"] + c["sell_extra"]
    f = _vat_factor()
    base = spot / f if prices_include_vat() else spot
    factor = c["sell_factor"] if base >= 0 else c["sell_negative_factor"]
    return (base * f if c["sell_vat"] else base) * factor + c["sell_extra"]


def _sql_tou(c, tcol):
    if not c["tou_extra"] or not tcol:
        return ""
    tz = c.get("timezone", "Europe/Stockholm").replace("'", "''")
    lt = f"({tcol} AT TIME ZONE '{tz}')"
    (ha, hb), (ma, mb) = c["tou_hours"], c["tou_months"]
    hour = f"EXTRACT(HOUR FROM {lt})"
    month = f"EXTRACT(MONTH FROM {lt})"
    hcond = f"({hour} >= {ha} AND {hour} < {hb})" if ha <= hb else f"({hour} >= {ha} OR {hour} < {hb})"
    mcond = f"({month} BETWEEN {ma} AND {mb})" if ma <= mb else f"({month} >= {ma} OR {month} <= {mb})"
    dcond = f" AND EXTRACT(ISODOW FROM {lt}) < 6" if c["tou_weekdays"] else ""
    return f" + CASE WHEN {hcond} AND {mcond}{dcond} THEN {c['tou_extra']} ELSE 0 END"


def sql_buy_cost_expr(col: str, tcol: str | None = None) -> str:
    """Samma formel som SQL-uttryck (Postgres), för ställen som räknar i databasen
    istället för rad-för-rad i Python (pump_runtime.py, smartdashboard). tcol = tidskolumnen (tidstariffen)."""
    c = cost_settings()
    if c["country"] == "CZ" and c["buy_mode"] == "hdo":
        from distribution_tariff import sql_purchase_expr
        return sql_purchase_expr(tcol, c)
    from distribution_tariff import sql_distribution_expr
    tou = _sql_tou(c, tcol) + sql_distribution_expr(tcol, c)
    if c["buy_mode"] == "fixed":
        return f"({c['buy_fixed']} + {c['buy_extra']}{tou})"
    if prices_include_vat():
        return f"({col} + {c['buy_extra']}{tou})"
    return f"({col} * {_vat_factor()} + {c['buy_extra']}{tou})"


def sql_sell_income_expr(col: str) -> str:
    c = cost_settings()
    if c["sell_mode"] == "fixed":
        return f"({c['sell_fixed']} + {c['sell_extra']})"
    f = _vat_factor()
    base = f"({col} / {f})" if prices_include_vat() else f"{col}"
    scaled = f"{base}{f' * {f}' if c['sell_vat'] else ''}"
    if c["sell_factor"] != 1 or c["sell_negative_factor"] != 1:
        scaled = f"({scaled}) * (CASE WHEN {base} >= 0 THEN {c['sell_factor']} ELSE {c['sell_negative_factor']} END)"
    return f"({scaled} + {c['sell_extra']})"

_INSERT_MISSING_PRICE_INTERVALS = """
    INSERT INTO elpriser (time_start, time_end, sek_per_kwh)
    VALUES (%s, %s, %s)
    ON CONFLICT (time_start) DO UPDATE SET
        time_end = EXCLUDED.time_end, sek_per_kwh = EXCLUDED.sek_per_kwh
    WHERE elpriser.time_end IS NULL
"""


# Schemat säkras en gång per (databas, schema) och process, inte vid varje prisvarv: get_price_info
# anropar init_db varje minut, och CREATE/ALTER TABLE tar ett exklusivt lås även när tabellen redan
# finns. Bakom en annan transaktion (webbens läsningar, en uppgradering) väntade DDL:en i låskön,
# blockerade nya läsningar bakom sig och föll till slut med QueryCanceled (#937) - samma mönster som
# settings._ensure_schema_once (#732/#733) och loggerns katalogkollar (#788/#868). Nyckeln läses ur
# anslutningen så att ett annat schema (tester, återställd databas) säkras på nytt. Ett misslyckat
# försök provas igen tidigast efter en minut, så en låst databas inte får en DDL-begäran i minuten.
_init_db_done: set = set()
_init_db_retry_at: dict = {}
_INIT_DB_RETRY_S = 60


def _is_db_timeout(e) -> bool:
    """lock_timeout/statement_timeout (settings.CONNECT_OPTS) avbröt frågan: databasen hann inte svara
    i tid. Drift, inte programfel (samma klassning som logger._is_lock_contention/_is_query_canceled)."""
    return e.__class__.__name__ in ("LockNotAvailable", "QueryCanceled") or \
        getattr(e, "sqlstate", None) in ("55P03", "57014")


def init_db():
    key = None
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database(), current_schema()")
                key = cur.fetchone()
                if key in _init_db_done:
                    return True
                if time.time() < _init_db_retry_at.get(key, 0):
                    return False
                # Katalogkoll utan tabellås: DDL bara för det som verkligen saknas.
                cur.execute("SELECT to_regclass('elpriser')")
                if cur.fetchone()[0] is None:
                    cur.execute("""
                        CREATE TABLE elpriser (
                            time_start TIMESTAMP WITH TIME ZONE PRIMARY KEY,
                            time_end   TIMESTAMP WITH TIME ZONE,
                            sek_per_kwh NUMERIC
                        )
                    """)
                else:
                    cur.execute("SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('elpriser') "
                                "AND attname = 'time_end' AND NOT attisdropped")
                    if cur.fetchone() is None:
                        # Kort låsväntan: en väntande ACCESS EXCLUSIVE blockerar nya läsningar i låskön.
                        cur.execute("SET LOCAL lock_timeout = '1000'")
                        cur.execute("ALTER TABLE elpriser ADD COLUMN IF NOT EXISTS time_end TIMESTAMPTZ")
            conn.commit()
        _init_db_done.add(key)
        _init_db_retry_at.pop(key, None)
        return True
    except Exception as e:
        if key is not None:
            _init_db_retry_at[key] = time.time() + _INIT_DB_RETRY_S
        if _is_db_timeout(e):
            print(f"⚠️ elpriser: databasen upptagen av en annan transaktion, schemat säkras igen senare "
                  f"({e.__class__.__name__}).")
        else:
            print(f"❌ Kunde inte initiera databasen: {e}")
        return False

def fetch_api_and_save(date_obj):
    if cost_settings()["country"] != "SE":
        print("⚠️ elprisetjustnu.se only supplies Swedish prices; select a Home Assistant price sensor.")
        return False
    date_str = date_obj.strftime("%Y/%m-%d")
    area = cost_settings()["area"] if cost_settings()["area"] in COUNTRIES["SE"]["areas"] else "SE3"
    url = f"https://www.elprisetjustnu.se/api/v1/prices/{date_str}_{area}.json"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            records = [
                (item['time_start'], item['time_end'], item['SEK_per_kWh'])
                for item in data
            ]
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.executemany(_INSERT_MISSING_PRICE_INTERVALS, records)
                conn.commit()
            print(f"📥 Laddade ner {len(records)} rader för {date_str}.")
            return True
    except requests.RequestException as e:
        # Avbrott, timeout eller trasigt svar är drift, inte ett programfel (samma som väder-API:t).
        print(f"⚠️ elprisetjustnu.se svarade inte ({type(e).__name__}) - försöker igen senare")
    except Exception as e:
        print(f"❌ Fel vid API-hämtning för {date_str}: {e}")
    return False


def fetch_nordpool_api_and_save(date_obj, include_vat=False):
    """Ett dygns day-ahead-priser från Nord Pools portal (#392). include_vat: lagra med moms, för att stämma med
    en HA-sensor som har moms när portalen används som reserv för den."""
    c = cost_settings()
    if not nordpool_api_supported(c):
        return False
    date_str = date_obj.strftime("%Y-%m-%d")
    area = NORDPOOL_API_AREA.get(c["area"], c["area"])
    market = "N2EX_DayAhead" if area == "UK" else "DayAhead"
    try:
        r = requests.get(NORDPOOL_API, params={"date": date_str, "market": market, "deliveryArea": area,
                                               "currency": c["currency"]}, timeout=15)
        if r.status_code == 204:                      # inte publicerat än (före ~13:00)
            return False
        r.raise_for_status()
        data = r.json() or {}
        factor = (_vat_factor() if include_vat else 1.0) / 1000.0     # /MWh -> /kWh
        records = []
        for e in data.get("multiAreaEntries") or []:
            v = (e.get("entryPerArea") or {}).get(area)
            if v is None or not e.get("deliveryStart") or not e.get("deliveryEnd"):
                continue
            records.append((e["deliveryStart"], e["deliveryEnd"], round(float(v) * factor, 5)))
        if not records:
            return False
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.executemany(_INSERT_MISSING_PRICE_INTERVALS, records)
            conn.commit()
        print(f"📥 Nord Pool: {len(records)} priser för {date_str}, elområde {c['area']} i {c['currency']}.")
        return True
    except requests.RequestException as e:
        print(f"⚠️ Nord Pool svarade inte ({type(e).__name__}) - försöker igen senare")
    except (ValueError, TypeError) as e:
        print(f"⚠️ Nord Pool gav ett oväntat svar ({type(e).__name__}) - försöker igen senare")
    return False


# ---- Prissensorer i Home Assistant, oavsett land (2026-11-03) ---------------------------------------------------------
# Integrationerna lägger ut dygnets priser i olika attribut och format. parse_price_attributes() känner igen:
#   Nord Pool (HACS)        raw_today/raw_tomorrow: [{start, end, value}]
#   Energi Data Service     raw_today/raw_tomorrow: [{hour, price}]                      (Danmark)
#   ENTSO-e                 prices / prices_today / prices_tomorrow: [{time, price}]      (hela Europa)
#   EPEX Spot               data: [{start_time, end_time, price_per_kwh | price_eur_per_mwh}]
#   Octopus Energy          rates: [{start, end, value_inc_vat}]   (event ..._current_day_rates + ..._next_day_rates)
#   Amber Electric          forecasts: [{start_time, end_time, per_kwh}]                   (Australien)
#   Tibber via REST-sensor  today/tomorrow: [{startsAt, total}]
#   tidsstämpel -> pris     {"2026-11-03T00:00:00+01:00": 1.23, ...}                     (t.ex. tjeckiska OTE)
# Enheten läses ur unit_of_measurement: /MWh delas med 1000, öre/cent/pence per kWh delas med 100.
PRICE_LIST_ATTRS = ("raw_today", "raw_tomorrow", "prices_today", "prices_tomorrow", "prices", "data", "rates",
                    "forecasts", "today", "tomorrow")
_START_KEYS = ("start", "start_time", "startsAt", "time", "hour", "from", "date")
_VALUE_KEYS = ("value", "price", "price_per_kwh", "per_kwh", "value_inc_vat", "total", "price_eur_per_mwh", "price_ct_per_kwh")


def _parse_ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=price_timezone())


def _unit_divisor(unit: str, key: str = "") -> float:
    u = f"{unit or ''} {key}".lower()
    if "mwh" in u:
        return 1000.0
    if any(x in u for x in ("öre", "ore/", "cent", "ct", "pence", "p/kwh", "c/kwh")):
        return 100.0
    return 1.0


def parse_price_attributes(attrs: dict, unit: str = "") -> list:
    """[(start, end, pris per kWh)] ur en prissensors attribut, sorterat och utan dubbletter. Tomt om inget känns igen."""
    points = {}
    top_level_starts = set()
    for name in PRICE_LIST_ATTRS:
        items = (attrs or {}).get(name)
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            sk = next((k for k in _START_KEYS if it.get(k) is not None), None)
            vk = next((k for k in _VALUE_KEYS if isinstance(it.get(k), (int, float)) and not isinstance(it[k], bool) and math.isfinite(it[k])), None)
            start = _parse_ts(it.get(sk)) if sk else None
            if start is None or vk is None:
                continue
            end = _parse_ts(it.get("end") or it.get("end_time"))
            points[start] = (end, float(it[vk]) / _unit_divisor(unit, vk))
    for k, v in (attrs or {}).items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            t = _parse_ts(k)
            if t is not None:
                points[t] = (None, float(v) / _unit_divisor(unit))
                top_level_starts.add(t)
    if not points:                                   # tidsstämpel -> pris (ett attribut med en dict)
        for v in (attrs or {}).values():
            if isinstance(v, dict) and v and all(isinstance(x, (int, float)) for x in v.values()):
                for k, x in v.items():
                    t = _parse_ts(k)
                    if t is not None:
                        points[t] = (None, float(x) / _unit_divisor(unit))
    starts = sorted(points)
    steps = [b - a for a, b in zip(starts, starts[1:]) if b > a]
    cadence = min(steps, default=timedelta(hours=1))
    cadence = min(cadence, timedelta(hours=1))
    out = []
    for i, t in enumerate(starts):
        end, price = points[t]
        if end is None:
            step = (starts[i + 1] - t) if i + 1 < len(starts) else (t - starts[i - 1] if i else timedelta(hours=1))
            # The Czech timestamp-keyed feed has a consistent cadence; do not
            # let its gaps fill with stale prices. Preserve existing inference
            # for other integrations, which may mix hourly and shorter slots.
            end = t + min(step, cadence if t in top_level_starts else timedelta(hours=1))
        out.append((t, end, price))
    return out


def recognize_price_entity(state: dict):
    """Namn på integrationen om en HA-entitet ser ut att vara en prissensor med dygnets priser, annars None."""
    a = state.get("attributes") or {}
    if not parse_price_attributes(a, a.get("unit_of_measurement", "")):
        return None
    e = state.get("entity_id", "")
    if "raw_today" in a and any("hour" in (x or {}) for x in a.get("raw_today") or []):
        return "Energi Data Service"
    if "raw_today" in a:
        return "Nord Pool"
    if "rates" in a or "octopus" in e:
        return "Octopus Energy"
    if "forecasts" in a:
        return "Amber Electric"
    if "data" in a:
        return "EPEX Spot"
    if "prices" in a or "prices_today" in a:
        return "ENTSO-e"
    if "spot_electricity" in e or "cz_energy" in e:
        return "OTE (CZ)"
    return "prissensor"


# ---- Automatiskt val av prissensor (2026-11-13) -------------------------------------------------------------------
# Utan vald prissensor, i länder som Nord Pools portal inte täcker (t.ex. Australien och Tjeckien), letar motorn
# själv upp prissensorn i HA. Landets egen källa går före, sedan den med flest priser.
AUTO_PRICE_PREFER = {"AU": ("Amber Electric",), "GB": ("Octopus Energy",), "CZ": ("OTE (CZ)",),
                     "DK": ("Energi Data Service",)}
# Om integrationens priser brukar ha moms (används bara när användaren inte själv har angett det)
AUTO_PRICE_VAT = {"Amber Electric": True, "Octopus Energy": True, "Nord Pool": True, "Energi Data Service": True,
                  "ENTSO-e": False, "EPEX Spot": False, "OTE (CZ)": False}
AUTO_PRICE_TTL = (3600, 600)          # sekunder: hittad / ingen hittad
_auto_price = {"key": None, "at": -1e9, "entity": None, "kind": None}


def explicit_price_entity():
    """Prissensorn som användaren valt (Inställningar/guiden) eller angett i miljön, annars None."""
    return _setting("price_ha_entity", "NORDPOOL_HA_ENTITY", None)


def auto_price_entity(c=None):
    """(entitet, integration) som väljs automatiskt, eller (None, None). Bara när ingen sensor är vald och landet
    varken är Sverige eller täcks av Nord Pools portal."""
    c = c or cost_settings()
    if explicit_price_entity() or c["country"] == "SE" or nordpool_api_supported(c) or "PRICE_SOURCE" in os.environ:
        return None, None
    now = time.monotonic()
    if _auto_price["key"] == c["country"] and now - _auto_price["at"] < AUTO_PRICE_TTL[0 if _auto_price["entity"] else 1]:
        return _auto_price["entity"], _auto_price["kind"]
    found = []
    try:
        import homeassistant
        r = requests.get(f"{homeassistant._BASE}/states", headers=homeassistant._HEADERS, timeout=15,
                         verify=homeassistant._VERIFY)
        r.raise_for_status()
        for st in r.json() or []:
            e = st.get("entity_id", "")
            if not (e.startswith("sensor.") or e.startswith("event.")) or e.endswith("_next_day_rates"):
                continue
            kind = recognize_price_entity(st)
            if kind:
                a = st.get("attributes") or {}
                found.append((e, kind, len(parse_price_attributes(a, a.get("unit_of_measurement", "")))))
    except (requests.RequestException, ValueError) as ex:
        print(f"⚠️ Kunde inte leta efter prissensorer i Home Assistant ({type(ex).__name__}) - försöker igen senare")
        _auto_price.update(key=c["country"], at=now, entity=None, kind=None)
        return None, None
    prefer = AUTO_PRICE_PREFER.get(c["country"], ())
    found.sort(key=lambda f: (f[1] not in prefer, -f[2], f[0]))
    entity, kind = (found[0][0], found[0][1]) if found else (None, None)
    if entity and entity != _auto_price["entity"]:
        print(f"🔎 Prissensor vald automatiskt: {entity}, {kind}.")
    _auto_price.update(key=c["country"], at=now, entity=entity, kind=kind)
    return entity, kind


def _price_entities():
    e = explicit_price_entity() or auto_price_entity()[0] or NORDPOOL_HA_ENTITY
    out = [e]
    if e.endswith("_current_day_rates"):              # Octopus: morgondagen ligger i en egen entitet
        out.append(e[: -len("_current_day_rates")] + "_next_day_rates")
    return out


def _amber_start(start, end):
    # Amber's inclusive start is often :00:01 after an exclusive :00:00 end.
    # Canonicalize only this one-second boundary on 5/30-minute Amber intervals.
    if (start.second == 1 and start.microsecond == 0 and start.minute % 5 == 0
            and end.second == 0 and end.microsecond == 0
            and (end - start + timedelta(seconds=1)).total_seconds() in (300, 1800)):
        return start - timedelta(seconds=1)
    return start


def _ha_state(entity):
    import homeassistant
    response = requests.get(f"{homeassistant._BASE}/states/{entity}", headers=homeassistant._HEADERS,
                            timeout=10, verify=homeassistant._VERIFY)
    if response.status_code != 200:
        print(f"⚠️ HA-prissensorn ({entity}) svarade {response.status_code}.")
        return None
    try:
        return response.json()
    except ValueError as e:
        # Ogiltig JSON (t.ex. HA reverse-proxy HTML) är driftstörning, inte programfel.
        print(f"⚠️ HA-prissensorn ({entity}) returnerade ogiltig JSON: {e}")
        return None


def _is_czech_price_unit(unit):
    """Accept only supported CZK energy units; never guess a conversion."""
    return str(unit or "").strip().casefold() in ("czk/kwh", "czk/mwh", "kč/kwh", "kč/mwh")


def fetch_ha_nordpool_and_save(date_obj, refresh_all=False):
    """Import HA prices. Fixed feeds insert once; refreshing feeds update uncompleted slots."""
    date_str = date_obj.strftime("%Y-%m-%d")
    try:
        points = {}
        legacy_starts = []
        dynamic = False
        now = datetime.now(timezone.utc)
        for entity in _price_entities():
            try:
                state = _ha_state(entity)
            except requests.RequestException as e:
                # Avbrott, timeout och avhugget svar. Får inte kasta bort en annan
                # sensors priser, och inte bli ❌ i Admin (#211, #284).
                print(f"⚠️ Kunde inte nå HA-prissensorn ({entity}) för {date_str}: {e}")
                continue
            if state is None:
                continue
            attrs = state.get("attributes") or {}
            unit = attrs.get("unit_of_measurement", "")
            if cost_settings()["country"] == "CZ" and not _is_czech_price_unit(unit):
                # Fel konfiguration i HA — varning, inte ❌ (telemetri skulle annars räkna det som programfel).
                print(f"⚠️ Czech price sensor ({entity}) must use CZK/kWh or CZK/MWh; currency conversion is not automatic.")
                continue
            amber = "forecasts" in attrs
            refreshing = price_final_mode() == "false" or (price_final_mode() == "auto" and amber)
            dynamic = dynamic or refreshing
            rows = parse_price_attributes(attrs, attrs.get("unit_of_measurement", ""))
            for start, end, value in rows:
                if amber:
                    canonical = _amber_start(start, end)
                    if canonical != start:
                        legacy_starts.append(start)
                    start = canonical
                if math.isfinite(value) and end > start:
                    points[start] = (end, value)
            # The forecast sensor's state is its first forecast, not the current actual price.
            # Read the companion price sensor, or an explicitly selected current-price entity.
            current_entity = _setting("price_current_entity", "PRICE_CURRENT_ENTITY", "")
            if not current_entity and amber and entity.endswith("_forecast"):
                current_entity = entity[:-len("_forecast")] + "_price"
            if refreshing and current_entity:
                try:
                    current = _ha_state(current_entity)
                    ca = (current or {}).get("attributes") or {}
                    if cost_settings()["country"] == "CZ" and not _is_czech_price_unit(ca.get("unit_of_measurement")):
                        continue
                    start, end = _parse_ts(ca.get("start_time")), _parse_ts(ca.get("end_time"))
                    value = float((current or {}).get("state")) / _unit_divisor(ca.get("unit_of_measurement", ""))
                    if start is not None and end is not None:
                        if amber:
                            start = _amber_start(start, end)
                        if start <= now < end and math.isfinite(value):
                            active = [key for key, (finish, _) in points.items() if key <= now < finish]
                            if active:
                                for key in active:
                                    points[key] = (points[key][0], value)
                            else:
                                points[start] = (end, value)
                except (TypeError, ValueError, requests.RequestException):
                    # Unavailable actuals leave the latest forecast usable.
                    pass
        wanted = [(start.isoformat(), end.isoformat(), value) for start, (end, value) in sorted(points.items())
                  if ((refresh_all and start.astimezone(price_timezone()).date() >= date_obj.date()) or
                      (not refresh_all and start.astimezone(price_timezone()).date() == date_obj.date()))
                  and (not dynamic or end > now)]

        if not wanted:
            print(f"⚠️ HA-prissensorn har inga priser för {date_str} (ännu).")
            return False
        with get_db() as conn:
            with conn.cursor() as cur:
                if dynamic:
                    if legacy_starts:
                        # Replace active :00:01 keys imported by older versions, without
                        # leaving overlapping stale forecasts or changing completed history.
                        cur.execute("DELETE FROM elpriser WHERE time_start = ANY(%s) AND time_end > %s",
                                    (legacy_starts, now))
                    cur.executemany("""
                        INSERT INTO elpriser (time_start, time_end, sek_per_kwh)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (time_start) DO UPDATE SET
                            time_end = EXCLUDED.time_end, sek_per_kwh = EXCLUDED.sek_per_kwh
                        WHERE (elpriser.time_end IS NULL OR elpriser.time_end > %s) AND EXCLUDED.time_end > %s
                    """, [(*row, now, now) for row in wanted])
                else:
                    cur.executemany(_INSERT_MISSING_PRICE_INTERVALS, wanted)
            conn.commit()
        _ha_refresh_state[_ha_source_key()] = (time.monotonic(), dynamic)
        print(f"📥 Laddade ner {len(wanted)} rader för {date_str} från Home Assistant ({', '.join(_price_entities())}).")
        return True
    except Exception as e:
        print(f"❌ Fel vid hämtning från HA-prissensorn för {date_str}: {e}")
    return False


def _fetch_and_save(date_obj):
    """Hämtar och sparar ett dygns priser enligt konfigurerad PRICE_SOURCE, med automatisk
    fallback till elprisetjustnu.se samma cykel om den primära källan misslyckas - pris-
    optimeringen får aldrig stå helt utan källa bara för att HA-integrationen är otillgänglig."""
    if price_source() == "nordpool_api":
        return fetch_nordpool_api_and_save(date_obj)
    if price_source() == "ha_nordpool":
        if fetch_ha_nordpool_and_save(date_obj):
            return True
        if cost_settings()["country"] != "SE":          # elprisetjustnu.se har bara svenska priser - fel land vore värre
            if nordpool_api_supported():                # #392: Nord Pools portal som reserv, med samma moms som sensorn
                print("⚠️ HA-prissensorn misslyckades - hämtar från Nord Pool i stället.")
                return fetch_nordpool_api_and_save(date_obj, include_vat=prices_include_vat())
            print("⚠️ HA-prissensorn misslyckades - försöker igen nästa cykel.")
            return False
        print("⚠️ HA nordpool-källan misslyckades, faller tillbaka till elprisetjustnu.se.")
        return fetch_api_and_save(date_obj)
    return fetch_api_and_save(date_obj)


def ensure_prices_exist():
    now = datetime.now(price_timezone())
    today    = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    day_after = tomorrow + timedelta(days=1)

    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                # Byte av land/elområde/källa: dagens och morgondagens priser hämtas om (annars ligger det gamla
                # områdets redan kompletta priser kvar).
                c = cost_settings()
                key = f"{price_source()}:{c['country']}:{c['area']}"
                if price_source() == "ha_nordpool":
                    key += ":" + repr((tuple(_price_entities()), c["timezone"], prices_include_vat()))
                try:
                    import ew_settings
                    if ew_settings.get("price_fetched_for") not in (None, key):
                        cur.execute("DELETE FROM elpriser WHERE time_end > %s", (now,))
                        conn.commit()
                        print(f"🔁 Elområde/källa ändrad ({ew_settings.get('price_fetched_for')} -> {key}) - hämtar om priserna.")
                    if ew_settings.get("price_fetched_for") != key:
                        ew_settings.update(price_fetched_for=key)
                except Exception as e:
                    print(f"⚠️ Kunde inte kontrollera elområdet: {e}")
                if price_source() == "ha_nordpool":
                    cached = _ha_refresh_state.get(_ha_source_key())
                    if cached is None or (cached[1] and time.monotonic() - cached[0] >= HA_REFRESH_SECONDS):
                        # Probe once after startup, even if rows exist, to detect dynamic feeds.
                        # Dynamic feeds refresh all available future days without a 13:30 gate.
                        if fetch_ha_nordpool_and_save(today, refresh_all=True):
                            return
                    elif cached[1]:
                        return
                cur.execute("SELECT COUNT(*) FROM elpriser WHERE time_start >= %s AND time_start < %s AND time_end IS NOT NULL", (today, tomorrow))
                if cur.fetchone()[0] == 0:
                    print("⚠️ Saknar priser för idag. Hämtar från API...")
                    # FIX: Agera på fetch-status så tyst degradering (tom prislista -> dyra
                    # default-lägen) syns i loggen istället för att ignoreras.
                    if not _fetch_and_save(today):
                        # Varning (inte ❌): saknade priser är driftläge tills källan svarar.
                        # ❌ utan aktiv exception blev Admin-gruppen ensure_prices_exist: Error (#210).
                        print("⚠️ KRITISKT: Kunde inte hämta dagens priser – pris-optimering "
                              "(peak shaving/EV/värme/spa) faller tillbaka till default tills priser finns.")

                if (now.hour == 13 and now.minute >= 30) or now.hour >= 14:
                    cur.execute("SELECT COUNT(*) FROM elpriser WHERE time_start >= %s AND time_start < %s AND time_end IS NOT NULL", (tomorrow, day_after))
                    if cur.fetchone()[0] == 0:
                        print("📅 Hämtar morgondagens priser...")
                        # FIX: Logga om morgondagens priser inte kunde hämtas (kan ännu inte
                        # vara publicerade) så det inte tystas helt.
                        if not _fetch_and_save(tomorrow):
                            print("⚠️ Morgondagens priser kunde inte hämtas ännu – försöker igen nästa cykel.")
    except Exception as e:
        print(f"❌ Databasfel vid kontroll av priser: {e}")


def get_price_at(dt):
    """Returnerar elpriset för en given tidpunkt."""
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT sek_per_kwh FROM elpriser
                    WHERE time_start <= %s AND time_end > %s
                """, (dt, dt))
                row = cur.fetchone()
                return float(row[0]) if row else None
    except Exception as e:
        print(f"❌ Fel vid hämtning av pris för tidpunkt: {e}")
    return None

def _recent_actual_price_avg():
    """Senaste 7 dygnens faktiska snittpris (kr/kWh), för nivåjustering av prisprognosen."""
    try:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("SELECT AVG(sek_per_kwh) FROM elpriser WHERE time_start >= NOW() - INTERVAL '7 days' AND sek_per_kwh IS NOT NULL")
            r = cur.fetchone()
            return float(r[0]) if r and r[0] is not None else None
    except Exception:
        return None

def forecast_price_at(dt):
    """Prisprognos BORTOM Nordpools publicerade horisont.

    Returnerar (pris, är_prognos): publicerat pris om det finns (är_prognos=False), annars en
    MODELLERAD uppskattning (inlärd dygnsform × aktuell prisnivå, är_prognos=True), eller
    (None, True) om varken pris eller modell finns. Modellen fångar dygns-/säsongsmönstret –
    inte exakta toppar – och ska därför användas för PLANERING/visning, inte som facit."""
    published = get_price_at(dt)
    if published is not None:
        return published, False
    try:
        import learning
        shape = learning.get_price_shape_profile()
    except Exception:
        shape = None
    if not shape:
        return None, True
    s = shape.get((dt.month, dt.hour))
    if s is None:
        # Fallback: saknas månadens cell (t.ex. ingen historik för nästa månad ännu) → använd
        # timmens snitt över alla månader (dygnsformen är lik; nivåfaktorn korrigerar nivån).
        hour_cells = [v for (m, h), v in shape.items() if h == dt.hour]
        s = (sum(hour_cells) / len(hour_cells)) if hour_cells else None
    if s is None:
        return None, True
    # Nivåjustering: skala formen så dess snitt för innevarande månad matchar senaste 7 dygns faktiska snitt.
    month_cells = [v for (m, h), v in shape.items() if m == dt.month] or list(shape.values())
    shape_month_avg = (sum(month_cells) / len(month_cells)) if month_cells else None
    actual = _recent_actual_price_avg()
    factor = 1.0
    if shape_month_avg and shape_month_avg > 0 and actual is not None:
        factor = max(0.3, min(3.0, actual / shape_month_avg))
    return round(s * factor, 4), True

# FIX: Tog bort get_upcoming_prices() – död kod (verifierat med grep: inga referenser i
# smartbox/ eller smartdashboard/ utanför denna fil).


def calculate_day_strategy(all_prices, cheap_hours_count, symbol="kr", scale=None):
    """
    Räknar ut dagens regleringsstrategi baserat på prisbilden.

    Logik:
    - Billig dag (snitt < 0.50 kr, spread < 0.30 kr): kör komfort, ingen optimering
    - Annars: skala hysteres efter dagens spread så värmepumpen slipper fladdra
      vid små prisrörelser men reagerar på stora.

    Returns dict med:
      mode        : "comfort" | "optimize"
      hysteresis  : float (kr/kWh) – dead zone runt dynamic_limit
      dynamic_limit: float (kr/kWh)
      comfort_temp: int (pumpvärde, t.ex. 210 = 21.0°C) vid comfort-mode
      description : läsbar förklaring
    """
    if not all_prices:
        return {
            "mode": "optimize",
            "hysteresis": 0.10,
            "dynamic_limit": None,
            "comfort_temp": 210,
            "description": "Ingen prisdata – fallback hysteres 10 öre"
        }

    min_p  = min(all_prices)
    max_p  = max(all_prices)
    spread = max_p - min_p
    avg_p  = sum(all_prices) / len(all_prices)

    cheap_quarters = cheap_hours_count * 4
    dynamic_limit = sorted(all_prices)[cheap_quarters - 1] if len(all_prices) >= cheap_quarters else None

    # Billig dag – kör bara ett fast komfortvärde, spara compressorn. Gränserna är kalibrerade
    # mot momsexklusiva spotpriser - skala med VAT_FACTOR om elpriser nu är momsinklusive
    # (PRICE_SOURCE=ha_nordpool), annars klassas dagar fel när prisnivån byter bas.
    # scale: valutan (price_scale), så att en dag i euro inte alltid räknas som billig (granskningen 2026-12-08).
    if scale is None:
        try:
            scale = price_scale()
        except Exception:
            scale = 1.0
    vat_scale = (VAT_FACTOR if prices_include_vat() else 1.0) * scale
    if avg_p < 0.50 * vat_scale and spread < 0.30 * vat_scale:
        return {
            "mode": "comfort",
            "hysteresis": 0.0,
            "dynamic_limit": dynamic_limit,
            "comfort_temp": 210,
            "description": f"Billig dag (snitt {avg_p:.2f} {symbol}, spread {spread:.2f} {symbol}) – kör 21°C komfort"
        }

    # Skala hysteres: 15 % av spreaden, clampat 5–20 öre (i andra valutor motsvarande, via scale)
    hysteresis = round(min(max(spread * 0.15, 0.05 * scale), 0.20 * scale), 4 if scale < 1.0 else 3)

    return {
        "mode": "optimize",
        "hysteresis": hysteresis,
        "dynamic_limit": dynamic_limit,
        "comfort_temp": 210,
        "description": f"Optimerar (snitt {avg_p:.2f} {symbol}, spread {spread:.2f} {symbol} → hysteres {hysteresis:.2f} {symbol})"
    }

def quarter_price_profile(rows, start, end):
    """Time-weighted prices per elapsed quarter; fill missing coverage in memory only."""
    if not rows:
        return []
    intervals = [(s.astimezone(timezone.utc), e.astimezone(timezone.utc), float(v))
                 for s, e, v in rows if e is not None and e > s and v is not None]
    if not intervals:
        return []
    cursor, finish = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    result = []
    previous = intervals[0][2]
    while cursor < finish:
        stop = min(cursor + timedelta(minutes=15), finish)
        weighted = seconds = 0.0
        for left, right, value in intervals:
            overlap = max(0.0, (min(stop, right) - max(cursor, left)).total_seconds())
            weighted += overlap * value
            seconds += overlap
        if seconds:
            previous = weighted / seconds
        result.append(previous)
        cursor = stop
    return result


_tomorrow_cache = {"q": None, "v": None}


def tomorrow_prices_tou(now=None):
    """Morgondagens kvartspriser i spotprisets bas med tidstariffen (planning_buy_price), samma form som dagens
    strategy["prices_tou"], eller None innan de är publicerade (~13). Gissar aldrig: ett dygn som inte täcks helt ger None.
    Används av varmvatten-ML för att se över midnatt (granskningen 2026-12-08)."""
    now = now or datetime.now(price_timezone())
    q = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    if _tomorrow_cache["q"] == q:
        return _tomorrow_cache["v"]
    v = _tomorrow_prices_tou(now)
    _tomorrow_cache.update(q=q, v=v)
    return v


def _tomorrow_prices_tou(now):
    start = now.astimezone(price_timezone()).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    end = (start + timedelta(days=1, hours=2)).replace(hour=0)       # nästa midnatt, även över sommartid/normaltid
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT time_start, time_end, sek_per_kwh FROM elpriser "
                            "WHERE time_end > %s AND time_start < %s ORDER BY time_start ASC", (start, end))
                rows = cur.fetchall()
    except Exception as e:
        print(f"Morgondagens priser kunde inte läsas: {e}")
        return None
    rows = [r for r in rows if r[1] is not None and r[2] is not None]
    if not rows or min(r[0] for r in rows) > start or max(r[1] for r in rows) < end:
        return None
    prices = quarter_price_profile(rows, start, end)
    c = cost_settings()
    t0 = start.astimezone(timezone.utc)
    return [round(planning_buy_price(p, t0 + timedelta(minutes=15 * i), c), 5) for i, p in enumerate(prices)]


def get_price_info(cheap_hours_count=8):
    """Huvudfunktion: returnerar (current_price, dynamic_limit, strategy, all_prices)."""
    init_db()
    ensure_prices_exist()

    now = datetime.now(price_timezone())
    today_start    = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)
    cheap_quarters_count = cheap_hours_count * 4

    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                # Aktuellt pris
                cur.execute("""
                    SELECT sek_per_kwh FROM elpriser
                    WHERE time_start <= %s AND time_end > %s
                """, (now, now))
                row = cur.fetchone()
                current_price = float(row[0]) if row else None

                # FIX: Hämta alla kvarterspriser idag i TIDSORDNING (inte prisordning).
                # Konsumenter (gpm.py prediktiv överladdning, notifier morgontips) indexerar
                # all_prices per kvart (t.ex. all_prices[hour*4 + minute//15]), så listan MÅSTE
                # vara tidssorterad. Prisrankning (cheap hours / dynamic_limit) görs separat via
                # sorted(...) i calculate_day_strategy och är därför opåverkad.
                cur.execute("""
                    SELECT time_start, time_end, sek_per_kwh FROM elpriser
                    WHERE time_end > %s AND time_start < %s
                    ORDER BY time_start ASC
                """, (today_start, tomorrow_start))
                day_rows = cur.fetchall()
                raw_prices = [float(r[2]) for r in day_rows]

                # FALLBACK (#2): saknas dagens priser helt → använd GÅRDAGENS prisprofil som
                # approximation (in-memory, skrivs EJ till DB så riktiga priser kan ta över direkt).
                # Mycket bättre än platt default-hysteres när elprisetjustnu.se tillfälligt är nere.
                price_fallback = False
                if not raw_prices:
                    cur.execute("""
                        SELECT sek_per_kwh FROM elpriser
                        WHERE time_start >= %s AND time_start < %s AND time_end IS NOT NULL
                        ORDER BY time_start ASC
                    """, (today_start - timedelta(days=1), today_start))
                    y_prices = [float(r[0]) for r in cur.fetchall()]
                    if y_prices:
                        raw_prices = y_prices
                        price_fallback = True
                        print("⚠️ Dagens priser saknas – använder GÅRDAGENS prisprofil som fallback.")

                # Planner consumers index by quarter; 5-minute forecasts must not be
                # mistaken for 288 quarters. Retain interval-weighted values and DST day length.
                all_prices = quarter_price_profile(day_rows, today_start, tomorrow_start) if day_rows else []
                if not all_prices and raw_prices:
                    all_prices = [p for p in raw_prices for _ in range(4)] if len(raw_prices) <= 24 else raw_prices

                # Härled aktuellt pris ur fallback-profilen om realtidspriset saknas
                if current_price is None and price_fallback and all_prices:
                    idx = now.hour * 4 + now.minute // 15
                    current_price = all_prices[idx] if idx < len(all_prices) else all_prices[-1]

        # Tidstariffen (#179): värmepumpens billiga kvartar rangordnas på spot + tariff, inte bara spot. Kvart i
        # räknas i UTC från midnatt så att sommartidsdygnen (92/100 kvartar) hamnar rätt. Utan tariff: samma lista.
        c = cost_settings()
        prices_tou = all_prices
        if (c.get("tou_extra") or c.get("hdo_entity") or c["buy_mode"] == "fixed") and all_prices:
            t0 = today_start.astimezone(timezone.utc)
            prices_tou = [planning_buy_price(p, t0 + timedelta(minutes=15 * i), c) for i, p in enumerate(all_prices)]
        strategy = calculate_day_strategy(prices_tou, cheap_hours_count, symbol=c.get("symbol", "kr"), scale=price_scale(c))
        strategy["prices_tou"] = prices_tou
        strategy["price_fallback"] = price_fallback  # main.py notiserar (deduppat) vid fallback
        dynamic_limit = strategy.get("dynamic_limit")
        return current_price, dynamic_limit, strategy, all_prices

    except Exception as e:
        if _is_db_timeout(e):
            # Databasen hann inte svara i tid (låskö/statement_timeout): drift, fallback-strategin gäller
            # det här varvet och nästa varv läser igen. PoolTimeout/DB nere loggas fortfarande som ❌ och
            # grupperas som DatabaseUnavailable av telemetrin (#457).
            print(f"⚠️ Prisläsningen avbröts, databasen upptagen ({e.__class__.__name__}) - använder fallback det här varvet.")
        else:
            print(f"❌ Fel vid läsning från databas: {e}")
        return None, None, {"mode": "optimize", "hysteresis": 0.10, "comfort_temp": 210, "description": "DB-fel"}, []
