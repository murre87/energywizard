"""Varvtid för huvudloopen (#1208).

Livstecknet skrivs först i varvet och vakten rapporterar stillestånd efter 15 min.
Sömnen sist i varvet är 10 s, så en rapport som pekar på den sömnen betyder att
själva varvet tog över 15 min och att vakten råkade se pausen. Utan vilket steg
som tog tiden går det inte att se vad som höll. Den här mätaren namnger steget.
Sömnen ändras inte.
"""
from __future__ import annotations

import time

SLOW_S = 60.0

_clock = time.monotonic
_iter_t0 = None
_section = None
_section_t0 = None
_done = []
_sleeping = False
_last = {"total_s": 0.0, "slowest": None, "slowest_s": 0.0, "current": None, "current_s": 0.0}


def reset_for_tests(clock=None):
    global _clock, _iter_t0, _section, _section_t0, _done, _sleeping, _last
    _clock = clock or time.monotonic
    _iter_t0 = None
    _section = None
    _section_t0 = None
    _done = []
    _sleeping = False
    _last = {"total_s": 0.0, "slowest": None, "slowest_s": 0.0, "current": None, "current_s": 0.0}


def _now():
    return float(_clock())


def begin():
    """Nytt varv. Anropas efter livstecknet."""
    global _iter_t0, _section, _section_t0, _done, _sleeping
    _iter_t0 = _now()
    _section = None
    _section_t0 = None
    _done = []
    _sleeping = False


def mark(name: str):
    """Avsluta föregående steg och börja `name`."""
    global _section, _section_t0
    now = _now()
    if _section is not None and _section_t0 is not None:
        _done.append((_section, max(0.0, now - _section_t0)))
    _section = str(name)[:40]
    _section_t0 = now


def end():
    """Varvet är klart, före sömnen. Returnerar (total_s, slowest_name, slowest_s)."""
    global _section, _section_t0, _last
    now = _now()
    if _section is not None and _section_t0 is not None:
        _done.append((_section, max(0.0, now - _section_t0)))
    _section = None
    _section_t0 = None
    total = max(0.0, now - _iter_t0) if _iter_t0 is not None else 0.0
    slowest, slowest_s = None, 0.0
    for name, dur in _done:
        if dur >= slowest_s:
            slowest, slowest_s = name, dur
    _last = {"total_s": total, "slowest": slowest, "slowest_s": slowest_s,
             "current": None, "current_s": 0.0}
    if total >= SLOW_S and slowest:
        print(f"⚠️ Huvudloopens varv tog {total:.0f} s. Långsammaste steget: {slowest} ({slowest_s:.0f} s).")
    return total, slowest, slowest_s


def sleeping(flag: bool):
    global _sleeping
    _sleeping = bool(flag)


def snapshot():
    """Läget just nu, även mitt i ett varv."""
    now = _now()
    current = _section
    current_s = max(0.0, now - _section_t0) if _section is not None and _section_t0 is not None else 0.0
    slowest, slowest_s = _last["slowest"], _last["slowest_s"]
    for name, dur in _done:
        if dur >= slowest_s:
            slowest, slowest_s = name, dur
    if current and current_s >= slowest_s:
        slowest, slowest_s = current, current_s
    total = max(0.0, now - _iter_t0) if _iter_t0 is not None and not _sleeping else _last["total_s"]
    return {
        "sleeping": _sleeping,
        "total_s": total,
        "slowest": slowest,
        "slowest_s": slowest_s,
        "current": current,
        "current_s": current_s,
    }


def stall_note() -> str:
    """En rad till stilleståndsloggen: vilket steg som tog tiden. Tom om inget varv mätts."""
    snap = snapshot()
    if not snap["slowest"]:
        return ""
    if snap["sleeping"]:
        return (f"    Vakten såg pausen efter varvet. Varvet tog {snap['total_s']:.0f} s. "
                f"Långsammaste steget: {snap['slowest']} ({snap['slowest_s']:.0f} s).")
    if snap["current"]:
        return (f"    Varvet pågår i steget {snap['current']} ({snap['current_s']:.0f} s). "
                f"Långsammaste hittills: {snap['slowest']} ({snap['slowest_s']:.0f} s).")
    return (f"    Långsammaste steget: {snap['slowest']} ({snap['slowest_s']:.0f} s).")
