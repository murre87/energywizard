"""Manuell bil: en elbil utan integration i Home Assistant.

Bilen finns bara i house_config.yaml (evs[] med driver: manual). Användaren
anger namn, batteristorlek och laddnivå själv och kopplar bilen till en
laddare som redan finns i installationen. Laddningen styrs genom laddaren;
kabeln anses sitta i när bilens egen laddare rapporterar ansluten (main.py).
Laddnivån är det användaren senast matade in - den uppdateras inte av sig
själv, så den ska sättas när bilen kopplas in.

Modulen ligger i core, inte i smartbox/drivers/ (vendored från
energywizard-drivers). Funktionerna här ändrar bara en config-dict; att läsa
och skriva filen gör webdashboard/app.py.
"""
from __future__ import annotations

import re
import time
import unicodedata
from copy import deepcopy

from drivers.car import CarDriver
from drivers.host import homeassistant

DRIVER = "manual"


def _num(value, lo, hi):
    try:
        out = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return out if lo <= out <= hi else None


def manual_soc_value(value):
    """Laddnivå i procent ur config/användarens inmatning, eller None."""
    return _num(value, 0, 100)


MANUAL_SOC_MAX_AGE_S = 7 * 86400


def manual_soc_age_s(at, now_ts=None):
    """Åldern på den manuellt inmatade laddnivån, eller None utan tidsstämpel
    (äldre config: åldern är okänd och påstås aldrig vara färsk)."""
    try:
        at = float(at)
    except (TypeError, ValueError):
        return None
    if at <= 0:
        return None
    return max(0.0, (time.time() if now_ts is None else float(now_ts)) - at)


def manual_soc_fresh(at, now_ts=None) -> bool:
    age = manual_soc_age_s(at, now_ts)
    return age is not None and age <= MANUAL_SOC_MAX_AGE_S


class ManualCarDriver(CarDriver):
    """Bil utan HA-entiteter: SOC är manuellt inmatad, ingen kupévärme."""

    def __init__(self, id: str, battery_kwh: float, manual_soc=None, entities: dict | None = None,
                 manual_soc_at=None):
        self.id = id
        self.battery_kwh = battery_kwh
        self.manual_soc = manual_soc_value(manual_soc)
        self.manual_soc_at = manual_soc_at
        self._e = entities or {}

    def read_state(self) -> dict:
        plugged_e = self._e.get("plugged_in")
        stale = self.manual_soc is not None and not manual_soc_fresh(self.manual_soc_at)
        return {
            # En veckogammal handinmatad nivå är inte bilens nivå längre:
            # okänd hellre än fel i planeringen. Saknad tidsstämpel (gammal
            # config) räknas också som okänd ålder, inte som färsk.
            "soc": None if stale else self.manual_soc,
            "soc_stale": stale,
            "manual_soc": self.manual_soc,
            "manual_soc_at": self.manual_soc_at,
            "plugged_in": homeassistant._get_numeric_state(plugged_e) if plugged_e else None,
            "climate_temp": None,
            "climate_state": None,
            # main.py: kabeln sitter i när bilens egen laddare är ansluten -
            # bilen själv kan inte rapportera det.
            "manual": True,
        }

    def set_climate(self, hvac_mode: str, temperature: float | None = None) -> None:
        pass


def slugify_car_id(name: str, taken) -> str:
    """Stabilt id ur bilens namn: "Zeekr 7X" -> "zeekr_7x", unikt mot taken."""
    folded = unicodedata.normalize("NFKD", str(name or ""))
    ascii_name = "".join(c for c in folded if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_")[:40].strip("_")
    if not slug:
        slug = "bil"
    if slug[:1].isdigit():
        slug = "bil_" + slug
    taken = {str(t) for t in taken or []}
    candidate, n = slug, 2
    while candidate in taken:
        candidate = f"{slug}_{n}"
        n += 1
    return candidate


def _evs(cfg: dict) -> list:
    evs = cfg.get("evs")
    if not isinstance(evs, list):
        evs = []
        cfg["evs"] = evs
    return evs


def _top_chargers(cfg: dict) -> list:
    chargers = cfg.get("chargers")
    return chargers if isinstance(chargers, list) else []


def charger_key(charger: dict) -> str:
    """Nyckeln användaren väljer laddare med: fysiskt id som text."""
    return str((charger or {}).get("id") or "")


def unassigned_chargers(cfg: dict) -> list:
    """Laddare i toppnivåns chargers[] som ingen bil äger än."""
    owned = {charger_key(ev.get("charger")) for ev in _evs(cfg)
             if isinstance(ev, dict) and isinstance(ev.get("charger"), dict)}
    return [ch for ch in _top_chargers(cfg)
            if isinstance(ch, dict) and charger_key(ch) and charger_key(ch) not in owned]


def add_manual_car(cfg: dict, *, name, battery_kwh, manual_soc=None, charger_id=None) -> dict:
    """Lägg till en manuell bil i cfg (ändras på plats). Returnerar bilraden.

    charger_id pekar på en laddare i toppnivåns chargers[]; den flyttas in
    under bilen så handskakningen vet vems laddare det är. Utan laddare kan
    bilen planeras men inte laddas förrän en laddare kopplas.
    """
    name = str(name or "").strip()
    if not name or len(name) > 60:
        raise ValueError("Ange bilens namn.")
    kwh = _num(battery_kwh, 1, 300)
    if kwh is None:
        raise ValueError("Ange batteristorleken i kWh (1–300).")
    soc = None
    if manual_soc is not None and str(manual_soc).strip() != "":
        soc = manual_soc_value(manual_soc)
        if soc is None:
            raise ValueError("Laddnivån ska vara 0–100 %.")
    evs = _evs(cfg)
    car = {
        "id": slugify_car_id(name, [ev.get("id") for ev in evs if isinstance(ev, dict)]),
        "name": name,
        "driver": DRIVER,
        "battery_kwh": kwh,
        "manual_soc": soc,
        "manual_soc_at": int(time.time()) if soc is not None else None,
        "entities": {},
    }
    if charger_id:
        chargers = _top_chargers(cfg)
        match = next((ch for ch in chargers
                      if isinstance(ch, dict) and charger_key(ch) == str(charger_id)), None)
        if match is None:
            raise ValueError("Laddaren finns inte längre. Ladda om sidan och välj igen.")
        if any(isinstance(ev, dict) and isinstance(ev.get("charger"), dict)
               and charger_key(ev["charger"]) == str(charger_id) for ev in evs):
            raise ValueError("Laddaren är redan kopplad till en annan bil.")
        chargers.remove(match)
        cfg["chargers"] = chargers
        car["charger"] = deepcopy(match)
    evs.append(car)
    return car


def _manual_car(cfg: dict, car_id) -> dict:
    car = next((ev for ev in _evs(cfg)
                if isinstance(ev, dict) and ev.get("id") == car_id), None)
    if car is None:
        raise KeyError(car_id)
    if car.get("driver") != DRIVER:
        raise ValueError("Bilen är inte manuell.")
    return car


def set_manual_soc(cfg: dict, car_id, manual_soc) -> dict:
    """Uppdatera den manuella laddnivån (tomt = okänd)."""
    car = _manual_car(cfg, car_id)
    if manual_soc is None or str(manual_soc).strip() == "":
        car["manual_soc"] = None
        car["manual_soc_at"] = None
        return car
    soc = manual_soc_value(manual_soc)
    if soc is None:
        raise ValueError("Laddnivån ska vara 0–100 %.")
    car["manual_soc"] = soc
    car["manual_soc_at"] = int(time.time())
    return car


def remove_manual_car(cfg: dict, car_id) -> dict:
    """Ta bort en manuell bil. Dess laddare går tillbaka till chargers[]."""
    car = _manual_car(cfg, car_id)
    _evs(cfg).remove(car)
    charger = car.get("charger")
    if isinstance(charger, dict) and charger:
        chargers = _top_chargers(cfg)
        if not any(isinstance(ch, dict) and charger_key(ch) == charger_key(charger)
                   for ch in chargers):
            chargers.append(deepcopy(charger))
        cfg["chargers"] = chargers
    return car
