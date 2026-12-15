"""solar_validation.py - rimlighetskontroll av solgivaren (#913).

En ackumulerad energigivare (kWh/Wh sedan start eller idag) som valts som
effektgivare (W), eller en givare med fel skala, blåser upp solposten i
besparingen: värdet står högt dygnet runt, även i decembernatten, och dagens
60 kW-kap fångar det inte (ett hus med solpost 338 kr/dygn i december sågs i
portalen 2026-12-15). Besparingen är säljargument och måste vara försvarbar,
så orimliga dygn utesluts ur solposten och givaren flaggas i UI/telemetri
tills den är rätt. Prisstyrningen (mätarbaserad) rörs aldrig.

Ren funktion över timaggregat ur sensor_log, testas i
tests/test_solar_validation_913.py. Varje regel är vald så att en verklig
solanläggning i ett hushåll inte kan träffa den:

  night_production        sep-apr, timmarna 23-03 i snitt > 250 W. Paneler
                          ger 0 i mörkret; inverter-standby är några watt.
                          Maj-aug undantas (midnattssol i norr).
  never_dark              dygn med >= 20 timvärden där minsta timsnittet är
                          > 40 % av största och största > 800 W. En
                          ackumulerad räknare står i princip still högt;
                          verklig sol går mot 0 varje natt (även midnattssol
                          dippar långt under 40 % av middagsvärdet).
  monotonic_day           "energi idag" (Wh) läst som W: stiger monotont
                          hela dagen, står på dygnsmax kl 21 och faller
                          aldrig på eftermiddagen. Verklig sol faller alltid
                          mot kvällen, även västvänd.
  self_consumption        egenanvänd solel > 200 kWh/dygn eller >= 3 timmar
                          > 35 kWh: husets förbrukning skulle behöva vara
                          bortom hushållsskala (35 kW i en hel timme).
  pv_energy               producerad energi > 600 kWh/dygn (motsvarar
                          ~75 kWp i högsommar, inte ett hushåll).
  over_cap                pv > 60 kW i >= 180 minuter på ett dygn (värdena
                          kastas redan ur solposten; här flaggas de också).

Ett enstaka orimligt dygn utesluts ur solposten utan larm (glitch). Flaggas
som pågående fel (varning i UI, solar_suspect i telemetrin) görs givaren
först vid >= 2 orimliga dygn de senaste 21 dygnen - och flaggan slocknar
av sig själv när givaren rättats och 21 dygn passerat.
"""

NIGHT_HOURS = (23, 0, 1, 2, 3)
NIGHT_MONTHS = {9, 10, 11, 12, 1, 2, 3, 4}
NIGHT_MAX_W = 250.0
NEVER_DARK_MIN_RATIO = 0.4
NEVER_DARK_MIN_PEAK_W = 800.0
MONOTONIC_MIN_PEAK_W = 1500.0
SELF_MAX_KWH_DAY = 200.0
SELF_MAX_KWH_HOUR = 35.0
SELF_MAX_HOURS_OVER = 3
PV_MAX_KWH_DAY = 600.0
OVER_CAP_MIN_MINUTES = 180
RECENT_DAYS = 21
RECENT_MIN_BAD_DAYS = 2

REASONS = ("night_production", "never_dark", "monotonic_day",
           "self_consumption", "pv_energy", "over_cap")


def _day_reasons(hours):
    """hours: {timme: (snitt_pv_w, egen_kwh, pv_kwh, over_cap_minuter)} för ett
    lokalt dygn, bara timmar med tillräckligt många mätvärden. -> [skäl]."""
    reasons = []
    avgs = {h: v[0] for h, v in hours.items() if v[0] is not None}
    if avgs:
        peak = max(avgs.values())
        # Nattproduktion: bara månader då 23-03 säkert är mörkt i Europa.
        night = [avgs[h] for h in NIGHT_HOURS if h in avgs]
        if len(night) >= 3 and sum(night) / len(night) > NIGHT_MAX_W:
            reasons.append("night_production")
        if len(avgs) >= 20 and peak > NEVER_DARK_MIN_PEAK_W \
                and min(avgs.values()) > NEVER_DARK_MIN_RATIO * peak:
            reasons.append("never_dark")
        # "Energi idag" som effekt: monotont stigande 06-21, på max kl 21.
        seq = [(h, avgs[h]) for h in range(6, 22) if h in avgs]
        if len(seq) >= 14 and peak > MONOTONIC_MIN_PEAK_W \
                and seq[-1][0] == 21 and seq[-1][1] >= 0.9 * peak:
            drops = [a - b for (_, a), (_, b) in zip(seq, seq[1:]) if b < a]
            if sum(drops) <= 0.1 * peak and all(d <= max(50.0, 0.03 * peak) for d in drops):
                reasons.append("monotonic_day")
    self_kwh = sum(v[1] or 0 for v in hours.values())
    hours_over = sum(1 for v in hours.values() if (v[1] or 0) > SELF_MAX_KWH_HOUR)
    if self_kwh > SELF_MAX_KWH_DAY or hours_over >= SELF_MAX_HOURS_OVER:
        reasons.append("self_consumption")
    if sum(v[2] or 0 for v in hours.values()) > PV_MAX_KWH_DAY:
        reasons.append("pv_energy")
    if sum(v[3] or 0 for v in hours.values()) >= OVER_CAP_MIN_MINUTES:
        reasons.append("over_cap")
    return reasons


def assess(hourly_rows, today=None):
    """hourly_rows: [(datum, timme, snitt_pv_w, egen_kwh, pv_kwh, over_cap_min)]
    i lokal tid. today: datum för 21-dygnsfönstret (annars senaste datumet).

    -> {"bad_days": {datum: [skäl]}, "suspect": bool, "reasons": [skäl]}
    suspect = pågående fel (>= 2 orimliga dygn senaste 21 dygnen); reasons =
    skälen från de dygnnen. bad_days täcker hela historiken och används för
    att utesluta orimliga dygn ur solposten även efter att givaren rättats.
    """
    by_day = {}
    for row in hourly_rows or []:
        d, h = row[0], int(row[1])
        by_day.setdefault(d, {})[h] = (
            None if row[2] is None else float(row[2]),
            float(row[3] or 0), float(row[4] or 0), int(row[5] or 0))
    bad = {}
    for d in sorted(by_day):
        # Nattregeln gäller bara sep-apr; övriga regler året runt.
        hours = by_day[d]
        reasons = _day_reasons(hours)
        if getattr(d, "month", None) not in NIGHT_MONTHS:
            reasons = [r for r in reasons if r != "night_production"]
        if reasons:
            bad[d] = reasons
    if not bad:
        return {"bad_days": {}, "suspect": False, "reasons": []}
    ref = today or max(by_day)
    from datetime import timedelta
    recent = [d for d in bad if ref - timedelta(days=RECENT_DAYS - 1) <= d <= ref]
    suspect = len(recent) >= RECENT_MIN_BAD_DAYS
    reasons = sorted({r for d in recent for r in bad[d]}) if suspect else []
    return {"bad_days": bad, "suspect": suspect, "reasons": reasons}
