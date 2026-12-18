"""#1013: elområdet härleds och bekräftas, i stället för en tyst SE3-default.

Källor i ordning:
1. HA:s prissensor: Nord Pool från HACS har attributet ``region``, HA:s
   inbyggda Nord Pool har området i entitets-id:t (``sensor.nord_pool_se3_...``).
2. Hemmets koordinater i Sverige: ungefärliga gränser mellan SE1–SE4. Nära en
   gräns sägs det, så användaren kollar elnätsfakturan.

Förslaget sparas aldrig av sig självt: guiden visar det med källa och ägaren
bekräftar under Elpris.
"""
from __future__ import annotations

import re

AREAS = ("SE1", "SE2", "SE3", "SE4", "NO1", "NO2", "NO3", "NO4", "NO5",
         "DK1", "DK2", "FI", "EE", "LV", "LT")
_ID = re.compile(r"(?:^|[._])(se[1-4]|no[1-5]|dk[12]|fi|ee|lv|lt)(?=$|[._])", re.I)

# Ungefärliga breddgrader för gränserna i Sverige (norr om gränsen = lägre nummer).
_SE_BORDERS = ((65.0, "SE1"), (61.0, "SE2"), (56.7, "SE3"))
_NEAR = 0.4


def from_price_entity(entity_id: str | None, attributes: dict | None = None) -> str | None:
    region = str((attributes or {}).get("region") or "").strip().upper()
    if region in AREAS:
        return region
    m = _ID.search(str(entity_id or "").split(".", 1)[-1])
    return m.group(1).upper() if m else None


def from_coordinates(lat, lon) -> tuple[str, bool] | None:
    """(område, nära_gräns) för en punkt i Sverige, annars None."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (55.0 <= lat <= 69.5 and 10.5 <= lon <= 24.5):
        return None
    area = "SE4"
    for border, name in _SE_BORDERS:
        if lat >= border:
            area = name
            break
    near = any(abs(lat - border) < _NEAR for border, _ in _SE_BORDERS)
    return area, near


def suggest(country: str | None, lat=None, lon=None, price_entities=()) -> dict | None:
    """Förslag med källa och motivering. price_entities = [(entity_id, attributes)]."""
    for entity_id, attributes in price_entities or ():
        area = from_price_entity(entity_id, attributes)
        if area:
            return {"area": area, "kind": "price_entity", "source": "Home Assistants prissensor",
                    "why": f"Prissensorn {entity_id} gäller {area}."}
    if str(country or "SE").upper() != "SE":
        return None
    found = from_coordinates(lat, lon)
    if not found:
        return None
    area, near = found
    why = f"Hemmets position i Home Assistant ligger i {area}."
    if near:
        why += " Den ligger nära en gräns mellan elområden, så kolla elnätsfakturan."
    return {"area": area, "kind": "position", "source": "hemmets position i Home Assistant", "why": why,
            "near_border": near}
