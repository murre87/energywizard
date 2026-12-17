"""An operator timer reset is separate from measured temperature history."""
from datetime import datetime, timezone
import math


def last_event(measured, reset_at=None, *, now=None):
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    if measured is not None:
        measured = measured.replace(tzinfo=timezone.utc) if measured.tzinfo is None else measured
    if (type(reset_at) not in (int, float) or not math.isfinite(reset_at)
            or not 0 < reset_at <= now):
        return measured
    reset = datetime.fromtimestamp(reset_at, timezone.utc)
    return max(measured, reset) if measured is not None else reset


def days_since(last, installed_at=None, *, now=None):
    """Dygn sedan legionellatemperaturen senast mättes.

    Aldrig mätt är inte automatiskt 999 dygn: en ny installation
    (Anton 2026-12-16, installerad samma dag) tvingades till
    legionellakörning från första minuten trots att pumpen nyss
    kopplats in och ingen historik kan finnas. Utan mätning räknas
    installationens ålder; först när den passerat gränsen utan en
    uppmätt körning är det verkligen för sent. Saknas även
    installationstid behålls 999 (okänd historik = kör)."""
    now = datetime.now(timezone.utc) if now is None else now
    if last is not None:
        last = last.replace(tzinfo=timezone.utc) if last.tzinfo is None else last
        return max(0.0, (now - last).total_seconds() / 86400.0)
    try:
        # installed_at skrivs som epoch (funnel.py) eller ISO (sponsor.py) -
        # båda måste tolkas, annars 999 dygn och tvingande legionella varje
        # pass hos en ny installation (Anton 2026-12-17).
        if isinstance(installed_at, (int, float)) and not isinstance(installed_at, bool):
            installed = datetime.fromtimestamp(installed_at, timezone.utc)
        else:
            installed = datetime.fromisoformat(str(installed_at).replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError, OSError):
        return 999.0
    if installed.tzinfo is None:
        installed = installed.replace(tzinfo=timezone.utc)
    age = (now - installed).total_seconds() / 86400.0
    return age if 0 <= age < 900 else 999.0
