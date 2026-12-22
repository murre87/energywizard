"""#1193: 0 W solceller i mörker är ett riktigt värde, inte okänt.

Fryst men numerisk solgivare döms okänd efter 15 min (main.py). Men HA
stämplar bara om vid ändring: 0 W hela natten är oförändrat, inte dött,
och husets förbrukning/Övrigt visade fel varje natt. Ett stale 0 godkänns
därför bara med bevis att det verkligen är mörkt (solhöjd under 5° vid
husets verkliga position) eller att panelerna är snötäckta
(solar_snow.covered). Stale 0 på dagen utan snö, stale värde över 0 i
mörker och okänd position förblir okänt - okänd≠0 åt båda hållen.
Från larsfrisk/energywizard lokal 12.7 (AGPL-3.0), anpassad: positionen
måste vara husets egen, aldrig reservläget.
"""
from __future__ import annotations

import calendar
import math
from datetime import datetime, timezone

DARK_ELEVATION_DEG = 5.0


def sun_elevation_deg(now, latitude, longitude):
    """Solhöjd i grader (NOAA-ekvationerna, samma som plan_clock._daylight).
    None vid ogiltig position/tid - okänd position bevisar ingen natt."""
    try:
        lat_f, lon_f = float(latitude), float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat_f <= 90 and -180 <= lon_f <= 180) or (lat_f, lon_f) == (0.0, 0.0):
        return None
    if not isinstance(now, datetime):
        return None
    ts = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
    hour = ts.hour + ts.minute / 60 + ts.second / 3600
    year_days = 366 if calendar.isleap(ts.year) else 365
    g = 2 * math.pi / year_days * (ts.timetuple().tm_yday - 1 + (hour - 12) / 24)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    angle = math.radians((hour * 60 + eq + 4 * lon_f) / 4 - 180)
    lat = math.radians(lat_f)
    sine = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(angle)
    return math.degrees(math.asin(max(-1.0, min(1.0, sine))))


def zero_is_real(now, latitude, longitude, location_source, snow_covered=False):
    """Bevisat mörkt eller snötäckt: stale 0 W är sant. Snöbeviset står
    på egna ben; mörker kräver husets verkliga position."""
    if snow_covered:
        return True
    if location_source in (None, "", "reserv"):
        return False
    elevation = sun_elevation_deg(now, latitude, longitude)
    return elevation is not None and elevation < DARK_ELEVATION_DEG


def stale_value(raw_w, now, latitude, longitude, location_source, snow_covered=False):
    """Värdet en stale solgivare får bidra med: 0.0 bara för bevisat
    sant noll, annars None (okänt)."""
    if raw_w is None or float(raw_w) != 0.0:
        return None
    return 0.0 if zero_is_real(now, latitude, longitude,
                               location_source, snow_covered) else None
