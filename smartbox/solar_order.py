"""Ordningen för solöverskottet (#430, del av Emlbens förslag #420): husbatteri, elbil, spabad, varmvatten, hus.

Sparas i ew_settings som solar_order = ["battery", "ev", "spa", "hotwater", "house"] (standard = det inbyggda
beteendet: batteriet laddar till sin prioritetsnivå, sedan elbilen, spabadet, varmvattnet och huset).

Regel: en last längre ned får bara STARTA på överskott när ingen last högre upp vill ha det och skulle kunna starta på
samma överskott. En högre last som redan går tar sin del; det som blir över (syns i mätaren) får nästa använda. En
högre last som nyss startat får JUST_STARTED på sig innan mätaren räknas som uppdaterad - annars kunde två laster starta
samma minut på samma överskott.

Husbatteriet regleras av sin egen styrning (battery_control): står elbilen eller en annan last före batteriet och vill
ha överskottet, vilar batteriet så att överskottet når lasten.
"""
from datetime import timedelta

LOADS = ("battery", "ev", "spa", "hotwater", "house")
DEFAULT = list(LOADS)
NAMES = {"battery": "Husbatteri", "ev": "Elbil", "spa": "Spabad", "hotwater": "Varmvatten", "house": "Huset"}
JUST_STARTED = timedelta(minutes=5)


def normalize(raw) -> list:
    """Giltig ordning med alla laster precis en gång; okända tas bort, saknade läggs sist i standardordning."""
    out = [x for x in (raw or []) if x in LOADS]
    out = list(dict.fromkeys(out))
    return out + [x for x in DEFAULT if x not in out]


def before(order, a, b) -> bool:
    o = normalize(order)
    return o.index(a) < o.index(b)


def blocker(load, order, info, surplus_w, now):
    """Den högre last som ska få överskottet före `load`, eller None om `load` får starta.
    info[x] = {"wants": bool, "active": bool, "since": datetime|None, "min_w": W som krävs för att starta}."""
    o = normalize(order)
    for h in o[:o.index(load)]:
        i = info.get(h) or {}
        if not i.get("wants"):
            continue
        if i.get("active"):
            since = i.get("since")
            if since is not None and now - since < JUST_STARTED:
                return h                        # nyss startad: mätaren visar inte dess förbrukning än
            continue                            # går redan - det som blir över får nästa ta
        if surplus_w >= float(i.get("min_w") or 0):
            return h                            # vill ha och kan starta på det här överskottet
    return None


def _section(cfg, key) -> dict:
    v = (cfg or {}).get(key)
    return v if isinstance(v, dict) else {}


def _enabled(section: dict) -> bool:
    return bool(section) and section.get("enabled") is not False


def available_loads(cfg) -> list:
    """Lasterna huset faktiskt har (nattloop 2026-12-17: "Husbatteri först"
    visades hos Emil/Anton som inte har husbatteri). Huset finns alltid.
    Tomt batteriskal (bara enabled:true) är inget batteri, som i
    verifieringen. Okänd/tom config: alla laster, som förut."""
    if not cfg:
        return list(LOADS)
    bat = _section(cfg, "battery")
    has_battery = _enabled(bat) and bool(
        bat.get("driver") or bat.get("capacity_kwh") or bat.get("entities"))
    hp = _section(cfg, "heat_pump")
    hw = _section(hp, "hot_water_control")
    ents = _section(hp, "entities")
    has_hotwater = _enabled(hp) and bool(
        hw.get("enabled") or ents.get("water_temp") or ents.get("water_temp_top")
        or ents.get("water_temp_mid") or ents.get("water_temp_start")
        or str(hp.get("driver") or "") in
        ("thermia_husdata", "nibe_local", "nibe_myuplink", "heishamon", "daikin"))
    present = {
        "battery": has_battery,
        "ev": bool([e for e in (cfg.get("evs") or []) if isinstance(e, dict)]),
        "spa": _enabled(_section(cfg, "spa")),
        "hotwater": has_hotwater,
        "house": True,
    }
    return [x for x in LOADS if present[x]]


def visible_order(order, cfg) -> list:
    """Ordningen som visas: bara laster huset har, i sparad ordning."""
    avail = available_loads(cfg)
    return [x for x in normalize(order) if x in avail]


def merge_visible(order, visible, cfg) -> list:
    """Spara en omordnad synlig lista utan att tappa dolda laster: de
    synliga platserna i den fulla ordningen ersätts i tur och ordning,
    dolda laster behåller sin plats om utrustningen kommer tillbaka."""
    avail = available_loads(cfg)
    visible = [x for x in (visible or []) if x in avail]
    if sorted(set(visible)) != sorted(avail):
        raise ValueError("Ordningen ska innehålla varje last huset har en gång")
    it = iter(visible)
    return [next(it) if x in avail else x for x in normalize(order)]
