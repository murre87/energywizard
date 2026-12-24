"""#1025: lär känna huset själv ur historiken — förslag, aldrig tyst överskrivning.

Ren logik utan I/O. Varje inlärd uppgift bär antal observationer, spridning
och en ärlig osäkerhet (låg/medel/hög eller otillräckligt underlag). Ett
förslag visas som "vi har lärt oss X – stämmer det?" och användarens egen
rättelse vinner alltid: inlärning skriver aldrig över ett värde användaren
satt eller rättat, och ett förslag som redan stämmer med konfigen visas inte.

Källorna är husets egen historik (sensor_log via webben): laddsessioner
(kWh in mot SoC-ändring), avgångs-/komforttider ur närvaro och kalender,
inne-/utetemperatur för husets tidskonstant och fasströmmar för fasbalans.
Foto på typskylt/QR ingår inte här — det kräver lokal bildläsning och är
kvar i #1025.
"""
import math
import statistics

MIN_SESSIONS = 3          # färre laddsessioner än så = otillräckligt underlag
MIN_SOC_DELTA = 10.0      # procentenheter; mindre rörelse drunknar i SoC-avundning
MIN_TIMES = 5             # minst så många avgångar/komforttider
MIN_THERMAL_PAIRS = 24    # timpar inne/ute för tidskonstanten
CHARGE_LOSS = 1.12        # samma laddförlust som planeringen räknar med


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _spread(values):
    """Relativ spridning (kvartilavstånd/median), None vid för få värden."""
    if len(values) < 4:
        return None
    q = statistics.quantiles(values, n=4)
    med = statistics.median(values)
    return round((q[2] - q[0]) / med, 3) if med else None


def _confidence(n, spread, min_n):
    if n < min_n:
        return "insufficient"
    if spread is not None and spread > 0.35:
        return "low"
    if n >= min_n * 3 and (spread is None or spread <= 0.15):
        return "high"
    return "medium"


def capacity_from_sessions(sessions):
    """Bil-/batterikapacitet ur laddsessioner: kWh in / SoC-ändring.

    sessions: [{kwh, soc_start, soc_end, hours?}]. Sessioner med liten
    SoC-rörelse, negativ energi eller orimlig kapacitet kastas — hellre
    otillräckligt underlag än en gissning. Returnerar dict med value_kwh
    (None vid otillräckligt), n, spread, confidence och charge_kw (median
    laddeffekt när timmar finns)."""
    caps, rates = [], []
    for s in sessions or []:
        if not isinstance(s, dict):
            continue
        kwh, a, b = _num(s.get("kwh")), _num(s.get("soc_start")), _num(s.get("soc_end"))
        if kwh is None or a is None or b is None or kwh <= 0:
            continue
        delta = b - a
        if delta < MIN_SOC_DELTA:
            continue
        cap = kwh / CHARGE_LOSS / (delta / 100.0)
        if not 3.0 <= cap <= 300.0:
            continue
        caps.append(cap)
        hours = _num(s.get("hours"))
        if hours and hours > 0.1:
            rates.append(kwh / hours)
    spread = _spread(caps)
    conf = _confidence(len(caps), spread, MIN_SESSIONS)
    return {
        "value_kwh": round(statistics.median(caps), 1) if conf != "insufficient" else None,
        "n": len(caps), "spread": spread, "confidence": conf,
        "charge_kw": round(statistics.median(rates), 2) if len(rates) >= MIN_SESSIONS else None,
    }


def sessions_from_samples(samples):
    """Laddsessioner ur (epoch, effekt_kW, soc) — sammanhängande laddning.

    Ett pass börjar när effekten går över 0,3 kW och slutar efter 15 min
    utan laddning. Energin integreras ur effekten; SoC tas vid passets
    start/slut. Pass utan SoC i båda ändar ger ingen kapacitet (kastas
    senare), men räknas inte som bevis."""
    rows = sorted((float(t), _num(kw) or 0.0, _num(soc))
                  for t, kw, soc in (samples or []) if _num(t) is not None)
    sessions, cur = [], None
    for i, (t, kw, soc) in enumerate(rows):
        dt_h = 0.0
        if i + 1 < len(rows):
            dt_h = min(max(rows[i + 1][0] - t, 0.0), 900.0) / 3600.0
        if kw > 0.3:
            if cur is None:
                cur = {"start": t, "kwh": 0.0, "soc_start": soc, "soc_end": soc, "last": t}
            cur["kwh"] += kw * dt_h
            cur["last"] = t
            if soc is not None:
                cur["soc_end"] = soc
                if cur["soc_start"] is None:
                    cur["soc_start"] = soc
        elif cur is not None and t - cur["last"] > 900:
            cur["hours"] = (cur["last"] - cur["start"]) / 3600.0
            sessions.append(cur)
            cur = None
    if cur is not None:
        cur["hours"] = (cur["last"] - cur["start"]) / 3600.0
        sessions.append(cur)
    return [{"kwh": round(s["kwh"], 3), "soc_start": s["soc_start"],
             "soc_end": s["soc_end"], "hours": round(s["hours"], 3)} for s in sessions]


_HOME = {"home", "hemma"}
_IGNORE_PRESENCE = {"", "unknown", "unavailable", "none", "null"}
_LEAVE_WORDS = ("åker", "avgång", "jobb", "arbete", "skola", "leave", "depart",
                "work", "commute", "office", "school")


def _minute_of_day(stamp, tz=None):
    """Minut på dygnet ur ISO-tid eller epoch. None om tiden inte går att läsa."""
    from datetime import datetime, timezone
    if stamp is None:
        return None
    try:
        if isinstance(stamp, (int, float)):
            dt = datetime.fromtimestamp(float(stamp), tz=timezone.utc)
        else:
            text = str(stamp).replace("Z", "+00:00")
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        if tz is not None:
            dt = dt.astimezone(tz)
        return dt.hour * 60 + dt.minute
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def departures_from_presence(rows, tz=None):
    """Avgångsminuter när närvaron lämnar hemmet.

    rows: [{state, last_changed}, ...] i tidsordning för en person eller
    device_tracker. unknown/unavailable räknas inte som avgång."""
    minutes = []
    prev = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        state = str(row.get("state") or "").strip().lower()
        if state in _IGNORE_PRESENCE:
            continue
        if prev in _HOME and state not in _HOME:
            minute = _minute_of_day(row.get("last_changed") or row.get("last_updated"), tz)
            if minute is not None:
                minutes.append(minute)
        prev = state
    return minutes


def departures_from_calendar(events, tz=None):
    """Morgonhändelser vars titel säger att någon åker. Heldag hoppas över."""
    minutes = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        start = ev.get("start")
        if isinstance(start, dict):
            if start.get("date") and not start.get("dateTime"):
                continue
            start = start.get("dateTime") or start.get("date")
        title = str(ev.get("summary") or ev.get("message") or "").lower()
        if not any(word in title for word in _LEAVE_WORDS):
            continue
        minute = _minute_of_day(start, tz)
        if minute is None or not (5 * 60 <= minute <= 10 * 60):
            continue
        minutes.append(minute)
    return minutes


def format_hhmm(minute):
    """435 -> '07:15'. None om värdet inte är en minut på dygnet."""
    n = _num(minute)
    if n is None:
        return None
    n = int(round(n)) % 1440
    return f"{n // 60:02d}:{n % 60:02d}"


def parse_hhmm(value):
    """'07:15' eller 435 -> minut på dygnet. None om värdet är orimligt."""
    if isinstance(value, str) and ":" in value:
        parts = value.strip().split(":")
        if len(parts) < 2:
            return None
        try:
            hour, minute = int(parts[0]), int(parts[1])
        except ValueError:
            return None
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour * 60 + minute
        return None
    n = _num(value)
    if n is None or not 0 <= n < 1440:
        return None
    return int(round(n))


def typical_time(minutes_of_day):
    """Typisk avgångs-/komforttid ur historik: median + spridning i minuter.

    Tider nära midnatt hanteras genom att medianen räknas på cirkeln
    (23:50 och 00:10 är 20 min isär, inte 23 h 40 min)."""
    vals = [float(m) % 1440 for m in (minutes_of_day or []) if _num(m) is not None]
    if len(vals) < MIN_TIMES:
        return {"value_min": None, "n": len(vals), "spread_min": None,
                "confidence": "insufficient"}
    # Rotera så klustret inte ligger över midnatt: utgå från första värdet.
    ref = vals[0]
    rel = sorted(((v - ref + 720) % 1440) - 720 for v in vals)
    med = statistics.median(rel)
    devs = sorted(abs(r - med) for r in rel)
    spread = round(devs[len(devs) // 2], 1)
    conf = "high" if len(vals) >= 15 and spread <= 20 else \
        "low" if spread > 90 else "medium"
    return {"value_min": int(round(ref + med)) % 1440, "n": len(vals),
            "spread_min": spread, "confidence": conf}


def thermal_time_constant(hourly):
    """Husets tidskonstant (timmar) ur inne-/utetemperatur, timvis.

    hourly: [(inne, ute)] i tidsordning. Modellen är första ordningens:
    inne(t+1)-inne(t) = (ute-inne)/tau + värmetillskott. Tau skattas med
    minsta kvadrat på differensen mot (ute-inne); konstant värmetillskott
    tas bort genom centrering. Orimliga tau (utanför 2–500 h) eller för
    svagt samband ger otillräckligt underlag, aldrig en påhittad konstant."""
    pts = [(_num(a), _num(b)) for a, b in (hourly or [])]
    pairs = [(pts[i + 1][0] - pts[i][0], pts[i][1] - pts[i][0])
             for i in range(len(pts) - 1)
             if None not in pts[i] and pts[i + 1][0] is not None]
    if len(pairs) < MIN_THERMAL_PAIRS:
        return {"value_h": None, "n": len(pairs), "confidence": "insufficient"}
    mx = statistics.mean(p[1] for p in pairs)
    my = statistics.mean(p[0] for p in pairs)
    sxx = sum((p[1] - mx) ** 2 for p in pairs)
    if sxx < 1.0:                       # ute≈inne hela tiden: inget att lära
        return {"value_h": None, "n": len(pairs), "confidence": "insufficient"}
    slope = sum((p[1] - mx) * (p[0] - my) for p in pairs) / sxx
    if slope <= 0:
        return {"value_h": None, "n": len(pairs), "confidence": "insufficient"}
    tau = 1.0 / slope
    if not 2.0 <= tau <= 500.0:
        return {"value_h": None, "n": len(pairs), "confidence": "insufficient"}
    resid = [p[0] - my - slope * (p[1] - mx) for p in pairs]
    rmse = math.sqrt(statistics.mean(r * r for r in resid))
    conf = "high" if len(pairs) >= 168 and rmse <= 0.15 else \
        "low" if rmse > 0.4 else "medium"
    return {"value_h": round(tau, 1), "n": len(pairs), "rmse": round(rmse, 3),
            "confidence": conf}


def phase_balance(phase_amps):
    """Fasbalans ur mätarens fasströmmar: [(L1,L2,L3)] ampere.

    Returnerar medellast per fas och obalans i procent av medellasten.
    För få mätpunkter eller nästan ingen last ger otillräckligt underlag."""
    rows = [tuple(_num(x) for x in r) for r in (phase_amps or [])
            if isinstance(r, (list, tuple)) and len(r) == 3]
    rows = [r for r in rows if None not in r and sum(r) > 1.0]
    if len(rows) < 30:
        return {"mean_a": None, "imbalance_pct": None, "n": len(rows),
                "confidence": "insufficient"}
    means = [round(statistics.mean(r[i] for r in rows), 2) for i in range(3)]
    avg = statistics.mean(means)
    imb = round((max(means) - min(means)) / avg * 100, 1) if avg else None
    return {"mean_a": means, "imbalance_pct": imb, "n": len(rows),
            "confidence": "high" if len(rows) >= 500 else "medium"}


def proposals(learned, configured, corrections=None):
    """Förslag att visa: bara där inlärt skiljer sig från konfigen och
    användaren inte redan rättat värdet. Rättelsen vinner alltid och
    inlärning föreslår aldrig tillbaka över den.

    learned/configured/corrections: {nyckel: värde}. learned-värden är
    dictar från funktionerna ovan (value_kwh/value_min/value_h) eller tal.
    Returnerar [{key, learned, configured, confidence, n}] sorterat på nyckel."""
    corrections = corrections or {}
    out = []
    for key in sorted(learned or {}):
        if key in corrections:
            continue                      # användaren har rättat: tyst
        raw = learned[key]
        if isinstance(raw, dict):
            value = raw.get("value_kwh", raw.get("value_min", raw.get("value_h")))
            conf, n = raw.get("confidence"), raw.get("n")
        else:
            value, conf, n = raw, None, None
        if value is None or conf == "insufficient":
            continue
        cur = (configured or {}).get(key)
        if cur is not None and _num(cur) is not None and _num(value) is not None:
            if key == "departure_min":
                delta = abs(float(value) - float(cur)) % 1440
                if min(delta, 1440 - delta) <= 10:
                    continue              # inom tio minuter: inget att fråga om
            elif abs(float(value) - float(cur)) <= max(0.05 * abs(float(cur)), 0.5):
                continue                  # stämmer redan: inget att fråga om
        out.append({"key": key, "learned": value, "configured": cur,
                    "confidence": conf, "n": n})
    return out
