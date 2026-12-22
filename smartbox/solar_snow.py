"""Snö på panelerna: solprognosen sätts till 0 när panelerna bevisligen är
täckta, så batteriet inte nätladdas (eller låter bli) för sol som aldrig
kommer (FTW-lärdom, svenska hus).

Två bevis, var för sig tillräckliga:
  1. Minst 1 cm snö har fallit (Open-Meteo snowfall, weather.py) sedan
     panelerna senast producerade på riktigt.
  2. Panelerna ger i praktiken ingenting trots en prognos som säger att
     de borde ge ordentligt, flera timmar i rad (täckta, eller fel som
     gör prognosen lika osann - noll är det ärliga värdet då också).

Tillståndet släpper av sig självt när produktionen kommer tillbaka:
senaste produktion flyttas då efter snöfallet och bevis 1 faller, och
bevis 2 kräver fortsatt nollproduktion. Ingen timer som gissar töväder.

Inlärningen glöms inte: nollad prognos loggas som 0 W, och både
solprognosfaktorn (battery_learning.learn, prognos > 200 W) och
plan-mot-utfall (outcome_bias, prognos > 0,1 kW) hoppar över nollor.
Snödagar lär alltså inte in att panelerna "alltid ger mindre".

Bara prognosen nollas. Solsken som värmer huset genom fönstren
(weather.sun_outlook) är inte panelernas sak och rörs inte.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

SNOW_CM_THRESHOLD = 1.0        # minst så mycket snö sedan senaste produktion
PRODUCTION_W = 50.0            # över detta räknas panelerna som producerande
COVERED_FORECAST_W = 500.0     # prognos som borde ge ordentligt...
COVERED_ACTUAL_RATIO = 0.02    # ...men utfallet är under 2 % av den
COVERED_HOURS = 3              # så många timmar i rad = bevisligen täckta
LOOKBACK_DAYS = 14
_CACHE_TTL_S = 300.0

_cache = {"t": 0.0, "covered": False, "reason": ""}


def verdict(snowfall_cm_since_production, covered_hours) -> tuple[bool, str]:
    """Ren bevislogik. Okänd snömängd (None) är aldrig bevis."""
    if snowfall_cm_since_production is not None \
            and snowfall_cm_since_production >= SNOW_CM_THRESHOLD:
        return True, (f"{snowfall_cm_since_production:.1f} cm snö sedan "
                      "panelerna senast producerade")
    if covered_hours is not None and covered_hours >= COVERED_HOURS:
        return True, ("panelerna ger ingenting trots solprognos "
                      f"({covered_hours} timmar i rad)")
    return False, ""


def _evidence(now: datetime):
    """(snö cm sedan senaste produktion, täckta timmar i rad) ur databasen.

    Saknas tabeller/data returneras (None, 0): okänt är inte bevis, och
    prognosen lämnas orörd (fail-open mot gammal prognos, aldrig påhittad
    nolla vid databasfel)."""
    from logger import get_db
    since = now - timedelta(days=LOOKBACK_DAYS)
    snowfall_cm = None
    covered_hours = 0
    with get_db() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT max(timestamp) FROM sensor_log "
            "WHERE timestamp >= %s AND pv_power_w > %s",
            (since, PRODUCTION_W))
        row = cur.fetchone()
        last_production = row[0] if row else None
        if last_production is not None:
            if last_production.tzinfo is None:
                last_production = last_production.replace(tzinfo=timezone.utc)
            cur.execute(
                "SELECT sum(snowfall_cm) FROM weather_forecast "
                "WHERE timestamp > %s AND timestamp <= %s",
                (last_production, now))
            row = cur.fetchone()
            if row and row[0] is not None:
                snowfall_cm = float(row[0])
        # Täckta timmar: senaste timmarna bakåt där prognosen var ordentlig
        # men utfallet ~0. Räknas bara så länge raden är obruten bakåt.
        cur.execute(
            "SELECT avg(solar_forecast_w), avg(pv_power_w) FROM sensor_log "
            "WHERE timestamp >= %s AND solar_forecast_w IS NOT NULL "
            "AND pv_power_w IS NOT NULL AND COALESCE(pv_estimated, 0) = 0 "
            "GROUP BY date_trunc('hour', timestamp) "
            "ORDER BY date_trunc('hour', timestamp) DESC LIMIT 12",
            (now - timedelta(hours=36),))
        for forecast_w, actual_w in cur.fetchall():
            if forecast_w is None or actual_w is None:
                break
            if float(forecast_w) > COVERED_FORECAST_W \
                    and float(actual_w) < COVERED_ACTUAL_RATIO * float(forecast_w):
                covered_hours += 1
            else:
                break
    return snowfall_cm, covered_hours


def covered(now: datetime | None = None) -> bool:
    """Är panelerna bevisligen snötäckta just nu? Cachad 5 min; loggar
    bara när tillståndet växlar."""
    now = now or datetime.now(timezone.utc)
    mono = time.monotonic()
    if mono - _cache["t"] < _CACHE_TTL_S and _cache["t"]:
        return _cache["covered"]
    try:
        import weather
        weather.refresh_location()
        if weather.LOCATION_SOURCE == "reserv":
            # Okänd position: prognosen gäller reservläget (Jönköping), inte
            # huset. Perth fick "snö på panelerna" mitt i natten av svensk
            # dagprognos mot noll produktion. Okänt läge = inget bevis.
            _cache.update(t=mono, covered=False, reason="")
            return False
        snowfall_cm, covered_hours = _evidence(now)
        is_covered, reason = verdict(snowfall_cm, covered_hours)
    except Exception as e:
        # Databas/tabelle saknas (ny installation): prognosen orörd.
        print(f"⚠️ Snökontrollen kunde inte läsa bevis ({type(e).__name__}) "
              "- solprognosen lämnas orörd")
        is_covered, reason = False, ""
    if is_covered != _cache["covered"]:
        if is_covered:
            print(f"❄️ Snö på panelerna ({reason}): solprognosen sätts till 0 "
                  "tills panelerna producerar igen")
        elif _cache["t"]:
            print("☀️ Panelerna producerar igen: solprognosen gäller som vanligt")
    _cache.update(t=mono, covered=is_covered, reason=reason)
    return is_covered


def guard_w(forecast_w):
    """Prognos i W, eller 0 när panelerna är täckta. None (okänt) förblir
    None - snö gör inte okänt väder känt."""
    if forecast_w is None:
        return None
    return 0.0 if covered() else forecast_w
