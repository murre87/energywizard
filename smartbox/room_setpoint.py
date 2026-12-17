"""Rumsbörvärdet hålls inom pumpens eget intervall innan det skrivs (#978).

Thermia via Husdata tillåter 10-29 °C i rumsbörvärdesregistret (register 15). Ett mål
utanför (t.ex. ett lågt bortamål) avvisades förut av skyddet i vendored
thermia_pump._write_value_ok med ❌, telemetriärende och ingen skrivning alls. Målet
klampas i stället till pumpens gräns på core-sidan, där set_room_temp anropas
(main.py, system_test.py) - smartbox/drivers är vendored från energywizard-drivers
och ändras inte här.

Drivrutinen kan själv ange intervallet med attributet ROOM_TARGET_RANGE (samma mönster
som WATER_START_RANGE i water_setpoints.py); det är dit Thermia-gränsen hör på sikt,
i drivers-repot. Tills den drivrutinen anger den känner core igen den på klassnamnet.
Andra pumpar klampas inte: deras intervall är inte verifierade här, och ett påhittat
intervall hade tyst ändrat börvärden som pumpen faktiskt tar emot.
"""

# Klassnamn -> (min, max) i °C för drivrutiner som ännu inte anger ROOM_TARGET_RANGE själva.
_KNOWN_RANGES = {
    "ThermiaHusdataHeatPumpDriver": (10.0, 29.0),   # #978: Husdata-register 15
}


def target_range(driver):
    """(min, max) i °C för drivrutinen, eller None om intervallet inte är känt."""
    rng = getattr(driver, "ROOM_TARGET_RANGE", None)
    if rng:
        return float(rng[0]), float(rng[1])
    return _KNOWN_RANGES.get(type(driver).__name__)


def clamp(driver, target_c):
    """Målet i °C, klampat till pumpens intervall om det är känt. Ren funktion utan
    loggning: anroparen avgör när klampningen är värd en loggrad (main.py loggar vid
    skrivning, inte varje varv målet ligger utanför)."""
    target = float(target_c)
    rng = target_range(driver)
    if rng is None:
        return target
    return max(rng[0], min(rng[1], target))
