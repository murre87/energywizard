"""away_recovery.py - hemkomst från bortaläge: datum, latchad start och rampat börvärde.

Ren logik (testas i tests/test_larsfrisk_1_4.py). Motorn (main.py) äger DB/lampor/notiser
och frågar hit; skuggläget skriver aldrig och tänder aldrig lampor - det avgörs i main.py,
här finns inga sidoeffekter alls.
"""
from datetime import datetime, timedelta, timezone

# Ett hemkomstdatum som passerat för mer än så här länge sedan är ett gammalt datum från
# en tidigare resa, inte en hemkomst som just inträffat: det får inte stänga av ett nytt
# bortaläge direkt. Genuin hemkomst stängs av inom fönstret efter datumet.
STALE_AFTER = timedelta(hours=24)
RAMP_MAX_ABOVE_INDOOR_C = 1.5


def parse_return(value):
    """ISO-sträng/datetime -> aware datetime, annars None. Naiv tid tolkas som UTC här;
    anroparen som känner husets tidszon sätter den före (main.py gör det)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def validate_future_return(value, now):
    """UI-validering: tomt = inget datum (None). Ett datum som redan passerat avvisas
    ärligt i stället för att sparas och direkt stänga av bortaläget."""
    if value is None or value == "":
        return None
    dt = parse_return(value)
    if dt is None:
        raise ValueError("Hemkomstdatumet ska vara ett datum och en tid.")
    if dt <= now:
        raise ValueError("Hemkomstdatumet har redan passerat. Välj en tid framåt eller lämna tomt.")
    if dt > now + timedelta(days=366):
        raise ValueError("Hemkomstdatumet ligger mer än ett år framåt.")
    return dt


def classify(now, return_date):
    """'none' | 'future' | 'due' (hemkomst nu, stäng av) | 'stale' (gammalt datum, ignorera)."""
    if return_date is None:
        return "none"
    if now < return_date:
        return "future"
    return "due" if now - return_date <= STALE_AFTER else "stale"


class Latch:
    """Startbeslutet låses per hemkomstdatum: har återuppvärmningen börjat flip-floppar
    den inte av för att modellen/priset räknar om starttiden senare. Nytt datum eller
    avstängt bortaläge nollställer."""

    def __init__(self):
        self._key = None
        self._started = False

    def reset(self):
        self._key, self._started = None, False

    def recovering(self, return_date, now, start_at):
        key = return_date.isoformat() if return_date else None
        if key != self._key:
            self._key, self._started = key, False
        if start_at is not None and now >= start_at:
            self._started = True
        return self._started


def ramped_target(indoor_temp, comfort_target):
    """Börvärde under återuppvärmning: högst +1,5 °C över inne, aldrig över komfortmålet.
    Saknas innetemperatur används komfortmålet (som förut)."""
    try:
        comfort = float(comfort_target)
    except (TypeError, ValueError):
        return comfort_target
    try:
        indoor = float(indoor_temp)
    except (TypeError, ValueError):
        return comfort
    return round(min(comfort, indoor + RAMP_MAX_ABOVE_INDOOR_C), 1)
