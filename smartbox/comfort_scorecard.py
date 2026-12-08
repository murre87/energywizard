"""comfort_scorecard.py - Pris & komfort: betalade vi mindre utan att huset blev kallare?

Facit för EnergyWizards syfte (Emil 2026-12-08): flytta förbrukningen till billigare kvartar utan att huset blir kallt
eller varmvattnet tar slut. Kortet i Ekonomivyn ställer därför priset och komforten sida vid sida, för de senaste 7 och
30 dygnen och för de 30 dygnen före dem (så att en ändring i styrningen syns som före/efter).

Pris (samma bas som tajmningsbesparingen i savings.py: spot + tidstariff, med moms):
  - betalt snittpris  = köpt el viktad per minut med priset
  - dygnsmedel        = rakt snitt av timpriserna
  - vanligt hushåll   = timpriserna viktade med savings.PROFILE
Komfort (ur sensor_log, en rad per minut):
  - tid i komfortbandet indoor_min-indoor_max (innetemperaturen = medianen av de valda rumsgivarna), tid under golvet
    och över taket
  - varmvatten under 40 °C
  - elpatron (tillsats) i dyr el: tillsatsräknarna aux_runtime_h + aux_runtime_2_h (hela timmar) i timmar då priset låg
    över dygnets medel

Ren logik i build_days()/summarize(); hour_rows() läser databasen. Testas i tests/test_comfort_scorecard.py.
"""

from datetime import date, timedelta
import time

from local_sql import local_sql
from sqlalchemy import text

import savings

WATER_LOW = 40.0
PERIODS = (("week", 0, 7), ("month", 0, 30), ("before", 30, 60))   # (nyckel, från dygn bakåt, till dygn bakåt)

_HOURLY_SQL = """
    SELECT (timestamp AT TIME ZONE __EW_TIMEZONE__)::date AS d,
           extract(hour FROM timestamp AT TIME ZONE __EW_TIMEZONE__)::int AS h,
           avg(price) AS p,
           sum(GREATEST(net_power, 0)) FILTER (WHERE price IS NOT NULL) / 60000.0 AS kwh,
           sum(GREATEST(net_power, 0) * price) / 60000.0 AS cost,
           count(indoor_temp) AS n_in,
           count(*) FILTER (WHERE indoor_temp >= :lo AND indoor_temp <= :hi) AS in_band,
           count(*) FILTER (WHERE indoor_temp < :lo) AS below,
           count(*) FILTER (WHERE indoor_temp > :hi) AS above,
           count(water_temp) AS n_w,
           count(*) FILTER (WHERE water_temp < :wl) AS w_low,
           max(COALESCE(aux_runtime_h, 0) + COALESCE(aux_runtime_2_h, 0))
               FILTER (WHERE aux_runtime_h IS NOT NULL OR aux_runtime_2_h IS NOT NULL) AS aux
    FROM sensor_log
    WHERE timestamp >= now() - make_interval(days => :days)
    GROUP BY 1, 2
    ORDER BY 1, 2
"""


def _f(v):
    return float(v) if v is not None else None


def hour_rows(conn, indoor_min, indoor_max, days=61):
    """[(dag, timme, snittpris, köpt kWh, kostnad, n_inne, i_bandet, under, över, n_vv, vv_låg, tillsatsräknare)]."""
    return conn.execute(text(local_sql(_HOURLY_SQL)), {"days": int(days), "lo": float(indoor_min), "hi": float(indoor_max),
                                                        "wl": WATER_LOW}).fetchall()


def build_days(rows, vat=1.0, tou=False):
    """Timrader -> {dag: {...}} med summor per dygn. Tillsatsräknaren är kumulativ: ökningen från föregående timme med
    värde räknas på den timmen (0-2 h per timme, två steg; ett omstartat räknarvärde räknas inte)."""
    by_day = {}
    prev_aux = None
    for d, h, p, kwh, cost, n_in, in_band, below, above, n_w, w_low, aux in rows:
        key = d.isoformat() if hasattr(d, "isoformat") else str(d)
        day = by_day.setdefault(key, {"hours": [], "n_in": 0, "in_band": 0, "below": 0, "above": 0, "n_w": 0, "w_low": 0,
                                      "aux": []})
        p, aux = _f(p), _f(aux)
        day["hours"].append((int(h), p, _f(kwh) or 0.0, _f(cost) or 0.0))
        for k, v in (("n_in", n_in), ("in_band", in_band), ("below", below), ("above", above), ("n_w", n_w), ("w_low", w_low)):
            day[k] += int(v or 0)
        if aux is not None:
            inc = aux - prev_aux if prev_aux is not None else 0.0
            day["aux"].append((p, inc if 0.0 < inc <= 2.0 else 0.0))
            prev_aux = aux
    out = {}
    for key, day in by_day.items():
        priced = [x for x in day["hours"] if x[1] is not None]
        if tou:
            priced = savings.with_tou(date.fromisoformat(key), priced)
        prof = savings.profile_day(priced, min_hours=12) if priced else None
        flat = sum(x[1] for x in priced) / len(priced) if len(priced) >= 12 else None
        aux_exp = None
        if day["aux"]:
            ps = [p for p, _i in day["aux"] if p is not None]
            mean = sum(ps) / len(ps) if ps else None
            aux_exp = sum(i for p, i in day["aux"] if mean is not None and p is not None and p > mean)
        out[key] = {
            "kwh": prof[0] if prof else 0.0,
            "paid_kr": prof[0] * prof[2] * vat if prof else 0.0,
            "flat_kr": prof[0] * flat * vat if prof and flat is not None else 0.0,
            "profile_kr": prof[0] * prof[1] * vat if prof else 0.0,
            "priced": bool(prof and flat is not None),
            "n_in": day["n_in"], "in_band": day["in_band"], "below": day["below"], "above": day["above"],
            "n_w": day["n_w"], "w_low": day["w_low"],
            "aux_expensive_h": aux_exp,
        }
    return out


def _period(days, keys):
    picked = [days[k] for k in keys if k in days]
    priced = [x for x in picked if x["priced"]]
    kwh = sum(x["kwh"] for x in priced)
    n_in = sum(x["n_in"] for x in picked)
    n_w = sum(x["n_w"] for x in picked)
    aux = [x["aux_expensive_h"] for x in picked if x["aux_expensive_h"] is not None]
    paid = sum(x["paid_kr"] for x in priced) / kwh if kwh > 0 else None
    flat = sum(x["flat_kr"] for x in priced) / kwh if kwh > 0 else None
    profile = sum(x["profile_kr"] for x in priced) / kwh if kwh > 0 else None
    r2 = lambda v, n=2: round(v, n) if v is not None else None
    return {
        "days": len(picked),
        "paid_avg": r2(paid, 3), "flat_avg": r2(flat, 3), "profile_avg": r2(profile, 3),
        "below_flat_pct": r2((flat - paid) / flat * 100.0, 1) if paid is not None and flat else None,
        "below_profile_pct": r2((profile - paid) / profile * 100.0, 1) if paid is not None and profile else None,
        "in_band_pct": r2(sum(x["in_band"] for x in picked) / n_in * 100.0, 1) if n_in else None,
        "below_h": r2(sum(x["below"] for x in picked) / 60.0, 1) if n_in else None,
        "above_h": r2(sum(x["above"] for x in picked) / 60.0, 1) if n_in else None,
        "water_low_h": r2(sum(x["w_low"] for x in picked) / 60.0, 1) if n_w else None,
        "aux_expensive_h": r2(sum(aux), 0) if aux else None,
    }


def summarize(days, today):
    """{week, month, before}: senaste 7 och 30 hela dygn (idag räknas inte, dygnet är inte klart) och de 30 före dem."""
    t = date.fromisoformat(today) if isinstance(today, str) else today
    out = {}
    for name, start, end in PERIODS:
        keys = [(t - timedelta(days=i)).isoformat() for i in range(start + 1, end + 1)]
        out[name] = _period(days, keys)
    return out


_cache = {"t": 0.0, "key": None, "val": None}


def cached(conn, today, indoor_min, indoor_max, ttl=600):
    """summarize() för Ekonomivyn, räknas om högst var tionde minut (eller när dygnet eller komfortbandet ändras)."""
    key = (str(today), float(indoor_min), float(indoor_max))
    if _cache["val"] is not None and _cache["key"] == key and time.time() - _cache["t"] < ttl:
        return _cache["val"]
    val = summarize(build_days(hour_rows(conn, indoor_min, indoor_max), vat=savings.vat_factor(), tou=True), today)
    val.update(indoor_min=float(indoor_min), indoor_max=float(indoor_max), water_low=WATER_LOW)
    _cache.update(t=time.time(), key=key, val=val)
    return val
