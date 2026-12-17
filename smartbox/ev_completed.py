"""Laddboxen säger "completed": bilen är klar, även utan SOC (Anton/odlan 2026-12-16).

Kia Optima PHEV utan SOC laddade 20:07-20:47, Easee gick till "completed"
och bilen tog sedan bara emot sekunder av laddning vid varje turn_on.
Flaggan charge_completed fanns bara i RAM: varje omstart (tre stycken
samma natt) tappade den, statusen var då "ready_to_charge", och motorn
planerade 10,3 kWh, beordrade 16 A hela natten och blockerade spabadet
för en full bil. Dessutom rensade en ensekunds "charging"-blip (motorns
eget turn_on) flaggan.

Här: beviset sparas (livstids-kWh vid completed) och återställs efter
omstart så länge bilen fortfarande är inkopplad, drar ~0 och
livstidsräknaren inte rört sig. Verklig laddning (effekt > 0,3 kW eller
livstidsräknaren ökar) eller urkoppling rensar beviset.
"""

MAX_AGE_S = 7 * 86400
RESTORE_STATUSES = {"completed", "ready_to_charge", "awaiting_start", "paused"}
DRAWING_KW = 0.3
LIFETIME_TOL_KWH = 0.05
LIFETIME_GREW_KWH = 0.1


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def record(status, power_kw, lifetime_kwh, session_kwh, now_ts):
    """Bevis att spara när laddboxen säger completed, annars None."""
    if str(status or "").strip().lower() != "completed":
        return None
    return {"at": float(now_ts), "lifetime_kwh": _num(lifetime_kwh),
            "session_kwh": _num(session_kwh)}


def real_charging(status, power_kw, lifetime_kwh, stored=None):
    """Verklig laddning, inte turn_on-blipen: status charging OCH (effekt
    över tröskeln eller livstidsräknaren har ökat sedan completed)."""
    if str(status or "").strip().lower() != "charging":
        return False
    if (_num(power_kw) or 0.0) > DRAWING_KW:
        return True
    life, was = _num(lifetime_kwh), _num((stored or {}).get("lifetime_kwh"))
    return life is not None and was is not None and life - was > LIFETIME_GREW_KWH


def restore_ok(stored, status, power_kw, lifetime_kwh, now_ts):
    """Får ett sparat completed-bevis återställas efter omstart? Bara när
    bilen fortfarande står inkopplad och klar: status som betyder
    inkopplad-men-inte-laddande, ingen dragning, livstidsräknaren orörd
    (samma laddningspass) och beviset inte för gammalt."""
    if not isinstance(stored, dict):
        return False
    at = _num(stored.get("at"))
    if at is None or not 0 <= float(now_ts) - at <= MAX_AGE_S:
        return False
    if str(status or "").strip().lower() not in RESTORE_STATUSES:
        return False
    if (_num(power_kw) or 0.0) > DRAWING_KW:
        return False
    life, was = _num(lifetime_kwh), _num(stored.get("lifetime_kwh"))
    if life is not None and was is not None and abs(life - was) > LIFETIME_TOL_KWH:
        return False
    return True
