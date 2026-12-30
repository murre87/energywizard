"""timed_override.py - överstyrningar med tid som går tillbaka till Auto av sig själva (#397, #877).

Varmvatten "Till" gällde förut tills man själv valde Auto igen. Med en tid sparas <nyckel>_until (unix-tid), och
motorn sätter tillbaka till Auto när tiden har gått ut. Ren funktion, testas i tests/test_issue_397_hotwater_timer.py.

#877: samma sak för ALLA manuella överstyrningar, inte bara varmvatten/batteri/ladda-nu. En glömd
manuell inställning ska inte ligga kvar för evigt:
  - heat (Varm/Sänkt) och hotwater (Till/Från): högst 6 h, sedan Auto.
  - spa_force_eco (Eco): högst 24 h, sedan Auto. Spabadets tvångsvärme nollställs redan vid
    midnatt i motorn och får en synlig spa_force_heat_until av appen.
  - <bil>_hold (Pausa): högst 24 h, sedan tar planen över.
  - <bil>_force_amps (Ladda nu utan mål): högst 24 h via <bil>_charge_now_until (charge_now.py),
    utöver avslut vid full/urkopplad.
Batteriets toppning (6 h) och gästbilen har redan egna tider. Inställningar som inte är
överstyrningar (bortaläge, sol-export, sommarstrategi, pump_smart_mode=manual som
installatörsläge) rörs inte.

En överstyrning som saknar _until (satt före den här versionen, eller via Home Assistant)
stämplas med standardtiden första gången motorn ser den - den avslutas alltså inte direkt,
men den blir tidsbegränsad och tiden syns i appen."""

MIN_MIN, MAX_MIN = 15, 6 * 60

# Standardtider (minuter) när användaren inte valt en egen tid.
DEFAULT_MIN = {"heat": MAX_MIN, "hotwater": MAX_MIN, "spa_force_eco": 24 * 60}
CAR_HOLD_MIN = 24 * 60
FORCE_MIN = 24 * 60


def until(overrides: dict, key: str):
    try:
        return float(str(overrides.get(f"{key}_until") or "").strip())
    except ValueError:
        return None


def expired(overrides: dict, key: str, now_ts: float) -> bool:
    """True när överstyrningen har en tid som gått ut och ska tillbaka till Auto."""
    u = until(overrides, key)
    return u is not None and overrides.get(key, "auto") != "auto" and now_ts >= u


def minutes(value):
    """Giltig längd i minuter (15 min - 6 h) eller None."""
    try:
        m = int(value)
    except (TypeError, ValueError):
        return None
    return m if MIN_MIN <= m <= MAX_MIN else None


def _forced_amps(overrides: dict, car: str) -> bool:
    try:
        return float(str(overrides.get(f"{car}_force_amps") or "0").strip()) > 0
    except ValueError:
        return False


def plan(overrides: dict, car_ids, now_ts: float):
    """(uppdateringar, avslutade) för alla tidsbegränsade överstyrningar (#877).

    uppdateringar = {överstyrningsnyckel: nytt värde} som motorn skriver (logger.set_override)
    och speglar i all_overrides. avslutade = [(nyckel, etikett)] för loggen, bara för dem vars
    tid gått ut nu. En aktiv överstyrning utan _until stämplas med standardtiden (se ovan).
    Rör aldrig nätaål/effekttariff: de ligger i system_settings, inte i överstyrningarna."""
    updates, ended = {}, []
    ov = dict(overrides or {})

    def stamp(key, mins):
        updates[f"{key}_until"] = str(int(now_ts + mins * 60))

    def end(key, auto_value, label):
        updates[key] = auto_value
        updates[f"{key}_until"] = ""
        ended.append((key, label))

    for key, label in (("heat", "Värme"), ("hotwater", "Varmvatten")):
        if str(ov.get(key, "auto")).lower() == "auto":
            continue
        if expired(ov, key, now_ts):
            end(key, "auto", label)
        elif until(ov, key) is None:
            stamp(key, DEFAULT_MIN[key])

    if str(ov.get("spa_force_eco", "auto")).lower() == "on":
        if expired(ov, "spa_force_eco", now_ts):
            end("spa_force_eco", "auto", "Spabad Eco")
        elif until(ov, "spa_force_eco") is None:
            stamp("spa_force_eco", DEFAULT_MIN["spa_force_eco"])

    for car in car_ids or []:
        hold_key = f"{car}_hold"
        if str(ov.get(hold_key, "off")).lower() == "on":
            if expired(ov, hold_key, now_ts):
                end(hold_key, "off", f"{car} paus")
            elif until(ov, hold_key) is None:
                stamp(hold_key, CAR_HOLD_MIN)
        # Ladda nu utan mål saknade _until och kunde ligga kvar tills bilen blev full eller
        # kabeln drogs ur. Stämpla 24 h; själva avslutet sköter charge_now.should_end.
        if _forced_amps(ov, car) and until(ov, f"{car}_charge_now") is None:
            stamp(f"{car}_charge_now", FORCE_MIN)

    return updates, ended


SPA_FORCE_MIN_C, SPA_FORCE_MAX_C = 20.0, 40.0
SPA_FORCE_MAX_MIN = 24 * 60


def spa_force_plan(temp, until_ts, minutes_value, now_ts, max_temp=None):
    """Validera tvångsvärme: (tillfällig temp, sluttid unix) eller ValueError.

    Temp kläms aldrig tyst över enhetens max: över max (eller 40 °C hårda
    gränsen) avvisas, så UI:t ärligt visar vad som gäller. Sluttid: vald
    tidpunkt eller längd, 15 min–24 h framåt. Utan val: None/None =
    äldre beteende (max-temp till midnatt, appen sätter tiden)."""
    t = None
    if temp is not None and str(temp).strip() != "":
        try:
            t = float(str(temp).replace(",", "."))
        except ValueError:
            raise ValueError("Ogiltig temperatur")
        cap = SPA_FORCE_MAX_C
        try:
            if max_temp is not None:
                cap = min(cap, float(max_temp))
        except (TypeError, ValueError):
            pass
        if not (SPA_FORCE_MIN_C <= t <= cap):
            raise ValueError(f"Temperaturen måste vara {SPA_FORCE_MIN_C:g}–{cap:g} °C")
        t = round(t * 2) / 2
    until = None
    if until_ts is not None and str(until_ts).strip() != "":
        try:
            until = float(until_ts)
        except (TypeError, ValueError):
            raise ValueError("Ogiltig sluttid")
    elif minutes_value is not None and str(minutes_value).strip() != "":
        try:
            mins = int(minutes_value)
        except (TypeError, ValueError):
            raise ValueError("Ogiltig sluttid")
        until = now_ts + mins * 60
    if until is not None and not (now_ts + 15 * 60 <= until <= now_ts + SPA_FORCE_MAX_MIN * 60):
        raise ValueError("Sluttiden måste vara 15 minuter till 24 timmar framåt")
    return t, (int(until) if until is not None else None)


def spa_force_temp(overrides: dict):
    """Sparad tillfällig temp eller None (äldre tvångsvärme utan val)."""
    try:
        t = float(str((overrides or {}).get("spa_force_temp") or "").strip())
    except ValueError:
        return None
    return t if SPA_FORCE_MIN_C <= t <= SPA_FORCE_MAX_C else None


def spa_eco_manual(overrides: dict, now_ts: float) -> bool:
    """Manuellt vald Eco som fortfarande gäller. Utgången tid = Auto, även
    om motorn ännu inte hunnit skriva tillbaka override:n (nattloop
    2026-12-17: eco-flaggan ljög efter utgång). Det faktiska eco-läget i
    badet (motorns automatiska styrning) är en annan sak och visas separat."""
    ov = overrides or {}
    return str(ov.get("spa_force_eco", "auto")).lower() == "on" \
        and not expired(ov, "spa_force_eco", now_ts)
