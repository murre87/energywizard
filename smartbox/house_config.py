"""Laddar house_config.yaml och bygger upp drivrutinsregistret (smartbox/drivers/).

Fas 1: registren pekar nu på riktiga drivrutiner (easee, thermia_husdata, solaredge,
gecko, generic_ev, nissan, tesla) - tunna omslag kring homeassistant.py/pump.py:s
befintliga funktioner, se respektive fil i smartbox/drivers/. Ett namn som inte finns i
registret faller fortfarande tillbaka till Null, så en ofärdig/felstavad drivrutin i
configen är overksam snarare än ett kraschande fel.

main.py/gpm.py använder ÄNNU INTE de här drivrutinerna för den faktiska styrningen -
det är ett separat, senare steg (Fas 2-3) som görs varsamt medan systemet kör live.
Den här filen bygger bara upp och verifierar att drivrutinerna kan instansieras korrekt
från en riktig config (se tests/test_config_loader.py).
"""
from __future__ import annotations

import math
import re

import yaml

import homeassistant
from drivers.battery import BatteryDriver, NullBatteryDriver
from drivers.battery_generic import GenericBatteryDriver
from drivers.battery_ferroamp import FerroampBatteryDriver
from drivers.battery_huawei import HuaweiBatteryDriver
from drivers.car import NullCarDriver
from drivers.car_generic import GenericEvCarDriver, NissanCarDriver, TeslaCarDriver
from drivers.charger import NullChargerDriver
from drivers.charger_easee import EaseeChargerDriver
from drivers.charger_generic import GenericChargerDriver
from drivers.heatpump import HeatPumpDriver, NullHeatPumpDriver
from drivers.heatpump_generic import GenericClimateHeatPumpDriver
from drivers.heatpump_heishamon import HeishaMonHeatPumpDriver
from drivers.heatpump_thermiq import ThermIQHeatPumpDriver
from drivers.heatpump_ha_entities import HaEntitiesHeatPumpDriver
from drivers.heatpump_myuplink import MyUplinkHeatPumpDriver
from drivers.heatpump_nibe_local import NibeLocalHeatPumpDriver, NibeHotWaterOnlyDriver
from drivers.heatpump_thermia import ThermiaHusdataHeatPumpDriver
from drivers.heatpump_rego6xx import Rego6xxHeatPumpDriver
from drivers.heatpump_ohmigo import OhmigoHeatPumpDriver
from drivers.solar import NullSolarDriver, SolarDriver
from drivers.solar_generic import GenericNumberSolarDriver
from drivers.solar_ferroamp import FerroampSolarDriver
from drivers.solar_huawei import HuaweiSolarServiceDriver
from drivers.solar_modbus_register import ModbusRegisterSolarDriver
from drivers.solar_solaredge import SolarEdgeSolarDriver
from drivers.spa import NullSpaDriver, SpaDriver
from drivers.spa_balboa import BalboaSpaDriver
from drivers.spa_gecko import GeckoSpaDriver
from drivers.spa_switch import SwitchSpaDriver
# Homey (#1046): enheterna finns i Homey i stället för HA. Anslutningen kommer
# BARA från miljön (HOMEY_URL/HOMEY_API_KEY), installationen anger device_id +
# control_unverified per sektion. Fas 1: aldrig provad mot en riktig Homey,
# skrivning blockerad utan control_unverified: true. Se drivers/homey.py.
from drivers.homey import (HomeyBatteryDriver, HomeyCarDriver, HomeyChargerDriver,
                           HomeyHeatPumpDriver, HomeySolarDriver, HomeySpaDriver)
# Manuell bil (utan HA-integration) bor i core, inte i vendored drivers/.
from manual_car import ManualCarDriver
# Generiskt spabad (climate/water_heater) bor i core, inte i vendored drivers/.
from spa_generic import GenericSpaDriver
# SG Ready (fyra lägen) bor i core, inte i vendored drivers/.
from sg_ready import SgReadyHeatPumpDriver
# OCPP-laddbox direkt mot EnergyWizards inbyggda server bor i core (ocpp_charger.py).
from ocpp_charger import OcppChargerDriver

CAR_DRIVER_REGISTRY = {"generic_ev": GenericEvCarDriver, "nissan": NissanCarDriver, "tesla": TeslaCarDriver,
                       "homey": HomeyCarDriver, "manual": ManualCarDriver}
CHARGER_DRIVER_REGISTRY = {"easee": EaseeChargerDriver, "generic": GenericChargerDriver,
                           "homey": HomeyChargerDriver, "ocpp": OcppChargerDriver}
HEAT_PUMP_DRIVER_REGISTRY = {
    "thermia_husdata": ThermiaHusdataHeatPumpDriver, "generic_climate": GenericClimateHeatPumpDriver,
    # Anslutning/autentisering (host/användare/lösenord/cert-pin) kommer från .env
    # (NIBE_LOCAL_*), samma "driftsspecifikt, inte i checkad-in YAML"-princip som
    # Easee ovan. Se drivers/heatpump_nibe_local.py - ALDRIG verifierad mot en
    # riktig pump, bara mot NIBE S-seriens dokumenterade lokala REST-API.
    "nibe_local": NibeLocalHeatPumpDriver,
    # Molnbaserad (myUplink, OAuth) - täcker NIBE/Bosch/Atlantic/Daikin med EN
    # drivrutin, se drivers/heatpump_myuplink.py. Autentisering (client_id/secret/
    # refresh_token) från .env (MYUPLINK_*), samma "driftsspecifikt" princip som
    # NIBE_LOCAL_* ovan. ALDRIG verifierad mot ett riktigt myUplink-konto.
    "myuplink": MyUplinkHeatPumpDriver,
    # Panasonic Aquarea via HeishaMon, lokalt över HTTP (host i house_config.yaml). ALDRIG verifierad mot en riktig
    # pump, bara mot HeishaMons källkod; se drivers/heatpump_heishamon.py.
    "heishamon": HeishaMonHeatPumpDriver,
    # Ohmigo / falsk utetemperatur via HA number-entitet (#600), med elpatron-skydd.
    "ohmigo": OhmigoHeatPumpDriver,
    # Thermia via ThermIQ-MQTT och ThermIQ:s HA-integration (prefix "thermiq_mqtt_<id>"). ALDRIG verifierad mot en
    # riktig pump, bara mot integrationens källkod; se drivers/heatpump_thermiq.py.
    "thermiq": ThermIQHeatPumpDriver,
    # Värmepump som redan finns i HA via en integration (t.ex. NIBE via HA:s myUplink), läst via entiteterna (#158).
    "ha_entities": HaEntitiesHeatPumpDriver,
    "rego6xx": Rego6xxHeatPumpDriver,
    "sg_ready": SgReadyHeatPumpDriver,
    "homey": HomeyHeatPumpDriver,
}
SOLAR_DRIVER_REGISTRY = {"solaredge": SolarEdgeSolarDriver, "generic_number": GenericNumberSolarDriver,
                         "huawei_solar": HuaweiSolarServiceDriver, "modbus_register": ModbusRegisterSolarDriver,
                         "ferroamp_modbus": FerroampSolarDriver, "homey": HomeySolarDriver}
SPA_DRIVER_REGISTRY = {"gecko": GeckoSpaDriver, "balboa": BalboaSpaDriver, "switch": SwitchSpaDriver, "shelly": SwitchSpaDriver,
                       "generic": GenericSpaDriver, "homey": HomeySpaDriver}
BATTERY_DRIVER_REGISTRY = {"generic": GenericBatteryDriver, "ferroamp_modbus": FerroampBatteryDriver,
                           "huawei": HuaweiBatteryDriver, "homey": HomeyBatteryDriver}


def _homey_device_id(section: dict):
    """Homeys enhets-id ur en configsektion: device_id, homey.device_id eller
    entities.device_id (samma plats som Huawei-solens device_id)."""
    section = section or {}
    homey = section.get("homey") if isinstance(section.get("homey"), dict) else {}
    entities = section.get("entities") if isinstance(section.get("entities"), dict) else {}
    return section.get("device_id") or homey.get("device_id") or entities.get("device_id")

# Easees två fysiska boxar har var sin läsfunktion i homeassistant.py (ingen generisk
# "läs valfri Easee-box"-funktion finns) - charger-configen pekar ut vilken via
# physical: lite|carport, och det faktiska Easee-ID:t kommer från .env (driftsspecifikt,
# samma mönster som värmepumpens modbus_host) snarare än att hårdkodas i en checkad-in YAML.


def merge_setup_config(existing: dict, generated: dict, *,
                       heat_pump_remove: bool = False) -> dict:
    """Update setup-owned fields without discarding manually configured values.

    heat_pump_remove är användarens uttryckliga "ta bort värmepumpen":
    då vinner borttagningen över den sparade pumpen, annars behålls en
    pump guiden inte valt (t.ex. Modbus-pump som inte syns i HA)."""
    from copy import deepcopy

    def merge(old, new):
        if isinstance(old, dict) and isinstance(new, dict):
            out = deepcopy(old)
            for key, value in new.items():
                out[key] = merge(old.get(key), value)
            return out
        return deepcopy(new)

    out = merge(existing, generated)
    if "house_id" in existing:
        out["house_id"] = existing["house_id"]
    if "fuse" in existing:
        out["fuse"] = deepcopy(existing["fuse"])
    for name in ("heat_pump", "battery"):
        old, new = existing.get(name), generated.get(name)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        if new.get("driver") and old.get("driver") != new["driver"]:
            out[name] = deepcopy(new)  # Never reuse another driver's connection or commands.
            continue
        defaults = ("capacity_kwh", "reserve_soc", "priority_soc", "max_power_w", "bank_kwh", "control") \
            if name == "battery" else ("connection", "host", "base_shift", "indoor_from_z1")
        for key in defaults:
            if key in old:
                out[name][key] = deepcopy(old[key])
    # #1049: en Ferroamp som redan står i filen (ferroamp_modbus, satt upp
    # för hand i YAML) får aldrig ersättas av guidens generiska/avstängda
    # generering när skanningen inte hittar den - det skulle tappa
    # anslutning, transport och driftsättningsverifieringen. Samma princip
    # som pumpen ovan: det guiden inte valt behålls. Gäller batteri OCH sol
    # (samma EnergyHub). En generering som själv säger ferroamp_modbus får
    # uppdatera övriga fält, men befintliga modbus/mqtt/transport/
    # verified-värden vinner över genereringens tomma/standardvärden.
    for name in ("battery", "solar"):
        old, new = existing.get(name), generated.get(name)
        if not isinstance(old, dict) or old.get("driver") != "ferroamp_modbus":
            continue
        if not isinstance(new, dict) \
                or new.get("enabled") is False \
                or new.get("driver") in (None, "", "generic", "generic_number"):
            out[name] = deepcopy(old)
            continue
        if new.get("driver") == "ferroamp_modbus" and isinstance(out.get(name), dict):
            for key, value in old.items():
                if (key in ("modbus", "mqtt", "command_transport",
                            "transport", "control_enabled")
                        or key.endswith(("_verified", "_confirmed"))) \
                        and value:
                    out[name][key] = deepcopy(value)
    old_list = [car for car in existing.get("evs", []) if isinstance(car, dict)]
    gen_cars = [car for car in generated.get("evs", []) if isinstance(car, dict)]
    # #983: skanningen/Spara får aldrig skriva över en befintlig bilkonfig med
    # generiska värden (odlan: kia_optima 11,26 kWh blev generic_ev 60 kWh med
    # död SOC-sensor). Matchning på id, eller 1-mot-1 när skanningen hittat
    # samma bil under generiskt id. Den konfigurerade bilens värden vinner;
    # skanningen får bara fylla i det som saknas. Befintliga bilar som inte
    # finns i skanningen behålls alltid (även tomt skanningsresultat).
    unmatched_old = list(old_list)
    merged_cars = []
    claimed = set()
    exact_ids = {car.get("id") for car in gen_cars} & {car.get("id") for car in old_list}
    for car in gen_cars:
        old = next((o for o in unmatched_old if o.get("id") == car.get("id")), None)
        generic = car.get("driver") in (None, "generic_ev")
        if old is None and len(old_list) == 1 and unmatched_old \
                and old_list[0].get("id") not in exact_ids \
                and (len(gen_cars) == 1 or generic):
            # #983: skanningen hittar samma bil men med generiskt id (generic_ev)
            # och 60 kWh. Den får aldrig skriva över den konfigurerade bilen
            # (kia_optima 11,26 kWh, carport_kontakt, ingen SOC på odlan).
            # Gäller även när skanningen föreslår flera bilar: den första
            # generiska är den befintliga bilen, inte en ny.
            old = unmatched_old[0]
        if old is None and len(gen_cars) == 1:
            # Pavan/Zeekr: en enda manuell bil + en enda ikryssad skanningsbil
            # med laddnivåsensor är samma bil, även bredvid andra bilar.
            # Sensorn får inte redan tillhöra en annan konfigurerad bil.
            gen_soc = (car.get("entities") or {}).get("soc")
            manuals = [o for o in unmatched_old if o.get("driver") == "manual"]
            claimed_soc = {(o.get("entities") or {}).get("soc") for o in old_list}
            if gen_soc and len(manuals) == 1 and gen_soc not in claimed_soc:
                old = manuals[0]
        if old is None:
            if car.get("id") in claimed:
                continue   # samma befintliga bil föreslagen två gånger: en rad räcker
            if len(old_list) == 1 and not unmatched_old and car.get("battery_kwh") == 60 \
                    and generic and not car.get("name"):
                continue   # generisk dubblett av den enda befintliga bilen
            merged_cars.append(deepcopy(car))   # ny bil ur skanningen (förslag användaren kryssat i)
            continue
        unmatched_old.remove(old)
        claimed.add(old.get("id"))
        merged = merge(old, car)
        merged["id"] = old.get("id")
        # Pavan/Zeekr: en manuell bil saknar sensor per definition. Hittar
        # skanningen samma bil i Home Assistant med laddnivåsensor och
        # användaren kryssar i den ska bilen uppgraderas till sensorn -
        # annars raderade skyddet nedan sensorn och systemtestet sa för
        # alltid "ingen sensor vald". Id/namn/storlek/laddbox behålls,
        # den handskrivna laddnivån tas bort.
        gen_entities = car.get("entities") if isinstance(car.get("entities"), dict) else {}
        upgrade_manual = old.get("driver") == "manual" and bool(gen_entities.get("soc"))
        # Befintlig bil vinner alltid över skanningens gissningar - även vid
        # samma id, där merge() annars lät 60 kWh, fel SOC-entitet och fel
        # plugged_in skriva över kia_optima.
        for key in ("battery_kwh", "name", "max_charge_kw", "entities", "charger", "manual_soc"):
            if upgrade_manual and key in ("entities", "manual_soc"):
                continue
            if old.get(key) is not None:
                merged[key] = deepcopy(old[key])
        if upgrade_manual:
            merged["entities"] = {**(old.get("entities") or {}),
                                  **deepcopy(gen_entities)}
            merged.pop("manual_soc", None)
            merged["driver"] = car.get("driver") or "generic_ev"
        # Drivrutin: generisk får aldrig ersätta en känd, men generisk -> känd är en förbättring.
        elif old.get("driver") and not (old["driver"] == "generic_ev" and car.get("driver") not in (None, "generic_ev")):
            merged["driver"] = old["driver"]
        merged_cars.append(merged)
    merged_cars.extend(deepcopy(car) for car in unmatched_old)
    out["evs"] = merged_cars
    # Laddare utan bil (toppnivåns chargers[]): skanningen kan hitta en laddare
    # innan bilen finns (manuell bil kopplas efteråt under Dina bilar). En
    # ikryssad laddare utan bil sparas här i stället för att tappas, och en
    # befintlig laddare försvinner aldrig för att skanningen inte såg den.
    # En laddare som redan ligger under en bil skrivs inte dubbelt.
    owned = {charger_physical_id(car["charger"]) for car in merged_cars
             if isinstance(car.get("charger"), dict) and car["charger"]}
    merged_chargers = []
    seen_chargers = set()
    old_chargers = {charger_physical_id(ch): ch for ch in (existing.get("chargers") or [])
                    if isinstance(ch, dict) and ch}
    for ch in list(generated.get("chargers") or []) + list(existing.get("chargers") or []):
        if not isinstance(ch, dict) or not ch:
            continue
        pid = charger_physical_id(ch)
        if pid in owned or pid in seen_chargers:
            continue
        seen_chargers.add(pid)
        # Färsk skanning vinner, men handskrivna fält skanningen inte sätter
        # (phases, car, vehicle_entity) behålls från den befintliga raden.
        merged_chargers.append(merge(old_chargers.get(pid), deepcopy(ch)))
    if merged_chargers or "chargers" in existing or "chargers" in generated:
        out["chargers"] = merged_chargers
    if heat_pump_remove:
        out["heat_pump"] = {"enabled": False}
    return out


def running_config_for_download(existing, generated, *, heat_pump_selected: bool,
                                heat_pump_remove: bool = False) -> dict:
    """Guidens nedladdning ska visa filen motorn läser, inte bara det som är ikryssat.

    fuse behålls av merge_setup_config. En pump som redan står i filen behålls
    när guiden inte valt en pump (annars skrivs den som enabled: false) -
    utom när användaren uttryckligen valt att ta bort den."""
    if not isinstance(generated, dict):
        return {}
    if not isinstance(existing, dict):
        return generated
    from copy import deepcopy
    merged = merge_setup_config(existing, generated,
                                heat_pump_remove=heat_pump_remove)
    hp = existing.get("heat_pump")
    if (not heat_pump_selected and not heat_pump_remove and isinstance(hp, dict)
            and (hp.get("enabled") or hp.get("driver"))):
        merged["heat_pump"] = deepcopy(hp)
    return merged


def load_house_config(path: str) -> dict:
    """Läser en house_config.yaml. En helt tom/minimal fil (bara house_id) är giltig."""
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    cfg.setdefault("evs", [])
    cfg.setdefault("heat_pump", {"enabled": False})
    cfg.setdefault("solar", {"enabled": False})
    cfg.setdefault("spa", {"enabled": False})
    cfg.setdefault("battery", {"enabled": False})
    cfg["_fuse_in_file"] = bool((cfg.get("fuse") or {}).get("main_fuse_a"))   # angav installationen säkringen själv?
    cfg.setdefault("fuse", {"main_fuse_a": 25})
    return cfg


def build_car_drivers(cfg: dict) -> list:
    """En CarDriver per konfigurerad bil, i samma ordning som evs-listan. Tom lista
    på ett hus utan elbil (t.ex. husdata.example.yaml i grundläge)."""
    out = []
    for ev in cfg.get("evs", []):
        driver_cls = CAR_DRIVER_REGISTRY.get(ev.get("driver"), NullCarDriver)
        if driver_cls is HomeyCarDriver:
            out.append(HomeyCarDriver(id=ev.get("id", ""), battery_kwh=ev.get("battery_kwh", 0.0),
                                      device_id=_homey_device_id(ev),
                                      control_unverified=bool(ev.get("control_unverified"))))
            continue
        if driver_cls is ManualCarDriver:
            out.append(ManualCarDriver(id=ev.get("id", ""), battery_kwh=ev.get("battery_kwh", 0.0),
                                       manual_soc=ev.get("manual_soc"),
                                       entities=(ev.get("entities") or {}),
                                       manual_soc_at=ev.get("manual_soc_at")))
            continue
        driver = driver_cls(id=ev.get("id", ""), battery_kwh=ev.get("battery_kwh", 0.0), entities=(ev.get("entities") or {}))
        # Planner-lärdom 1: målladdning/target eller alltid-100 som
        # laddnivå läses som okänd tills ägaren bekräftat entiteten
        # (planner_sanity.wrap_car_driver, drivrutinen rörs inte).
        import planner_sanity
        out.append(planner_sanity.wrap_car_driver(
            driver, (ev.get("entities") or {}).get("soc")))
    return out


def car_display_name(ev_or_name, car_id=None) -> str:
    """Bilens visningsnamn överallt (nattloop 2026-12-17: "Kia_optima" i
    plan-headline). evs[].name vinner; utan namn görs id:t läsbart
    ("kia_optima" -> "Kia Optima"), aldrig rått id med understreck."""
    if isinstance(ev_or_name, dict):
        name, car_id = ev_or_name.get("name"), car_id or ev_or_name.get("id")
    else:
        name = ev_or_name
    if isinstance(name, str) and name.strip():
        return name.strip()
    pretty = str(car_id or "Bil").replace("_", " ").replace("-", " ").strip()
    return pretty[:1].upper() + pretty[1:] if pretty else "Bil"


def car_names(cfg: dict) -> dict:
    """{bil_id: visningsnamn} ur installationen, för plan/timeline/logg."""
    return {ev["id"]: car_display_name(ev) for ev in (cfg or {}).get("evs", []) or []
            if isinstance(ev, dict) and ev.get("id")}


def car_specs(cfg: dict) -> dict:
    """{bil_id: {"name", "max_a", "phases"}} för gpm.py. phases ur evs[].charger.phases: 1 = alltid 1-fas
    (t.ex. Nissan Leaf), 3 = alltid 3-fas, auto = laddboxen får växla. max_a ur evs[].charger.max_a (standard 16)."""
    out = {}
    for ev in (cfg or {}).get("evs", []) or []:
        cid = ev.get("id")
        if not cid:
            continue
        ch = ev.get("charger") or {}
        ph = str(ch.get("phases", "auto")).strip().lower()
        try:
            max_a = int(ch.get("max_a") or 16)
        except (TypeError, ValueError):
            max_a = 16
        try:   # evs[].max_charge_kw: effekten bilen drar vid max_a (se ev_power.py); saknas den räknas 230 V x faser som förut
            max_kw = float(ev.get("max_charge_kw") or ch.get("max_charge_kw") or 0) or None
        except (TypeError, ValueError):
            max_kw = None
        # Laddning över huvudsäkringen (fuse_guard.over_fuse_gate, FTW #2545):
        # max_a måste vara explicit angiven här, och laddarens egen fallback
        # verifierad av ägaren. Default/inlärt max_a räcker aldrig.
        try:
            fallback_a = float(ch.get("fallback_a")) if ch.get("fallback_a") is not None else None
        except (TypeError, ValueError):
            fallback_a = None
        out[cid] = {"name": car_display_name(ev), "max_a": max_a, "phases": ph if ph in ("1", "3", "auto") else "auto",
                    "battery_kwh": ev.get("battery_kwh"), "max_charge_kw": max_kw if max_kw and max_kw > 0 else None,
                    "max_a_explicit": "max_a" in ch, "fallback_a": fallback_a,
                    "fallback_verified": ch.get("fallback_verified") is True}
    return out


def _easee_driver(charger_cfg: dict):
    """Easee ur installationen: id (laddboxens serienummer) + entities + enable_switch. Inga inbyggda laddboxar."""
    if not charger_cfg.get("entities"):
        print(f"⚠️ Easee {charger_cfg.get('id') or '?'}: inga entiteter i installationen - kör Skanna mitt Home Assistant.")
    return EaseeChargerDriver(id=str(charger_cfg.get("id", "")), entities=charger_cfg.get("entities") or {},
                              enable_switch=charger_cfg.get("enable_switch"))


_ENTITY_ID = re.compile(r"^[a-z_]+\.[A-Za-z0-9_\-]+$")


def charger_physical_id(charger_cfg: dict):
    """Nyckeln i laddarpoolen. Easee är alltid en sträng (serienumret); övriga behåller id:t som det står."""
    if CHARGER_DRIVER_REGISTRY.get(charger_cfg.get("driver")) is EaseeChargerDriver:
        return str(charger_cfg.get("id", ""))
    return charger_cfg.get("id", "")


def vehicle_entity_of(charger_cfg: dict) -> str | None:
    """Entitet vars tillstånd är bilens id eller namn. Ogiltig eller tom text räknas inte."""
    raw = charger_cfg.get("vehicle_entity") if isinstance(charger_cfg, dict) else None
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    return raw if _ENTITY_ID.match(raw) else None


def _shadow_guard_charger(drv):
    """#981: automatisk laddboxstyrning spärras i skuggläge och loggen säger
    ärligt att inget skickades. Spärren sitter i core runt drivrutinen
    (smartbox/drivers/ är vendored; Easee-drivrutinens egen skugglogg från
    PR #976 skrevs över av en drivers-synk och loggen ljög igen på odlan).
    Manuella kommandon och systemtestet går via shadow.bypass() och passerar;
    då är shadow.active() False här. Returnerar False = inget skickades."""
    for name in ("set_limit_a", "set_phases", "turn_on", "turn_off", "clear_limit"):
        orig = getattr(drv, name, None)
        if not callable(orig):
            continue

        def guarded(*args, _orig=orig, _name=name, **kwargs):
            import shadow
            if shadow.active():
                detail = ", ".join(str(a) for a in args)
                shadow.record(f"laddbox {_name}", f"{getattr(drv, 'id', '?')} {detail}".strip())
                print(f"🕶️ Laddbox ({getattr(drv, 'id', '?')}): skuggläge, "
                      f"'{_name}{detail and ' ' + detail}' skickades INTE")
                return False
            return _orig(*args, **kwargs)

        setattr(drv, name, guarded)
    return drv


def _mode_select_charger(drv, entities: dict):
    """Start/stopp via lägesväljare (select) i stället för switch.

    GARO via garo_wallbox har ingen start/stopp-switch: läget växlas med en
    select (On/Off/Schedule). Den generiska drivrutinen (vendored) kan bara
    switch/knappar, så omslaget sitter här i core: turn_on/turn_off sätter
    select-alternativet (entities.mode_on/mode_off, lästa ur entitetens egna
    options i discovery) och kör sedan drivrutens egen på/av (switch/knapp
    om sådana också finns). set_limit_a(0) i drivrutinen anropar
    self.turn_off(), så även den vägen stoppar laddningen.
    """
    select_e = (entities or {}).get("mode_select")
    if not select_e:
        return drv
    mode_on = str(entities.get("mode_on") or "On")
    mode_off = str(entities.get("mode_off") or "Off")
    orig_on, orig_off = drv.turn_on, drv.turn_off

    def turn_on():
        homeassistant.set_select(select_e, mode_on)
        orig_on()

    def turn_off():
        homeassistant.set_select(select_e, mode_off)
        orig_off()

    drv.turn_on, drv.turn_off = turn_on, turn_off
    return drv


def _build_charger_driver(charger_cfg: dict):
    driver_cls = CHARGER_DRIVER_REGISTRY.get(charger_cfg.get("driver"), NullChargerDriver)
    if driver_cls is HomeyChargerDriver:
        drv = HomeyChargerDriver(id=charger_cfg.get("id", ""), device_id=_homey_device_id(charger_cfg),
                                 phases=charger_cfg.get("phases", 3),
                                 control_unverified=bool(charger_cfg.get("control_unverified")))
        return _shadow_guard_charger(drv)
    if driver_cls is EaseeChargerDriver:
        return _shadow_guard_charger(_easee_driver(charger_cfg))
    if driver_cls is OcppChargerDriver:
        # Laddboxen kopplar upp sig mot den inbyggda OCPP-servern (ocpp_server.py);
        # id:t är laddboxens OCPP-identitet. Skuggspärr som alla andra boxar.
        drv = OcppChargerDriver(id=charger_cfg.get("id", ""), phases=charger_cfg.get("phases"),
                                phase_switch=charger_cfg.get("phase_switch"))
        return _shadow_guard_charger(drv)
    if driver_cls is GenericChargerDriver:
        drv = GenericChargerDriver(id=charger_cfg.get("id", ""), entities=(charger_cfg.get("entities") or {}),
                                   current_limit_service=charger_cfg.get("current_limit_service"))
        drv = _mode_select_charger(drv, charger_cfg.get("entities") or {})
        # #876: switch-only = ingen number-entitet och ingen giltig tjänst för strömgränsen;
        # motorn kan då bara slå på/av och laddaren drar full ström direkt. Attributen sätts
        # här, inte i drivrutinen: smartbox/drivers/ är vendored från energywizard-drivers
        # (release-manifest.json) och ändras där, inte här. own_load_balancing: true +
        # grid_limit_a, eller {grid_limit_a: 24} - laddarens egen lastbalansering med
        # strömtång. Utan giltig nätgräns under huvudsäkringen gäller den inte
        # (fuse_guard.switch_only_decision avgör vid start).
        _svc = charger_cfg.get("current_limit_service")
        _svc_name = str((_svc or {}).get("service") or "").strip() if isinstance(_svc, dict) else ""
        _svc_ok = _svc_name.count(".") == 1 and all(_svc_name.split("."))
        drv.switch_only = not (charger_cfg.get("entities") or {}).get("current_limit") and not _svc_ok
        _olb = charger_cfg.get("own_load_balancing")
        _grid = charger_cfg.get("grid_limit_a")
        if isinstance(_olb, dict):
            _grid = _olb.get("grid_limit_a", _grid)
            _olb = True
        drv.own_load_balancing = bool(_olb)
        try:
            drv.grid_limit_a = float(_grid) if _grid is not None else None
        except (TypeError, ValueError):
            drv.grid_limit_a = None
        return _shadow_guard_charger(drv)
    return driver_cls(id=charger_cfg.get("id", ""))


def _nested_and_top_chargers(cfg: dict):
    """(charger_cfg, bil_id eller None). Boxar under en bil kommer först. En box i
    toppnivåns chargers med samma id hoppas över, så en gammal installation inte
    får två drivrutiner för samma laddare."""
    seen = set()
    for ev in cfg.get("evs") or []:
        ch = ev.get("charger")
        if not isinstance(ch, dict):
            continue
        seen.add(charger_physical_id(ch))
        yield ch, ev.get("id", "")
    for ch in cfg.get("chargers") or []:
        if not isinstance(ch, dict):
            continue
        pid = charger_physical_id(ch)
        if pid in seen:
            continue
        seen.add(pid)
        yield ch, None


def build_charger_drivers(cfg: dict) -> dict:
    """{car_id: ChargerDriver}, en per bil som har en charger-sektion i sin config."""
    out = {}
    for ev in cfg.get("evs", []):
        charger_cfg = ev.get("charger")
        car_id = ev.get("id", "")
        if not isinstance(charger_cfg, dict) or not charger_cfg:
            out[car_id] = NullChargerDriver(id="")
            continue
        out[car_id] = _build_charger_driver(charger_cfg)
    return out


def build_physical_charger_drivers(cfg: dict) -> dict:
    """{fysiskt_laddar_id: ChargerDriver}. Poolen handskakningen väljer ur.
    Boxar under en bil och boxar i toppnivåns chargers (en egen lista, utan bil)."""
    out = {}
    for ch, _owner in _nested_and_top_chargers(cfg):
        drv = _build_charger_driver(ch)
        pid = drv.id if isinstance(drv, EaseeChargerDriver) else charger_physical_id(ch)
        out[pid] = drv
    return out


def build_default_car_per_charger(cfg: dict) -> dict:
    """{fysiskt_laddar_id: bil_id}. Bilens egen box, eller chargers[].car när den
    är satt med flit. En box med vehicle_entity har ingen hemmabil: entitetens
    tillstånd avgör, och en tom entitet betyder inte den bil boxen råkade ligga under."""
    out = {}
    for ch, owner in _nested_and_top_chargers(cfg):
        if vehicle_entity_of(ch):
            continue
        pid = charger_physical_id(ch)
        if owner:
            out[pid] = owner
            continue
        car = ch.get("car")
        if isinstance(car, str) and car.strip():
            out[pid] = car.strip()
    return out


def charger_vehicle_entities(cfg: dict) -> dict:
    """{fysiskt_laddar_id: entity_id} för boxar där en entitet namnger bilen."""
    out = {}
    for ch, _owner in _nested_and_top_chargers(cfg):
        ent = vehicle_entity_of(ch)
        if ent:
            out[charger_physical_id(ch)] = ent
    return out


def has_heat_pump(cfg: dict) -> bool:
    """Finns en värmepump i installationen? Samma villkor som build_heat_pump_driver: påslagen och en känd drivrutin
    (annars blir det NullHeatPumpDriver). Utan att bygga drivrutinen, så att webben kan fråga utan att ansluta till pumpen."""
    hp = (cfg or {}).get("heat_pump") or {}
    return bool(hp.get("enabled")) and HEAT_PUMP_DRIVER_REGISTRY.get(hp.get("driver"), NullHeatPumpDriver) is not NullHeatPumpDriver


class _ShadowGatedGenericClimate(GenericClimateHeatPumpDriver):
    """generic_climate för en overifierad preset (CTC/Daikin/Mitsubishi via HA):
    samma grind som ha_entities-drivrutinen har inbyggd - börvärdet journalförs
    i skuggläge och skickas först efter ägarens uttryckliga bekräftelse
    (pump_shadow). Läsning går som vanligt."""

    def __init__(self, hp: dict):
        super().__init__(entity_id=(hp.get("entities") or {}).get("climate"),
                         entities=(hp.get("entities") or {}))
        self._hp = dict(hp)

    def set_room_temp(self, target_c: float) -> bool:
        import pump_shadow
        import shadow
        if shadow.active() or not pump_shadow.allowed({**self._hp, "enabled": True}):
            shadow.record("Värmepump (HA, overifierad preset)",
                          f"{self._entity}={target_c}")
            return True
        return super().set_room_temp(target_c)


class _ShadowGatedHeishaMon(HeishaMonHeatPumpDriver):
    """HeishaMon/Aquarea (#491): overifierad på riktig pump (0 verifierade hus),
    så samma skugggrind som HA-preseten - kommandon journalförs och skickas
    först efter ägarens uttryckliga bekräftelse (pump_shadow). Läsning går
    som vanligt. control: false i configen = helt läsande, aldrig skrivning."""

    def __init__(self, hp: dict):
        super().__init__(host=hp.get("host"), base_shift=hp.get("base_shift", 0),
                         indoor_from_z1=hp.get("indoor_from_z1", False))
        self._hp = dict(hp)
        self._read_only = hp.get("control") is False or str(hp.get("control")).lower() == "false"

    def _gated(self, what: str) -> bool:
        """True = kommandot ska INTE skickas (läsande eller skuggläge)."""
        if self._read_only:
            return True
        import pump_shadow
        import shadow
        if shadow.active() or not pump_shadow.allowed({**self._hp, "enabled": True}):
            shadow.record("Värmepump (HeishaMon, overifierad)", what)
            return True
        return False

    def set_room_temp(self, target_c: float) -> bool:
        return True if self._gated(f"rumstemperatur={target_c}") else super().set_room_temp(target_c)

    def set_water_stop_temp(self, target_c: float) -> bool:
        return True if self._gated(f"varmvatten stopp={target_c}") else super().set_water_stop_temp(target_c)

    def set_water_start_temp(self, target_c: float) -> bool:
        return True if self._gated(f"varmvatten start={target_c}") else super().set_water_start_temp(target_c)

    def set_heating_start_temp(self, target_c: float) -> bool:
        return True if self._gated(f"värme start={target_c}") else super().set_heating_start_temp(target_c)

    def set_operating_mode(self, mode) -> bool:
        return True if self._gated(f"läge={mode}") else super().set_operating_mode(mode)

    def _write_curve_offset(self, offset: float) -> bool:
        return True if self._gated(f"kurvförskjutning={offset}") else super()._write_curve_offset(offset)

    def _write_paused(self, paused: bool) -> bool:
        if not paused and getattr(self, "_wrote_pause", False):
            # Släppa en paus vi själva skrivit skarpt går alltid igenom, även
            # om ägaren gått tillbaka till skuggläge - annars fastnar pumpen på -5.
            ok = super()._write_paused(False)
            if ok:
                self._wrote_pause = False
            return ok
        if self._gated(f"paus={paused}"):
            return True
        ok = super()._write_paused(paused)
        if ok and paused:
            self._wrote_pause = True
        return ok


class _SmartControlWarnHaEntities(HaEntitiesHeatPumpDriver):
    """Qvantum SmartControl/adaptiv kurva (#1048): exklusivitet. Står pumpens
    eget schema på kan det upphäva EnergyWizards börvärde - varna en gång vid
    skrivning, byt aldrig läget åt användaren. Omslag här eftersom
    smartbox/drivers/ är vendored från energywizard-drivers."""

    def set_room_temp(self, target_c: float) -> bool:
        ent = self._e.get("smart_control")
        if ent:
            raw = str(homeassistant._get_raw_state(ent) or "").strip().lower()
            if raw in ("on", "true", "1", "smartcontrol", "adaptive", "adaptiv"):
                self._warn_once("smart_control",
                                "⚠️ Värmepumpen (Home Assistant-entiteter): pumpens SmartControl/"
                                "adaptiva kurva står på och kan styra emot EnergyWizard. "
                                "Stäng av den i pumpens app för att EnergyWizard ska styra ensam - "
                                "EnergyWizard byter aldrig läget själv.")
        return super().set_room_temp(target_c)


def build_heat_pump_driver(cfg: dict) -> HeatPumpDriver:
    hp = (cfg.get("heat_pump") or {})
    if not hp.get("enabled"):
        return NullHeatPumpDriver()
    driver_cls = HEAT_PUMP_DRIVER_REGISTRY.get(hp.get("driver"), NullHeatPumpDriver)
    if driver_cls is GenericClimateHeatPumpDriver:
        import pump_shadow
        if pump_shadow.applies(hp):
            return _ShadowGatedGenericClimate(hp)
        return GenericClimateHeatPumpDriver(entity_id=(hp.get("entities") or {}).get("climate"), entities=(hp.get("entities") or {}))
    if driver_cls is MyUplinkHeatPumpDriver:
        return MyUplinkHeatPumpDriver(entities=(hp.get("entities") or {}))
    if driver_cls is NibeLocalHeatPumpDriver:
        return NibeLocalHeatPumpDriver(connection=hp.get("connection"), points=hp.get("points"),
                                       control_enabled=hp.get("control_enabled", False),
                                       mode_values=hp.get("mode_values"), offset=hp)
    if driver_cls is HeishaMonHeatPumpDriver:
        return _ShadowGatedHeishaMon(hp)
    if driver_cls is ThermiaHusdataHeatPumpDriver:
        import pump
        pump.configure(homeassistant.clean_env_value(
            (hp.get("connection") or {}).get("modbus_host")) or None)
        return ThermiaHusdataHeatPumpDriver()
    if driver_cls is HaEntitiesHeatPumpDriver:
        return _SmartControlWarnHaEntities(entities=(hp.get("entities") or {}), cfg=hp)
    if driver_cls is SgReadyHeatPumpDriver:
        return SgReadyHeatPumpDriver(entities=(hp.get("entities") or {}),
                                     modes=hp.get("modes"), cfg=hp)
    if driver_cls is ThermIQHeatPumpDriver:
        return ThermIQHeatPumpDriver(prefix=hp.get("prefix"))
    if driver_cls is Rego6xxHeatPumpDriver:
        return Rego6xxHeatPumpDriver(entities=(hp.get("entities") or {}), cfg=hp)
    if driver_cls is HomeyHeatPumpDriver:
        return HomeyHeatPumpDriver(device_id=_homey_device_id(hp),
                                   control_unverified=bool(hp.get("control_unverified")))
    if driver_cls is OhmigoHeatPumpDriver:
        return OhmigoHeatPumpDriver(
            entities=(hp.get("entities") or {}),
            neutral_room_temp=float(hp.get("neutral_room_temp", 21.0)),
            gain=float(hp.get("gain", 2.5)),
            max_boost_c=float(hp.get("max_boost_c", 5.0)),
            max_brake_c=float(hp.get("max_brake_c", 12.0)),
            min_fake_temp=float(hp.get("min_fake_temp", -15.0)),
            max_fake_temp=float(hp.get("max_fake_temp", 25.0)),
        )
    return driver_cls()


def build_hot_water_driver(cfg: dict, primary=None) -> HeatPumpDriver:
    """An optional isolated local boost driver leaves the room driver unchanged."""
    hp = cfg.get('heat_pump') or {}
    hw = hp.get('hot_water_control') or {}
    if 'driver' not in hw:
        return primary if primary is not None else build_heat_pump_driver(cfg)
    if not (hp.get('enabled') is True and hw.get('enabled') is True and hw.get('driver') == 'nibe_local'):
        return NullHeatPumpDriver()
    live = (hw.get('live_control_confirmed') is True and hw.get('exclusive_owner_confirmed') is True
            and hw.get('temperature_role_verified') is True)
    return NibeHotWaterOnlyDriver(connection=hw.get('connection'), points=hw.get('points'),
                                 control_enabled=live, live_in_shadow=live)


PUMP_HOT_WATER_DRIVERS = ("thermia_husdata", "nibe_local", "nibe_myuplink", "heishamon", "daikin")


def hot_water_mode(cfg: dict) -> str:
    """boost | pump | off — EN sanningskälla för verifieringskort och
    status-API, så de aldrig säger olika (genomlysning 2026-12-16).
    boost = Nibe-boost (hot_water_runtime.selected), pump = varmvatten
    styrs via värmepumpens börvärden, off = ingen styrning."""
    hp = (cfg or {}).get("heat_pump") or {}
    if hp.get("enabled") is not True:
        return "off"
    hw = hp.get("hot_water_control") or {}
    if hw.get("enabled") is True and hw.get("driver", hp.get("driver")) == "nibe_local":
        return "boost"
    ents = hp.get("entities") or {}
    if str(hp.get("driver") or "") in PUMP_HOT_WATER_DRIVERS or hw.get("enabled") \
            or any(ents.get(k) for k in ("water_temp", "water_temp_top", "water_temp_mid",
                                         "water_temp_start", "water_start")):
        return "pump"
    return "off"


def power_meter_entities(cfg: dict) -> dict:
    """Elmätarens entiteter ur power_meter: (se homeassistant.configure_power_meter för formerna).
    Tom dict = ingen elmätare konfigurerad."""
    pm = (cfg or {}).get("power_meter") or {}
    ents = dict(pm.get("entities") or {})
    for k in ("power_w_invert", "frame_timestamp", "frame_coherent", "max_age_s"):
        if k in pm and k not in ents:
            ents[k] = pm[k]
    return ents


def _cycle_cost_default() -> float:
    try:
        import nordpool
        return 0.30 * nordpool.price_scale()
    except Exception:
        return 0.30


def battery_settings(cfg: dict) -> dict:
    """Hur EnergyWizard förhåller sig till batteriet (battery: i house_config.yaml):
      control: samarbete (standard - läs bara, ett annat system styr), styr, eller av
      reserve_soc / priority_soc / max_soc: procent (se battery_control.py)."""
    bat = (cfg or {}).get("battery") or {}
    control = str(bat.get("control", "samarbete")).strip().lower()
    import battery_balance
    if control not in ("styr", "samarbete", "av"):
        control = "samarbete"
    def f(k, d, positive=False):
        """Tomt, ogiltigt eller (för storheter som måste vara > 0) 0 = standardvärdet. FTW 0.158.3 (2026-11-05):
        ett tömt fält sparades som 0 och blev batteriets laddtak, så batteriet slutade ladda helt."""
        v = bat.get(k)
        try:
            v = float(v) if v is not None and str(v).strip() != "" else None
        except (TypeError, ValueError):
            v = None
        return d if v is None or v != v or (positive and v <= 0) else v
    directional = {}
    keys = ("charge_efficiency", "discharge_efficiency")
    if any(bat.get(k) not in (None, "") for k in keys):
        from battery_efficiency import resolve
        try:
            if any(isinstance(bat.get(k), bool) for k in keys):
                raise ValueError()
            directional = {k: float(bat[k]) for k in keys}
            resolve(0.9, **directional)
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError("Configure both battery directional efficiencies in (0, 1]") from None
    # #984: bara enabled:true utan drivrutin/kapacitet/entiteter är ett tomt
    # skal (Growatts tomma batterifält) — inget batteri, inga inställningar.
    # Planeringsstil: tomt/ogiltigt = inget aktivt val, då gäller
    # battery_plan.DEFAULT_STYLE (careful). Uttryckligt yaml-värde behålls.
    _style = str(bat.get("plan_style") or "").strip().lower()
    plan_style = _style if _style in ("very_careful", "careful", "balanced", "bold", "very_bold") else ""
    has_battery = bool(bat.get("enabled")) and bool(
        bat.get("driver") or bat.get("capacity_kwh") or bat.get("entities") or bat.get("host") or bat.get("control"))
    return {**directional, "control": control if has_battery else "av", "reserve_soc": f("reserve_soc", 20.0),
            "priority_soc": f("priority_soc", 50.0), "max_soc": f("max_soc", 100.0, True),
            "normal_max_soc": bat.get("normal_max_soc"),
            # Växelriktarens egen minsta laddnivå (%) när drivrutinen inte kan läsa den,
            # t.ex. Ferroamp som själv stoppar urladdningen vid 15 % (#927). Tomt = okänd,
            # då gäller bara reservnivån som förut. En drivrutin som rapporterar
            # min_soc_pct vinner över detta värde.
            "device_min_soc": f("device_min_soc", None),
            "discharge_buffer_soc": bat.get("discharge_buffer_soc", 0.0),
            "max_power_w": f("max_power_w", 5000.0, True),
            # Växelriktarens faser (1 eller 3): hur nätladdningen fördelas mot
            # säkringen (#399). Okänt antas ALDRIG vara trefas - det skulle
            # tredubbla det beräknade utrymmet för ett enfasbatteri. Utan
            # uttryckligt val räknas försiktigt på en fas.
            "phases": 3 if str(bat.get("phases", "")).strip() == "3" else 1,
            "phases_known": str(bat.get("phases", "")).strip() in ("1", "3"),
            # Valfria tak för vad dygnsplanen får anta (#251). Tomt = max_power_w, sedan inlärd hållen effekt.
            "max_charge_w": f("max_charge_w", None, True), "max_discharge_w": f("max_discharge_w", None, True),
            "capacity_kwh": f("capacity_kwh", None, True),
            "efficiency": f("efficiency", 0.9, True),
            # Batteriets slitage per urladdad kWh i husets valuta: cellernas pris /
            # (kapacitet x antal cykler). Standardvärdet 0,30 kr skalas per valuta
            # (0,30 CZK vore nästan gratis slitage, 0,30 EUR orimligt dyrt).
            "cycle_cost": f("cycle_cost", _cycle_cost_default()),
            # Alternativt slitage (#801): öre per lagrad kWh genomströmning (laddning + urladdning).
            # Satt värde ersätter cycle_cost i dygnsplanen; kan också sättas i webben. Tomt = cycle_cost.
            "wear_ore_per_kwh": f("wear_ore_per_kwh", None),
            # Valfria extra slitagekostnader per lagrad kWh (utöver cycle_cost).
            "charge_wear_cost_sek_per_kwh": f("charge_wear_cost_sek_per_kwh", 0.0),
            "discharge_wear_cost_sek_per_kwh": f("discharge_wear_cost_sek_per_kwh", 0.0),
            "reversal_cost_sek": f("reversal_cost_sek", 0.0),
            "min_change_minutes": f("min_change_minutes", 5.0),
            "standby_for_hold": bat.get("standby_for_hold") is True,
            "standby_reference_w": f("standby_reference_w", 10.0, True),
            # Dygnsplan (battery_plan.py) - bara i läget styr; plan: false = bara reglerna
            "plan": str(bat.get("plan", True)).lower() not in ("false", "0", "nej", "no"),
            # planeringsstil (very_careful/careful/balanced/bold/very_bold) och om batteriet får
            # sälja till nätet - kan också ändras i webben (sparas då i /data/energywizard.json)
            "plan_style": plan_style,
            "allow_export": str(bat.get("allow_export", True)).lower() not in ("false", "0", "nej", "no"),
            "has_solar": has_solar(cfg),   # batteriplanen räknar ingen solel utan solceller (#734)
            # Periodisk full laddning är uttryckligt opt-in: 0 (av), 14, 30 eller
            # 90 dagar. Webben sparar samma val i ew_settings och vinner då.
            "full_charge_interval_days": battery_balance.full_charge_interval(
                bat.get("full_charge_interval_days")),
            "balance": battery_balance.settings(bat)}


def grid_rewards_config(cfg: dict) -> dict:
    """Grid Rewards-opt-in ur house_config.yaml (grid_rewards:), normaliserad av
    grid_rewards.py (#930). Webben sparar samma sak i /data/energywizard.json och
    den vinner när den finns; yaml-formen är för den som hellre redigerar filen.
    Ogiltig sektion = ingen opt-in (EnergyWizard äger allt, som i dag), aldrig krasch."""
    raw = (cfg or {}).get("grid_rewards")
    if not isinstance(raw, dict):
        return {"opt_in": False, "devices": [], "opt_in_ts": None}
    try:
        import grid_rewards
        return grid_rewards.normalize(raw)
    except Exception:
        return {"opt_in": False, "devices": [], "opt_in_ts": None}


def has_solar(cfg: dict) -> bool:
    """Har huset solceller i installationen? Utan dem ska ingen solprognos räknas eller visas (#734):
    den interna modellen antar annars en 16 kW-anläggning och hittar på solel som aldrig kommer."""
    return bool(((cfg or {}).get("solar") or {}).get("enabled"))


def has_battery(cfg: dict) -> bool:
    """Finns ett verkligt husbatteri? Bara enabled:true utan drivrutin/kapacitet/
    entiteter/host/control är ett tomt skal (Growatts tomma batterifält, #984) —
    då ska inga batteriinställningar visas som aktiva val."""
    bat = (cfg or {}).get("battery") or {}
    return bool(bat.get("enabled")) and bool(
        bat.get("driver") or bat.get("capacity_kwh") or bat.get("entities")
        or bat.get("host") or bat.get("control"))


def solar_can_limit_export(cfg: dict) -> bool:
    """#982: kan EnergyWizard faktiskt sätta exportgränsen? Speglar drivrutinerna
    supports_curtailment() utan att bygga dem: Growatt via moln (generic_number
    utan skrivbar number-entitet) är bara läsning och ska inte visa en aktiv
    exportgräns. En sensor.* är aldrig skrivbar, hur den än döpts i configen."""
    sol = (cfg or {}).get("solar") or {}
    if not sol.get("enabled"):
        return False
    driver = str(sol.get("driver") or "").strip()
    ents = sol.get("entities") if isinstance(sol.get("entities"), dict) else {}
    if driver == "solaredge":
        return True
    if driver == "generic_number":
        return any(str(ents.get(k) or "").startswith("number.")
                   for k in ("export_limit_pct", "export_limit_w"))
    if driver == "huawei_solar":
        return bool(ents.get("device_id"))
    if driver == "modbus_register":
        modbus = sol.get("modbus") or {}
        return bool(modbus.get("hub") and modbus.get("pct_register") is not None)
    if driver == "ferroamp_modbus":
        modbus = sol.get("modbus") or {}
        return bool(modbus.get("host")) and sol.get("control_enabled") is True
    if driver == "ftw":
        ftw = sol.get("ftw") or {}
        nominal = ((ftw.get("config") or {}).get("nominal_w") or 0)
        return bool(nominal) and bool(sol.get("control_unverified"))
    if driver == "homey":
        # Som FTW: strypning kräver känd märkeffekt + uttrycklig overifierad
        # styrning. Om target_power verkligen är skrivbar avgör drivrutinen
        # mot enheten (supports_curtailment) - här speglas bara configen.
        return bool(_homey_device_id(sol)) and bool(sol.get("control_unverified")) \
            and bool(sol.get("max_export_w") or sol.get("nominal_w"))
    return False


def equipment_present(cfg: dict) -> dict:
    """#984: vad huset faktiskt har, för att gråa ut/dölja inställningar för
    utrustning som inte finns i stället för att visa aktiva val som luras."""
    cfg = cfg or {}
    hp = cfg.get("heat_pump") or {}
    spa = cfg.get("spa") or {}
    evs = [e for e in (cfg.get("evs") or []) if isinstance(e, dict)]
    chargers = [c for c in (cfg.get("chargers") or []) if isinstance(c, dict) and c]
    chargers += [e.get("charger") for e in evs if isinstance(e.get("charger"), dict) and e.get("charger")]
    eh = cfg.get("electric_heat") or {}
    return {
        "battery": has_battery(cfg),
        "solar": has_solar(cfg),
        "spa": bool(spa.get("enabled")) and bool(spa.get("driver") or spa.get("entities")),
        # Shelly/switch-pump finns i verifieringen men inte i drivrutinsregistret.
        "heat_pump": bool(hp.get("enabled") and (hp.get("driver") or hp.get("entities")))
                     or bool(eh.get("enabled") and (eh.get("zones") or [])),
        "hotwater": bool(hp.get("enabled")),
        "ev": bool(evs),
        "charger": bool(chargers),
        "lamps": bool((cfg.get("lamps") or {}).get("groups")),
    }


def _ftw_with_user_limits(cfg: dict, ftw: dict, bat: dict) -> dict:
    """FTW-drivrutinen får användarens upplösta batterigränser i ftw.config.

    Bara Deye och Ferroamp har kända gränsnycklar i sina Lua-drivrutiner
    (deye.lua: soc_max/soc_min i procent; ferroamp.lua:
    charge_ceil_soc/discharge_floor_soc som andel 0..1) - andra FTW-
    drivrutiner lämnas orörda. Ett värde användaren själv satt i ftw.config
    (i batteri- eller solsektionen) vinner alltid; originalconfigen muteras
    inte. Utan injiceringen gällde drivrutinernas egna standardvärden
    (Deye 20-100 %, Ferroamp 15-95 %) oavsett användarens gränser.
    """
    ftw = dict(ftw or {})
    driver = str(ftw.get("driver") or "").strip().lower()
    if driver not in ("deye", "ferroamp"):
        return ftw
    import battery_limits, ew_settings
    limits = battery_limits.resolve(battery_settings(cfg), ew_settings.load())
    config = dict(ftw.get("config") or {})
    # Explicit värde i batterisektionens ftw.config räknas även när den
    # delade enheten byggs via solgrenen först (se build_solar_driver).
    bat_config = ((bat or {}).get("ftw") or {}).get("config") or {}
    limit_keys = ("soc_max", "soc_min") if driver == "deye" else \
        ("charge_ceil_soc", "discharge_floor_soc")
    for key in limit_keys:
        if config.get(key) in (None, "") and bat_config.get(key) not in (None, ""):
            config[key] = bat_config[key]

    def inject(key, value):
        if config.get(key) in (None, ""):
            config[key] = value

    if driver == "deye":
        # soc_max sätts till underhållstaket max_soc, INTE vardagstaket
        # normal_max_soc: deye.lua har ingen balanseringsförbifart (soc_max
        # skrivs som SoC-mål vid laddning), så normal_max_soc som soc_max
        # skulle blockera balansering/full laddning upp till max_soc.
        # Vardagstaket upprätthålls i stället av EnergyWizards beslut
        # (battery_control: idle/soc_limit vid normal_max_soc, även för
        # auto med solöverskott när taket är explicit).
        inject("soc_max", limits["max_soc"])
        inject("soc_min", limits["discharge_floor_soc"])
    else:
        # ferroamp.lua släpper förbi charge_ceil_soc vid balansering
        # (pack_at_limit), så taket kan vara vardagstaket.
        inject("charge_ceil_soc", limits["normal_max_soc"] / 100.0)
        # Sänk aldrig det injicerade golvet under drivrutinens/enhetens
        # 0,15 utan bevis för att Ferroamp verkligen laddar ur lägre
        # (#927: den stoppar vid 15 %) - ett lägre golv skulle räkna med
        # energi som aldrig levereras. Explicit användarvärde ovan vinner.
        inject("discharge_floor_soc",
               max(0.15, limits["discharge_floor_soc"] / 100.0))
    ftw["config"] = config
    return ftw


def _same_ftw_device(a: dict, b: dict) -> bool:
    """Samma delade FTW-enhet? Speglar cache-nyckeln i ftw_device.device()."""
    def key(ftw):
        ftw = ftw or {}
        return (str(ftw.get("driver") or ""), str(ftw.get("host") or ""),
                int(ftw.get("port") or 502), int(ftw.get("unit_id") or 1))
    return key(a) == key(b)


def build_solar_driver(cfg: dict) -> SolarDriver:
    sol = (cfg.get("solar") or {})
    if not sol.get("enabled"):
        return NullSolarDriver()
    if sol.get("driver") == "ftw":                     # Sourcefuls FTW-drivrutin direkt mot växelriktaren (ftw_device.py)
        from drivers.ftw_device import FtwSolarDriver
        ftw = sol.get("ftw") or {}
        bat = cfg.get("battery") or {}
        # Delad hybridväxelriktare byggs oftast via solgrenen först och
        # cachas på (drivrutin, host, port, unit) utan config i nyckeln
        # (ftw_device.device) - batteriets användargränser måste därför
        # injiceras redan här, annars når de aldrig Lua-drivrutinen.
        if bat.get("enabled") and bat.get("driver") == "ftw" \
                and _same_ftw_device(ftw, bat.get("ftw") or {}):
            ftw = _ftw_with_user_limits(cfg, ftw, bat)
        return FtwSolarDriver(ftw, control_unverified=bool(sol.get("control_unverified")))
    driver_cls = SOLAR_DRIVER_REGISTRY.get(sol.get("driver"), NullSolarDriver)
    if driver_cls is GenericNumberSolarDriver:
        return GenericNumberSolarDriver(entities=(sol.get("entities") or {}))
    if driver_cls is HuaweiSolarServiceDriver:
        return HuaweiSolarServiceDriver(entities=(sol.get("entities") or {}))
    if driver_cls is ModbusRegisterSolarDriver:
        return ModbusRegisterSolarDriver(entities=(sol.get("entities") or {}), modbus=(sol.get("modbus") or {}))
    if driver_cls is SolarEdgeSolarDriver:
        return SolarEdgeSolarDriver(entities=(sol.get("entities") or {}),
                                    limit_entity=(sol.get("curtailment") or {}).get("entity"))
    if driver_cls is FerroampSolarDriver:
        return FerroampSolarDriver(modbus=sol.get("modbus"), control_enabled=sol.get("control_enabled", False),
                                  max_export_w=sol.get("max_export_w"))
    if driver_cls is HomeySolarDriver:
        return HomeySolarDriver(device_id=_homey_device_id(sol),
                                max_export_w=sol.get("max_export_w") or sol.get("nominal_w"),
                                control_unverified=bool(sol.get("control_unverified")))
    return driver_cls()



def build_spa_driver(cfg: dict) -> SpaDriver:
    spa = (cfg.get("spa") or {})
    if not spa.get("enabled"):
        return NullSpaDriver()
    driver_cls = SPA_DRIVER_REGISTRY.get(spa.get("driver"), NullSpaDriver)
    if driver_cls in (BalboaSpaDriver, SwitchSpaDriver, GeckoSpaDriver):
        return driver_cls(entities=(spa.get("entities") or {}))
    if driver_cls is HomeySpaDriver:
        return HomeySpaDriver(device_id=_homey_device_id(spa),
                              control_unverified=bool(spa.get("control_unverified")))
    return driver_cls()


def configure_maintenance_soc(driver, maintenance_soc):
    """Set/clear a Ferroamp driver's verified maintenance ceiling in drift.

    The driver file is vendored from energywizard-drivers and must not be
    edited here, so the runtime opt-in (web full-charge interval) adjusts the
    same attributes construction sets. None removes maintenance authority;
    invalid values raise and never widen it. Drivers without a maintenance
    ceiling are left untouched.
    """
    if not hasattr(driver, "_maintenance_soc"):
        return False
    if maintenance_soc is None:
        driver._maintenance_soc = None
        driver._maintenance = False
        return True
    if type(maintenance_soc) not in (int, float) or not math.isfinite(maintenance_soc) or not 50 <= maintenance_soc <= 100:
        raise ValueError("Invalid maintenance SOC")
    driver._maintenance_soc = float(maintenance_soc)
    return True


def build_battery_driver(cfg: dict) -> BatteryDriver:
    """Batteriets drivrutin. Besluten fattas i battery_control.py (se battery_settings)."""
    bat = (cfg.get("battery") or {})
    if not bat.get("enabled"):
        return NullBatteryDriver()
    if bat.get("driver") == "ftw":                     # Sourcefuls FTW-drivrutin direkt mot batteriet (ftw_device.py)
        from drivers.ftw_device import FtwBatteryDriver
        return FtwBatteryDriver(_ftw_with_user_limits(cfg, bat.get("ftw") or {}, bat),
                                capacity_kwh=bat.get("capacity_kwh"),
                                control=str(bat.get("control", "samarbete")).strip().lower(),
                                control_unverified=bool(bat.get("control_unverified")), max_power_w=bat.get("max_power_w", 5000))
    # Befintliga Huawei-configar (generiska förinställningen, preset huawei_solar eller
    # huawei_solar-tjänster i modes) får riktiga drivrutinen med håll - ingen omskanning krävs.
    if bat.get("driver") in (None, "generic") and (
            bat.get("preset") == "huawei_solar"
            or any(isinstance(v, dict) and str(v.get("service", "")).startswith("huawei_solar.")
                   for v in (bat.get("modes") or {}).values())):
        bat = {**bat, "driver": "huawei"}
    driver_cls = BATTERY_DRIVER_REGISTRY.get(bat.get("driver"), NullBatteryDriver)
    if driver_cls is HomeyBatteryDriver:
        # Som FTW: styrning kräver control: styr OCH control_unverified: true;
        # i samarbete läses batteriet bara, hur flaggan än står.
        return HomeyBatteryDriver(device_id=_homey_device_id(bat), capacity_kwh=bat.get("capacity_kwh"),
                                  max_power_w=bat.get("max_power_w", 5000),
                                  power_invert=bool(bat.get("power_invert")),
                                  auto_mode_value=bat.get("homey_auto_mode") or bat.get("auto_mode_value"),
                                  control_unverified=bool(bat.get("control_unverified"))
                                  and str(bat.get("control", "samarbete")).strip().lower() == "styr")
    if driver_cls in (GenericBatteryDriver, HuaweiBatteryDriver):
        return driver_cls(capacity_kwh=bat.get("capacity_kwh"), entities=(bat.get("entities") or {}),
                          modes=(bat.get("modes") or {}), power_invert=bat.get("power_invert"),
                          keepalive_s=bat.get("keepalive_s"), max_power_w=bat.get("max_power_w"))
    if driver_cls is FerroampBatteryDriver:
        import battery_balance, battery_limits, ew_settings
        limits = battery_limits.resolve(battery_settings(cfg), ew_settings.load())
        _bat_settings = battery_settings(cfg)
        balance = _bat_settings['balance']
        _full_interval = _bat_settings.get('full_charge_interval_days', 0)
        try:
            _web_interval = ew_settings.load().get('battery_full_charge_interval_days')
            if _web_interval is not None:
                _full_interval = battery_balance.full_charge_interval(_web_interval)
        except Exception:
            pass
        _maintenance_targets = []
        if balance['full_charge_verified'] and balance['standby_dwell_verified']:
            if balance['enabled']:
                _maintenance_targets.append(balance['target_soc'])
            if _full_interval:
                _maintenance_targets.append(_bat_settings.get('max_soc', 100.0))
        return FerroampBatteryDriver(modbus=bat.get("modbus"),
                                     control_enabled=str(bat.get("control", "samarbete")).strip().lower() == "styr",
                                     default_mode_verified=bat.get("default_mode_verified", False),
                                     command_transport=bat.get('command_transport', 'modbus'),
                                     mqtt=bat.get('mqtt'), mqtt_control_verified=bat.get('mqtt_control_verified', False),
                                     live_control_confirmed=bat.get("live_control_confirmed", False),
                                     exclusive_owner_confirmed=bat.get("exclusive_owner_confirmed", False),
                                     standby_reference_w=bat.get("standby_reference_w"),
                                     standby_verified=bat.get("standby_verified", False),
                                     module_telemetry=bat.get('module_telemetry'),
                                     maintenance_soc=max(_maintenance_targets) if _maintenance_targets else None,
                                     max_power_w=bat.get("max_power_w", 5000),
                                     reserve_soc=bat.get("reserve_soc", 20), max_soc=bat.get("max_soc", 100),
                                     normal_max_soc=limits['normal_max_soc'],
                                     discharge_buffer_soc=limits['discharge_buffer_soc'])
    return driver_cls()


def custom_loads(cfg: dict) -> list:
    """#192 (Lars): egna laster med effektsensor, t.ex. smartpluggar på tvättmaskin eller bastu.
        loads:
          - name: Tvättmaskin
            power: sensor.tvattmaskin_power
          - name: Bastu
            power: [sensor.bastu_l1_power, sensor.bastu_l2_power]   # lista summeras
    Vitvaror utan effektsensor (Miele m.fl.) anges med energiräknare + status;
    effekten beräknas ur räknarens ökning (appliance_load):
          - name: Tvättmaskin
            energy: sensor.tvattmaskin_energiforbrukning   # kWh per program
            status: sensor.tvattmaskin                     # in_use när den kör
    Returnerar [{"name", "entities": [...], "energy": ent|None, "status": ent|None}].
    Poster utan namn eller sensor och dubblettnamn hoppas över."""
    out, seen = [], set()
    for item in (cfg or {}).get("loads") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        ents = item.get("power")
        ents = [ents] if isinstance(ents, str) else ents if isinstance(ents, list) else []
        ents = [e.strip() for e in ents if isinstance(e, str) and "." in e]
        energy = item.get("energy")
        energy = energy.strip() if isinstance(energy, str) and "." in energy else None
        status = item.get("status")
        status = status.strip() if isinstance(status, str) and "." in status else None
        if not name or (not ents and not energy) or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name[:40], "entities": ents, "energy": energy, "status": status})
    return out


_LOAD_ENTITY = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def append_custom_load(text: str, name: str, powers) -> str:
    """Lägger en egen last sist under loads: och lämnar övriga rader orörda.

    Namnet och varje sensor måste vara enkla. En last med samma namn skrivs inte in igen.
    Flera sensorer summeras, samma form som custom_loads redan läser."""
    name = str(name or "").strip()
    if not name or len(name) > 40 or any(ch in name for ch in "\n\r:#"):
        raise ValueError("name")
    ents = []
    for item in powers or []:
        entity = str(item or "").strip()
        if not _LOAD_ENTITY.fullmatch(entity):
            raise ValueError("power")
        if entity not in ents:
            ents.append(entity)
    if not ents:
        raise ValueError("power")
    loaded = yaml.safe_load(text) or {}
    if not isinstance(loaded, dict):
        raise ValueError("config")
    if any(item["name"].lower() == name.lower() for item in custom_loads(loaded)):
        raise ValueError("duplicate")
    power = ents[0] if len(ents) == 1 else "[" + ", ".join(ents) + "]"
    block = f"  - name: {name}\n    power: {power}\n"
    lines = text.splitlines(keepends=True)
    loads_at = next((i for i, line in enumerate(lines) if re.match(r"^loads:\s*(?:#.*)?$", line)), None)
    if loads_at is None:
        prefix = text if text.endswith("\n") or not text else text + "\n"
        return prefix + ("\n" if prefix and not prefix.endswith("\n\n") else "") + "loads:\n" + block
    insert_at = loads_at + 1
    while insert_at < len(lines):
        stripped = lines[insert_at].strip()
        if stripped and not lines[insert_at][:1].isspace() and not stripped.startswith("#"):
            break
        insert_at += 1
    if insert_at > 0 and lines[insert_at - 1] and not lines[insert_at - 1].endswith("\n"):
        lines[insert_at - 1] += "\n"
    lines.insert(insert_at, block)
    return "".join(lines)


_SOC_ENTITY = re.compile(r"sensor\.[a-z0-9_]{1,128}")
_CAR_ID_LINE = re.compile(r"^-\s+id:\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s#]+))")
_SOC_VALUE = re.compile(r"^(\s*soc\s*:\s*)(?:\"[^\"]*\"|'[^']*'|[^\s#]+)")
_FLOW_SOC = re.compile(r"(\bsoc\s*:\s*)(?:\"[^\"]*\"|'[^']*'|[^,}\s#]+)")


def _yaml_indent(line: str) -> str:
    return line[:len(line) - len(line.lstrip(" \t"))]


def _car_id_on_line(stripped: str):
    match = _CAR_ID_LINE.match(stripped)
    if not match:
        return None
    return next(group for group in match.groups() if group is not None)


def _swap_block_soc(line: str, soc: str):
    match = _SOC_VALUE.match(line)
    return None if match is None else match.group(1) + soc + line[match.end():]


def _swap_flow_soc(line: str, soc: str):
    if not _FLOW_SOC.search(line):
        return None
    return _FLOW_SOC.sub(lambda match: match.group(1) + soc, line, count=1)


def _insert_flow_soc(line: str, soc: str):
    end = line.rfind("}")
    if end < 0:
        return None
    prefix = line[:end].rstrip()
    joiner = "" if prefix.endswith("{") else ", "
    return prefix + joiner + "soc: " + soc + line[end:]


def replace_car_soc(text: str, car_id: str, soc: str) -> str:
    """Byter entities.soc för en bil och lämnar övriga rader, kommentarer och andra bilars laddnivå orörda."""
    if not isinstance(soc, str) or not _SOC_ENTITY.fullmatch(soc):
        raise ValueError("soc")
    if not isinstance(car_id, str) or not car_id or any(ch in car_id for ch in "\n\r") or len(car_id) > 80:
        raise ValueError("id")
    loaded = yaml.safe_load(text) or {}
    cars = loaded.get("evs") if isinstance(loaded, dict) else None
    if not isinstance(cars, list) or not any(isinstance(car, dict) and car.get("id") == car_id for car in cars):
        raise KeyError(car_id)
    lines = text.splitlines(keepends=True)
    in_evs = False
    evs_indent = 0
    in_car = False
    car_indent = 0
    direct_indent = None
    entities_at = None
    entities_flow = False
    inside_entities = False
    soc_at = None
    car_start = None
    car_end = None

    def finish_car(at):
        nonlocal in_car, inside_entities, car_end
        if in_car and car_end is None:
            car_end = at
        in_car = False
        inside_entities = False

    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" \t"))
        if not in_car and re.match(r"evs\s*:", stripped):
            in_evs = True
            evs_indent = indent
            continue
        if in_evs and not in_car and indent <= evs_indent and not stripped.startswith("-"):
            in_evs = False
        if not in_evs:
            continue
        if stripped.startswith("- "):
            if in_car and indent <= car_indent:
                finish_car(index)
            if not in_car and _car_id_on_line(stripped) == car_id:
                in_car = True
                car_indent = indent
                direct_indent = None
                entities_at = None
                entities_flow = False
                inside_entities = False
                soc_at = None
                car_start = index
                car_end = None
            continue
        if not in_car:
            continue
        if indent <= car_indent:
            finish_car(index)
            if indent <= evs_indent:
                in_evs = False
            continue
        if direct_indent is None:
            direct_indent = indent
        if inside_entities and indent <= direct_indent:
            inside_entities = False
        if entities_at is None and indent == direct_indent and re.match(r"entities\s*:", stripped):
            entities_at = index
            entities_flow = "{" in stripped
            inside_entities = not entities_flow
            if entities_flow and re.search(r"\bsoc\s*:", stripped):
                soc_at = index
            continue
        if inside_entities and soc_at is None and re.match(r"soc\s*:", stripped):
            soc_at = index
    if in_car and car_end is None:
        car_end = len(lines)
    if car_start is None:
        raise KeyError(car_id)
    if soc_at is not None:
        swapped = _swap_flow_soc(lines[soc_at], soc) if entities_flow else _swap_block_soc(lines[soc_at], soc)
        if swapped is None:
            raise ValueError("soc")
        lines[soc_at] = swapped
    elif entities_at is not None and entities_flow:
        swapped = _insert_flow_soc(lines[entities_at], soc)
        if swapped is None:
            raise ValueError("soc")
        lines[entities_at] = swapped
    elif entities_at is not None:
        indent = _yaml_indent(lines[entities_at])
        child = indent + ("\t" if "\t" in indent else "  ")
        if not lines[entities_at].endswith("\n"):
            lines[entities_at] += "\n"
        lines.insert(entities_at + 1, f"{child}soc: {soc}\n")
    else:
        key_indent = None
        for line in lines[car_start + 1:car_end]:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and not stripped.startswith("-"):
                key_indent = _yaml_indent(line)
                break
        if key_indent is None:
            base = _yaml_indent(lines[car_start])
            key_indent = base + ("\t" if "\t" in base else "  ")
        child = key_indent + ("\t" if "\t" in key_indent else "  ")
        block = f"{key_indent}entities:\n{child}soc: {soc}\n"
        if car_end == len(lines) and lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.insert(car_end, block)
    updated = "".join(lines)
    checked = yaml.safe_load(updated)
    found = next(car for car in checked.get("evs", []) if isinstance(car, dict) and car.get("id") == car_id)
    if (found.get("entities") or {}).get("soc") != soc:
        raise ValueError("soc")
    return updated
