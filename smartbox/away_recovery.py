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


# Bortalägets frostskyddsmål är husets inställning (system_settings.away_target_temp),
# standard 15 °C. Visningar och styrning läser samma värde härifrån i stället för att
# hårdkoda 15 var för sig (idé från larsfrisks fork, AGPL-3.0; koden är vår egen).
DEFAULT_TARGET_C = 15.0
COLD_ALERT_HOME_C = 18.0


def target_c(value):
    """Husets bortalägesmål i °C, klämt till rimligt band; saknat/trasigt = standard."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return DEFAULT_TARGET_C
    if v != v or v in (float("inf"), float("-inf")):
        return DEFAULT_TARGET_C
    return min(20.0, max(5.0, v))


def cold_alert_threshold_c(away, away_target=None):
    """Tröskel för "Kallt inomhus!"-larmet.

    Hemma: 18 °C som förut. Borta hålls huset avsiktligt vid frostskyddsmålet
    (standard 15 °C), så 18-gränsen gav falsklarm varje bortaläge. Borta larmar
    det först tydligt under målet (mål − 2, klämt till 10–13 °C): huset på väg
    mot frysning larmar fortfarande, huset som gör vad det ska är tyst."""
    if not away:
        return COLD_ALERT_HOME_C
    return min(13.0, max(10.0, target_c(away_target) - 2.0))


def warmup_start(return_date, indoor_temp, comfort_target, away_target=None):
    """Uppskattad start för uppvärmning inför hemkomst, samma form som motorns
    fallback (0,3 °C/h + 1 h marginal). Motorn kan börja tidigare vid billigt
    pris eller inlärd modell; visningen märker passet som uppvärmning, inte
    exakt starttid. None utan framtida hemkomstdatum."""
    if return_date is None:
        return None
    try:
        comfort = float(comfort_target)
    except (TypeError, ValueError):
        comfort = 21.0
    try:
        indoor = float(indoor_temp)
    except (TypeError, ValueError):
        indoor = target_c(away_target)
    hours = max(0.0, comfort - indoor) / 0.3 + 1.0
    return return_date - timedelta(hours=hours)


def view(enabled, return_date, away_target=None, indoor_temp=None, comfort_target=None, now=None):
    """Bortaläget som visningarna (planklocka, plantext, dygnsgraf, HA-kort) läser det.

    None när bortaläget är av eller hemkomsten redan passerat (då gäller prisplanen
    igen). Annars {target_c, return_at, warmup_start} med aware tider."""
    if not enabled:
        return None
    ret = parse_return(return_date)
    if now is not None and ret is not None and classify(now, ret) == "due":
        return None
    if ret is not None and classify(now or ret, ret) == "stale":
        ret = None                      # gammalt datum: borta utan känd hemkomst
    return {"target_c": target_c(away_target), "return_at": ret,
            "warmup_start": warmup_start(ret, indoor_temp, comfort_target, away_target)}


def plan_mode_at(when, away_view):
    """'AWAY' | 'AWAY_WARMUP' | None för en tidpunkt i planen.

    None = bortaläget styr inte den tidpunkten (av, eller efter hemkomst),
    då gäller den vanliga prisplanen."""
    if not away_view or when is None:
        return None
    ret = away_view.get("return_at")
    if ret is not None and when >= ret:
        return None
    warm = away_view.get("warmup_start")
    if warm is not None and when >= warm:
        return "AWAY_WARMUP"
    return "AWAY"


def load_view(conn, now=None):
    """view() ur databasen för läsytorna (plantext, planklocka, dygnsgraf).
    Saknad kolumn före migrering eller trasig läsning = None (prisplanen som förut),
    aldrig ett fel som fäller planen."""
    from sqlalchemy import text
    now = now or datetime.now(timezone.utc)
    try:
        row = conn.execute(text(
            "SELECT away_mode_enabled, away_return_date, away_target_temp, temp_cheap "
            "FROM system_settings WHERE id = 1")).fetchone()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        try:
            row = conn.execute(text(
                "SELECT away_mode_enabled, away_return_date, NULL, temp_cheap "
                "FROM system_settings WHERE id = 1")).fetchone()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            return None
    if not row or not row[0]:
        return None
    try:
        # Manuellt pumpläge: motorn skickar inte frostskyddet, så planen ska
        # inte påstå bortaläge (samma spärr som away_block i mqtt_bridge).
        # Skuggläge simulerar däremot bortaläget och visar det som vanligt.
        manual = conn.execute(text(
            "SELECT mode FROM overrides WHERE device = 'pump_smart_mode'")).scalar()
        if str(manual or "auto").lower() == "manual":
            return None
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    indoor = None
    try:
        indoor = conn.execute(text(
            "SELECT indoor_temp FROM sensor_log WHERE indoor_temp IS NOT NULL "
            "ORDER BY timestamp DESC LIMIT 1")).scalar()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    ret = row[1]
    if ret is not None and getattr(ret, "tzinfo", None) is None:
        ret = ret.replace(tzinfo=timezone.utc)
    return view(True, ret, row[2], indoor, row[3], now)
