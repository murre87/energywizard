"""Entitetshälsa i verifieringen (variant A): hälsopoäng per vald entitet.

Ren logik utan databas/nät, som verification.py: tar husets config + Home
Assistants states (dict entity_id -> state-objekt) och ger en rad per vald
entitet med konkret värde och hälsa — frisk, varning eller blockerande.

Poängen (Emils valda A-variant): verifieringen ska inte bara fråga "stämmer
utrustningen?" utan visa om entiteterna som valts faktiskt lever:
- unavailable/unknown (Easee som inte svarar varnar, elmätare blockerar —
  utan den är säkringsskyddet blint, samma regel som saknad lastmätare)
- fruset värde (samma värde i timmar; solmätare på 0 W i dygn)
- fel enhet (kWh vald som effekt, °F där °C väntas ...)
- orimligt tecken/storlek (sol som visar negativt, innetemp 85 °C)
- prognos vald som mätning (Forecast.Solar/Solcast är ingen mätare)
- huvudsäkring som är ett standardvärde ingen valt (25 A) blockerar tills
  storleken valts — fel storlek ger fel skydd.

Varningar i klartext med det konkreta värdet, t.ex. "Din solmätare har
visat 0 W i 3 dygn — är det rätt entitet?".

Telemetri: bara typ + felkod ur fasta listor (telemetry_tags), aldrig
entitets-id, namn eller värden.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

# Fasta listor — telemetrin får bara innehålla dessa, inget annat.
TYPES = ("lastmatare", "innetemp", "sol", "varme", "laddbox", "sakring")
ERROR_CODES = ("unavailable", "unknown", "frozen", "wrong_unit",
               "unreasonable", "forecast_as_meter", "default_unconfirmed",
               "price_as_meter")

# Entitetstyp -> verifieringskort (verification.build_items).
ITEM_BY_TYPE = {"lastmatare": "lastmatare", "innetemp": "innetemp",
                "sol": "solceller", "varme": "varmepump",
                "laddbox": "laddbox", "sakring": "sakring"}

_UNITS = {
    "power_w": {"W", "kW", "MW", "mW"},
    "current_a": {"A", "mA"},
    "voltage_v": {"V"},
    "temp_c": {"°C", "°F", "C", "F"},
    "soc_pct": {"%"},
}
_ENERGY_UNITS = {"Wh", "kWh", "MWh", "GWh"}
# Samma värde längre än så är fruset, per sorts mätning. Effekt/ström ändras
# hela tiden i ett levande hus; temperatur får stå stilla längre.
_FROZEN_HOURS = {"power_w": 6.0, "current_a": 6.0, "voltage_v": 12.0,
                 "temp_c": 24.0, "soc_pct": 72.0}
_FORECAST_HINT = re.compile(r"forecast[._ ]?solar|solcast", re.I)
# Prissensor vald som elmätare (veckokoll punkt 5: Tibber Price Sensor
# i 1 hus). Den visar kr/kWh, mäter ingen effekt — säkringsskyddet är
# lika blint som utan mätare.
_PRICE_HINT = re.compile(
    r"price[._ ]?sensor|elpris|spotpris|nordpool.*price|tibber.*price|"
    r"price.*tibber|_price$|prisgivare", re.I)
_PRICE_UNITS = {"kr/kwh", "sek/kwh", "öre/kwh", "ore/kwh", "eur/kwh",
                "€/kwh", "czk/kwh", "nok/kwh", "dkk/kwh", "gbp/kwh",
                "kr/mwh", "sek/mwh", "eur/mwh", "czk/mwh"}


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _enabled(section: dict) -> bool:
    return bool(section) and section.get("enabled") is not False


def _pump_address_missing(cfg) -> bool:
    try:
        import onboarding_status
        return onboarding_status.pump_address_missing(cfg)
    except Exception:
        return False


def _fmt(value, unit=""):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(v) >= 1000:
        text = f"{v:,.0f}".replace(",", " ")
    elif v == int(v):
        text = f"{v:.0f}"
    else:
        text = f"{v:.1f}".replace(".", ",")
    return f"{text} {unit}".strip()


def _age_hours(state: dict, now: datetime) -> float | None:
    raw = state.get("last_changed") or state.get("last_updated")
    if not raw:
        return None
    try:
        changed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if changed.tzinfo is None:
        changed = changed.replace(tzinfo=timezone.utc)
    return max(0.0, (now - changed).total_seconds() / 3600.0)


def _age_text(hours: float) -> str:
    if hours >= 48:
        return f"{hours / 24:.0f} dygn"
    if hours >= 1:
        return f"{hours:.0f} timmar"
    return "en stund"


def _entry(type_, label, entity, value_text, status, codes, messages):
    return {"type": type_, "label": label, "entity": entity,
            "value_text": value_text, "status": status,
            "codes": codes, "messages": messages,
            "item_id": ITEM_BY_TYPE[type_]}


def _blocking_codes(type_, codes) -> bool:
    """Elmätaren blockerar när den inte går att lita på (säkringsskyddet
    blint); säkringens standardvärde blockerar tills storleken valts.
    Allt annat varnar och får godkännas medvetet ("kör ändå")."""
    if type_ == "sakring":
        return "default_unconfirmed" in codes
    if type_ == "lastmatare":
        return any(c in codes for c in
                   ("unavailable", "unknown", "wrong_unit",
                    "forecast_as_meter", "price_as_meter"))
    return False


def assess(type_, label, entity, state, kind, now=None, *, noun=None):
    """Hälsopoäng för en vald entitet. state = HA:s state-objekt eller None.
    kind: power_w/current_a/voltage_v/temp_c/soc_pct/status.
    noun: vad entiteten kallas i varningstexten ("solmätare")."""
    now = now or datetime.now(timezone.utc)
    noun = noun or label.lower()
    state = _d(state)
    raw = state.get("state")
    attrs = _d(state.get("attributes"))
    unit = str(attrs.get("unit_of_measurement") or "").strip()
    codes, messages = [], []

    if raw is None or str(raw).strip() == "" or str(raw).lower() == "unavailable":
        codes.append("unavailable")
        messages.append(f"{label} svarar inte (unavailable) — kontrollera att "
                        "enheten är på och ansluten i Home Assistant.")
        return _finish(type_, label, entity, "svarar inte", codes, messages)
    if str(raw).lower() == "unknown":
        codes.append("unknown")
        messages.append(f"{label} har inget värde än (unknown) — den har inte "
                        "rapporterat något till Home Assistant.")
        return _finish(type_, label, entity, "inget värde", codes, messages)

    # Prognos vald som mätning: Forecast.Solar/Solcast räknar fram ett värde,
    # mäter ingenting. Gäller mätartyperna, inte t.ex. en laddboxstatus.
    if type_ in ("sol", "lastmatare"):
        haystack = " ".join(str(x or "") for x in (
            entity, attrs.get("friendly_name"), attrs.get("attribution")))
        if _FORECAST_HINT.search(haystack):
            codes.append("forecast_as_meter")
            messages.append(
                f"Det här ser ut som en prognos (Forecast.Solar/Solcast), inte en "
                f"mätare. En prognos mäter ingenting — välj den riktiga {noun}n "
                "i stället.")
    # Prissensor vald som elmätare: visar elpriset, mäter ingen effekt.
    if type_ == "lastmatare":
        haystack = " ".join(str(x or "") for x in (
            entity, attrs.get("friendly_name"), attrs.get("attribution")))
        if unit.lower() in _PRICE_UNITS or _PRICE_HINT.search(haystack):
            codes.append("price_as_meter")
            messages.append(
                "Det här är en prissensor, inte en elmätare. Den visar "
                "elpriset och mäter ingen effekt — välj elmätaren "
                "(Pulse/P1) i stället.")

    if kind == "status":
        return _finish(type_, label, entity, str(raw), codes, messages)

    try:
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError
    except (TypeError, ValueError):
        codes.append("unreasonable")
        messages.append(f"{label} visar ”{raw}”, som inte är ett tal vi kan "
                        "styra efter — är det rätt entitet?")
        return _finish(type_, label, entity, str(raw), codes, messages)

    # Fel enhet: energigivare (kWh) vald som effekt är klassikern (#913),
    # men även t.ex. A där W väntas eller % där °C väntas.
    if unit and unit not in _UNITS.get(kind, set()):
        codes.append("wrong_unit")
        if kind == "power_w" and (unit in _ENERGY_UNITS
                                  or attrs.get("device_class") == "energy"):
            messages.append(
                f"{label} är en energigivare ({unit}), inte en effektgivare. "
                "Den räknar ihop kilowattimmar över tid — välj entiteten som "
                "visar effekt i W eller kW just nu.")
        else:
            want = {"power_w": "W eller kW", "current_a": "A", "voltage_v": "V",
                    "temp_c": "°C", "soc_pct": "%"}.get(kind, "")
            messages.append(
                f"{label} visar {unit}, men här väntas {want} — är det rätt entitet?")

    # Orimligt tecken/storlek.
    shown = _fmt(value, unit)
    bad = None
    if type_ == "sol" and kind == "power_w" and value < -50:
        bad = (f"Din solmätare visar {shown} — solceller kan inte förbruka "
               "el. Tecknet är troligen omvänt eller så är det fel entitet.")
    elif kind == "power_w" and abs(value) > 100_000:
        bad = (f"{label} visar {shown}, orimligt mycket för ett hus — "
               "troligen fel entitet eller fel skala.")
    elif kind == "current_a" and (value < 0 or value > 250):
        bad = f"{label} visar {shown}, som inte kan stämma för en fasström."
    elif kind == "voltage_v" and not 150 <= value <= 300:
        bad = f"{label} visar {shown}, långt från nätspänningen runt 230 V."
    elif kind == "temp_c" and type_ == "innetemp" and not -10 <= value <= 40:
        bad = (f"{label} visar {shown} inne — det kan inte stämma. "
               "Är det rätt givare?")
    elif kind == "temp_c" and not -45 <= value <= 95:
        bad = f"{label} visar {shown}, som inte kan stämma för den här givaren."
    elif kind == "soc_pct" and not 0 <= value <= 100:
        bad = f"{label} visar {shown}, utanför 0–100 %."
    if bad:
        codes.append("unreasonable")
        messages.append(bad)

    # Fruset värde: samma värde i timmar. Sol på exakt 0 över mer än ett
    # dygn är A-variantens exempel — natten förklarar timmar, inte dygn.
    # Punkt 3: den generiska 6 h-gränsen för effekt flaggade ändå sol
    # 0 W som frusen varje vinternatt (last_changed rör sig inte i
    # mörkret), så 36 h-regeln måste gälla ensam för sol på 0. Samma
    # sak laddbox på 0 W: en box i vila utan bil visar 0 i dygn och
    # det går inte att skilja från en död givare — unavailable fångas
    # ändå, frusen på 0 påstås aldrig.
    age = _age_hours(state, now)
    if age is not None and "wrong_unit" not in codes:
        if type_ == "sol" and kind == "power_w" and value == 0:
            if age >= 36:
                codes.append("frozen")
                messages.append(
                    f"Din solmätare har visat 0 W i {_age_text(age)} — är det rätt "
                    "entitet? Även molniga dagar ger lite solel mitt på dagen.")
        elif type_ == "laddbox" and kind == "power_w" and value == 0:
            pass
        elif age >= _FROZEN_HOURS.get(kind, 24.0):
            codes.append("frozen")
            messages.append(
                f"{label} har visat samma värde ({shown}) i {_age_text(age)} — "
                "givaren verkar ha fastnat eller tappat kontakten.")
    return _finish(type_, label, entity, shown, codes, messages)


def _finish(type_, label, entity, value_text, codes, messages):
    status = "blocking" if _blocking_codes(type_, codes) else \
        "warn" if codes else "ok"
    if status == "ok":
        messages = [f"{label} är frisk."]
    return _entry(type_, label, entity, value_text, status, codes, messages)


def _first_entity(entities: dict, keys) -> tuple:
    for key in keys:
        value = entities.get(key)
        if isinstance(value, str) and value:
            return key, value
        if isinstance(value, (list, tuple)) and value and isinstance(value[0], str):
            return key, value[0]
    return None, None


STANDARD_FUSES = (16, 20, 25, 35, 50, 63)


def fuse_floor(peak_a):
    """#1013: minsta vanliga huvudsäkring som klarar den högsta uppmätta fasströmmen, eller None.
    Minutsnitt underskattar toppar, så det är en undre gräns - aldrig ett tyst val."""
    try:
        peak = float(peak_a)
    except (TypeError, ValueError):
        return None
    if not peak > 0 or peak > 200:
        return None
    return next((f for f in STANDARD_FUSES if f >= peak), None)


def collect(cfg, states, indoor_sensors=None, husdata=None, fuse_chosen=None,
            now=None, fuse_peak_a=None, ocpp_stations=None) -> list:
    """En hälsorad per vald entitet för de sex A-postera: elmätare/Pulse,
    innegivare, solmätare, värmepump (Thermia), laddbox (Easee) och
    huvudsäkring. Bara det huset faktiskt har valt — frånvaro bekräftas av
    verifieringskortet självt, inte här."""
    cfg, states = _d(cfg), _d(states)
    now = now or datetime.now(timezone.utc)
    out = []
    if ocpp_stations is None:
        # Läs motorns OCPP-statusfil (samma som webben). Gammal fil = ingen
        # ansluten box; saknad fil = ingen OCPP-server rapporterad ännu.
        ocpp_stations = []
        try:
            import json as _json
            import os as _os
            import time as _time
            with open(_os.environ.get("EW_OCPP_STATUS_PATH",
                                      "/data/ocpp_status.json"),
                      encoding="utf-8") as _f:
                _status = _json.load(_f)
            if _time.time() - float(_status.get("updated_at") or 0) <= 180:
                ocpp_stations = _status.get("stations") or []
        except Exception:
            ocpp_stations = []

    pm = _d(cfg.get("power_meter"))
    if str(pm.get("driver") or "").strip():
        label = "Pulse i elmätaren" if "pulse" in str(pm["driver"]) else "Elmätare"
        key, entity = _first_entity(_d(pm.get("entities")),
                                    ("power_w", "import_w", "current_l1",
                                     "voltage_l1", "export_w"))
        if not entity and "pulse" in str(pm["driver"]):
            # Auto-upptäckt Pulse (ingen entitet i config): samma namnmönster
            # som homeassistant.detect_tibber_pulse letar efter.
            for eid in sorted(states):
                if re.match(r"sensor\..+_(?:strom_fas|current_phase|current_l)1$", eid):
                    key, entity = "current_l1", eid
                    break
        if entity:
            kind = {"current_l1": "current_a", "voltage_l1": "voltage_v"}.get(key, "power_w")
            out.append(assess("lastmatare", label, entity, states.get(entity),
                              kind, now, noun="elmätare"))

    hp = _d(cfg.get("heat_pump"))
    hp_entities = _d(hp.get("entities"))
    sensors = [s for s in (indoor_sensors or []) if isinstance(s, dict) and s.get("entity")]
    if sensors:
        for s in sensors:
            label = f"Innegivare {s.get('label') or s['entity']}"
            out.append(assess("innetemp", label, s["entity"],
                              states.get(s["entity"]), "temp_c", now,
                              noun="innegivare"))
    elif hp_entities.get("indoor_temp"):
        out.append(assess("innetemp", "Värmepumpens rumsgivare",
                          hp_entities["indoor_temp"],
                          states.get(hp_entities["indoor_temp"]), "temp_c", now,
                          noun="innegivare"))

    solar = _d(cfg.get("solar"))
    if _enabled(solar):
        _key, entity = _first_entity(_d(solar.get("entities")),
                                     ("pv_power_w", "power_w", "pv_power"))
        if not entity and str(solar.get("driver") or "") == "solaredge":
            # SolarEdge-drivrutinens standardnamn (drivers/ha_solaredge.py).
            entity = next((e for e in ("sensor.solaredge_i1_ac_power",
                                       "sensor.solaredge_current_power",
                                       "sensor.solaredge_ac_power")
                           if e in states), None)
        if entity:
            out.append(assess("sol", "Solmätare", entity, states.get(entity),
                              "power_w", now, noun="solmätare"))

    if _enabled(hp):
        driver = str(hp.get("driver") or "")
        label = "Thermia" if "thermia" in driver else "Värmepump"
        if driver == "thermia_husdata":
            values = _d(_d(husdata).get("values")) or {
                str(r.get("label")).lower(): r.get("value")
                for r in (_d(husdata).get("readings") or [])
                if isinstance(r, dict) and r.get("label") and r.get("value")}
            if values:
                shown = ", ".join(
                    f"{k} {v}" if str(v).endswith("°C") else f"{k} {_fmt(v, '°C')}"
                    for k, v in values.items())
                out.append(_entry("varme", label, None, shown, "ok", [],
                                  [f"{label} svarar via Husdata."]))
            elif _pump_address_missing(cfg):
                # Ingen adress angiven (Stockholm c8d9a0ed): säg det,
                # inte "kontrollera gatewayen" — det finns ingen
                # adress att kontrollera gatewayen på än.
                out.append(_entry(
                    "varme", label, None, "saknar adress", "warn",
                    ["unavailable"],
                    [f"{label} saknar adress: ingen adress till "
                     "Husdata-boxen är angiven, så EnergyWizard kan "
                     "varken läsa eller styra pumpen. Sök Husdata på "
                     "nätverket i kortet på Översikt, eller skriv in "
                     "Husdata-boxens IP-adress där."]))
            else:
                out.append(_entry(
                    "varme", label, None, "svarar inte", "warn", ["unavailable"],
                    [f"{label} svarar inte via Husdata just nu — kontrollera "
                     "gatewayen."]))
        else:
            key, entity = _first_entity(
                hp_entities, ("outdoor_temp", "indoor_temp", "power_w",
                              "water_temp", "water_temp_top"))
            if entity:
                kind = "power_w" if key == "power_w" else "temp_c"
                out.append(assess("varme", label, entity, states.get(entity),
                                  kind, now, noun="värmepumpsgivare"))

    chargers = []
    for ev in cfg.get("evs") or []:
        ch = _d(_d(ev).get("charger"))
        if ch:
            chargers.append(ch)
    chargers += [c for c in (cfg.get("chargers") or []) if isinstance(c, dict) and c]
    for ch in chargers:
        label = "Easee" if "easee" in str(ch.get("driver") or "") else "Laddbox"
        if str(ch.get("driver") or "") == "ocpp":
            # OCPP-box har inga HA-entiteter: hälsan är anslutningen till
            # EnergyWizard. Offline ska varna med åtgärd och försvinna av
            # sig själv när boxen kopplar upp igen (auto-heal).
            station = next((st for st in (ocpp_stations or [])
                            if isinstance(st, dict)
                            and str(st.get("id")) == str(ch.get("id"))), None)
            if station and station.get("connected") and station.get("status"):
                out.append(_entry("laddbox", label, None, "ansluten", "ok", [],
                                  ["Laddboxen är ansluten via OCPP."]))
            elif station and station.get("connected"):
                # Ansluten men statuslös (Pavan EW-FY37S) är inte frisk:
                # EnergyWizard ber boxen om färsk status automatiskt, men
                # tills den svarar går det inte att veta om bilen är i.
                out.append(_entry(
                    "laddbox", label, None, "ansluten, status okänd", "warn",
                    ["unknown"],
                    ["Laddboxen är ansluten via OCPP men har inte rapporterat "
                     "någon status ännu. EnergyWizard ber den om färsk status "
                     "automatiskt; hjälper det inte, starta om laddboxen."]))
            else:
                out.append(_entry(
                    "laddbox", label, None, "offline", "warn", ["unavailable"],
                    ["Laddboxen är inte ansluten till EnergyWizard (offline). "
                     "Starta om laddboxen eller kontrollera dess OCPP-adress."]))
            continue
        key, entity = _first_entity(_d(ch.get("entities")),
                                    ("status", "current_a", "power_w", "power",
                                     "switch", "enable_switch"))
        if entity:
            kind = {"current_a": "current_a", "power_w": "power_w",
                    "power": "power_w"}.get(key, "status")
            out.append(assess("laddbox", label, entity, states.get(entity),
                              kind, now, noun="laddbox"))

    fuse_a = _d(cfg.get("fuse")).get("main_fuse_a")
    try:
        fuse_a = float(fuse_a) if fuse_a else None
    except (TypeError, ValueError):
        fuse_a = None
    chosen = bool(cfg.get("_fuse_in_file")) or fuse_chosen is not None
    if fuse_chosen is not None:
        try:
            fuse_a = float(fuse_chosen)
        except (TypeError, ValueError):
            pass
    shown = _fmt(fuse_a, "A") if fuse_a else "okänd"
    if chosen:
        out.append(_entry("sakring", "Huvudsäkring", None, shown, "ok", [],
                          [f"Huvudsäkringen är vald: {shown}."]))
    else:
        msgs = [f"Huvudsäkringen står på standardvärdet {shown} — ingen har valt "
                "den för ert hus. Välj storleken som sitter i elcentralen; fel "
                "storlek ger fel säkringsskydd. Det här blockerar skarp styrning."]
        floor = fuse_floor(fuse_peak_a)
        if floor:
            msgs.append(f"Högsta uppmätta fasström senaste 30 dygnen är {float(fuse_peak_a):.0f} A "
                        f"(minutsnitt), så säkringen är minst {floor} A. Står det {floor} A "
                        "på mätarskåpet eller i elcentralen?")
        out.append(_entry(
            "sakring", "Huvudsäkring", None, shown, "blocking",
            ["default_unconfirmed"], msgs))
    return out


def telemetry_tags(health) -> list:
    """Anonym räkning per entitetstyp: bara "entityhealth:<typ>:<felkod>" ur
    de fasta listorna. Entitets-id, namn och värden lämnar aldrig huset."""
    tags = []
    for entry in health or []:
        type_ = _d(entry).get("type")
        if type_ not in TYPES:
            continue
        for code in _d(entry).get("codes") or []:
            if code in ERROR_CODES:
                tag = f"entityhealth:{type_}:{code}"
                if tag not in tags:
                    tags.append(tag)
    return tags
