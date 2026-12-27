"""
flex_load_forecast.py - gemensam 15-minuters prognos över planerade flexibla laster (#782).

Elbil, spabad och varmvattenboost planerade förut i separata stuprör och kunde alla välja
exakt samma billigaste nattkvartar, med en onödig effekttopp som följd. Den här modulen är
den gemensamma prognosen de tre planerna publicerar till och läser från:

  - decisions.check_spa_schedule_plan / spa_schedule_plan: spabadets värmekvartar
  - hot_water_reservations.planned_window: varmvattenboostens planerade fönster
  - decisions.calculate_ev_charge_plan: elbilens laddkvartar (ev_plan_slots)

Prioritet (Emils designval 2026-12-09): varmvatten och spabad prioriteras före elbilen.
De är små, tidsbundna laster med en deadline (badet ska vara varmt, tanken ska vara klar),
medan elbilen är stor och flyttbar - så spa/varmvatten reserveras som baslast i
effektbudgeten och elbilen sprids över de kvartar som blir kvar inom budgeten.

Värmepumpens förvärmning ingår INTE i det här steget: pumpen planeras fortfarande minut
för minut (gpm.py) och har ingen framåtplan att publicera. Det är ett medvetet första steg,
inte ett förbiseende - VP-steget hör ihop med MPC-issuen och #471-beslutet.

Tidskonvention som resten av planeringen: kvartar identifieras med naiv lokal väggtid
(ev_plan_slots.t_slot, decisions df_plan t_slot). Tidszonmedvetna tider och epoch-sekunder
räknas om till väggtid i den angivna tidszonen (standard Europe/Stockholm, som
planned_load.SWE).

Rena funktioner utan I/O - testas i tests/test_flex_load_forecast_782.py.
Persistensen (flex_plan_slots) sköts av main.py, läsningen av battery_plan.py,
timeline.py och ha_publisher.py (via planned_load.py).
"""

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SWE = ZoneInfo("Europe/Stockholm")
QUARTER = timedelta(minutes=15)

# Prioritetsordning: lägre tal reserveras först. Elbilen fyller det som blir kvar.
PRIORITY = {"hot_water": 0, "spa": 1, "ev": 2}
KINDS = tuple(PRIORITY)
RESERVED_KINDS = ("hot_water", "spa")     # lasterna som går före elbilen


def wall_time(ts, tz=SWE):
    """datetime (naiv väggtid eller tz-medveten) eller epoch-sekunder -> naiv lokal väggtid."""
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(tz).replace(tzinfo=None)
    if not isinstance(ts, datetime):
        raise ValueError(f"Invalid timestamp: {ts!r}")
    return ts.astimezone(tz).replace(tzinfo=None) if ts.tzinfo is not None else ts


def quarter_floor(ts, tz=SWE):
    t = wall_time(ts, tz)
    return t.replace(minute=(t.minute // 15) * 15, second=0, microsecond=0)


def _kw(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"Invalid power: {value!r}")
    return float(value)


def entry(kind, t, kw):
    """En planerad kvart: {kind, t (naiv väggtid, kvartstart), kw}."""
    if kind not in PRIORITY:
        raise ValueError(f"Unknown flexible load kind: {kind!r}")
    return {"kind": kind, "t": quarter_floor(t), "kw": _kw(kw)}


def window_entries(kind, start, end, kw, tz=SWE):
    """Ett sammanhängande fönster (start/end: datetime eller epoch) som kvartposter.

    Delkvartar i ändarna får proportionell medeleffekt, så energin bevaras exakt
    (samma modell som hot_water_reservations.apply)."""
    if kind not in PRIORITY:
        raise ValueError(f"Unknown flexible load kind: {kind!r}")
    power = _kw(kw)
    start, end = wall_time(start, tz), wall_time(end, tz)
    if power <= 0 or end <= start:
        return []
    out = []
    t = quarter_floor(start)
    while t < end:
        seconds = (min(end, t + QUARTER) - max(start, t)).total_seconds()
        if seconds > 0:
            out.append({"kind": kind, "t": t, "kw": power * seconds / QUARTER.total_seconds()})
        t += QUARTER
    return out


def quarter_entries(kind, quarters, kw):
    """Redan kvartuppdelad plan (t.ex. spabadets värmekvartar) som poster med fast effekt."""
    return [entry(kind, t, kw) for t in quarters or []] if _kw(kw) > 0 else []


def merge(*entry_lists, tz=SWE):
    """Slå ihop poster till en prognos: [{t, hot_water_kw, spa_kw, ev_kw, reserved_kw, flex_kw}].

    reserved_kw = varmvatten + spabad (det elbilen ska räkna som baslast),
    flex_kw = alla tre. Sorterad på tid; tomma kvartar utelämnas."""
    per_quarter = {}
    for entries in entry_lists:
        for e in entries or []:
            kind = e["kind"]
            if kind not in PRIORITY:
                raise ValueError(f"Unknown flexible load kind: {kind!r}")
            t = quarter_floor(e["t"], tz)
            row = per_quarter.setdefault(t, {f"{k}_kw": 0.0 for k in KINDS})
            row[f"{kind}_kw"] += _kw(e["kw"])
    out = []
    for t in sorted(per_quarter):
        row = per_quarter[t]
        reserved = sum(row[f"{k}_kw"] for k in RESERVED_KINDS)
        total = reserved + row["ev_kw"]
        if total <= 0:
            continue
        out.append({"t": t, **row, "reserved_kw": reserved, "flex_kw": total})
    return out


def reserved_by_quarter(forecast):
    """{kvartstart (naiv väggtid): reserverad kW} - formen decisions EV-allokering läser."""
    return {row["t"]: row["reserved_kw"] for row in forecast or [] if row.get("reserved_kw", 0) > 0}


def from_rows(rows, tz=SWE):
    """Poster ur flex_plan_slots/ev_plan_slots-rader: (kind, t_slot, kw)."""
    return [entry(kind, wall_time(t, tz), kw) for kind, t, kw in rows or [] if kw and float(kw) > 0]


def apply_to_battery_slots(slots, forecast, *, include_hot_water=True):
    """Lägg prognosens spa- (och varmvatten-) kvartar på batteriplanens lastprognos.

    Batteriplanen ser annars bara elbilen (ev_kw) plus en inlärd baslastprofil där
    spabad/varmvatten är utsmetade över dygnet. include_hot_water=False när
    hot_water_reservations redan lagt boostfönstret på load_kw (annars dubbelräknas det).
    Returnerar nya slot-dictar; vägrar tillämpas två gånger."""
    by_quarter = {row["t"]: row for row in forecast or []}
    out = []
    for slot in slots:
        if "spa_kw" in slot:
            raise ValueError("Flexible-load forecast already applied")
        tz = slot["t"].tzinfo if isinstance(slot["t"], datetime) and slot["t"].tzinfo else SWE
        row = by_quarter.get(quarter_floor(slot["t"], tz))
        spa = row["spa_kw"] if row else 0.0
        water = row["hot_water_kw"] if row and include_hot_water else 0.0
        out.append({**slot, "load_kw": slot["load_kw"] + spa + water,
                    "spa_kw": spa, "flex_hot_water_kw": water})
    return out

def filter_away(entries, away_view, tz=SWE):
    """Drop spa/hot-water quarters while the house is away (not warmup).

    Away mode blocks spa heating and hot water in gpm.py, so reserving those
    quarters in the EV/battery budget would plan for loads that will not run.
    Quarters from warmup/return onwards are kept: preparation for coming
    home is a real load again. Entry times are naive local wall time.
    """
    if not away_view:
        return list(entries or [])
    import away_recovery
    out = []
    for e in entries or []:
        t = e["t"]
        aware = t.replace(tzinfo=tz) if isinstance(t, datetime) and t.tzinfo is None else t
        if away_recovery.plan_mode_at(aware, away_view) == "AWAY":
            continue
        out.append(e)
    return out

