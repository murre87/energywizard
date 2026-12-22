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
