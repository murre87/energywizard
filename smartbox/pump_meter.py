"""Pumpmätare och mätareditor (#900, idé från hittepos fork, egen implementation).

Värmepumpens eleffekt ska gå att lita på och gå att förklara. Därför:
  - En separat elmätare (total eller per fas) vinner över drivrutinsvärdet, som
    vinner över uppskattningen ur framledningen. Källan märks alltid ut:
    elmätare / drivrutin / uppskattad / okänd - i logg och UI, aldrig tyst.
  - Strikt validering: bara W/kW är effekt. En energiräknare (kWh, device_class
    energy, state_class total*) avvisas - den ser ut som en stor effekt och
    förstör COP och lastnedbrytningen. Negativa och orimliga värden avvisas.
  - Faser summeras bara komplett: saknas en fas förkastas hela summan i
    stället för att visa en för låg effekt som om den vore sann.
  - Uppmätta 0 W är ett giltigt värde (pumpen står stilla), inte saknad data.

Mätareditorn (webben, Inställningar -> Utrustning) sparar valen i
ew_settings under ``meter_editor`` så man kan byta pumpmätare, husets
huvudmätare och lägga till övriga förbrukare utan att köra om setup-guiden.
"""
import math
import re

import ew_settings

KEY = "meter_editor"
SOURCES = ("elmätare", "drivrutin", "uppskattad", "okänd")
MAX_PUMP_W = 30_000.0
_ENTITY = re.compile(r"^sensor\.[a-z0-9_]+$")


class MeterError(ValueError):
    """Fel med text som går att visa för användaren."""


def reading_w(value, unit=None, device_class=None, state_class=None):
    """En effektavläsning i W, eller None om den inte är en trovärdig effekt.

    Energiräknare avvisas på enhet, device_class och state_class - alla tre,
    för integrationer sätter dem olika. Utan enhet accepteras värdet som W
    (äldre givare), men en känd fel enhet (A, V, °C ...) avvisas."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    if not math.isfinite(v):
        return None
    dc = str(device_class or "").strip().lower()
    sc = str(state_class or "").strip().lower()
    if dc == "energy" or sc.startswith("total"):
        return None
    u = str(unit or "").strip().lower()
    if u in ("kw", "kilowatt", "kilowatts"):
        v *= 1000.0
    elif u not in ("", "w", "watt", "watts"):
        return None
    if v < 0 or v > MAX_PUMP_W:
        return None
    return round(v, 1)


def sum_w(readings):
    """Summan av fasavläsningar [(värde, enhet, device_class, state_class), ...].

    Allt eller inget: en saknad/ogiltig fas förkastar hela summan. Tom lista
    är ingen mätare (None), en ensam 0:a är uppmätta 0 W."""
    rows = list(readings or [])
    if not rows:
        return None
    total = 0.0
    for row in rows:
        w = reading_w(*row) if isinstance(row, (tuple, list)) else reading_w(row)
        if w is None:
            return None
        total += w
    return round(total, 1) if total <= MAX_PUMP_W else None


def resolve(meter_w=None, driver_w=None, estimate_w=None, running=None):
    """Väljer pumpens eleffekt med källa: elmätare > drivrutin > uppskattad.

    Uppskattningen används bara när kompressorn bevisligen går; annars är
    svaret okänt (None) i stället för en påhittad siffra."""
    for w, source in ((meter_w, "elmätare"), (driver_w, "drivrutin")):
        v = reading_w(w, "W")
        if v is not None:
            return {"w": v, "source": source}
    if running in (1, True) and estimate_w is not None:
        v = reading_w(estimate_w, "W")
        if v is not None:
            return {"w": v, "source": "uppskattad"}
    if running in (0, False):
        return {"w": 0.0, "source": "uppskattad"}
    return {"w": None, "source": "okänd"}


def _entities(value, limit=3):
    if isinstance(value, str):
        value = [value]
    out = []
    for e in value or []:
        if isinstance(e, str) and _ENTITY.match(e.strip()) and e.strip() not in out:
            out.append(e.strip())
    if len(out) > limit:
        raise MeterError("För många mätare valda")
    return out


def normalize(raw) -> dict:
    """Validerar mätareditorns konfig. Ogiltiga entiteter kastas med feltext,
    tappas aldrig tyst."""
    raw = raw if isinstance(raw, dict) else {}
    pump = raw.get("pump") if isinstance(raw.get("pump"), dict) else {}
    mode = pump.get("mode") if pump.get("mode") in ("total", "phases") else "total"
    pump_entities = _entities(pump.get("entities"))
    if mode == "total" and len(pump_entities) > 1:
        raise MeterError("Totalmätaren är en givare - välj faser för flera")
    if mode == "phases" and pump_entities and len(pump_entities) < 2:
        raise MeterError("Fasmätning kräver minst två faser")
    main = raw.get("main") if isinstance(raw.get("main"), dict) else {}
    main_entities = _entities(main.get("entities") or main.get("entity"), limit=1)
    others = []
    for o in raw.get("others") or []:
        if not isinstance(o, dict):
            continue
        name = str(o.get("name") or "").strip()[:60]
        ents = _entities(o.get("entities"))
        if not name and not ents:
            continue
        if not name:
            raise MeterError("Övrig förbrukare behöver ett namn")
        if not ents:
            raise MeterError("Övrig förbrukare behöver en mätare")
        others.append({"name": name, "entities": ents})
    if len(others) > 12:
        raise MeterError("För många övriga förbrukare")
    return {"pump": {"mode": mode, "entities": pump_entities},
            "main": {"entities": main_entities}, "others": others}


def from_house_config(house_cfg) -> dict:
    """Utgångsläge ur house_config.yaml: pumpens power_w-entiteter och
    huvudmätarens nettoeffekt, så editorn visar det som redan gäller."""
    cfg = house_cfg or {}
    hp_ents = ((cfg.get("heat_pump") or {}).get("entities") or {})
    pw = hp_ents.get("power_w")
    pump_entities = [e for e in (pw if isinstance(pw, list) else [pw]) if isinstance(e, str)]
    pm_ents = ((cfg.get("power_meter") or {}).get("entities") or {})
    main = pm_ents.get("power_w")
    try:
        return normalize({"pump": {"mode": "phases" if len(pump_entities) > 1 else "total",
                                   "entities": pump_entities},
                          "main": {"entities": [main] if isinstance(main, str) else []},
                          "others": []})
    except MeterError:
        return normalize({})


def load(house_cfg=None) -> dict:
    saved = ew_settings.get(KEY)
    if isinstance(saved, dict) and saved:
        try:
            return normalize(saved)
        except MeterError:
            pass
    return from_house_config(house_cfg)


def save(raw) -> dict:
    config = normalize(raw)
    ew_settings.update(**{KEY: config})
    return config


def pump_entities(config) -> list:
    return list(((config or {}).get("pump") or {}).get("entities") or [])


def main_entity(config):
    ents = ((config or {}).get("main") or {}).get("entities") or []
    return ents[0] if ents else None
