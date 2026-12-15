"""Strikt validering av pumpens eleffekt (#900, idé från hittepos fork, egen implementation).

Bara W/kW är effekt. En energiräknare (kWh, device_class energy, state_class
total*) avvisas - den ser ut som en stor effekt och förstör COP och
lastnedbrytningen. Faser summeras bara komplett: saknas en fas förkastas hela
summan. Uppmätta 0 W är ett giltigt värde, inte saknad data.

Bor i drivers så att både drivrutinen och Core:s pumpmätare använder exakt
samma validering.
"""
import math

MAX_PUMP_W = 30_000.0


def reading_w(value, unit=None, device_class=None, state_class=None):
    """En effektavläsning i W, eller None om den inte är en trovärdig effekt.

    Energiräknare avvisas på enhet, device_class och state_class - alla tre,
    för integrationer sätter dem olika. Utan enhet accepteras värdet som W
    (äldre givare), men en känd fel enhet (A, V, °C ...) avvisas."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    if not math.isfinite(v):
        return None
    dc = str(device_class or "").strip().lower()
    sc = str(state_class or "").strip().lower()
    if dc == "energy" or sc.startswith("total"):
        return None
    u = str(unit or "").strip().lower()
    if u in ("kw", "kilowatt", "kilowatts"):
        v *= 1000.0
    elif u not in ("", "w", "watt", "watts"):
        return None
    if v < 0 or v > MAX_PUMP_W:
        return None
    return round(v, 1)


def sum_w(readings):
    """Summan av fasavläsningar [(värde, enhet, device_class, state_class), ...].

    Allt eller inget: en saknad/ogiltig fas förkastar hela summan. Tom lista
    är ingen mätare (None), en ensam 0:a är uppmätta 0 W."""
    rows = list(readings or [])
    if not rows:
        return None
    total = 0.0
    for row in rows:
        w = reading_w(*row) if isinstance(row, (tuple, list)) else reading_w(row)
        if w is None:
            return None
        total += w
    return round(total, 1) if total <= MAX_PUMP_W else None


