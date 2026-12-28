"""Månadsrapport A Kvittot (#954, Emil valde A 2026-12-16).

En fryst rapport per avslutad månad i arkivet (Historik → Månadsrapporter i WD).
Rapporten genereras ur samma data/formler som Sparat-kortet (savings.py) men
begränsad till månaden. En KOMPLETT rapport fryses och ändras aldrig i
efterhand: arkivet i /data/energywizard.json (ew_settings "monthly_reports")
är sanningen, även om mätdata eller inställningar ändras senare. En rapport
där något tillfälligt felade eller ännu är okänt (nätfel den 2:a, elstödets
snittpris saknas, Grid Rewards obekräftad) fryses ALDRIG som fakta: den märks
preliminär med skälen, sparas preliminär i arkivet så den går att läsa, och
räknas om vid nästa läsning tills den är komplett (buggjakt 2026-12-18
punkt 20-21). Elstöd utanför förslaget (okt-dec 2026, rätt elområde) är
"gäller inte", aldrig "okänt" för alltid; månader efter kända perioden är
okända och preliminära tills sats/period är känd.

Uppdelning (samma som total nytta på startsidan, aldrig blandad):
- styrning: tajmning av köpt el mot vanlig hushållsprofil (+ spa-eco, undviken
  minusprisexport) - det EnergyWizard/Tibber flyttade till billiga timmar,
- solel: egenanvänd solel värderad till köppris + såld solel,
- Grid Rewards-ersättning: bara bekräftad/bokförd ersättning
  (grid_rewards-ledgern), aldrig gissad. Opt-in utan bokförd rad = "okänd",
  raden visas som okänd och A/B-jämförelsen uteblir,
- elstöd: uppskattat, egen post (electricity_support via savings).
Total nytta = summan av posterna (aldrig omärkt "besparing"). Solel och elstöd hade
funnits även utan smart styrning, så de ingår i total nytta men inte i
A/B/C-staplarnas besparing mot ostyrt (C) - det står rakt ut i rapporten.

A/B/C är nettokostnad (lägre bättre) med snitt kr/kWh (netto/köpta kWh) och
besparing mot C:
- A faktiskt (mätt): köpt minus sålt minus bekräftad Grid Rewards-ersättning.
- B EnergyWizard hade styrt även bilen (skuggsimulering): samma laddenergi per
  dygn omprisad till dygnets billigaste timmar (optimistiskt) respektive
  billigaste natt-/morgontimmar 22-06 (försiktigt), ingen ersättning.
  B visas med ± osäkerhet (halva spannet + 5 % av laddkostnaden); är
  skillnaden A-B inom osäkerheten säger rapporten "för nära att avgöra".
  Styrde EnergyWizard redan bilen (ingen Tibber-enhet) är B = A.
- C ingen smart styrning (referens): A + styrning + ersättning. Solel och
  elstöd som de var.

Leverans: den 2:a genereras förra månaden, pushnotis skickas (notifier.py,
HA + app-push, data bär månad + WD-länk #/historik/manadsrapport/ÅÅÅÅ-MM) och
mail skickas om en adress finns (registrerad eller vald i rapporten) OCH en
mailtjänst är konfigurerad. Mailtjänsten är användarens egen SMTP, antingen
via miljövariabler (EW_SMTP_HOST m.fl., vinner) eller inställd i webben
(ew_settings "monthly_smtp", bara ägaren; lösenordet visas aldrig tillbaka).
Utan SMTP köas mailet ärligt i stället för att låtsas skickat, och kön töms
automatiskt så fort en mailtjänst finns (drain_pending_mail). PDF genereras
lokalt (stdlib, ingen ny beroendekedja) och kan laddas ner utan mail.

Premiumgräns (mjuk, vald 2026-12-16 i väntan på Emils slutbeslut, #954):
arkivet, att läsa rapporten och PDF-nedladdning är öppen grund för alla, och
"Skicka till min e-post" på egen begäran likaså. Den AUTOMATISKA leveransen
den 2:a (pushnotis + mail utan att man ber om det) ingår när man registrerat
sig (premium); admin har allt. Utan registrering fryses rapporten ändå den
2:a och finns i arkivet — det sägs rakt ut i UI:t, inget låses i tysthet.
"""
import os
import re
import time
from datetime import date, datetime, timedelta

ARCHIVE_KEY = "monthly_reports"
EMAIL_KEY = "monthly_report_email"
PENDING_MAIL_KEY = "monthly_report_pending_mail"
SENT_KEY = "monthly_report_sent"          # {month: {"push": ts, "mail": ts}}
MAX_ARCHIVE_MONTHS = 60
SCHEMA = 1

MONTH_NAMES = ["januari", "februari", "mars", "april", "maj", "juni", "juli",
               "augusti", "september", "oktober", "november", "december"]
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class MonthlyReportError(ValueError):
    """Fel med text som går att visa för användaren."""


def valid_month(month) -> bool:
    return isinstance(month, str) and bool(_MONTH_RE.match(month))


def month_label(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{MONTH_NAMES[m - 1]} {y}"


def month_bounds(month: str):
    """(första dagen, första dagen nästa månad, antal dygn)."""
    y, m = int(month[:4]), int(month[5:7])
    first = date(y, m, 1)
    nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return first, nxt, (nxt - first).days


def prev_month(today: date) -> str:
    first = today.replace(day=1)
    prev = first - timedelta(days=1)
    return f"{prev.year:04d}-{prev.month:02d}"


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _round(v, nd=0):
    return None if v is None else round(float(v), nd)


# ---------- ren rapportbyggnad (testbar utan databas) ----------

def simulate_ev_shadow(days_ev):
    """Skuggsimulering av billaddningen, dygn för dygn.

    days_ev = [{ev_kwh, actual_cost_kr, hour_prices: [(timme, fullt köppris kr/kWh)],
                max_kw}] - faktisk laddkostnad mätt, timpriserna månadens.
    Samma laddenergi flyttas till billigaste timmarna vid uppmätt maxeffekt:
    optimistiskt = dygnets billigaste timmar, försiktigt = billigaste timmarna
    22-06 (bilen står hemma över natten; avresetider antas klarade eftersom
    laddningen ryms i fönstret vid maxeffekt, annars tas fler timmar med).
    Returnerar {actual_kr, optimistic_kr, conservative_kr, ev_kwh} eller None
    utan ladddata."""
    actual = optimistic = conservative = ev_total = 0.0
    used = 0
    for d in days_ev or []:
        ev = _num(d.get("ev_kwh")) or 0.0
        prices = [(int(h), float(p)) for h, p in (d.get("hour_prices") or []) if p is not None]
        if ev <= 0.05 or len(prices) < 12 or d.get("actual_cost_kr") is None:
            continue
        max_kw = max(1.0, _num(d.get("max_kw")) or 7.0)

        def cost(pool):
            left, total = ev, 0.0
            for _h, p in sorted(pool, key=lambda x: x[1]):
                take = min(left, max_kw)
                total += take * p
                left -= take
                if left <= 1e-9:
                    break
            if left > 1e-9:                      # fönstret räckte inte: resten till dyraste timmen i poolen
                total += left * max(p for _h, p in pool)
            return total

        night = [(h, p) for h, p in prices if h >= 22 or h < 6] or prices
        actual += float(d["actual_cost_kr"])
        optimistic += cost(prices)
        conservative += cost(night)
        ev_total += ev
        used += 1
    if not used:
        return None
    return {"actual_kr": round(actual, 2), "optimistic_kr": round(optimistic, 2),
            "conservative_kr": round(conservative, 2), "ev_kwh": round(ev_total, 1),
            "days": used}


def build_report(month, *, money, timing_kr, counted_days, solar_self_kr=0.0,
                 solar_sold_kr=0.0, solar_kwh=0.0, spa_eco_kr=0.0,
                 neg_export_kr=0.0, grid_rewards_kr=0.0, grid_rewards_unknown=False,
                 support_kr=None, support_status="na", ev_shadow=None,
                 tibber_steered=False, generated_ts=None, unit="kr",
                 incomplete=None):
    """Kvittot för en månad ur redan hämtade månadssiffror. Ren funktion.

    money = {bought_kwh, cost, sold_kwh, income, net} (mätt, savings-formeln).
    grid_rewards_kr=None + unknown=True betyder opt-in utan bekräftad
    ersättning: ingen siffra gissas, A drar inte av något och B uteblir.
    support_kr=None betyder okänd/väntande (visas separat, ingår inte).
    incomplete = [skäl] när något tillfälligt felade eller ännu är okänt:
    rapporten blir preliminär (frozen=False) och räknas om senare, den
    fryses aldrig som fakta."""
    if not valid_month(month):
        raise MonthlyReportError("Ogiltig månad (ÅÅÅÅ-MM)")
    _first, _nxt, days_in_month = month_bounds(month)
    bought = _num((money or {}).get("bought_kwh"))
    net_money = _num((money or {}).get("net"))
    if bought is None or net_money is None or not counted_days:
        raise MonthlyReportError("Ingen mätdata för månaden än")
    steering = float(timing_kr or 0) + float(spa_eco_kr or 0) + float(neg_export_kr or 0)
    solar = float(solar_self_kr or 0) + float(solar_sold_kr or 0)
    gr_unknown = bool(grid_rewards_unknown) or grid_rewards_kr is None
    gr = None if gr_unknown else float(grid_rewards_kr)
    support = None if support_kr is None else float(support_kr)

    a_net = net_money - (gr or 0.0)
    c_net = a_net + steering + (gr or 0.0)

    def scenario(key, net, bought_kwh, kind, uncertainty=None):
        return {"key": key, "kind": kind, "net_kr": _round(net),
                "bought_kwh": _round(bought_kwh, 1),
                "avg_kr_per_kwh": round(net / bought_kwh, 3) if bought_kwh and bought_kwh > 0.05 else None,
                "saved_vs_uncontrolled_kr": _round(c_net - net),
                "uncertainty_kr": _round(uncertainty)}

    a = scenario("a", a_net, bought, "measured")
    c = scenario("c", c_net, bought, "reference")
    b, verdict = None, None
    if gr_unknown:
        verdict = {"winner": None, "text": "Grid Rewards-ersättningen är okänd för månaden "
                                           "(ingen bekräftad avläsning bokförd), så jämförelsen "
                                           "mot att EnergyWizard styrt även bilen uteblir. "
                                           "Ersättning gissas aldrig."}
    elif not tibber_steered:
        b = scenario("b", a_net, bought, "same_as_a", uncertainty=0)
        verdict = {"winner": None, "text": "EnergyWizard styrde redan bilen den här månaden, "
                                           "så B är samma som A."}
    elif ev_shadow:
        sim_mid = (ev_shadow["optimistic_kr"] + ev_shadow["conservative_kr"]) / 2.0
        uncertainty = abs(ev_shadow["conservative_kr"] - ev_shadow["optimistic_kr"]) / 2.0 \
            + 0.05 * abs(ev_shadow["actual_kr"])
        b_net = a_net + (gr or 0.0) + (sim_mid - ev_shadow["actual_kr"])
        b = scenario("b", b_net, bought, "simulated", uncertainty=uncertainty)
        diff = b_net - a_net                     # positivt: A (Tibber) billigare
        if abs(diff) <= uncertainty:
            verdict = {"winner": None,
                       "text": f"För nära att avgöra: skillnaden är {abs(round(diff))} {unit} "
                               f"och osäkerheten ±{round(uncertainty)} {unit}."}
        elif diff > 0:
            verdict = {"winner": "a",
                       "text": f"Grid Rewards vann månaden med {round(diff)} {unit} "
                               f"(±{round(uncertainty)} {unit} osäkerhet i simuleringen)."}
        else:
            verdict = {"winner": "b",
                       "text": f"EnergyWizard hade vunnit månaden med {round(-diff)} {unit} "
                               f"om den styrt även bilen (±{round(uncertainty)} {unit} "
                               "osäkerhet i simuleringen)."}
    else:
        verdict = {"winner": None, "text": "Ingen uppmätt billaddning att simulera för månaden, "
                                           "så B uteblir."}

    items = [
        {"key": "steering", "kr": _round(steering)},
        {"key": "solar", "kr": _round(solar), "kwh": _round(solar_kwh, 1)},
        {"key": "grid_rewards", "kr": _round(gr), "unknown": gr_unknown},
        {"key": "support", "kr": _round(support), "status": support_status,
         "estimated": support is not None},
    ]
    total_ex_support = steering + solar + (gr or 0.0)
    incomplete = [str(x) for x in (incomplete or []) if str(x).strip()]
    # Besparingsflagga (veckokoll punkt 7): styrning över 0,75 kr per köpt
    # kWh visas som intervall tills köpta kWh verifierats.
    try:
        import savings as _savings
        steering_suspect = _savings.steering_interval(steering, bought)
    except Exception:
        steering_suspect = None
    return {
        "schema": SCHEMA, "month": month, "label": month_label(month),
        "generated_ts": float(generated_ts if generated_ts is not None else time.time()),
        "frozen": not incomplete, "preliminary": bool(incomplete),
        "incomplete": incomplete, "unit": unit,
        "counted_days": int(counted_days), "days_in_month": days_in_month,
        "partial": int(counted_days) < days_in_month,
        "money": {"bought_kwh": _round(bought, 1), "cost_kr": _round(_num(money.get("cost"))),
                  "sold_kwh": _round(_num(money.get("sold_kwh")), 1),
                  "income_kr": _round(_num(money.get("income"))),
                  "net_kr": _round(net_money)},
        "items": items,
        "steering_kr": _round(steering), "solar_kr": _round(solar),
        "steering_suspect": steering_suspect,
        "grid_rewards_kr": _round(gr), "grid_rewards_unknown": gr_unknown,
        "support_kr": _round(support), "support_status": support_status,
        "total_ex_support_kr": _round(total_ex_support),
        "total_kr": _round(total_ex_support + (support or 0.0)),
        "scenarios": {"a": a, "b": b, "c": c},
        "verdict": verdict,
        "ev_shadow": ev_shadow,
        "notes": [
            "Total nytta är summan av posterna, uppdelad på styrning, solel, "
            "Grid Rewards-ersättning och elstöd separat.",
            "Solel och elstöd hade funnits även utan smart styrning: de ingår i "
            "total nytta men inte i besparingen mot C (ingen smart styrning).",
            "A är mätt. B är en skuggsimulering av samma laddenergi till "
            "billigare timmar, utan ersättning, med osäkerhet. C är referensen "
            "utan smart styrning (bilen laddar vid hemkomst 17-21, värmen jämnt).",
            ("Rapporten är preliminär (" + "; ".join(incomplete) + ") och räknas "
             "om tills underlaget är komplett. Den fryses först då."
             if incomplete else
             "Rapporten är fryst när månaden stängs och ändras aldrig i efterhand."),
        ],
    }


# ---------- arkiv (fryst) ----------

def archive() -> dict:
    import ew_settings
    saved = ew_settings.get(ARCHIVE_KEY)
    return dict(saved) if isinstance(saved, dict) else {}


def archived(month):
    rep = archive().get(month)
    return rep if isinstance(rep, dict) else None


def archive_list() -> list:
    """Månaderna i arkivet, nyast först, med huvudtal för listan."""
    out = []
    for month in sorted(archive(), reverse=True):
        rep = archived(month)
        if rep:
            out.append({"month": month, "label": rep.get("label") or month_label(month),
                        "total_kr": rep.get("total_kr"),
                        "total_ex_support_kr": rep.get("total_ex_support_kr"),
                        "steering_kr": rep.get("steering_kr"),
                        "preliminary": bool(rep.get("preliminary"))
                        or rep.get("support_status") in ("unknown", "pending"),
                        "counted_days": rep.get("counted_days"),
                        "days_in_month": rep.get("days_in_month"),
                        "generated_ts": rep.get("generated_ts")})
    return out


def _suspect(rep) -> bool:
    """En arkiverad rapport som inte får stå som fakta: preliminär, eller
    fryst före punkt 20-21-fixen med elstödet okänt/väntande. Den räknas om
    och ersätts; en komplett fryst rapport rörs aldrig."""
    return bool(rep) and (bool(rep.get("preliminary"))
                          or rep.get("support_status") in ("unknown", "pending"))


def freeze(report: dict) -> dict:
    """Sparar rapporten i arkivet. En komplett fryst rapport skrivs aldrig
    över. En preliminär sparas preliminär (läsbar, men räknas om vid nästa
    läsning) och ersätter bara en äldre preliminär/okänd, aldrig en fryst."""
    import ew_settings
    month = report["month"]
    existing = archived(month)
    if existing and not _suspect(existing):
        return existing
    saved = archive()
    saved[month] = report
    for old in sorted(saved)[:-MAX_ARCHIVE_MONTHS]:
        saved.pop(old, None)
    ew_settings.update(**{ARCHIVE_KEY: saved})
    return report


def support_decision(month, settings, estimate_value, eligible):
    """(support_kr, status, incomplete_skäl|None) för rapportmånaden.

    eligible = electricity_support.month_eligible(settings, month).
    Utanför förslaget före/omkring kända perioden: "na" (gäller inte),
    aldrig "okänt" fryst för alltid. Efter kända perioden i Sverige:
    okänt + preliminärt tills sats/period är känd. Inom perioden utan
    uppskattning: väntande + preliminärt. Elstöd är uppskattat stöd,
    egen post - aldrig "stödtjänster".
    """
    if eligible:
        if estimate_value is None:
            return None, "pending", ("elstödets uppskattning saknas ännu "
                                     "(snittpris eller mätning)")
        return float(estimate_value), "estimated", None
    if month > "2026-12" and (settings or {}).get("country") == "SE":
        return None, "unknown", ("elstöd för månaden är ännu okänt "
                                 "(utanför kända perioden okt-dec 2026)")
    return 0.0, "na", None


def ev_day_prices(day, raw_hours, full_buy_cost):
    """EV-dygnets timpriser ur RÅA spotpriser (punkt 22).

    raw_hours = [(timme, spotpris, kWh, kostnad, ev_kWh)] UTAN tidstariff
    pålagd. full_buy_cost(spot, tid) lägger på tidstariff/nätavgift/skatt/
    moms exakt en gång. Matas i stället savings.with_tou-rader (tidstariffen
    redan på spotpriset) räknas tidstariffen två gånger - det var buggen.
    Returnerar {ev_kwh, actual_cost_kr, hour_prices, max_kw} eller None."""
    hour_prices, actual_cost, max_kw, ev_kwh = [], 0.0, 0.0, 0.0
    for x in raw_hours or []:
        h, price = int(x[0]), x[1]
        if price is None:
            continue
        full = full_buy_cost(float(price), datetime(day.year, day.month, day.day, h))
        hour_prices.append((h, full))
        ev_h = max(0.0, float(x[4] or 0)) if len(x) > 4 else 0.0
        ev_kwh += ev_h
        actual_cost += ev_h * full
        max_kw = max(max_kw, ev_h)       # kWh på en timme = snitteffekt kW
    if ev_kwh <= 0.05:
        return None
    return {"ev_kwh": ev_kwh, "actual_cost_kr": round(actual_cost, 2),
            "hour_prices": hour_prices, "max_kw": max_kw}


# ---------- generering ur databasen (månadsbegränsat, savings-formler) ----------

def generate(conn, month, now=None):
    """Bygger rapporten för en avslutad månad ur sensor_log. Sparar inte."""
    from sqlalchemy import text

    import nordpool
    import row_weight
    import savings
    from local_sql import local_sql

    # Tillfälliga fel/okända poster gör rapporten preliminär, aldrig fryst fel.
    incomplete = []
    # Tidsviktat som savings (gallrad historik summerar rätt); inre fönstret
    # en dag extra så sista radens vikt mäts mot raden efter månaden.
    _weighted_month = row_weight.weighted_sensor_log(
        "(timestamp AT TIME ZONE __EW_TIMEZONE__)::date >= :d0 "
        "AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date < :d1 + 1")

    if not valid_month(month):
        raise MonthlyReportError("Ogiltig månad (ÅÅÅÅ-MM)")
    first, nxt, _dim = month_bounds(month)
    params = {"d0": first, "d1": nxt}
    day_where = "(timestamp AT TIME ZONE __EW_TIMEZONE__)::date >= :d0 " \
                "AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date < :d1"

    # Tajmning + billaddning per timme (samma SQL-form som savings._HOURLY_SQL).
    hourly = conn.execute(text(local_sql(f"""
        SELECT (timestamp AT TIME ZONE __EW_TIMEZONE__)::date AS d,
               extract(hour FROM timestamp AT TIME ZONE __EW_TIMEZONE__)::int AS h,
               sum(price * ew_w_min) / NULLIF(sum(ew_w_min), 0) AS p,
               sum(GREATEST(net_power, 0) * ew_w_min) / 60000.0 AS kwh,
               sum(GREATEST(net_power, 0) * price * ew_w_min) / 60000.0 AS cost,
               sum(LEAST(COALESCE(ev_power_kw, 0) + COALESCE(ev_carport_power_kw, 0),
                         GREATEST(net_power, 0) / 1000.0) * ew_w_min) / 60.0 AS ev_kwh
        FROM {_weighted_month}
        WHERE price IS NOT NULL AND net_power IS NOT NULL
          AND abs(net_power) <= 60000 AND {day_where}
        GROUP BY 1, 2 ORDER BY 1, 2""")), params).fetchall()
    by_day = {}
    for row in hourly:
        by_day.setdefault(row[0], []).append(row[1:])
    vf = savings.vat_factor()
    timing_kr, counted, days_ev = 0.0, [], []
    for d in sorted(by_day):
        rows = savings.with_tou(d, by_day[d])
        r = savings.profile_day(rows, min_hours=12)
        if not r:
            continue
        day_row = savings.build_day(d.isoformat(), r[0], r[1], r[2], vat=vf)
        if not day_row:
            continue
        counted.append(d)
        timing_kr += day_row["saved_kr"]
        # Punkt 22: råa by_day-priser, aldrig with_tou-rows (dubbel tidstariff).
        ev_day = ev_day_prices(d, by_day[d], nordpool.full_buy_cost)
        if ev_day:
            days_ev.append(ev_day)
    if not counted:
        raise MonthlyReportError("Ingen mätdata för månaden än")

    # Pengar (köpt/sålt/netto) med samma formel som Ekonomi-sidan.
    buy = nordpool.sql_buy_cost_expr("price", "timestamp")
    sell = nordpool.sql_sell_income_expr("price", "timestamp")
    mrow = conn.execute(text(local_sql(f"""
        SELECT sum(GREATEST(net_power, 0) * ew_w_min) / 60000.0,
               sum(GREATEST(net_power, 0) * {buy} * ew_w_min) / 60000.0,
               sum(GREATEST(-net_power, 0) * ew_w_min) / 60000.0,
               sum(GREATEST(-net_power, 0) * {sell} * ew_w_min) / 60000.0
        FROM {_weighted_month}
        WHERE net_power IS NOT NULL AND price IS NOT NULL
          AND abs(net_power) <= 60000 AND {day_where}
          AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted)""")),
        {**params, "counted": counted}).fetchone()
    bk, cost, sk, inc = (float(x or 0) for x in mrow)
    money = {"bought_kwh": bk, "cost": cost, "sold_kwh": sk, "income": inc,
             "net": cost - inc}

    # Solel/spa/minusprisexport över samma räknade dygn som tajmningen
    # (samma frågor som savings.total_benefit, månadsbegränsade).
    solar_self = solar_sold = solar_kwh = spa_eco = neg_export = 0.0
    try:
        import solar_export
        import solar_validation
        rows = conn.execute(text(local_sql(f"""
            SELECT date_trunc('hour', timestamp AT TIME ZONE __EW_TIMEZONE__) AS h,
                   sum(CASE WHEN pv_power_w > 0 AND pv_power_w <= 60000
                            THEN GREATEST(pv_power_w + LEAST(net_power, 0), 0) * ew_w_min ELSE 0 END) / 60000.0 AS kwh,
                   sum(price * ew_w_min) / NULLIF(sum(ew_w_min), 0) AS p,
                   sum(pv_power_w * ew_w_min) / NULLIF(sum(ew_w_min), 0) AS pv_avg_w,
                   sum(GREATEST(pv_power_w, 0) * ew_w_min) / 60000.0 AS pv_kwh,
                   sum(ew_w_min) FILTER (WHERE pv_power_w > 60000) AS over_cap_min,
                   sum(ew_w_min) AS samples
            FROM {row_weight.weighted_sensor_log()} WHERE pv_power_w IS NOT NULL AND net_power IS NOT NULL
              AND price IS NOT NULL
              AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted)
            GROUP BY 1""")), {"counted": counted}).fetchall()
        check = solar_validation.assess(
            [(r[0].date(), r[0].hour, r[3], r[1], r[4], r[5])
             for r in rows if len(r) >= 7 and r[0] is not None and (r[6] or 0) >= 20],
            today=counted[-1])
        bad = set(check["bad_days"])
        for h, k, p, *_rest in rows:
            if k is None or p is None or k <= 0 or float(k) > 60.0:
                continue
            if len(_rest) >= 4 and (_rest[3] or 0) < 20:
                continue
            if h is not None and h.date() in bad:
                continue
            solar_self += float(k) * nordpool.full_buy_cost(float(p), h)
            solar_kwh += float(k)
        good = [d for d in counted if d not in bad]
        sold = conn.execute(text(local_sql(f"""
            SELECT sum({solar_export.solar_export_sql()} * {nordpool.sql_sell_income_expr('price', 'timestamp')} * ew_w_min) / 60000.0,
                   sum({solar_export.solar_export_sql()} * ew_w_min) / 60000.0
            FROM {row_weight.weighted_sensor_log()} WHERE net_power IS NOT NULL AND price IS NOT NULL
              AND net_power >= -60000
              AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted)""")),
            {"counted": counted}).fetchone()
        if sold and sold[1] and float(sold[1]) > 1:
            solar_sold = float(sold[0] or 0)
            solar_kwh += float(sold[1])
        if good:
            neg = conn.execute(text(local_sql(f"""
                SELECT sum(LEAST(pv_power_w * (100.0 - solar_limit_pct)
                                 / GREATEST(solar_limit_pct, 10.0), 10000.0)
                           * GREATEST(-({nordpool.sql_sell_income_expr('price', 'timestamp')}), 0)
                           * ew_w_min) / 60000.0
                FROM {row_weight.weighted_sensor_log()}
                WHERE price IS NOT NULL AND price < 0 AND solar_limit_pct IS NOT NULL
                  AND solar_limit_pct < 99 AND pv_power_w IS NOT NULL AND pv_power_w > 0
                  AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted)""")),
                {"counted": good}).fetchone()
            if neg and neg[0] and float(neg[0]) >= 1.0:
                neg_export = float(neg[0])
        buy_expr = nordpool.sql_buy_cost_expr("price", "timestamp")
        sp = conn.execute(text(local_sql(f"""
            SELECT sum(CASE WHEN spa_heater_running = 1 THEN COALESCE(spa_power_w, 3000) * ew_w_min ELSE 0 END) / 60000.0,
                   sum(ew_w_min) FILTER (WHERE spa_target IS NOT NULL AND spa_target <= 36.5) / 60.0,
                   sum(ew_w_min) FILTER (WHERE spa_target IS NOT NULL) / 60.0,
                   sum(({buy_expr}) * ew_w_min) FILTER (WHERE price IS NOT NULL)
                     / NULLIF(sum(ew_w_min) FILTER (WHERE price IS NOT NULL), 0)
            FROM {row_weight.weighted_sensor_log()} WHERE spa_target IS NOT NULL
              AND (timestamp AT TIME ZONE __EW_TIMEZONE__)::date = ANY(:counted)""")),
            {"counted": counted}).fetchone()
        if sp and len(sp) == 4 and sp[0] and sp[1] and sp[2] and sp[3] is not None:
            spa_kwh, eco_h, tot_h, avg_buy = (float(x) for x in sp)
            if eco_h >= 24.0 and spa_kwh > 10.0 and tot_h > 0:
                spa_kr = spa_kwh * 0.25 * min(1.0, eco_h / tot_h) * avg_buy
                if spa_kr >= 10.0:
                    spa_eco = spa_kr
    except Exception as e:
        # Solel/spa/minuspris kunde inte räknas den här gången: preliminär,
        # aldrig fryst som 0.
        incomplete.append("solel/spa kunde inte räknas vid genereringen")
        print(f"⚠️ Månadsrapport {month}: solel/spa-fel ({type(e).__name__}), rapporten blir preliminär.")
        try:
            conn.rollback()
        except Exception:
            pass

    # Grid Rewards: bara bokförd ersättning för månaden; opt-in med
    # Tibber-enhet utan rad = okänd (aldrig gissad).
    gr_kr, gr_unknown, tibber_steered = 0.0, False, False
    try:
        import grid_rewards
        rows = [r for r in grid_rewards.ledger() if r.get("period") == month]
        config = grid_rewards.load()
        tibber_steered = bool(config.get("opt_in")) and bool(
            grid_rewards.tibber_owned(config, time.time()))
        if rows:
            gr_kr = grid_rewards.ledger_total_kr(rows)
            tibber_steered = True
        elif tibber_steered:
            gr_kr, gr_unknown = None, True
    except Exception as e:
        incomplete.append("Grid Rewards kunde inte läsas vid genereringen")
        print(f"⚠️ Månadsrapport {month}: Grid Rewards-fel ({type(e).__name__}), rapporten blir preliminär.")
    if gr_unknown:
        incomplete.append("Grid Rewards-ersättningen är ännu obekräftad")

    # Elstöd (uppskattat stöd, egen post - aldrig "stödtjänster"): avgörs för
    # RAPPORTMÅNADEN, inte för nu. Utanför förslaget (före okt 2026, eller
    # okt-dec 2026 i fel elområde/land) gäller det inte: "na", aldrig "okänt"
    # fryst för alltid. Efter kända perioden (2027+) är sats/period okänd:
    # preliminär och omräkningsbar, inte gissad och inte fryst. Inom
    # perioden men utan snittpris/mätning: väntande + preliminär.
    support_kr, support_status = None, "unknown"
    try:
        import electricity_support as es
        settings = nordpool.cost_settings()
        eligible = es.month_eligible(settings, month)
        val = None
        if eligible:
            probe = now or datetime.now(es.STOCKHOLM)
            est = savings.support_estimate(conn, settings, probe)
            val = (est.get("by_month") or {}).get(month)
        support_kr, support_status, reason = support_decision(
            month, settings, val, eligible)
        if reason:
            incomplete.append(reason)
    except Exception as e:
        support_kr, support_status = None, "unknown"
        incomplete.append("elstödet kunde inte räknas vid genereringen")
        print(f"⚠️ Månadsrapport {month}: elstödsfel ({type(e).__name__}), rapporten blir preliminär.")
        try:
            conn.rollback()
        except Exception:
            pass

    unit = (nordpool.cost_settings() or {}).get("symbol") or "kr"
    rep = build_report(
        month, money=money, timing_kr=timing_kr, counted_days=len(counted),
        solar_self_kr=solar_self, solar_sold_kr=solar_sold, solar_kwh=solar_kwh,
        spa_eco_kr=spa_eco, neg_export_kr=neg_export,
        grid_rewards_kr=gr_kr, grid_rewards_unknown=gr_unknown,
        support_kr=support_kr, support_status=support_status,
        ev_shadow=simulate_ev_shadow(days_ev), tibber_steered=tibber_steered,
        unit="kr" if unit == "SEK" else unit, incomplete=incomplete)
    # Pristillägg per hus: obekräftade tillägg märks i rapporten som
    # obekräftat (status vid genereringen; frysta månader ändras inte
    # i efterhand). Total nytta är aldrig omärkt besparing och elstöd
    # är uppskattat stöd som egen post.
    try:
        import ew_settings
        import price_contract
        rep["price_contract"] = price_contract.status(
            ew_settings.load(), nordpool.cost_settings())
        if not rep["price_contract"]["confirmed"]:
            rep["notes"].append(
                "Pristilläggen är obekräftade för det här huset: total "
                "nytta är räknad med tillägg ingen bekräftat mot "
                "elavtalet. Bekräfta dem under Inställningar -> Elpris "
                "och avgifter, så blir siffran exakt i stället för "
                "ett intervall.")
    except Exception:
        pass
    return rep


def get_or_generate(conn, month):
    """Komplett fryst rapport om den finns. En preliminär (eller äldre fryst
    med elstödet okänt) räknas om varje gång tills den är komplett och då
    fryses den; faller omräkningen returneras den arkiverade preliminära
    hellre än ett fel, men den låtsas aldrig vara fryst."""
    existing = archived(month)
    if existing and not _suspect(existing):
        return existing
    if not valid_month(month):
        raise MonthlyReportError("Ogiltig månad (ÅÅÅÅ-MM)")
    _first, nxt, _dim = month_bounds(month)
    try:
        from local_sql import installation_timezone
        today = datetime.now(installation_timezone()).date()
    except Exception:
        today = date.today()
    if today < nxt:
        raise MonthlyReportError("Månaden är inte slut än - rapporten fryses när den stängs")
    try:
        return freeze(generate(conn, month))
    except Exception:
        if existing:
            return existing
        raise


# ---------- text, PDF och mail ----------

def _fmt(v, unit="kr"):
    if v is None:
        return "okänt"
    return f"{round(float(v)):,}".replace(",", " ") + f" {unit}"


def _steering_text(rep: dict, unit: str) -> str:
    """Styrningen som exakt siffra, eller intervall med förklaring när
    besparingsflaggan slagit till (punkt 7)."""
    suspect = rep.get("steering_suspect") if isinstance(rep, dict) else None
    if isinstance(suspect, dict) and suspect.get("low_kr") is not None:
        return (f"{_fmt(suspect.get('low_kr'), unit)}–{_fmt(suspect.get('high_kr'), unit)} "
                f"(intervall: styrningsnyttan är över 0,75 {unit} per köpt kWh, "
                "så köpta kWh kan vara undermätta och siffran visas inte som exakt "
                "förrän mätaren verifierats)")
    return _fmt(rep.get("steering_kr"), unit)


def report_lines(rep: dict) -> list:
    """Kvittot som textrader (mail + PDF delar samma innehåll)."""
    unit = rep.get("unit") or "kr"
    lines = [f"EnergyWizard - Månadsrapport {rep['label']}"
             + (" (preliminär)" if rep.get("preliminary") else ""),
             f"{rep['counted_days']} av {rep['days_in_month']} dygn räknade"
             + (f" - preliminär: {'; '.join(rep.get('incomplete') or [])}. "
                "Räknas om tills underlaget är komplett."
                if rep.get("preliminary") else ""),
             "",
             f"{_fmt(rep.get('total_kr'), unit)} total nytta (styrning + solel + Grid Rewards + uppskattat elstöd, var för sig nedan)",
             f"  EnergyWizard styrning: {_steering_text(rep, unit)}",
             f"  Solel: {_fmt(rep.get('solar_kr'), unit)}"]
    if rep.get("grid_rewards_unknown"):
        lines.append("  Grid Rewards-ersättning: okänd (ingen bekräftad avläsning bokförd)")
    else:
        lines.append(f"  Grid Rewards-ersättning: {_fmt(rep.get('grid_rewards_kr'), unit)}")
    if rep.get("support_status") == "na":
        lines.append("  Elstöd: gäller inte för månaden")
    elif rep.get("support_kr") is None:
        lines.append("  Elstöd: okänt ännu (uppskattning saknas)")
    else:
        lines.append(f"  Elstöd (uppskattat, separat): {_fmt(rep.get('support_kr'), unit)}")
    lines += ["", "Nettokostnad - lägre är bättre (snitt = netto / köpta kWh):"]
    names = {"a": "A Faktiskt (mätt)", "b": "B EnergyWizard hade styrt även bilen (simulerat)",
             "c": "C Ingen smart styrning (referens)"}
    for key in ("a", "b", "c"):
        s = (rep.get("scenarios") or {}).get(key)
        if not s:
            lines.append(f"  {names[key]}: uteblir (se nedan)")
            continue
        unc = f" ±{round(s['uncertainty_kr'])} {unit}" if s.get("uncertainty_kr") else ""
        avg = (f"{s['avg_kr_per_kwh']:.3f}".replace(".", ",")
               if s.get("avg_kr_per_kwh") is not None else "-")
        lines.append(f"  {names[key]}: {_fmt(s['net_kr'], unit)}{unc}, snitt {avg} {unit}/kWh, "
                     f"besparing mot C {_fmt(s['saved_vs_uncontrolled_kr'], unit)}")
    if rep.get("verdict"):
        lines += ["", rep["verdict"]["text"]]
    m = rep.get("money") or {}
    lines += ["",
              f"Köpt {m.get('bought_kwh')} kWh, sålt {m.get('sold_kwh')} kWh.",
              "",
              "Så räknade vi:"]
    lines += [f"- {n}" for n in rep.get("notes") or []]
    lines += ["", "Rapporten finns i EnergyWizard under Historik → Månadsrapporter "
                  f"→ {rep['label']}."]
    return lines


def report_text(rep: dict) -> str:
    return "\n".join(report_lines(rep))


def _pdf_lines(rep):
    """Rapportraderna brutna så inget klipps i PDF:en (medel pengar).

    WinAnsi/Helvetica saknar t.ex. ł (PLN zł) och č (CZK Kč): de skrivs
    med närmaste latinska bokstav (zl/Kc) i stället för tyst '?'. Långa
    rader bryts med indrag, alla rader tas med (flera sidor vid behov)."""
    import textwrap
    trans = {"ł": "l", "Ł": "L", "č": "c", "Č": "C", "→": "->", "±": "+/-",
             "–": "-", "—": "-", "€": "EUR"}
    out = []
    for i, line in enumerate(report_lines(rep)):
        text = line
        for k, v in trans.items():
            text = text.replace(k, v)
        text = text.encode("cp1252", "replace").decode("cp1252")
        if not text.strip():
            out.append((i, ""))
            continue
        indent = "  " if text.startswith("  ") else ""
        wrapped = textwrap.wrap(text.strip(), width=92,
                                subsequent_indent=indent + "  ") or [""]
        for j, w in enumerate(wrapped):
            out.append((i, (indent + w) if j == 0 else w))
    return out


def report_pdf(rep: dict) -> bytes:
    """Minimal PDF (stdlib): Helvetica, WinAnsi så å/ä/ö fungerar.
    Kvittot som text - samma rader som mailet, aldrig andra siffror.
    Inget klipps: långa rader bryts och texten fortsätter på nästa sida."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    pages, stream, y = [], ["BT /F1 16 Tf 48 792 Td (EnergyWizard) Tj ET"], 758
    for i, line in _pdf_lines(rep):
        if y < 48:
            pages.append(stream)
            stream, y = [], 792
        size = 13 if i == 0 else 10.5
        bold = "F2" if i in (0, 3) else "F1"
        if line:
            stream.append(f"BT /{bold} {size} Tf 48 {y} Td ({esc(line)}) Tj ET")
        y -= 15 if line else 9
    pages.append(stream)
    contents = ["\n".join(st).encode("cp1252", "replace") for st in pages]
    # Objekt: 1 katalog, 2 sidor, 3.. sidobjekt, därefter innehåll, sist fonter.
    n = len(contents)
    font1, font2 = 3 + 2 * n, 4 + 2 * n
    kids = " ".join(f"{3 + i} 0 R" for i in range(n))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode()]
    for i in range(n):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Contents {3 + n + i} 0 R /Resources << /Font "
            f"<< /F1 {font1} 0 R /F2 {font2} 0 R >> >> >>".encode())
    for content in contents:
        objects.append(b"<< /Length " + str(len(content)).encode()
                       + b" >>\nstream\n" + content + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)

def saved_email():
    """Adressen rapporten ska till: vald i rapporten, annars registrerad."""
    import ew_settings
    chosen = ew_settings.get(EMAIL_KEY)
    if isinstance(chosen, str) and chosen.strip():
        return chosen.strip()
    try:
        import portal_signup
        return portal_signup.state().get("email")
    except Exception:
        return None


SMTP_KEY = "monthly_smtp"


def mail_settings() -> dict:
    """SMTP-inställningen som gäller: miljövariabler vinner över webbens
    sparade (en extern mailtjänst kan alltså kopplas på endera vägen).
    Lösenordet ingår här för sändningen men lämnas aldrig ut via API:t."""
    saved = {}
    try:
        import ew_settings
        raw = ew_settings.get(SMTP_KEY)
        saved = dict(raw) if isinstance(raw, dict) else {}
    except Exception:
        saved = {}
    def pick(env, key, default=""):
        return (os.environ.get(env, "") or "").strip() or str(saved.get(key) or default).strip()
    try:
        port = int(pick("EW_SMTP_PORT", "port", "587"))
    except ValueError:
        port = 587
    starttls_raw = pick("EW_SMTP_STARTTLS", "starttls", "1").lower()
    return {"host": pick("EW_SMTP_HOST", "host"), "port": port,
            "user": pick("EW_SMTP_USER", "user"),
            "password": os.environ.get("EW_SMTP_PASSWORD", "") or str(saved.get("password") or ""),
            "from": pick("EW_SMTP_FROM", "from", "energywizard@localhost"),
            "starttls": starttls_raw not in ("0", "false", "no"),
            "source": "env" if os.environ.get("EW_SMTP_HOST", "").strip()
                      else "settings" if saved.get("host") else None}


def mail_configured() -> bool:
    return bool(mail_settings()["host"])


def save_mail_settings(raw) -> dict:
    """Sparar webbens SMTP-inställning (bara ägaren, webben grindar).
    Tomt lösenord behåller det sparade; tom host kopplar bort tjänsten.
    Returnerar den publika vyn utan lösenord."""
    import ew_settings
    raw = raw if isinstance(raw, dict) else {}
    prev = ew_settings.get(SMTP_KEY)
    prev = dict(prev) if isinstance(prev, dict) else {}
    host = str(raw.get("host") or "").strip()[:200]
    if not host:
        ew_settings.update(**{SMTP_KEY: None})
        return public_mail_settings()
    try:
        port = int(raw.get("port") or 587)
    except (TypeError, ValueError):
        raise MonthlyReportError("SMTP-porten ska vara ett tal (oftast 587).")
    if not 1 <= port <= 65535:
        raise MonthlyReportError("SMTP-porten ska vara mellan 1 och 65535.")
    password = str(raw.get("password") or "")
    ew_settings.update(**{SMTP_KEY: {
        "host": host, "port": port,
        "user": str(raw.get("user") or "").strip()[:200],
        "password": password if password else prev.get("password") or "",
        "from": str(raw.get("from") or "").strip()[:200] or "energywizard@localhost",
        "starttls": raw.get("starttls") is not False}})
    return public_mail_settings()


def public_mail_settings() -> dict:
    """Mailtjänstens läge för UI:t — ärligt, utan lösenord."""
    s = mail_settings()
    return {"configured": bool(s["host"]), "host": s["host"], "port": s["port"],
            "user": s["user"], "from": s["from"], "starttls": s["starttls"],
            "source": s["source"], "has_password": bool(s["password"]),
            "pending": len(pending_mail())}


def pending_mail() -> list:
    import ew_settings
    saved = ew_settings.get(PENDING_MAIL_KEY)
    return list(saved) if isinstance(saved, list) else []


def delivery_entitled() -> bool:
    """Automatisk leverans (push + mail den 2:a) är premium/registrerad;
    admin har allt. Arkiv/läsning/PDF och manuellt mail är öppen grund."""
    try:
        import portal_signup
        return portal_signup.entitled()
    except Exception:
        return False


def delivery_info() -> dict:
    entitled = delivery_entitled()
    return {"entitled": entitled, "archive_open": True, "pdf_open": True,
            "manual_email_open": True,
            "text": ("Månadsrapporten skickas automatiskt den 2:a (notis + e-post "
                     "om mailtjänst är kopplad) och finns alltid i arkivet här."
                     if entitled else
                     "Rapporten fryses den 2:a och finns alltid att läsa och ladda "
                     "ner som PDF här. Automatisk notis och e-post den 2:a ingår "
                     "när du registrerar dig.")}


def send_email(rep: dict, address: str, smtp_factory=None) -> dict:
    """Skickar kvittot + PDF via SMTP om EW_SMTP_HOST är satt. Utan mailtjänst
    köas det ärligt (pending) - det låtsas aldrig vara skickat."""
    import news_signup
    address = str(address or "").strip().lower()
    if not news_signup.valid_email(address):
        raise MonthlyReportError("Skriv en giltig e-postadress.")
    if not mail_configured() and smtp_factory is None:
        import ew_settings
        pending = ew_settings.get(PENDING_MAIL_KEY)
        pending = list(pending) if isinstance(pending, list) else []
        pending = [p for p in pending
                   if not (p.get("month") == rep["month"] and p.get("email") == address)]
        pending.append({"month": rep["month"], "email": address, "ts": int(time.time())})
        ew_settings.update(**{PENDING_MAIL_KEY: pending})   # kön trunceras aldrig tyst
        return {"ok": False, "queued": True, "reason": "mail_not_configured",
                "message": "Ingen mailtjänst är kopplad ännu, så mailet är köat och "
                           "skickas när den finns. Ladda ner PDF:en så länge."}
    from email.message import EmailMessage
    cfg = mail_settings()
    msg = EmailMessage()
    msg["Subject"] = f"EnergyWizard månadsrapport {rep['label']}"
    msg["From"] = cfg["from"]
    msg["To"] = address
    msg.set_content(report_text(rep))
    msg.add_attachment(report_pdf(rep), maintype="application", subtype="pdf",
                       filename=f"energywizard-manadsrapport-{rep['month']}.pdf")
    host = cfg["host"] or "localhost"
    port = cfg["port"]
    if smtp_factory is not None:
        smtp = smtp_factory(host, port)
    else:
        import smtplib
        smtp = smtplib.SMTP(host, port, timeout=20)
    try:
        if cfg["starttls"]:
            try:
                smtp.starttls()
            except Exception as e:
                # Aldrig klartext-login efter ett STARTTLS-fel: lösenordet
                # skulle gå oskyddat. Mailet köas/försöks igen i stället.
                raise MonthlyReportError(
                    f"SMTP-servern vägrade kryptering (STARTTLS): {e}. "
                    "Ingen inloggning gjordes.") from e
        if cfg["user"]:
            smtp.login(cfg["user"], cfg["password"])
        smtp.send_message(msg)
    finally:
        try:
            smtp.quit()
        except Exception:
            pass
    return {"ok": True, "queued": False, "email": address}


def drain_pending_mail(smtp_factory=None, mail_fn=None) -> dict:
    """Tömmer mailkön när en mailtjänst finns: köade rapporter skickas på
    riktigt och tas bort ur kön; misslyckade ligger kvar med fel och
    försöksräknare (aldrig tyst tappade, aldrig låtsade skickade). Utan
    mailtjänst rörs ingenting."""
    result = {"sent": 0, "failed": 0, "pending": 0, "configured": mail_configured()}
    queue = pending_mail()
    if not queue:
        return result
    if not result["configured"] and smtp_factory is None and mail_fn is None:
        result["pending"] = len(queue)
        return result
    import ew_settings
    left = []
    for item in queue:
        rep = archived(item.get("month") or "")
        if rep is None:
            left.append({**item, "error": "rapporten finns inte i arkivet"})
            result["failed"] += 1
            continue
        try:
            if mail_fn is not None:
                outcome = mail_fn(rep, item.get("email"))
            else:
                outcome = send_email(rep, item.get("email"), smtp_factory=smtp_factory)
            if outcome.get("ok"):
                result["sent"] += 1
            else:
                left.append({**item, "error": outcome.get("message") or "okänt fel",
                             "attempts": int(item.get("attempts") or 0) + 1})
                result["failed"] += 1
        except Exception as e:
            left.append({**item, "error": str(e)[:160],
                         "attempts": int(item.get("attempts") or 0) + 1})
            result["failed"] += 1
    ew_settings.update(**{PENDING_MAIL_KEY: left})   # misslyckade ligger kvar, alla
    result["pending"] = len(left)
    return result


def notification_text(rep: dict):
    unit = rep.get("unit") or "kr"
    title = (f"🧾 Månadsrapporten för {rep['label']} är preliminär"
             if rep.get("preliminary") else
             f"🧾 Månadsrapporten för {rep['label']} är klar")
    msg = ((f"Preliminär total nytta {_fmt(rep.get('total_kr'), unit)} "
            if rep.get("preliminary") else
            f"Total nytta {_fmt(rep.get('total_kr'), unit)} ")
           + f"(styrning {_steering_text(rep, unit)}, solel "
           f"{_fmt(rep.get('solar_kr'), unit)}"
           + (", Grid Rewards okänd" if rep.get("grid_rewards_unknown")
              else f", Grid Rewards {_fmt(rep.get('grid_rewards_kr'), unit)}")
           + f"). Öppna Historik → Månadsrapporter → {rep['label']} i EnergyWizard.")
    return title, msg


def deep_link(month: str) -> str:
    return f"#/historik/manadsrapport/{month}"


# ---------- den 2:a: generera, notis, mail ----------

def _sent_state() -> dict:
    import ew_settings
    saved = ew_settings.get(SENT_KEY)
    return dict(saved) if isinstance(saved, dict) else {}


def due_months(today) -> list:
    """Månader som ska frysas/levereras: förra månaden plus missade äldre
    månader (motorn nere över ett månadsskifte). Luckor fylls bara mellan
    äldsta arkiverade månaden och förra månaden - månader före installationen
    uppfinns aldrig. Högst 12 månader ikapp per körning."""
    prev = prev_month(today)
    months = {prev}
    try:
        archived_months = sorted(m for m in archive() if valid_month(m))
    except Exception:
        archived_months = []
    if archived_months:
        y, m = int(archived_months[0][:4]), int(archived_months[0][5:7])
        while f"{y:04d}-{m:02d}" < prev:
            months.add(f"{y:04d}-{m:02d}")
            m += 1
            if m > 12:
                y, m = y + 1, 1
    sent = _sent_state()
    for month, state in sent.items():
        if valid_month(month) and month < prev and not (
                isinstance(state, dict) and state.get("push") and state.get("mail")):
            months.add(month)
    return sorted(months)[-12:]


def maybe_send_due(now=None, conn_factory=None, send_fn=None, mail_fn=None,
                   entitled=None) -> dict:
    """Från och med den 2:a, dagtid: frys/leverera förra månaden och ta
    ikapp missade äldre månader (äldst först). Resultatet är förra
    månadens, med caught_up-listan för de äldre."""
    try:
        from local_sql import installation_timezone
        local_now = now or datetime.now(installation_timezone())
    except Exception:
        local_now = now or datetime.now()
    if local_now.day < 2 or not (8 <= local_now.hour <= 20):
        return {"month": None, "generated": False, "push": False, "mail": None,
                "entitled": delivery_entitled() if entitled is None else bool(entitled)}
    result = None
    caught_up = []
    for month in due_months(local_now.date()):
        r = _maybe_send_month(month, now=local_now, conn_factory=conn_factory,
                              send_fn=send_fn, mail_fn=mail_fn, entitled=entitled)
        if month == prev_month(local_now.date()):
            result = r
        else:
            caught_up.append(month)
    if result is None:
        result = {"month": prev_month(local_now.date()), "generated": False,
                  "push": False, "mail": None,
                  "entitled": delivery_entitled() if entitled is None else bool(entitled)}
    result["caught_up"] = caught_up
    return result


def _maybe_send_month(month, now=None, conn_factory=None, send_fn=None, mail_fn=None,
                      entitled=None) -> dict:
    """Från och med den 2:a: frys förra månaden (alla), töm mailkön om en
    mailtjänst kopplats på, och — bara med registrering/premium eller admin —
    skicka pushnotis en gång och mail om adress + mailtjänst finns (annars
    köas mailet ärligt). Utan registrering finns rapporten i arkivet och
    leveransen sägs vara premium i UI:t, den låtsas aldrig vara skickad.
    Dagtid 8-20, högst ett försök per dygn och månad tills notisen levererats."""
    result = {"month": None, "generated": False, "push": False, "mail": None,
              "entitled": delivery_entitled() if entitled is None else bool(entitled)}
    try:
        from local_sql import installation_timezone
        local_now = now or datetime.now(installation_timezone())
    except Exception:
        local_now = now or datetime.now()
    if local_now.day < 2 or not (8 <= local_now.hour <= 20):
        return result
    result["month"] = month
    sent = _sent_state().get(month) or {}
    if sent.get("push") and sent.get("mail"):
        return result
    rep = archived(month)
    if rep is None or _suspect(rep):
        # Preliminär/okänd räknas om vid varje försök tills den är komplett
        # och fryses; den gamla preliminära står kvar om omräkningen faller.
        try:
            if conn_factory is not None:
                conn_ctx = conn_factory()
            else:
                from database_engine import engine
                conn_ctx = engine.connect()
            with conn_ctx as conn:
                rep = get_or_generate(conn, month)
            result["generated"] = True
        except Exception as e:
            result["error"] = str(e)[:160]
            return result
    # Köade mail (manuella eller tidigare automatiska) skickas så fort en
    # mailtjänst finns, oavsett premium: användaren har redan bett om dem.
    try:
        result["drained"] = drain_pending_mail(mail_fn=mail_fn)
    except Exception as e:
        result["drained"] = {"sent": 0, "failed": 0, "error": str(e)[:160]}
    if not result["entitled"]:
        result["mail"] = {"ok": False, "reason": "premium",
                          "message": delivery_info()["text"]}
        return result
    import ew_settings
    # Preliminär levereras märkt en gång; den slutliga leveransen väntar
    # tills rapporten är komplett, så ett tillfälligt fel den 2:a aldrig
    # blir den enda (felaktiga) rapporten användaren får.
    preliminary = bool(rep.get("preliminary")) or _suspect(rep)
    result["preliminary"] = preliminary
    push_key = "push_prelim" if preliminary else "push"
    mail_key = "mail_prelim" if preliminary else "mail"
    last_try = float(sent.get("last_try") or 0)
    if not sent.get(push_key) and time.time() - last_try < 86400 and last_try:
        return result
    sent = {**sent, "last_try": int(time.time())}
    if not sent.get(push_key):
        title, msg = notification_text(rep)
        sender = send_fn
        if sender is None:
            import notifier
            link = deep_link(month)
            sender = lambda t, m: notifier.send_emil(  # noqa: E731
                t, m, {"tag": f"monthly_report_{month}", "url": link,
                       "clickAction": link, "monthly_report": month}, key="system")
        if sender(title, msg):
            sent[push_key] = int(time.time())
            result["push"] = True
    if not sent.get(mail_key):
        address = saved_email()
        if address:
            mailer = mail_fn or send_email
            try:
                outcome = mailer(rep, address)
                result["mail"] = outcome
                if outcome.get("ok"):
                    sent[mail_key] = int(time.time())
            except Exception as e:
                result["mail"] = {"ok": False, "error": str(e)[:160]}
        else:
            result["mail"] = {"ok": False, "reason": "no_email",
                              "message": "Ingen e-postadress registrerad eller vald."}
    state = _sent_state()
    state[month] = sent
    ew_settings.update(**{SENT_KEY: state})
    return result
