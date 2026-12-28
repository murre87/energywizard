"""Årets elförbrukning (#603).

Energin räknas på samma sätt som historiken: varje effektsampel gånger tiden till nästa
sampel, högst fem minuter, så ett avbrott inte blir timmar på samma effekt. En månad
utan sampel saknas. Den räknas inte som noll.

Prognosen för resten av året jämför årets färdiga månader med samma månader tidigare år.
Varje tidigare år ger ett utfall. Lägsta och högsta är spannet. Saknas en månad i ett
tidigare år hoppas det året över, i stället för att saknaden blir noll.

Månader inskrivna från fakturorna fyller tiden innan mätningen. Ett ifyllt fält går före
mätningen. En tom cell lämnar mätningen orörd och blir inte noll. Prognosen är uppskattningen.

Köpt el och kostnad per del (elbil, värmepump, spabad, varmvatten, övrigt) följer samma
minuter: den minutens andel av husets el som köptes, gånger vad en köpt kWh kostade då.
En minut utan pris lämnar kostnaden tom. Pris noll är ett riktigt pris. Varmvatten kommer
från sin egen mätare och tas ur övrigt, så det inte räknas två gånger.
"""
import csv
import io
import re
import threading
import time
from datetime import datetime, timedelta

from sqlalchemy import text

from local_sql import local_sql

from energy_history import SWE, _HOUSE, _OK

_DT = "LEAST(COALESCE(EXTRACT(EPOCH FROM lead(timestamp) OVER (ORDER BY timestamp) - timestamp), 60), 300)"
_MONTH = "date_trunc('month', timestamp AT TIME ZONE __EW_TIMEZONE__)"      # installationens tidszon (local_sql), inte en fast
_PARTS = ("ev", "pump", "spa", "other")
CSV_COLUMNS = ["manad", "anvant_kwh", "kopt_kwh", "elbil_kwh", "varmepump_kwh", "varmvatten_kwh", "spabad_kwh", "ovrigt_kwh"]
_REQUIRED = CSV_COLUMNS[:3]
_OPTIONAL = CSV_COLUMNS[3:]
_PART_COLUMNS = {"elbil_kwh": "ev", "varmepump_kwh": "pump", "spabad_kwh": "spa", "ovrigt_kwh": "other"}
MAX_HISTORY = 600
_MAX_KWH = 100_000
_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_ALIASES = {
    "month": "manad", "månad": "manad",
    "använt_kwh": "anvant_kwh", "anvand_kwh": "anvant_kwh", "förbrukning_kwh": "anvant_kwh", "forbrukning_kwh": "anvant_kwh",
    "köpt_kwh": "kopt_kwh",
    "ev_kwh": "elbil_kwh", "elbil": "elbil_kwh",
    "värmepump_kwh": "varmepump_kwh", "pump_kwh": "varmepump_kwh",
    "varmvatten": "varmvatten_kwh", "hot_water_kwh": "varmvatten_kwh",
    "spa_kwh": "spabad_kwh", "spabad": "spabad_kwh",
    "övrigt_kwh": "ovrigt_kwh", "other_kwh": "ovrigt_kwh", "ovrigt": "ovrigt_kwh",
}
_COST_PARTS = ("ev", "pump", "spa", "hot_water", "other")
_KNOWN = 0.95


def _kwh(value):
    if value is None:
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return round(number, 1)


def _cell_number(raw):
    """Tom cell är None. Ogiltig text är False, så den inte blir noll."""
    if raw is None:
        return None
    text_in = str(raw).strip().replace("\xa0", "").replace(" ", "").replace("−", "-")
    if not text_in:
        return None
    if text_in.count(",") == 1 and "." not in text_in:
        text_in = text_in.replace(",", ".")
    try:
        return float(text_in)
    except ValueError:
        return False


def _stored_rows(history):
    """Rader som kan läggas in. Trasiga rader och tomma fält hoppas över."""
    out = []
    for row in history or []:
        if not isinstance(row, dict):
            continue
        month = str(row.get("manad") or "").strip()
        if not _MONTH_RE.match(month):
            continue
        item = {"manad": month}
        for column in CSV_COLUMNS[1:]:
            if column not in row or row[column] is None or row[column] is False:
                continue
            number = _kwh(row[column])
            if number is None or number < 0 or number > _MAX_KWH:
                continue
            item[column] = number
        if len(item) > 1:
            out.append(item)
    return out


def parse_history_csv(text_in):
    """CSV-text (semikolon, komma eller tabb; decimalkomma går bra) -> (rader, fel).

    Rubrikerna avgör kolumnerna. manad, anvant_kwh och kopt_kwh måste finnas som rubriker.
    En tom cell lämnas ute och blir inte noll. Minst ett tal krävs på raden. Felaktiga rader
    tas inte med, och felet nämner radnumret.
    """
    text_in = (text_in or "").lstrip("\ufeff")
    lines = [ln for ln in text_in.splitlines() if ln.strip()]
    if not lines:
        return [], ["Filen är tom"]
    head = lines[0]
    delim = max((";", "\t", ","), key=head.count)
    if head.count(delim) == 0:
        return [], ["Hittar inga kolumner. Använd mallens rubriker, åtskilda med semikolon"]
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)
    header = [_ALIASES.get(name.strip().lower(), name.strip().lower()) for name in next(reader)]
    missing = [column for column in _REQUIRED if column not in header]
    if missing:
        return [], ["Saknar kolumn: " + ", ".join(missing)]
    known = [column for column in CSV_COLUMNS if column in header]
    rows, errors, seen = [], [], set()
    for number, cells in enumerate(reader, start=2):
        record = dict(zip(header, cells))
        month = (record.get("manad") or "").strip()
        if not _MONTH_RE.match(month):
            errors.append(f"Rad {number}: månaden '{month}' ska skrivas ÅÅÅÅ-MM, t.ex. 2024-01")
            continue
        values, bad = {}, None
        for column in known:
            if column == "manad":
                continue
            parsed = _cell_number(record.get(column))
            if parsed is False or (parsed is not None and (parsed < 0 or parsed > _MAX_KWH)):
                bad = column
                break
            if parsed is not None:
                values[column] = round(parsed, 1)
        if bad:
            errors.append(f"Rad {number} ({month}): '{bad}' ska vara noll eller mer, högst {_MAX_KWH:g} kWh")
            continue
        if not values:
            errors.append(f"Rad {number} ({month}): skriv minst ett tal. En tom cell lämnas tom, den blir inte noll")
            continue
        part_sum = sum(values[column] for column in _OPTIONAL if column in values)
        if "anvant_kwh" in values and part_sum > values["anvant_kwh"] * 1.02 + 1:
            errors.append(
                f"Rad {number} ({month}): delarna ({part_sum:g} kWh) är mer än använd el ({values['anvant_kwh']:g} kWh)")
            continue
        if month in seen:
            errors.append(f"Rad {number}: månaden {month} finns två gånger, den sista gäller")
        seen.add(month)
        rows = [row for row in rows if row["manad"] != month]
        rows.append({"manad": month, **values})
    rows.sort(key=lambda row: row["manad"])
    return rows, errors


def forecast_span(monthly, year, now):
    """Spann för hela årets förbrukning (kWh), eller None när underlaget inte räcker.

    monthly: {(år, månad): kWh} för månader som har mätning. now avgör vilken månad som
    fortfarande pågår. Skalan tas från de färdiga månader som finns både i år och i det
    tidigare året. En månad som saknas i det tidigare året gör att det året hoppas över,
    så saknaden inte blir noll. Den pågående månadens återstod är det som fattas upp till
    den skalade helamånaden, aldrig ett negativt tillägg.
    """
    now = now.astimezone(SWE)
    if now.year != year or (year, now.month) not in monthly:
        return None
    completed = [month for month in range(1, now.month) if (year, month) in monthly]
    if not completed:
        return None
    future = list(range(now.month + 1, 13))
    measured_current = monthly[(year, now.month)]
    measured_completed = sum(monthly[(year, month)] for month in completed)
    estimates = []
    for prior in sorted({y for (y, _month) in monthly if y < year}):
        if any((prior, month) not in monthly for month in completed + future):
            continue
        prior_completed = sum(monthly[(prior, month)] for month in completed)
        if prior_completed <= 0:
            continue
        scale = measured_completed / prior_completed
        prior_future = sum(monthly[(prior, month)] for month in future)
        prior_current = monthly.get((prior, now.month))
        rest = 0.0 if prior_current is None else max(0.0, prior_current * scale - measured_current)
        estimates.append(measured_completed + measured_current + prior_future * scale + rest)
    if not estimates:
        return None
    return {"low": round(min(estimates), 1), "high": round(max(estimates), 1), "years": len(estimates)}


def winters(monthly, year, sources=None):
    """November–mars som slutar i year och året innan. En saknad månad är null."""
    sources = sources or {}
    out = []
    for end_year in (year, year - 1):
        keys = ((end_year - 1, 11), (end_year - 1, 12), (end_year, 1), (end_year, 2), (end_year, 3))
        months = [{"year": y, "month": m, "used_kwh": _kwh(monthly.get((y, m))), "source": sources.get((y, m))}
                  for y, m in keys]
        if any(item["used_kwh"] is not None for item in months):
            out.append({"label": f"{end_year - 1}/{end_year % 100:02d}", "months": months})
    return out


def _measured_before(used, bought, part_maps):
    found = {}
    keys = set(used) | set(bought)
    for name in _PARTS:
        keys |= set(part_maps[name])
    for key in keys:
        names = set()
        if key in used:
            names.add("used")
        if key in bought:
            names.add("bought")
        for name in _PARTS:
            if key in part_maps[name]:
                names.add(name)
        found[key] = names
    return found


def _overlay_history(used, bought, part_maps, history, hot=None):
    """Ifyllda fält skriver över mätningen. Tomma fält rör den inte. Varmvatten finns bara inskrivet."""
    hot = {} if hot is None else hot
    touched = {}
    for row in _stored_rows(history):
        year_text, month_text = row["manad"].split("-")
        key = (int(year_text), int(month_text))
        entered = touched.setdefault(key, set())
        if "anvant_kwh" in row:
            used[key] = row["anvant_kwh"]
            entered.add("used")
        if "kopt_kwh" in row:
            bought[key] = row["kopt_kwh"]
            entered.add("bought")
        for column, name in _PART_COLUMNS.items():
            if column in row:
                part_maps[name][key] = row[column]
                entered.add(name)
        if "varmvatten_kwh" in row:
            hot[key] = row["varmvatten_kwh"]
            entered.add("hot_water")
    return hot, touched


def _source(measured, entered):
    if measured and entered:
        return "mixed"
    if entered:
        return "entered"
    if measured:
        return "measured"
    return None


def split_hot_water(other_w, hot_w):
    """Varmvatten med egen mätare tas ur övrigt. Saknas mätvärdet lämnas övrigt orört.
    Övrigt går inte under noll. Visar mätaren mer än övrigt syns det ändå, så effekten inte försvinner."""
    if hot_w is None:
        return other_w, None
    hot = max(0.0, float(hot_w))
    if other_w is None:
        return None, hot
    return max(0.0, float(other_w) - hot), hot


def grid_fraction(used_w, bought_w):
    """Andel av den minuten som köptes. Köpt el över husets användning blir inte mer än hela."""
    used = 0.0 if used_w is None else max(0.0, float(used_w))
    bought = 0.0 if bought_w is None else max(0.0, float(bought_w))
    if used <= 0 or bought <= 0:
        return 0.0
    return min(1.0, bought / used)


def finish_part(ws, known_ws, bought_ws, cost, unpriced_ws, seen):
    """Wattsekunder till kWh, köpt kWh och kr. Saknas delen är svaret None, inte noll.
    Köpt el och kostnad kräver att nästan hela energin har en sensorad. En minut som
    köpte el utan pris lämnar kostnaden tom. Pris noll ger kostnaden noll."""
    if not seen:
        return None
    ws = float(ws or 0)
    kwh = round(ws / 3.6e6, 1)
    if ws <= 0:
        return {"kwh": 0.0, "bought_kwh": 0.0, "cost_kr": 0.0}
    if float(known_ws or 0) < _KNOWN * ws:
        return {"kwh": kwh, "bought_kwh": None, "cost_kr": None}
    bought = round((float(bought_ws or 0) + float(unpriced_ws or 0)) / 3.6e6, 1)
    if float(unpriced_ws or 0) > 0:
        return {"kwh": kwh, "bought_kwh": bought, "cost_kr": None}
    return {"kwh": kwh, "bought_kwh": bought, "cost_kr": round(float(cost or 0) / 3.6e6, 2)}


def value_samples(samples):
    """Minuter till månadens köpta el och kostnad per del.

    Varje sampel: month (år, månad), dt i sekunder, used_w, bought_w, price (kr/kWh eller
    None), sensor (True när en sensorad finns), ev, pump, spa, other, hot_water. Effekt
    None betyder att delen inte mättes den minuten."""
    buckets = {}
    for sample in samples:
        dt = float(sample.get("dt") or 0)
        if dt <= 0:
            continue
        other, hot = split_hot_water(sample.get("other"), sample.get("hot_water"))
        watts = {"ev": sample.get("ev"), "pump": sample.get("pump"), "spa": sample.get("spa"),
                 "hot_water": hot, "other": other}
        known = bool(sample.get("sensor"))
        price = sample.get("price")
        frac = grid_fraction(sample.get("used_w"), sample.get("bought_w")) if known else 0.0
        for name, power in watts.items():
            if power is None:
                continue
            ws = max(0.0, float(power)) * dt
            bucket = buckets.setdefault((sample["month"], name), [0.0, 0.0, 0.0, 0.0, 0.0])
            bucket[0] += ws
            if not known:
                continue
            bucket[1] += ws
            if price is None:
                if frac > 0:
                    bucket[4] += ws * frac
            else:
                bucket[2] += ws * frac
                bucket[3] += ws * frac * float(price)
    out = {}
    for (month, name), (ws, known_ws, bought_ws, cost, unpriced) in buckets.items():
        out.setdefault(month, {})[name] = finish_part(ws, known_ws, bought_ws, cost, unpriced, True)
    return out


def _money_total(valued, year, name, field, kwh_map):
    """Årssumma. En månad med energi men utan belopp gör hela året tomt, så luckan inte blir en för låg summa."""
    total = 0.0
    any_value = False
    for month in range(1, 13):
        kwh = kwh_map.get((year, month))
        entry = (valued.get((year, month)) or {}).get(name) if valued else None
        if kwh is None and (entry is None or not entry.get("kwh")):
            continue
        if entry is None or entry.get(field) is None:
            return None
        total += entry[field]
        any_value = True
    if not any_value:
        return None
    return round(total, 2 if field == "cost_kr" else 1)


def _rows(conn, sql, start, end):
    return conn.execute(text(local_sql(sql)), {"start": start, "end": end}).fetchall()


def _meter_sql():
    return f"""
        WITH s AS (
            SELECT timestamp, GREATEST(({_HOUSE})::float8, 0) AS used, GREATEST(net_power::float8, 0) AS bought, {_DT} AS dt
            FROM sensor_log
            WHERE timestamp >= :start AND timestamp < :end AND {_OK}
        )
        SELECT {_MONTH} AS month, sum(used * dt) / 3.6e6, sum(bought * dt) / 3.6e6
        FROM s GROUP BY 1 ORDER BY 1"""


def _parts_sql():
    finite = " AND ".join(
        f"({name} IS NULL OR {name}::float8 NOT IN ('Infinity','-Infinity','NaN'))"
        for name in ("ev_w", "pump_w", "spa_w", "unexplained_w"))
    return f"""
        WITH s AS (
            SELECT timestamp, ev_w, pump_w, spa_w, unexplained_w, {_DT} AS dt
            FROM load_breakdown
            WHERE timestamp >= :start AND timestamp < :end AND {finite}
        )
        SELECT {_MONTH} AS month,
               CASE WHEN count(ev_w) = 0 THEN NULL ELSE sum(GREATEST(ev_w, 0) * dt) / 3.6e6 END,
               CASE WHEN count(pump_w) = 0 THEN NULL ELSE sum(GREATEST(pump_w, 0) * dt) / 3.6e6 END,
               CASE WHEN count(spa_w) = 0 THEN NULL ELSE sum(GREATEST(spa_w, 0) * dt) / 3.6e6 END,
               CASE WHEN count(unexplained_w) = 0 THEN NULL ELSE sum(GREATEST(unexplained_w, 0) * dt) / 3.6e6 END
        FROM s GROUP BY 1 ORDER BY 1"""


def _month_key(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        local = value.astimezone(SWE) if value.tzinfo else value.replace(tzinfo=SWE)
        return local.year, local.month
    return value.year, value.month


def _apply_hot_water(part_maps, valued, year):
    """Byter ut övrigt mot övrigt utan varmvatten de månader varmvatten är mätt."""
    hot_map = {}
    if not valued:
        return hot_map
    for month in range(1, 13):
        key = (year, month)
        cell = valued.get(key) or {}
        hot = cell.get("hot_water")
        if not hot or hot.get("kwh") is None:
            continue
        hot_map[key] = hot["kwh"]
        other = cell.get("other")
        if other and other.get("kwh") is not None:
            part_maps["other"][key] = other["kwh"]
    return hot_map


def _month_costs(valued, key):
    cell = valued.get(key) or {}
    return {name: {"bought_kwh": entry.get("bought_kwh"), "cost_kr": entry.get("cost_kr")}
            for name in _COST_PARTS if (entry := cell.get(name))}


def assemble(meter, parts, year, now, history=None, valued=None):
    """Bygger svaret ur månadsraderna. meter: (månad, använd, köpt). parts: (månad, elbil, pump, spa, övrigt).

    history är inskrivna månader. De fyller luckor och skriver över fält som har ett tal.
    source är measured, entered eller mixed. Saknas båda är den null. Prognosen räknas på
    den sammanslagna användningen, så ett tidigare år som bara finns inskrivet kan bära den.

    valued är value_samples: köpt el, kostnad och varmvatten per månad. Utan den saknas de, de blir inte noll.
    En inskriven månad har ingen kostnad, så årets kostnad för en del blir tom om en sådan månad har energi.
    """
    now = now.astimezone(SWE)
    valued = valued or {}
    used = {}
    bought = {}
    for row in meter:
        key = _month_key(row[0])
        if key is None:
            continue
        if _kwh(row[1]) is not None:
            used[key] = _kwh(row[1])
        if _kwh(row[2]) is not None:
            bought[key] = _kwh(row[2])
    part_maps = {name: {} for name in _PARTS}
    for row in parts:
        key = _month_key(row[0])
        if key is None:
            continue
        for index, name in enumerate(_PARTS):
            value = _kwh(row[index + 1])
            if value is not None:
                part_maps[name][key] = value
    hot_measured = _apply_hot_water(part_maps, valued, year)
    measured = _measured_before(used, bought, part_maps)
    for key in hot_measured:
        measured.setdefault(key, set()).add("hot_water")
    hot, touched = _overlay_history(used, bought, part_maps, history, dict(hot_measured))
    sources = {}
    for key in set(measured) | set(touched):
        source = _source(measured.get(key), touched.get(key))
        if source:
            sources[key] = source
    months = []
    for month in range(1, 13):
        key = (year, month)
        costs = _month_costs(valued, key)
        present = (key in used or key in bought or key in hot
                   or any(key in part_maps[name] for name in _PARTS))
        row = {"month": month, "used_kwh": None, "bought_kwh": None,
               **{f"{name}_kwh": None for name in _PARTS}, "hot_water_kwh": None, "source": None, "costs": {}}
        if not present:
            months.append(row)
            continue
        row.update({
            "used_kwh": used.get(key),
            "bought_kwh": bought.get(key),
            **{f"{name}_kwh": part_maps[name].get(key) for name in _PARTS},
            "hot_water_kwh": hot.get(key),
            "source": sources.get(key),
            "costs": costs,
        })
        months.append(row)
    def year_sum(source):
        present = [source[key] for key in ((year, month) for month in range(1, 13)) if key in source]
        return round(sum(present), 1) if present else None
    kwh_maps = {**part_maps, "hot_water": hot}
    years = sorted({key[0] for key in used} | {key[0] for key in touched} | {year})
    return {
        "ok": True,
        "year": year,
        "years": years,
        "used_kwh": year_sum(used),
        "bought_kwh": year_sum(bought),
        "parts": {
            **{f"{name}_kwh": year_sum(part_maps[name]) for name in _PARTS},
            "hot_water_kwh": year_sum(hot),
            "costs": {name: {"bought_kwh": _money_total(valued, year, name, "bought_kwh", kwh_maps[name]),
                             "cost_kr": _money_total(valued, year, name, "cost_kr", kwh_maps[name])}
                      for name in _COST_PARTS},
        },
        "months": months,
        "forecast": forecast_span(used, year, now),
        "winters": winters(used, year, sources),
    }


def _valued_sql():
    """Köpt el och kostnad per del, plus varmvatten ur sin egen mätare. Samma formel som value_samples."""
    import nordpool
    buy = nordpool.sql_buy_cost_expr("sl.price", "lb.timestamp")
    finite = " AND ".join(
        f"({name} IS NULL OR {name}::float8 NOT IN ('Infinity','-Infinity','NaN'))"
        for name in ("ev_w", "pump_w", "spa_w", "unexplained_w"))
    month = "date_trunc('month', lb.timestamp AT TIME ZONE __EW_TIMEZONE__)"
    # En GROUP BY-pass över joinen, inte en per del (UNION ALL av fem): samma
    # tal, men joinen/minutaggregatet räknas en gång i stället för fem.
    selects = []
    for _part, expr in (("ev", "ev_w"), ("pump", "pump_w"), ("spa", "spa_w"),
                        ("other", "other_w"), ("hot_water", "hot_w")):
        power = f"GREATEST({expr}, 0)"
        selects.append(f"""
                   sum({power} * dt) FILTER (WHERE {expr} IS NOT NULL),
                   sum({power} * dt) FILTER (WHERE {expr} IS NOT NULL AND known),
                   sum({power} * dt * frac) FILTER (WHERE {expr} IS NOT NULL AND known AND price IS NOT NULL),
                   sum({power} * dt * frac * buy) FILTER (WHERE {expr} IS NOT NULL AND known AND price IS NOT NULL),
                   sum({power} * dt * frac) FILTER (WHERE {expr} IS NOT NULL AND known AND price IS NULL AND frac > 0),
                   count({expr})""")
    columns = ",".join(selects)
    return f"""
        WITH lb AS (
            SELECT timestamp, ev_w, pump_w, spa_w, unexplained_w, {_DT} AS dt
            FROM load_breakdown
            WHERE timestamp >= :start AND timestamp < :end AND {finite}
        ),
        sl AS (
            SELECT date_trunc('minute', timestamp) AS minute,
                   avg(price::float8) FILTER (WHERE price IS NOT NULL) AS price,
                   avg(GREATEST(({_HOUSE})::float8, 0)) AS used,
                   avg(GREATEST(net_power::float8, 0)) AS bought,
                   avg(hot_water_power_w::float8) FILTER (
                       WHERE hot_water_power_w IS NOT NULL
                         AND hot_water_power_w::float8 NOT IN ('Infinity','-Infinity','NaN')) AS hot
            FROM sensor_log
            WHERE timestamp >= :start AND timestamp < :end AND {_OK}
              -- Bara minuter som kan joina mot lb: sensor_log kan börja långt
              -- före load_breakdown, och de månaderna ska inte aggregeras i onödan.
              AND timestamp >= (SELECT date_trunc('minute', min(timestamp)) FROM lb)
              AND timestamp < (SELECT date_trunc('minute', max(timestamp)) + interval '1 minute' FROM lb)
            GROUP BY 1
        ),
        j AS (
            SELECT {month} AS month, lb.dt, lb.ev_w, lb.pump_w, lb.spa_w,
                   CASE WHEN sl.hot IS NULL THEN lb.unexplained_w
                        WHEN lb.unexplained_w IS NULL THEN NULL
                        ELSE GREATEST(GREATEST(lb.unexplained_w, 0) - GREATEST(sl.hot, 0), 0) END AS other_w,
                   CASE WHEN sl.hot IS NULL THEN NULL ELSE GREATEST(sl.hot, 0) END AS hot_w,
                   (sl.minute IS NOT NULL) AS known,
                   CASE WHEN sl.used > 0 AND sl.bought > 0 THEN LEAST(1.0, sl.bought / sl.used) ELSE 0 END AS frac,
                   sl.price AS price,
                   ({buy}) AS buy
            FROM lb
            LEFT JOIN sl ON sl.minute = date_trunc('minute', lb.timestamp)
        )
        SELECT month, {columns}
        FROM j GROUP BY 1 ORDER BY 1"""


_VALUED_PARTS = ("ev", "pump", "spa", "other", "hot_water")


def _valued(conn, start, end):
    out = {}
    for row in _rows(conn, _valued_sql(), start, end):
        key = _month_key(row[0])
        if key is None:
            continue
        for index, part in enumerate(_VALUED_PARTS):
            base = 1 + index * 6
            if not int(row[base + 5] or 0):
                continue
            out.setdefault(key, {})[part] = finish_part(
                row[base], row[base + 1], row[base + 2], row[base + 3], row[base + 4], True)
    return out


# Avslutade månader ändras inte av nya sampel, så deras månadsaggregat cachas
# länge i processen; innevarande månad cachas kort. Utan det skannar varje
# sidöppning hela årets minuttabeller (27-32 s på Emils nuc, varv 14).
# Historik-overlayen läggs på efter cachen, så inskrivna månader syns direkt.
# Nyckeln innehåller SQL-texten: ändrade kostnadsinställningar (buy-uttrycket)
# ger en ny nyckel i stället för gamla kostnader.
_CACHE = {}
_CACHE_LOCK = threading.Lock()
_HIST_TTL = 6 * 3600
_CUR_TTL = 60


def _clear_cache():
    with _CACHE_LOCK:
        _CACHE.clear()


def _cached(conn, kind, sql, start, end, ttl, fetch, warm=False):
    """fetch() cachad per (databas, fråga, fönster). Fel cachas aldrig.
    end=None betyder "fram till nu": nyckeln står stilla och TTL:en styr.
    warm=True (förvärmning i bakgrunden): fräscha upp redan vid halva TTL:en
    så cachen aldrig hinner gå ut framför en besökare, och behåll den gamla
    träffen om frågan felar i stället för att kasta bort giltig cache."""
    engine = getattr(conn, "engine", None)
    key = (id(engine) if engine is not None else id(conn), kind, sql, start, end)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        age = time.monotonic() - hit[0] if hit is not None else None
        if hit is not None and age < ttl and not (warm and age > ttl / 2):
            return hit[1]
        try:
            value = fetch()      # under låset: en tung fråga, inte en per besökare
        except Exception:
            if warm and hit is not None:
                return hit[1]
            raise
        _CACHE[key] = (time.monotonic(), value)
        return value


def _before_month(rows, split):
    """Månadsrader före split-månaden (det historiska fönstret går en dag in
    i innevarande månad för lead()-dt vid månadsskiftet; den dagen filtreras bort)."""
    limit = (split.year, split.month)
    if isinstance(rows, dict):
        return {key: dict(value) for key, value in rows.items() if key < limit}
    return [row for row in rows if (key := _month_key(row[0])) is not None and key < limit]


def _fetch_split(conn, kind, sql, start, end, split, fetch, warm=False):
    """fetch(start, end) med cache: avslutade månader långt, innevarande kort.

    Det historiska fönstret sträcker sig en dag förbi månadsskiftet så att
    sista raden före skiftet får samma lead()-dt som i en osplittrad fråga
    (annars default 60 s i stället för verklig lucka upp till 300 s)."""
    if split is None or end <= split:
        return _cached(conn, kind, sql, start, end, _HIST_TTL, lambda: fetch(start, end), warm=warm)
    if start >= split:
        return _cached(conn, kind, sql, start, None, _CUR_TTL, lambda: fetch(start, end), warm=warm)
    hist = _cached(conn, kind, sql, start, split + timedelta(days=1), _HIST_TTL,
                   lambda: fetch(start, min(split + timedelta(days=1), end)), warm=warm)
    cur = _cached(conn, kind, sql, split, None, _CUR_TTL, lambda: fetch(split, end), warm=warm)
    hist = _before_month(hist, split)
    if isinstance(hist, dict):
        return {**hist, **cur}
    return hist + list(cur)


def warm(conn, year=None, now=None):
    """Förvärm cachen för innevarande år (webdashboardens uppstart + var
    4:e timme, varv 15): den kalla frågan tar 27-31 s på Emils nuc och ska
    inte hamna på första besökaren efter omstart eller TTL-utgång (6 h).
    Historik-overlayen behövs inte här, den läggs på efter cachen."""
    return load(conn, year, now=now, warm=True)


def load(conn, year, now=None, history=None, warm=False):
    now = (now or datetime.now(SWE)).astimezone(SWE)
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = now.year
    if year < 2000 or year > now.year:
        year = now.year
    # Fönster per fråga, inte fem år för allt (consumption-year var långsam):
    # mätaren behövs fyra år bakåt för prognosspannet och årslistan. Delarna
    # läses bara för valt år plus vintrarnas källmärkning (nov år-2 och framåt).
    # Köpt/kostnad per del läses bara för valt år. Minuttabellerna är ~0,5 M
    # rader/år, så det här är skillnaden mellan ~15 och ~7 årstabeller att skanna.
    start = datetime(max(year - 4, 2000), 1, 1, tzinfo=SWE)
    end = min(datetime(year + 1, 1, 1, tzinfo=SWE), now)
    parts_start = datetime(max(year - 2, 2000), 11, 1, tzinfo=SWE)
    year_start = datetime(year, 1, 1, tzinfo=SWE)
    split = datetime(now.year, now.month, 1, tzinfo=SWE) if year == now.year else None
    try:
        sql = _meter_sql()
        meter = _fetch_split(conn, "meter", sql, start, end, split,
                             lambda a, b: _rows(conn, sql, a, b), warm=warm)
    except Exception:
        meter = []
        try:
            conn.rollback()
        except Exception:
            pass
    try:
        sql = _parts_sql()
        parts = _fetch_split(conn, "parts", sql, parts_start, end, split,
                             lambda a, b: _rows(conn, sql, a, b), warm=warm)
    except Exception:
        parts = []
        try:
            conn.rollback()
        except Exception:
            pass
    try:
        valued = _fetch_split(conn, "valued", _valued_sql(), year_start, end, split,
                              lambda a, b: _valued(conn, a, b), warm=warm)
    except Exception:
        valued = {}
        try:
            conn.rollback()
        except Exception:
            pass
    try:
        extras = _fetch_split(conn, "extras", _extras_sql(), year_start, end, split,
                              lambda a, b: _extras(conn, a, b), warm=warm)
    except Exception:
        extras = {}
        try:
            conn.rollback()
        except Exception:
            pass
    out = assemble(meter, parts, year, now, history, valued)
    out["extra_months"] = _extras_json(extras, year)
    return out


# Egna laster (#1336) ligger i load_breakdown.extra_w och är redan borträknade
# från unexplained_w. Årsvyn visar dem separat när ägaren vill, annars läggs
# de tillbaka i övrigt så ingen kWh försvinner och ingen räknas två gånger.
_DEFAULT_PARTS = ("ev", "pump", "spa", "hot_water")
_PART_KWH = {"ev": "ev_kwh", "pump": "pump_kwh", "spa": "spa_kwh", "hot_water": "hot_water_kwh"}
_MAX_GROUPS = 20
_MAX_GROUP_MEMBERS = 12


def _extras_sql():
    """kWh och kostnad per namngiven last i extra_w. Samma köpandel och pris som value_samples."""
    import nordpool
    buy = nordpool.sql_buy_cost_expr("sl.price", "items.timestamp")
    month = "date_trunc('month', items.timestamp AT TIME ZONE __EW_TIMEZONE__)"
    return f"""
        WITH lb AS (
            SELECT timestamp, extra_w, {_DT} AS dt
            FROM load_breakdown
            WHERE timestamp >= :start AND timestamp < :end
        ),
        items AS (
            SELECT lb.timestamp, lb.dt, elem->>'name' AS name,
                   GREATEST((elem->>'w')::float8, 0) AS w
            FROM lb
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE WHEN extra_w ~ '^\\s*\\[' THEN extra_w::jsonb ELSE '[]'::jsonb END
            ) AS elem
            WHERE extra_w IS NOT NULL
              AND elem->>'name' IS NOT NULL AND length(elem->>'name') BETWEEN 1 AND 40
              AND (elem->>'w') ~ '^-?[0-9]+(\\.[0-9]+)?$'
              AND (elem->>'w')::float8 NOT IN ('Infinity'::float8, '-Infinity'::float8, 'NaN'::float8)
        ),
        sl AS (
            SELECT date_trunc('minute', timestamp) AS minute,
                   avg(price::float8) FILTER (WHERE price IS NOT NULL) AS price,
                   avg(GREATEST(({_HOUSE})::float8, 0)) AS used,
                   avg(GREATEST(net_power::float8, 0)) AS bought
            FROM sensor_log
            WHERE timestamp >= :start AND timestamp < :end AND {_OK}
              AND timestamp >= (SELECT date_trunc('minute', min(timestamp)) FROM lb)
              AND timestamp < (SELECT date_trunc('minute', max(timestamp)) + interval '1 minute' FROM lb)
            GROUP BY 1
        ),
        j AS (
            SELECT {month} AS month, items.name, items.w, items.dt,
                   (sl.minute IS NOT NULL) AS known,
                   CASE WHEN sl.used > 0 AND sl.bought > 0 THEN LEAST(1.0, sl.bought / sl.used) ELSE 0 END AS frac,
                   sl.price AS price,
                   ({buy}) AS buy
            FROM items
            LEFT JOIN sl ON sl.minute = date_trunc('minute', items.timestamp)
        )
        SELECT month, name,
               sum(w * dt),
               sum(w * dt) FILTER (WHERE known),
               sum(w * dt * frac) FILTER (WHERE known AND price IS NOT NULL),
               sum(w * dt * frac * buy) FILTER (WHERE known AND price IS NOT NULL),
               sum(w * dt * frac) FILTER (WHERE known AND price IS NULL AND frac > 0),
               count(*)
        FROM j GROUP BY 1, 2 ORDER BY 1, 2"""


def _extras(conn, start, end):
    out = {}
    for row in _rows(conn, _extras_sql(), start, end):
        key = _month_key(row[0])
        name = str(row[1] or "").strip()
        if key is None or not name or not int(row[7] or 0):
            continue
        out.setdefault(key, {})[name] = finish_part(
            row[2], row[3], row[4], row[5], row[6], True)
    return out


def _extras_json(extras, year):
    months = []
    for month in range(1, 13):
        cell = extras.get((year, month)) or {}
        months.append({name: dict(part) for name, part in cell.items() if part})
    return months


def normalize_view(raw):
    """Visningen: dolda standarddelar, dolda egna laster och grupper. Okänt hoppas över."""
    raw = raw if isinstance(raw, dict) else {}
    hidden = []
    for name in raw.get("hidden") or []:
        if name in _DEFAULT_PARTS and name not in hidden:
            hidden.append(name)
    hidden_extras = []
    for name in raw.get("hidden_extras") or []:
        text_in = str(name or "").strip()[:40]
        if text_in and text_in not in hidden_extras:
            hidden_extras.append(text_in)
    groups = []
    seen = set()
    for item in raw.get("groups") or []:
        if not isinstance(item, dict) or len(groups) >= _MAX_GROUPS:
            continue
        name = str(item.get("name") or "").strip()[:40]
        members = []
        for member in item.get("members") or []:
            text_in = str(member or "").strip()[:40]
            if text_in and text_in not in members and text_in not in seen:
                members.append(text_in)
            if len(members) >= _MAX_GROUP_MEMBERS:
                break
        if not name or len(members) < 2 or name.lower() in {g["name"].lower() for g in groups}:
            continue
        seen.update(members)
        groups.append({"name": name, "members": members})
    return {"hidden": hidden, "hidden_extras": hidden_extras, "groups": groups}


def _part_energy(kwh, cost):
    if kwh is None and not cost:
        return None
    cost = cost or {}
    return {"kwh": kwh, "bought_kwh": cost.get("bought_kwh"), "cost_kr": cost.get("cost_kr")}


def _add_energy(left, right):
    """Lägger ihop två delar. Saknad kostnad på en del med energi gör summans kostnad tom."""
    if right is None or right.get("kwh") is None:
        return left
    if left is None:
        left = {"kwh": 0.0, "bought_kwh": 0.0, "cost_kr": 0.0}
    kwh = (left.get("kwh") or 0.0) + float(right["kwh"])
    bought_l, bought_r = left.get("bought_kwh"), right.get("bought_kwh")
    cost_l, cost_r = left.get("cost_kr"), right.get("cost_kr")
    bought = None if bought_l is None or bought_r is None else round(bought_l + bought_r, 1)
    if float(right["kwh"]) <= 0 and (left.get("kwh") or 0) <= 0:
        cost = 0.0 if cost_l == 0 and cost_r == 0 else (cost_l if cost_r is None else cost_r)
    elif cost_l is None or cost_r is None:
        cost = None
    else:
        cost = round(cost_l + cost_r, 2)
    return {"kwh": round(kwh, 1), "bought_kwh": bought, "cost_kr": cost}


def _share(kwh, used):
    if kwh is None or used is None or used <= 0:
        return None
    return round(100.0 * float(kwh) / float(used), 1)


def apply_consumers(out, view=None):
    """Väljer vilka förbrukare som syns. Avmarkerade läggs i övrigt. Grupper summerar namngivna laster."""
    view = normalize_view(view)
    extra_months = out.pop("extra_months", None) or [{} for _ in range(12)]
    hidden = set(view["hidden"])
    hidden_extras = set(view["hidden_extras"])
    grouped = {member: group["name"] for group in view["groups"] for member in group["members"]}
    year = out.get("year")
    raw_names = []
    consumers = []
    year_extras = {}
    for index, month in enumerate(out.get("months") or []):
        extras = extra_months[index] if index < len(extra_months) else {}
        shown = {}
        folded = None
        for name, part in extras.items():
            if name not in raw_names:
                raw_names.append(name)
            if name in hidden_extras:
                folded = _add_energy(folded, part)
                continue
            label = grouped.get(name, name)
            shown[label] = _add_energy(shown.get(label), part)
        costs = dict(month.get("costs") or {})
        other = _part_energy(month.get("other_kwh"), costs.get("other"))
        for part_name in _DEFAULT_PARTS:
            if part_name not in hidden:
                continue
            other = _add_energy(other, _part_energy(month.get(_PART_KWH[part_name]), costs.get(part_name)))
            month[_PART_KWH[part_name]] = None
            costs.pop(part_name, None)
        other = _add_energy(other, folded)
        if other is not None:
            month["other_kwh"] = other.get("kwh")
            costs["other"] = {"bought_kwh": other.get("bought_kwh"), "cost_kr": other.get("cost_kr")}
        month["costs"] = costs
        month["extras"] = {
            name: {**part, "share": _share(part.get("kwh"), month.get("used_kwh"))}
            for name, part in shown.items()
        }
        for name, part in shown.items():
            year_extras[name] = _add_energy(year_extras.get(name), part)
        for name in shown:
            if name not in consumers:
                consumers.append(name)
    parts = out.setdefault("parts", {})
    costs = dict(parts.get("costs") or {})
    other = _part_energy(parts.get("other_kwh"), costs.get("other"))
    # Årssumman byggs om från månaderna så dolda delar och tillbakalagda laster följer samma regel.
    rebuilt = {name: None for name in _DEFAULT_PARTS}
    other_year = None
    used_any = False
    for month in out.get("months") or []:
        used_any = used_any or month.get("used_kwh") is not None
        for part_name in _DEFAULT_PARTS:
            rebuilt[part_name] = _add_energy(
                rebuilt[part_name], _part_energy(month.get(_PART_KWH[part_name]), (month.get("costs") or {}).get(part_name)))
        other_year = _add_energy(other_year, _part_energy(month.get("other_kwh"), (month.get("costs") or {}).get("other")))
    if used_any or other_year is not None:
        for part_name in _DEFAULT_PARTS:
            cell = rebuilt[part_name]
            parts[_PART_KWH[part_name]] = None if cell is None else cell.get("kwh")
            if cell is None:
                costs.pop(part_name, None)
            else:
                costs[part_name] = {"bought_kwh": cell.get("bought_kwh"), "cost_kr": cell.get("cost_kr")}
        if other_year is not None:
            parts["other_kwh"] = other_year.get("kwh")
            costs["other"] = {"bought_kwh": other_year.get("bought_kwh"), "cost_kr": other_year.get("cost_kr")}
        elif other is not None:
            parts["other_kwh"] = other.get("kwh")
    parts["costs"] = costs
    used = out.get("used_kwh")
    parts["extras"] = {
        name: {**part, "share": _share(part.get("kwh"), used)}
        for name, part in year_extras.items()
    }
    parts["shares"] = {
        **{part_name: _share(parts.get(_PART_KWH[part_name]), used) for part_name in _DEFAULT_PARTS},
        "other": _share(parts.get("other_kwh"), used),
    }
    out["view"] = view
    out["consumers"] = consumers
    out["extra_names"] = raw_names
    out["year"] = year
    return out
