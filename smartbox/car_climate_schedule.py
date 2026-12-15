"""Kupévärme till ett klockslag (#233).

Motorn läser climate_schedule (en rad per bil: på, tid, temperatur) i main.py.
Den här modulen kontrollerar det användaren skickar in och håller reda på
kommandogrinden nedan. Den skriver inget själv.

Kommandogrind (#903): schema och hålltid följer upp bilens värme på samma sätt
som den manuella värmeknappen (car_climate_watch). Ett kommando skickas en
gång, sedan väntar motorn RESEND_AFTER_S och verifierar bilens verkliga läge
innan det skickas om, högst MAX_SENDS gånger. Startar värmen ändå inte inom
ALARM_AFTER_S larmar motorn i stället för att skicka varje minut. 2026-12-15
skickade schema/hålltid startkommando varje minut i 27 minuter till en bil som
själv stängt av klimatet efter sitt ca 15-minuterspass, utan att den startade
igen; med paus mellan försöken (manuella knappen) startade den.
"""
from datetime import datetime

TEMP_MIN = 15.0
TEMP_MAX = 28.0
DEFAULT_TEMP = 21.0
DEFAULT_TIME = "07:00"
HOLD_MAX_MIN = 360          # högst 6 h
HOLD_STEP_MIN = 5
HOLD_REHEAT_BELOW = 1.0     # värm igen när kupén är så här många grader under måltemperaturen
RESEND_AFTER_S = 180        # samma paus som manuella knappen (car_climate_watch.RESEND_AFTER_S)
MAX_SENDS = 4               # första kommandot + tre omskick, som manuella knappen
ALARM_AFTER_S = 12 * 60     # värmen inte verifierad inom 12 min -> larm, inga fler kommandon i episoden
STALE_TEMP_S = 180          # kupéavläsning äldre/oförändrad så här länge under hålltid: begär färsk avläsning
STALE_RESTART_S = 360       # fortfarande fryst efter refresh: återstarta en gång, avläsningen bevisar inte varm kupé
OFF_STATES = (None, "", "off", "unavailable", "unknown")   # bilens climate-lägen som betyder "värmer inte"
_OFF = OFF_STATES


def _on(enabled) -> bool:
    if isinstance(enabled, str):
        return enabled.strip().lower() in ("1", "true", "on", "ja")
    return bool(enabled)


def normalize(enabled, time_s, temp, hold_min=None) -> dict:
    """Tid HH:MM och temperatur 15–28 °C. Ogiltigt värde ger ValueError med en kort svensk mening."""
    raw = str(DEFAULT_TIME if time_s is None else time_s).strip()
    if len(raw) == 8 and raw[2] == ":" and raw[5] == ":":
        raw = raw[:5]
    try:
        datetime.strptime(raw, "%H:%M")
    except ValueError:
        raise ValueError("Ogiltig tid") from None
    if len(raw) != 5:
        raise ValueError("Ogiltig tid")
    try:
        n = float(DEFAULT_TEMP if temp is None or temp == "" else temp)
    except (TypeError, ValueError):
        raise ValueError("Ogiltig temperatur") from None
    if not (TEMP_MIN <= n <= TEMP_MAX):
        raise ValueError("Temperaturen måste ligga mellan 15 och 28 °C")
    try:
        hold = int(float(0 if hold_min is None or hold_min == "" else hold_min))
    except (TypeError, ValueError):
        raise ValueError("Ogiltig hålltid") from None
    if not (0 <= hold <= HOLD_MAX_MIN):
        raise ValueError("Hålltiden måste vara mellan 0 minuter och 6 timmar")
    return {"enabled": _on(enabled), "time": raw, "temp": round(n, 1), "hold_min": hold // HOLD_STEP_MIN * HOLD_STEP_MIN}


def view(row: dict | None, has_climate: bool) -> dict:
    """Raden från settings.get_climate_schedule, plus om bilen har en klimatentitet."""
    row = row or {}
    temp = row.get("target_temp")
    try:
        shown = float(temp) if temp is not None else DEFAULT_TEMP
    except (TypeError, ValueError):
        shown = DEFAULT_TEMP
    return {
        "enabled": bool(row.get("enabled")),
        "time": row.get("target_time") or DEFAULT_TIME,
        "temp": shown,
        "hold_min": int(row.get("hold_min") or 0),
        "week": row.get("week") or default_week(bool(row.get("enabled")), row.get("target_time") or DEFAULT_TIME),
        "has_climate": bool(has_climate),
    }


def hold_window(now, target_hhmm, hold_min):
    """Starten på den pågående hålltiden (senaste klockslaget som passerat, högst hold_min minuter sedan) eller None.
    Räknar både i dag och i går, så en hålltid över midnatt (varm kl 23:30, håll 2 h) fungerar."""
    from datetime import datetime as _dt, timedelta
    if not hold_min or hold_min <= 0:
        return None
    t = _dt.strptime(target_hhmm, "%H:%M").time()
    for back in (0, 1):
        cand = _dt.combine(now.date() - timedelta(days=back), t).replace(tzinfo=now.tzinfo)
        if cand <= now:
            return cand if (now - cand).total_seconds() < hold_min * 60 else None
    return None


def _clear_pending(state):
    for k in ("cmd_action", "cmd_first", "cmd_last", "cmd_tries", "cmd_gave_up"):
        state.pop(k, None)


def gate(state, now, key, want, c_state):
    """Kommandogrind för schema/hålltid (#903), samma uppföljning som manuella knappen.

    state är en dict per bil som anroparen behåller mellan varven (delas mellan
    förvärmning och hålltid för samma sluttid, key = sluttidens isoformat).
    want är "on", "off" eller None (inget kommando önskas just nu), c_state är
    bilens verkliga climate-läge. Returnerar (åtgärd, förklaring) där åtgärd är
    "on"/"off" (skicka kommandot nu), "verified" (bilen värmer verkligen),
    "alarm" (värmen startade inte inom ALARM_AFTER_S, larma en gång),
    "give_up" (av-kommandot tog inte, sluta skicka i episoden) eller None.

    Ett kommando skickas en gång och skickas om först efter RESEND_AFTER_S om
    bilens läge inte ändrats, högst MAX_SENDS gånger per episod. När bilen
    verifierat värmer nollställs episoden, så en bil som själv stänger av
    klimatet (t.ex. efter ett ca 15-minuterspass) får ett nytt startförsök
    direkt, både före sluttiden och under hålltiden."""
    if state.get("key") != key:
        state.clear()
        state["key"] = key
    now_s = now.timestamp()
    pending = state.get("cmd_action")
    heating = c_state not in _OFF
    if pending == "on" and heating:
        _clear_pending(state)
        return "verified", "värmen är verifierat igång i bilen"
    if pending == "off" and not heating:
        _clear_pending(state)
        return None, None
    if want is None:
        _clear_pending(state)          # inget kommando önskas längre: episoden är slut
        return None, None
    if want == "on" and heating:
        return None, None              # värmer redan, inget kommando behövs
    if want == "off" and not heating:
        return None, None              # redan av (eller okänt läge): skicka inget av-kommando
    if pending != want:
        _clear_pending(state)
        pending = None
    if pending is None:
        state.update(cmd_action=want, cmd_first=now_s, cmd_last=now_s, cmd_tries=1)
        return want, f"försök 1 av {MAX_SENDS}, verifierar bilens läge om {RESEND_AFTER_S // 60} min"
    if state.get("cmd_gave_up"):
        return None, None
    if now_s - state["cmd_first"] >= ALARM_AFTER_S:
        state["cmd_gave_up"] = True
        if want == "on":
            return "alarm", (f"värmen startade inte efter {state['cmd_tries']} försök på "
                             f"{ALARM_AFTER_S // 60} minuter")
        return "give_up", f"av-kommandot tog inte efter {state['cmd_tries']} försök, slutar skicka"
    if state["cmd_tries"] < MAX_SENDS and now_s - state["cmd_last"] >= RESEND_AFTER_S:
        state["cmd_last"] = now_s
        state["cmd_tries"] += 1
        return want, (f"försök {state['cmd_tries']} av {MAX_SENDS}, bilen har inte svarat än, "
                      f"verifierar igen om {RESEND_AFTER_S // 60} min")
    return None, None


def hold_step(state, now, target_hhmm, hold_min, target_temp, c_state, c_temp, is_connected, away,
              c_temp_age_s=None):
    """Håll bilen varm efter sluttiden (#598). state är en dict per bil som anroparen behåller mellan varven.
    Returnerar (åtgärd, förklaring) från gate(): "on"/"off" skicka nu, "verified"/"alarm"/"give_up"
    uppföljningshändelser, "refresh" (begär färsk kupéavläsning) eller None.
    c_temp_age_s är åldern på HA-entitetens senaste rapport (None = okänd, då räknas oförändrat
    värde som fryst). 2026-12-15 frös Leafens kupétemp på mål-1 hela hålltiden medan klimatet var
    av (Nissan uppdaterar inte då), så ingen återstart triggades fast kupén svalnat 2,5 grader:
    en gammal avläsning i dödbandet ger därför refresh, och förblir den fryst återstartas värmen
    en gång via grinden. En färsk avläsning som visar varm kupé ger ingen återstart.
    Hålltiden avslutas för dagen när bilen flyttats (borta från huset).
    En urdragen kabel avslutar INTE hålltiden (värmen ska fungera även utan kabel).
    Efter det rör vi inte värmen igen förrän nästa sluttid."""
    if isinstance(target_hhmm, datetime):                 # redan vald tid ur veckoschemat (hold_target)
        start = target_hhmm if hold_min and 0 <= (now - target_hhmm).total_seconds() < hold_min * 60 else None
    else:
        start = hold_window(now, target_hhmm, hold_min)
    if start is None:
        return None, None
    key = start.isoformat()
    if state.get("key") != key:
        state.clear()
        state["key"] = key
    if state.get("ended"):
        return None, None
    if away:
        state["ended"] = True
        _clear_pending(state)
        return None, "Hålltiden avslutad: bilen är hämtad"
    if c_temp is None:
        # Okänd kupétemperatur: skicka inget nytt, men låt grinden verifiera ett pågående försök.
        if state.get("cmd_action") == "on" and c_state not in _OFF:
            return gate(state, now, key, None, c_state)
        return None, None
    now_s = now.timestamp()
    if state.get("temp_value") != c_temp:
        state["temp_value"], state["temp_since"] = c_temp, now_s
        state["refresh_tries"] = 0
    if c_state not in _OFF:
        # Bilen värmer: ny episod när den stänger av igen, fryst-räknarna börjar om.
        state["refresh_tries"] = 0
        state.pop("stale_restart", None)
        if c_temp >= target_temp:
            act, why = gate(state, now, key, "off", c_state)
            if act == "off":
                return act, f"Kupén är {c_temp:.0f} °C, stänger av värmen tills den svalnat ({why})"
            return act, why
        return gate(state, now, key, None, c_state)
    if c_temp < target_temp - HOLD_REHEAT_BELOW:
        act, why = gate(state, now, key, "on", c_state)
        if act == "on":
            return act, f"Håller bilen varm efter {target_hhmm}: kupén {c_temp:.0f} °C, värmer mot {target_temp:.0f} °C ({why})"
        return act, why
    # Klimatet av och sista avläsningen i dödbandet/varm: den kan vara fryst sedan bilens eget
    # pass tog slut. Färsk avläsning = varm kupé, rör inget. Gammal/oförändrad = refresh med
    # paus, och förblir den fryst återstart en gång via grinden (pacing/larm som vanligt).
    stale_s = c_temp_age_s if c_temp_age_s is not None else now_s - state.get("temp_since", now_s)
    if state.get("stale_restart"):
        act, why = gate(state, now, key, "on", c_state)
        if act == "on":
            return act, (f"Håller bilen varm efter {target_hhmm}: kupéavläsningen {c_temp:.0f} °C är fryst "
                         f"sedan {stale_s / 60:.0f} min, återstartar värmen mot {target_temp:.0f} °C ({why})")
        return act, why
    if stale_s >= STALE_RESTART_S and state.get("refresh_tries"):
        state["stale_restart"] = True
        return hold_step(state, now, target_hhmm, hold_min, target_temp, c_state, c_temp,
                         is_connected, away, c_temp_age_s)
    if stale_s >= STALE_TEMP_S and now_s - state.get("refresh_last", 0) >= STALE_TEMP_S:
        state["refresh_last"] = now_s
        state["refresh_tries"] = state.get("refresh_tries", 0) + 1
        return "refresh", (f"Kupéavläsningen {c_temp:.0f} °C är {stale_s / 60:.0f} min gammal under "
                           f"hålltiden, begär färsk avläsning från bilen")
    return gate(state, now, key, None, c_state)


# ---- Veckoschema: två tider per dag, olika varje veckodag (#598) ----------------------------------------------------------
DAYS = 7
SLOTS = 2


def default_week(enabled=False, time_s=DEFAULT_TIME) -> list:
    """Sju dagar med två tider vardera. Den första tiden är på om enabled, den andra är av."""
    return [[{"enabled": bool(enabled), "time": time_s}, {"enabled": False, "time": "16:30"}] for _ in range(DAYS)]


def normalize_week(week) -> list:
    """Kontrollerar det användaren skickar: sju dagar, högst två tider per dag (HH:MM). Saknade tider får standardvärden.
    Ogiltigt ger ValueError med en kort svensk mening."""
    base = default_week()
    if week is None:
        return base
    if not isinstance(week, (list, tuple)) or len(week) != DAYS:
        raise ValueError("Veckoschemat måste ha sju dagar")
    out = []
    for d, day in enumerate(week):
        if not isinstance(day, (list, tuple)) or len(day) > SLOTS:
            raise ValueError("Högst två tider per dag")
        row = []
        for k in range(SLOTS):
            x = day[k] if k < len(day) and isinstance(day[k], dict) else {}
            n = normalize(x.get("enabled"), x.get("time", base[d][k]["time"]), DEFAULT_TEMP)
            row.append({"enabled": n["enabled"], "time": n["time"]})
        out.append(row)
    return out


def week_enabled(week) -> bool:
    return any(s["enabled"] for day in (week or []) for s in day)


def targets(week, now, back=1, fwd=1) -> list:
    """Alla påslagna tider (datetime) från i går till i morgon, sorterade. now är tidszonsmedveten."""
    from datetime import timedelta
    out = []
    for off in range(-back, fwd + 1):
        day = now.date() + timedelta(days=off)
        for s in (week or [[]] * DAYS)[day.weekday()]:
            if s.get("enabled"):
                t = datetime.strptime(s["time"], "%H:%M").time()
                out.append(datetime.combine(day, t).replace(tzinfo=now.tzinfo))
    return sorted(out)


def next_target(week, now):
    """Nästa påslagna tid som ännu inte passerat (eller None)."""
    return next((t for t in targets(week, now, back=0, fwd=2) if t >= now), None)


def hold_target(week, now, hold_min):
    """Senaste påslagna tid som passerat och ligger inom hold_min minuter (eller None). Fungerar över midnatt."""
    if not hold_min or hold_min <= 0:
        return None
    past = [t for t in targets(week, now) if t <= now]
    t = past[-1] if past else None
    return t if t is not None and (now - t).total_seconds() < hold_min * 60 else None
