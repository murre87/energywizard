"""Pristillägg per hus: bekräftat avtal eller obekräftad uppskattning.

Rotorsaken (planner-lärdom 3, 2026-12-23): standardvärdena för Sverige
(0,62675 kr/kWh vid köp, 0,02125 vid försäljning) såg ut som fakta så
fort de stod i inställningarna - även när de var kopierade från ett
annat hus. Ett hus hade exakt samma tillägg som ett annat hus, fast
nätbolag, säkring och elavtal skiljer sig. Besparingen räknades sedan
som en exakt siffra på obekräftade tillägg.

Regeln här: ett pristillägg är bekräftat först när ägaren uttryckligen
bekräftat det (ett tryck: "Detta är mitt avtal", nätbolagets prislista
eller nätbolagets nätnytta). Bekräftelsen sparar värdena den gäller;
ändras ett värde efteråt faller bekräftelsen för det fältet automatiskt
- den kan aldrig följa med tyst till ett nytt, obekräftat värde.
Standard, kopierat och inskrivet-men-obekräftat märks alla obekräftat,
och total nytta visas då som intervall (se interval_kr) i stället för
en exakt siffra.

Ren logik utan I/O - testas i tests/test_planner_lardom_3_4.py.
"""

EPS = 1e-9

# Poster i total nytta vars värde beror på pristilläggen, med vilket
# tillägg: egenanvänd solel och spa-eco värderas till fullt köppris
# (innehåller köptillägget), såld solel innehåller säljtillägget
# (nätnyttan). Tajmningen beror INTE på ett konstant tillägg: samma
# köpta kWh jämförs på båda sidor, så tillägget tar ut sig självt.
# Undviken minusprisexport beror på säljtillägget åt andra hållet och
# lämnas utanför intervallet (det vidgar aldrig intervallet felaktigt,
# det gör det bara smalare än hela osäkerheten - sägs i UI-texten).
BUY_ITEMS = ("solar_self", "spa_eco")
SELL_ITEMS = ("solar_sold",)


def _close(a, b):
    try:
        return a is not None and b is not None and abs(float(a) - float(b)) <= 1e-6
    except (TypeError, ValueError):
        return False


def _schedule_equal(a, b):
    def norm(rows):
        return [(str(r.get("from")), float(r.get("ore"))) for r in (rows or [])
                if isinstance(r, dict) and r.get("ore") is not None]
    try:
        return norm(a) == norm(b)
    except (TypeError, ValueError):
        return False


def status(settings, cost):
    """Bekräftelsestatus för husets pristillägg.

    settings = ew_settings (dict), cost = nordpool.cost_settings().
    Returnerar buy/sell var för sig: ett bekräftat nätbolag bekräftar
    köptillägget men säger inget om nätnyttan, och tvärtom."""
    settings = settings or {}
    cost = cost or {}
    record = settings.get("price_contract_confirmed")
    record = record if isinstance(record, dict) else {}
    buy = cost.get("buy_extra")
    sell_base = cost.get("sell_extra_base", cost.get("sell_extra"))
    schedule = cost.get("sell_extra_schedule") or []
    buy_confirmed = _close(record.get("buy_extra"), buy)
    if not buy_confirmed:
        # Nätbolag bekräftat mot prislistan (#1022): köptillägget är
        # bekräftat så länge det fortfarande är prislistans värde.
        grid = settings.get("grid_operator")
        if isinstance(grid, dict) and grid.get("buy_extra_ore") is not None:
            buy_confirmed = _close(float(grid["buy_extra_ore"]) / 100.0, buy)
    sell_confirmed = (_close(record.get("sell_extra_base"), sell_base)
                      and _schedule_equal(record.get("sell_extra_schedule"), schedule))
    if not sell_confirmed:
        # Nätnytta bekräftad mot nätbolaget (t.ex. Jönköping Energi
        # 1,7 -> 2,7 öre 2027-01-01): säljdelen är bekräftad så länge
        # värdena fortfarande är nätbolagets.
        benefit = settings.get("grid_benefit")
        if isinstance(benefit, dict) and benefit.get("sell_extra_ore") is not None:
            sell_confirmed = (_close(float(benefit["sell_extra_ore"]) / 100.0, sell_base)
                              and _schedule_equal(benefit.get("sell_extra_schedule"), schedule))
    explicit = (settings.get("price_buy_extra") is not None
                or settings.get("price_sell_extra") is not None)
    return {
        "confirmed": bool(buy_confirmed and sell_confirmed),
        "buy_confirmed": bool(buy_confirmed),
        "sell_confirmed": bool(sell_confirmed),
        "buy_extra": buy,
        "sell_extra_base": sell_base,
        "sell_extra_schedule": schedule,
        # "standard" = inget inskrivet, landets standard används.
        # "unconfirmed" = värden står där men ingen har bekräftat att de
        # är husets eget avtal (kan vara kopierade från ett annat hus).
        "source": "confirmed" if (buy_confirmed and sell_confirmed)
                  else "unconfirmed" if explicit else "standard",
        "confirmed_at": record.get("confirmed_at"),
    }


def confirm_record(cost, today, parts=("buy", "sell"), existing=None):
    """Bekräftelsen ett tryck sparar: värdena den gäller, per del.

    parts styr vilka fält trycket bekräftar - nätbolagets prislista
    bekräftar bara köp, nätnyttan bara försäljning, "Detta är mitt
    avtal" båda. Andra delens gamla bekräftelse behålls."""
    cost = cost or {}
    record = dict(existing) if isinstance(existing, dict) else {}
    if "buy" in parts:
        record["buy_extra"] = cost.get("buy_extra")
    if "sell" in parts:
        record["sell_extra_base"] = cost.get("sell_extra_base", cost.get("sell_extra"))
        record["sell_extra_schedule"] = list(cost.get("sell_extra_schedule") or [])
    record["confirmed_at"] = str(today)[:10]
    return record


def interval_kr(total_kr, items, cost):
    """Total nytta som intervall när tilläggen är obekräftade: (låg, hög).

    Ändpunkterna är exakt aritmetik, inga påhittade gränser: den ena
    änden är totalen utan pristillägg alls, den andra totalen med de
    obekräftade tilläggen inräknade. Intervallet säger alltså hur stor
    del av siffran som hänger på tillägg ingen bekräftat - det lovar
    inte att det riktiga avtalet ligger innanför."""
    buy = float((cost or {}).get("buy_extra") or 0.0)
    sell = float((cost or {}).get("sell_extra") or 0.0)
    dependent = 0.0
    for item in items or []:
        kwh = float(item.get("kwh") or 0.0)
        if item.get("key") in BUY_ITEMS:
            dependent += kwh * buy
        elif item.get("key") in SELL_ITEMS:
            dependent += kwh * sell
    without = float(total_kr) - dependent
    return (round(min(without, float(total_kr)), 0),
            round(max(without, float(total_kr)), 0))


def attach(benefit, settings, cost):
    """Lägger price_contract på total-nytta-svaret (savings.total_benefit).

    Bekräftat avtal: bara status, ingen intervall-siffra att visa.
    Obekräftat: intervall för totalen (och månadstakten när den finns,
    skalad med samma andel) så UI aldrig visar en exakt siffra på
    obekräftade tillägg."""
    if not isinstance(benefit, dict):
        return benefit
    st = status(settings, cost)
    if not st["confirmed"]:
        lo, hi = interval_kr(benefit.get("total_kr") or 0.0,
                             benefit.get("items"), cost)
        st["total_interval_kr"] = [lo, hi]
        total = float(benefit.get("total_kr") or 0.0)
        for key in ("monthly_kr", "total_monthly_estimated_kr"):
            monthly = benefit.get(key)
            if monthly is not None and total:
                st[key.replace("_kr", "_interval_kr")] = [
                    round(float(monthly) * lo / total, 0),
                    round(float(monthly) * hi / total, 0)]
    benefit["price_contract"] = st
    return benefit
