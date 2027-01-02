"""Disk- och databasvakt i UI (#1021, PoolTimeout-huset #1010).

Motorn skickade redan en notis vid 80 % klockan 08 (main.py), men webben sa
ingenting förrän databasen stannade. Här bedöms läget varje gång Översikt
laddas, och tillväxten räknas ur databasens storlek per dygn så varningen kan
säga ungefär hur länge det räcker. Inget raderas här: att städa historik är
ett eget beslut (downsample_old_data i motorn), aldrig en bieffekt av en vy.
"""

WARN_PCT = 85.0
CRIT_PCT = 95.0
WARN_FREE_GB = 3.0
CRIT_FREE_GB = 1.0
KEEP_SAMPLES = 14


def _existing_path(path):
    """Närmaste sökväg som finns, så PGDATA kan mätas innan katalogen skapats."""
    import os
    if not path:
        return None
    p = os.path.abspath(path)
    while True:
        if os.path.exists(p):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def disk_candidates():
    """Sökvägar vars filsystem kan stoppa databasen.

    HA-tillägget lägger Postgres i /config, enkel Docker i /data. Overlay-/
    kan se ledig ut medan den monterade datavolymen är full (#457).
    """
    import os
    raw = []
    pgdata = os.environ.get("PGDATA")
    if pgdata:
        raw.append(pgdata)
    settings = os.environ.get("EW_SETTINGS_PATH", "/data/energywizard.json")
    raw.append(os.path.dirname(settings) or "/data")
    raw.extend(("/config", "/data", "/"))
    seen = set()
    out = []
    for item in raw:
        path = _existing_path(item)
        if path and path not in seen:
            seen.add(path)
            out.append(path)
    return out


def measure_disk():
    """Användning för det mest fyllda relevanta filsystemet.

    Returnerar samma named tuple som shutil.disk_usage. Faller tillbaka
    på / om ingen kandidat går att läsa.
    """
    import shutil
    worst = None
    worst_pct = -1.0
    for path in disk_candidates():
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        if usage.total <= 0:
            continue
        pct = usage.used / usage.total * 100.0
        if worst is None or pct > worst_pct or (pct == worst_pct and usage.free < worst.free):
            worst = usage
            worst_pct = pct
    if worst is None:
        return shutil.disk_usage("/")
    return worst


def level(disk_pct, free_gb) -> str:
    if disk_pct is None or free_gb is None:
        return "unknown"
    if disk_pct >= CRIT_PCT or free_gb < CRIT_FREE_GB:
        return "critical"
    if disk_pct >= WARN_PCT or free_gb < WARN_FREE_GB:
        return "warn"
    return "ok"


def record(samples, day_iso, db_gb):
    """Dygnets databasstorlek in i listan [[datum, GB], ...], högst KEEP_SAMPLES dygn."""
    out = [s for s in (samples or []) if isinstance(s, (list, tuple)) and len(s) == 2 and s[0] != day_iso]
    if isinstance(db_gb, (int, float)) and db_gb >= 0:
        out.append([day_iso, round(float(db_gb), 4)])
    out.sort()
    return out[-KEEP_SAMPLES:]


def growth_gb_per_day(samples):
    """Tillväxt ur äldsta och nyaste provet, minst tre dygn isär. Krympande eller okänt ger None."""
    from datetime import date
    rows = [s for s in samples or [] if isinstance(s, (list, tuple)) and len(s) == 2]
    if len(rows) < 2:
        return None
    try:
        d0, d1 = date.fromisoformat(rows[0][0]), date.fromisoformat(rows[-1][0])
    except ValueError:
        return None
    days = (d1 - d0).days
    if days < 3:
        return None
    g = (float(rows[-1][1]) - float(rows[0][1])) / days
    return g if g > 0 else None


def assess(info, samples=None) -> dict:
    disk_pct = info.get("disk_pct")
    free_gb = info.get("disk_free_gb")
    lvl = level(disk_pct, free_gb)
    db_ok = info.get("db_ok")
    # #457: databasen nere (oftast full disk) ska synas i UI även när
    # diskprocenten i sig inte passerat varningsgränsen eller är okänd.
    if db_ok is False and lvl in ("ok", "unknown"):
        lvl = "warn"
    growth = growth_gb_per_day(samples)
    days_left = int(free_gb / growth) if growth and free_gb is not None else None
    return {
        "ok": True,
        "level": lvl,
        "disk_pct": round(disk_pct, 1) if disk_pct is not None else None,
        "free_gb": round(free_gb, 1) if free_gb is not None else None,
        "db_gb": round(info["db_total_gb"], 2) if info.get("db_total_gb") is not None else None,
        "sensor_log_gb": round(info["sensor_log_gb"], 2) if info.get("sensor_log_gb") is not None else None,
        "growth_gb_per_day": round(growth, 3) if growth else None,
        "days_left": days_left,
        "db_ok": db_ok,
    }
