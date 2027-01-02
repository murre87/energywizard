"""heartbeat.py - livstecken från motorns huvudloop, så att en motor som hänger sig syns (docker ps, Portainer).

Huvudloopen skriver en liten fil varje varv (cirka var 10:e sekund). Containerns HEALTHCHECK kör `python heartbeat.py`,
som blir röd om filen är äldre än MAX_AGE_S. En krasch hanteras redan (omstartspolicyn, run.sh i tillägget); det här fångar
en motor som lever men står still, till exempel ett nätverksanrop utan tidsgräns. En uppgift som med flit tar lång tid
(veckans MPC-backtest) markerar sig som upptagen med long_task() så att den inte ger falsklarm.

Skriver aldrig något som kan fälla loopen: alla fel i beat() sväljs.

Stillestånd: en vakttråd (watch/start_watch) ser efter livstecknet var 30:e sekund. Är det äldre än STALL_S (15 min, med
marginal över HEALTHCHECK:ens 10) och ingen uppgift är markerad som upptagen, rapporterar den EN gång per stillestånd var
huvudtråden står (fil, rad och funktion, aldrig värden) och, när livstecknet kommer tillbaka, att det löst sig. Rapporten
startar inte om något. Står loopen still i HARD_S (30 min) anropas on_hard en gång; motorn (main.py) aviserar då och avslutar
sig med kod 70 så att omstartspolicyn (Docker, run.sh i tillägget) startar en ny (den 10 dec stod motorn still i 4 h 40 min).

Paus och klockhopp (#643, #716-#720): stod hela processen still (containern frystes, datorn sov, en virtuell maskin
pausades) eller hoppade klockan fram (NTP rättar en dator utan batteriklocka) ser livstecknet gammalt ut fast loopen
aldrig fastnade, och "var den står" blir en slumpmässig rad (heartbeat.beat, get_db, update_states ...). Vakttråden mäter
därför sitt eget varv med den monotona klockan: kom den själv inte till tals i tid, eller gick väggklockan ett annat
steg än den monotona, hoppas den kontrollen över.

Att bara hoppa över ett varv räckte inte (#723, #728, #730-#733, #737-#740, #742, #743): efter en paus/ett klockhopp är
livstecknets väggklocksålder fortfarande > STALL_S i nästa varv, och huvudloopen - som vaknat mitt i ett långt
minut-/kvartsvarv och ännu inte hunnit till nästa beat() - rapporterades som stillastående på den slumpmässiga rad den
råkade stå på (os.stat i ew_settings.load, en pandas-sortering, ...). Vakttråden mäter därför stilleståndet monotont:
samma livstecken ska ha observerats oförändrat i STALL_S monoton tid innan den rapporterar, och en paus/ett klockhopp
startar om det observationsfönstret. Ett riktigt stillestånd rapporteras fortfarande, bara inte på väggklockans ord.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback

PATH = os.environ.get("EW_HEARTBEAT_FILE", "/tmp/ew_heartbeat.json")
MAX_AGE_S = 600           # ett varv tar normalt några sekunder; tio minuter utan livstecken är inte normalt
STALL_S = 900             # vakttråden rapporterar först efter så här länge (marginal över HEALTHCHECK:ens MAX_AGE_S)
# Robusthetsgenomgången 2026-12-18: motorn stod still 4 h 40 min den 10 dec. Rapporten ensam räddade inget, och Docker
# startar inte om en ohälsosam container av sig själv. Efter HARD_S oförändrat livstecken (och ingen uppgift markerad som
# upptagen) anropas on_hard en gång: motorn aviserar och avslutar processen så att omstartspolicyn startar en ny.
HARD_S = 1800
WATCH_EVERY_S = 30
JUMP_S = 60               # väggklockan och den monotona klockan får skilja så här mycket per varv innan det räknas som hopp
_LIBRARY = ("/site-packages/", "/lib/python")


# #1208: vakten såg time.sleep sist i loopen när ett varv tagit över 15 min.
# Vilket anrop som höll syns inte i den publika rapporten. Spara de långsamma
# stegen i det pågående varvet så nästa stillestånd kan namnge dem.
_loop_steps = []
_SLOW_STEP_S = 5.0


def begin_loop() -> None:
    _loop_steps.clear()


def note_step(name: str, seconds: float) -> None:
    if seconds >= _SLOW_STEP_S:
        _loop_steps.append((str(name)[:40], round(float(seconds), 1)))
        del _loop_steps[:-8]


def slow_steps() -> list[tuple[str, float]]:
    return list(_loop_steps)


class loop_step:
    """with heartbeat.loop_step("minute"): ..."""

    def __init__(self, name: str):
        self.name = name
        self.t0 = 0.0

    def __enter__(self):
        self.t0 = time.monotonic()
        return self

    def __exit__(self, *exc):
        note_step(self.name, time.monotonic() - self.t0)
        return False


def beat(task: str = "", busy_s: float = 0.0, path: str | None = None) -> None:
    """Skriv livstecknet. busy_s > 0: en uppgift som får ta så här länge innan filen räknas som gammal."""
    p = path or PATH
    try:
        now = time.time()
        tmp = f"{p}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"t": now, "busy_until": now + busy_s if busy_s else 0, "task": str(task)[:60]}, f)
        os.replace(tmp, p)
    except Exception:
        pass


class long_task:
    """with heartbeat.long_task("mpc_backtest", 2700): ... - tål så här många sekunder utan nytt livstecken."""

    def __init__(self, name: str, max_s: float):
        self.name, self.max_s = name, float(max_s)

    def __enter__(self):
        beat(self.name, self.max_s)
        return self

    def __exit__(self, *exc):
        beat()
        return False


def status(now: float | None = None, path: str | None = None, max_age: float = MAX_AGE_S) -> tuple[bool, str]:
    """(i lag, text). Saknad eller trasig fil är inte i lag."""
    now = time.time() if now is None else now
    try:
        with open(path or PATH, encoding="utf-8") as f:
            d = json.load(f)
        t, busy = float(d["t"]), float(d.get("busy_until") or 0)
    except Exception as e:
        return False, f"inget livstecken ({type(e).__name__})"
    age = now - t
    if age <= max_age:
        return True, f"livstecken för {age:.0f} s sedan"
    if now < busy:
        return True, f"upptagen med {d.get('task') or 'en lång uppgift'} (livstecken för {age:.0f} s sedan)"
    return False, f"motorn har inte gett livstecken på {age:.0f} s (gräns {max_age:.0f} s)"


def describe_stack(frame, limit: int = 14) -> tuple[str, list[str]]:
    """(var i vår egen kod, anropskedjan ytterst först som "fil.py:rad funktion"). Bara filnamn, radnummer och funktionsnamn:
    inga sökvägar, värden eller texter. Tomt om det inte går att avgöra (ingen ram)."""
    if frame is None:
        return "", []
    try:
        frames = [(fr.filename.replace("\\", "/"), f"{os.path.basename(fr.filename)}:{fr.lineno} {fr.name}")
                  for fr in traceback.extract_stack(frame)]
    except Exception:
        return "", []
    own = [t for f, t in frames if not any(k in f for k in _LIBRARY)]
    return (own[-1] if own else "")[:60], [t for _f, t in frames][-limit:]


def _main_frame():
    return sys._current_frames().get(threading.main_thread().ident)


def paused(d_wall: float, d_mono: float, every_s: float = WATCH_EVERY_S, jump_s: float = JUMP_S) -> bool:
    """Ett vaktvarv som tog d_wall s på väggklockan och d_mono s på den monotona: stod processen still (varvet tog långt
    mer än every_s) eller hoppade väggklockan (de två skiljer mer än jump_s)? Då säger livstecknets ålder inget om loopen."""
    return d_mono > every_s + jump_s or abs(d_wall - d_mono) > jump_s


def _read_beat(path: str | None = None) -> dict | None:
    try:
        with open(path or PATH, encoding="utf-8") as f:
            d = json.load(f)
        return {"t": float(d["t"]), "busy_until": float(d.get("busy_until") or 0), "task": str(d.get("task") or "")}
    except Exception:
        return None


def watch(on_stall, on_recover=None, stall_s: float = STALL_S, every_s: float = WATCH_EVERY_S, path: str | None = None,
          clock=time.time, sleep=time.sleep, main_frame=_main_frame, stop=lambda: False, mono=None,
          on_hard=None, hard_s: float = HARD_S) -> None:
    """Se efter livstecknet tills stop() är sann. on_stall({text, where, stack}) en gång per stillestånd, on_recover(text) när
    det löst sig. Fel i anropen eller i själva kontrollen får aldrig fälla vakttråden. mono (time.monotonic): stilleståndet
    mäts som samma livstecken observerat oförändrat i stall_s monoton tid, och en paus/ett klockhopp (paused()) startar om
    observationsfönstret i stället för att bara hoppa över ett varv - annars rapporteras en loop som vaknat mitt i ett långt
    varv som stillastående på en slumpmässig rad (#723 m.fl.). Utan mono gäller väggklockans ålder som förut."""
    stalled = False
    hard_fired = False
    prev = None
    seen_t = None          # livstecknets tidsstämpel senast vi såg den ändras
    seen_since = None      # monoton tid då det nuvarande livstecknet först observerades oförändrat
    if mono is not None:
        try:
            prev = (clock(), mono())
        except Exception:
            prev = None
    while not stop():
        sleep(every_s)
        try:
            now = clock()
            if mono is None:
                ok, text = status(now=now, path=path, max_age=stall_s)
            else:
                cur_mono = mono()
                skip = prev is not None and paused(now - prev[0], cur_mono - prev[1], every_s)
                prev = (now, cur_mono)
                beat_d = _read_beat(path)
                beat_t = beat_d["t"] if beat_d else None
                if skip or beat_t != seen_t or seen_since is None:
                    # Paus/klockhopp, eller ett nytt livstecken: börja om observationen härifrån.
                    seen_t, seen_since = beat_t, cur_mono
                    hard_fired = False
                    if stalled and beat_t is not None:
                        stalled = False
                        if on_recover:
                            on_recover(f"livstecken för {max(0.0, now - beat_t):.0f} s sedan")
                    continue
                if beat_d and now < beat_d["busy_until"]:
                    seen_since = cur_mono        # med flit upptagen: fönstret börjar när uppgiftens tid är ute
                    ok, text = True, f"upptagen med {beat_d['task'] or 'en lång uppgift'}"
                else:
                    unchanged = cur_mono - seen_since if seen_since is not None else 0.0
                    ok = unchanged < stall_s
                    if on_hard and not hard_fired and unchanged >= hard_s:
                        hard_fired = True
                        where, stack = describe_stack(main_frame())
                        on_hard({"text": f"motorn har inte gett livstecken på {unchanged:.0f} s", "where": where,
                                 "stack": stack})
                    text = (f"livstecken för {max(0.0, now - beat_t):.0f} s sedan" if ok and beat_t is not None else
                            f"motorn har inte gett livstecken på {unchanged:.0f} s (gräns {stall_s:.0f} s)")
            if not ok and not stalled:
                stalled = True
                where, stack = describe_stack(main_frame())
                on_stall({"text": text, "where": where, "stack": stack})
            elif ok and stalled:
                stalled = False
                if on_recover:
                    on_recover(text)
        except Exception:
            pass


def start_watch(on_stall, on_recover=None, stall_s: float = STALL_S, every_s: float = WATCH_EVERY_S,
                on_hard=None, hard_s: float = HARD_S) -> threading.Thread:
    """Startar vakttråden (daemon). Skriver ett färskt livstecken först, så att en fil från en tidigare process (omstart i samma
    container) inte räknas som ett stillestånd direkt."""
    beat("start")
    t = threading.Thread(target=watch, args=(on_stall, on_recover, stall_s, every_s), kwargs={"mono": time.monotonic, "on_hard": on_hard, "hard_s": hard_s},
                         name="ew-heartbeat-watch", daemon=True)
    t.start()
    return t


def main() -> int:
    ok, text = status()
    print(("OK: " if ok else "OHÄLSOSAMT: ") + text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
