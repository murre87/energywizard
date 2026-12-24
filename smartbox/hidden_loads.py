"""hidden_loads.py - hitta dolda laster ur husets egen historik (#1174, säkra delen av #217).

Två insikter, BARA läsning ur sensor_log (fungerar i skuggläge, skriver aldrig
till någon enhet och stänger aldrig av något - en frostskyddskabel får aldrig
pausas automatiskt):

1. Kliv mot utetemperatur: förbrukningen hoppar upp vid en viss utetemperatur
   (t.ex. +1,1 kW under -1 °C, en värmekabel). Modellen är
   effekt = a + b*utetemperatur + kliv*(temp < tröskel), så en jämn
   uppvärmningslutning (b) inte misstas för ett kliv. Robust passning
   (två varv med trimning av avvikare) på nattimmar, där huset är lugnast.
2. Alltid-på-last / standby: lägsta stadiga nattförbrukning (nattminimum per
   natt, median över senaste nätterna) med varning om den stiger tydligt
   (trasig kyl, glömd värmare). Det är den säkra standby-insikten ur #217:
   visa och varna, aldrig stänga av okända laster, aldrig lås/larm/garage.

Kända laster (kompressor, spa, elbil) dras bort när effekten är känd.
Värmepumpens el tas från compressor_power_w när den mäts, annars från
lastnedbrytningens pump_w (samma siffra som Just nu). Saknas båda och
pumpen går, räknas timmen inte som standby - annars blev nattminimum
uppvärmningen (#1222: 2 404 W och 21 055 kWh/år). Husbatteriet dras
INTE bort här: husförbrukningen är redan sol + nät - batteri (#1188), så
batteriladdning är redan utanför huset och ett andra avdrag gav falskt låg
(negativ) nattlast på hus som laddar batteriet på natten.
Kända laster dras bort så klivet inte bara är värmepumpen. Årskostnad
räknas med husets verkliga
köpkostnad per kWh (full_buy_cost via pris_fn) under de timmar klivet är på;
saknas pris för merparten visas kWh utan pengar - aldrig en gissad siffra.
Täckning (dygn, timmar, andel med pris) följer alltid med siffrorna.

Användaren kan namnge eller avfärda en insikt; det sparas lokalt i
overrides-tabellen (device='hidden_loads_user') och styr ingenting.
"""

import json
import math
from datetime import datetime, timedelta

DEVICE = "hidden_loads_user"
NIGHT_HOURS = (22, 23, 0, 1, 2, 3, 4, 5)     # klivdetektering: lugna timmar
FLOOR_HOURS = (0, 1, 2, 3, 4)                # alltid-på: nattminimum
MIN_STEP_W = 150.0
MIN_SIDE_HOURS = 40
MIN_SIDE_DAYS = 10
MAX_HISTORY_DAYS = 400
PUMP_IDLE_W = 50.0
PUMP_IDLE_HEAT_KW = 0.1


def _fin(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _percentile(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    i = min(len(xs) - 1, max(0, round(q * (len(xs) - 1))))
    return xs[i]


def _solve3(a, b):
    """Lös 3x3 (Gauss) eller None om singulär."""
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(3):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    return [m[i][3] / m[i][i] for i in range(3)]


def _fit(points, threshold):
    """OLS y=a+b*t+kliv*(t<threshold), två varv med trimning >3*MAD.

    points: [(temp, watt)]. Returnerar (a, b, kliv, sse, n_used, sigma) eller None.
    threshold=None ger modellen utan kliv (jämförelse)."""
    pts = list(points)
    result = None
    for _ in range(2):
        if len(pts) < 30:
            return None
        rows = [(1.0, t, 1.0 if (threshold is not None and t < threshold) else 0.0, y)
                for t, y in pts]
        if threshold is None:
            rows = [(r[0], r[1], 0.0, r[3]) for r in rows]
        ata = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
        atb = [sum(r[i] * r[3] for r in rows) for i in range(3)]
        if threshold is None:
            ata[2][2] = 1.0
        coef = _solve3(ata, atb)
        if coef is None:
            return None
        resid = [(y - (coef[0] + coef[1] * t + coef[2] * (1.0 if (threshold is not None and t < threshold) else 0.0)), (t, y))
                 for t, y in pts]
        sse = sum(r * r for r, _ in resid)
        sigma = math.sqrt(sse / max(1, len(pts) - 3))
        result = (coef[0], coef[1], coef[2] if threshold is not None else 0.0, sse, len(pts), sigma)
        mad = _median([abs(r) for r, _ in resid]) or 0.0
        cut = max(3 * 1.4826 * mad, 1.0)
        kept = [p for r, p in resid if abs(r) <= cut]
        if len(kept) == len(pts) or len(kept) < 30:
            break
        pts = kept
    return result


def detect_step(hours):
    """Kliv i nattförbrukning mot utetemperatur, eller None.

    hours: [{t: datetime, residual_w, outdoor_c}] (redan kända laster bortdragna).
    Ärliga krav: minst MIN_SIDE_HOURS timmar och MIN_SIDE_DAYS dygn på varje
    sida om tröskeln, kliv >= MIN_STEP_W och kliv/osäkerhet >= 4 (osäkerheten
    dubblas för autokorrelation mellan timmar)."""
    pts, days_below, days_above = [], {}, {}
    night = []
    for h in hours:
        t, y, temp = h.get("t"), _fin(h.get("residual_w")), _fin(h.get("outdoor_c"))
        if t is None or y is None or temp is None:
            continue
        if not (-40 <= temp <= 40) or not (-500 <= y <= 30000):
            continue
        if t.hour not in NIGHT_HOURS:
            continue
        night.append((t, temp, y))
    if len(night) < 2 * MIN_SIDE_HOURS:
        return None
    base = _fit([(temp, y) for _, temp, y in night], None)
    if base is None:
        return None
    best = None
    cand = -12.0
    while cand <= 8.0:
        below = [(t, temp, y) for t, temp, y in night if temp < cand]
        above = [(t, temp, y) for t, temp, y in night if temp >= cand]
        if (len(below) >= MIN_SIDE_HOURS and len(above) >= MIN_SIDE_HOURS
                and len({t.date() for t, _, _ in below}) >= MIN_SIDE_DAYS
                and len({t.date() for t, _, _ in above}) >= MIN_SIDE_DAYS
                and max(temp for _, temp, _ in above) - cand >= 2
                and cand - min(temp for _, temp, _ in below) >= 2):
            fit = _fit([(temp, y) for _, temp, y in night], cand)
            if fit and fit[2] >= MIN_STEP_W:
                # Standardfel för klivet, dubblat: timmar intill varandra är inte oberoende.
                se = 2 * fit[5] * math.sqrt(1.0 / len(below) + 1.0 / len(above))
                score = fit[2] / se if se > 0 else 0.0
                mse = fit[3] / max(1, fit[4])   # trimmat SSE jämförs per punkt, inte totalt
                if score >= 4 and (best is None or mse < best["sse"]):
                    best = {"threshold_c": cand, "step_w": fit[2], "slope_w_per_c": fit[1],
                            "sse": mse, "sigma_w": fit[5], "se_w": se, "score": score,
                            "hours_below": len(below), "hours_above": len(above),
                            "days_below": len({t.date() for t, _, _ in below}),
                            "days_above": len({t.date() for t, _, _ in above})}
        cand += 0.5
    if best is None:
        return None
    # Modellen med kliv ska förklara märkbart mer än bara lutningen.
    if best["sse"] > 0.92 * (base[3] / max(1, base[4])):
        return None
    best.pop("sse")
    return best


def _pump_electrical_w(comp_w, breakdown_pump_w):
    """Värmepumpens el i W, eller None om den här timmen saknar siffra.

    Uppmätt compressor_power_w går före. Annars lastnedbrytningens pump_w
    när den är över tomgång - 0 där betyder både avstängd pump och okänd
    effekt, så noll räcker inte som bevis."""
    measured = _fin(comp_w)
    if measured is not None:
        return max(0.0, measured)
    estimated = _fin(breakdown_pump_w)
    if estimated is not None and estimated > PUMP_IDLE_W:
        return estimated
    return None


def _pump_idle(comp_w, running, heat_kw):
    """True när pumpen den här timmen är känd av eller i tomgång."""
    measured = _fin(comp_w)
    if measured is not None and measured <= PUMP_IDLE_W:
        return True
    run = _fin(running)
    if run is not None and run < 0.5:
        return True
    heat = _fin(heat_kw)
    if heat is not None and heat <= PUMP_IDLE_HEAT_KW:
        return True
    return False


def _pump_active(running, heat_kw, pump_w):
    if pump_w is not None and pump_w > PUMP_IDLE_W:
        return True
    run = _fin(running)
    if run is not None and run >= 0.5:
        return True
    heat = _fin(heat_kw)
    if heat is not None and heat > PUMP_IDLE_HEAT_KW:
        return True
    return False


def always_on(hours):
    """Alltid-på-last ur nattminimum, eller None om för få nätter.

    Per natt (00-04 lokal tid) 20:e percentilen av residualen, median över
    senaste 30 nätterna. Stigande-varning: median senaste 14 nätterna mot
    14 nätterna före, minst +50 W och +20 %. Timmar där värmepumpen går
    utan känd eleffekt hoppas över (#1222)."""
    nights = {}
    for h in hours:
        if h.get("pump_unknown"):
            continue
        t, y = h.get("t"), _fin(h.get("residual_w"))
        if t is None or y is None or t.hour not in FLOOR_HOURS or not (-500 <= y <= 30000):
            continue
        nights.setdefault(t.date(), []).append(y)
    floors = [(d, _percentile(v, 0.2)) for d, v in sorted(nights.items()) if len(v) >= 4]
    floors = [(d, max(0.0, f)) for d, f in floors if f is not None]
    if len(floors) < 7:
        return None
    recent = floors[-30:]
    level = _median([f for _, f in recent])
    out = {"w": level, "nights": len(recent), "first_night": str(recent[0][0]),
           "last_night": str(recent[-1][0]), "rising": False,
           "recent_w": None, "earlier_w": None}
    if len(floors) >= 20:
        last14 = _median([f for _, f in floors[-14:]])
        prev14 = _median([f for _, f in floors[-28:-14]]) if len(floors) >= 28 else \
            _median([f for _, f in floors[:-14]])
        if last14 is not None and prev14 is not None:
            out["recent_w"], out["earlier_w"] = last14, prev14
            out["rising"] = (last14 - prev14 >= 50) and (prev14 <= 0 or last14 >= 1.2 * prev14)
    return out


def _money(hours, predicate, kwh_per_hour):
    """(kwh, pengar eller None, prisandel) för timmar där predicate(h) gäller.

    Pengar bara om minst hälften av timmarna har verkligt pris; annars None
    (aldrig gissat). kwh_per_hour(h) ger kWh den timmen."""
    kwh = money = priced_kwh = 0.0
    n = priced = 0
    for h in hours:
        if not predicate(h):
            continue
        e = kwh_per_hour(h)
        if e is None:
            continue
        n += 1
        kwh += e
        price = _fin(h.get("price"))
        if price is not None:
            priced += 1
            priced_kwh += e
            money += e * price
    share = priced / n if n else 0.0
    if not n or share < 0.5 or priced_kwh <= 0:
        return kwh, None, share
    # Skala upp till hela energin med de prissatta timmarnas snittpris.
    return kwh, money * kwh / priced_kwh, share


def analyze(hours, now=None):
    """Hela insikten ur timrader [{t, residual_w, house_w, outdoor_c, price}].

    price = husets verkliga köpkostnad per kWh den timmen (eller None).
    Returnerar alltid en ärlig struktur, även utan historik (state)."""
    hours = [h for h in hours if h.get("t") is not None]
    hours.sort(key=lambda h: h["t"])
    usable = [h for h in hours if _fin(h.get("residual_w")) is not None
              and not h.get("pump_unknown")]
    unknown_pump_hours = sum(1 for h in hours if h.get("pump_unknown"))
    days = len({h["t"].date() for h in usable})
    span_days = ((usable[-1]["t"] - usable[0]["t"]).days + 1) if usable else 0
    out = {"state": "ok" if usable else "no_data",
           "coverage": {"hours": len(usable), "days": days, "span_days": span_days,
                        "from": usable[0]["t"].isoformat() if usable else None,
                        "to": usable[-1]["t"].isoformat() if usable else None},
           "step": None, "always_on": None}
    if unknown_pump_hours:
        out["always_on_reason"] = "pump_unknown"
    if not usable:
        if unknown_pump_hours:
            out["state"] = "collecting"
        return out

    step = detect_step(usable)
    if step:
        thr = step["threshold_c"]
        below = lambda h: _fin(h.get("outdoor_c")) is not None and h["outdoor_c"] < thr
        outdoor_hours = [h for h in hours if _fin(h.get("outdoor_c")) is not None]
        share_below = (sum(1 for h in outdoor_hours if below(h)) / len(outdoor_hours)
                       if outdoor_hours else 0.0)
        obs_kwh, obs_money, price_share = _money(
            hours, below, lambda h: step["step_w"] / 1000.0)
        # Årsuppskattning: andelen timmar under tröskeln i observerad period
        # projicerad på ett år. Kort täckning märks, siffran kallas uppskattning.
        est_hours_year = 8760 * share_below
        est_kwh = step["step_w"] / 1000.0 * est_hours_year
        avg_price = (obs_money / obs_kwh) if (obs_money is not None and obs_kwh > 0) else None
        step.update({
            "step_w": round(step["step_w"]), "uncertainty_w": round(2 * step["se_w"]),
            "slope_w_per_c": round(step["slope_w_per_c"], 1),
            "sigma_w": round(step["sigma_w"]), "score": round(min(step["score"], 999), 1),
            "observed_hours_below": round(obs_kwh * 1000 / step["step_w"]) if step["step_w"] else 0,
            "observed_kwh": round(obs_kwh), "observed_money": _round_money(obs_money),
            "est_hours_per_year": round(est_hours_year), "est_kwh_per_year": round(est_kwh),
            "est_money_per_year": _round_money(est_kwh * avg_price) if avg_price is not None else None,
            "price_share": round(price_share, 2),
            "annualized_from_days": span_days,
        })
        step.pop("se_w")
        out["step"] = step

    ao = always_on(usable)
    if ao:
        kwh_year = ao["w"] / 1000.0 * 8760
        _, money_year, price_share = _money(hours, lambda h: True,
                                            lambda h: ao["w"] / 1000.0 * 8760 / max(1, len(hours)))
        ao.update({"w": round(ao["w"]), "kwh_per_year": round(kwh_year),
                   "money_per_year": _round_money(money_year),
                   "price_share": round(price_share, 2),
                   "recent_w": round(ao["recent_w"]) if ao["recent_w"] is not None else None,
                   "earlier_w": round(ao["earlier_w"]) if ao["earlier_w"] is not None else None})
        out["always_on"] = ao
        out.pop("always_on_reason", None)
    elif unknown_pump_hours:
        out["always_on_reason"] = "pump_unknown"
    if out["step"] is None and out["always_on"] is None:
        out["state"] = "collecting"
    return out


def _round_money(v):
    return round(v) if v is not None and math.isfinite(v) else None


# ---- användarens namn/avfärdande (lokalt, styr ingenting) ----

def sanitize_marks(raw):
    """{step:{name,dismissed,threshold_c}, always_on:{name,dismissed}} ur JSON/sträng."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        data = None
    out = {}
    if not isinstance(data, dict):
        return out
    for key in ("step", "always_on"):
        item = data.get(key)
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        name = "".join(c for c in str(name) if c.isprintable()).strip()[:60] if name else ""
        mark = {"name": name, "dismissed": item.get("dismissed") is True}
        if key == "step":
            mark["threshold_c"] = _fin(item.get("threshold_c"))
        if name or mark["dismissed"]:
            out[key] = mark
    return out


def apply_marks(result, marks):
    """Lägg användarens namn/avfärdande på insikterna. Avfärdat kliv gäller
    bara samma tröskel (±1 °C) - ett nytt kliv på annan temperatur visas igen."""
    marks = sanitize_marks(marks)
    result = dict(result)
    result["marks"] = marks
    for key in ("step", "always_on"):
        insight = result.get(key)
        if not insight:
            continue
        insight = dict(insight)
        mark = marks.get(key) or {}
        same = True
        if key == "step" and mark.get("threshold_c") is not None:
            same = abs(mark["threshold_c"] - insight["threshold_c"]) <= 1.0
        insight["name"] = mark.get("name", "") if same else ""
        insight["dismissed"] = bool(mark.get("dismissed")) and same
        result[key] = insight
    return result


# ---- historik ur sensor_log (bara läsning) ----

_HOUSE = ("COALESCE(house_consumption_w, net_power + COALESCE(pv_power_w, 0)"
          " - COALESCE(battery_power_w, 0))")


_HOUR_SELECT = f"""
        SELECT date_bin('1 hour', timestamp, TIMESTAMPTZ '2000-01-01') AS h,
               avg({_HOUSE}), avg(outdoor_temp), avg(price),
               avg(compressor_power_w), avg(spa_power_w),
               avg(COALESCE(ev_power_kw, 0) + COALESCE(ev_carport_power_kw, 0)),
               count(*),
               avg(compressor_running), avg(compressor_power_kw)
        FROM sensor_log
        WHERE timestamp >= :start AND timestamp <= :now
          AND ({_HOUSE}) IS NOT NULL
        GROUP BY 1"""


def _load_hour_rows(conn, start, now):
    """Timrader, med lastnedbrytningens pump_w när tabellen finns."""
    from sqlalchemy import text
    params = {"start": start, "now": now}
    # to_regclass misslyckas inte, så en saknad tabell rullar inte tillbaka
    # anroparens transaktion (temp-tabeller i testerna).
    has_breakdown = conn.execute(text("SELECT to_regclass('load_breakdown')")).scalar()
    if has_breakdown:
        return conn.execute(text(f"""
            WITH hours AS ({_HOUR_SELECT}),
            brk AS (
                SELECT date_bin('1 hour', timestamp, TIMESTAMPTZ '2000-01-01') AS h,
                       avg(pump_w) AS pump_w
                FROM load_breakdown
                WHERE timestamp >= :start AND timestamp <= :now
                GROUP BY 1
            )
            SELECT hours.*, brk.pump_w
            FROM hours LEFT JOIN brk USING (h)
            ORDER BY 1"""), params).fetchall()
    return conn.execute(text(_HOUR_SELECT + " ORDER BY 1"), params).fetchall()


def load_hours(conn, now=None, days=MAX_HISTORY_DAYS, price_fn=None):
    """Timmedelvärden ur sensor_log. price_fn(spot, t) -> verklig köpkostnad/kWh.

    Residual = hus minus kända laster den timmen (värmepumpens el, spa,
    elbil). Värmepumpen tas från compressor_power_w, annars från
    lastnedbrytningens pump_w. Går pumpen utan känd eleffekt märks timmen
    pump_unknown så nattminimum inte blir uppvärmningen (#1222). Batteriet
    ingår inte: _HOUSE är sol + nät - batteri, så laddning och urladdning
    är redan utanför husförbrukningen (#1188). Saknas en mätning av spa
    eller elbil dras den inte bort - robusta passningen och nattimmarna
    bär resten, och täckningen redovisas."""
    now = now or datetime.now().astimezone()
    rows = _load_hour_rows(conn, now - timedelta(days=days), now)
    parsed = []
    pump_seen = False
    for row in rows:
        h, house, outdoor, spot, comp, spa, ev_kw, _n = row[:8]
        running = row[8] if len(row) > 8 else None
        heat_kw = row[9] if len(row) > 9 else None
        brk_pump = row[10] if len(row) > 10 else None
        house_w = _fin(house)
        if house_w is None:
            continue
        pump_w = _pump_electrical_w(comp, brk_pump)
        if (pump_w is not None or _fin(comp) is not None
                or _fin(running) is not None or _fin(heat_kw) is not None
                or (_fin(brk_pump) is not None and _fin(brk_pump) > 0)):
            pump_seen = True
        parsed.append((h, house_w, outdoor, spot, spa, ev_kw, pump_w,
                       comp, running, heat_kw, brk_pump))
    hours = []
    for h, house_w, outdoor, spot, spa, ev_kw, pump_w, comp, running, heat_kw, brk_pump in parsed:
        pump_unknown = False
        if pump_w is None:
            if _pump_idle(comp, running, heat_kw):
                pump_w = 0.0
            elif pump_seen and (_pump_active(running, heat_kw, _fin(brk_pump))
                                or (_fin(running) is None and _fin(heat_kw) is None
                                    and _fin(comp) is None)):
                pump_unknown = True
                pump_w = 0.0
            else:
                pump_w = 0.0
        known = pump_w if pump_w > 0 else 0.0
        known += sum(v for v in (_fin(spa),
                                 (_fin(ev_kw) or 0) * 1000 if _fin(ev_kw) else None)
                     if v is not None and v > 0)
        price = None
        if price_fn is not None and _fin(spot) is not None:
            try:
                price = _fin(price_fn(float(spot), h))
            except Exception:
                price = None
        hours.append({"t": h, "house_w": house_w, "residual_w": house_w - known,
                      "outdoor_c": _fin(outdoor), "price": price,
                      "pump_unknown": pump_unknown})
    return hours


def read_marks(conn):
    from sqlalchemy import text
    try:
        row = conn.execute(text("SELECT mode FROM overrides WHERE device = :d"),
                           {"d": DEVICE}).fetchone()
    except Exception:
        conn.rollback()
        return {}
    return sanitize_marks(row[0]) if row else {}


def write_marks(conn, marks):
    from sqlalchemy import text
    clean = sanitize_marks(marks)
    try:
        _write_marks(conn, clean)
    except Exception:
        conn.rollback()
        conn.execute(text("CREATE TABLE IF NOT EXISTS overrides "
                          "(device TEXT PRIMARY KEY, mode TEXT, updated_at TIMESTAMPTZ)"))
        _write_marks(conn, clean)
    return clean


def _write_marks(conn, clean):
    from sqlalchemy import text
    conn.execute(text(
        "INSERT INTO overrides (device, mode, updated_at) VALUES (:d, :m, NOW()) "
        "ON CONFLICT (device) DO UPDATE SET mode = EXCLUDED.mode, updated_at = NOW()"),
        {"d": DEVICE, "m": json.dumps(clean, ensure_ascii=False)})


def payload(conn, now=None, tz=None, price_fn=None):
    """Insiktskortets data. Timmar konverteras till husets lokala tid så
    nattimmarna är natt där huset står. Fel i historiken = ärlig 'unavailable',
    aldrig påhittade siffror."""
    try:
        hours = load_hours(conn, now=now, price_fn=price_fn)
        marks = read_marks(conn)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": True, "state": "unavailable", "step": None, "always_on": None,
                "coverage": {"hours": 0, "days": 0, "span_days": 0, "from": None, "to": None},
                "marks": {}}
    if tz is not None:
        for h in hours:
            h["t"] = h["t"].astimezone(tz)
    result = analyze(hours, now=now)
    result = apply_marks(result, marks)
    result["ok"] = True
    return result
