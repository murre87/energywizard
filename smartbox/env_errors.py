"""env_errors.py - fel i användarens miljö, inte i EnergyWizard (Emil 2026-11-13: "Diskfull kan väl inte vi göra något
åt hos användarna? Dessa fel ska inte rapporteras").

Full disk och en databas som inte svarar (anslutningspoolen tom, Postgres nere) beror på datorn EnergyWizard körs på.
De rapporteras inte som programfel (telemetry.py), räknas inte som fel i samlaren eller på Installationer, och blir
inga GitHub-ärenden. I stället får användaren veta det hemma: en avisering högst var sjätte timme, så att huset inte
står still utan förklaring.
"""
import threading
import time

# QueryCanceled/LockNotAvailable (#868/#937/#871): våra egna lock-/statement_timeouts avbröt frågan för att
# databasen inte hann svara i tid (låskö, långsam disk). Det är samma sak som PoolTimeout - databasen svarar
# inte - och ska grupperas som ETT DatabaseUnavailable-ärende (#457), inte ett ärende per modul som råkade
# fråga. Källställena som kan degradera snyggt loggar ⚠️ i stället och når aldrig hit.
TYPES = {"DiskFull", "PoolTimeout", "OperationalError", "TooManyConnections", "AdminShutdown", "CannotConnectNow",
         "ConnectionTimeout", "InsufficientResources", "OutOfMemory", "QueryCanceled", "LockNotAvailable",
         "DatabaseBackoff", "IdleInTransactionSessionTimeout"}
SQLSTATES = {"53100", "53200", "53300", "57P01", "57P03", "08001", "08006", "57014", "55P03", "25P03"}
NOTIFY_EVERY_S = 6 * 3600
_last = {"at": 0.0}
_disk_full_at = {"at": 0.0}
DB_GROUP = ("database", "DatabaseUnavailable")      # ett samlat felärende när databasen svarar inte (disken inte full)


def _disk_critical() -> bool:
    """Disken i praktiken full (>=95 % eller <1 GB ledigt, samma kritiska
    gräns som storage_watch)? Mäter datavolymen (/config, /data, PGDATA),
    inte bara overlay-/: tilläggets databas ligger inte på / (#457).
    Läsfel ger False - då rapporteras som förut."""
    try:
        import storage_watch
        d = storage_watch.measure_disk()
        return d.used / d.total * 100 >= 95.0 or d.free / 1e9 < 1.0
    except Exception:
        return False


def should_report_db(error_type: str) -> bool:
    """Full disk: aldrig rapport. Databasen nere utan full disk (senaste dygnet): rapporteras som ETT samlat fel, för
    lazgeo hittade en riktig poolbugg (PR #363) - en sådan ska inte försvinna ur sikte (Emil 2026-11-13).
    #457: full disk visar sig oftast som PoolTimeout/DatabaseBackoff, inte
    DiskFull/53100, och minnet av ett DiskFull nollas vid omstart - så den
    verkliga disken kontrolleras också. Annars återöppnar telemetrin ärendet
    för ett hus vars enda fel är användarens fulla disk. När plats frigjorts
    och felet ändå kvarstår rapporteras det igen."""
    if error_type == "DiskFull" or _disk_critical():
        _disk_full_at["at"] = time.time()
        return False
    return time.time() - _disk_full_at["at"] > 86400


def is_env(error_type: str | None, exc=None) -> bool:
    if error_type in TYPES:
        return True
    return getattr(exc, "sqlstate", None) in SQLSTATES


def is_env_key(key: str) -> bool:
    """För samlaren och gränssnitten: 'modul: Feltyp' eller bara 'Feltyp'."""
    return str(key or "").rsplit(":", 1)[-1].strip().split("@")[0] in TYPES


def note(error_type: str) -> None:
    """Säg till användaren (högst var sjätte timme). Aldrig ett fel i sig."""
    now = time.time()
    if now - _last["at"] < NOTIFY_EVERY_S:
        return
    _last["at"] = now
    disk = error_type == "DiskFull"
    title = "💾 Disken är full" if disk else "🗄️ Databasen svarar inte"
    msg = ("EnergyWizards databas kan inte skriva eftersom disken är full. Styrningen fortsätter så gott den kan, men "
           "historik och planer sparas inte. Frigör utrymme på datorn eller minneskortet (t.ex. gamla säkerhetskopior "
           "i Home Assistant)." if disk else
           "EnergyWizards databas svarar inte just nu. Vanligast är att disken är full eller att datorn har för lite "
           "minne. Styrningen fortsätter så gott den kan; kontrollera ledigt utrymme och starta om tillägget om det "
           "inte går över.")
    try:
        import notifier
        notifier.send_emil(title, msg, key="system")
    except Exception:
        pass


# ---- Databasbrytare (2026-12-21, hus 684a1da6 + 556484fe) ---------------------------------------------
# När databasen är nere eller så långsam att frågor avbryts (QueryCanceled efter statement_timeout,
# PoolTimeout när alla poolanslutningar hålls av sådana frågor) väntade VARJE modul i huvudloopen
# poolens timeout (10 s) eller frågans tak (5 min) var för sig: loopen stod still i minuter, elmätaren
# frös i datan, historiken fick hål och varje modul rapporterade samma rotfel. Brytaren är delad av
# settings- och logger-poolerna (samma databas, samma process): efter tre miljöfel inom två minuter
# faller nya databasförsök direkt (DatabaseBackoff, inget väntande) under en paus som växer
# 30 s -> 60 -> 120 -> 240 -> högst 300 s. Efter pausen släpps ETT provförsök igenom; lyckas det är
# brytaren stängd igen, annars ny längre paus. Anroparna faller tillbaka på senast kända värden som
# förut - skillnaden är att de får svaret direkt och styrningen mot Home Assistant fortsätter.
# En lyckad fråga i normal drift räknar ner felräknaren med ett i stället för att nolla den, så en
# databas som svarar varannan gång ändå öppnar brytaren till slut.

class DatabaseBackoff(Exception):
    """Databasen svarade inte nyss; brytaren pausar nya försök en stund (se ovan). Miljöfel, grupperas
    som DatabaseUnavailable precis som PoolTimeout - aldrig ett ärende per modul."""


BREAKER_THRESHOLD = 3
BREAKER_WINDOW_S = 120.0
BREAKER_BASE_S = 30.0
BREAKER_MAX_S = 300.0
_breaker_lock = threading.Lock()
_breaker = {"failures": [], "opened_until": 0.0, "backoff": BREAKER_BASE_S, "probe": False, "probe_at": 0.0}


def db_gate(now: float | None = None) -> bool:
    """True om ett databasförsök får göras nu. Under pausen: False (anroparen faller direkt tillbaka).
    När pausen gått ut släpps ett enda provförsök igenom tills dess utfall är känt."""
    now = time.time() if now is None else now
    with _breaker_lock:
        if now < _breaker["opened_until"]:
            return False
        if _breaker["probe"] and now - _breaker["probe_at"] > BREAKER_MAX_S + 60:
            _breaker["probe"] = False         # provförsöket rapporterade aldrig (tråden dog): släpp ett nytt
        if _breaker["opened_until"] and not _breaker["probe"]:
            _breaker["probe"] = True          # provförsöket; övriga väntar på utfallet
            _breaker["probe_at"] = now
            return True
        return not _breaker["probe"]


def db_backoff_remaining(now: float | None = None) -> float:
    now = time.time() if now is None else now
    with _breaker_lock:
        return max(0.0, _breaker["opened_until"] - now)


def db_success() -> None:
    with _breaker_lock:
        if _breaker["probe"] or _breaker["opened_until"]:
            _breaker.update(failures=[], opened_until=0.0, backoff=BREAKER_BASE_S, probe=False)
        elif _breaker["failures"]:
            _breaker["failures"].pop(0)


def db_failure(exc, now: float | None = None) -> None:
    """Registrera utfallet av ett databasförsök. Bara miljöfel (databasen svarar inte/full disk) räknas;
    ett programfel hos anroparen säger inget om databasen och släpper bara ett eventuellt provförsök."""
    now = time.time() if now is None else now
    with _breaker_lock:
        was_probe = _breaker["probe"]
        _breaker["probe"] = False
        if not is_env(type(exc).__name__, exc):
            return
        if now < _breaker["opened_until"] and not was_probe:
            return                            # redan öppen: pågående försök förlänger inte pausen
        _breaker["failures"] = [t for t in _breaker["failures"] if now - t < BREAKER_WINDOW_S] + [now]
        if was_probe or len(_breaker["failures"]) >= BREAKER_THRESHOLD:
            pause = _breaker["backoff"]
            _breaker["opened_until"] = now + pause
            _breaker["backoff"] = min(pause * 2, BREAKER_MAX_S)
            _breaker["failures"] = []
            print(f"⚠️ Databasen svarar inte ({type(exc).__name__}) - pausar databasförsök i {pause:.0f} s, "
                  f"styrningen fortsätter med senast kända värden.", flush=True)
