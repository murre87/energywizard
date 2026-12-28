"""
savings.py - besparing per dag (besparingskortet på webben, i appen och HA-sensorn sensor.smartbox_besparing_idag).

Jämförelsen (2026-11-05, beslut Emil): vad samma el hade kostat i ett VANLIGT hushåll utan styrning, minus vad den
faktiskt kostade - med moms.

    besparing = (kostnad med en vanlig hushållsprofil - faktisk kostnad) × (1 + moms)

En vanlig hushållsprofil (PROFILE) fördelar dygnets köpta kWh över timmarna som ett hus utan styrning gör: lite på
natten, toppar på morgonen och kvällen när elen oftast är dyrast (matlagning, disk, tvätt, bilen kopplas in vid
hemkomst). Det är rättvisare än det tidigare måttet (jämnt fördelat över dygnet), som underskattade vad ett hus utan
styrning betalar. Momsen läggs på eftersom den betalas på spotpriset: varje sparad krona i spotpris är 1,25 kr på
fakturan (om priserna inte redan är inklusive moms). En dag då vi köpte dyrare än profilen blir negativ och visas så.

Dygnen räknas i svensk tid. daily_rows() läser databasen; build_day()/summarize_periods() är rena och testas i
tests/test_savings.py.

Elstödet (#606) läggs på som en egen post i Sparat, bara i månader där det kan gälla. Jämförelsen mot ett vanligt
hushåll ändras inte, och inte heller elräkningens köpt minus sålt.
"""

from local_sql import local_sql
from sqlalchemy import text

import row_weight

# Rimlighetsgräns för nätmätaren (buggjakt medel): en glitch på t.ex. 9 MW
# ska aldrig bli enorma kronor. 60 kW är samma tak som solgivaren redan
# har; en huvudsäkring på 63 A trefas ger ~43 kW.
NET_POWER_CAP_W = 60000

# Besparingsflagga (veckokoll punkt 7, 2026-12-23): styrningsnytta över
# 0,75 kr per köpt kWh kräver en prisdiff per kWh som nästan aldrig
# finns — då är köpta kWh troligen undermätta (fel mätare/skala) och
# siffran visas som intervall med förklaring, aldrig rakt av som exakt,
# tills köpta kWh verifierats. Intervallets låga ände är taket 0,75
# kr/kWh gånger köpta kWh; höga änden är det uträknade värdet.
STEERING_PER_BOUGHT_KWH_MAX = 0.75


def steering_interval(steering_kr, bought_kwh):
    """None när styrningsnyttan är rimlig per köpt kWh, annars
    {per_kwh, bought_kwh, low_kr, high_kr} för intervallvisningen."""
    try:
        steering = float(steering_kr)
        bought = float(bought_kwh)
    except (TypeError, ValueError):
        return None
    if bought <= 0 or steering <= 0:
        return None
    per_kwh = steering / bought
    if per_kwh <= STEERING_PER_BOUGHT_KWH_MAX:
        return None
    return {"per_kwh": round(per_kwh, 3), "bought_kwh": round(bought, 1),
            "low_kr": round(STEERING_PER_BOUGHT_KWH_MAX * bought, 0),
            "high_kr": round(steering, 0)}

# Andel av dygnets förbrukning per timme (00-23) i ett typiskt svenskt småhus utan styrning (vinterhalvår, normerad
# till 1): lågt på natten, topp 07-09 och 17-21.
PROFILE = [2.6, 2.3, 2.2, 2.2, 2.3, 2.8, 3.8, 4.8, 4.9, 4.4, 4.1, 4.0, 3.9, 3.8, 3.9, 4.3, 5.1, 6.0, 6.3, 6.0, 5.4, 4.6, 3.8, 3.0]
_PS = sum(PROFILE)
PROFILE = [p / _PS for p in PROFILE]

# Timmar då en ostyrd elbil normalt pluggas in och laddar direkt vid hemkomst (17:00-21:00).
EV_ARRIVAL_HOURS = (17, 18, 19, 20)

# Tidsviktat (row_weight): gallrad äldre historik (var 15:e minut) ska
# summera som ogallrad, inte till 1/15. avg(price) viktas också, så en
# gallrad rads pris gäller för sin kvart.
_HOURLY_SQL = f"""
    SELECT (timestamp AT TIME ZONE __EW_TIMEZONE__)::date AS d,
           extract(hour FROM timestamp AT TIME ZONE __EW_TIMEZONE__)::int AS h,
           sum(price * ew_w_min) / NULLIF(sum(ew_w_min), 0) AS p,
           sum(GREATEST(net_power, 0) * ew_w_min) / 60000.0 AS kwh,
           sum(GREATEST(net_power, 0) * price * ew_w_min) / 60000.0 AS cost,
           sum(LEAST(COALESCE(ev_power_kw, 0) + COALESCE(ev_carport_power_kw, 0),
                     GREATEST(net_power, 0) / 1000.0) * ew_w_min) / 60.0 AS ev_kwh
    FROM {row_weight.weighted_sensor_log("timestamp >= now() - make_interval(days => :days)")}
    WHERE price IS NOT NULL AND net_power IS NOT NULL
      AND abs(net_power) <= {NET_POWER_CAP_W}
      AND timestamp >= now() - make_interval(days => :days)
    GROUP BY 1, 2
    ORDER BY 1, 2
"""


def vat_factor() -> float:
    """1 + moms om priserna i databasen är exklusive moms, annars 1."""
    try:
        import nordpool
        return 1.0 if nordpool.prices_include_vat() else nordpool._vat_factor()
    except Exception:
        # Ingen påhittad svensk moms (1.25) för alla länder: utan känd
        # momssats räknas prisbasen som den är, hellre för lågt än fel land.
        return 1.0


def with_tou(day, hours):
    """Lägger tidstariffen (spotprisets bas, nordpool.tou_spot_extra) på timpriserna och kostnaden, så att tajmningen
    räknas på det man betalar, med samma prismodell som styrningen (granskningen 2026-12-08). hours = [(timme, pris,
    kWh, kostnad[, ev_kWh])] för dygnet day (datum). Utan tidstariff: oförändrat."""
    try:
        import nordpool
        from datetime import datetime
        from local_sql import installation_timezone
        c = nordpool.cost_settings()
        if not c.get("tou_extra"):
            return hours
        tz = installation_timezone()
        out = []
        for row in hours:
            h, p, k, cost = row[:4]
            rest = row[4:]
            if p is None:
                out.append(row)
                continue
            extra = nordpool.tou_spot_extra(datetime(day.year, day.month, day.day, int(h), tzinfo=tz), c)
            out.append((h, float(p) + extra, k, float(cost or 0) + float(k or 0) * extra, *rest))
        return out
    except Exception as e:
        print(f"Tidstariffen kunde inte räknas in i tajmningen: {e}")
        return hours


def profile_day(hours, min_hours=12):
    """hours = [(timme, snittpris, köpt kWh, faktisk kostnad[, ev_kWh])] för ett dygn -> (kWh, jämförelsepris,
    betalt snittpris) eller None.

    Hushållselen jämförs mot en vanlig hushållsprofil (PROFILE). Köpt elbilsladdning (ev_kWh, valfri 5:e kolumn)
    jämförs mot kvällsinkoppling kl 17-21 (EV_ARRIVAL_HOURS), eftersom en ostyrd laddbox annars laddar direkt vid
    hemkomst. Ingen dubbelräkning: ev_kWh bryts ut ur dygnets köpta kWh.
    """
    clean = []
    for row in hours:
        h, p, k, c = row[:4]
        if p is None:
            continue
        ev_k = float(row[4] or 0) if len(row) > 4 else 0.0
        clean.append((int(h), float(p), float(k or 0), float(c or 0), max(0.0, ev_k)))
    kwh = sum(x[2] for x in clean)
    if kwh <= 0 or len(clean) < min_hours:
        return None
    w = sum(PROFILE[x[0]] for x in clean)
    prof_price = sum(PROFILE[x[0]] * x[1] for x in clean) / w
    ev_kwh = min(kwh, sum(x[4] for x in clean))
    if ev_kwh > 0:
        eve_prices = [x[1] for x in clean if x[0] in EV_ARRIVAL_HOURS]
        ev_base = (sum(eve_prices) / len(eve_prices)) if eve_prices else prof_price
        ev_base = max(ev_base, prof_price)
        would_price = ((kwh - ev_kwh) * prof_price + ev_kwh * ev_base) / kwh
    else:
        would_price = prof_price
    paid = sum(x[3] for x in clean) / kwh
    return kwh, would_price, paid


def ev_timing_day(hours, vat=1.0):
    """Bilens tajmningsnytta för ett dygn (kr): ev_kWh x (kvällsinkoppling
    17-21-pris minus faktiskt betalt EV-pris), samma bas som profile_day.
    Det är den del av tajmningen som hör till bilen - vid Tibber-styrd bil
    (Grid Rewards) är det överlappet som dras av ersättningen så samma
    nytta inte räknas både som styrning och ersättning (punkt 23).
    hours som profile_day (tidstariff redan pålagd via with_tou)."""
    clean = []
    for row in hours or []:
        h, price = row[0], row[1]
        if price is None:
            continue
        ev_k = max(0.0, float(row[4] or 0)) if len(row) > 4 else 0.0
        clean.append((int(h), float(price), ev_k))
    ev_kwh = sum(x[2] for x in clean)
    if ev_kwh <= 0.05 or not clean:
        return 0.0
    w = sum(PROFILE[x[0]] for x in clean)
    prof_price = sum(PROFILE[x[0]] * x[1] for x in clean) / w if w else 0.0
    eve = [x[1] for x in clean if x[0] in EV_ARRIVAL_HOURS]
    ev_base = max((sum(eve) / len(eve)) if eve else prof_price, prof_price)
    paid_ev = sum(x[2] * x[1] for x in clean) / ev_kwh
    return round(max(0.0, (ev_base - paid_ev)) * ev_kwh * float(vat), 2)


# Korta fönster (<= 40 dygn) cachas 5 minuter (laddtid 2026-12-22): Hem i appen
# frågar /api/savings vid varje poll, och daily_rows(40)+money_rows(40) läser
# 40 dygn sensor_log varje gång (2,3-2,8 s uppmätt på nucen). Samma mönster som
# totalbeloppens cache nedan (ALL_TTL_S), bara kortare: dagens rad växer under
# dygnet, så 5 min är taket för hur gammal en visad siffra kan vara - aldrig
# äldre, och formeln/dubbelräkningen ändras inte. Hela historiken (4000 dygn)
# cachas INTE här; den har sina egna totalcacher och bakgrundstråd.
ROWS_TTL_S = 300
_rows_cache = {}
import threading as _threading
_rows_lock = _threading.Lock()


def _rows_cached(kind, days, extra, compute):
    """compute() med 5-minuterscache för fönster <= 40 dygn. Returnerar kopior,
    så en anropare som sorterar/muterar rader aldrig förgiftar cachen."""
    if not 7 <= int(days) <= 40:   # 1-dygnsfrågan (HA-sensorn idag) ska vara färsk; 4000 har egna cacher
        return compute()
    import time as _t
    key = (kind, int(days), extra)
    with _rows_lock:
        hit = _rows_cache.get(key)
        if hit is not None and _t.time() - hit[0] < ROWS_TTL_S:
            return [dict(r) for r in hit[1]]
        rows = compute()
        _rows_cache[key] = (_t.time(), [dict(r) for r in rows])
        return rows


def daily_rows(conn, days=40, min_hours=12):
    """[{day, kwh, day_avg (jämförelsepris), paid_avg, saved_kr, would_cost_kr}] för de senaste dagarna. min_hours:
    så många timmar med data krävs för att ett dygn ska räknas (12 för hela dygn; 1 för "idag hittills")."""
    return _rows_cached("daily", days, int(min_hours), lambda: _daily_rows(conn, days, min_hours))


def _daily_rows(conn, days=40, min_hours=12):
    by_day = {}
    for row in conn.execute(text(local_sql(_HOURLY_SQL)), {"days": int(days)}).fetchall():
        d = row[0]
        by_day.setdefault(d, []).append(row[1:])
    vf = vat_factor()
    out = []
    for d in sorted(by_day):
        tou_rows = with_tou(d, by_day[d])
        r = profile_day(tou_rows, min_hours)
        if r:
            ev = min(r[0], sum(max(0.0, float(x[4] or 0)) for x in by_day[d] if len(x) > 4))
            row = build_day(d.isoformat(), r[0], r[1], r[2], vat=vf, ev_kwh=ev)
            if row:
                # Partiellt dygn (medel pengar): ett 12-timmarsdygn är ett
                # halvt dygn i månadstaktens nämnare, inte ett helt.
                hours_present = len({int(x[0]) for x in by_day[d] if x[1] is not None})
                row["coverage"] = round(min(1.0, hours_present / 24.0), 3)
                row["ev_saved_kr"] = ev_timing_day(tou_rows, vat=vf)
                out.append(row)
    return out


def build_day(day, kwh, day_avg, paid_avg, vat=1.0, ev_kwh=0.0):
    """day_avg = jämförelsepriset (vanlig hushållsprofil), paid_avg = faktiskt betalt; vat = 1 + moms."""
    if kwh is None or day_avg is None or paid_avg is None:
        return None
    kwh, day_avg, paid_avg, vat = float(kwh), float(day_avg), float(paid_avg), float(vat)
    return {
        "day": day,
        "kwh": round(kwh, 2),
        "day_avg": round(day_avg, 4),
        "paid_avg": round(paid_avg, 4),
        "saved_kr": round((day_avg - paid_avg) * kwh * vat, 2),
        "would_cost_kr": round(day_avg * kwh * vat, 2),
        "ev_kwh": round(max(0.0, float(ev_kwh or 0)), 2),
    }


def _summary(rows):
    saved = sum(r["saved_kr"] for r in rows)
    would = sum(r["would_cost_kr"] for r in rows)
    kwh = sum(r["kwh"] for r in rows)
    return {
        "saved_kr": round(saved, 2),
        "kwh": round(kwh, 1),
        "paid_kr": round(would - saved, 2),
        # Procent av vad samma el hade kostat till snittpris. Bara meningsfullt när den
        # kostnaden är positiv (en minuspris-dag kan göra den negativ).
        "pct": round(100.0 * saved / would, 1) if would > 0.5 else None,
        "days": len(rows),
        # Effektiva dygn: partiella dygn väger sin täckning (12 h = 0,5).
        "effective_days": round(sum(min(1.0, max(0.0, float(r.get("coverage", 1.0) or 0)))
                                    for r in rows), 2),
        "ev_kwh": round(sum(r.get("ev_kwh") or 0 for r in rows), 1),
    }


_all_cache = {"t": 0.0, "day": None, "val": None}
ALL_TTL_S = 1800


def all_time(conn, today):
    """Sparat sedan EnergyWizard startade (hela historiken i loggen): {saved_kr, kwh, paid_kr, pct, days, since}.
    Samma formel som Idag/7 dagar/Månad. Cachas i tio minuter, eftersom den läser hela historiken."""
    import time as _t
    now = _t.time()
    if _all_cache["val"] is not None and _all_cache["day"] == today and now - _all_cache["t"] < ALL_TTL_S:
        return _all_cache["val"]
    rows = daily_rows(conn, days=4000)
    val = _summary(rows)
    val["since"] = rows[0]["day"] if rows else None
    # Raderna sparas internt så total_benefit kan begränsa sol/spa till samma räknade dygn
    # som tajmningen (täljare och nämnare ska täcka samma period).
    _all_cache.update(t=now, day=today, val=val, rows=rows)
    return val


_benefit_cache = {"t": 0.0, "day": None, "val": None}
_refresh = {"running": False, "error": None}


def invalidate_benefit():
    """Avtalsbekräftelse (planner-lärdom 3) ska synas direkt: intervallet
    försvinner vid nästa läsning i stället för efter cachetiden."""
    _benefit_cache.update(t=0.0, day=None, val=None)


def benefit_status():
    """pending|error|ready — API:t ska skilja räknar från fel från klar
    (genomlysning 2026-12-16: benefit null för evigt vid trådfel)."""
    if _benefit_cache["val"] is not None:
        return "ready"
    if _refresh.get("error"):
        return "error"
    return "pending"


def cached(conn, today):
    """(sedan_start, total_nytta) ur cachen, aldrig blockerande: hela historiken läses (flera sekunder), så en inaktuell eller tom
    cache fylls i en bakgrundstråd med egen anslutning, och sidan visar det som finns (None första gången, tills tråden är klar)."""
    import threading
    import time as _t
    now = _t.time()
    fresh = (_benefit_cache["val"] is not None and _benefit_cache["day"] == today and now - _benefit_cache["t"] < ALL_TTL_S
             and _all_cache["val"] is not None and _money_cache["val"] is not None and _money_cache["day"] == today
             and _hist_cache["money"] is not None and _hist_cache["day"] == today)
    if not fresh and not _refresh["running"]:
        _refresh["running"] = True
        engine = conn.engine

        def run():
            try:
                with engine.connect() as c2:
                    all_time(c2, today)
                    total_benefit(c2, today)
                    money_all(c2, today)                        # pengarna sedan start (Ekonomi, period Totalt) fylls av samma tråd
                    history_fill(c2, today)                     # månader och år på Ekonomi fylls av samma tråd
            except Exception as e:
                _refresh["error"] = type(e).__name__
                print(f"⚠️ Total nytta: {type(e).__name__}: {str(e)[:120]}", flush=True)
            finally:
                _refresh["running"] = False
        threading.Thread(target=run, daemon=True, name="savings-refresh").start()
    return _all_cache["val"], _benefit_cache["val"]


def total_benefit(conn, today):
    """Hela nyttan sedan start, post för post (startsidan): prisstyrning av köpt el, solel som huset använt (värderad till vad den
    hade kostat att köpa: moms, nätavgift, skatt), såld solel, och därav sol till elbil och spabad. Posterna för sol finns bara
    om huset har solceller. Summan lägger ihop posterna (sol till elbil/spa är en del av solelen och räknas inte dubbelt).
    Prisstyrningen är det EnergyWizard styr; solposterna är vad solcellerna ger, med eller utan styrning.
    Uppskattat elstöd för köpt el är en egen post när det kan gälla (#606). Cachas i tio minuter."""
    import time as _t
    now = _t.time()
    if _benefit_cache["val"] is not None and _benefit_cache["day"] == today and now - _benefit_cache["t"] < ALL_TTL_S:
        return _benefit_cache["val"]
    timing = all_time(conn, today)
    items = [{"key": "timing", "kr": round(timing["saved_kr"], 0), "kwh": round(timing["kwh"], 0)}]
    flexible = None
    # Samma period i täljare och nämnare: sol/spa summeras bara över de räknade dygnen
    # (dygn med minst 12 h pris-/mätdata, samma dygn som tajmningen och days-nämnaren).
    # Annars delas hela loggens solelvärde med få räknade dygn och månadstakten blåses upp.
    counted = None
    if _all_cache.get("day") == today and _all_cache.get("rows"):
        from datetime import date as _date
        counted = [_date.fromisoformat(r["day"]) for r in _all_cache["rows"]]
    day_clause = " AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted_days)" if counted else ""
    day_params = {"counted_days": counted} if counted else {}
    solar_check = {"bad_days": {}, "suspect": False, "reasons": []}
    try:
        import nordpool
        import solar_export
        import solar_validation
        # Timaggregat i lokal tid: egenanvänd solel (minutkap 60 kW som förut) plus
        # underlaget för solgivar-valideringen (#913) - en ackumulerad energigivare
        # eller fel skala ska inte blåsa upp solposten. Orimliga dygn utesluts ur
        # solposterna nedan; såld solel mäts av nätmätaren och rörs inte.
        rows = conn.execute(text(local_sql(f"""
            SELECT date_trunc('hour', timestamp AT TIME ZONE __EW_TIMEZONE__) AS h,
                   sum(CASE WHEN pv_power_w > 0 AND pv_power_w <= 60000
                            THEN GREATEST(pv_power_w + LEAST(net_power, 0), 0) * ew_w_min ELSE 0 END) / 60000.0 AS kwh,
                   sum(price * ew_w_min) / NULLIF(sum(ew_w_min), 0) AS p,
                   sum(pv_power_w * ew_w_min) / NULLIF(sum(ew_w_min), 0) AS pv_avg_w,
                   sum(GREATEST(pv_power_w, 0) * ew_w_min) / 60000.0 AS pv_kwh,
                   sum(ew_w_min) FILTER (WHERE pv_power_w > 60000) AS over_cap_min,
                   sum(ew_w_min) AS samples
            FROM {row_weight.weighted_sensor_log()} WHERE pv_power_w IS NOT NULL AND net_power IS NOT NULL AND price IS NOT NULL{day_clause}
            GROUP BY 1""")), day_params).fetchall()
        from datetime import date as _date2
        today_d = today if isinstance(today, _date2) else _date2.fromisoformat(str(today)[:10])
        solar_check = solar_validation.assess(
            [(r[0].date(), r[0].hour, r[3], r[1], r[4], r[5])
             for r in rows if len(r) >= 7 and r[0] is not None and (r[6] or 0) >= 20],
            today=today_d)
        bad_days = set(solar_check["bad_days"])
        kr = kwh = 0.0
        for h, k, p, *_rest in rows:
            if k is None or p is None or k <= 0 or float(k) > 60.0:
                continue
            if len(_rest) >= 4 and (_rest[3] or 0) < 20:
                continue  # gles timme (<20 täckta minuter, tidsviktat): räknas inte, valideras inte
            if h is not None and h.date() in bad_days:
                continue
            kr += float(k) * nordpool.full_buy_cost(float(p), h)
            kwh += float(k)
        # Dygnsklausul utan de orimliga dygnen, för posterna som bygger på solgivaren.
        if counted is not None:
            good_clause = " AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted_days)"
            good_params = {"counted_days": [d for d in counted if d not in bad_days]}
        elif bad_days:
            good_clause = " AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date <> ALL(:bad_days)"
            good_params = {"bad_days": sorted(bad_days)}
        else:
            good_clause, good_params = day_clause, day_params
        if kwh > 1:
            items.append({"key": "solar_self", "kr": round(kr, 0), "kwh": round(kwh, 0)})
        # Batteriets export är inte solel (solar_export): högst det solcellerna ger just då.
        sold = conn.execute(text(local_sql(f"""
            SELECT sum({solar_export.solar_export_sql()} * {nordpool.sql_sell_income_expr('price', 'timestamp')} * ew_w_min) / 60000.0,
                   sum({solar_export.solar_export_sql()} * ew_w_min) / 60000.0
            FROM {row_weight.weighted_sensor_log()} WHERE net_power IS NOT NULL AND price IS NOT NULL AND net_power >= -60000{day_clause}""")), day_params).fetchone()
        if sold and sold[1] and float(sold[1]) > 1:
            items.append({"key": "solar_sold", "kr": round(float(sold[0] or 0), 0), "kwh": round(float(sold[1]), 0)})
        if kwh > 1:
            f = conn.execute(text(local_sql(f"""
                SELECT sum((COALESCE(ev_power_kw, 0) + COALESCE(ev_carport_power_kw, 0)) * ew_w_min) / 60.0,
                       sum(CASE WHEN spa_heater_running = 1 THEN spa_power_w * ew_w_min ELSE 0 END) / 60000.0,
                       sum((COALESCE(ev_power_kw, 0) + COALESCE(ev_carport_power_kw, 0)) * 1000 * price * ew_w_min) / 60000.0
                         + sum(CASE WHEN spa_heater_running = 1 THEN spa_power_w * price * ew_w_min ELSE 0 END) / 60000.0
                FROM {row_weight.weighted_sensor_log()} WHERE net_power IS NOT NULL AND net_power <= 0 AND net_power >= -60000 AND price IS NOT NULL{good_clause}""")), good_params).fetchone()
            if f and f[2] is not None and float(f[2]) > 0:
                flexible = {"kr": round(float(f[2]), 0), "ev_kwh": round(float(f[0] or 0), 0), "spa_kwh": round(float(f[1] or 0), 0)}
            # Undviken minusprisexport: förlusten som undveks är -(säljintäkt inkl.
            # nätnytta), inte ABS(spot) - nätnyttan kan göra export lönsam trots minusspot.
            neg = conn.execute(text(local_sql(f"""
                SELECT sum(LEAST(pv_power_w * (100.0 - solar_limit_pct) / GREATEST(solar_limit_pct, 10.0), 10000.0) * ew_w_min) / 60000.0,
                       sum(LEAST(pv_power_w * (100.0 - solar_limit_pct) / GREATEST(solar_limit_pct, 10.0), 10000.0)
                           * GREATEST(-({nordpool.sql_sell_income_expr('price', 'timestamp')}), 0) * ew_w_min) / 60000.0
                FROM {row_weight.weighted_sensor_log()}
                WHERE price IS NOT NULL AND price < 0 AND solar_limit_pct IS NOT NULL AND solar_limit_pct < 99
                  AND pv_power_w IS NOT NULL AND pv_power_w > 0{good_clause}""")), good_params).fetchone()
            if neg and len(neg) == 2 and neg[1] and float(neg[1]) >= 1.0:
                items.append({"key": "neg_export", "kr": round(float(neg[1]), 0), "kwh": round(float(neg[0] or 0), 0)})
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    # Spabadets eco-sänkning / badtider: sparar ca 25 % av badets el under eco-timmar (mätt mot 60 dygns historik),
    # värderad till fullt köppris (spot + nätavgift + skatt + moms) eftersom varje sparad kWh aldrig köps.
    try:
        import nordpool
        buy_expr = nordpool.sql_buy_cost_expr("price", "timestamp")
        sp = conn.execute(text(local_sql(f"""
            SELECT sum(CASE WHEN spa_heater_running = 1 THEN COALESCE(spa_power_w, 3000) * ew_w_min ELSE 0 END) / 60000.0,
                   sum(ew_w_min) FILTER (WHERE spa_target IS NOT NULL AND spa_target <= 36.5) / 60.0,
                   sum(ew_w_min) FILTER (WHERE spa_target IS NOT NULL) / 60.0,
                   sum(({buy_expr}) * ew_w_min) FILTER (WHERE price IS NOT NULL)
                     / NULLIF(sum(ew_w_min) FILTER (WHERE price IS NOT NULL), 0)
            FROM {row_weight.weighted_sensor_log()} WHERE spa_target IS NOT NULL{day_clause}""")), day_params).fetchone()
        if sp and len(sp) == 4 and sp[0] and sp[1] and sp[2] and sp[3] is not None:
            spa_kwh, eco_h, tot_h, avg_buy = float(sp[0]), float(sp[1]), float(sp[2]), float(sp[3])
            if eco_h >= 24.0 and spa_kwh > 10.0 and tot_h > 0:
                eco_share = min(1.0, eco_h / tot_h)
                saved_kwh = spa_kwh * 0.25 * eco_share
                # avg_buy är redan full köpkostnad per rad inkl. tidstariff
                # för timmen den sparades - ingen andra påläggning.
                spa_kr = saved_kwh * avg_buy
                if spa_kr >= 10.0:
                    items.append({"key": "spa_eco", "kr": round(spa_kr, 0), "kwh": round(saved_kwh, 0)})
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    steering_keys = {"timing", "spa_eco", "neg_export", "peak_shaving"}
    steering_kr = round(sum(i["kr"] for i in items if i["key"] in steering_keys), 0)
    benefit_ex_support_kr = round(sum(i["kr"] for i in items), 0)
    try:
        _cs = nordpool.cost_settings()
        _basis = {"currency": _cs.get("currency"), "country": _cs.get("country"),
                  "note": "Historiken räknas om med dagens avgifter och valuta; "
                          "månadsrapportens frysta månader ändras inte."}
    except Exception:
        _basis = {"currency": None, "country": None,
                  "note": "Historiken räknas om med dagens avgifter och valuta."}
    val = {"since": timing.get("since"), "days": timing["days"], "items": items, "flexible": flexible,
           "settings_basis": _basis,
           "steering_kr": steering_kr, "benefit_ex_support_kr": benefit_ex_support_kr,
           "total_kr": benefit_ex_support_kr}
    if solar_check["suspect"]:
        # Pågående solgivarfel (#913): solposten är redan rensad från orimliga dygn,
        # men UI ska varna och telemetrin märka besparingen tills givaren är rätt.
        val["solar_suspect"] = {"reasons": solar_check["reasons"],
                                "bad_days": len(solar_check["bad_days"])}
    val = fold_support(val, _remember_support(conn, today, timing.get("since")))
    # Grid Rewards-ersättning (#930): egen post i total nytta, aldrig steering_kr och
    # utanför månads-/årstakten (som elstödet) — ersättningen beror på Tibbers händelser,
    # inte på EnergyWizards styrning, och får inte skalas upp som en månadssiffra.
    # Bara bekräftad ersättning finns i bokföringen (grid_rewards.record_compensation).
    try:
        import grid_rewards as _gr
        val = fold_grid_rewards(val, _gr.ledger_total_kr())
    except Exception:
        pass
    # Uppskattningsnivå efter räknade dygn (samma definition överallt: wd, ewapp,
    # telemetri, portal, sajt): under 30 dygn ingen månadssiffra (samlar data),
    # 30–59 dygn uppskattad månadstakt i egna fält, 60+ dygn fast månadsvärde.
    # Styrningen (tajmning + spa) är huvudvärdet; total nytta inkl. solel är separat.
    # Månads- och årstakt räknas EXKL. tillfälligt statligt elstöd (support), annars skalas
    # vinterdagar med elstöd upp som om elstöd betalades ut varje månad året runt.
    days = val["days"] or 0
    # Månads-/årstakt och 30/60-nivåerna räknas på effektiva dygn:
    # partiella dygn som hela drar takten nedåt och låser upp nivåer för
    # tidigt. days (kalenderdygn med data) visas fortfarande som förut.
    eff_days = timing.get("effective_days") or days
    val["effective_days"] = eff_days
    # Perioden takten bygger på, så den kan märkas ärligt: en månadstakt ur
    # nov–dec-dygn är en vintertakt, inte ett årsgenomsnitt. Årstakt visas
    # först vid 365 räknade dygn - vinter × 12 är den mest missvisande siffran.
    if counted:
        months = sorted({(d.year, d.month) for d in counted})
        val["period"] = f"{months[0][0]}-{months[0][1]:02d}..{months[-1][0]}-{months[-1][1]:02d}"
        val["winter_rate"] = eff_days < 365 and all(m in (10, 11, 12, 1, 2, 3) for _y, m in months)
    if eff_days >= 60:
        val["level"] = "fixed"
        val["monthly_kr"] = round(benefit_ex_support_kr * 30.4375 / eff_days, 0)
        val["steering_monthly_kr"] = round(val["steering_kr"] * 30.4375 / eff_days, 0)
        if eff_days >= 365:
            val["yearly_kr"] = round(benefit_ex_support_kr * 365.0 / eff_days, 0)
            val["steering_yearly_kr"] = round(val["steering_kr"] * 365.0 / eff_days, 0)
    elif eff_days >= 30:
        val["level"] = "estimated"
        val["total_monthly_estimated_kr"] = round(benefit_ex_support_kr * 30.4375 / eff_days, 0)
        val["steering_monthly_estimated_kr"] = round(val["steering_kr"] * 30.4375 / eff_days, 0)
    else:
        val["level"] = "collecting"
    # Besparingsflagga (punkt 7): köpta kWh över samma räknade dygn som
    # styrningen. Över 0,75 kr/kWh visas styrningen som intervall.
    val["bought_kwh"] = round(float(timing.get("kwh") or 0), 1)
    suspect = steering_interval(val["steering_kr"], timing.get("kwh"))
    if suspect:
        if eff_days >= 30:
            suspect["monthly_low_kr"] = round(
                suspect["low_kr"] * 30.4375 / eff_days, 0)
            suspect["monthly_high_kr"] = round(
                suspect["high_kr"] * 30.4375 / eff_days, 0)
        val["steering_suspect"] = suspect
    # Pristillägg per hus (planner-lärdom 3): obekräftade tillägg märks
    # obekräftat och total nytta får ett intervall i stället för en
    # exakt siffra. Total nytta märks alltid total nytta, elstöd är
    # uppskattat stöd som egen post - aldrig omärkt besparing.
    try:
        import ew_settings
        import nordpool as _np
        import price_contract
        val = price_contract.attach(val, ew_settings.load(), _np.cost_settings())
    except Exception:
        pass
    _benefit_cache.update(t=now, day=today, val=val)
    return val


def summarize_periods(rows, today, all_rows=None):
    """rows från daily_rows(), today = 'YYYY-MM-DD' i svensk tid.

    today: bara dagens rad (kan saknas tidigt på morgonen). week: de 7 kalenderdagarna
    t.o.m. idag. month: innevarande kalendermånad. Dagar utan data räknas inte som noll-
    besparing, de räknas inte alls (days visar hur många som fanns)."""
    from datetime import date, timedelta
    t = date.fromisoformat(today)
    week_start = (t - timedelta(days=6)).isoformat()
    month_prefix = today[:7]
    rows = sorted(rows or [], key=lambda r: r["day"])
    out = {
        "today": _summary([r for r in rows if r["day"] == today]),
        "week": _summary([r for r in rows if week_start <= r["day"] <= today]),
        "month": _summary([r for r in rows if r["day"].startswith(month_prefix) and r["day"] <= today]),
    }
    if all_rows is not None:                               # sedan start: hela historiken (dict från all_time, eller rader)
        if isinstance(all_rows, dict):
            out["all"] = all_rows
        else:
            ar = sorted(all_rows, key=lambda r: r["day"])
            out["all"] = {**_summary(ar), "since": ar[0]["day"] if ar else None}
    return out


# ---- Pengar per dag och period (Ekonomi-sidan) ---------------------------------------------------------------------
# Köpt och såld el ur minutloggen (net_power + = köp; tidsviktat så gallrad äldre historik summerar rätt), värderad med samma formel som
# motorn (nordpool.sql_buy_cost_expr/sql_sell_income_expr: moms, nätavgift, skatt och påslag enligt inställningarna).
def _money_sql():
    import nordpool
    buy, sell = nordpool.sql_buy_cost_expr("price", "timestamp"), nordpool.sql_sell_income_expr("price", "timestamp")
    return text(local_sql(f"""
        SELECT (timestamp AT TIME ZONE __EW_TIMEZONE__)::date AS d,
               sum(GREATEST(net_power, 0) * ew_w_min) / 60000.0 AS bought_kwh,
               sum(GREATEST(net_power, 0) * {buy} * ew_w_min) / 60000.0 AS cost,
               sum(GREATEST(-net_power, 0) * ew_w_min) / 60000.0 AS sold_kwh,
               sum(GREATEST(-net_power, 0) * {sell} * ew_w_min) / 60000.0 AS income
        FROM {row_weight.weighted_sensor_log("timestamp >= now() - make_interval(days => :days)")}
        WHERE net_power IS NOT NULL AND price IS NOT NULL AND abs(net_power) <= {NET_POWER_CAP_W}
          AND timestamp >= now() - make_interval(days => :days)
        GROUP BY 1 ORDER BY 1"""))


def money_rows(conn, days=40):
    """[{day, bought_kwh, cost, sold_kwh, income, net}] - kostnad och intäkt i landets valuta."""
    return _rows_cached("money", days, None, lambda: _money_rows(conn, days))


def _money_rows(conn, days=40):
    out = []
    for d, bk, cost, sk, inc in conn.execute(_money_sql(), {"days": int(days)}).fetchall():
        bk, cost, sk, inc = (float(x or 0) for x in (bk, cost, sk, inc))
        out.append({"day": d.isoformat(), "bought_kwh": round(bk, 2), "cost": round(cost, 2), "sold_kwh": round(sk, 2),
                    "income": round(inc, 2), "net": round(cost - inc, 2)})
    return out


def price_span(rows, buy_cost=None):
    """Min, medel och max för spotpris och för det man faktiskt betalar.

    rows är (tid, sek_per_kwh). Köpt el på ekonomi-sidan är kostnaden inklusive moms,
    nätavgift och skatt delat på köpta kWh. Högsta spotpriset kan då ligga under det
    snittet (#510). buy använder samma formel som nordpool.full_buy_cost."""
    if buy_cost is None:
        import nordpool
        buy_cost = nordpool.full_buy_cost
    spots, buys = [], []
    for row in rows or []:
        t, p = (row[0], row[1]) if len(row) > 1 else (None, row[0])
        if p is None:
            continue
        spot = float(p)
        spots.append(spot)
        buys.append(float(buy_cost(spot, t)))

    def pack(xs):
        if not xs:
            return {"min": None, "avg": None, "max": None}
        return {"min": min(xs), "avg": sum(xs) / len(xs), "max": max(xs)}

    return {"spot": pack(spots), "buy": pack(buys)}


def _money_total(rows):
    """Summerar dagar som finns. En dag utan pris eller effekt är inte med och blir inte 0."""
    s = {k: round(sum(r[k] for r in rows), 2) for k in ("bought_kwh", "cost", "sold_kwh", "income", "net")}
    s["avg_paid"] = round(s["cost"] / s["bought_kwh"], 3) if s["bought_kwh"] > 0.05 else None
    s["avg_sold"] = round(s["income"] / s["sold_kwh"], 3) if s["sold_kwh"] > 0.05 else None
    # Komplett snittpris: vad varje köpt kWh faktiskt kostade när såld el räknats av.
    # Negativt när såld el gav mer än köpt kostade; None utan köpta kWh (aldrig 0/division med noll).
    s["avg_net"] = round(s["net"] / s["bought_kwh"], 3) if s["bought_kwh"] > 0.05 else None
    s["days"] = len(rows)
    return s


_money_cache = {"t": 0.0, "day": None, "val": None}


def money_all(conn, today):
    """Köpt, såld och netto sedan EnergyWizard startade. Samma formel som Idag/7 dagar/Månad.
    Cachas i tio minuter. Dagar utan pris eller effekt räknas inte som noll."""
    import time as _t
    now = _t.time()
    if _money_cache["val"] is not None and _money_cache["day"] == today and now - _money_cache["t"] < ALL_TTL_S:
        return _money_cache["val"]
    rows = sorted(money_rows(conn, days=4000), key=lambda r: r["day"])
    val = _money_total(rows)
    val["since"] = rows[0]["day"] if rows else None
    _money_cache.update(t=now, day=today, val=val)
    return val


def money_cached():
    """Köpt, såld och netto sedan start ur cachen, aldrig blockerande (None tills bakgrundstråden i cached() har fyllt den)."""
    return _money_cache["val"]


def _empty_money():
    """En period utan rader är tom, inte noll: en månad som saknas ska inte se ut som gratis el."""
    return {"bought_kwh": None, "cost": None, "sold_kwh": None, "income": None, "net": None,
            "avg_paid": None, "avg_sold": None, "avg_net": None, "days": 0}


def _empty_timing():
    return {"saved_kr": None, "kwh": None, "paid_kr": None, "pct": None, "days": 0}


def money_periods(rows, today, all_rows=None):
    """Idag / 7 dagar / innevarande månad, samma perioder som summarize_periods().

    all_rows: hela historiken (dict från money_all, eller rader). Utan den finns ingen period all,
    så anrop som bara har de senaste dagarna ändras inte."""
    from datetime import date, timedelta
    t = date.fromisoformat(today)
    week_start = (t - timedelta(days=6)).isoformat()
    rows = sorted(rows or [], key=lambda r: r["day"])
    out = {"today": _money_total([r for r in rows if r["day"] == today]),
           "week": _money_total([r for r in rows if week_start <= r["day"] <= today]),
           "month": _money_total([r for r in rows if r["day"].startswith(today[:7]) and r["day"] <= today])}
    if all_rows is not None:
        if isinstance(all_rows, dict):
            out["all"] = all_rows
        else:
            ar = sorted(all_rows, key=lambda r: r["day"])
            out["all"] = {**_money_total(ar), "since": ar[0]["day"] if ar else None}
    return out


def _period_keys(start, end, width):
    """Alla månader (width 7) eller år (width 4) från start t.o.m. end, inklusive luckor."""
    keys = []
    if width == 7:
        y, m = start.year, start.month
        while (y, m) <= (end.year, end.month):
            keys.append(f"{y:04d}-{m:02d}")
            m += 1
            if m == 13:
                y, m = y + 1, 1
    else:
        keys = [f"{y:04d}" for y in range(start.year, end.year + 1)]
    return keys


def history_buckets(money_rows, timing_rows, today):
    """Köpt/såld el och sparad tajmning, månad för månad och år för år, från första dagen med data t.o.m. idag.

    En månad eller ett år utan rader får belopp None och days 0. Det är inte samma sak som en period som
    faktiskt summerar till 0. Dagar efter today räknas inte. Saknas all data är listorna tomma."""
    from datetime import date
    if money_rows is None or timing_rows is None:
        return {"months": [], "years": [], "pending": True}          # bakgrundstråden är inte klar än
    today_d = date.fromisoformat(today)

    def kept(rows):
        out = []
        for r in rows or []:
            day = r.get("day")
            if not day or day > today:
                continue
            try:
                date.fromisoformat(day)
            except ValueError:
                continue
            out.append(r)
        return out

    money_rows, timing_rows = kept(money_rows), kept(timing_rows)
    days = [date.fromisoformat(r["day"]) for r in money_rows + timing_rows]
    if not days:
        return {"months": [], "years": []}
    start, end = min(days), today_d

    def pack(width):
        money_by, timing_by = {}, {}
        for r in money_rows:
            money_by.setdefault(r["day"][:width], []).append(r)
        for r in timing_rows:
            timing_by.setdefault(r["day"][:width], []).append(r)
        buckets = []
        for key in _period_keys(start, end, width):
            ms, ts = money_by.get(key) or [], timing_by.get(key) or []
            buckets.append({
                "key": key,
                "money": _money_total(ms) if ms else _empty_money(),
                "timing": _summary(ts) if ts else _empty_timing(),
            })
        return buckets

    return {"months": pack(7), "years": pack(4)}


_hist_cache = {"t": 0.0, "day": None, "money": None, "timing": None}


def history_fill(conn, today, days=4000):
    """Hela historiken för ekonomisidans månader och år. Läser flera sekunder, så den anropas bara från bakgrundstråden i cached()."""
    import time as _t
    money = money_rows(conn, days=days)
    timing = daily_rows(conn, days=days)
    _hist_cache.update(t=_t.time(), day=today, money=money, timing=timing)
    return money, timing


def history_cached():
    """(köpt/sålt-rader, tajmningsrader) ur cachen, aldrig blockerande. (None, None) tills bakgrundstråden har fyllt den."""
    return _hist_cache["money"], _hist_cache["timing"]


# ---- Elstöd i Sparat (#606) ----------------------------------------------------------------------------------------
# Ersättningen är lika många öre per köpt kWh. Skillnaden mot ett vanligt hushåll är därför densamma, och elräkningens
# köpt minus sålt rörs inte. Beloppet läggs på som en egen post. Saknas spotpriset räknas den månaden inte som noll.

_support_cache = {"t": 0.0, "day": None, "val": None}
_support_job = {"running": False}


def _support_now(today):
    from datetime import datetime
    import electricity_support as es
    now = datetime.now(es.STOCKHOLM)
    if now.date().isoformat() == today:
        return now
    return datetime.fromisoformat(today + "T12:00:00").replace(tzinfo=es.STOCKHOLM)


def _support_months(now, since, only_current):
    """Månader t.o.m. now där förslaget finns. En månad som tog slut innan since hoppas över."""
    from datetime import date
    import electricity_support as es
    today = now.astimezone(es.STOCKHOLM).date()
    current = f"{today.year:04d}-{today.month:02d}"
    names = [current] if only_current else list(es.active_rule()["months"])
    since_d = None
    if since:
        try:
            since_d = date.fromisoformat(str(since)[:10])
        except ValueError:
            since_d = None
    out = []
    for name in names:
        if len(name) != 7:
            continue
        try:
            y, m = int(name[:4]), int(name[5:7])
            first = date(y, m, 1)
        except ValueError:
            continue
        nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        if first > today or name > current:
            continue
        if since_d and since_d >= nxt:
            continue
        out.append(name)
    return out


def _support_bounds(month, now):
    """Innevarande månad stannar vid now, samma fönster som uppskattningen på Ekonomisidan. En avslutad månad är hel."""
    from datetime import date, datetime, time, timezone
    import electricity_support as es
    if now.astimezone(es.STOCKHOLM).strftime("%Y-%m") == month:
        return es.month_to_date(now)
    y, m = int(month[:4]), int(month[5:7])
    nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    start = datetime.combine(date(y, m, 1), time.min, es.STOCKHOLM).astimezone(timezone.utc)
    end = datetime.combine(nxt, time.min, es.STOCKHOLM).astimezone(timezone.utc)
    return start, end


def _support_probe(month, now):
    from datetime import date, datetime, time
    import electricity_support as es
    if now.astimezone(es.STOCKHOLM).strftime("%Y-%m") == month:
        return now
    y, m = int(month[:4]), int(month[5:7])
    return datetime.combine(date(y, m, 15), time(12), es.STOCKHOLM)


def support_estimate(conn, settings, now, since=None, average=None, only_current=False):
    """Uppskattat elstöd för köpt el. ``na`` när ingen månad kan gälla.

    Innevarande månad är hittills. En månad utan spotpris eller utan mätning blir None och pending,
    inte noll. ``partial`` betyder att bara innevarande månad efterfrågades, så kr sedan start lämnas tom.
    """
    import math
    import electricity_support as es
    months = []
    for month in _support_months(now, since, only_current):
        try:
            if es.eligible_area(settings, _support_probe(month, now)):
                months.append(month)
        except (TypeError, KeyError, ValueError):
            continue
    if not months:
        return {"na": True}
    avg_fn = average or es.spot_average
    by, pending, kwh_sum, counted = {}, False, 0.0, False
    for month in months:
        start, end = _support_bounds(month, now)
        if end <= start:
            by[month] = None
            pending = True
            continue
        imported = None
        try:
            raw, _cov = es.grid_import(conn, start, end)
            # Coverage (medel pengar): under halva perioden uppmätt är
            # importen för ofullständig för en månadssiffra - väntande,
            # aldrig en underskattad siffra som fakta.
            if raw is not None and _cov is not None and float(_cov) < 0.5:
                raw = None
            imported = None if raw is None else float(raw)
            if imported is None or not math.isfinite(imported):
                imported = None
        except Exception:
            imported = None
            try:
                conn.rollback()
            except Exception:
                pass
        if imported is None:
            by[month] = None
            pending = True
            continue
        try:
            avg = avg_fn(settings.get("area"), start, end)
        except Exception:
            avg = None
        kr = es.estimate_kr(avg, imported)
        by[month] = kr
        if kr is None:
            pending = True
        else:
            counted = True
            kwh_sum += min(max(imported, 0.0), es.active_rule()["cap_kwh"])
    known = [v for v in by.values() if v is not None]
    current = now.astimezone(es.STOCKHOLM).strftime("%Y-%m")
    return {
        "na": False,
        "partial": bool(only_current),
        "kr": None if only_current or not known else round(sum(known), 2),
        "kwh": None if only_current or not counted else round(kwh_sum, 1),
        "month_kr": by.get(current) if current in by else None,
        "pending": pending,
        "by_month": by,
    }


def _store_support(today, est):
    import time as _t
    cur = _support_cache["val"]
    if est.get("partial") and cur and not cur.get("partial") and not cur.get("na") and _support_cache["day"] == today:
        if est.get("month_kr") is not None:
            merged = dict(cur)
            merged["month_kr"] = est["month_kr"]
            by = dict(cur.get("by_month") or {})
            by.update(est.get("by_month") or {})
            merged["by_month"] = by
            _support_cache.update(t=_t.time(), day=today, val=merged)
        return
    _support_cache.update(t=_t.time(), day=today, val=est)


def _support_fresh(today):
    import time as _t
    val = _support_cache["val"]
    if val is None or _support_cache["day"] != today:
        return False
    waiting = val.get("pending") and not val.get("kr") and not val.get("month_kr")
    return _t.time() - _support_cache["t"] < (600 if waiting else ALL_TTL_S)


def read_support(today):
    """Senaste uppskattningen för today, eller None när den saknas, är gammal eller inte gäller."""
    val = _support_cache["val"]
    if not val or val.get("na") or _support_cache["day"] != today:
        return None
    return val


def support_waiting(today, settings, now):
    """Sant när månaden kan ha stöd men siffran inte är hämtad än."""
    if _support_cache["val"] is not None and _support_cache["day"] == today:
        return False
    try:
        import electricity_support as es
        return es.eligible_area(settings, now) is not None
    except Exception:
        return False


def _remember_support(conn, today, since):
    try:
        import nordpool
        est = support_estimate(conn, nordpool.cost_settings(), _support_now(today), since=since)
    except Exception:
        est = {"na": False, "partial": False, "pending": True, "kr": None, "kwh": None, "month_kr": None, "by_month": {}}
    _store_support(today, est)
    return est


def kick_support(engine, settings, now, only_current=True):
    """Hämtar stödet i en tråd. Anropet väntar inte på nätet."""
    import threading
    import electricity_support as es
    today = now.astimezone(es.STOCKHOLM).date().isoformat()
    if _support_fresh(today) or _support_job["running"]:
        return
    _support_job["running"] = True

    def run():
        try:
            with engine.connect() as c:
                est = support_estimate(c, settings, now, only_current=only_current)
            _store_support(today, est)
        except Exception:
            _store_support(today, {"na": False, "partial": True, "pending": True, "kr": None, "kwh": None,
                                   "month_kr": None, "by_month": {}})
        finally:
            _support_job["running"] = False

    threading.Thread(target=run, daemon=True, name="support-savings").start()


def fold_support(benefit, estimate):
    """Egen post i nyttan. Tajmningsposten och det inskickade dictet ändras inte.
    Noll kronor ger ingen rad. Saknas priset markeras perioden som väntande."""
    if not benefit or not estimate or estimate.get("na") or estimate.get("partial"):
        return benefit
    out = dict(benefit)
    out["items"] = [dict(i) for i in (benefit.get("items") or [])]
    out["support_pending"] = bool(estimate.get("pending"))
    kr = estimate.get("kr")
    if kr:
        shown = round(float(kr), 0)
        if shown:
            kwh = estimate.get("kwh")
            out["items"].append({"key": "support", "kr": shown, "kwh": round(float(kwh), 0) if kwh else 0})
            out["total_kr"] = round(sum(i["kr"] for i in out["items"]), 0)
    return out


def periods_with_support(periods, estimate):
    """Månad och sedan start får support_kr. saved_kr är fortfarande bara tajmningen.
    Idag och 7 dagar rörs inte, eftersom stödet är ett månadsbelopp."""
    if not periods or not estimate or estimate.get("na"):
        return periods
    out = dict(periods)
    month_kr = estimate.get("month_kr")
    if month_kr and isinstance(out.get("month"), dict):
        out["month"] = {**out["month"], "support_kr": month_kr}
    if not estimate.get("partial"):
        total = estimate.get("kr")
        if total and isinstance(out.get("all"), dict):
            out["all"] = {**out["all"], "support_kr": total}
    if estimate.get("pending"):
        out["support_pending"] = True
    return out


def history_with_support(history, estimate):
    """Månads- och årsvyerna får stödet på sin tajmningspost. En ofärdig historik lämnas orörd."""
    if not history or history.get("pending") or not estimate or estimate.get("na") or estimate.get("partial"):
        return history
    by = estimate.get("by_month") or {}
    if not by:
        return history

    def add(bucket, keys):
        known = [by[k] for k in keys if k in by and by[k] is not None]
        missing = any(k in by and by[k] is None for k in keys)
        if not known and not missing:
            return bucket
        timing = dict(bucket.get("timing") or {})
        if known:
            timing["support_kr"] = round(sum(known), 2)
        if missing:
            timing["support_pending"] = True
        return {**bucket, "timing": timing}

    out = dict(history)
    out["months"] = [add(b, [b.get("key")]) for b in history.get("months") or []]
    out["years"] = [add(b, [k for k in by if str(k).startswith(str(b.get("key")))]) for b in history.get("years") or []]
    return out


def present_periods(periods, today, settings, now):
    est = read_support(today)
    out = periods_with_support(periods, est)
    if est is None and support_waiting(today, settings, now):
        out = dict(out)
        out["support_pending"] = True
    return out


def present_history(history, today):
    return history_with_support(history, read_support(today))


# ---- Grid Rewards i Sparat (#930) ----------------------------------------------------------------------------------
# Bekräftad ersättning från Tibber är en egen post i total nytta. Den är aldrig
# EnergyWizards styrningsbesparing (steering_kr rörs inte), den ingår inte i
# månads-/årstakten (benefit_ex_support_kr rörs inte, samma behandling som elstödet)
# och tajmning som redan räknats för samma paus är avdragen i bokföringen
# (grid_rewards.record_compensation), så ingen krona räknas två gånger.

def fold_grid_rewards(benefit, credited_kr):
    """Egen post i nyttan. Noll kronor ger ingen rad. Inskickade dictet ändras inte."""
    if not benefit or not credited_kr:
        return benefit
    shown = round(float(credited_kr), 0)
    if not shown:
        return benefit
    out = dict(benefit)
    out["items"] = [dict(i) for i in (benefit.get("items") or [])
                    if i.get("key") != "grid_rewards"]
    out["items"].append({"key": "grid_rewards", "kr": shown, "kwh": 0})
    out["total_kr"] = round(sum(i["kr"] for i in out["items"]), 0)
    return out