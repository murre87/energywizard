"""
hindsight.py - facit i efterhand: hur nära det bästa möjliga låg styrningen?

Ärlig definition (2026-12-31): för varje helt dygn med tillräcklig täckning
jämförs tre kostnader för SAMMA köpta mängd el (kWh) och samma faktiska
timpriser (inkl. tidstariff och moms, samma prismodell som besparingskortet):

  1. vanlig hushållsprofil  - vad ett ostyrt hus hade betalat (savings.PROFILE)
  2. faktiskt               - vad huset verkligen betalade
  3. facit (hindsight)      - billigaste timmarna i efterhand, med timtak =
                              dygnets högsta uppmätta timförbrukning, så att
                              facit aldrig förutsätter mer effekt än huset
                              bevisligen använde den timmen.

  träff % = (profil - faktiskt) / (profil - facit)

100 % = lika bra som facit. 0 % = ingen tajmningsnytta mot profilen.
Negativ tajmning visas som 0 % med negativt belopp kvar i kr-fälten, aldrig
dold. Dygn utan minst 20 timmar pris+mätare, eller där facit knappt skiljer
sig från profilen (< 2 kr potential), räknas inte - ingen siffra utan
underlag. Facit är en övre gräns för tajmning, inte ett löfte: komfort,
batterislitage, solproduktion och säkring per fas ingår inte, och det sägs
rakt ut i gränssnittet. Elstöd och solel ingår aldrig här.
"""

MIN_HOURS = 20
MIN_POTENTIAL_KR = 2.0


def day_hindsight(hours, vat=1.0):
    """hours = [(timme, pris, köpt kWh, faktisk kostnad[, ev_kWh])] för ett dygn
    (tidstariff redan pålagd). -> dict eller None när underlaget inte räcker."""
    import savings
    clean = []
    for row in hours or []:
        h, p, k, c = row[:4]
        if p is None or k is None:
            continue
        clean.append((int(h), float(p), max(0.0, float(k)), float(c or 0.0)))
    if len({x[0] for x in clean}) < MIN_HOURS:
        return None
    kwh = sum(x[2] for x in clean)
    if kwh <= 0:
        return None
    prof = savings.profile_day(clean, min_hours=MIN_HOURS)
    if not prof:
        return None
    _, would_price, paid_price = prof
    cap = max(x[2] for x in clean)          # timtak: högsta uppmätta timme
    if cap <= 0:
        return None
    remaining, optimal = kwh, 0.0
    for _h, price, _k, _c in sorted(clean, key=lambda x: x[1]):
        take = min(cap, remaining)
        optimal += take * price
        remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-6:
        return None                          # facit når inte mängden: avstå
    vat = float(vat or 1.0)
    would_kr = would_price * kwh * vat
    actual_kr = paid_price * kwh * vat
    optimal_kr = optimal * vat
    potential = would_kr - optimal_kr
    if potential < MIN_POTENTIAL_KR:
        return None
    achieved = would_kr - actual_kr
    return {
        "kwh": round(kwh, 2),
        "would_kr": round(would_kr, 2),
        "actual_kr": round(actual_kr, 2),
        "optimal_kr": round(optimal_kr, 2),
        "achieved_kr": round(achieved, 2),
        "potential_kr": round(potential, 2),
        "pct": round(max(0.0, min(100.0, achieved / potential * 100.0)), 1),
    }


def summarize(day_rows):
    """Viktat facit över dygn: summa uppnått / summa potential. None utan dygn."""
    rows = [r for r in (day_rows or []) if r]
    if not rows:
        return None
    potential = sum(r["potential_kr"] for r in rows)
    achieved = sum(r["achieved_kr"] for r in rows)
    if potential < MIN_POTENTIAL_KR:
        return None
    return {
        "pct": round(max(0.0, min(100.0, achieved / potential * 100.0)), 1),
        "achieved_kr": round(achieved, 0),
        "potential_kr": round(potential, 0),
        "days": len(rows),
        "kwh": round(sum(r["kwh"] for r in rows), 0),
    }


def compute(conn, days=30):
    """Facit senaste `days` dygnen ur sensor_log, samma timdata som besparingen.
    None när inget dygn har tillräckligt underlag."""
    from local_sql import local_sql
    from sqlalchemy import text
    import savings
    by_day = {}
    for row in conn.execute(text(local_sql(savings._HOURLY_SQL)), {"days": int(days)}).fetchall():
        by_day.setdefault(row[0], []).append(row[1:])
    vf = savings.vat_factor()
    out = []
    for d in sorted(by_day):
        r = day_hindsight(savings.with_tou(d, by_day[d]), vat=vf)
        if r:
            r["day"] = d.isoformat()
            out.append(r)
    summary = summarize(out)
    if summary:
        summary["period_days"] = int(days)
    return summary
