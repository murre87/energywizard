"""Month-to-date estimate under the Swedish government proposal KN2026/02195.

The same flat rate is what a saved kWh is worth less when heat or the spa gives up
comfort, and what self-used solar is worth less: the support is paid on bought kWh
only, up to the cap (#606). It is not a change to which hours the schedule calls cheap."""
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import math
from time import monotonic
from zoneinfo import ZoneInfo

import requests
from sqlalchemy import text

STOCKHOLM = ZoneInfo("Europe/Stockholm")
THRESHOLD = 1.50
COVERED_SHARE = 0.90
IMPORT_CAP_KWH = 5000
AREAS = ("SE1", "SE2", "SE3", "SE4")

# Ägarändringsbar regel (del av larsfrisk beea86ec, från larsfrisk/energywizard lokal,
# AGPL-3.0): förlängs stödet ska tröskel/tak/månader gå att ändra utan ny release.
# Nuvarande förslag är default. Ogiltiga värden avvisas ärligt - aldrig tyst fallback
# till default som om regeln gällde. Elstöd är uppskattat stöd, aldrig "stödtjänster".
DEFAULT_RULE = {"threshold_kr": THRESHOLD, "cap_kwh": IMPORT_CAP_KWH,
                "months": ["2026-10", "2026-11", "2026-12"],
                "se4_only_months": ["2026-10"]}
SETTING_KEY = "electricity_support_rule"


def validate_rule(raw):
    """Ren validering: returnerar en städad regel eller höjer ValueError med skälet."""
    if not isinstance(raw, dict):
        raise ValueError("Elstödsregeln ska vara ett objekt med tröskel, tak och månader.")
    unknown = set(raw) - {"threshold_kr", "cap_kwh", "months", "se4_only_months"}
    if unknown:
        raise ValueError(f"Okända fält i elstödsregeln: {', '.join(sorted(map(str, unknown)))}.")
    def _num(key, lo, hi):
        v = raw.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise ValueError(f"{key} ska vara ett tal.")
        v = float(v)
        if not lo <= v <= hi:
            raise ValueError(f"{key} ska vara mellan {lo:g} och {hi:g}.")
        return v
    def _months(key, required):
        v = raw.get(key)
        if (v is None or v == []) and not required:
            return []
        if not isinstance(v, list) or not 1 <= len(v) <= 24:
            raise ValueError(f"{key} ska vara en lista med 1-24 månader (ÅÅÅÅ-MM).")
        out = []
        for m in v:
            if not isinstance(m, str) or len(m) != 7 or m[4] != "-":
                raise ValueError(f"Månaden {m!r} ska skrivas ÅÅÅÅ-MM.")
            try:
                y, mo = int(m[:4]), int(m[5:7])
                date(y, mo, 1)
            except ValueError:
                raise ValueError(f"Månaden {m!r} finns inte.") from None
            if not 2020 <= y <= 2100:
                raise ValueError(f"Månaden {m!r} ligger utanför 2020-2100.")
            out.append(m)
        return sorted(set(out))
    months = _months("months", True)
    se4 = _months("se4_only_months", False)
    if not set(se4) <= set(months):
        raise ValueError("se4_only_months måste finnas bland months.")
    cap = _num("cap_kwh", 1, 100000)
    return {"threshold_kr": _num("threshold_kr", 0, 10),
            "cap_kwh": int(cap) if cap == int(cap) else cap,
            "months": months, "se4_only_months": se4}


def active_rule():
    """Regeln som gäller nu. Saknad inställning = förslaget (default). En sparad men
    ogiltig regel höjer ValueError: den som räknar ska visa okänt, inte räkna på default.
    Uppslaget är billigt: ew_settings cachar filen på mtime."""
    import ew_settings
    raw = ew_settings.get(SETTING_KEY)
    if raw is None:
        return {**DEFAULT_RULE, "months": list(DEFAULT_RULE["months"]),
                "se4_only_months": list(DEFAULT_RULE["se4_only_months"])}
    return validate_rule(raw)


def rule_or_error():
    """(regel, feltext) för UI: feltext tom när regeln är giltig, annars skälet och
    defaultregeln bara som visningsvärde (den räknas inte på)."""
    try:
        return active_rule(), ""
    except Exception as e:
        return {**DEFAULT_RULE, "months": list(DEFAULT_RULE["months"]),
                "se4_only_months": list(DEFAULT_RULE["se4_only_months"])}, str(e)


def _rule(rule):
    return validate_rule(rule) if rule is not None else active_rule()


def eligible_area(settings, now, rule=None):
    month = now.astimezone(STOCKHOLM).strftime("%Y-%m")
    area = settings["area"]
    if settings["country"] != "SE" or area not in AREAS:
        return None
    r = _rule(rule)
    if month not in r["months"]:
        return None
    if month in r["se4_only_months"] and area != "SE4":
        return None
    return area


def month_to_date(now):
    month = now.astimezone(STOCKHOLM).date().replace(day=1)
    end = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return _midnight(month), end


def _midnight(day):
    return datetime.combine(day, time.min, STOCKHOLM).astimezone(timezone.utc)


@lru_cache(maxsize=368)
def _daily_spot(area, day):
    url = f"https://www.elprisetjustnu.se/api/v1/prices/{day:%Y/%m-%d}_{area}.json"
    response = requests.get(url, timeout=3, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError("Spot prices unavailable")
    intervals = sorted(
        (datetime.fromisoformat(row["time_start"]), datetime.fromisoformat(row["time_end"]), float(row["SEK_per_kWh"]))
        for row in response.json()
    )
    cursor = _midnight(day)
    day_end = _midnight(day + timedelta(days=1))
    for start, end, rate in intervals:
        if start != cursor or not start < end <= day_end or not math.isfinite(rate):
            raise ValueError("Incomplete spot price series")
        cursor = end
    if cursor != day_end:
        raise ValueError("Incomplete spot price series")
    return intervals


def spot_average(area, start, end):
    """Elapsed-time average from a complete, explicitly area-specific VAT-free series."""
    if area not in AREAS or end <= start:
        return None
    day = start.astimezone(STOCKHOLM).date()
    total = 0.0
    deadline = monotonic() + 12
    try:
        while _midnight(day) < end:
            if monotonic() >= deadline:
                return None
            for a, b, price in _daily_spot(area, day):
                seconds = (min(b, end) - max(a, start)).total_seconds()
                if seconds > 0:
                    total += price * seconds
            day += timedelta(days=1)
    except (requests.RequestException, KeyError, TypeError, ValueError, OverflowError):
        return None
    avg = total / (end - start).total_seconds()
    return avg if math.isfinite(avg) else None


def grid_import(conn, start, end):
    """Measured import only, using the same minute-based power integration as Ekonomi.

    Time-weighted (row_weight): rows older than the downsampling horizon
    survive only every 15th minute, and each such row stands for its
    quarter - otherwise an old month's import (and its support estimate)
    shrinks to ~1/15. Coverage is covered minutes, not row count.
    Duplicate rows inside one minute still count once (minute average).
    """
    import row_weight
    kwh, covered = conn.execute(text(f"""
        SELECT sum(watts * ew_w_min) / 60000.0, sum(ew_w_min) FROM (
            SELECT timestamp, net_power AS watts, {row_weight.weight_sql()}
            FROM (
                SELECT date_trunc('minute', timestamp) AS timestamp,
                       avg(GREATEST(net_power, 0)) AS net_power
                FROM sensor_log
                -- +15 min: sista radens vikt mäts mot raden efter fönstret
                WHERE timestamp >= :start AND timestamp < :end + interval '15 minutes'
                  AND net_power > CAST('-Infinity' AS numeric)
                  AND net_power < CAST('Infinity' AS numeric)
                  AND abs(net_power) <= 60000
                GROUP BY date_trunc('minute', timestamp)
            ) AS minute_rows
        ) AS minute_import
        WHERE timestamp < :end
    """), {"start": start, "end": end}).one()
    expected = (end - start).total_seconds() / 60
    if not covered:
        return None, 0
    return float(kwh or 0), min(1.0, float(covered) / expected) if expected else 0


def rate_kr_per_kwh(avg, rule=None):
    """Kronor per köpt kWh, utan taket. None när snittet saknas."""
    if avg is None:
        return None
    try:
        avg = float(avg)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(avg):
        return None
    return max(0.0, avg - _rule(rule)["threshold_kr"]) * COVERED_SHARE


def marginal_rate(settings, moment, avg, imported_kwh, rule=None):
    """Avdrag på köppriset. 0 när månaden inte kan ge stöd, snittet saknas eller taket redan är nått.
    Säljpriset rörs inte: det som säljs betalas fortfarande till spot."""
    r = _rule(rule)
    if eligible_area(settings, moment, r) is None:
        return 0.0
    rate = rate_kr_per_kwh(avg, r)
    if not rate:
        return 0.0
    if imported_kwh is not None:
        try:
            imported_kwh = float(imported_kwh)
        except (TypeError, ValueError):
            imported_kwh = None
        else:
            if not math.isfinite(imported_kwh):
                imported_kwh = None
    if imported_kwh is not None and imported_kwh >= r["cap_kwh"]:
        return 0.0
    return rate


def average_from_starts(rows, start, end):
    """Tidsvägt snitt när (time_start, pris) täcker [start, end) i steg om 15 eller 60 minuter.
    Ett hål, ett annat steg eller ett orimligt pris ger None. Då räknas månaden inte som noll."""
    if end <= start:
        return None
    if getattr(start, "tzinfo", None) is None or getattr(end, "tzinfo", None) is None:
        return None
    parsed = []
    for row in rows:
        ts, price = row[0], row[1]
        if ts is None or price is None or getattr(ts, "tzinfo", None) is None:
            return None
        try:
            price = float(price)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(price):
            return None
        parsed.append((ts, price))
    if not parsed:
        return None
    parsed.sort(key=lambda item: item[0])
    if len({ts for ts, _ in parsed}) != len(parsed) or parsed[0][0] != start:
        return None
    if len(parsed) == 1:
        # Ett ensamt pris täcker bara pågående kvart. En timme går inte att skilja från ett hål.
        if (end - parsed[0][0]).total_seconds() <= 900:
            return parsed[0][1]
        return None
    steps = [round((parsed[i + 1][0] - parsed[i][0]).total_seconds()) for i in range(len(parsed) - 1)]
    if any(step not in (900, 3600) for step in steps) or any(step != steps[0] for step in steps):
        return None
    step, cursor, total = steps[0], start, 0.0
    for ts, price in parsed:
        if ts != cursor:
            return None
        interval_end = ts + timedelta(seconds=step)
        piece_end = min(interval_end, end)
        seconds = (piece_end - ts).total_seconds()
        if seconds <= 0:
            return None
        total += price * seconds
        cursor = interval_end
        if cursor >= end:
            break
    if cursor < end:
        return None
    return total / (end - start).total_seconds()


def discount_kr_per_kwh(conn, now):
    """Elstöd per köpt kWh för batteriets plan. Först den kompletta serien i elpriser,
    annars samma månadssnitt som ekonomisidan. Saknas båda blir avdraget 0, inte en gissning.
    Köpt el över taket ger också 0."""
    import nordpool
    settings = nordpool.cost_settings()
    rule = active_rule()
    if eligible_area(settings, now, rule) is None:
        return 0.0
    start, end = month_to_date(now)
    def _rollback():
        rollback = getattr(conn, "rollback", None)
        if rollback is not None:
            rollback()

    avg = None
    try:
        rows = conn.execute(text(
            "SELECT time_start, sek_per_kwh FROM elpriser "
            "WHERE time_start >= :a AND time_start < :b ORDER BY time_start"
        ), {"a": start, "b": end}).fetchall()
        avg = average_from_starts(rows, start, end)
    except Exception:
        _rollback()
    if avg is None:
        avg = spot_average(settings["area"], start, end)
    if not rate_kr_per_kwh(avg, rule):
        return 0.0
    imported = None
    try:
        imported, _coverage = grid_import(conn, start, end)
    except Exception:
        _rollback()
        imported = None
    return marginal_rate(settings, now, avg, imported, rule)


def estimate_kr(avg, imported_kwh, rule=None):
    if avg is None or imported_kwh is None:
        return None
    r = _rule(rule)
    return round(max(0, avg - r["threshold_kr"]) * COVERED_SHARE * min(imported_kwh, r["cap_kwh"]), 2)


def rate_from_average(avg, rule=None):
    """kr/kWh the support pays on bought electricity. None when the average is unknown.
    Zero when the month is at or under the threshold."""
    if avg is None:
        return None
    try:
        avg = float(avg)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(avg):
        return None
    return max(0.0, avg - _rule(rule)["threshold_kr"]) * COVERED_SHARE


def comfort_setpoint(comfort_c, saving_c, price, rate):
    """Setpoint once this hour has already been chosen.

    ``comfort_c`` is the temperature when comfort wins. ``saving_c`` is how far it
    may fall to save electricity. The caller picked the hour from the raw hourly
    prices; this only changes how far comfort yields. The support pays ``rate``
    kr on every bought kWh, so a saved kWh is worth that much less and the drop
    shrinks by ``rate / price``. No usable rate, or a missing price, leaves
    ``saving_c``.
    """
    try:
        comfort, saving = float(comfort_c), float(saving_c)
    except (TypeError, ValueError):
        return saving_c
    if not (math.isfinite(comfort) and math.isfinite(saving)):
        return saving_c
    drop = comfort - saving
    if drop <= 0 or rate is None or price is None:
        return saving
    try:
        price_f, rate_f = float(price), float(rate)
    except (TypeError, ValueError):
        return saving
    if not (math.isfinite(price_f) and math.isfinite(rate_f)) or rate_f <= 0 or price_f <= 0:
        return saving
    kept = max(0.0, price_f - rate_f) / price_f
    return round(comfort - drop * kept, 1)


_rate_cache = {}


def cached_rate(settings, now, ttl_s=1800, average=None):
    """kr/kWh for the month ``now`` falls in, or None when the support cannot apply
    or the spot series is missing. A known rate is reused for ``ttl_s`` seconds.
    A miss is reused for ten minutes so the control loop does not wait on the
    network every minute."""
    rule = active_rule()
    area = eligible_area(settings, now, rule)
    if area is None:
        return None
    month = now.astimezone(STOCKHOLM).date().replace(day=1)
    key = (area, month, rule["threshold_kr"], rule["cap_kwh"], tuple(rule["months"]))
    hit = _rate_cache.get(key)
    now_m = monotonic()
    if hit and now_m - hit[0] < hit[2]:
        return hit[1]
    start, end = month_to_date(now)
    try:
        avg = (average or spot_average)(area, start, end)
    except Exception:
        avg = None
    rate = rate_from_average(avg, rule)
    _rate_cache[key] = (now_m, rate, ttl_s if rate is not None else min(600.0, float(ttl_s)))
    return rate


def month_eligible(settings, month, rule=None):
    """True for a YYYY-MM where the support can apply in this installation's area."""
    area = settings.get("area")
    if settings.get("country") != "SE" or area not in AREAS or len(month) != 7:
        return False
    r = _rule(rule)
    if month not in r["months"]:
        return False
    return area == "SE4" if month in r["se4_only_months"] else True


def month_window(month, now):
    """UTC start and end of a calendar month in Sweden. The current month stops at ``now``, to the minute."""
    y, m = int(month[:4]), int(month[5:7])
    start = _midnight(date(y, m, 1))
    end = _midnight(date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1))
    if now is not None and now.astimezone(STOCKHOLM).date().replace(day=1) == date(y, m, 1):
        end = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return start, end


def foregone_support_kr(own_kwh, bought_kwh, rate_kr, rule=None):
    """Kronor som egenanvänd el är värd mindre. Stödet betalas bara för köpt el under taket,
    så egenanvänd el som ryms där under ger inget stöd. Negativt eller noll. None när priset
    eller den köpta volymen saknas."""
    if rate_kr is None or own_kwh is None or bought_kwh is None:
        return None
    try:
        own, bought, rate = float(own_kwh), float(bought_kwh), float(rate_kr)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (own, bought, rate)):
        return None
    displaced = min(max(0.0, own), max(0.0, _rule(rule)["cap_kwh"] - max(0.0, bought)))
    return round(-displaced * max(0.0, rate), 2)


def _days_in(start, end):
    day = start.astimezone(STOCKHOLM).date()
    days = []
    while _midnight(day) < end:
        days.append(day)
        day += timedelta(days=1)
    return days


def _load_days(area, days, budget_s):
    """Hämtar dygnens spotserie parallellt och väntar högst ``budget_s``. Ett dygn som inte
    hinner fram saknas i svaret; anropet väntar inte ut det."""
    found = {}
    if not days:
        return found
    pool = ThreadPoolExecutor(max_workers=min(12, len(days)))

    def fetch(day):
        return day, _daily_spot(area, day)

    try:
        pending = {pool.submit(fetch, day) for day in days}
        done, _pending = wait(pending, timeout=budget_s)
        for fut in done:
            if fut.cancelled() or fut.exception() is not None:
                continue
            day, intervals = fut.result()
            found[day] = intervals
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return found


def _average_from(loaded, start, end):
    total, day = 0.0, start.astimezone(STOCKHOLM).date()
    while _midnight(day) < end:
        intervals = loaded.get(day)
        if not intervals:
            return None
        for begin, stop, price in intervals:
            seconds = (min(stop, end) - max(begin, start)).total_seconds()
            if seconds > 0:
                total += price * seconds
        day += timedelta(days=1)
    seconds = (end - start).total_seconds()
    if seconds <= 0:
        return None
    avg = total / seconds
    return avg if math.isfinite(avg) else None


def rates_for(months, settings, now, budget_s=4.0, rule=None):
    """kr/kWh för varje månad där stödet kan gälla. None när spotserien inte är komplett
    inom ``budget_s``. Tom dict när ingen månad är aktuell, och då görs inget nätanrop."""
    area = settings.get("area")
    eligible, seen = [], set()
    for month in months:
        if month in seen or not month_eligible(settings, month, rule):
            continue
        seen.add(month)
        eligible.append(month)
    if not eligible:
        return {}
    windows = {}
    days, seen_days = [], set()
    for month in eligible:
        start, end = month_window(month, now)
        windows[month] = (start, end)
        if end <= start:
            continue
        for day in _days_in(start, end):
            if day not in seen_days:
                seen_days.add(day)
                days.append(day)
    loaded = _load_days(area, days, budget_s)
    out = {}
    for month, (start, end) in windows.items():
        avg = None if end <= start else _average_from(loaded, start, end)
        out[month] = None if avg is None else max(0.0, avg - _rule(rule)["threshold_kr"]) * COVERED_SHARE
    return out
