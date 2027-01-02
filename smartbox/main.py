from local_sql import local_sql
import asyncio
import json
import time
import threading
import math
import statistics
from datetime import datetime, timedelta
import re
import requests
import zoneinfo
import nordpool  # Hämtar elpriser från Nordpool
import heartbeat   # livstecken till containerns HEALTHCHECK (heartbeat.py)
import pump      # Styr värmepumpen och läser dess sensorer
import logger    # Sparar logg till databas (varje minut)
import settings  # Hanterar konfigurationsinställningar
import weather   # Hämtar och cachelagrar väderprognos inkl. solprognos
import gps_home  # bilens hemkomst ur GPS (approaching)
import indoor_hold  # håll givarnas innetemp när de glappar en kort stund
import away_recovery  # hemkomst: latchad start, rampat börvärde, datumstädning
import away_hot_water_block  # pumpens egen varmvatten-spärr i bortaläge (Nibe S1155/S1255)
import electric_heat  # elvärme i skugga (#431): räknar börvärde, skriver inte
import ev_rules  # per bil: bara sol / maxpris (#427, #429)
import trip_plan  # appens resplan: engångsmål idag/imorgon
import heat_ml  # ML-valt börvärde för rumsåterkopplingen
_heat_bias = heat_ml.Bias()
_heat_hz = {"q": None, "v": (None, None)}


def _heat_horizon(now, dyn_limit):
    """(timmar till billigt, timmar billigt kvar) - räknas om en gång per kvart."""
    q = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    if _heat_hz["q"] != q:
        _heat_hz.update(q=q, v=heat_ml.horizon(now, dyn_limit))
    return _heat_hz["v"]
import homeassistant    # Hämtar data från Home Assistant (temperaturer + Easee-laddare)
import notifier         # Skickar push-notiser till Emil
import energy_balance   # Husets energibalans (solgolv ur exporten, rimlig batterieffekt)
import reading          # #800: läsningsinvarianten - saknat/implausibelt är None, aldrig 0
import solar_net        # #787: nätnetto tillskrivet solen (batteriexport är inte solöverskott)
import telemetry        # Strikt opt-in: fel + aktiva drivrutinkategorier, se telemetry.py
from urllib.parse import urlsplit, urlunsplit
import decisions        # Besluts- och styrlogik för pump och radiatorer
import gpm              # Global Priority Manager (Master Logic Tree)
import planner_bridge   # planeringen som egen process (steg 4b): EW_PLANNER_MODE=local (standard) eller shadow
import planner_auto     # molnplaneringen på från början, anonymt utan e-post (Emil 2026-12-26); skuggläget rörs aldrig
import core_api         # Core:s eget API (steg 6a), AV som standard: EW_CORE_API=1 + EW_CORE_API_TOKEN
import ha_publisher      # Publicerar härledda värden (priser, effektfördelning, COP, besparing) till HA
import health            # Sensor-/länkövervakning (varnar när en sensor tystnat, sammanfattar HA-avbrott)
import learning         # AI-modeller för temperatur och avsvalning
import mpc               # Prediktiv förvärmnings-planerare (skuggläge + veckovis självvalidering)
import appliance_load  # vitvaror utan effektsensor: beräknad effekt ur energiräknare
import house_config      # EnergyWizard Open: drivrutinsarkitektur (bil/laddare/värmepump/sol/spa)
import ocpp_server       # Inbyggd OCPP 1.6J-server: laddboxen kopplar direkt hit, utan HA-integration
import smart_plugs
import system_test         # "Testa ditt system": kontrollerar att batteriet gör som det blir tillsagt
import battery_power_test  # nattligt effekttest: hur mycket laddar/laddar batteriet ur på riktigt (planen använder det)
import ev_schedule_auto    # nivå för automatiskt skapade laddscheman (#576)
import spa_bath_learn      # logg över badtillfällen och förslag på badtider
import aux_heat_watch    # tillsats (elpatron) i värmepumpen -> notis
import hgw_watch         # telefonnotis när HGW (hetgasvarmvatten) körs (på som standard)
from hgw_estimated import HgwDetector as _HgwDetector  # beräknad HGW för Husdata (#587)
import heat_capacity         # lärt tak för börvärdet som pumpen klarar utan tillsats (2026-11-27)
import car_preheat           # tid i förväg för bilvärmen, lärd ur bilens värmepass (#598)
import car_climate_schedule   # kupévärme: normalisering och hålltid efter sluttiden (#598)
import spa_error_watch     # nytt fel från spabadet (Gecko: error-sensorn) -> notis
import spa_filter          # #447: filtercykeln vilar på dyr el, skugga tills control är true
import plug_presence
import smart_plug_status   # #217: read-only status/besparing till webben, styr aldrig en plugg
import electric_heat_control  # #431: prisstyrning av elvärme med egen termostat (zoner), skugga tills control är true
import night_charge          # #645: laddbox som bara kan på/av, de billigaste timmarna under natten
import ev_handshake      # Generisk laddar-handskakning (vilken fysisk laddare hör till vilken bil)
import decision_summary  # Vad görs nu och varför, per enhet (ur gpm.py:s logg)
import solar_write_guard # Hur ofta exportgränsen får skrivas (flashminnet i växelriktaren)
import config_watch      # Startar om motorn när house_config.yaml ändras
import battery_control   # Husbatteriet som del av hela systemet (styr / samarbete / av)
import sofar_shadow      # Sofar HYD: skuggrecept, skriver inga register (#395)
import growatt_shadow    # Growatt hybrid: skuggrecept, skriver inga register (#395)
import saj_shadow        # SAJ H2: skuggrecept, skriver inga register (#395)
import alphaess_shadow   # AlphaESS SMILE: skuggrecept, skriver inga register (#395)
import foxess_shadow     # FoxESS H3: skuggrecept, skriver inga register (#395)
import deye_shadow       # Deye hybrid och Sunsynk: skuggrecept, skriver inga register (#395)
import zendure_shadow    # Zendure Solarflow: skuggrecept, skriver ingenting (#395)
import battery_limits
import ew_journal
import battery_commands
import battery_recovery
import battery_follow
import legionella_text
import guest_charge
import capacity_tariff
import ev_limits
import ev_power  # fasbytes-spärr mot loop (EW-A2R4B) + kW<->A
import car_log
import timed_override  # #397: överstyrningar med tid går tillbaka till Auto
import charger_limit # #385: förklara när laddboxen ger bilen mindre än vi bad om
import charge_now    # #394: "Ladda nu till X %" som avslutas av sig själv
_CN_STARTED = time.time()   # urdragen kabel räknas först när motorn hunnit läsa av laddarna (annars rensas Ladda nu vid varje omstart)
import ramp_budget     # #399: beviljade ökningar som ännu inte syns i mätningen
import water_setpoints  # Varmvattnets start/stopp: stoppet aldrig under normal, kontroll efter skrivning
import pump_write_guard  # börvärdes-spam-skydd: ingen pump/misslyckad skrivning loggas inte varje minut
import room_setpoint    # #978: rumsbörvärdet klampas till pumpens intervall (Thermia 10-29 °C) före skrivning
import hot_water_monitor  # Default-off advisory shadow monitor; no device writes
import hot_water_runtime  # Explicit opt-in bounded local boost owner
import nibe_space_heating
import hot_water_reservations
import flex_load_forecast  # Gemensam effektbudget (#782): spa/varmvatten reserveras före elbilen
import hot_water_status
import hot_water_hygiene
import hot_water_power  # Optional dedicated electrical-load evidence, cache/read-only
import energy_source_evidence  # Optional raw source snapshot, separate from corrected balance
import ev_heating       # Temperaturberoende baslast för laddplanen (ev_planning.heating_adjustment), natanoj
import battery_plan      # Batteriets dygnsplan (steg 3): ladda billigt, ladda ur dyrt
import battery_shadow    # Default-off cooperation comparison; never used for dispatch
import battery_balance
import battery_learning  # Planen lär sig batteriets verkliga verkningsgrad, kapacitet, effekt och solprognosens fel
import ew_settings as _ew_settings  # måste finnas före batteriinlärningens restore nedan (#1192: importen stod efter, restore kastade alltid NameError)
import solar_stale      # #1193: 0 W sol i mörker/snö är riktigt värde, inte okänt
import signal
import spa_bath           # Badtider för spabadet: eco-golv utanför, uppvärmning inför nästa badtid
import car_climate_watch # Följer upp bilens värme från appen tills den faktiskt startar (annars avisering)
import fuse_guard        # Termisk säkringsmodell: elbilarna mot huvudsäkringen (I² med 60 s tidskonstant)
import confirm_defaults  # Veckokoll 2026-12-30: obekräftad säkring/pristillägg räknas aldrig som valt (tak 16 A)
import grid_rewards      # #930: Tibber Grid Rewards - ägarskap per enhet, samordning (premium), avfärdsgaranti
import control_owners    # "Vem styr vad?" - ägarval per sak från wd (pump själv, av-lägen, batteriläge)
import sharp_gate        # Skarp-grind mot trasig grunddata: paus per styrning tills givaren lever (veckokoll punkt 4)
import os

# Tidszon (reserv: Sverige; i drift hämtas installationens tidszon via nordpool.price_timezone())
SWE_TZ = zoneinfo.ZoneInfo("Europe/Stockholm")


def _local_tz():
    try:
        return nordpool.price_timezone()
    except Exception:
        return SWE_TZ

EV_MIN_CHARGE_AMPS = 6
EV_MAX_CHARGE_AMPS = 20

_cached_ev_profiles = {}
_cached_ev_profiles_time = None

# Tillståndsminne för handskakning (vilken bil står var) - initieras med riktiga
# fysiska laddar-id:n längre ner, efter att house_config.yaml lästs in.
ev_allocations = {}

# Tracker-state för GPS Hemkomst
from collections import defaultdict as _dd
ev_gps_state = _dd(lambda: {'prev_dist': None, 'approaching': False, 'closer_at': None})   # per bil (installationens id)

def calc_distance(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2): return 999.0
    R = 6371.0 # Jordens radie i km
    dLat = math.radians(lat2 - lat1)
    dLon = math.radians(lon2 - lon1)
    a = math.sin(dLat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dLon/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def ha_toggle_switch(entity_id, turn_on=True):
    import shadow as _shadow
    if _shadow.active():
        _shadow.record("switch.turn_on" if turn_on else "switch.turn_off", entity_id)
        return
    service = "turn_on" if turn_on else "turn_off"
    url = f"{homeassistant._BASE}/services/switch/{service}"
    try:
        homeassistant.requests.post(url, headers=homeassistant._HEADERS, json={"entity_id": entity_id}, timeout=5,
                      verify=homeassistant._VERIFY)
    except Exception as e:
        print(f"HA Switch Toggle Error: {e}")

# Initiera databaser och skriv ut startmeddelande
print("🤖 Startar Smartbox (v8.0) – ML-Optimerad (1-minutslogg, 15-min-styrning, AsyncIO)...")
logger.init_log_db()
logger.init_overrides_db()
logger.init_load_breakdown_db()
nordpool.init_db()
settings.init_settings_db()
weather.init_weather_db()

# Initiera GPM Motorn och Watchdog-heartbeat
gpm_engine = gpm.GlobalPriorityManager()
import contracts
from drivers import host as _drivers_host
_drivers_host.check_compat(contracts.API_VERSION)    # drivrutinerna är skrivna mot en kontraktsversion: starta inte med fel huvudversion (steg 5c, PLAN.md)
try:
    _core_api = core_api.from_env()      # None när det är avstängt. Saknas token startar det inte (och motorn kör som vanligt)
    if _core_api:
        print(f"🔌 Core-API: lyssnar på port {_core_api.port} (skrivskyddat, kräver token)")
except Exception as _ce:
    _core_api = None
    print(f"⚠️ Core-API startade inte: {_ce}")
def _core_api_publish(actions):
    """Core-API (steg 6a/6b): senaste beslutet, planen, besparingen och realtidsflödet. Kastar aldrig."""
    _core_api.publish("decision", contracts.decision_to_wire(actions))
    try:
        import plan_service
        import read_services
        from database_engine import engine as _plan_engine
        _plan_now = datetime.now(plan_service.local_tz())
        with _plan_engine.connect() as _plan_c:
            _plan_data = contracts.plain(plan_service.compute(_plan_c, _plan_now))
        _plan_data["computed_at"] = _plan_now.isoformat()                     # exakt vilken tid planen räknades för (klienterna jämför mot den)
        _core_api.publish("plan", _plan_data)
        try:
            with _plan_engine.connect() as _sav_c:
                _sav_data = contracts.plain(read_services.compute_savings(_sav_c, _plan_now, include_days=True))
            _sav_data["computed_at"] = _plan_now.isoformat()
            _core_api.publish("savings", _sav_data)
        except Exception as _se:
            print(f"⚠️ Core-API: kunde inte publicera besparingen: {_se}")
        try:
            with _plan_engine.connect() as _fl_c:
                _fl_res = read_services.compute_flow(_fl_c, house_config_path=HOUSE_CONFIG_PATH, include_battery_plan=True, now=_plan_now)
            _fl_data = contracts.plain(_fl_res[0] if isinstance(_fl_res, tuple) else _fl_res)
            _fl_data["computed_at"] = _plan_now.isoformat()
            _core_api.publish("flow", _fl_data)
        except Exception as _fe:
            print(f"⚠️ Core-API: kunde inte publicera flödet: {_fe}")
    except Exception as _pe:
        print(f"⚠️ Core-API: kunde inte publicera planen: {_pe}")


_planner = planner_bridge.Bridge()      # EW_PLANNER_MODE: local (standard, ingen skillnad) eller shadow (jämför med planerarens egen process, påverkar inget)
# Molnplaneringen kopplas på automatiskt och anonymt redan vid
# installationen (före väntan på Home Assistant nedan), i egen tråd så
# huvudloopen aldrig blockeras. Respekterar uttryckligt EW_PLANNER_MODE,
# EW_PLANNER_AUTO=0, ägarens avstängning och tidigare nej; försöker
# igen med växande paus tills den är på. Bryggan plockar upp nyckeln
# ur ew_settings inom 30 s. Skugg-/skarpläget ändras aldrig här.
planner_auto.start_background_thread()
last_heartbeat = datetime.now(_local_tz())

# ============================================================
# 🔌 EnergyWizard Open: house_config.yaml + drivrutinsinstanser
# ============================================================
# Steg 3-4 av drivrutins-ihopkopplingen: laddar configen och bygger drivrutinsinstanserna
# tidigt vid uppstart (innan UPPSTARTSKONTROLL nedan, som redan behöver spa_driver) -
# resten av styrloopen byts om ett delsystem i taget, med produktionsverifiering mellan
# varje. Fail-safe: om configen saknas/är trasig byggs bara Null-drivrutiner, inget kraschar.
HOUSE_CONFIG_PATH = os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")

# OCPP-servern startar direkt, även före HA-kopplingen: laddboxen ska kunna
# koppla upp sig och synas i Inställningar under installationen. Kommandon
# skickas bara till boxar ägaren lagt till (ocpp_charger.py + skuggspärr).
ocpp_server.start_server()

# Ny installation: väntar tills startguiden i webben har kopplat Home Assistant.
if not homeassistant.configured():
    import ew_settings
    print("👋 Home Assistant är inte kopplat än. Öppna webben (port 8503) och följ startguiden. Motorn väntar.")
    while not homeassistant.configured():
        time.sleep(10)
        homeassistant.reconfigure()
    print("✅ Home Assistant kopplat via startguiden - startar.")
try:
    house_cfg = house_config.load_house_config(HOUSE_CONFIG_PATH)
    # #869: säg vilken fil som faktiskt lästs, så den som kör från källkod ser om det är sin egen fil.
    _parts = [k for k in ("heat_pump", "solar", "battery", "spa") if (house_cfg.get(k) or {}).get("enabled")]
    _parts += [f"{len(house_cfg.get('evs') or [])} bil(ar)"] if house_cfg.get("evs") else []
    print(f"📄 Husets konfiguration: {HOUSE_CONFIG_PATH} (house_id {house_cfg.get('house_id') or '-'}; "
          f"{', '.join(_parts) or 'ingen utrustning påslagen'}; huvudsäkring {(house_cfg.get('fuse') or {}).get('main_fuse_a')} A)")
except Exception as e:
    print(f"⚠️ Kunde inte ladda house_config.yaml från {HOUSE_CONFIG_PATH} ({e}) - fortsätter med tomt hus (bara Null-drivrutiner).")
    house_cfg = {}
_plug_cfg = house_cfg.get('smart_plugs')
try:
    _smart_plugs = smart_plugs.Controller(_plug_cfg)
except ValueError as e:
    print(f"Smart plugs disabled: {e}")
    _smart_plugs = smart_plugs.Controller(None)
    _plug_cfg = None
try:
    _plug_presence = plug_presence.Watch(_plug_cfg)
except ValueError as e:
    print(f"Plug presence disabled: {e}")
    _plug_presence = plug_presence.Watch(None)
_electric_heat = electric_heat_control.Controller(house_cfg.get("electric_heat"))
if _electric_heat.zones:
    print(f"Elvärme: {len(_electric_heat.zones)} zoner, styrning {'på' if _electric_heat.control else 'av (skugga)'}")
_night_charge = night_charge.Controller(house_cfg.get("night_charge"))
if _night_charge.boxes:
    print(f"Nattladdning: {len(_night_charge.boxes)} boxar, styrning {'på' if _night_charge.control else 'av (skugga)'}")
car_drivers = house_config.build_car_drivers(house_cfg)
charger_drivers = house_config.build_charger_drivers(house_cfg)
physical_charger_drivers = house_config.build_physical_charger_drivers(house_cfg)
default_car_per_charger = house_config.build_default_car_per_charger(house_cfg)
_charger_vehicle_entities = house_config.charger_vehicle_entities(house_cfg)
_car_names = {ev["id"]: (ev.get("name") or ev["id"]) for ev in (house_cfg.get("evs") or []) if ev.get("id")}
_last_vehicle_sig = [None]
def _build_or_null(name, build, null):
    """En felaktig inställning för en enhet (t.ex. fel port till NIBE:s lokala API) ska inte stoppa hela motorn i en
    omstartsloop: logga tydligt och kör vidare utan just den enheten."""
    try:
        return build(house_cfg)
    except Exception as _be:
        print(f"❌ {name}: inställningen i house_config.yaml går inte att använda ({type(_be).__name__}: {_be}). "
              f"Kör vidare utan {name.lower()} tills den är rättad.")
        return null()


heat_pump_driver = _build_or_null("Värmepumpen", house_config.build_heat_pump_driver, house_config.NullHeatPumpDriver)
_hgw_detector = _HgwDetector()  # beräknad HGW, bara när heat_pump.hgw_estimated är på (Emil)
hot_water_driver = _build_or_null("Varmvattnet", lambda cfg: house_config.build_hot_water_driver(cfg, heat_pump_driver),
                                house_config.NullHeatPumpDriver)
solar_driver = _build_or_null("Solcellerna", house_config.build_solar_driver, house_config.NullSolarDriver)
HAS_SOLAR = not isinstance(solar_driver, house_config.NullSolarDriver)   # utan solceller: ingen solprognos (#734)
spa_driver = _build_or_null("Spabadet", house_config.build_spa_driver, house_config.NullSpaDriver)
HAS_SPA = not isinstance(spa_driver, house_config.NullSpaDriver)   # inget spa i installationen: ingen spa-bevakning eller -styrning
# Översikten ("vad görs nu") visar inte block för enheter som saknas: gpm.py loggar värmepumpens beslut ändå.
_SUMMARY_MISSING = decision_summary.missing_devices(
    heat_pump=not isinstance(heat_pump_driver, house_config.NullHeatPumpDriver),
    hot_water=not isinstance(hot_water_driver, house_config.NullHeatPumpDriver), spa=HAS_SPA)
_spa_filter = spa_filter.Policy(((house_cfg.get("spa") or {}).get("filter")))
import contact_watch as _contact_watch_mod   # larm när bil/laddbox/sol/elmätare tystnar (robusthet 2026-12-18)
_contact_watch = _contact_watch_mod.ContactWatch()
import dead_sensors as _dead_sensors   # döda givare sol/värme/inne/laddbox: upptäck, väck läsande, rensa varning (punkt 3)
_dead_watch = _dead_sensors.WakeWatch()
_dead_state_key = None   # senast skrivna varningstillstånd (utan ts), skriv bara vid ändring
if _spa_filter.enabled:
    print(f"Spabadets filtercykel: {'styr' if _spa_filter.control else 'skugga'}")
battery_driver = _build_or_null("Batteriet", house_config.build_battery_driver, house_config.NullBatteryDriver)
HAS_BATTERY = not isinstance(battery_driver, house_config.NullBatteryDriver)   # inget batteri = verkligen 0 W, inte saknad data (#800)


# Laddboxar: skriv via laddarens drivrutin (Easee: samma tjänster som förut; generisk/OCPP: switch +
# sessionens strömgräns, se drivers/charger_generic.py). Utan drivrutin för id:t: Easee-anropen som förut.
def _gr_config():
    """Grid Rewards-opt-in: webbens sparade vinner, annars house_config.yaml (#930)."""
    try:
        return grid_rewards.load_with_fallback(house_config.grid_rewards_config(house_cfg))
    except Exception:
        return {"opt_in": False, "devices": []}


def _gr_charger_blocked(cid):
    """True när laddboxen hör till en Tibber-ägd bil: skriv aldrig mot den (#930),
    inte ens säkringsskyddets nödbroms - egna laster dras ned i stället."""
    try:
        car = next((c for c, i in (globals().get("_fuse_charger_ids") or {}).items() if i == cid), None)
        return car is not None and not grid_rewards.may_write(_gr_config(), car, time.time())
    except Exception:
        return False


# Skarp-grinden (sharp_gate.py): tillståndet räknas om varje minutvarv
# nedan och läses av skrivvägarna här. Paus = skugga för berörd
# styrning: ingenting skickas, laddboxens egen gräns gäller.
_sharp_gate = sharp_gate.Gate()
_gate_last_amps: dict = {}


def charger_set_limit(cid, amps, reason=None):
    if system_test.active():              # systemtestet provar laddboxen: motorns egen skrivning pausas så att den inte ändrar under testet
        return False
    if _gr_charger_blocked(cid):
        return False
    if _sharp_gate.paused("ev"):
        # Säkerhet fortsätter alltid: en sänkning (säkringsbromsen)
        # går igenom även i paus, en höjning/start gör det inte.
        last = _gate_last_amps.get(cid)
        if last is None or amps >= last:
            shadow.record("laddgräns (skarp-grind pausad)",
                          f"{cid} {amps} A")
            return False
    drv = physical_charger_drivers.get(cid)
    ok = drv.set_limit_a(amps, reason=reason) if drv else homeassistant.set_ev_dynamic_limit(cid, amps, reason=reason)
    if ok:
        _gate_last_amps[cid] = amps
    return ok


def charger_set_handover_cap(cid, amps):
    """Den enda skrivningen vid ett ägarskapsbyte (#930): säkringstaket sätts
    hos laddboxen när bilen lämnas till Tibber eller tas tillbaka, så Tibber
    aldrig kan dra mer än säkringen minus huslast. Under Tibber-fönstret
    skrivs inget annat mot enheten (charger_set_limit är fortsatt blockerad).
    I skuggläge loggas skrivningen av drivrutinen/HA-lagret som vanligt och
    anroparen markerar den inte som satt."""
    if system_test.active():
        return False
    drv = physical_charger_drivers.get(cid)
    return drv.set_limit_a(amps, reason="grid_rewards_handover") if drv else \
        homeassistant.set_ev_dynamic_limit(cid, amps, reason="grid_rewards_handover")


def charger_turn_on(cid):
    if _gr_charger_blocked(cid):
        return False
    if _sharp_gate.paused("ev"):
        shadow.record("laddstart (skarp-grind pausad)", str(cid))
        return False
    drv = physical_charger_drivers.get(cid)
    return drv.turn_on() if drv else False         # okänd laddbox: inget att slå på


def charger_set_phases(cid, phases):
    if _gr_charger_blocked(cid):
        return False
    if _sharp_gate.paused("ev"):
        shadow.record("fasbyte (skarp-grind pausad)", f"{cid} {phases}-fas")
        return False
    drv = physical_charger_drivers.get(cid)
    return drv.set_phases(phases) if drv else homeassistant.set_easee_phases(cid, phases)


def _release_ocpp_for_shadow():
    """EW-A2R4B: skuggläge ska släppa OCPP-boxen till egen styrning.

    En gammal 0 A-profil från skarp paus/systemtest ligger annars kvar i
    boxen och blockerar start fast EnergyWizard inte styr. Att ta bort
    EnergyWizards egen profil är inte styrning, så det går via
    shadow.bypass(); drivrutinen gör det en gång per anslutning.
    Systemtestet äger boxen medan det kör, och Tibber-ägda boxar (#930)
    rörs aldrig."""
    if system_test.active():
        return
    for cid, drv in physical_charger_drivers.items():
        release = getattr(drv, "release_for_shadow", None)
        if not callable(release) or _gr_charger_blocked(cid):
            continue
        try:
            with shadow.bypass():
                release()
        except Exception as e:
            print(f"⚠️ OCPP-släpp i skuggläge ({cid}): {e}")
battery_cfg = house_config.battery_settings(house_cfg)
battery_cfg["control"] = control_owners.battery_mode() or battery_cfg["control"]  # wd-valet vinner över yaml
battery_cfg["control"] = grid_rewards.battery_control_override(battery_cfg["control"], _gr_config(), time.time())  # #930: Tibber-ägt batteri läses bara, ingen-styr = av
_battery = {"last": None, "at": None, "plan": None, "plan_at": None, "model": None, "model_at": None}
try:
    # Sista goda batteriinlärningen överlever omstart/imageuppdatering (FTW-lärdom: inlärning
    # nycklas på mätningens betydelse, inte på drivrutinsfilen). Första omlärningen nedan
    # ersätter den per nyckel; saknar den nya historiken underlag behålls de gamla värdena
    # med loggad orsak i stället för att tyst nollställas (battery_learning.merge_previous).
    _battery["model"] = battery_learning.model_from_dict(_ew_settings.get(battery_learning.SETTING_MODEL))
    if _battery["model"]:
        print(f"🔋 Batteriinlärning återställd från förra körningen ({battery_learning.MEASUREMENT_REVISION}): "
              f"{battery_learning.describe(_battery['model'])}")
except Exception as _ble:
    print(f"⚠️ Batteriinlärningen kunde inte återställas, lär om från historiken: {_ble}")
_battery_follow = battery_follow.FollowWatch()
_battery_balance = battery_balance.Monitor()
_battery_full_charge = battery_balance.FullChargeMonitor()
_away_plan_state = {"key": None, "force_ev": False}
_battery_commands = battery_commands.Tracker()
_battery_recovery = battery_recovery.RecoveryCoordinator()
_guest_state, _guest_price = {}, {}
_cap_cache = {"at": None, "hours": [], "peaks": [], "info": None}   # effektavgift efter högsta timmar (capacity_tariff.py)          # gästbil per bilens laddbox (guest_charge.py)


def _battery_note(model, live):
    """Texten under batteribeslutet: det inlärda, och om dygnet just nu planeras långsammare (#251)."""
    note = ""
    if model:
        note = battery_learning.describe(model)
        saved = model.get("saving_yesterday_kr")
        if saved is not None:
            note += f" Igår sparade batteriet {saved:.0f} {nordpool.cost_settings()['symbol']} (uppmätt)."
    if live:
        note = (note + " " + live).strip()
    return note or None


def _battery_to_auto(reason):
    """Lämna tillbaka batteriet till växelriktarens eget läge (uppstart, avstängning)."""
    if (battery_cfg["control"] == "styr" and grid_rewards.may_write(_gr_config(), "battery", time.time())
            and "auto" in battery_driver.supported_intents()):
        try:
            if battery_commands.apply(_battery_commands, battery_driver, "auto", None):
                print(f"🔋 Batteri: tillbaka till växelriktarens eget läge ({reason}).")
        except Exception as _be:
            print(f"⚠️ Batteri: kunde inte återställa läget ({reason}): {_be}")


def _battery_command_surface():
    """Stage A (#256): latest command outcome to log + status channel.

    Observational only: never sends, retries or changes control. The
    override payload is machine-readable codes/evidence (no user text);
    the log line says honestly what is proven and what is not, including
    shadow mode where no physical command was sent.
    """
    try:
        event = _battery_commands.last_event
        if not event or _battery.get("command_event_seen") is event:
            return
        _battery["command_event_seen"] = event
        if event.get("state") in ("physically_applied", "failed", "unconfirmed"):
            print(f"🔋 {battery_commands.describe_outcome(event)}")
        summary = battery_commands.outcome_summary(event)
        stored = json.dumps(summary, ensure_ascii=False)
        if stored != _battery.get("command_stored"):
            logger.set_override("battery_command", stored)
            _battery["command_stored"] = stored
    except Exception:
        pass  # Tracking must never disturb control or safeguards.


def _system_test_apply(intent, power_w):
    # Från larsfrisk/energywizard lokal, AGPL-3.0: provet skriver över batterikommandot och
    # lämnar batteriet i auto. Motorns minne av sitt gamla beslut (t.ex. håll) nollställs, så
    # nästa beslut skickas på nytt i stället för att motorn tror att det gamla fortfarande gäller.
    # Själva provskrivningen är användarens uttryckliga test (shadow.bypass i system_test.py);
    # nollställningen skriver ingenting, så skuggläget förblir skrivfritt utanför provet.
    _battery.update(last=None, at=None, decision_rule=None)
    return battery_commands.apply(_battery_commands, battery_driver, intent, power_w)


def _system_test_ctx():
    """Det systemtestet behöver: konfigurationen, HA:s tillstånd och drivrutinerna (system_test.py)."""
    chargers = {}
    for ev in house_cfg.get("evs") or []:
        ch = ev.get("charger") or {}
        drv = physical_charger_drivers.get(ch.get("id")) or physical_charger_drivers.get(str(ch.get("id")))
        if drv is not None and ch.get("id") is not None:
            chargers[str(ch["id"])] = {"driver": drv, "label": f"Laddbox ({ev.get('name') or ev.get('id')})", "max_a": ch.get("max_a") or 16,
                                       "connected": lambda st: charger_connected(st),
                                       "blocked": ("Laddboxen styrs av Tibber (Grid Rewards) - EnergyWizard "
                                                   "skriver inte på den, inte ens i systemtestet.")
                                       if _gr_charger_blocked(ch["id"]) else None}
    for ch in house_cfg.get("chargers") or []:
        if not isinstance(ch, dict) or ch.get("id") is None or str(ch["id"]) in chargers:
            continue
        drv = physical_charger_drivers.get(ch.get("id")) or physical_charger_drivers.get(str(ch.get("id")))
        if drv is not None:
            chargers[str(ch["id"])] = {"driver": drv, "label": f"Laddbox ({ch['id']})", "max_a": ch.get("max_a") or 16,
                                       "connected": lambda st: charger_connected(st),
                                       "blocked": ("Laddboxen styrs av Tibber (Grid Rewards) - EnergyWizard "
                                                   "skriver inte på den, inte ens i systemtestet.")
                                       if _gr_charger_blocked(ch["id"]) else None}
    return {"house_cfg": house_cfg, "states": lambda: homeassistant._states_cache,
            "services": homeassistant.fetch_services,
            "battery": None if isinstance(battery_driver, house_config.NullBatteryDriver) else
                       {"driver": battery_driver, "cfg": battery_cfg, "apply": _system_test_apply},
            "heatpump": None if isinstance(heat_pump_driver, house_config.NullHeatPumpDriver) else heat_pump_driver,
            "heatpump_blocked": ("Värmepumpen styrs av sig själv (Vem styr vad?) - EnergyWizard "
                                 "skriver inte på den, inte ens i systemtestet.")
            if control_owners.pump_self() else None,
            "spa": spa_driver if HAS_SPA else None,
            "spa_blocked": ("Spabadets styrning är avstängd (Vem styr vad?) - EnergyWizard "
                            "skriver inte på det, inte ens i systemtestet.")
            if HAS_SPA and control_owners.spa_off() else None,
            "chargers": chargers,
            "rejected_commands": homeassistant.rejected_commands}


def _bpt_cap(intent, battery_w, assumed_w=None):
    """Batteriprovets säkringsutrymme (W): laddning mot huvudsäkringen, urladdning (export) mot samma säkring. None = ingen färsk mätdata."""
    if assumed_w:       # nyss beställd effekt: fasströmmarna visar den redan men batteriets egen mätning släpar
        battery_w = max(float(battery_w or 0.0), float(assumed_w)) if intent == "charge" else min(float(battery_w or 0.0), -float(assumed_w))
    if intent == "charge":
        cap = _battery_fuse_cap_w(battery_w)
    elif not fuse_model.is_fresh():
        return None
    else:
        cap = fuse_model.battery_discharge_cap_w(_fuse_cfg["fuse_a"], battery_w, battery_cfg["phases"], _fuse_cfg["margin_a"])
    if cap is not None and cap < battery_power_test.MIN_ORDER_W:        # till loggen: varför blev det inget utrymme?
        try:
            _lm = load_model.battery_charge_cap_w(LOAD_FUSE_A, battery_w, battery_cfg["phases"], _fuse_cfg["margin_a"]) if load_model is not None and load_model.is_fresh() else None
            print(f"🔋 Batteriprov, litet säkringsutrymme ({intent}): tak {cap:.0f} W, batteri {battery_w} W, säkring {_fuse_cfg['fuse_a']} A "
                  f"marginal {_fuse_cfg['margin_a']} A, faser {battery_cfg['phases']}, nätmodell: ström {[round(x, 1) for x in fuse_model._last]} "
                  f"filtrerad {[round(x, 1) for x in fuse_model.filtered_a()]} återhämtning {fuse_model.in_recovery()}, "
                  f"reserverat {_ramp.pending_a('battery'):.1f} A, lastsida {'-' if _lm is None else round(_lm)} W")
        except Exception as _de:
            print(f"🔋 Batteriprov, litet säkringsutrymme ({intent}): tak {cap:.0f} W (diagnos misslyckades: {_de})")
    return cap


def _bpt_pause_ev(wait_s):
    """Sätter laddande bilar till 0 A medan batteriet provas och väntar (högst wait_s) tills strömmen försvunnit. True om något pausades."""
    paused = []
    for cid, drv in list(_system_test_ctx()["chargers"].items()):
        if _gr_charger_blocked(cid):      # #930: Tibber-ägd bil pausas aldrig av oss
            continue
        try:
            if float((drv["driver"].read_state() or {}).get("current_a") or 0) >= 1.5:
                drv["driver"].set_limit_a(0, reason="batteriprov")
                paused.append(drv["driver"])
        except Exception as _pe:
            print(f"⚠️ Batteriprov: kunde inte pausa laddbox {cid}: {_pe}")
    t0 = time.time()
    while paused and time.time() - t0 < wait_s:
        time.sleep(5)
        try:
            if all(float((d.read_state() or {}).get("current_a") or 0) < 1.5 for d in paused):
                break
        except Exception:
            break
    return bool(paused)


def _bpt_resume_ev():
    last_sent_ev_limit.clear()         # motorn skickar bilarnas gränser på nytt i nästa varv
    _ev_limit_pending.clear()


def _bpt_ctx():
    base = _system_test_ctx()["battery"]
    return None if base is None else {"driver": base["driver"], "cfg": base["cfg"], "apply": base["apply"], "cap": _bpt_cap,
                                      "pause_ev": _bpt_pause_ev, "resume_ev": _bpt_resume_ev}


def _on_sigterm(signum, frame):
    # docker stop / Watchtower-uppdatering: släpp batteriet innan vi går ner, så det aldrig
    # blir kvar i "ladda ur" eller "håll" utan att någon styr det (FTW:s dead-man-princip).
    _battery_to_auto("motorn stängs av")
    # En exportgräns EnergyWizard satt (minuspris) släpps också, så solen inte står strypt om motorn inte kommer
    # tillbaka (robusthetsgenomgången 2026-12-18). Laddboxar och spabad lämnas: en laddbox på 0 A eller full ström,
    # eller ett spabad ur Eco, kan vara fel för huset utan motorn - deras senaste läge är det säkraste.
    try:
        if last_sent_solar_limit is not None and float(last_sent_solar_limit) < 100:
            solar_driver.set_export_limit_pct(100)
            print("☀️ Motorn stängs av: släpper solens exportgräns till 100 %.")
    except Exception:
        pass
    if hasattr(battery_driver, 'close'):
        try:
            battery_driver.close()
        except Exception:
            pass
    # Egen omstart för ny konfiguration: egen kod, så tillägget startar om motorn i stället för att stängas (#1085).
    raise SystemExit(config_watch.RESTART_EXIT_CODE if config_watch.restart_requested else 0)


signal.signal(signal.SIGTERM, _on_sigterm)
config_watch.start(HOUSE_CONFIG_PATH)   # ny house_config.yaml -> omstart som läser in den
import snapshot_status
snapshot_status.start()               # diagnostics only; never waits for storage or database
# ny anslutning till HA från startguiden -> omstart (andra inställningar läses utan omstart)
config_watch.start(_ew_settings.PATH, signature=lambda _p: (_ew_settings.get("ha_url"), _ew_settings.get("ha_token")) if _ew_settings.get("ha_url") else None)
_battery_to_auto("uppstart")
print(f"🔋 Batteri: läge '{battery_cfg['control']}', styrbara lägen {sorted(battery_driver.supported_intents()) or '-'}")
homeassistant.configure_power_meter(house_config.power_meter_entities(house_cfg))
# #900: mätareditorns val (webben) gäller utan omkörning av guiden. Huvudmätaren
# byter nettoeffektgivare, fasströmmar etc. ur house_config behålls.
try:
    import pump_meter as _pump_meter
    _meter_editor_main = [_pump_meter.main_entity(_pump_meter.load(house_cfg))]
    if _meter_editor_main[0]:
        homeassistant.configure_power_meter(
            {**house_config.power_meter_entities(house_cfg), "power_w": _meter_editor_main[0]})
except Exception as _me:
    _meter_editor_main = [None]
    print(f"⚠️ Mätareditorn kunde inte läsas: {_me}")
# #900/#1121: overifierad pump (F730/F370-preset) styrs skarpt först efter
# ägarens bekräftelse. Bekräftelsen överlever omstart/uppdatering så länge
# pumpen (preset/entiteter) är densamma; annars skuggläge tills ny bekräftelse.
try:
    import pump_shadow as _pump_shadow
    _hp_cfg = house_cfg.get("heat_pump") or {}
    if _pump_shadow.applies(_hp_cfg):
        homeassistant.update_states()
        _off_ent = (_hp_cfg.get("entities") or {}).get("curve_offset")
        _pump_shadow.reset_on_start(
            _hp_cfg,
            read_offset=(lambda: homeassistant._get_numeric_state(_off_ent)) if _off_ent else None)
except Exception as _pe:
    print(f"⚠️ Pumpens skuggläge kunde inte kontrolleras: {_pe}")
# Valfri andra mätpunkt (lastsidan): load_meter.entities.current_l1..3 + fuse.load_side_a i house_config.yaml.
# Utan båda är beteendet exakt som förut.
_load_cfg = house_cfg.get("load_meter") or {}
homeassistant.configure_load_meter(_load_cfg.get("entities"))
LOAD_FUSE_A = float((house_cfg.get("fuse") or {}).get("load_side_a") or 0)
LOAD_GUARD = LOAD_FUSE_A > 0 and all(homeassistant.LOAD_METER.get(_k) for _k in ("current_l1", "current_l2", "current_l3"))
if _load_cfg or LOAD_FUSE_A:
    if LOAD_GUARD:
        print(f"🛡️ Säkringsskydd: lastsidans mätpunkt aktiv (säkring {LOAD_FUSE_A:g} A) - nät- och lastsida räknas var för sig, lägsta taket gäller.")
    else:
        print("⚠️ Lastsidans mätpunkt är bara delvis konfigurerad (kräver load_meter.entities.current_l1..3 OCH fuse.load_side_a) - ignoreras.")
car_ids = [c.id for c in car_drivers]
CAR_SPECS = house_config.car_specs(house_cfg)
# Inlärda faser/maxström per bil (ev_limits.py) - bara där installationen inte själv anger dem
_EV_EXPLICIT = {ev["id"]: {"phases": "phases" in (ev.get("charger") or {}), "max_a": "max_a" in (ev.get("charger") or {})}
                for ev in (house_cfg.get("evs") or []) if ev.get("id")}
_ev_learn = ev_limits.LimitLearner(_ew_settings.get("learned_ev"))
_EV_BY_ID = {ev["id"]: ev for ev in (house_cfg.get("evs") or []) if ev.get("id")}   # bilarna ur installationen per id
_last_ready_sig = [None]
for _c, _chg in _ev_learn.apply(CAR_SPECS, _EV_EXPLICIT).items():
    print(f"🚗 {CAR_SPECS[_c]['name']}: inlärt av laddningarna {_chg} (installationen anger inte detta)")
_ev_learn_saved = {"at": time.time(), "sig": str(_ev_learn.data)}
for _ev in house_cfg.get("evs") or []:     # evs[].charge_block: single | split (standard split) - se ev_block.py
    if _ev.get("id") in CAR_SPECS:
        CAR_SPECS[_ev["id"]]["charge_block"] = str(_ev.get("charge_block") or "split").lower()
settings.set_fuse_size_from_house_config(house_cfg)   # fuse.main_fuse_a i installationen -> inställningen (#129)
settings.set_comfort_band_from_house_config(house_cfg)   # heat_pump.indoor_min/max -> komfortbandet, taket >= billigt+1 (#884)
# Namnet i HA-sensorn sensor.smartbox_<namn>_batteri: evs[].ha_name, annars bilens id
CAR_HA_NAME = {ev["id"]: re.sub(r"[^a-z0-9_]", "_", str(ev.get("ha_name") or ev["id"]).lower())
               for ev in house_cfg.get("evs", []) or [] if ev.get("id")}   # {bil: {name, max_a, phases}} - laddboxens faser ("1"/"3"/"auto") och maxström
ev_allocations = {physical_id: None for physical_id in physical_charger_drivers}
print(f"✅ house_config.yaml: {len(car_drivers)} bil(ar) ({car_ids}), värmepump={type(heat_pump_driver).__name__}, "
      f"sol={type(solar_driver).__name__}, spa={type(spa_driver).__name__}, laddare={list(physical_charger_drivers.keys())}")

telemetry.send_driver_snapshot(house_cfg)  # obligatorisk telemetri, se telemetry.py och README
import i18n_py
i18n_py.install_print()                  # tilläggsloggen på installationens språk (före loggens och telemetrins krokar)
ew_journal.install("motor")              # installationens logg: allt som skrivs ut, i husets databas (ew_journal.py)
telemetry.install_error_hook(house_cfg)    # "❌"-fel -> modul.funktion + feltyp (aldrig texten), se telemetry.py

# Ny installation (house_config.yaml fortfarande i princip tomt) → EN envägs-notis i HA:s
# eget notisfält (persistent_notification, ligger kvar tills användaren kryssar bort den -
# ingen hourly-timer, ingen ny kanal att hålla koll på) som pekar mot entitetsväljaren.
# Länken härleds från HA:s EGEN internal_url/external_url (redan korrekt ifylld av
# användaren) - vi kan inte pålitligt gissa värdens LAN-IP inifrån en bridge-container.
if not car_drivers and isinstance(heat_pump_driver, house_config.NullHeatPumpDriver) \
        and isinstance(solar_driver, house_config.NullSolarDriver) and isinstance(spa_driver, house_config.NullSpaDriver):
    ha_url = homeassistant.get_own_base_url(retries=3)       # HA kan starta om samtidigt (#434)
    if ha_url:
        parts = urlsplit(ha_url)
        # webdashboard terminerar ingen egen TLS (bekräftat: bara vanlig uvicorn-HTTP på
        # 8503) - tvinga http:// oavsett HA:s eget schema, annars blir länken trasig.
        dashboard_url = urlunsplit(("http", f"{parts.hostname}:8503", "", "", ""))
        # #271: notisen går inte genom webbläsarens översättare. Länken byts mot URL före
        # uppslagning, annars hamnar värdens siffror i ordliste-nyckeln.
        _lang = i18n_py.language()
        _title = "EnergyWizard: slutför installationen"
        _msg = ("Inget hittat än i din house_config.yaml. Gå till [entitetsväljaren](URL) "
                "för att hitta din värmepump, bilar, solceller m.m. automatiskt.")
        homeassistant.send_persistent_notification(
            "energywizard_setup",
            "🔆 " + i18n_py.tr(_title, _lang),
            i18n_py.tr(_msg, _lang).replace("URL", dashboard_url),
        )
        print(f"🔆 Ny installation upptäckt - skickade en påminnelse till HA:s notisfält ({dashboard_url}).")
    else:
        print("⚠️ Ny installation upptäckt, men kunde inte läsa HA:s internal_url/external_url för att skicka en påminnelse.")

# ============================================================
# 🚀 UPPSTARTSKONTROLL
# ============================================================
print("🤖 Kontrollerar initialt tillstånd för värmepumpen...")
if heat_pump_driver.reset_curve_offset():          # Matter-lagret: en förskjutning från före omstarten ska aldrig ligga kvar
    print("✅ Värmekurvans förskjutning nollställd vid start.")
initial_pump_data = heat_pump_driver.read_sensors()
if initial_pump_data:
    if initial_pump_data.get("operating_mode") == 0:
        print("🚨 UPPSTARTSKONTROLL: Pumpen är i läge 0 (Av). Tvingar omedelbart till 1 (Auto)!")
        notifier.send_emil("🚨 Värmepump i läge 0!", "EnergyWizard upptäckte att pumpen var avstängd vid uppstart. Tvingar igång den till Auto.")
        heat_pump_driver.set_operating_mode(1)
        logger.set_override("pump_operating_mode", "auto")
    else:
        print(f"✅ UPPSTARTSKONTROLL: Pumpen är i läge {initial_pump_data.get('operating_mode')} (OK).")
else:
    print("⚠️ UPPSTARTSKONTROLL: Kunde inte läsa värmepumpen vid uppstart.")

if HAS_SPA:                                   # #156: inget spabad -> ingen spa-rad eller -anrop
    print("🤖 Säkerställer att spabadets smartplug (Shelly) är påslagen...")
    spa_driver.set_plug_power(True)

# Tillståndsvariabler
last_minute          = None
last_quarter         = None
last_weather_update  = None
current_mode         = "EXPENSIVE"
current_decision     = "Startar..."
current_decision_items = []
current_chosen_water = decisions.WATER_OFF
current_chosen_temp  = 200
indoor_temp          = None  # FIX: för-initieras så pumpen offline vid uppstart inte ger NameError
# FIX: borttagna döda variabler last_kwh, solar_water, solar_heat (skrevs aldrig om/lästes aldrig)

last_sent_temp           = None
# #1047: Thermia Sigrins komfortratt vrids högst ~12 gånger per dygn.
_pump_write_guard        = pump_write_guard.PumpWriteGuard(
    max_writes_per_day=12 if (house_cfg.get('heat_pump') or {}).get('preset') == 'thermia_sigrin' else None)
last_sent_water          = None
water_sp = water_setpoints.WaterSetpoints()
_hot_water_monitor = hot_water_monitor.Monitor()
_hot_water_runtime = hot_water_runtime.Runtime()
_space_heat = nibe_space_heating.Control(
    (house_cfg.get('heat_pump') or {}).get('nibe_space_heating'),
    load=lambda: _ew_settings.get('nibe_space_heating_last_command'),
    save=lambda command: _ew_settings.update(nibe_space_heating_last_command=command),
)
_hot_water_status = hot_water_status.Publisher()
_smart_plug_status = smart_plug_status.Publisher()
_battery_shadow_monitor = battery_shadow.Monitor()
last_sent_spa_target     = None
last_sent_spa_eco        = None
last_spa_send_at         = None   # stryper omskick av samma spa-mål (spam-skydd)
last_sent_operating_mode = None
last_pump_operating_mode = None

# --- NOTIS-TILLSTÅND ---
last_morning_notify_date = None
APPLIANCE_ON_W   = 50
APPLIANCE_MIN_RUNTIME_MIN = 10
appliance_active_since = {}

last_price_state = "normal"
last_price_fallback_notify_date = None  # dedup: max en fallback-notis per dygn
DISK_WARN_PCT        = 80
last_disk_check_date = None
last_pump_alarm_code  = None
last_solar_error_sent = False
last_spa_reached     = True
last_ev_status       = {}          # bil -> laddboxens senaste status (för "laddningen startade"-aviseringen)
last_appliance_running = {}   # hushållsmaskin -> körde den förra varvet (appliances i installationen)
# Säkerhetslarm för kallt inne (auto-värme kan vara avstängd i manuellt pumpläge)
INDOOR_COLD_ALERT_C  = 18.0
indoor_cold_alerted  = False
# Kallt inne räknas först efter 30 min i följd (sustained.py): ingen notis eller tvångsvärme för en vädring
import sustained
_cold_alert_watch = sustained.Sustained()
_cold_gpm_watch = sustained.Sustained()
last_sent_solar_limit = None
last_solar_write_at = None   # när exportgränsen senast skrevs (solar_write_guard.py)
last_solar_notified_state = False
solar_limit_debounce_counter = 0 
last_solar_notify_time = None
# FIX: init till dagens datum så midnattsreset av spa-tvångsvärme INTE triggas direkt vid uppstart
last_midnight_reset_date = datetime.now(_local_tz()).date()
last_spa_open_alert_time = None
spa_reboot_stage = 0
spa_offline_since = None
last_pump_zero_notify_time = None
last_peak_shaving_notify_time = None
last_valid_ha_temp_time = datetime.now(_local_tz())
_climate_hold = {}                 # håll bilen varm efter sluttiden: tillstånd per bil (#598)
last_valid_ha_temp = None          # senaste innetemp ur rumsgivarna (indoor_hold.py)

# Senast kända batterinivå per bil. En sovande bil ger 'unknown' i HA (och HA glömmer värdet vid omstart),
# men bilen har samma nivå tills den körs/laddas. Värdet sparas i sensor_log (tesla_soc/nissan_soc + *_soc_stale)
# och läses tillbaka vid start. Används max CAR_SOC_MAX_AGE_H timmar.
CAR_SOC_MAX_AGE_H = 48
_soc_mem = _dd(lambda: (None, None)); _soc_mem.update({"loaded": False})   # bil -> (värde, tid); "<bil>_wake"/"<bil>_poll" -> tid   # (värde, tid för senaste LIVE-värde)
# Stalled-charging-vakt (2026-10-30): om ström beordras men laddaren inte faktiskt drar ström,
# är "status" fastnad på ett ord turn_on-villkoret inte känner igen. Mäter verklig ström istället.
_ev_stall = {}                  # bil -> ev_stall.StallWatch (8 min till första turn_on, sedan var 15:e, larm vid 25)
EV_STALL_CURRENT_A = 2.0        # under detta anses laddaren inte dra ström alls
# Morgongolv-larm (2026-10-30): varnar Emil i god tid om en bil riskerar missa 50%-golvet kl 06,
# istället för att han upptäcker det när han redan sitter i bilen. Larmar max en gång/dag/bil.
_morning_floor_alerted = _dd(lambda: None)
MORNING_FLOOR_WARN_MIN = 90     # varna när så här många minuter (eller färre) kvar till 06 och fortfarande under golvet
# Missat morgonmål (2026-11-12): samla varför under natten, larma EN gång efter deadline om SoC fortfarande under målet.
_ev_need_watch = _dd(lambda: {
    "zero_order_min": 0.0, "stall_min": 0.0, "last_ordered": 0.0,
    "last_power": 0.0, "last_status": None, "sibling_power": False,
})
_missed_charge_alerted = _dd(lambda: None)
_EV_NEED_LOOP_MIN = 1.0  # main-loopen är ~1 min; används för att ackumulera minuter
# Kalibrerad kurva: (framledning °C, pumpens el W). Medianer per framledningsintervall från 60 nätter (sol ~0),
# 1687 minuter med kompressorn på: husets last minus elbil, spa och grundlast (657 W).
_PUMP_EL_CURVE = [(25.0, 2000.0), (32.5, 2480.0), (37.5, 2655.0), (42.5, 2865.0), (50.0, 3460.0), (60.0, 4180.0)]

def _estimate_pump_el_w(forward_c):
    """Värmepumpens elförbrukning (W) när kompressorn går, uppskattad från framledningstemperaturen (mjuksensor).
    Värmepumpens Husdata-modul har ingen elmätare (register 38/39 = 0), så effekten kan inte läsas direkt.
    Interpolerar linjärt mellan kalibreringspunkterna. Medianfel ~140 W mot tidigare hårdkodade 2200 W (~450 W, bias -350 W)."""
    if forward_c is None:
        return 2700.0
    pts = _PUMP_EL_CURVE
    if forward_c <= pts[0][0]:
        return pts[0][1]
    if forward_c >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= forward_c <= x1:
            return round(y0 + (y1 - y0) * (forward_c - x0) / (x1 - x0), 0)
    return 2700.0

_ftw_sig = None


def _publish_ftw_status():
    """Skriver FTW-enheternas läge till inställningsfilen (webben läser den) - bara när läget ändrats."""
    global _ftw_sig
    try:
        from drivers import ftw_device
        st = ftw_device.status()
        sig = str([(s["driver"], s["ok"], s["has"], (s["error"] or "").split(":")[0],
                    bool(s.get("calibrating"))) for s in st])
        if sig != _ftw_sig:
            _ftw_sig = sig
            _ew_settings.update(ftw_status=st or None)
    except Exception as e:
        print(f"ℹ️ FTW-status kunde inte sparas: {e}")


_pv_hist = []   # de senaste minutvärdena för solproduktion (för att upptäcka fastfrusna solvärden)
_meter_freeze = health.MeterFreeze()   # upptäcker en nätmätare (Tibber) som står still på samma värden (falsk 'oförklarad last')
_sensor_watch = health.SensorWatch(grace_min=30)   # varnar när en sensor som fungerat tystnat >30 min
_link_watch = health.LinkWatch(min_outage_min=5)   # sammanfattar HA-avbrott >5 min när HA är tillbaka
SENSOR_LABELS = homeassistant.indoor_sensor_labels()   # användarens valda innegivare (uppdateras varje varv)

def _seed_sensor_watch():
    """Läser när varje sensor senast rapporterade (databasen) så att en redan död sensor varnar direkt efter start."""
    try:
        from sqlalchemy import text as _sqltext
        from database_engine import engine as _engine
        with _engine.connect() as _c:
            for _col, _name in (("temp_matter_1", "matter_1"), ("temp_matter_2", "matter_2"), ("temp_matter_3", "matter_3"), ("temp_esp", "esp")):
                _r = _c.execute(_sqltext(f"SELECT max(timestamp) FROM sensor_log WHERE {_col} IS NOT NULL AND timestamp > now() - interval '3 days'")).fetchone()
                if _r and _r[0]:
                    _sensor_watch.seed(_name, _r[0])
    except Exception as _e:
        print(f"⚠️ Kunde inte initiera sensorövervakning: {_e}")

TESLA_WAKE_MIN_INTERVAL_H = 6   # väck en inkopplad Tesla med gammalt batterivärde högst så här ofta

def _load_last_known_soc():
    """Läser senaste LIVE-värdet (stale=0) per bil från databasen. Körs en gång efter att logger skapat kolumnerna."""
    try:
        from sqlalchemy import text as _sqltext
        from database_engine import engine as _engine
        for _car in car_ids:
            _soc_col = car_log.car_log_column(_car, "soc")
            _stale_col = car_log.car_log_column(_car, "soc_stale")
            if not _soc_col or not _stale_col:
                continue
            try:                                      # en bil vars kolumner inte finns än ska inte stoppa de andra
                with _engine.connect() as _c:
                    _row = _c.execute(_sqltext(
                        f"SELECT {_soc_col}, timestamp FROM sensor_log WHERE {_soc_col} IS NOT NULL "
                        f"AND COALESCE({_stale_col}, 0) = 0 ORDER BY timestamp DESC LIMIT 1")).fetchone()
                if _row and _row[0] is not None:
                    _soc_mem[_car] = (float(_row[0]), _row[1])
            except Exception:
                pass
        _soc_mem["loaded"] = True
        print("🔋 Senast kända batterinivåer inlästa: " + ", ".join(f"{CAR_SPECS.get(c, {}).get('name', c)} {_soc_mem[c][0]} %" for c in car_ids))
    except Exception as _e:
        print(f"⚠️ Kunde inte läsa senast kända batterinivåer: {_e}")

_last_logged_charger_status = _dd(lambda: None)

def _log_charger_status_if_changed(car_id, charger_data):
    """Loggar laddarens råa status varje gång den ändras (inte varje loop), så vi kan se
    exakt vilket statusord som gäller när laddningen fastnar - annars osynligt (main.py 2026-10-30)."""
    status = charger_data.get("status") if charger_data else None
    if status != _last_logged_charger_status.get(car_id):
        print(f"🔌 {car_id.capitalize()}-laddare: status = {status!r}")
        _last_logged_charger_status[car_id] = status

import ev_hold as _ev_hold_mod
import ev_missed as _ev_missed_mod
import ev_stop as _ev_stop_mod   # #802: senaste laddstoppets skäl / varför bilen väntar
import ev_restart as _ev_restart_mod   # #1274: minsta tid mellan laddstopp och ny start
import ev_completed as _ev_completed_mod   # completed-bevis över omstart (Anton: full Kia utan SOC planerades om)
import ev_stall as _ev_stall_mod           # stall-vaktens backoff/larm (Anton: 58 turn_on på en natt, larmet nåddes aldrig)
_goal_risk_alerted = {}   # #390: bil -> mål (klar-tid) som det redan aviserats om
import ev_in_meter
_EV_METER = {"in": None, "at": 0.0}
try:
    import ew_settings as _ews0
    _EV_METER["in"] = _ews0.get("ev_in_meter")
except Exception:
    pass
import control_journal
import shadow
import pump_shadow   # #1121: simulerad pumpskrivning (obekräftad overifierad pump) får inte blockera den riktiga

try:                                  # ett avbrutet systemtest (omstart mitt i) lämnar inte batteriet i ett provläge
    system_test.recover(_system_test_ctx(), _ew_settings, shadow)
except Exception as _ste:
    print(f"⚠️ Systemtest: {_ste}")
_journal: list = []
_ev_hold = _ev_hold_mod.HoldWatch()
_ev_hold_now: dict = {}
_ev_hold_state = {"stored": None}
_ev_stop = _ev_stop_mod.StopWatch()
_ev_restart = _ev_restart_mod.RestartHold()
_ev_restart_logged = set()


def _charger_data_age_min(car_id, now_dt):
    """Ålder på laddboxens data i HA (pilotdata, #802): status + online-puls
    (ev_stop.data_age_min - en oförändrad status hos en full bil är inte
    gammal data när laddboxen rapporterar online färskt). None när det
    inte går att veta. Gammal data markeras, visas inte som aktuell."""
    try:
        ents = (((_EV_BY_ID.get(car_id) or {}).get("charger") or {}).get("entities") or {})
        return _ev_stop_mod.data_age_min(
            homeassistant._states_cache.get(ents.get("status")) or {},
            homeassistant._states_cache.get(ents.get("online")) or {},
            now_dt,
            extra_raws=[homeassistant._states_cache.get(e) or {}
                        for k, e in ents.items() if k not in ("status", "online") and e])
    except Exception:
        return None
_EV_NAMES = {ev.get("id"): ev.get("name") or str(ev.get("id")).capitalize() for ev in (house_cfg.get("evs") or []) if ev.get("id")}


def _check_ev_stall(car_id, amps, charger_data, charger_id, phase_switch_active, now_dt):
    """Stalled-charging-vakt: om vi beordrat ström men laddaren mätbart inte drar någon,
    tvingar vi fram ett nytt turn_on oavsett status-ord (se 2026-10-30, Leaf-incidenten natt
    28/29 okt då bilen stod still hela natten trots 'Laddar enligt schema' i loggen).
    En bil laddboxen redan sagt completed om tvingas aldrig: den är full, inte fastnad."""
    watch = _ev_stall.setdefault(car_id, _ev_stall_mod.StallWatch())
    if amps <= 0 or phase_switch_active or (charger_data or {}).get("status") == "completed" \
            or ev_connection_state.get(car_id, {}).get('charge_completed'):
        watch.reset()
        return
    actual_a = charger_data.get("current_a") if charger_data else None
    if actual_a is not None and actual_a >= EV_STALL_CURRENT_A:
        watch.reset()
        return
    # Backoff + larm i ev_stall.py: första turn_on efter 8 min, sedan var
    # 15:e minut, larm en gång vid 25 min sammanlagt. Förut nollställdes
    # klockan vid varje försök: turn_on var ~9:e minut hela natten mot
    # Antons fulla Kia och 25-minuterslarmet nåddes aldrig.
    retry, alert = watch.check(now_dt.timestamp())
    stalled_min = watch.stalled_min(now_dt.timestamp())
    status = charger_data.get("status") if charger_data else None
    if retry:
        print(f"⚠️ {car_id.capitalize()}: {amps}A beordrat men laddaren drar ~0A i {stalled_min:.0f} min (status={status!r}). Tvingar turn_on igen.")
        charger_turn_on(charger_id)
    if alert:
        notifier.send_emil(
            f"⚠️ {car_id.capitalize()} laddar inte",
            f"{amps}A beordrat i {stalled_min:.0f} minuter men laddaren drar ingen ström "
            f"(status: {status}). Bilen kan vara full om SOC saknas. EnergyWizard försöker starta om laddningen med längre mellanrum, men kolla kabeln/laddaren.",
            {"tag": f"ev_stall_{car_id}"},
            key="elbil",
        )


_ev_unpaused = {}
EV_UNPAUSED_CURRENT_A = 1.5
EV_UNPAUSED_RETRY_MIN = 2.0


def _check_ev_unpaused(car_id, amps, charger_data, charger_id, phase_switch_active, now_dt):
    """Paus-vakt (#860): om vi beordrat paus (0 A) men laddaren ändå fortsätter dra ström
    ('Laddade trots paus'), skickas ett nytt stoppkommando (0 A) efter 2 min istället för
    att bilen fortsätter ladda på dyra timmar."""
    if amps > 0 or phase_switch_active:
        _ev_unpaused[car_id] = None
        return False
    # #1123: utan uppmätt laddström rapporterar generiska drivrutinen den
    # inställda gränsen som current_a (current_is_limit) - den säger inget
    # om bilen drar ström. Zaptec pausad med gräns 16 A och 0 W fick då
    # "drar 16.0A"-larm och nytt stoppkommando om och om igen. Uppmätt
    # effekt avgör när strömmen bara är en gräns; saknas effekt med går
    # det inte att bevisa att bilen laddar, så vakten larmar inte.
    if charger_data and charger_data.get("current_is_limit"):
        power_kw = charger_data.get("power_kw")
        if power_kw is None or power_kw * 1000.0 < EV_UNPAUSED_CURRENT_A * 230.0:
            _ev_unpaused[car_id] = None
            return False
        actual_a = power_kw * 1000.0 / 230.0
    else:
        actual_a = charger_data.get("current_a") if charger_data else None
        if actual_a is None or actual_a < EV_UNPAUSED_CURRENT_A:
            _ev_unpaused[car_id] = None
            return False
    since = _ev_unpaused.get(car_id)
    if since is None:
        _ev_unpaused[car_id] = now_dt
        return False
    unpaused_min = (now_dt - since).total_seconds() / 60.0
    if unpaused_min >= EV_UNPAUSED_RETRY_MIN:
        status = charger_data.get("status") if charger_data else None
        print(f"⚠️ {car_id.capitalize()}: Paus (0A) beordrad men laddaren drar {actual_a:.1f}A i {unpaused_min:.0f} min (status={status!r}). Skickar nytt stoppkommando (0A).")
        charger_set_limit(charger_id, 0, reason="paus-omförsök")
        _ev_unpaused[car_id] = now_dt
        return True
    return False

def _solar_yield(actions, avg_net_w, battery_w):
    """#430: namnet på en last som står före husbatteriet i ordningen för överskott och vill ha det (går redan, eller kan
    starta på överskottet inklusive det batteriet laddar med just nu), annars None. Batteriet vilar då. En högre last som
    redan går blockerar också: annars balanserar batteriet och lasten mot varandra om samma överskott."""
    try:
        import solar_order
        order, info = actions.get("solar_order"), actions.get("solar_info") or {}
        potential = max(0.0, -float(avg_net_w or 0.0)) + max(0.0, float(battery_w or 0.0))
        o = solar_order.normalize(order)
        for h in o[:o.index("battery")]:
            i = info.get(h) or {}
            if i.get("wants") and (i.get("active") or potential >= float(i.get("min_w") or 0)):
                return solar_order.NAMES[h].lower()
    except Exception:
        pass
    return None


def _car_floor(car_id):
    """Bilens morgongolv (#426): inställt per bil, 0 när det är avstängt eller bilen bara laddar på sol (#427)."""
    try:
        r = ev_rules.get(car_id)
        return 0.0 if not r["grid"] else float(r["floor_soc"])
    except Exception:
        return float(decisions.MORNING_MIN_SOC)


def _check_morning_floor(car_id, soc, plugged_in, now_dt):
    """Oberoende larm-vakt: varnar Emil i god tid om en bil ser ut att missa 50%-golvet kl 06,
    istället för att han upptäcker det när han redan sitter i bilen (Leaf-incidenten natt 28/29 okt).
    Tar INTE över styrningen själv - planeraren (decisions.py) och stalled-vakten sköter det;
    detta är enbart ett larm om de ändå inte räcker."""
    _f = _car_floor(car_id)
    if soc is None or not plugged_in or _f <= 0 or soc >= _f:
        return
    floor_today = now_dt.replace(hour=decisions.MORNING_HOUR, minute=0, second=0, microsecond=0)
    if now_dt >= floor_today:
        floor_today += timedelta(days=1)
    minutes_left = (floor_today - now_dt).total_seconds() / 60.0
    if minutes_left > MORNING_FLOOR_WARN_MIN:
        return
    today_key = floor_today.date()
    if _morning_floor_alerted.get(car_id) == today_key:
        return
    _morning_floor_alerted[car_id] = today_key
    print(f"🚨 Morgongolv-vakt: {car_id} på {soc:.0f}%, {minutes_left:.0f} min kvar till golvet ({_f:.0f}% kl {decisions.MORNING_HOUR:02d}:00). Larmar.")
    notifier.send_emil(
        f"🚨 {car_id.capitalize()} riskerar missa {_f:.0f}%-golvet kl 06",
        f"{soc:.0f}% nu, {minutes_left:.0f} min kvar till 06:00. Planen ska tvinga full ström, men kolla gärna att kabeln sitter i och att laddaren faktiskt drar ström.",
        {"tag": f"morning_floor_{car_id}"},
        key="elbil",
    )

def _track_ev_need(car_id, soc, ordered_a, charger_data, sibling_charging, now_dt):
    """Ackumulera varför en bil under morgonmålet inte får ström - underlag till missad-laddning-notisen."""
    _f = _car_floor(car_id)
    if soc is None or _f <= 0 or soc >= _f:
        _ev_need_watch[car_id] = {
            "zero_order_min": 0.0, "stall_min": 0.0, "last_ordered": 0.0,
            "last_power": 0.0, "last_status": None, "sibling_power": False,
        }
        return
    w = _ev_need_watch[car_id]
    power = float((charger_data or {}).get("power_kw") or 0.0)
    status = (charger_data or {}).get("status")
    ordered = float(ordered_a or 0)
    w["last_ordered"] = ordered
    w["last_power"] = power
    w["last_status"] = status
    if sibling_charging:
        w["sibling_power"] = True
    if ordered < 6:
        w["zero_order_min"] = float(w.get("zero_order_min") or 0) + _EV_NEED_LOOP_MIN
    elif power < 0.3:
        w["stall_min"] = float(w.get("stall_min") or 0) + _EV_NEED_LOOP_MIN

def _check_missed_charge(car_id, soc, plugged_in, now_dt):
    """Efter morgondeadline: en notis med ORSAK om bilen fortfarande är under 50 % (Leaf 11/12 nov)."""
    deadline = now_dt.replace(hour=decisions.MORNING_HOUR, minute=0, second=0, microsecond=0)
    # Före kl 06 gäller dagens deadline senare i natt; efter 06 samma morgon.
    if now_dt < deadline:
        return
    _f = _car_floor(car_id)
    if _f <= 0:
        return
    if not _ev_missed_mod.due_missed_alert(
        soc=soc, target_soc=_f, plugged_in=plugged_in,
        now=now_dt, deadline=deadline, already_key=_missed_charge_alerted.get(car_id),
    ):
        return
    _missed_charge_alerted[car_id] = deadline
    w = _ev_need_watch.get(car_id) or {}
    sibling = next((n for c, n in _EV_NAMES.items() if c != car_id), None)
    why = _ev_missed_mod.explain(
        soc=soc, target_soc=_f,
        ordered_a=float(w.get("last_ordered") or 0),
        power_kw=float(w.get("last_power") or 0),
        status=w.get("last_status"),
        minutes_zero_order=float(w.get("zero_order_min") or 0),
        minutes_stalled=float(w.get("stall_min") or 0),
        sibling_name=sibling,
        sibling_got_power=bool(w.get("sibling_power")),
        charger_note=(globals().get("all_overrides") or {}).get(f"{car_id}_limit_note") or None,
    )
    name = _EV_NAMES.get(car_id, car_id.capitalize())
    print(f"🚨 Missad laddning: {car_id} under morgonmålet. {why}")
    notifier.send_emil(
        f"🚨 {name} laddades inte klart inatt",
        why,
        {"tag": f"ev_missed_{car_id}_{deadline.date()}"},
        key="elbil",
    )

def _remember_soc(car, data, now_dt):
    """Ersätter saknad SOC (unknown) med senast kända värde. Returnerar True om värdet är föråldrat/ersatt."""
    if data is None:
        return False
    # #800: implausibel SOC (255 %, -1, NaN) är saknad data, inte ett laddmål -
    # den faller tillbaka på senast kända värde som en utebliven läsning.
    live = reading.percent(data.get("soc"), f"bilens laddnivå ({car})")
    data["soc"] = live
    if live is not None:
        _soc_mem[car] = (live, now_dt)
        return False
    if data.get("soc_suspect"):
        # Planner-lärdom 1: målladdning/alltid-100 är okänd laddnivå.
        # Senast kända värde kan vara just målladdningens 100 % och får
        # aldrig fylla i — då tror planeraren bilen är full igen.
        _soc_mem[car] = (None, None)
        return False
    val, ts = _soc_mem[car]
    if val is not None and ts is not None and (now_dt - ts) < timedelta(hours=CAR_SOC_MAX_AGE_H):
        data["soc"] = val
        return True
    return False
last_ev_plan_time = None
pump_offline_since = None
last_pump_offline_notify_time = None
last_anomaly_notify_time = None
last_spa_schedule_eval_time = None
last_away_recovery_notified = None
_away_latch = away_recovery.Latch()
_away_ramp_target = None
_away_home_done_for = None   # hemkomst redan hanterad för detta datum (skugga skriver inget, så minnet stoppar upprepning)
ha_temp_alert_sent = False
last_solar_modbus_error_notified = False
last_house_neg_warn = None
solar_modbus_offline_since = None
# FIX: väder-watchdog – räknar misslyckade SMHI-hämtningar och dedupar notisen
weather_update_fail_count = 0
weather_update_alerted = False
last_spa_ready_notify_time = None
pump_zero_read_count = 0
_cached_outdoor_avg_5d = None  # okänt tills mätt, aldrig svensk vår
_cached_outdoor_avg_time = None
last_summer_switch_notify = None  # strypning av sommarläge-notiser
last_spa_safety_notify = None     # strypning av spa-säkerhetsnotiser
last_unexplained_start = None     # oförklarad last: när den började överstiga tröskeln
_appliance_estimators = {}        # energiräknare -> EnergyPowerEstimator (Miele m.fl.)
last_unexplained_notify = None    # strypning av oförklarad-last-notiser
last_spa_solar_boost_active = False
last_spa_boost_start_time = None
last_spa_boost_stop_time = None
spa_solar_boost_grace_counter = 0
spa_should_heat_now = False

_ramp = ramp_budget.RampBudget()   # #399: bil och husbatteri delar säkringens utrymme vid ökningar


def _plan_grid_limit_kw():
    """Huvudsäkringens tak i kW för batteriplanen (jämnt fördelad last): (säkring - marginal) x 230 V x antal faser, med fasantalet från
    batteriinställningen (samma som säkringsskyddet använder, 3 om inget annat sägs). None om säkringen inte är känd - planen räknar då som förut."""
    try:
        amps = float(_fuse_cfg["fuse_a"]) - max(0.0, float(_fuse_cfg["margin_a"] or 0.0))
        phases = int(battery_cfg.get("phases") or 3)
    except (TypeError, ValueError):
        return None
    return amps * 230.0 * phases / 1000.0 if amps > 0 and phases in (1, 2, 3) else None


def _capacity_tariff_plan(now):
    """Månadens effekttariff för planering (#781): None när tariffen är av, annars
    {limit_now_kw, info, weighted_today_kw, weighted_future_kw, night_weight}.
    weighted_* är den viktade gränsen (capacity_tariff.plan_weighted_limits) som
    EV- och batteriplanen delar med nattvikten per timme. Månadens timmar cachas
    10 min i _cap_cache, samma som effektvakten använde förut."""
    _ct = _ew_settings.get("capacity_tariff") or {}
    if not _ct.get("enabled"):
        return None
    if _cap_cache["at"] is None or (now - _cap_cache["at"]) > timedelta(minutes=10):
        with logger.get_db() as _c, _c.cursor() as _cur:
            _cur.execute(local_sql("""SELECT (h AT TIME ZONE __EW_TIMEZONE__)::date, EXTRACT(hour FROM h AT TIME ZONE __EW_TIMEZONE__)::int, kw FROM (
                                      SELECT date_trunc('hour', timestamp) h, avg(GREATEST(net_power, 0)) / 1000.0 kw
                                      FROM sensor_log WHERE timestamp >= date_trunc('month', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__
                                        AND timestamp < date_trunc('hour', now()) GROUP BY 1) x"""))
            _cap_cache["hours"] = [(d, int(h), float(k or 0)) for d, h, k in _cur.fetchall()]
        _cap_cache["at"] = now
    # Vikt per timme: natt (22-06) räknas som night_weight (standard 1 = ingen viktning), lokal tid
    from local_sql import installation_timezone as _itz
    _loc = datetime.now(_itz())
    _nw = _ct.get("night_weight", 1.0)
    _cap_cache["peaks"] = capacity_tariff.weigh(_cap_cache["hours"], _nw)
    _args = (int(_ct.get("top_n") or 3), _ct.get("distinct_days", True) is not False,
             _ct.get("steps"), _ct.get("target_kw"))
    _lim, _ci = capacity_tariff.limit_kw(_cap_cache["peaks"], _loc.date(), *_args,
                                         weight_now=capacity_tariff.hour_weight(_loc.hour, _nw))
    _weighted_today, _weighted_future = capacity_tariff.plan_weighted_limits(
        _cap_cache["peaks"], _loc.date(), *_args)
    _cap_cache["info"] = _ci
    return {"limit_now_kw": _lim, "info": _ci, "weighted_today_kw": _weighted_today,
            "weighted_future_kw": _weighted_future, "night_weight": _nw}


def _capacity_peak_settings(now):
    """Settings-nycklarna batteriplanen läser för effekttariffen (#781); tom dict när av/fel."""
    try:
        plan = _capacity_tariff_plan(now)
    except Exception as e:
        print(f"⚠️ Effektavgiften (batteriplan): {e}")
        return {}
    if not plan:
        return {}
    return {"capacity_peak_limit_today_weighted_kw": plan["weighted_today_kw"],
            "capacity_peak_limit_weighted_kw": plan["weighted_future_kw"],
            "capacity_peak_night_weight": plan["night_weight"]}


_bat_order = {"intent": None, "power_w": None, "t": 0.0}     # senast skickade batterikommando (för släpet i batteriets effektmätning)
BAT_ASSUME_S = 45
BAT_CHARGE_MARGIN_A = 1.5       # luft mot säkringen för batteriets nätladdning (A per fas, ca 1 kW på tre faser). Utan den laddar batteriet ända upp till säkringsgränsen och varje lastsprång (varmvatten, pump) ger överbelastning


def _battery_fuse_cap_w(battery_w):
    """#399: husbatteriets högsta nätladdning mot säkringen (nät- och ev. lastsidan), elbilens nya ökning avräknad.
    None = ingen färsk mätdata (batteriet styrs då som förut).
    Batteriets effektmätning släpar 10-20 s efter ett kommando medan fasströmmarna svarar direkt. Utan hänsyn till det räknas
    en pågående laddning som husets last och taket störtdyker för att sedan hoppa upp igen (svängande tak, falska överbelastningar).
    Därför räknas ett nyss skickat laddkommando som levererat i BAT_ASSUME_S sekunder."""
    _o = _bat_order
    if _o["intent"] == "charge" and _o["power_w"] and time.time() - _o["t"] < BAT_ASSUME_S and float(battery_w or 0.0) < float(_o["power_w"]):
        battery_w = float(_o["power_w"])
    caps = []
    if fuse_model.is_fresh():
        caps.append(fuse_model.battery_charge_cap_w(_fuse_cfg["fuse_a"], battery_w, battery_cfg["phases"],
                                                    max(_fuse_cfg["margin_a"], BAT_CHARGE_MARGIN_A), reserved_a=_ramp.pending_a("battery")))
    if load_model is not None and load_model.is_fresh():
        caps.append(load_model.battery_charge_cap_w(LOAD_FUSE_A, battery_w, battery_cfg["phases"],
                                                    max(_fuse_cfg["margin_a"], BAT_CHARGE_MARGIN_A), reserved_a=_ramp.pending_a("battery")))
    caps = [c for c in caps if c is not None]
    return min(caps) if caps else None
last_sent_ev_limit = {}  # {car_id: int|None} - ersätter de tidigare hårdkodade _nissan/_tesla-varianterna
_ev_limit_pending = {}   # {car_id: ts} - +1 A-ökning som hålls mot flappande gräns (fuse_guard.damp_limit_increase)
_switch_only_blocked = {}  # {car_id: förklaring} - #876: switch-only-laddare som väntar på säkringsutrymme
_phase_switch_gate = ev_power.PhaseSwitchGate()  # EW-A2R4B: samma 3-fasmål begärs inte varje minut
_shadow_was_active = None   # None tills första varvet: övergången skugga->skarp rensar fake-success-cacherna


def _clear_shadow_fake_success_caches():
    """Skugga->skarp: allt som "skickades" i skuggläge skickades aldrig. Utan rensning
    trodde motorn att t.ex. laddgränsen 6 A redan satt och boxen stod kvar på 16 A."""
    global last_sent_temp, last_sent_water, last_sent_spa_target, last_sent_spa_eco
    global last_sent_operating_mode, last_sent_solar_limit, last_spa_send_at
    last_sent_ev_limit.clear()
    _ev_limit_pending.clear()
    _ev_restart.clear()
    _ev_restart_logged.clear()
    _phase_switch_gate.clear()  # skuggförsök skickades aldrig; första skarpa försöket ska gå direkt
    last_sent_temp = last_sent_water = None
    last_sent_spa_target = last_sent_spa_eco = None
    last_sent_operating_mode = None
    last_sent_solar_limit = None
    last_spa_send_at = None
    _battery["last"] = None

_ev_heating_model_cache = {"at": None, "model": None}


def _ev_heating_model(now):
    """Värmemodellen för laddplanen (ev_planning.heating_adjustment i house_config.yaml, standard AV -> None).
    k (kW per grad under balanstemperaturen) lärs ur senaste `window_days` dygnens last och utetemperatur, eller anges
    för hand (kw_per_degree: <tal>). Räknas om var 6:e timme; vid fel eller för litet underlag behålls senaste modell.
    Lasten räknas som i learning.get_base_load_profile (nätimport minus loggad billaddning). Se ev_heating.py."""
    opts = (house_cfg.get("ev_planning") or {}).get("heating_adjustment") or {}
    if not opts.get("enabled"):
        return None
    cache = _ev_heating_model_cache
    if cache["at"] is not None and (now - cache["at"]) < timedelta(hours=6):
        return cache["model"]
    model = cache["model"]
    try:
        import pandas as pd
        balance = float(opts.get("balance_temp_c", 10.0))
        days = int(opts.get("window_days", 30))
        with logger.get_db() as conn:
            loads = pd.read_sql(local_sql(f"""
                SELECT timestamp AT TIME ZONE __EW_TIMEZONE__ AS ts,
                       GREATEST(GREATEST(net_power, 0) / 1000.0 - COALESCE(ev_power_kw, 0) - COALESCE(ev_carport_power_kw, 0), 0) AS other_kw
                FROM sensor_log
                WHERE timestamp >= NOW() - INTERVAL '{days} days' AND net_power > 0
            """), conn)
            temps = pd.read_sql(local_sql(f"""
                SELECT timestamp AT TIME ZONE __EW_TIMEZONE__ AS ts, outdoor_temp AS temp
                FROM sensor_log
                WHERE timestamp >= NOW() - INTERVAL '{days} days' AND outdoor_temp IS NOT NULL
            """), conn)
            if len(temps) < 100:     # ingen utegivare i loggen: använd väderprognosens egna timvärden bakåt i tiden
                temps = pd.read_sql(local_sql(f"""
                    SELECT timestamp AT TIME ZONE __EW_TIMEZONE__ AS ts, temp
                    FROM weather_forecast
                    WHERE timestamp >= NOW() - INTERVAL '{days} days' AND timestamp < NOW() AND temp IS NOT NULL
                """), conn)
        df = ev_heating.hourly_frame(loads, temps)
        manual = opts.get("kw_per_degree", "auto")
        if isinstance(manual, (int, float)) and not isinstance(manual, bool):
            fitted = ev_heating.model_from_slope(df, balance, float(manual))
        else:
            fitted = ev_heating.fit_heating_model(df, balance)
        if fitted:
            fitted["cap_kw"] = float(opts.get("max_base_kw", 10.0))
            model = fitted
            print(f"🌡️ EV-plan: värmemodell k={fitted['k_kw_per_degree']:.3f} kW/°C under {balance:g} °C "
                  f"(referens {fitted['hd_ref']:.1f} gradtimmar/h, {fitted['n']} timmar).")
        else:
            print("ℹ️ EV-plan: värmemodellen saknar underlag (för få timmar eller för jämn temperatur) - ingen justering.")
    except Exception as _he:
        print(f"⚠️ EV-planens värmemodell hoppade över: {_he}")
    cache.update(at=now, model=model)
    return model
last_ev_full_notified = _dd(lambda: False)
raw_ev_schedule = settings.get_ev_schedule(car_ids)
ev_schedule = {}
for car, days in raw_ev_schedule.items():
    ev_schedule[car] = {int(k): v for k, v in days.items() if str(k).isdigit()}
ev_charge_plan = None

ev_connection_state = {c: {'connected': False, 'time': None, 'soc_start': None, 'soc_5min': None, 'charge_completed': False, 'last_status': None} for c in car_ids}

# Completed-bevis per bil, sparat så en omstart inte planerar om en full bil
# utan SOC (ev_completed.py). Laddas en gång, skrivs bara vid ändring.
try:
    _ev_completed_stored = _ew_settings.get("ev_charge_completed")
    _ev_completed_stored = dict(_ev_completed_stored) if isinstance(_ev_completed_stored, dict) else {}
except Exception:
    _ev_completed_stored = {}


def _ev_completed_save(car_id, rec):
    if _ev_completed_stored.get(car_id) == rec:
        return
    if rec is None:
        _ev_completed_stored.pop(car_id, None)
    else:
        _ev_completed_stored[car_id] = rec
    try:
        _ew_settings.update(ev_charge_completed=dict(_ev_completed_stored))
    except Exception as _e:
        print(f"⚠️ Kunde inte spara laddklar-bevis för {car_id}: {_e}")

def _override_amps(val):
    """Tolka en force-amps/phases-override SÄKERT: 'auto'/'0'/tomt/icke-numeriskt → 0, annars int.
    Skyddar huvudloopen mot ValueError om dashboarden skriver en ogiltig override."""
    s = str(val).strip()
    return int(s) if s.isdigit() else 0

# --- EnergyWizard Mobil: spara laddplanen och sol-laddningens start/slut så att mobilappen kan visa dem -------------------------------
_solar_persist = {"active": None}


def _persist_ev_plan(df):
    """Sparar planerade laddslots (kW > 0) per bil i ev_plan_slots (ersätts vid varje omräkning)."""
    from database_engine import engine
    from sqlalchemy import text as _t
    rows = []
    if df is not None and len(df):
        for car in car_ids:
            kc, sc, ec = f"{car}_kw", f"{car}_start_soc", f"{car}_end_soc"
            if kc not in df.columns:
                continue
            for _, r in df[df[kc] > 0.05].iterrows():
                ts = r["t_slot"]
                rows.append({"c": car, "t": ts.to_pydatetime().replace(tzinfo=None) if hasattr(ts, "to_pydatetime") else ts, "kw": float(r[kc]),
                             "s": float(r[sc]) if sc in df.columns and r[sc] is not None and r[sc] == r[sc] else None, "e": float(r[ec]) if ec in df.columns and r[ec] is not None and r[ec] == r[ec] else None})
    with engine.begin() as c:
        c.execute(_t("CREATE TABLE IF NOT EXISTS ev_plan_slots (car_id TEXT, t_slot TIMESTAMP, kw DOUBLE PRECISION, start_soc DOUBLE PRECISION, end_soc DOUBLE PRECISION, updated_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY (car_id, t_slot))"))
        c.execute(_t("DELETE FROM ev_plan_slots"))
        if rows:
            c.execute(_t("INSERT INTO ev_plan_slots (car_id, t_slot, kw, start_soc, end_soc) VALUES (:c, :t, :kw, :s, :e)"), rows)


# --- Gemensam effektbudget (#782): spabadets och varmvattenboostens planerade kvartar ---------------
# Spa-planen räknas om var ~14:e minut och varmvattenfönstret läses i batteridelen av loopen, båda
# EFTER att EV-planen räknats i samma varv. Därför cachas delarna här: EV-planen läser förra varvets
# prognos (kvartarna ligger framåt i tiden och är fortfarande giltiga) och batteriplan/tidslinje/
# Predbat-sensorn läser samma prognos ur flex_plan_slots. Värmepumpens förvärmning ingår inte i
# det här steget (planeras minut för minut, se flex_load_forecast.py).
_flex_parts = {"spa": [], "hot_water": []}
_flex_spa_measured_kw = {"kw": None}


def _persist_flex_plan():
    """Sparar spa-/varmvattenkvartarna i flex_plan_slots (ersätts vid varje ändring)."""
    from database_engine import engine
    from sqlalchemy import text as _t
    rows = [{"k": e["kind"], "t": e["t"], "kw": float(e["kw"])}
            for entries in _flex_parts.values() for e in entries if e["kw"] > 0]
    with engine.begin() as c:
        c.execute(_t("CREATE TABLE IF NOT EXISTS flex_plan_slots (kind TEXT, t_slot TIMESTAMP, kw DOUBLE PRECISION, updated_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY (kind, t_slot))"))
        c.execute(_t("DELETE FROM flex_plan_slots"))
        if rows:
            c.execute(_t("INSERT INTO flex_plan_slots (kind, t_slot, kw) VALUES (:k, :t, :kw)"), rows)


def _update_flex_plan(kind, entries):
    """Uppdaterar en last i flexprognosen och sparar den om den ändrats. Fel här får aldrig
    stoppa huvudloopen - då planerar elbilen som förut tills nästa försök."""
    try:
        entries = list(entries or [])
        # Varmvattenfönstrets start flyttar sig med klockan varje varv; jämför på
        # kvartnivå med avrundad effekt så databasen inte skrivs om varje minut.
        key = lambda es: [(e["kind"], e["t"], round(float(e["kw"]), 2)) for e in es]
        if key(entries) == key(_flex_parts.get(kind) or []):
            return
        _flex_parts[kind] = entries
        _persist_flex_plan()
    except Exception as _e:
        print(f"⚠️ Flexlastprognosen ({kind}) kunde inte sparas: {_e}")


def _flex_reserved_kw():
    """{kvartstart: kW} spa+varmvatten som EV-allokeringen reserverar i effektbudgeten (#782)."""
    try:
        return flex_load_forecast.reserved_by_quarter(
            flex_load_forecast.merge(_flex_parts["spa"], _flex_parts["hot_water"]))
    except Exception:
        return {}


def _spa_heater_kw(cfg, spa_power_w):
    """Spabadets värmareffekt för prognosen: inställd (spa_heater_kw), annars senaste uppmätta
    värmeeffekt, annars 3,0 kW (samma schablon som baslastberäkningen nedan använder)."""
    if spa_power_w and float(spa_power_w) > 500:
        _flex_spa_measured_kw["kw"] = float(spa_power_w) / 1000.0
    try:
        configured = float(cfg.get("spa_heater_kw") or 0)
    except (TypeError, ValueError):
        configured = 0.0
    return configured if configured > 0 else (_flex_spa_measured_kw["kw"] or 3.0)


def _persist_solar_state(active, amps, phases, now):
    """Skriver sol-laddningens läge till overrides (bara vid ändring): solar_ev_active/amps/phases/since/last_start/last_end."""
    from database_engine import engine
    from sqlalchemy import text as _t
    key = (bool(active), int(amps or 0), int(phases or 0))
    if _solar_persist.get("key") == key:
        return
    _solar_persist["key"] = key
    ts = now.strftime("%Y-%m-%d %H:%M")
    kv = {"solar_ev_active": "on" if active else "off", "solar_ev_amps": str(key[1]), "solar_ev_phases": str(key[2])}
    if active and _solar_persist.get("active") is not True:
        kv["solar_ev_last_start"] = ts
    if not active and _solar_persist.get("active") is True:
        kv["solar_ev_last_end"] = ts
    _solar_persist["active"] = bool(active)
    with engine.begin() as c:
        for k, v in kv.items():
            c.execute(_t("INSERT INTO overrides (device, mode, updated_at) VALUES (:d, :m, NOW()) ON CONFLICT (device) DO UPDATE SET mode = EXCLUDED.mode, updated_at = NOW()"), {"d": k, "m": v})





class _SkipAutoSchedule(Exception):
    pass


def _learned_departure_time(car_id, target_day, default="07:00"):
    """ML/data-förbättring #3: härled typisk avfärdstid ur den inlärda vaneprofilen
    (get_ev_habit_profile, {(veckodag,timme): sannolikhet_hemma}) i stället för fast 07:00.
    Används bara som fallback-deadline när användaren inte lagt in ett laddschema.
    Konservativ: laddar klart 1h före typisk avfärd, och faller tillbaka på `default`
    om profilen är gles/otydlig (så vi aldrig missar laddning)."""
    prof = _cached_ev_profiles.get(car_id, {})
    # Gles profil (ny installation, en enda dag) får inte flytta tiden från
    # 07:00 — kräver observationer för flera timmar den veckodagen.
    if not prof or sum(1 for (d, _h) in prof if d == target_day) < 8:
        return default
    for h in range(4, 19):  # leta morgon/dag-avfärd
        p = prof.get((target_day, h), 1.0)
        if p < 0.4:  # bilen brukar ha lämnat vid denna timme
            dep = max(0, h - 1)  # 1h säkerhetsmarginal
            return f"{dep:02d}:00"
    return default


# Laddboxens status som betyder att ingen bil är inkopplad - en lista för hela motorn (#174: fem olika listor, ingen
# kände igen Garo/generiska laddboxars 'not_connected', så en frånkopplad bil räknades som inkopplad).
_NOT_PLUGGED = {"disconnected", "not_connected", "notconnected", "unplugged", "available", "offline", "unknown",
                "unavailable", "error", "none", ""}


def charger_connected(charger_data) -> bool:
    if not charger_data:
        return False
    st = charger_data.get("status")
    return st is not None and str(st).strip().lower().replace(" ", "_") not in _NOT_PLUGGED


def update_soc_tracker(car_id, car_data, charger_data, now, schedule):
    state = ev_connection_state[car_id]
    is_connected = charger_connected(charger_data)
    current_status = charger_data.get('status') if charger_data else None
    
    if is_connected and not state['connected']:
        state['connected'] = True
        state['time'] = now
        state['soc_start'] = car_data.get('soc') if car_data else None
        state['soc_5min'] = None
        # Omstart mitt i natten: bilen var redan klar (completed) före
        # omstarten och står fortfarande inkopplad med orörd
        # livstidsräknare - då är den fortfarande klar, inte ett nytt behov.
        state['charge_completed'] = _ev_completed_mod.restore_ok(
            _ev_completed_stored.get(car_id), current_status,
            (charger_data or {}).get('power_kw'), (charger_data or {}).get('lifetime_kwh'),
            now.timestamp())
        if state['charge_completed']:
            state['stopped_self'] = True
            print(f"🚗 {car_id.capitalize()} var redan klar enligt laddboxen före omstarten - planerar ingen ny laddning.")
        print(f"🚗 {car_id.capitalize()} ansluten. SOC: {state['soc_start']}%")
        
        has_future_schedule = False
        today_weekday = now.weekday()
        for i in range(7):
            day_offset = i
            check_day = (today_weekday + day_offset) % 7
            day_schedule = schedule.get(car_id, {}).get(check_day, {})
            if day_schedule.get('enabled'):
                t_str = day_schedule.get('target_time', '07:00')
                t_hour, t_min = map(int, t_str.split(':'))
                test_dt = (now + timedelta(days=day_offset)).replace(hour=t_hour, minute=t_min, second=0, microsecond=0)
                if test_dt > now:
                    has_future_schedule = True
                    break
        
        if not has_future_schedule:
            try:
                target_day = now.weekday() if now.hour < 7 else (now.weekday() + 1) % 7
                # Skriv aldrig över en användaravstängd rad, och skapa inget
                # auto-mål för helg (genomlysning 2026-12-16: 06:00 alla dagar).
                if target_day >= 5 or schedule.get(car_id, {}).get(target_day):
                    print(f"📅 Inget auto-schema för {car_id.capitalize()} (helg eller användarrad finns).")
                    raise _SkipAutoSchedule
                dep_time = _learned_departure_time(car_id, target_day, default='07:00')
                _auto_soc = ev_schedule_auto.soc_for(schedule.get(car_id, {}), target_day)    # användarens egen nivå, inte alltid 100 (#576)
                settings.save_ev_schedule_day(car_id, target_day, dep_time, _auto_soc, True)
                print(f"📅 Auto-skapade nytt laddschema för {car_id.capitalize()} till kl {dep_time}, {_auto_soc} % (inlärd avfärd, fallback 07:00).")
            except _SkipAutoSchedule:
                pass
            except Exception as e:
                print(f"❌ Fel vid auto-schema: {e}")
        else:
            print(f"✅ Hittade befintligt framtida schema för {car_id.capitalize()}.")

    elif not is_connected and state['connected']:
        state['connected'] = False
        state['time'], state['soc_start'], state['soc_5min'] = None, None, None
        state['charge_completed'] = False
        state['stopped_self'] = False
        _ev_completed_save(car_id, None)   # urkopplad: nästa inkoppling är ett nytt laddbehov
        print(f"🚗 {car_id.capitalize()} frånkopplad.")
        gpm_engine.ev_charging_since[car_id] = None

    elif is_connected and state['time'] and (now - state['time']) > timedelta(minutes=5) and state['soc_5min'] is None:
        # Utan SOC (Anton: Kia utan SOC-API) förblev soc_5min None och raden
        # skrevs om varje minut: "SOC efter 5 min: None%". Sätt och logga bara
        # när det finns en siffra; kommer SOC senare fångas den då.
        _soc_5min = car_data.get('soc') if car_data else None
        if _soc_5min is not None:
            state['soc_5min'] = _soc_5min
            print(f"🚗 {car_id.capitalize()} SOC efter 5 min: {state['soc_5min']}%")

    if state['charge_completed'] and car_data:
        soc = car_data.get("soc")
        if soc is not None and soc < 95:
            state['charge_completed'] = False
            _ev_completed_save(car_id, None)
            print(f"🚗 {car_id.capitalize()} SOC sjönk till {soc}%. Återställer laddningsstatus.")

    if _ev_completed_mod.real_charging(current_status, (charger_data or {}).get('power_kw'),
                                       (charger_data or {}).get('lifetime_kwh'),
                                       _ev_completed_stored.get(car_id)):
        # Verklig laddning rensar klar-flaggan. En ensekunds charging-blip
        # efter motorns eget turn_on (full bil, ~0 kW) gör det inte.
        state['stopped_self'] = False
        state['charge_completed'] = False
        _ev_completed_save(car_id, None)
    if current_status == 'completed' and is_connected:
        # Laddboxen säger klar: lås även utan SOC (Kia), annars planeras
        # den fulla bilen om hela natten (genomlysning 2026-12-16).
        state['charge_completed'] = True
        state['stopped_self'] = True
        _ev_completed_save(car_id, _ev_completed_mod.record(
            current_status, (charger_data or {}).get('power_kw'),
            (charger_data or {}).get('lifetime_kwh'), (charger_data or {}).get('session_kwh'),
            now.timestamp()))
    if state['last_status'] == 'charging' and current_status != 'charging' and is_connected:
        last_sent_limit_for_car = last_sent_ev_limit.get(car_id)
        if last_sent_limit_for_car is None or last_sent_limit_for_car > 0:
             state['stopped_self'] = True           # bilen slutade ladda själv trots ström: full eller vid sin egen gräns (Ladda nu, #394)
             soc = car_data.get("soc") if car_data else 0
             if soc is not None and soc >= 98:
                 state['charge_completed'] = True
                 print(f"🚗 {car_id.capitalize()} avslutade laddningen själv (SOC: {soc}%). Antar fulladdad.")
                 if not last_ev_full_notified.get(car_id, False) and logger.get_override("notify_ev_full") != "false":
                    notifier.notify_ev_full(car_id.capitalize(), soc)
                    last_ev_full_notified[car_id] = True

    state['last_status'] = current_status

fast_net  = []
fast_hl1, fast_hl2, fast_hl3 = [], [], []
last_net_w = None   # senaste ögonblicksnetto (samma tidpunkt som batterieffekten, ramp-dimensionering)
slow_net = []   # långsam mätare (molnpollad): bara historik, aldrig styrning/säkring

# Termisk säkringsmodell (fuse_guard.py): matas var 10:e sekund med Tibbers fasströmmar.
# Säkringsstorlek/marginal och laddar-ID:n uppdateras i minutloopen; nödbromsen i 10-sekunders-
# loopen använder senast kända värden (före första minuten: decisions.MAX_FUSE_A, inga laddare).
fuse_model = fuse_guard.FuseThermalModel()
load_model = fuse_guard.FuseThermalModel() if LOAD_GUARD else None   # lastsidans mätpunkt (valfri), samma modell
_sun_cache = {"t": 0.0, "soon": None, "day": None, "outdoor_forecast": None, "forecast_hour": None}

def _outdoor_forecast_now(now):
    """Cachade timprognosen skuren så index 0 är innevarande timme (#9).

    Cachen förnyas var 15:e minut med solutsikten; mellan förnyelserna kan
    timmen hinna slå om, så listan skärs med antalet hela timmar sedan
    cachetimmen i stället för att skickas oskuren på fel timme."""
    fc, base = _sun_cache.get("outdoor_forecast"), _sun_cache.get("forecast_hour")
    if not fc or base is None:
        return None
    offset = int((now.replace(minute=0, second=0, microsecond=0) - base).total_seconds() // 3600)
    if offset < 0 or offset >= len(fc):
        return None
    return fc[offset:]
_climate_watch = {}             # bil-id -> car_climate_watch.ClimateWatch
_gr_detectors = {}              # #930: avvikelsedetektor per Tibber-ägd enhet (premium)
_gr_prev_owners = {}            # #930: förra varvets ägare, för auto-utgångslogg
_gr_status_stored = {"v": None} # #930: senast publicerade grid_rewards_status
_gr_alarm = {"on": False}       # #930: säkringslarm pågår (notis en gång per episod)
_gr_auto_prev = {}              # automatisk bokföring: förra utfall per enhet (logga bara ändringar)
_gr_overlap_cache = {"month": None, "at": 0.0, "kr": 0.0}  # bilens tajmningsnytta i månaden (GR-överlapp, punkt 23)
_fuse_cfg = {"fuse_a": decisions.MAX_FUSE_A, "margin_a": 0.0}
_fuse_charger_ids = {}
_hour_import = {"h": None, "wh": 0.0, "t": None}
_bat_meter_freeze = battery_control.MeterFreeze()   # samma värde i 10 min = mätaren har fastnat (eget namn: _meter_freeze är health-varianten, rad ~298)
_meter_ok_at = {"t": None}                           # senaste lyckade avläsning av elmätaren   # köpt energi denna timme (reserv när mätaren saknar timsensor)

def get_last_legionella(target_temp):
    reset = (house_cfg.get("heat_pump") or {}).get("hygiene_reset_at")
    try:
        with logger.get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(timestamp) FROM sensor_log WHERE water_temp >= %s", (target_temp - 0.5,))
                row = cur.fetchone()
        if row and row[0]:
            return hot_water_hygiene.last_event(row[0], reset).astimezone(_local_tz())
    except Exception as e:
        print(f"Kunde inte hämta legionellahistorik: {e}")
    return hot_water_hygiene.last_event(None, reset)

def _on_loop_stall(info):
    """Huvudloopen har inte gett livstecken på 15 min: spara var den står (heartbeat.watch). Ingen omstart (heartbeat.py)."""
    print(f"🟠 Huvudloopen står still: {info['text']}. Den står i: {info['where'] or 'okänt'}.")
    for _l in info["stack"]:
        print(f"    {_l}")
    try:
        telemetry.report_error(house_cfg, "main_loop_stall@" + (info["where"] or "okant"), "LoopStall")
    except Exception:
        pass


def _on_loop_recover(text):
    print(f"✅ Huvudloopen ger livstecken igen ({text}).")


def _on_loop_hard_stall(info):
    """30 min utan livstecken (4 h 40 min den 10 dec): avisera och avsluta, så startar omstartspolicyn en ny motor.
    Anropas från vakttråden; huvudtråden står still och kan inte städa själv."""
    print(f"🔴 Huvudloopen har stått still i 30 min ({info['where'] or 'okänt'}) - startar om motorn.")
    try:
        _t = threading.Thread(target=lambda: notifier.send_emil(
            "🔴 EnergyWizard startar om", "Motorn hade stått still i 30 minuter och startar om av sig själv. "
            "Styrningen fortsätter när den är igång igen.", key="system"), daemon=True)
        _t.start()
        _t.join(20)
    except Exception:
        pass
    try:
        telemetry.report_error(house_cfg, "main_loop_restart@" + (info["where"] or "okant"), "LoopRestart")
    except Exception:
        pass
    os._exit(70)


heartbeat.start_watch(_on_loop_stall, _on_loop_recover, on_hard=_on_loop_hard_stall)

def _run_fast_tick(now):
    """SNABB TASK – var 10:e sekund: HA-tillstånd, batteri-keepalive, mätare och säkringsskyddets nödbroms."""
    homeassistant.update_states()
    weather.refresh_location()       # hemmets position ur zone.home/inställning (väder + GPS-hemkomst)

    # Håll vid liv i 10-sekundersloopen, inte bara i kvartsstyrningen: Solis RC släpper efter sin RC Timeout
    # (standard 5 min) och kvartsloopen hann inte före den - laddning/håll föll tillbaka till växelriktarens läge.
    # Reservnivåns håll förnyas också (#615). Övriga säkerhetsregler förnyas inte. Bara drivrutiner med
    # keepalive_s (den självbegränsar); FTW:s vakthund sköts redan i kvartsstyrningen.
    if (battery_cfg["control"] == "styr" and getattr(battery_driver, "_keepalive", None)
            and battery_control.keepalive_allowed(_battery.get("decision_rule"), _battery.get("last"))
            and not system_test.active()):
        try:
            battery_driver.refresh()
        except Exception as _bre:
            print(f"⚠️ Batteriets håll-vid-liv hoppade över: {_bre}")

    _trip_grid = {}
    tibber = homeassistant.read_power_meter(for_control=False)
    if tibber is not None and tibber.get("meter_slow"):
        # Långsam mätare: värdet loggas för historik men matar varken
        # säkringsskydd, effektvakt eller styrning (120 s-barriären står).
        slow_net.append(tibber["net_power_w"])
        tibber = None
    if tibber is not None and not _bat_meter_freeze.update(tibber["net_power_w"], time.time()):
        _meter_ok_at["t"] = tibber.get('sample_at', time.time())
        fast_net.append(tibber["net_power_w"])
        # Fasströmmar är valfria (en mätare med bara nettoeffekt har inga) - då får säkrings-
        # modellen ingen data och gpm.py använder den gamla formeln.
        if None not in (tibber["l1_a"], tibber["l2_a"], tibber["l3_a"]):
            fast_hl1.append(tibber["l1_a"])
            fast_hl2.append(tibber["l2_a"])
            fast_hl3.append(tibber["l3_a"])
            fuse_model.update([tibber["l1_a"], tibber["l2_a"], tibber["l3_a"]], ts=tibber.get('phase_sample_at'))
        # Reserv för effektvakten när mätaren saknar en timsensor: köpt energi denna timme,
        # integrerad ur nettoeffekten (10-sekundersloopen).
        _hk = now.replace(minute=0, second=0, microsecond=0)
        if _hour_import.get("h") != _hk:
            _hour_import.update(h=_hk, wh=0.0, t=None)
        _t = time.time()
        if _hour_import["t"] is not None:
            _hour_import["wh"] += max(0.0, tibber["net_power_w"]) * min(60.0, _t - _hour_import["t"]) / 3600.0
        _hour_import["t"] = _t
        # Nödbroms, nätsidan: en fas över 1,2 × säkringen. Beräknas här men skickas först efter lastsidans
        # kontroll nedan, så att båda mätpunkterna ger ETT beslut (lägsta gränsen per bil), inte två avdrag.
        try:
            _trip_grid = fuse_guard.fast_trip_limits(fuse_model, _fuse_cfg["fuse_a"],
                                                     {c: v for c, v in last_sent_ev_limit.items() if c in _fuse_charger_ids},
                                                     margin_a=_fuse_cfg["margin_a"], min_charge_a=EV_MIN_CHARGE_AMPS)
        except Exception as _fe:
            print(f"⚠️ Säkringsskyddets nödbroms (nät) hoppade över: {_fe}")

    # Lastsidans mätpunkt (valfri). Körs oberoende av nätmätaren; en tyst/frusen lastmätare ger ingen nödbroms
    # (bara en färsk avläsning används) och minutloopen faller då tillbaka på ett försiktigt tak.
    _trip_load = {}
    if load_model is not None:
        try:
            _lm = homeassistant.read_load_meter()
            if _lm is not None:
                load_model.update([_lm["l1_a"], _lm["l2_a"], _lm["l3_a"]])
                _trip_load = fuse_guard.fast_trip_limits(load_model, LOAD_FUSE_A,
                                                         {c: v for c, v in last_sent_ev_limit.items() if c in _fuse_charger_ids},
                                                         margin_a=_fuse_cfg["margin_a"], min_charge_a=EV_MIN_CHARGE_AMPS)
        except Exception as _le:
            print(f"⚠️ Säkringsskyddets nödbroms (last) hoppade över: {_le}")

    # Gemensam nödbroms för båda mätpunkterna.
    try:
        for _car, _amps in fuse_guard.merge_trip_limits(_trip_grid, _trip_load).items():
            # #876: en switch-only-laddare kan inte strypas till _amps - nödbromsen stänger av den helt.
            if getattr(physical_charger_drivers.get(_fuse_charger_ids[_car]), "switch_only", False):
                _amps = 0
            _reason = f"Säkringsskydd: fas över {fuse_guard.TRIP_FACTOR} × säkringen"
            if charger_set_limit(_fuse_charger_ids[_car], _amps, reason=_reason):
                last_sent_ev_limit[_car] = _amps
                _ev_restart.note_sent(_car, _amps, time.time())
                print(f"🚨 {_reason} - stryper {_car} till {_amps} A direkt.")
    except Exception as _fe:
        print(f"⚠️ Säkringsskyddets nödbroms hoppade över: {_fe}")


def _run_sponsor_notice(now):
    """En gång i timmen: månadens sponsornotis i HA (om den är på och inte skickad)."""
    try:
        import sponsor, i18n_routes
        if sponsor.send_ha_notice(homeassistant.call_service, i18n_routes.default_language(), now.replace(tzinfo=None)):
            print("❤️ Skickade månadens sponsornotis till Home Assistant (kan stängas av i inställningarna).")
    except Exception as _se:
        print(f"⚠️ Sponsornotisen hoppades över: {_se}")


def _evaluate_away_recovery(now, cfg, away_mode_enabled, away_return_date, indoor_temp, outdoor_temp, wind_speed):
    """Beräknar om huset ska börja återhämta värmen inför hemkomst från bortaläge, eller stänga av bortaläget.

    Datumstädning: ett gammalt/passerat datum (>24 h) ignoreras, så det inte stänger av nästa
    bortaläge direkt. Starten är latchad per datum (flip-floppar inte). Börvärdet rampas till
    högst +1,5 °C över inne (_away_ramp_target till gpm). Skuggläge skriver aldrig DB, tänder
    aldrig lampor och skickar ingen hemkomstnotis - det simulerar bara lokalt."""
    global last_away_recovery_notified, _away_ramp_target, _away_home_done_for
    _away_ramp_target = None
    if not away_mode_enabled:
        _away_latch.reset()
        _away_home_done_for = None
        return False, away_mode_enabled
    if away_return_date is not None and getattr(away_return_date, "tzinfo", None) is None:
        away_return_date = away_return_date.replace(tzinfo=_local_tz())
    kind = away_recovery.classify(now, away_return_date)
    if kind in ("none", "stale"):
        if kind == "stale":
            print("✈️ Bortaläge: gammalt hemkomstdatum ignoreras (det stänger inte av bortaläget).")
        _away_latch.reset()
        return False, away_mode_enabled
    if kind == "future":
        _away_home_done_for = None
        indoor_target = cfg.get("temp_cheap", 21.0)
        current_indoor = indoor_temp if indoor_temp else 15.0
        delta_t = max(0.0, indoor_target - current_indoor)
        heating_model = learning.get_house_heating_model()
        if heating_model is not None:
            heating_rate = learning.predict_house_heating_rate(
                outdoor_temp or 0.0, wind_speed or 2.0, current_indoor, heating_model)
        else:
            heating_rate = 0.3
        t_heat_house = delta_t / heating_rate if heating_rate > 0 else 0
        if heating_model is None and wind_speed and wind_speed > 7.0:
            t_heat_house *= 1.15
        t_start = away_return_date - timedelta(hours=t_heat_house + 1.0)
        t_start_price = (nordpool.forecast_price_at(t_start)[0] or 0.5)
        best_early_start, best_early_price = t_start, t_start_price
        for offset in range(1, 7):
            check_time = t_start - timedelta(hours=offset)
            if check_time < now:
                break
            p = nordpool.forecast_price_at(check_time)[0]
            if p is not None and p < best_early_price:
                best_early_price, best_early_start = p, check_time
        if best_early_price <= t_start_price * 0.75:
            t_start = best_early_start
        recovering = _away_latch.recovering(away_return_date, now, t_start)
        if recovering:
            _away_ramp_target = away_recovery.ramped_target(indoor_temp, indoor_target)
            if last_away_recovery_notified != away_return_date.date() and not shadow.active():
                notifier.notify_away_recovery_started(t_start, away_return_date)
                last_away_recovery_notified = away_return_date.date()
        return recovering, away_mode_enabled
    # kind == "due": hemkomst. Skugga: ingen DB-skrivning, inga lampor, ingen notis.
    _away_latch.reset()
    key = away_return_date.isoformat()
    if _away_home_done_for == key:
        return False, False
    _away_home_done_for = key
    if shadow.active():
        print("🕶️ Skuggläge: hemkomsttiden är nådd - bortaläget hade stängts av och lampor tänts, men skugga skriver/tänder inget.")
        return False, False
    try:
        with logger.get_db() as conn_main, conn_main.cursor() as cur_main:
            # Datumet rensas också, så nästa bortaläge inte ärver ett passerat datum.
            cur_main.execute("UPDATE system_settings SET away_mode_enabled = FALSE, away_return_date = NULL WHERE id = 1")
            conn_main.commit()
        lights_str = cfg.get("away_lights_on_return", "")
        if lights_str:
            light_entities = [l.strip() for l in lights_str.split(",") if l.strip()]
            if light_entities:
                homeassistant.turn_on_lights(light_entities)
                notifier.send_emil("💡 Välkommen hem!", "Bortaläget har avaktiverats och dina utvalda lampor har tänts.")
    except Exception as e:
        print(f"Fel vid inaktivering av bortaläge: {e}")
        _away_home_done_for = None   # försök igen nästa varv, låtsas inte att det lyckades
        return False, away_mode_enabled
    return False, False

_hold_was_connected = {}          # bil-id -> var kabeln i förra varvet (Pausa släpps när kabeln dras ur)


def _release_hold_on_unplug(all_overrides):
    """Pausa på en bil gällde för alltid, även efter att kabeln dragits ur (robusthetsgenomgången 2026-12-18).
    Nu släpps den när kabeln dras ur: nästa inkoppling följer planen igen. Bara på övergången i -> ur, så en paus
    som sätts medan bilen redan är urkopplad gäller till nästa urdragning."""
    if time.time() - _CN_STARTED <= 180:                 # laddarnas läge är känt först efter ett par varv
        return
    for _c in car_ids:
        try:
            now_conn = bool(ev_connection_state[_c]['connected'])
            was = _hold_was_connected.get(_c)
            _hold_was_connected[_c] = now_conn
            if was and not now_conn and str(all_overrides.get(f"{_c}_hold", "off")).lower() == "on":
                logger.set_override(f"{_c}_hold", "off")
                all_overrides[f"{_c}_hold"] = "off"
                print(f"🔌 {(CAR_SPECS.get(_c) or {}).get('name') or _c}: kabeln drogs ur - Pausa släpptes, planen tar över vid nästa inkoppling.")
        except Exception as _he:
            print(f"⚠️ Pausa-kontrollen ({_c}): {_he}")


def _process_charge_now_timeouts(all_overrides, car_soc):
    """#394: 'Ladda nu till X %' - avsluta vid målet, urdragen kabel eller efter 24 h."""
    _release_hold_on_unplug(all_overrides)
    for _c in car_ids:
        try:
            _cn_known = time.time() - _CN_STARTED > 180          # laddarnas läge är känt först efter ett par varv
            _cn_end, _cn_why = charge_now.should_end(all_overrides, _c, car_soc.get(_c),
                bool(ev_connection_state[_c]['connected']) or not _cn_known, time.time(),
                completed=bool(ev_connection_state[_c].get('charge_completed') or ev_connection_state[_c].get('stopped_self')))
            if _cn_end:
                _cn_t = charge_now.target(all_overrides, _c)
                for _k, _v in charge_now.clear_keys(_c).items():
                    logger.set_override(_k, _v)
                    all_overrides[_k] = _v
                _cn_name = (CAR_SPECS.get(_c) or {}).get("name") or _c
                _cn_txt = {"target": f"🔌 {_cn_name} har nått {_cn_t} % - Ladda nu är klart och planen tar över.",
                           "unplugged": f"🔌 {_cn_name}: kabeln drogs ur - Ladda nu avslutades.",
                           "timeout": f"🔌 {_cn_name}: Ladda nu avslutades efter 24 timmar - planen tar över.",
                           "full": f"🔌 {_cn_name} är fulladdad - Ladda nu är klart och planen tar över."}.get(_cn_why)
                if _cn_txt:
                    print(_cn_txt)
                    if _cn_why in ("target", "full"):
                        notifier.send_emil("🔌 Ladda nu klart", _cn_txt.split(" ", 1)[1])
        except Exception as _cne:
            print(f"⚠️ Ladda nu-kontrollen ({_c}): {_cne}")


def _run_load_breakdown_and_alerts(now, _charger_list, car_charger_data, avg_tot, spa_power_w,
                                   house_consumption_w, solar_prod_w, avg_net, avg_hl1, avg_hl2, avg_hl3):
    """Förklara husets effekt med uppmätta laster, logga load_breakdown och larma vid lång oförklarad last."""
    global last_unexplained_start, last_unexplained_notify
    try:
        _ev_w = sum(((d or {}).get("power_kw") or 0.0) for d in _charger_list) * 1000.0
        _pump_w = avg_tot if avg_tot else 0.0
        _spa_w = spa_power_w or 0.0
        _laddar = [CAR_SPECS.get(_c, {}).get("name", _c) for _c in car_ids
                   if (d := car_charger_data.get(_c)) and ((d.get("power_kw") or 0.0) > 0.3 or str(d.get("status")) == "charging")]
        _laddar_txt = " + ".join(_laddar) if _laddar else "Ingen"
        if _solar_persist.get("laddar") != _laddar_txt:
            from database_engine import engine as _eng
            from sqlalchemy import text as _tx
            with _eng.begin() as _c:
                _c.execute(_tx("INSERT INTO overrides (device, mode, updated_at) VALUES ('ev_charging_car', :m, NOW()) ON CONFLICT (device) DO UPDATE SET mode = EXCLUDED.mode, updated_at = NOW()"), {"m": _laddar_txt})
            _solar_persist["laddar"] = _laddar_txt
        _extra = []
        _used_power = set()
        for _ld in list(house_config.custom_loads(house_cfg)) + electric_heat_control.loads((house_cfg or {}).get("electric_heat")):
            if any(_e in _used_power for _e in _ld["entities"]):
                continue
            _vals = [homeassistant.get_power_w(_e) for _e in _ld["entities"]]
            _vals = [v for v in _vals if isinstance(v, (int, float)) and math.isfinite(v)]
            if _vals:
                _extra.append({"name": _ld["name"], "w": round(max(0.0, sum(_vals)))})
            elif _ld.get("energy"):
                # Vitvara utan effektsensor (Miele): beräknad effekt ur energiräknaren,
                # så tvätt/tork förklaras i stället för att larma som oförklarad last.
                _est = _appliance_estimators.setdefault(_ld["energy"], appliance_load.EnergyPowerEstimator())
                _w = _est.update(time.time(), homeassistant.get_energy_kwh(_ld["energy"]),
                                 homeassistant.get_state_str(_ld["status"]) if _ld.get("status") else None)
                if _w > 0:
                    _extra.append({"name": _ld["name"], "w": round(_w)})
            _used_power.update(_ld["entities"])
        _extra.extend(electric_heat.measured(
            (house_cfg or {}).get("electric_heat"),
            lambda _e, _used=_used_power: None if _e in _used else homeassistant.get_power_w(_e)))
        _known_w = _ev_w + _pump_w + _spa_w + sum(x["w"] for x in _extra)
        _total_w = health.breakdown_total(_known_w, house_consumption_w)
        if solar_prod_w is not None:      # okänd sol (#800) ska inte se ut som fryst 0 W
            _pv_hist.append(round(solar_prod_w))
        del _pv_hist[:-5]
        _pv_frozen = len(_pv_hist) == 5 and len(set(_pv_hist)) == 1 and _pv_hist[0] > 0
        _meter_frozen = _meter_freeze.frozen(avg_net, (avg_hl1, avg_hl2, avg_hl3), time.time())
        _lc = health.load_check(
            _total_w, _known_w, avg_net, (avg_hl1, avg_hl2, avg_hl3), _pv_frozen,
            meter_frozen=_meter_frozen, hot_water_expected=_hot_water_runtime.heating_expected(time.time()),
        )
        _unexpl_w = _lc["unexplained_w"]
        logger.log_load_breakdown(_total_w, _ev_w, _pump_w, _spa_w, _unexpl_w, extra=_extra)
        if _lc["alert"]:
            if last_unexplained_start is None:
                last_unexplained_start = now
            elif (now - last_unexplained_start) >= timedelta(minutes=10):
                if last_unexplained_notify is None or (now - last_unexplained_notify) > timedelta(hours=2):
                    notifier.alert_unexplained_load(_unexpl_w/1000, _total_w/1000, _ev_w/1000, _pump_w/1000, _spa_w/1000,
                                                    phases=(avg_hl1, avg_hl2, avg_hl3), gross_import_kw=_lc["gross_import_w"]/1000,
                                                    grid_lb_kw=_lc["grid_lb_w"]/1000, pv_frozen=_pv_frozen)
                    last_unexplained_notify = now
        else:
            last_unexplained_start = None
    except Exception as _lbe:
        print(f"last-nedbrytning hoppade över: {_lbe}")


def _run_weekly_mpc_backtest():
    """Veckovis MPC-skugg-backtest (systemets självvalidering). Körs bara om senaste är >7 dygn gammal."""
    try:
        _mpc_age = mpc.last_backtest_age_days()
        if _mpc_age is None or _mpc_age >= 7.0:
            print("🔮 Kör veckovis MPC-backtest (skuggläge, självvalidering)...")
            with heartbeat.long_task("mpc_backtest", 3600):     # tung och med flit lång: inget falsklarm
                mpc.run_and_store_backtest(days=30)
    except Exception as _mpce:
        print(f"MPC-backtest hoppade över: {_mpce}")


while True:
    try:
        heartbeat.beat()                # en motor som hänger sig syns som ohälsosam (docker ps)
        _shadow_now = shadow.active()
        if _shadow_was_active and not _shadow_now:
            _clear_shadow_fake_success_caches()
            print("🕶️ Skuggläget av: skickar alla gränser och börvärden på riktigt igen.")
        _shadow_was_active = _shadow_now
        if _shadow_now:
            _release_ocpp_for_shadow()  # EW-A2R4B: ingen gammal 0 A-profil kvar i boxen
        now = datetime.now(_local_tz())
        current_minute = now.minute
        current_quarter = now.minute // 15

        _run_fast_tick(now)

        # ============================================================
        # 📝 1-MINUTS-TASK – Samla och Spara data
        # ============================================================
        if current_minute != last_minute:
            if current_minute == 7:      # en gång i timmen: månadens sponsornotis i HA (om den är på och inte skickad)
                _run_sponsor_notice(now)
            cfg = settings.get_settings()
            all_overrides = logger.get_all_overrides()
            # #397/#877: alla manuella överstyrningar har en tid och går tillbaka till Auto
            # (värme/varmvatten 6 h, spa-Eco och bilpaus 24 h, Ladda nu 24 h via charge_now).
            # En överstyrning utan tid stämplas med standardtiden första gången den syns.
            _ov_updates, _ov_ended = timed_override.plan(all_overrides, car_ids, time.time())
            for _k, _v in _ov_updates.items():
                logger.set_override(_k, _v)
                all_overrides[_k] = _v
            for _k, _label in _ov_ended:
                print(f"⏱️ {_label}: tiden gick ut - tillbaka till Auto.")
            ai_thoughts = []

            # Bilens värme från appen: följ upp tills bilen faktiskt värmer, annars säg till (car_climate_watch.py).
            for _ev in house_cfg.get("evs", []) or []:
                _cid, _cent = _ev.get("id"), (_ev.get("entities") or {}).get("climate")
                if not _cid or not _cent:
                    continue
                _key = f"{_cid}_climate"
                try:
                    _w = _climate_watch.setdefault(_cid, car_climate_watch.ClimateWatch())
                    _want = all_overrides.get(_key)
                    _on_req = _want not in (None, "", "off")
                    _res = _w.step(_want, homeassistant._get_raw_state(_cent) if _on_req else None, time.time(),
                                   homeassistant._get_numeric_attribute(_cent, "current_temperature") if _on_req else None)
                    _name = _cid.capitalize()
                    if _res == "resend":
                        _t = float(_want) if str(_want).replace(".", "", 1).isdigit() else 21.0
                        homeassistant.set_car_climate(_cent, "heat_cool", _t)
                        print(f"🚗 {_name}: värmen har inte startat än - skickar igen (försök {_w.tries}).")
                    elif _res == "reheat":
                        # Inte om bilen kört iväg (bilens tracker, samma som klimatschemat; okänd position = hemma)
                        _trk = (_ev.get("entities") or {}).get("tracker")
                        _away = False
                        if _trk:
                            _lat = homeassistant._get_numeric_attribute(_trk, "latitude")
                            _lon = homeassistant._get_numeric_attribute(_trk, "longitude")
                            _d = calc_distance(weather.LATITUDE, weather.LONGITUDE, _lat, _lon) if _lat and _lon else None
                            _away = _d is not None and _d > 0.5
                        if _away:
                            _w._reset()
                            logger.set_override(_key, "off")
                            print(f"🚗 {_name}: bilen har kört iväg - värmer inte igen, uppföljningen avslutad.")
                        else:
                            _t = float(_want) if str(_want).replace(".", "", 1).isdigit() else 21.0
                            homeassistant.set_car_climate(_cent, "heat_cool", _t)
                            print(f"🚗 {_name}: kupén höll inte temperaturen 10 min efter att värmen gick av - värmer igen ({_w.reheats}).")
                    elif _res == "resend_off":
                        homeassistant.set_car_climate(_cent, "off")
                        print(f"🚗 {_name}: värmen har inte stängt av än - skickar stopp igen (försök {_w.off_tries}).")
                    elif _res == "done_off":
                        logger.set_override(_key, "off")
                        print(f"🚗 {_name}: värmen är avstängd i bilen.")
                    elif _res == "give_up_off":
                        logger.set_override(_key, "off")
                        print(f"🚗 {_name}: värmen stängde inte av efter flera försök - aviserar.")
                        notifier.send_emil(f"🔥 {_name}: värmen stängde inte av",
                                           f"Bilen svarade inte på stoppkommandot efter {car_climate_watch.MAX_TRIES + 1} försök på 12 minuter "
                                           f"(tillverkarens moln stängde aldrig klimatet). Prova igen, eller stäng av från tillverkarens app.")
                    elif _res == "ok":
                        print(f"🚗 {_name}: värmen är igång i bilen - håller temperaturen en timme från knapptrycket.")
                    elif _res == "refresh":
                        # Bilens läge kan vara gammalt (Tesla uppdaterar inte medan den sover): be om en färsk avläsning
                        _rb = (_ev.get("entities") or {}).get("refresh_button") or (_ev.get("entities") or {}).get("update_button")
                        threading.Thread(target=homeassistant.refresh_entity, args=(_cent, _rb), daemon=True).start()
                    elif _res == "done":
                        logger.set_override(_key, "off")
                        print(f"🚗 {_name}: värmen har hållits en timme - uppföljningen avslutad.")
                    elif _res == "give_up":
                        logger.set_override(_key, "off")
                        print(f"🚗 {_name}: värmen startade inte efter flera försök - aviserar.")
                        notifier.send_emil(f"🥶 {_name}: värmen startade inte",
                                           f"Bilen svarade inte på värmekommandot efter {car_climate_watch.MAX_TRIES + 1} försök på 12 minuter "
                                           f"(tillverkarens moln startade aldrig klimatet). Prova igen, eller starta från tillverkarens app.")
                except Exception as _ce:
                    print(f"⚠️ Bilvärmen ({_cid}): {_ce}")
            
            def should_notify(key, default=True):
                val = all_overrides.get(key, "auto")
                if val == "auto": return default
                return val != "false"

            # --- OMLADDNINGSKNAPP ---
            force_ev_plan_recalc = False
            if all_overrides.get("force_ev_recalc") == "true":
                gpm_engine.ev_charging_since = {}
                force_ev_plan_recalc = True
                logger.set_override("force_ev_recalc", "false")
                print("🔄 Manuell omladdning (Tvingad av användare). Bygger om schemat!")

            # --- "Testa ditt system" (system_test.py): webben begär testet, motorn kör det i en egen tråd ---
            _st_req = all_overrides.get(system_test.OVERRIDE_REQ)
            if _st_req and _st_req != "false":
                logger.set_override(system_test.OVERRIDE_REQ, "false")
                try:
                    try:
                        _st_j = json.loads(_st_req)
                        _st_sel = _st_j.get("tests") if isinstance(_st_j, dict) else None      # "true" = alla
                    except ValueError:
                        _st_sel = None
                    _started, _why = system_test.start(_system_test_ctx(), _st_sel, logger.set_override, _ew_settings, shadow)
                    print("🧪 Systemtest startat." if _started else f"🧪 Systemtest startades inte: {_why}")
                except Exception as _ste2:
                    print(f"⚠️ Systemtest: {_ste2}")

            # --- Nattligt batteriprov (battery_power_test.py): på schema (standard 23:00) eller på begäran från webben ---
            try:
                _bp_req = all_overrides.get(battery_power_test.OVERRIDE_REQ)
                if _bp_req and _bp_req != "false":
                    logger.set_override(battery_power_test.OVERRIDE_REQ, "false")
                _bp_manual = bool(_bp_req and _bp_req != "false")
                if _bp_manual or battery_power_test.due(_ew_settings, now.replace(tzinfo=None), battery_power_test.max_w_by(battery_cfg)):
                    _bp_ctx = _bpt_ctx()
                    if _bp_ctx is not None and battery_cfg["control"] == "styr":
                        # Schemat (inte ägarens tryck) skriver aldrig i skuggläge.
                        _bp_ok, _bp_why = battery_power_test.start(_bp_ctx, _ew_settings, logger.set_override, shadow,
                                                                   scheduled=not _bp_manual)
                        print("🔋 Batteriprov startat." if _bp_ok else f"🔋 Batteriprov startades inte: {_bp_why}")
            except Exception as _bpe:
                print(f"⚠️ Batteriprov: {_bpe}")

            # --- SÄKERSTÄLL TVÅNGSVÄRME (Midnattsreset) ---
            try:
                with logger.get_db() as conn_main, conn_main.cursor() as cur_main:
                    cur_main.execute("SELECT spa_force_heat FROM system_settings WHERE id = 1")
                    row = cur_main.fetchone()
                    if row:
                        is_force = bool(row[0])
                        # FIX: spegla alltid DB-värdet först så cfg inte ärver gammalt get_settings()-värde
                        cfg["spa_force_heat"] = is_force
                        # FIX: nollställ tvångsvärmen en gång per dygn baserat på datum istället för exakt 23:59,
                        # så återställningen inte missas om minut 59 hoppas över (tung iteration/omstart).
                        if last_midnight_reset_date != now.date():
                            last_midnight_reset_date = now.date()
                            # Vald sluttid efter midnatt respekteras; bara
                            # äldre tvångsvärme utan framtida tid nollställs.
                            _until0 = timed_override.until(all_overrides, "spa_force_heat")
                            if is_force and not (_until0 and _until0 > time.time()):
                                cur_main.execute("UPDATE system_settings SET spa_force_heat = FALSE WHERE id = 1")
                                conn_main.commit()
                                cfg["spa_force_heat"] = False
                                logger.set_override("spa_force_heat_until", "")
                                all_overrides["spa_force_heat_until"] = ""
                                logger.set_override("spa_force_temp", "")
                                all_overrides["spa_force_temp"] = ""
                                print("🌙 Midnattsåterställning: Stänger av spabadets Tvångsvärme för det nya dygnet.")
                        # #877: synlig expiry (appen sätter spa_force_heat_until till midnatt).
                        _spa_until = timed_override.until(all_overrides, "spa_force_heat")
                        if cfg.get("spa_force_heat") and _spa_until is not None and time.time() >= _spa_until:
                            cur_main.execute("UPDATE system_settings SET spa_force_heat = FALSE WHERE id = 1")
                            conn_main.commit()
                            cfg["spa_force_heat"] = False
                            logger.set_override("spa_force_heat_until", "")
                            all_overrides["spa_force_heat_until"] = ""
                            logger.set_override("spa_force_temp", "")
                            all_overrides["spa_force_temp"] = ""
                            print("⏱️ Spabadets tvångsvärme: tiden gick ut - tillbaka till Auto.")
            except Exception as e:
                print(f"❌ Kunde inte läsa spa_force_heat från databasen: {e}")

            raw_ev_schedule = settings.get_ev_schedule(car_ids)
            ev_schedule = {car: {int(k): v for k, v in days.items() if str(k).isdigit()} for car, days in raw_ev_schedule.items()}

            # Uppdatera väderprognos var 4:e timme
            if last_weather_update is None or (now.hour % 4 == 0 and last_weather_update != now.hour):
                # FIX: fånga returvärdet och larma vid upprepade misslyckanden (likt SolarEdge/pump-offline)
                weather_ok = False
                try:
                    weather_ok = asyncio.run(asyncio.to_thread(weather.update_forecast))
                except Exception as e:
                    print(f"❌ Fel vid väderuppdatering: {e}")
                last_weather_update = now.hour
                if weather_ok:
                    if weather_update_alerted:
                        notifier.send_emil("✅ Väderprognos Online", "SMHI-prognosen uppdateras igen.")
                    weather_update_fail_count = 0
                    weather_update_alerted = False
                else:
                    weather_update_fail_count += 1
                    # Två misslyckade försök i rad = prognosen ~8h gammal → larma en gång (dedup)
                    if weather_update_fail_count >= 2 and not weather_update_alerted:
                        notifier.send_emil("⚠️ Väderprognos Offline", "Kunde inte hämta SMHI-prognosen vid upprepade försök. Sol-/värmeoptimering kan vara baserad på gammal data.")
                        weather_update_alerted = True

            # Solcellsgräns Watchdog
            raw_solar_limit = solar_driver.get_export_limit_pct()
            # Bara växelriktare som går att begränsa har en gräns att tappa (#134: förut larmade "SolarEdge Limit Offline"
            # i hus utan SolarEdge - och utan solceller alls)
            if raw_solar_limit is None and not solar_driver.supports_curtailment():
                current_solar_limit_pct = 100.0
            elif raw_solar_limit is None:
                current_solar_limit_pct = 100.0
                if solar_modbus_offline_since is None:
                    solar_modbus_offline_since = now
                elif (now - solar_modbus_offline_since) > timedelta(minutes=10) and not last_solar_modbus_error_notified:
                    notifier.send_emil("⚠️ Solcellernas exportgräns offline", "Kunde inte läsa växelriktarens exportgräns. Antar 100 % produktion.")
                    last_solar_modbus_error_notified = True
            else:
                current_solar_limit_pct = raw_solar_limit
                solar_modbus_offline_since = None
                last_solar_modbus_error_notified = False

            # Bilarna ur installationen (drivrutin per bil, house_config.yaml evs[]) - inga bilnamn i motorn
            car_data = {}
            for _drv in car_drivers:
                try:
                    car_data[_drv.id] = _drv.read_state() or {}
                except Exception as _cde:
                    print(f"❌ Bilen {_drv.id} kunde inte läsas: {_cde}")
                    car_data[_drv.id] = {}
            if not _soc_mem["loaded"]:
                _load_last_known_soc()
                _po = list(physical_charger_drivers)
                ha_publisher.CHARGER_CARS = [(default_car_per_charger.get(_po[k]) if k < len(_po) else None) or f"laddbox_{k + 1}" for k in range(2)]
                ha_publisher.start()   # startar bakgrundstråden en gång
                _seed_sensor_watch()
            car_soc_stale = {c: _remember_soc(c, car_data.get(c), now) for c in car_ids}
            car_soc = {c: (car_data.get(c) or {}).get("soc") for c in car_ids}

            if _cached_ev_profiles_time is None or (now - _cached_ev_profiles_time) > timedelta(hours=6):
                _order = list(physical_charger_drivers)
                for _c in car_ids:
                    # Bilens hemmaladdbox i installationens ordning: första loggas som ev_status, andra ev_carport_status
                    _home = next((p for p, c in default_car_per_charger.items() if c == _c), None)
                    _idx = _order.index(_home) if _home in _order else car_ids.index(_c)
                    _cached_ev_profiles[_c] = learning.get_ev_habit_profile(_c, status_col="ev_status" if _idx == 0 else "ev_carport_status")
                _cached_ev_profiles_time = now

            if _cached_outdoor_avg_time is None or (now - _cached_outdoor_avg_time) > timedelta(hours=4):
                _cached_outdoor_avg_5d = logger.get_outdoor_temp_avg_5d()
                _cached_outdoor_avg_time = now

            p_peaks = logger.get_monthly_power_peaks()

            # Beräkna minutsnitt
            # #800: inga mätarsampel denna minut = elmätaren svarade inte. Det är
            # saknad data (None), inte 0 W netto - förut loggades/planderades det
            # som ett hus i perfekt balans. Fasströmmarna gjorde redan så.
            avg_net = round(sum(fast_net)  / len(fast_net),  1) if fast_net else (
                round(sum(slow_net) / len(slow_net), 1) if slow_net else None)
            slow_net.clear()
            avg_hl1 = round(sum(fast_hl1) / len(fast_hl1), 1) if fast_hl1 else None
            avg_hl2 = round(sum(fast_hl2) / len(fast_hl2), 1) if fast_hl2 else None
            avg_hl3 = round(sum(fast_hl3) / len(fast_hl3), 1) if fast_hl3 else None
            last_net_w = fast_net[-1] if fast_net else None
            fast_net.clear(); fast_hl1.clear(); fast_hl2.clear(); fast_hl3.clear()

            consumed_kwh = 0.0
            current_kwh = None

            # Asynkron inhämtning av pump och pris
            heat_pump_driver.tick()                         # släpper en tidsbegränsad paus (Matter-lagret) när tiden gått ut
            telemetry.maybe_send_daily(house_cfg)           # daglig "aktiv"-signal
            telemetry.maybe_poll_log_request(house_cfg)     # #559: fullständig logg bara om en administratör bett om den
            telemetry.maybe_poll_ha_support(house_cfg)      # HA-ögonblicksbild bara medan ägarens supportåtkomst gäller
            try:
                import genomlysning
                genomlysning.maybe_send(house_cfg)           # #986: anonym felrapportering, högst en gång per dygn
            except Exception:
                pass
            try:
                import onboarding_reminder
                onboarding_reminder.maybe_notify(house_cfg)  # en påminnelse efter 1 dygn utan mål
            except Exception:
                pass
            try:
                import planner_next_step
                planner_next_step.maybe_notify()  # planner-väntande >= 1 dygn: ett konkret nästa steg, en gång
            except Exception:
                pass
            try:
                shadow.maybe_nudge(house_cfg)               # #862: påminn hushåll i skuggläge efter 3 dygn
            except Exception:
                pass
            _publish_ftw_status()                           # FTW-enheter som inte svarar syns på Översikt (#184-#186)
            try:
                import update_trial
                update_trial.boot_self_check(os.environ.get("APP_VERSION", ""))
                import update_check
                # Autouppdatering på som standard för alla (opt-out):
                # tillägget ber HA installera med backup i lugnt nattfönster.
                # Docker sköts av uppdateringsvakten, aldrig härifrån.
                update_trial.maybe_auto_addon(update_check.status())
                update_check.notify_if_new()                # en avisering per ny version (kollas högst var sjätte timme)
                update_check.notify_android_if_new()        # ny Android-APK aviseras en gång per version
            except Exception:
                pass
            try:
                import portal_notify
                portal_notify.maybe_notify()                # engångsnotis om frivillig registrering (bara oregistrerade, dagtid)
            except Exception:
                pass
            try:
                import shadow_report
                shadow_report.maybe_notify()                # beslut vid 14 dygn i skuggläge + rapport vid 30/60 räknade dygn (dagtid)
            except Exception:
                pass
            try:
                import auto_sharp
                auto_sharp.maybe_tick(house_cfg)            # skarpt automatiskt om 7 dagar om allt ser bra ut (Emil 2026-12-27, opt-out i kortet)
            except Exception:
                pass
            try:
                import monthly_report
                monthly_report.maybe_send_due()             # månadsrapport Kvittot (#954): frys förra månaden den 2:a, notis + mail
            except Exception:
                pass
            try:
                import lamp_menu
                # Lampmenyns scheman (#889, premium vid registrering) körs lokalt mot HA -
                # plannern/molnet behöver inte svara, och körhistoriken överlever omstart.
                def _lamp_send(ents, action):
                    resp = homeassistant.post_service(f"homeassistant/turn_{action}", {"entity_id": ents}, timeout=15)
                    if getattr(resp, "shadow_blocked", False):
                        print(f"🕶️ Skuggläge: lampschemat hade {'tänt' if action == 'on' else 'släckt'} {', '.join(ents)}")
                    else:
                        print(f"💡 Lampschema: {'tände' if action == 'on' else 'släckte'} {', '.join(ents)}")
                    return resp
                if not control_owners.lamps_off():
                    lamp_menu.run_due(now, homeassistant._states_cache, _lamp_send,
                                      weather.LATITUDE, weather.LONGITUDE)
            except Exception as _le:
                print(f"⚠️ Lampschema misslyckades: {_le}")
            def _support_rate_now():
                try:
                    import electricity_support
                    return electricity_support.cached_rate(nordpool.cost_settings(), now)
                except Exception:
                    return None
            async def fetch_heavy_data():
                return await asyncio.gather(
                    asyncio.to_thread(heat_pump_driver.read_sensors),
                    asyncio.to_thread(nordpool.get_price_info, cfg["cheap_hours_count"]),
                    asyncio.to_thread(_support_rate_now),
                )
            pump_data, price_tuple, support_rate = asyncio.run(fetch_heavy_data())
            # #900: mätareditorns pumpmätare (total/faser) vinner och märks som
            # elmätare; huvudmätarbytet slår igenom utan omstart.
            try:
                import pump_meter as _pm
                _med = _pm.load(house_cfg)
                _main_ent = _pm.main_entity(_med)
                if _main_ent != _meter_editor_main[0]:
                    _meter_editor_main[0] = _main_ent
                    _pm_ents = house_config.power_meter_entities(house_cfg)
                    if _main_ent:
                        _pm_ents = {**_pm_ents, "power_w": _main_ent}
                    homeassistant.configure_power_meter(_pm_ents)
                    print(f"🔌 Huvudmätare från mätareditorn: {_main_ent or 'house_config'}")
                _pump_ents = _pm.pump_entities(_med)
                if _pump_ents and pump_data is not None:
                    _readings = []
                    for _ent in _pump_ents:
                        _attrs = ((homeassistant._states_cache.get(_ent) or {}).get("attributes") or {})
                        _readings.append((homeassistant._get_numeric_state(_ent),
                                          _attrs.get("unit_of_measurement"), _attrs.get("device_class"),
                                          _attrs.get("state_class")))
                    _meter_w = _pm.sum_w(_readings)
                    if _meter_w is not None:
                        pump_data = dict(pump_data, compressor_power_w=_meter_w,
                                         compressor_power_source="elmätare")
            except Exception as _me:
                print(f"⚠️ Mätareditorn kunde inte tillämpas: {_me}")
            _hw_data = pump_data or {}
            if hot_water_driver is not heat_pump_driver and hot_water_runtime.selected(house_cfg):
                try:
                    _hw_data = hot_water_driver.read_sensors() or {}
                except Exception:
                    _hw_data = {}
                pump_data = dict(pump_data or {}, **{k: _hw_data.get(k) for k in
                    ('hot_water_boost_active', 'hot_water_boost_sample_at')})
            if pump_data:
                pump_data = dict(pump_data, **hot_water_power.read(house_cfg.get("heat_pump") or {},
                                                                pump_data, homeassistant._states_cache))
            # Beräknad HGW (#587): Husdata saknar HGW-register. Bara för thermia_husdata
            # med heat_pump.hgw_estimated: true i house_config (pumpar utan HGW, t.ex.
            # Antons Atria, rörs inte). Märks hgw_estimated så UI:t aldrig låtsas mätvärde.
            try:
                _hp_cfg = house_cfg.get("heat_pump") or {}
                if pump_data and pump_data.get("hgw_running") is None \
                        and _hp_cfg.get("driver") == "thermia_husdata" and _hp_cfg.get("hgw_estimated"):
                    _hgw = _hgw_detector.update(
                        pump_data.get("compressor_running"), pump_data.get("hotwater_valve"),
                        pump_data.get("water_temp_top"), pump_data.get("hot_gas_temp"),
                        aux_heat=bool(pump_data.get("add_heat_1") or pump_data.get("add_heat_2")),
                        water_setpoint=pump_data.get("water_setpoint"))
                    if _hgw is not None:
                        pump_data = dict(pump_data, hgw_running=_hgw, hgw_estimated=1)
            except Exception as _hde:
                print(f"⚠️ HGW-beräkning: {_hde}")
            current_price, dynamic_limit, strategy, all_prices = price_tuple
            # Explicit nonessential devices only; never switch from yesterday's
            # fallback profile or a missing current interval. Prices use the
            # configured contract's complete import-price calculation.
            cut = ()
            if _plug_presence.active:
                try:
                    plug_presence.run(_plug_presence, now.timestamp())
                    cut = _plug_presence.switches_to_cut()
                except Exception as e:
                    print(f"Plug presence skipped: {type(e).__name__}")
            if _smart_plugs.devices:
                try:
                    _plug_price = smart_plugs.policy_price(current_price, strategy, now, nordpool.planning_buy_price)
                    smart_plugs.run(_smart_plugs, _plug_price, now.timestamp(), cut)
                except Exception as e:
                    print(f"Smart plug policy skipped: {type(e).__name__}")
                # #217: read-only status/besparingsvy i webben. Publicering kan
                # aldrig påverka styrningen (egen tråd, fel sväljs i Publisher).
                _smart_plug_status.submit(_smart_plugs, cut, now.timestamp(), shadow=shadow.active())

            # Notis (deduppad per dygn) om vi kör på gårdagens prisprofil pga prisbortfall
            if strategy and strategy.get("price_fallback") and last_price_fallback_notify_date != now.date():
                if should_notify("notify_price_tip", True):
                    notifier.alert_price_fallback()
                last_price_fallback_notify_date = now.date()

            next_quarter_time = now + timedelta(minutes=15)
            next_price = nordpool.get_price_at(next_quarter_time)

            # Husdata Watchdog
            if pump_data is None:
                if pump_offline_since is None:
                    pump_offline_since = now
                elif (now - pump_offline_since).total_seconds() >= 60:
                    if last_pump_offline_notify_time is None or (now - last_pump_offline_notify_time) > timedelta(hours=2):
                        notifier.alert_offline("Husdata / Värmepump")
                        last_pump_offline_notify_time = now
            else:
                if pump_offline_since is not None:
                    if last_pump_offline_notify_time is not None:
                        notifier.send_emil("✅ Husdata Online", "Anslutningen till värmepumpen via Husdata har återupprättats!")
                    pump_offline_since = None
                    last_pump_offline_notify_time = None

            cloud_cover, wind_speed, wind_dir, forecast_temp = weather.get_current_weather()
            solar_now, solar_next = weather.get_solar_forecast_now_and_next(has_solar=HAS_SOLAR)
            # Solutsikt för husvärmen (Prio 5): sol de närmaste timmarna och nästa dagsljus värmer huset genom
            # fönstren, så motorn lagrar mindre värme då. Räknas om var 15:e minut (väderprognosen ändras inte oftare).
            if time.time() - _sun_cache["t"] > 900:
                try:
                    _sun_cache["soon"] = weather.sun_outlook(now, 4)
                    _sun_cache["day"] = weather.sun_outlook(now, 16)
                    _sun_cache["outdoor_forecast"] = weather.hourly_temps(now, 24)
                    _sun_cache["forecast_hour"] = now.replace(minute=0, second=0, microsecond=0)
                except Exception as _se:
                    print(f"⚠️ Solutsikt: {_se}")
                _sun_cache["t"] = time.time()

            # The forecast already uses the selected HA source or learned fallback.
            # Keep the profile for the clear-sky diagnostics below, without replacing
            # an external forecast with the internal model a second time.
            solar_profile = learning.get_solar_profile()
            
            solar_data   = solar_driver.read_production()
            ha_temps     = homeassistant.read_temperatures()
            # Laddboxarna ur installationen, i installationens ordning (den ordningen styr också loggkolumnerna)
            physical_charger_data = {}
            for _pid, _pdrv in physical_charger_drivers.items():
                try:
                    physical_charger_data[_pid] = _pdrv.read_state()
                except Exception as _ce:
                    print(f"⚠️ Laddbox {_pid}: kunde inte läsas: {_ce}")
                    physical_charger_data[_pid] = None
            _charger_list = [physical_charger_data.get(p) for p in physical_charger_drivers]
            gecko_data   = spa_driver.read_state()
            spa_power_data = spa_driver.read_power_detail() if HAS_SPA else {}
            spa_power_w  = reading.power_w(spa_power_data.get('total_w'), "spabadets effektgivare", lo=0.0) if HAS_SPA else None
            # Spa-säkerhet: larma (strypt 1/timme) om skyddssensorerna slår till.
            _spa_faults = [k for k in ('overcurrent', 'overvoltage', 'overheated', 'power_exceeded')
                           if spa_power_data.get(k)]
            if _spa_faults and (last_spa_safety_notify is None or (now - last_spa_safety_notify) > timedelta(hours=1)):
                _fmap = {'overcurrent': 'överström', 'overvoltage': 'överspänning',
                         'overheated': 'överhettning', 'power_exceeded': 'effekt överskriden'}
                notifier.send_emil("🛁⚠️ Spabad-säkerhet",
                                   f"Spabadets skyddssensor(er) har löst ut: {', '.join(_fmap[f] for f in _spa_faults)}.")
                last_spa_safety_notify = now
            # Spabadets felkod (spa.entities.error, t.ex. Geckos "OverTemp"): meddela när det kommer ett NYTT fel
            try:
                _spa_err_e = ((house_cfg.get("spa") or {}).get("entities") or {}).get("error")
                if HAS_SPA and _spa_err_e:
                    _seen = _ew_settings.get(spa_error_watch.KEY)
                    _new_seen, _msg = spa_error_watch.step(homeassistant._get_raw_state(_spa_err_e), _seen)
                    if _new_seen != _seen:
                        _ew_settings.update(**{spa_error_watch.KEY: _new_seen})
                    if _msg:
                        notifier.send_emil("🛁⚠️ Spabadet rapporterar fel",
                                           f"Spabadet visar felet \"{_msg}\". Kolla badets panel eller dess app. Spabadets värme "
                                           f"kan vara påverkad.", {"tag": "spa_error"}, key="spabad")
            except Exception as _see:
                print(f"⚠️ Spabadets felkod: {_see}")
            # Värmepumpens tillsats (elpatron): notis när steg 1/2 slår på (realtid, Husdata-register 26/27); pumpar utan
            # de registren faller tillbaka på räknarna för tillsatsdrift
            try:
                if pump_data:
                    if pump_data.get("add_heat_1") is not None or pump_data.get("add_heat_2") is not None:
                        _ast = _ew_settings.get(aux_heat_watch.STATE_KEY)
                        _anst, _asteps = aux_heat_watch.realtime(pump_data.get("add_heat_1"), pump_data.get("add_heat_2"),
                                                                 _ast, now.timestamp())
                        if _anst != _ast:
                            _ew_settings.update(**{aux_heat_watch.STATE_KEY: _anst})
                        if _asteps:
                            # Egen tagg per steg: steg 2-notisen ska inte skriva över steg 1-notisen på telefonen.
                            notifier.send_emil("🔥⚡ Värmepumpen kör på tillsats",
                                               aux_heat_watch.message_realtime(_asteps, pump_data.get("add_heat_pct"),
                                                                               pump_data.get("degree_minutes"), current_price),
                                               {"tag": "aux_heat_" + "".join(str(s) for s in _asteps)},
                                               key="tillsats")
                    else:
                        _aseen = _ew_settings.get(aux_heat_watch.KEY)
                        _anew, _ainc = aux_heat_watch.step(pump_data.get("aux_runtime_h"), pump_data.get("aux_runtime_2_h"), _aseen)
                        if _anew != _aseen:
                            _ew_settings.update(**{aux_heat_watch.KEY: _anew})
                        if _ainc:
                            notifier.send_emil("🔥⚡ Värmepumpen kör på tillsats",
                                               aux_heat_watch.message(_ainc, pump_data.get("degree_minutes"), current_price),
                                               {"tag": "aux_heat"}, key="tillsats")
            except Exception as _ahe:
                print(f"⚠️ Tillsatsbevakning: {_ahe}")
            # HGW (hetgasvarmvatten): telefonnotis vid start, på som standard (av under Inställningar -> Notiser -> HGW)
            try:
                if pump_data and pump_data.get("hgw_running") is not None:
                    _hst = _ew_settings.get(hgw_watch.STATE_KEY)
                    _hnst, _hnotify = hgw_watch.realtime(pump_data.get("hgw_running"), _hst, now.timestamp())
                    if _hnst != _hst:
                        _ew_settings.update(**{hgw_watch.STATE_KEY: _hnst})
                    if _hnotify and hgw_watch.is_enabled(_ew_settings.get("notify_hgw")):
                        notifier.send_emil(
                            "🔥💧 HGW aktivt på värmepumpen (beräknat)" if pump_data.get("hgw_estimated") else "🔥💧 HGW aktivt på värmepumpen",
                            hgw_watch.message(
                                pump_data.get("water_temp_top") or pump_data.get("water_temp"),
                                pump_data.get("hot_gas_temp"),
                                pump_data.get("forward_temp"),
                                pump_data.get("return_temp"),
                            ),
                            {"tag": "hgw_active"},
                            key="hgw",
                        )
            except Exception as _hge:
                print(f"⚠️ HGW-bevakning: {_hge}")
            # Hushållsmaskiner ur installationen (appliances: [{name, entity}]) - "startad"-notis, inget fast märke
            appliance_states = {a["name"]: homeassistant._get_raw_state(a["entity"])
                                for a in (house_cfg.get("appliances") or []) if isinstance(a, dict) and a.get("name") and a.get("entity")}
            # Bilarnas position (entities.tracker per bil i installationen)
            trackers = {}
            for _ev in house_cfg.get("evs", []) or []:
                _tr = (_ev.get("entities") or {}).get("tracker")
                if _ev.get("id") and _tr:
                    trackers[f"{_ev['id']}_lat"] = homeassistant._get_numeric_attribute(_tr, "latitude")
                    trackers[f"{_ev['id']}_lon"] = homeassistant._get_numeric_attribute(_tr, "longitude")

            # Spabad Watchdog (bara med ett spabad i installationen - annars såg "inget spa" ut som "spa offline", #123)
            if HAS_SPA and not control_owners.spa_off() and (gecko_data is None or gecko_data.get("current_temp") is None):
                if spa_offline_since is None:
                    spa_offline_since = now
                    print("📡 Spabad verkar offline. Startar 15-minuters timer för återstart...")
                elif (now - spa_offline_since) >= timedelta(minutes=15):
                    print("📡 Spabad offline > 15 min. Initierar omstart av smartpluggen!")
                    spa_offline_since = now 
                    if spa_reboot_stage == 0:
                        notifier.send_emil("📡 Spabad frånkopplat", "Spabadet har tappat anslutningen i över 15 minuter. Påbörjar automatisk återstart.")
                    elif spa_reboot_stage == 2:
                        notifier.send_emil("🚨 Spabad Offline", "Kunde fortfarande inte återställa kontakten med spabadet efter flera omstarter.")
                    spa_reboot_stage += 1
                    
                    def reboot_plug_async():
                        spa_driver.set_plug_power(False)
                        time.sleep(10)
                        spa_driver.set_plug_power(True)
                    threading.Thread(target=reboot_plug_async).start()
            else:
                if spa_offline_since is not None:
                    print("✅ Spabad online igen! Nollställer återstartsekvensen.")
                    if spa_reboot_stage > 0 and all_overrides.get("notify_spa_reconnect", "auto") != "false":
                        notifier.send_emil("✅ Spabad återanslutet", "Anslutningen till spabadet har återupprättats efter omstart!")
                    spa_offline_since = None
                    spa_reboot_stage = 0

            # Tappad kontakt för bil, laddbox, sol och elmätare (Teslan var borta 82 h i december utan larm).
            try:
                for _ct, _cm, _ck in _contact_watch.update(house_cfg, homeassistant.states_snapshot(fetch=False), now):
                    print(f"{_ct}: {_cm}")
                    notifier.send_emil(_ct, _cm, key=_ck)
            except Exception as _cwe:
                print(f"⚠️ Kontaktvakten: {type(_cwe).__name__}: {_cwe}")
            # #1021: namnbyte i HA följs via entitetsregistret (en gång i timmen), notis en gång per byte.
            try:
                import entity_follow as _ef
                for _old, _new in _ef.tick(house_cfg, now):
                    print(f"ℹ️ {_ef.message(_old, _new)}")
                    notifier.send_emil("Entitet bytte namn", _ef.message(_old, _new), key="system")
            except Exception as _efe:
                # Ett fel här får aldrig bli 1 440 loggrader/dygn (299x i
                # Pavans logg): första + en gång i timmen med antal.
                _ef_err = globals().setdefault("_entity_follow_err", {"n": 0, "at": 0.0})
                _ef_err["n"] += 1
                if _ef_err["n"] == 1 or time.time() - _ef_err["at"] >= 3600:
                    _ef_err["at"] = time.time()
                    print(f"⚠️ Entitetsföljaren: {type(_efe).__name__}: {_efe}"
                          f" ({_ef_err['n']} gånger)")

            # Handshake och Bilallokering (Steg 4:4 - generisk, se smartbox/ev_handshake.py)
            physical_charger_connected = {p: charger_connected(d) for p, d in physical_charger_data.items()}

            # FIX: Teslans charging_state är platsoberoende (sant även vid supercharger borta) →
            # grinda plugged på GPS-hemma så en bil som laddar BORTA inte snor en hemma-laddare.
            def _gps_home_or_unknown(lat, lon):
                if lat is None or lon is None:
                    return True
                return calc_distance(weather.LATITUDE, weather.LONGITUDE, lat, lon) <= 0.5

            # "Är kabeln i?" är äkta bilspecifikt (olika märken rapporterar det olika) - en liten
            # funktion per KÄNT bilmärke, inte en gissad gemensam formel (se ev_handshake.py:s
            # docstring för varför). Ett bilmärke utan egen detektering byggd ger bara False,
            # overksamt precis som en Null-drivrutin - kraschar inte.
            def _car_cable_plugged(car_id):
                """Kabel i hemma: bilens egen kabelgivare (1.0), laddstatus (charging/stopped/complete) eller - när
                bilintegrationen saknar kabelgivare - att bilens egen laddbox är upptagen och bilen är hemma (GPS).
                Bilens egen laddbox och tracker kommer från installationen. Samma regel som förut för Tesla/Leaf."""
                d = car_data.get(car_id) or {}
                lat, lon = trackers.get(f'{car_id}_lat'), trackers.get(f'{car_id}_lon')
                home = _gps_home_or_unknown(lat, lon)
                own_conn = physical_charger_connected.get(default_physical_for_car.get(car_id), False)
                state = str(d.get("charging_state")).lower()
                # Manuell bil (utan HA-integration) kan inte rapportera kabeln själv:
                # dess egen laddare ansluten är beviset, utan GPS-krav.
                cable = (d.get("plugged_in") == 1.0) or (state in ['charging', 'stopped', 'complete']) or (own_conn and home and lat is not None) or (own_conn and d.get("manual"))
                return cable and (home or own_conn)

            default_physical_for_car = {c: p for p, c in default_car_per_charger.items()}
            car_plugged = {car_id: _car_cable_plugged(car_id) for car_id in car_ids}
            ev_allocations = ev_handshake.resolve_charger_allocations(
                physical_charger_connected, car_plugged, ev_allocations, default_car_per_charger
            )
            if _charger_vehicle_entities:
                # Entiteten namnger bilen. Den vinner över både hemmabilen i configen och handskakningens gissning.
                _named = {pid: ev_handshake.car_id_from_name(homeassistant._get_raw_state(ent), _car_names)
                          for pid, ent in _charger_vehicle_entities.items()}
                ev_allocations = ev_handshake.apply_named_vehicles(ev_allocations, _named)
                _vsig = tuple(sorted((str(pid), car or "") for pid, car in _named.items()))
                if _last_vehicle_sig[0] is not None and _vsig != _last_vehicle_sig[0]:
                    force_ev_plan_recalc = True
                    _who = ", ".join(f"{pid}={car or 'ingen'}" for pid, car in _vsig)
                    print(f"🔌 Laddboxens bil ändrades ({_who}). Räknar om laddplanen.")
                _last_vehicle_sig[0] = _vsig

            car_charger_id = {}
            car_charger_data = {}
            swapped = False
            for car_id in car_ids:
                physical_id = next((p for p, c in ev_allocations.items() if c == car_id), None) or default_physical_for_car.get(car_id)
                car_charger_id[car_id] = physical_id
                car_charger_data[car_id] = physical_charger_data.get(physical_id)
                if physical_id != default_physical_for_car.get(car_id, physical_id):
                    swapped = True
            if swapped:
                ai_thoughts.append("🔄 Handskakning aktiv: Bilarna har bytt laddplats med varandra! GPM styr rätt box.")

            for _c in car_ids:
                update_soc_tracker(_c, car_data.get(_c), car_charger_data.get(_c), now, ev_schedule)

            # Smart Hemkomst GPS
            for car in car_ids:
                lat = trackers.get(f'{car}_lat')
                lon = trackers.get(f'{car}_lon')
                dist = calc_distance(weather.LATITUDE, weather.LONGITUDE, lat, lon)
                _g = ev_gps_state[car]
                _app, _g['closer_at'], _g['prev_dist'] = gps_home.approaching(
                    _g['approaching'], dist, _g['prev_dist'], _g['closer_at'], ev_connection_state[car]['connected'], now)
                if _app and not _g['approaching']:
                    print(f"📍 GPS: {CAR_SPECS.get(car, {}).get('name', car)} närmar sig hemmet! (Avstånd: {dist:.1f} km). Förallokerar.")
                    force_ev_plan_recalc = True
                _g['approaching'] = _app
                
                if ev_gps_state[car]['approaching']:
                    ai_thoughts.append(f"📍 GPS: {CAR_SPECS.get(car, {}).get('name', car)} närmar sig hemmet ({dist:.1f} km bort). För-allokerar.")

            # Solinstrålning vs Prognos (CSI)
            # ROBUSTHET: SolarEdge-pv:n (solaredge_aktuell_effekt) fastnar ibland på stale värden
            # (t.ex. 5876 W minuter i rad) medan huset exporterar mer än så. Produktionen kan ALDRIG
            # vara mindre än nätexporten (fysik). Korrigera pv uppåt till minst exporten → räddar
            # house_consumption_w OCH den loggade pv:n (Ekonomi-sol-siffror). net från Tibber (U×I) är pålitlig.
            # Batteriet läses här (inte först vid husets förbrukning nedan): ett batteri som säljer till nätet står för
            # en del av exporten, och den får inte räknas som sol (#175: 7,7 kW "sol" mitt i natten).
            try:
                _battery_early = battery_driver.read_state() or {}
            except Exception:
                _battery_early = {}
            # #800: solgivare som saknas/svarar implausibelt (negativt, sentinel) är
            # okänd produktion (None) och loggas som NULL - inte 0 W. Utan solceller
            # i installationen är produktionen däremot verkligen 0.
            _raw_pv = reading.power_w((solar_data or {}).get('pv_power_w'), "solcellernas effektgivare",
                                      lo=0.0) if HAS_SOLAR else 0.0
            # Fryst men numerisk solgivare är okänd, inte färsk: samma
            # last_reported-koll som elmätaren, men 15 min (molnväxelriktare
            # rapporterar glest och ska inte fladdra till okänt).
            if HAS_SOLAR and _raw_pv is not None:
                _pv_ents = ((house_cfg or {}).get("solar") or {}).get("entities") or {}
                _pv_e = _pv_ents.get("pv_power_w")
                _pv_list = ([e.strip() for e in _pv_e.split(",")] if isinstance(_pv_e, str)
                            else _pv_e if isinstance(_pv_e, (list, tuple)) else [])
                _ages = [homeassistant.entity_age_s(e) for e in _pv_list if isinstance(e, str)]
                _ages = [a for a in _ages if a is not None]
                # Reservlista: färskaste källan räcker. Summa av flera
                # växelriktare: den äldsta avgör - en fryst del gör
                # totalen okänd, den är inte senaste värdet.
                _age = (max(_ages) if _pv_ents.get("sum_inverters") else min(_ages)) if _ages else None
                if _age is not None and _age > 900:
                    # #1193: oförändrat 0 W i bevisat mörker/snö är sant,
                    # inte dött (HA stämplar bara om vid ändring). Allt
                    # annat stale förblir okänt. Nollan märks uppskattad
                    # så den inte matar snöbeviset som mätning.
                    try:
                        import solar_snow as _solar_snow
                        _snow = _solar_snow.covered(now)
                    except Exception:
                        _snow = False
                    _raw_pv = solar_stale.stale_value(
                        _raw_pv, now, weather.LATITUDE, weather.LONGITUDE,
                        weather.LOCATION_SOURCE, _snow)
                    if _raw_pv == 0.0 and solar_data is not None:
                        solar_data['pv_estimated'] = True
            if solar_data is not None:
                solar_data['pv_power_w'] = _raw_pv
                if energy_balance.pv_floor_enabled(_ew_settings.get('pv_floor_from_export', True)):
                    _bat_pre = (energy_balance.plausible_battery_w(_battery_early.get("power_w"),
                                                                   getattr(battery_driver, "max_power_w", None))
                                if HAS_BATTERY else 0.0)
                    try:
                        _sun_up = weather.estimate_solar_w(0.0, now) > 0       # soluppgång-solnedgång: ingen sol finns i mörkret
                    except Exception:
                        _sun_up = True
                    _pv_floor = energy_balance.pv_floor_from_export(_raw_pv, avg_net, _bat_pre, _sun_up)
                    if _pv_floor is not None and (_raw_pv is None or _raw_pv < _pv_floor):
                        solar_data['pv_power_w'] = _pv_floor
                        # Golvet är en undre gräns ur exporten, inte en mätning:
                        # märks uppskattad så grafer/pengar inte låtsas annat.
                        solar_data['pv_estimated'] = True
            solar_prod_w = (solar_data.get('pv_power_w') if solar_data else None) if HAS_SOLAR else 0.0
            solar_is_shaky = False
            
            clear_sky_w = solar_profile.get((now.month, now.hour)) if solar_profile else None
            if clear_sky_w is None:
                clear_sky_w = weather.estimate_solar_w(0.0, now)
            
            if clear_sky_w > 1000 and solar_prod_w is not None and cloud_cover is not None:
                csi = solar_prod_w / clear_sky_w
                expected_csi = 1.0 - (cloud_cover / 100.0) * 0.85
                
                if abs(csi - expected_csi) > 0.30:
                    if last_ev_plan_time is None or (now - last_ev_plan_time) > timedelta(minutes=15):
                        force_ev_plan_recalc = True
                        print(f"☀️ Clear Sky Index Avvikelse! CSI={csi:.2f}, Prognos={expected_csi:.2f}. Tvingar omladdning.")
                
                try:
                    with logger.get_db() as conn_main, conn_main.cursor() as cur_main:
                        cur_main.execute("SELECT MAX(pv_power_w), MIN(pv_power_w) FROM sensor_log WHERE timestamp >= NOW() - INTERVAL '15 minutes'")
                        row = cur_main.fetchone()
                        if row and row[0] is not None and row[1] is not None:
                            solar_diff = row[0] - row[1]
                            if solar_diff > max(clear_sky_w * 0.35, 1500.0):
                                solar_is_shaky = True
                        if solar_prod_w is not None and solar_prod_w >= 5000.0:
                            solar_is_shaky = False
                except Exception as e:
                    print(f"❌ Fel vid CSI-varians-koll: {e}")

            # Morgongolv-vakt (2026-10-30): oberoende säkerhetsnät för "50% kl 06 varje dag".
            # Körs VARJE loop (inte bara var 15:e min) så vi hinner larma/tvinga i tid om allt annat failat.
            # Missad-laddning-notis (2026-11-12): efter deadline, med orsak (0 A till syskon / awaiting_start).
            for _car_id in car_ids:
                _soc = car_soc.get(_car_id)
                _plugged = ev_connection_state[_car_id]['connected'] or ev_gps_state[_car_id]['approaching']
                _check_morning_floor(_car_id, _soc, _plugged, now)
                _check_missed_charge(_car_id, _soc, _plugged, now)

            # #200: ändras "klar senast" i Home Assistant räknas planen om direkt (inte först vid nästa kvart)
            _ready_sig = str([((_EV_BY_ID.get(_c) or {}).get("entities") or {}).get("ready_by") and
                              homeassistant._get_raw_state(_EV_BY_ID[_c]["entities"]["ready_by"]) for _c in car_ids])
            if _ready_sig != _last_ready_sig[0]:
                if _last_ready_sig[0] is not None:
                    force_ev_plan_recalc = True
                _last_ready_sig[0] = _ready_sig
            # EV Plan
            if ev_charge_plan is None or now.minute % 15 == 0 or force_ev_plan_recalc or _away_plan_state["force_ev"]:
                _away_plan_state["force_ev"] = False
                last_ev_plan_time = now
                print("🧠 Beräknar ny EV-laddningsplan...")
                car_data_for_plan = {}
                for _c in car_ids:
                    car_data_for_plan[f"{_c}_soc"] = car_soc.get(_c)
                    car_data_for_plan[f"{_c}_phases"] = (car_charger_data.get(_c) or {}).get('phases')
                    car_data_for_plan[f"{_c}_plugged_in"] = ev_connection_state[_c]['connected'] or ev_gps_state[_c]['approaching']
                    car_data_for_plan[f"{_c}_completed"] = bool(ev_connection_state[_c].get('charge_completed'))
                    # #200: "klar senast" ur en valfri HA-entitet (evs[].entities.ready_by / ready_soc)
                    _rents = (_EV_BY_ID.get(_c) or {}).get("entities") or {}
                    car_data_for_plan[f"{_c}_ready_by"] = homeassistant.read_ready_by(_rents.get("ready_by"), now)
                    car_data_for_plan[f"{_c}_ready_soc"] = homeassistant._get_numeric_state(_rents["ready_soc"]) if _rents.get("ready_soc") else None
                    if car_data_for_plan[f"{_c}_ready_by"] is None:          # appens resplan (engångsmål, trip_plan.py)
                        _trip = trip_plan.parse(all_overrides.get(f"{_c}_trip"), now)
                        if _trip:
                            car_data_for_plan[f"{_c}_ready_by"], car_data_for_plan[f"{_c}_ready_soc"] = _trip
                    _rule = ev_rules.get(_c)                             # #427/#429
                    car_data_for_plan[f"{_c}_grid_allowed"] = _rule["grid"]
                    car_data_for_plan[f"{_c}_max_price"] = _rule["max_price"]
                    car_data_for_plan[f"{_c}_floor_soc"] = _rule["floor_soc"]   # #426: golvet per bil, mål utan klar-tid
                    car_data_for_plan[f"{_c}_open_soc"] = _rule["open_soc"]
                    car_data_for_plan[f"{_c}_open_until"] = ev_rules.open_until(now, _rule["max_wait_h"]) if _rule["open_soc"] else None
                _req_amps_now = {
                    _c: homeassistant._get_numeric_state(((_EV_BY_ID.get(_c) or {}).get("entities") or {}).get("charging_amps") or "")
                    for _c in car_ids
                }
                _eff_car_specs = ev_limits.effective_car_specs(CAR_SPECS, _req_amps_now)
                car_data_for_plan.update({
                    "car_ids": list(car_ids), "car_specs": _eff_car_specs,     # bilarna ur installationen (laddplanen har inga bilnamn)
                    "heating_model": _ev_heating_model(now), "has_solar": HAS_SOLAR,
                    "flex_reserved_kw": _flex_reserved_kw(),   # #782: spa/varmvatten före elbilen i budgeten
                })
                # Veckokoll 2026-12-30 punkt 2: laddplanen kläms till
                # samma tak som skyddet — obekräftad säkring ger aldrig
                # en plan över 16 A.
                _ev_cfg = dict(cfg, fuse_size_a=confirm_defaults.effective_fuse_a(
                    cfg.get('fuse_size_a', decisions.MAX_FUSE_A),
                    confirm_defaults.fuse_chosen(
                        house_cfg,
                        {"fuse_choice": _ew_settings.get("fuse_choice")})))
                try:    # effekttariffens gräns + nattvikt till EV-planen (#781); av = cfg som förut
                    _cap_plan = _capacity_tariff_plan(now)
                except Exception as _cte:
                    print(f"⚠️ Effektavgiften (EV-plan): {_cte}")
                    _cap_plan = None
                if _cap_plan:
                    _ev_cfg = dict(_ev_cfg, capacity_tariff_limit_kw=_cap_plan["weighted_today_kw"],
                                   capacity_tariff_night_weight=_cap_plan["night_weight"])
                ev_charge_plan = decisions.calculate_ev_charge_plan(now, ev_schedule, car_data_for_plan, _ev_cfg)
                try:
                    _persist_ev_plan(ev_charge_plan)
                except Exception as _e:
                    print(f"⚠️ Kunde inte spara laddplanen: {_e}")

            # Klimatschema Bil
            outdoor_temp_for_climate = pump_data.get("outdoor_temp") if pump_data else (forecast_temp or 10.0)
            climate_schedules = settings.get_climate_schedule(car_ids)
            away_mode_enabled = cfg.get("away_mode_enabled", False)
            away_return_date = cfg.get("away_return_date")  # FIX: saknades → NameError när bortaläge var på

            def handle_car_climate(car_id, sched, c_data, charger_data, climate_entity, outdoor_temp, dist_to_home):
                if not sched['enabled']: return
                is_connected = charger_connected(charger_data)
                is_home = dist_to_home <= 0.5
                if not is_connected and not is_home: return
                if away_mode_enabled: return 
                try:
                    # Nästa påslagna tid i veckoschemat (två tider per dag, olika varje dag, #598)
                    target_dt = car_climate_schedule.next_target(sched.get('week') or car_climate_schedule.default_week(True, sched['target_time']), now)
                    if target_dt is None:
                        return
                    c_state = c_data.get("climate_state") if c_data else "off"
                    c_temp = c_data.get("climate_temp") if c_data else None
                    # Tiden i förväg lärs ur bilens egna värmepass och räknas på hur kall bilen är nu (#598)
                    try:
                        preheat_window_mins, _pre_why = car_preheat.minutes(logger.get_db, car_id, outdoor_temp, c_temp,
                                                                              float(sched['target_temp']))
                    except Exception as _pe:
                        preheat_window_mins, _pre_why = learning.estimate_preheat_minutes(outdoor_temp), f"grundmodell ({_pe})"
                    mins_until = (target_dt - now).total_seconds() / 60.0
                    if 0 <= mins_until <= preheat_window_mins:
                        # Samma uppföljning som manuella knappen (#903): kommandogrinden skickar en gång,
                        # väntar 3 min, verifierar bilens verkliga läge och larmar om värmen inte startar.
                        # Tillståndet delas med hålltiden för samma sluttid, så återstart efter bilens
                        # eget avstängningspass fungerar både före sluttiden och under hålltiden.
                        if c_state in car_climate_schedule.OFF_STATES and (c_temp is None or c_temp < sched['target_temp']):
                            _want = "on"
                        elif c_state not in car_climate_schedule.OFF_STATES and c_temp is not None and c_temp >= sched['target_temp']:
                            _want = "off"
                        else:
                            _want = None
                        _act, _why = car_climate_schedule.gate(
                            _climate_hold.setdefault(car_id, {}), now, target_dt.isoformat(), _want, c_state)
                        if _act == "on":
                            print(f"🚗🔥 {car_id}: startar värmen {mins_until:.0f} min före {target_dt:%H:%M} "
                                  f"(behöver ca {preheat_window_mins:.0f} min, {_pre_why}; {_why})")
                            homeassistant.set_car_climate(climate_entity, "heat_cool", sched['target_temp'])
                        elif _act == "off":
                            print(f"🚗🔥 {car_id}: kupén har nått {sched['target_temp']:.0f} °C före {target_dt:%H:%M}, "
                                  f"stänger av värmen ({_why})")
                            homeassistant.set_car_climate(climate_entity, "off")
                        elif _act == "alarm":
                            print(f"🚗🔥 {car_id}: {_why} - aviserar.")
                            notifier.send_emil(f"🥶 {car_id.capitalize()}: värmen startade inte",
                                               f"Klimatschemat till {target_dt:%H:%M}: bilen svarade inte på "
                                               f"värmekommandot ({_why}). Prova igen, eller starta från tillverkarens app.")
                        elif _why:
                            print(f"🚗🔥 {car_id}: {_why}.")
                except Exception as e:
                    print(f"❌ Fel i klimatschema för {car_id}: {e}")

            def climate_hold(car_id, sched, c_data, charger_data, climate_entity, dist_to_home, refresh_button=None):
                """Håll bilen varm en vald tid efter sluttiden (#598): värm igen när kupén svalnat, sluta när bilen hämtats."""
                if not sched.get('enabled') or not sched.get('hold_min') or away_mode_enabled:
                    return
                try:
                    c_state = c_data.get("climate_state") if c_data else "off"
                    c_temp = c_data.get("climate_temp") if c_data else None
                    _ht = car_climate_schedule.hold_target(
                        sched.get('week') or car_climate_schedule.default_week(True, sched['target_time']), now, int(sched['hold_min']))
                    if _ht is None:
                        return
                    act, why = car_climate_schedule.hold_step(
                        _climate_hold.setdefault(car_id, {}), now, _ht, int(sched['hold_min']),
                        float(sched['target_temp']), c_state, c_temp, charger_connected(charger_data), dist_to_home > 0.5,
                        c_temp_age_s=(c_data or {}).get("climate_age_s"))
                    if why:
                        print(f"🚗🔥 {car_id}: {why}")
                    if act == "refresh":
                        # Fryst kupéavläsning under hålltiden: be bilen om en färsk (samma mekanism
                        # som manuella uppföljningen), i egen tråd så motorn inte väntar på molnet.
                        threading.Thread(target=homeassistant.refresh_entity,
                                         args=(climate_entity, refresh_button), daemon=True).start()
                    elif act == "on":
                        homeassistant.set_car_climate(climate_entity, "heat_cool", sched['target_temp'])
                    elif act == "off":
                        homeassistant.set_car_climate(climate_entity, "off")
                    elif act == "alarm":
                        notifier.send_emil(f"🥶 {car_id.capitalize()}: värmen startade inte",
                                           f"Hålltiden efter {_ht:%H:%M}: bilen svarade inte på värmekommandot "
                                           f"({why}). Prova igen, eller starta från tillverkarens app.")
                except Exception as e:
                    print(f"❌ Fel i hålltid för bilvärme {car_id}: {e}")

            # Varje bil med en klimatentitet i installationen (ingen hårdkodad bil, 2026-11-04). Avståndet ur bilens
            # device_tracker om den valts (entities.tracker), annars de gamla trackers-nycklarna.
            for _ev in house_cfg.get("evs", []) or []:
                _cid, _ents = _ev.get("id"), _ev.get("entities") or {}
                _cent = _ents.get("climate")
                if not _cid or not _cent:
                    continue
                try:
                    if _ents.get("tracker"):
                        _lat = homeassistant._get_numeric_attribute(_ents["tracker"], "latitude")
                        _lon = homeassistant._get_numeric_attribute(_ents["tracker"], "longitude")
                    else:
                        _lat, _lon = trackers.get(f"{_cid}_lat"), trackers.get(f"{_cid}_lon")
                    # Okänd position (trackern unavailable) = hemma, som i appens uppföljning ovan. Förut gav
                    # calc_distance 999 km och schemat hoppades tyst över (robusthetsgenomgången 2026-12-18).
                    _dist = 0.0 if (_lat is None or _lon is None) else calc_distance(weather.LATITUDE, weather.LONGITUDE, _lat, _lon)
                    _raw_climate = homeassistant._states_cache.get(_cent) or {}
                    _age_min = _ev_stop_mod.age_min(_raw_climate.get("last_reported") or _raw_climate.get("last_updated"), now)
                    _cstate = {"climate_state": homeassistant._get_raw_state(_cent),
                               "climate_temp": homeassistant._get_numeric_attribute(_cent, "current_temperature"),
                               "climate_age_s": _age_min * 60 if _age_min is not None else None}
                    handle_car_climate(_cid, climate_schedules.get(_cid, {'enabled': False}), _cstate, car_charger_data.get(_cid),
                                       _cent, outdoor_temp_for_climate, _dist)
                    climate_hold(_cid, climate_schedules.get(_cid, {'enabled': False}), _cstate, car_charger_data.get(_cid),
                                 _cent, _dist, _ents.get("refresh_button") or _ents.get("update_button"))
                except Exception as _hce:
                    print(f"❌ Klimatschemat för {_cid}: {_hce}")

            # Inomhustemperatur
            pump_indoor_temp = pump_data.get("indoor_temp") if pump_data else None
            # Innetemperatur ur användarens valda givare, med varje givares korrigering (t.ex. en givare som
            # visar 0,6 °C för mycket). Råvärdet loggas oförändrat.
            _indoor_sensors = homeassistant.indoor_sensors()
            SENSOR_LABELS = {x["key"]: x["label"] for x in _indoor_sensors}
            sensor_values = [(ha_temps.get(x["key"]) + float(x.get("offset") or 0)) if isinstance(ha_temps.get(x["key"]), (int, float)) else None
                             for x in _indoor_sensors]

            temps_to_avg = [t for t in sensor_values if t is not None and isinstance(t, (int, float)) and t > 0]
            indoor_sensors_missing = sum(1 for t in sensor_values if t is None or not isinstance(t, (int, float)) or t <= 0)   # valda givare som inte svarar: okända rum
            # Golvvakten: snittet av de två kallaste rummen (Emil 2026-11-15); en givare = den
            _low = sorted(temps_to_avg)[:2]
            indoor_low2 = (sum(_low) / len(_low)) if _low else None

            # Luftfuktighet: median (>=3 sensorer) annars medel; sparas i ha_temps så loggern tar med den.
            ha_hums = homeassistant.read_humidities()
            hums = [h for h in ha_hums.values() if isinstance(h, (int, float)) and 0 < h <= 100]
            if hums:
                ha_temps["indoor_humidity"] = round(statistics.median(hums) if len(hums) >= 3 else sum(hums) / len(hums), 1)
            for _k in ("matter_1", "matter_2", "matter_3", "esp"):
                ha_temps[f"hum_{_k}"] = ha_hums.get(_k)

            # Hälsokoll: varna när en sensor tystnat, och sammanfatta HA-avbrott när HA är tillbaka.
            try:
                if homeassistant.last_update_ok:   # ingen sensorvarning medan HA själv är nere (alla värden saknas då)
                    for _kind, _sname, _age in _sensor_watch.update({k: ha_temps.get(k) for k in SENSOR_LABELS}, now):
                        _lbl = SENSOR_LABELS[_sname]
                        if _kind == "lost":
                            notifier.send_emil("📡 Sensor har tystnat", f"{_lbl} har inte rapporterat på {health.fmt_duration(_age)}. Kontrollera batteri/anslutning. Medelvärdet för inomhustemperatur använder de sensorer som fungerar.")
                        else:
                            notifier.send_emil("✅ Sensor tillbaka", f"{_lbl} rapporterar igen (borta i {health.fmt_duration(_age)}).")
                _lev = _link_watch.update(homeassistant.last_update_ok, now)
                if _lev:
                    notifier.send_emil("🔌 Home Assistant var onåbar", f"Home Assistant var borta i {health.fmt_duration(_lev[1])} (från kl {_lev[2].astimezone(_local_tz()):%H:%M}). Under tiden kunde smartbox inte läsa sensorer eller styra bilklimat, spa och notiser via HA. Nu fungerar det igen.")
            except Exception as _he:
                print(f"⚠️ Hälsokoll misslyckades: {_he}")

            try:   # telemetrin: varifrån innetemperaturen kommer + avrundade temperaturer i dygnsrapporten
                telemetry.note_state(
                    indoor=(statistics.median(temps_to_avg) if len(temps_to_avg) >= 3 else sum(temps_to_avg) / len(temps_to_avg))
                    if temps_to_avg else pump_indoor_temp,
                    outdoor=(pump_data or {}).get("outdoor_temp"),
                    indoor_source="ha_sensors" if temps_to_avg else ("heatpump" if pump_indoor_temp is not None else "none"),
                    indoor_sensors=len(temps_to_avg),
                    indoor_entities=[x["entity"] for x in _indoor_sensors
                                     if x.get("entity") and isinstance(ha_temps.get(x["key"]), (int, float)) and ha_temps.get(x["key"]) > 0])
                # Bil-SOC timvis lokalt för veckokollens rimlighetsflagga
                # (alltid 100 %/målladdning); bara flaggan lämnar huset.
                _cdp_soc = globals().get("car_data_for_plan") or {}
                telemetry.note_car_socs(
                    car_soc,
                    {c: _cdp_soc.get(f"{c}_ready_soc") for c in car_soc})
            except Exception:
                pass
            # Skarp-grinden mot trasig grunddata (veckokoll punkt 4):
            # räknas om varje varv ur config + HA-cachen. I skuggläge
            # pausas ingenting extra (allt är redan skugga) och
            # tillståndet nollas så bannern aldrig ljuger om paus.
            try:
                if shadow.active():
                    _sharp_gate.clear()
                else:
                    _sharp_gate.refresh(
                        house_cfg, homeassistant.states_snapshot(fetch=False),
                        indoor_sensors=_indoor_sensors,
                        indoor_chosen=len(
                            homeassistant.sensor_config().get("indoor") or []))
            except Exception as _sge:
                print(f"⚠️ Skarp-grinden hoppade över: {_sge}")
            # Döda givare (punkt 3): sol/värme/innetemp/laddbox som är
            # unavailable/frusna. Räknas om varje varv; varningen skrivs
            # till ew_settings så webb/app visar samma sanning och den
            # försvinner av sig själv när givaren svarar med levande,
            # rörligt värde. Väckningen är bara läsning
            # (homeassistant.update_entity i tråd, nådatid + backoff i
            # dead_sensors) — ingen styrning, så den sker även i
            # skuggläge. Okänt läge (inga HA-states) rör ingenting:
            # ingen varning rensas på gissning.
            try:
                _dead_findings = _dead_sensors.find(
                    house_cfg, homeassistant.states_snapshot(fetch=False),
                    indoor_sensors=_indoor_sensors)
                if _dead_findings is not None:
                    _dead_out = _dead_watch.update(_dead_findings)
                    for _ent in _dead_out["wake"]:
                        print(f"📡 Död givare: ber Home Assistant läsa av {_ent} igen")
                        threading.Thread(
                            target=homeassistant.refresh_entity,
                            args=(_ent,), daemon=True).start()
                    for _rec in _dead_out["recovered"]:
                        print(f"✅ {_rec.get('label') or _rec.get('entity')} "
                              "svarar igen — varningen är rensad.")
                    _dead_public = _dead_sensors.public_state(
                        _dead_findings, _dead_out["attempts"])
                    _dead_key = repr(
                        (_dead_public or {}).get("rows"))
                    if _dead_key != _dead_state_key:
                        _dead_state_key = _dead_key
                        _ew_settings.update(
                            **{_dead_sensors.SETTING_KEY: _dead_public})
            except Exception as _dse:
                print(f"⚠️ Döda-givare-vakten hoppade över: {_dse}")
            # Pumpen lever om den svarar med något mätvärde - inte bara utetemperatur (#204: en climate-pump utan utegivare
            # räknades som tappad kontakt i all evighet, och vakthunden tvingade 21 °C och visade det som status)
            _pump_ok = bool(pump_data) and any(isinstance(v, (int, float)) and not isinstance(v, bool)
                                               for k, v in pump_data.items() if k != "_ts")
            if _pump_ok:
                last_heartbeat = now
            # Innetemperaturen ur de valda givarna även utan värmepump (issue #128: förut bara när pumpen svarade, så
            # utan pump - eller med en generisk climate-pump utan utegivare - blev den aldrig satt).
            if temps_to_avg:
                # Median (>=3 sensorer) tål en enskild avvikande givare (t.ex. en Timmerflotte i solen/vid värmekälla).
                if len(temps_to_avg) >= 3:
                    indoor_temp = statistics.median(temps_to_avg)
                else:
                    indoor_temp = sum(temps_to_avg) / len(temps_to_avg)
                last_valid_ha_temp_time = now
                last_valid_ha_temp = indoor_temp
                ha_temp_alert_sent = False
            elif _pump_ok or pump_indoor_temp is not None:
                # Givarna tappade en kort stund: behåll deras senaste värde (indoor_hold.HOLD) i stället för pumpens egen
                # innegivare, som på vissa pumpar bara är ett fast värde (Thermia/Husdata: 20,0 °C)
                indoor_temp, _ = indoor_hold.choose(None, pump_indoor_temp, bool(_indoor_sensors), last_valid_ha_temp,
                                                    last_valid_ha_temp_time, now)
                # Larma bara om det finns valda innegivare som har tystnat
                if _indoor_sensors and (now - last_valid_ha_temp_time) > timedelta(minutes=15) and not ha_temp_alert_sent:
                    notifier.alert_indoor_temp_sensor_offline()
                    ha_temp_alert_sent = True

            # Thermia ger water_temp_top, övriga drivrutiner (NIBE, HeishaMon, generisk) water_temp (#145)
            water_temp   = (pump_data.get("water_temp_top") if pump_data.get("water_temp_top") is not None
                            else pump_data.get("water_temp")) if pump_data else None
            if hot_water_driver is not heat_pump_driver and hot_water_runtime.selected(house_cfg):
                water_temp = _hw_data.get("water_temp")
            forward_temp = pump_data.get("forward_temp")      if pump_data else None
            return_temp  = pump_data.get("return_temp")       if pump_data else None
            calc_forward = pump_data.get("calc_forward_temp") if pump_data else None
            pump_operating_mode_from_pump = pump_data.get("operating_mode") if pump_data else None

            # ── SOMMARLÄGE-kontext (styr failsafe-återhämtning + växling nedan) ──────────
            # Strategi väljs på pumpens dashboard (override "summer_mode_strategy"):
            #   "hot_water" (default) = växla pumpen till Endast varmvatten (läge 4) på sommaren
            #   "heat_stop"           = behåll Auto men sänk Thermias värmestopp (reg 19)
            #   "off"                 = rör inget (manuellt läge)
            # is_summer via pumpens EGEN värmestopp-tröskel (samverkar med Thermia).
            summer_strategy = all_overrides.get("summer_mode_strategy", "hot_water")
            _heat_stop_reg  = pump_data.get('heat_stop_outdoor') if pump_data else None
            _summer_thr     = _heat_stop_reg if (_heat_stop_reg is not None and _heat_stop_reg > 0) else 14.0
            is_summer_now   = (_cached_outdoor_avg_5d is not None) and (_cached_outdoor_avg_5d >= _summer_thr)
            # Vid läge 0-failsafe: återställ till sommar-läget (4) om strategi A + sommar, annars Auto (1).
            _recover_mode   = 4 if (summer_strategy == "hot_water" and is_summer_now) else 1

            if pump_operating_mode_from_pump == 0:
                pump_zero_read_count += 1
                if pump_zero_read_count >= 3:
                    if last_pump_zero_notify_time is None or (now - last_pump_zero_notify_time) > timedelta(minutes=15):
                        _rn = notifier.PUMP_MODE_MAP.get(_recover_mode, str(_recover_mode))
                        notifier.send_emil("🚨 Värmepump i läge 0!", f"EnergyWizard upptäckte att pumpen var avstängd. Tvingar igång ({_rn}).")
                        last_pump_zero_notify_time = now
                    if heat_pump_driver.set_operating_mode(_recover_mode):
                        pump_operating_mode_from_pump = _recover_mode
                        last_sent_operating_mode = _recover_mode
                        logger.set_override("pump_operating_mode", "auto")
            elif pump_operating_mode_from_pump is not None:
                pump_zero_read_count = 0

            # FIX: borttagna döda läsningar ov_smart/ov_pump_mode (logiken nedan använder all_overrides)
            if pump_operating_mode_from_pump is not None and last_pump_operating_mode is not None and pump_operating_mode_from_pump != last_pump_operating_mode:
                ai_thoughts.append(f"⚙️ Pumpens driftläge ändrades från '{notifier.PUMP_MODE_MAP.get(last_pump_operating_mode, 'Okänt')}' till '{notifier.PUMP_MODE_MAP.get(pump_operating_mode_from_pump, 'Okänt')}'.")
            last_pump_operating_mode = pump_operating_mode_from_pump

            # ── SOMMARLÄGE-verkställighet ────────────────────────────────────────────────
            if summer_strategy != "off" and pump_data is not None and not control_owners.pump_self():
                # Sommarautomatiken är auktoritativ → nollställ ev. gammalt manuellt pumpläge
                # så den manuella overriden (längre ned) inte krigar mot växlingen.
                if all_overrides.get("pump_operating_mode", "auto") not in ("auto", ""):
                    logger.set_override("pump_operating_mode", "auto")
                    all_overrides["pump_operating_mode"] = "auto"

            if summer_strategy == "hot_water" and pump_operating_mode_from_pump is not None and not control_owners.pump_self():
                # A: Sommar → Endast varmvatten (läge 4). Ej sommar → Auto (läge 1).
                _target_mode = 4 if is_summer_now else 1
                if pump_operating_mode_from_pump != _target_mode:
                    if heat_pump_driver.set_operating_mode(_target_mode):
                        _mn = notifier.PUMP_MODE_MAP.get(_target_mode, str(_target_mode))
                        ai_thoughts.append(f"🌞 Sommarläge: växlar pump till '{_mn}' (5-dygnsmedel ute {_cached_outdoor_avg_5d:.1f}°C, tröskel {_summer_thr:.1f}°C).")
                        pump_operating_mode_from_pump = _target_mode
                        last_sent_operating_mode = _target_mode
                        if last_summer_switch_notify is None or (now - last_summer_switch_notify) > timedelta(hours=1):
                            notifier.send_emil("🌞 Sommarläge", f"EnergyWizard växlade pumpen till '{_mn}' (5-dygnsmedel ute {_cached_outdoor_avg_5d:.1f}°C).")
                            last_summer_switch_notify = now

            elif summer_strategy == "heat_stop" and not control_owners.pump_self():
                # B: Behåll Auto men styr Thermias värmestopp (reg 19). Mindre vattentätt än A.
                _summer_stop = float(cfg.get("summer_heat_stop_c", 13.0))
                if is_summer_now:
                    if _heat_stop_reg is not None and _heat_stop_reg > _summer_stop + 0.05:
                        # Spara vinterns värde första gången vi sänker, sänk sedan tröskeln.
                        if all_overrides.get("winter_heat_stop", "auto") in ("auto", ""):
                            logger.set_override("winter_heat_stop", f"{_heat_stop_reg:.1f}")
                        if heat_pump_driver.set_heating_start_temp(_summer_stop):
                            ai_thoughts.append(f"🌞 Sommarläge (Auto): sänker värmestopp {_heat_stop_reg:.1f}→{_summer_stop:.1f}°C.")
                else:
                    # Höst: återställ vinterns sparade värde om vi tidigare sänkt det.
                    _saved = all_overrides.get("winter_heat_stop", "auto")
                    if _saved not in ("auto", ""):
                        try:
                            _wv = float(_saved)
                            if _heat_stop_reg is not None and abs(_heat_stop_reg - _wv) > 0.05:
                                if heat_pump_driver.set_heating_start_temp(_wv):
                                    ai_thoughts.append(f"❄️ Höst: återställer värmestopp till {_wv:.1f}°C.")
                        except ValueError:
                            pass
                        logger.set_override("winter_heat_stop", "auto")

            # Byte BORT från en sommarstrategi lämnade pumpen i Endast varmvatten (läge 4) eller med sänkt värmestopp
            # (robusthetsgenomgången 2026-12-18). Det EnergyWizard självt satt återställs en gång när strategin byts.
            if not control_owners.pump_self() and pump_data is not None:
                if summer_strategy != "hot_water" and pump_operating_mode_from_pump == 4 and last_sent_operating_mode == 4:
                    if heat_pump_driver.set_operating_mode(1):
                        ai_thoughts.append("🌞 Sommarstrategin byttes: pumpen tillbaka från Endast varmvatten till Auto.")
                        pump_operating_mode_from_pump = 1
                        last_sent_operating_mode = 1
                _saved_ws = all_overrides.get("winter_heat_stop", "auto")
                if summer_strategy != "heat_stop" and _saved_ws not in ("auto", ""):
                    try:
                        _wv = float(_saved_ws)
                        if _heat_stop_reg is None or abs(_heat_stop_reg - _wv) <= 0.05 or heat_pump_driver.set_heating_start_temp(_wv):
                            ai_thoughts.append(f"🌞 Sommarstrategin byttes: värmestoppet tillbaka till {_wv:.1f}°C.")
                            logger.set_override("winter_heat_stop", "auto")
                            all_overrides["winter_heat_stop"] = "auto"
                    except ValueError:
                        logger.set_override("winter_heat_stop", "auto")

            outdoor_temp = pump_data.get("outdoor_temp") if pump_data else None
            if outdoor_temp is None and isinstance(ha_temps.get("ute"), (int, float)):
                outdoor_temp = ha_temps["ute"]            # vald utegivare när pumpen saknar egen (#128)
            # Huset = sol + nät - batteriets effekt (+ = laddar): laddar batteriet går en del av solen/nätet dit, laddar
            # det ur får huset mer än sol + nät (issue #125: översikten och historiken visade fel med batteri).
            # (_battery_early lästes före solkorrigeringen ovan, samma varv)
            # Orimlig/saknad batterieffekt (mer än 1,5 × batteriets max, standard 15 kW) är
            # okänd (None, loggas av reading.py): troligen fel givare, t.ex. energi i kWh
            # eller växelriktarens totala effekt (#139). Förut räknades den som 0 W, ett
            # stillastående batteri (#800). Inget batteri i installationen = verkligen 0.
            _bat_w = (energy_balance.plausible_battery_w(_battery_early.get("power_w"),
                                                         getattr(battery_driver, "max_power_w", None))
                      if HAS_BATTERY else 0.0)
            house_consumption_w = energy_balance.house_consumption_w(solar_prod_w, avg_net, _bat_w)
            # Ser mätaren elbilen? (ev_in_meter.py, kollas en gång per dygn) Om inte: bilen läggs till husets förbrukning
            # här, så att allt som drar av bilen längre ner (grundlast, prognoser, vad som drar strömmen) blir rätt.
            if time.time() - _EV_METER["at"] > 86400:
                _EV_METER["at"] = time.time()
                try:
                    _ans, _ratio, _n = ev_in_meter.from_db(logger.get_db)
                    if _ans is not None and _ans != _EV_METER["in"]:
                        print(f"🔌 Mätaren {'ser' if _ans else 'ser INTE'} elbilens laddning (kvot {_ratio}, {_n} laddtimmar).")
                        _ew_settings.update(ev_in_meter=_ans)
                        logger.set_override("ev_in_meter", "ok" if _ans else json.dumps({"text": ev_in_meter.text(_ans, _ratio)}, ensure_ascii=False))
                    if _ans is not None:
                        _EV_METER["in"] = _ans
                except Exception as _me:
                    print(f"⚠️ Kontrollen om mätaren ser elbilen: {_me}")
            if _EV_METER["in"] is False and house_consumption_w is not None:
                _evk = sum(((d or {}).get("power_kw") or 0.0) for d in _charger_list)
                house_consumption_w += 1000.0 * (_evk / 1000.0 if _evk > 100 else _evk)
            # Ett hus kan inte producera el: kraftigt negativ summa betyder att någon givare
            # har fel tecken eller enhet (#139). energy_balance ger då None (loggat) i
            # stället för 0 W (#800); delarna loggas här högst en gång i timmen.
            if house_consumption_w is None and None not in (solar_prod_w, avg_net, _bat_w):
                if last_house_neg_warn is None or (now - last_house_neg_warn) > timedelta(hours=1):
                    print(f"⚠️ Husets förbrukning blev implausibel (sol {solar_prod_w:.0f} + nät {avg_net:.0f} "
                          f"- batteri {_bat_w:.0f}). Kontrollera batteriets effektsensor: + ska "
                          f"betyda laddar (annars battery.power_invert: true) och enheten W eller kW.", flush=True)
                    last_house_neg_warn = now
            grid_import_w = max(0, avg_net) if avg_net is not None else None
            # #787: nettot solgrenarna ska se. Säljer batteriet exporterar huset, men det är
            # inte solöverskott - urladdningen dras bort (solar_net.py). _bat_w är redan
            # rimlighetsfiltrerad ovan (+ = laddar), solar_prod_w verklig produktion.
            # Verkliga nätet (avg_net) skickas separat som grid_net_w till gpm:s PI-reglering
            # och används oförändrat överallt där export/import i sig är det som räknas
            # (batteristyrning, husförbrukning, loggning).
            solar_net_w = solar_net.solar_attributed_net(avg_net, _bat_w, solar_prod_w)
            
            pi_p_term, pi_i_term = 0.0, 0.0
            if current_chosen_temp is not None and indoor_temp is not None:
                pi_p_term = round((current_chosen_temp / 10.0) - indoor_temp, 2)
            
            leg_temp = cfg.get("legionella_temp", 60.0)
            leg_max_days = cfg.get("legionella_days", 14)
            wt_norm = cfg.get("water_target_normal", 50.0)
            last_leg = get_last_legionella(leg_temp)
            days_since_leg = hot_water_hygiene.days_since(
                last_leg, _ew_settings.get("installed_at"), now=now)

            consumed_kwh_this_hour = homeassistant.read_hour_kwh()
            if consumed_kwh_this_hour is None:      # mätaren saknar timsensor: integrerat ur nettoeffekten
                consumed_kwh_this_hour = _hour_import["wh"] / 1000.0 if _hour_import.get("h") == now.replace(minute=0, second=0, microsecond=0) else 0.0
            if now.minute == 0:
                consumed_kwh_this_hour = 0.0

            is_high_load = settings.is_high_load_time(now)
            bas_limit, hog_limit = 0.0, 0.0
            old_limit = cfg.get("power_limit_kw", 0.0)
            try:
                with logger.get_db() as conn_main, conn_main.cursor() as cur_main:
                    cur_main.execute("SELECT column_name FROM information_schema.columns WHERE table_name='system_settings' AND column_name='power_limit_kw_bas'")
                    if cur_main.fetchone() is not None:
                        cur_main.execute("SELECT power_limit_kw_bas, power_limit_kw_hog FROM system_settings WHERE id = 1")
                        lim_row = cur_main.fetchone()
                        if lim_row:
                            bas_limit = float(lim_row[0] or 0.0)
                            hog_limit = float(lim_row[1] or 0.0)
            except Exception:
                pass

            if bas_limit == 0.0 and hog_limit == 0.0 and old_limit > 0:
                bas_limit, hog_limit = old_limit, old_limit
                
            power_limit_setting = hog_limit if is_high_load else bas_limit
            
            if power_limit_setting and power_limit_setting > 0:
                current_target_limit = float(power_limit_setting)
            else:
                bas_p1 = p_peaks.get('bas_p1', 0.0)
                bas_p2 = p_peaks.get('bas_p2', 0.0)
                bas_avg = (bas_p1 + bas_p2) / 2.0 if bas_p2 > 0 else bas_p1
                if bas_avg == 0: bas_avg = 10.0
                
                if is_high_load:
                    hog_p1 = p_peaks.get('hog_p1', 0.0)
                    hog_p2 = p_peaks.get('hog_p2', 0.0)
                    hog_avg = (hog_p1 + hog_p2) / 2.0 if hog_p2 > 0 else hog_p1
                    if hog_avg == 0: hog_avg = bas_avg
                    current_target_limit = hog_avg
                else:
                    current_target_limit = bas_avg

            # Effektavgift efter månadens högsta timmar (#141): gränsen för timmen = så högt som möjligt utan att snittet
            # av de N högsta timmarna går upp ett trappsteg (capacity_tariff.py). Ersätter den fasta gränsen när påslagen.
            try:
                _cap_plan = _capacity_tariff_plan(now)
                if _cap_plan and _cap_plan["limit_now_kw"] and _cap_plan["limit_now_kw"] != float("inf"):
                    current_target_limit = float(_cap_plan["limit_now_kw"])
            except Exception as _cte:
                print(f"⚠️ Effektavgiften (högsta timmar): {_cte}")

            power_limit_w = current_target_limit * 1000
            # "Aktiv" kräver att funktionen är påslagen — annars ljuger logg/API
            # (genomlysning 2026-12-16: active:true + enabled:false samtidigt).
            peak_shaving_active = 1 if (cfg.get("peak_shaving_enabled", True)
                                        and house_consumption_w is not None
                                        and house_consumption_w > power_limit_w) else 0
            force_heating_active = 1 if cfg.get("spa_force_heat", False) else 0
            watchdog_trips = 0 
            
            spa_schedule_active = cfg.get("spa_schedule_enabled", False)
            target_dt = cfg.get("spa_target_datetime")
            _spa_sched_temp = cfg.get("spa_target_temp", 38.0)
            # Badtider (spa_bath.py): utanför dem ligger badet på eco-golvet och värms inför nästa badtid. Ett manuellt
            # schema (spa_schedule_enabled) går före.
            spa_bath_note = None
            _in_bath, _next_bath = False, None
            if not (spa_schedule_active and target_dt and target_dt > now):
                _bath_mode = _ew_settings.get("spa_bath_mode") or "bath"     # "nobath": tider då man inte badar (Emil 2026-11-15)
                _in_bath, _next_bath, _bath_end = spa_bath.status(now, _ew_settings.get("spa_bath_windows"), _bath_mode)
                if _in_bath and _bath_mode == "nobath":
                    spa_bath_note = (f"Badtid till {_bath_end.strftime('%H:%M')} - håller badet varmt." if _bath_end
                                     else "Badtid - håller badet varmt.")
                elif _in_bath:
                    spa_bath_note = f"Badtid till {_bath_end.strftime('%H:%M')} - håller badet varmt."
                elif _next_bath is not None:
                    spa_schedule_active, _spa_sched_temp = True, cfg.get("spa_normal_temp", 38.0)
                    target_dt = _next_bath if (_next_bath - now) <= timedelta(hours=spa_bath.PLAN_AHEAD_H) else None
                    spa_bath_note = f"Nästa badtid {('mån','tis','ons','tor','fre','lör','sön')[_next_bath.weekday()]} {_next_bath.strftime('%H:%M')}"
                    if target_dt is None:
                        spa_should_heat_now = False
            
            if spa_schedule_active and target_dt and target_dt > now:
                if last_spa_schedule_eval_time is None or (now - last_spa_schedule_eval_time) > timedelta(minutes=14):
                    h_intercept, h_slope_out, h_slope_spa = learning.get_heating_rate_model()
                    cooling_k, _ = learning.get_cooling_rate_model()
                    spa_should_heat_now, _, _spa_quarters = decisions.spa_schedule_plan(
                        now, target_dt, gecko_data.get("current_temp", 38.0) if gecko_data else 38.0, 
                        _spa_sched_temp, h_intercept, h_slope_out, h_slope_spa, cooling_k, 
                        cfg.get("spa_max_temp", 40.0),
                        outdoor_temp or 0.0, cfg.get("spa_low_temp", 15.0),
                        peak_shaving=cfg.get("peak_shaving_enabled", True), has_solar=HAS_SOLAR
                    )
                    last_spa_schedule_eval_time = now
                    # #782: publicera värmekvartarna i flexprognosen så elbilen sprids runt dem.
                    # Bortaläge blockerar spavärme: reservera inga kvartar före uppvärmning/hemkomst.
                    _spa_entries = flex_load_forecast.quarter_entries(
                        "spa", _spa_quarters, _spa_heater_kw(cfg, spa_power_w))
                    if away_mode_enabled:
                        _ret = away_return_date
                        if _ret is not None and getattr(_ret, "tzinfo", None) is None:
                            _ret = _ret.replace(tzinfo=now.tzinfo)
                        _spa_entries = flex_load_forecast.filter_away(
                            _spa_entries,
                            away_recovery.view(True, _ret, cfg.get("away_target_temp"),
                                               indoor_temp, cfg.get("temp_cheap", 21.0), now),
                            tz=now.tzinfo)
                    _update_flex_plan("spa", _spa_entries)
            else:
                spa_should_heat_now = False
                _update_flex_plan("spa", [])   # ingen spa-plan: inga reserverade kvartar (#782)

            solar_w_roll_3h = 0.0
            try:
                with logger.get_db() as conn_main, conn_main.cursor() as cur_main:
                    cur_main.execute("SELECT AVG(pv_power_w) FROM sensor_log WHERE timestamp >= NOW() - INTERVAL '3 hours'")
                    row = cur_main.fetchone()
                    if row and row[0] is not None:
                        solar_w_roll_3h = float(row[0])
            except Exception:
                pass

            house_model = learning.get_house_cooling_rate_model()
            predicted_cooling_rate = learning.predict_house_cooling_rate(
                outdoor_temp or 0.0, wind_speed or 2.0, solar_prod_w or 0.0, solar_w_roll_3h, now.hour, house_model
            )
            expected_energy_wh = house_consumption_w * 1.0 if house_consumption_w is not None else None
            
            # --- BORTALÄGE ---
            away_recovering, away_mode_enabled = _evaluate_away_recovery(
                now, cfg, away_mode_enabled, away_return_date, indoor_temp, outdoor_temp, wind_speed
            )
            _away_ret = away_return_date
            if _away_ret is not None and getattr(_away_ret, "tzinfo", None) is None:
                _away_ret = _away_ret.replace(tzinfo=now.tzinfo)
            away_view = away_recovery.view(
                away_mode_enabled, _away_ret, cfg.get("away_target_temp"),
                indoor_temp, cfg.get("temp_cheap", 21.0), now)
            # Borta på/av/hemkomst ändrar batteriplanens last direkt, inte först
            # nästa kvart; EV-planen räknas om nästa varv (flexkvartarna ändras).
            _away_key = (bool(away_mode_enabled), bool(away_recovering),
                         away_view["return_at"].isoformat() if away_view and away_view.get("return_at") else None,
                         away_view["warmup_start"].isoformat() if away_view and away_view.get("warmup_start") else None)
            if _away_plan_state["key"] is not None and _away_plan_state["key"] != _away_key:
                _battery.update(plan=None, plan_at=None)
                _away_plan_state["force_ev"] = True
            _away_plan_state["key"] = _away_key
            # Pumpens egen varmvatten-spärr i bortaläge: sätts/hävs här, statusen
            # går till gpm (ärlig logg) och ew_settings (app/WD visar samma).
            # Manuell pump/varmvatten-överstyrning vinner alltid över spärren.
            _hw_block_status, _hw_block_log, _hw_block_legionella = (None, [], None)
            try:
                _hw_block_status, _hw_block_log, _hw_block_legionella = \
                    away_hot_water_block.AwayHotWaterBlock(_ew_settings).tick(
                        heat_pump_driver, away=bool(away_mode_enabled),
                        recovering=bool(away_recovering), shadow=shadow.active(),
                        permitted=(all_overrides.get("pump_smart_mode", "auto") != "manual"
                                   and all_overrides.get("hotwater", "auto") != "on"
                                   and not control_owners.hotwater_off()),
                        water_temp=water_temp, days_since_legionella=days_since_leg,
                        legionella_max_days=leg_max_days, legionella_temp=leg_temp)
                if _hw_block_status != _ew_settings.get("away_hw_block_status"):
                    _ew_settings.update(away_hw_block_status=_hw_block_status)
            except Exception as _hwb_exc:
                print(f"⚠️ Varmvatten-spärren: {_hwb_exc}")
            
            dynamic_base_load_profile = learning.get_base_load_profile()

            # Varmvatten AI
            hw_profile = learning.get_hot_water_habit_profile()
            hw_prob_now = hw_profile.get((now.weekday(), now.hour), 0.0)
            next_hr = now + timedelta(hours=1)
            hw_prob_next = hw_profile.get((next_hr.weekday(), next_hr.hour), 0.0)
            max_hw_prob = max(hw_prob_now, hw_prob_next)

            # Säkring Matematik
            # Laddboxarnas fasströmmar (alla laddboxar i installationen) dras av från husets last
            ev_l1 = sum(((d or {}).get('current_l1') or 0) for d in _charger_list)
            ev_l2 = sum(((d or {}).get('current_l2') or 0) for d in _charger_list)
            ev_l3 = sum(((d or {}).get('current_l3') or 0) for d in _charger_list)
            if _EV_METER["in"] is False:          # laddboxen sitter inte bakom mätaren: inget att dra av från fasströmmarna
                ev_l1 = ev_l2 = ev_l3 = 0

            hl1_non_ev = max(0, (avg_hl1 or 0) - ev_l1)
            hl2_non_ev = max(0, (avg_hl2 or 0) - ev_l2)
            hl3_non_ev = max(0, (avg_hl3 or 0) - ev_l3)
            house_load_excluding_ev_a = max(hl1_non_ev, hl2_non_ev, hl3_non_ev)

            # Termisk säkringsmodell: tak för bilarnas totala ström (None = ingen färsk Tibber-data,
            # gpm.py använder då den gamla formeln säkring - husets last).
            # Veckokoll 2026-12-30 punkt 2: obekräftad säkring (171 hus,
            # 94 på standard 25 A) får aldrig ge en farlig plan. Tills
            # ägaren valt storleken i bekräftelsekortet räknar skyddet
            # och planen med högst 16 A. Vald storlek rörs aldrig.
            _fuse_cfg["chosen"] = confirm_defaults.fuse_chosen(
                house_cfg, {"fuse_choice": _ew_settings.get("fuse_choice")})
            _fuse_cfg["fuse_a"] = confirm_defaults.effective_fuse_a(
                cfg.get('fuse_size_a', decisions.MAX_FUSE_A),
                _fuse_cfg["chosen"])
            _fuse_cfg["margin_a"] = float(cfg.get('fuse_safety_margin_a', 0.0) or 0.0)
            _fuse_charger_ids.clear()
            _fuse_charger_ids.update({c: i for c, i in car_charger_id.items() if i})
            _ev_phase_a = [0.0, 0.0, 0.0]
            for _cd in physical_charger_data.values():
                if _cd:
                    for _k, _key in enumerate(("current_l1", "current_l2", "current_l3")):
                        _ev_phase_a[_k] += float(_cd.get(_key) or 0)
            ev_fuse_cap_a = fuse_model.ev_cap_a(_fuse_cfg["fuse_a"], _ev_phase_a, margin_a=_fuse_cfg["margin_a"],
                                                pending_a=_ramp.pending_a("ev"))
            # Färsk fasvis mätdata? Grinden för laddning över huvudsäkringen
            # (fuse_guard.over_fuse_gate, FTW #2545) kräver det vid ordern;
            # stale-reserven nedan (<=10 A) får aldrig öppna den.
            _fuse_cap_fresh = ev_fuse_cap_a is not None
            if ev_fuse_cap_a is None and (avg_hl1 is None or avg_hl2 is None or avg_hl3 is None):
                # Elmätaren svarar inte: husets ström är okänd (räknades förut som 0 A = hela säkringen till bilen).
                # Ladda vidare, men försiktigt - inspirerat av FTW:s regel för gammal mätardata, se fuse_guard.py.
                _base_kw = learning.predict_base_load(now, dynamic_base_load_profile)
                ev_fuse_cap_a = fuse_guard.stale_ev_cap_a(_fuse_cfg["fuse_a"], _base_kw, _fuse_cfg["margin_a"])
                ai_thoughts.append(f"⚡ Elmätaren svarar inte: bilarna får högst {ev_fuse_cap_a} A tills mätdata finns igen "
                                   f"(husets last uppskattad till {_base_kw:.1f} kW).")
            elif ev_fuse_cap_a is not None:
                _filt = fuse_model.filtered_a()
                ai_thoughts.append(f"⚡ Säkringsmodell: termisk ström {'/'.join(f'{x:.1f}' for x in _filt)} A, bilarna får {ev_fuse_cap_a} A"
                                   + (" (håller, nyss strypt)" if fuse_model.in_recovery() else "") + ".")

            # Lastsidans mätpunkt (valfri): eget tak mot lastsidans säkring. Bilarna ligger bakom båda
            # mätpunkterna, så samma _ev_phase_a gäller; det lägsta av de två taken används.
            ev_load_cap_a = None
            _load_cap_fresh = True
            if load_model is not None:
                ev_load_cap_a = load_model.ev_cap_a(LOAD_FUSE_A, _ev_phase_a, margin_a=_fuse_cfg["margin_a"],
                                                    pending_a=_ramp.pending_a("ev"))
                _load_cap_fresh = ev_load_cap_a is not None
                if ev_load_cap_a is None:
                    # Lastmätaren svarar inte: samma försiktiga reserv som för nätmätaren, mot lastsidans säkring.
                    ev_load_cap_a = fuse_guard.stale_ev_cap_a(LOAD_FUSE_A, learning.predict_base_load(now, dynamic_base_load_profile),
                                                              _fuse_cfg["margin_a"])
                    ai_thoughts.append(f"⚡ Lastsidans mätare svarar inte: bilarna får högst {ev_load_cap_a} A tills mätdata finns igen.")
                else:
                    ai_thoughts.append(f"⚡ Lastsidan: termisk ström {'/'.join(f'{x:.1f}' for x in load_model.filtered_a())} A, taket {ev_load_cap_a} A.")
                ev_fuse_cap_a = fuse_guard.combine_caps(ev_fuse_cap_a, ev_load_cap_a)

            # Dynamisk Peak Shaving
            minutes_left_burn = 60 - now.minute
            historical_base_load_kw = learning.predict_base_load(now, dynamic_base_load_profile)
            
            ev_kw_now = sum(((d or {}).get("power_kw") or 0.0) for d in _charger_list)
            if ev_kw_now > 100: ev_kw_now /= 1000.0 
            spa_kw_now = 3.0 if (gecko_data and str(gecko_data.get("heater_state", "")).lower() in ["heating", "heat"]) else 0.0
            # Okänd husförbrukning (#800): nuet får vikt 0, grundlasten blir historiken.
            current_actual_base_load_kw = (max(0.5, (house_consumption_w / 1000.0) - ev_kw_now - spa_kw_now)
                                           if house_consumption_w is not None else historical_base_load_kw)
            
            weight_actual = (60 - minutes_left_burn) / 60.0 if house_consumption_w is not None else 0.0
            weight_historical = 1.0 - weight_actual
            dynamic_predicted_base_load_kw = (current_actual_base_load_kw * weight_actual) + (historical_base_load_kw * weight_historical)
            
            reserve_kwh_needed_now = dynamic_predicted_base_load_kw * (minutes_left_burn / 60.0)
            allowed_kwh_now = current_target_limit - reserve_kwh_needed_now

            # ============================================================
            # 🚗 Bilar som sover (entities.wake_button i installationen, t.ex. Tesla): väck en inkopplad bil när den bara
            # har ett gammalt (minnes)värde för batteriet. Under pågående laddning är bilen vaken av sig själv. Högst en gång
            # per TESLA_WAKE_MIN_INTERVAL_H (även vid misslyckat försök), eller var 30:e minut när laddning är planerad inom
            # en kvart - så att planen räknas om på ett färskt värde.
            # 🚗 Bilar som bara hämtar nytt värde på begäran (entities.update_button, t.ex. Leaf - 24 okt: 12 % trots full):
            # be om uppdatering var 30:e minut medan bilen är inkopplad och inte full, annars var 3:e timme.
            for _ev in house_cfg.get("evs", []) or []:
                _cid, _ents = _ev.get("id"), _ev.get("entities") or {}
                if not _cid or not ev_connection_state.get(_cid, {}).get('connected'):
                    continue
                _name = CAR_SPECS.get(_cid, {}).get("name", _cid)
                if _ents.get("wake_button") and car_soc_stale.get(_cid):
                    try:
                        _plan_soon = False
                        try:
                            from sqlalchemy import text as _wt
                            from database_engine import engine as _weng
                            _n = now.replace(tzinfo=None)
                            with _weng.connect() as _wc:
                                _plan_soon = bool(_wc.execute(_wt("SELECT 1 FROM ev_plan_slots WHERE car_id = :c AND kw > 0 AND t_slot BETWEEN :a AND :b LIMIT 1"),
                                                              {"c": _cid, "a": _n, "b": _n + timedelta(minutes=15)}).fetchone())
                        except Exception as _pe:
                            print(f"⚠️ Kunde inte läsa laddplanen för väckning: {_pe}")
                        _wake_gap = timedelta(minutes=30) if _plan_soon else timedelta(hours=TESLA_WAKE_MIN_INTERVAL_H)
                        _last = _soc_mem.get(f"{_cid}_wake")
                        if _last is None or (now - _last) > _wake_gap:
                            _soc_mem[f"{_cid}_wake"] = now
                            if homeassistant.press_button(_ents["wake_button"]):
                                print(f"🚗 Väckte {_name} (" + ("laddning planerad inom 15 min, batterinivån gammal" if _plan_soon else "inkopplad, batterinivå okänd") + ")")
                    except Exception as _we:
                        print(f"⚠️ Väckning av {_name} misslyckades: {_we}")
                if _ents.get("update_button"):
                    try:
                        _s = car_soc.get(_cid)
                        _gap = timedelta(minutes=30) if (_s is None or _s < 98) else timedelta(hours=3)
                        _last = _soc_mem.get(f"{_cid}_poll")
                        if _last is None or (now - _last) > _gap:
                            _soc_mem[f"{_cid}_poll"] = now
                            # I bakgrunden: tillverkarens moln kan ta en halv minut, huvudloopen ska inte vänta på det
                            threading.Thread(target=homeassistant.press_button, args=(_ents["update_button"], 45),
                                             daemon=True).start()
                    except Exception as _ne:
                        print(f"⚠️ Uppdatering av {_name}s data misslyckades: {_ne}")

            # ============================================================
            # 🔌 Grid Rewards (#930): Tibber-ägda enheter lämnas i fred (alla),
            # samordning/detektion/avfärdsgaranti bara med premium. Säkringen
            # räknar ändå uppmätt effekt (fasströmmarna ovan ser hela huset).
            # ============================================================
            _gr_hold, _gr_force = {}, {}
            _gr_shift = {"active": False, "reason": None}
            _gr_shift_ctx = None
            try:
                _gr_cfg_now = _gr_config()
                _gr_entitled = grid_rewards.entitled()
                _gr_now_ts = time.time()
                _gr_events = grid_rewards.expiry_events(_gr_cfg_now, _gr_prev_owners, _gr_now_ts)
                for _dev in _gr_cfg_now.get("devices") or []:
                    if _dev["kind"] == "car" and grid_rewards.effective_owner(_gr_cfg_now, _dev["id"], _gr_now_ts) == "none":
                        _gr_hold[_dev["id"]] = True   # ingen styr bilen: GPM planerar den inte
                        last_sent_ev_limit[_dev["id"]] = None
                        _ev_restart.clear(_dev["id"])
                _gr_ha = {}
                _gr_ents = {}
                _gr_tibber_w = 0.0
                _gr_tibber_active = False
                for _dev in grid_rewards.tibber_owned(_gr_cfg_now, _gr_now_ts):
                    _did = _dev["id"]
                    # Manuell överstyrning tar tillbaka enheten (Ladda nu / force_amps).
                    if _dev["kind"] == "car" and _override_amps(all_overrides.get(f"{_did}_force_amps", "0")) > 0:
                        _gr_cfg_now, _ev = grid_rewards.manual_takeover(_gr_cfg_now, _did, _gr_now_ts)
                        grid_rewards.save(_gr_cfg_now)
                        _gr_events.append(_ev)
                        notifier.send_emil("🔌 Grid Rewards", _ev["text"] + ". Tibber pausas tills tiden gått ut.",
                                           {"tag": f"grid_rewards_{_did}"}, key="elbil")
                        continue
                    if _dev["kind"] == "car":
                        _cd = car_charger_data.get(_did) or {}
                        _meas_w = float(_cd.get("power_kw") or 0) * 1000.0
                        _gr_tibber_w += max(0.0, _meas_w)
                        last_sent_ev_limit[_did] = None   # nödbromsen ska inte tro att vi beställt ström
                        _ev_restart.clear(_did)
                        _gr_hold[_did] = True             # GPM planerar inte en Tibber-ägd bil
                        _spec = CAR_SPECS.get(_did) or {}
                        _phases = 1 if str(_spec.get("phases")) == "1" else 3
                        _expected_w = _dev.get("max_power_w") or float(_spec.get("max_a") or 16) * _phases * 230.0
                        _bkwh = float(_dev.get("battery_kwh") or _spec.get("battery_kwh") or decisions.DEFAULT_BATTERY_KWH)
                        _cdp = globals().get("car_data_for_plan") or {}
                        _t_dt, _t_soc, _kwh_need, _ = decisions.get_car_plan_details(
                            now, _did, ev_schedule, car_soc.get(_did), _bkwh,
                            _cdp.get(f"{_did}_ready_by"), _cdp.get(f"{_did}_ready_soc"),
                            floor_soc=ev_rules.get(_did)["floor_soc"])
                        if _t_dt is None and _dev.get("deadline"):
                            _hh, _mm = (int(x) for x in _dev["deadline"].split(":"))
                            _t_dt = now.replace(hour=_hh, minute=_mm, second=0, microsecond=0)
                            if _t_dt <= now:
                                _t_dt += timedelta(days=1)
                            _t_soc = _dev.get("target_soc") or 80.0
                        if _gr_entitled:
                            _det = _gr_detectors.setdefault(_did, grid_rewards.DeviationDetector())
                            _age_min = _charger_data_age_min(_did, now)
                            _res = _det.step({
                                "connected": bool(ev_connection_state.get(_did, {}).get("connected")),
                                "soc": car_soc.get(_did), "target_soc": _t_soc or _dev.get("target_soc"),
                                "expected_w": _expected_w, "measured_w": _meas_w,
                                "manual_pause": all_overrides.get(f"{_did}_hold") == "on",
                                "fuse_derated": ev_fuse_cap_a is not None and ev_fuse_cap_a < (_expected_w / 230.0 / _phases) - 1,
                                "data_age_s": None if _age_min is None else _age_min * 60.0,
                                "setpoint_age_s": 9999.0,   # vi sätter inget börvärde på Tibbers bil
                            }, _gr_now_ts)
                            if _res and _res[0] == "started":
                                _gr_events.append({"ts": _gr_now_ts, "device": _did, "kind": "deviation_started",
                                                   "text": f"{_dev['label']}: sannolikt extern styrning (Grid Rewards)"})
                                print(f"🔌 {_dev['label']}: sannolikt extern styrning (Grid Rewards).")
                            elif _res and _res[0] == "ended":
                                _gr_events.append({"ts": _gr_now_ts, "device": _did, "kind": "deviation_ended",
                                                   "text": f"{_dev['label']}: laddningen är tillbaka till det förväntade"})
                            _ents = _dev.get("entities") or grid_rewards.discover_entities(homeassistant._states_cache)
                            _gr_ents[_did] = _ents
                            _gr_ha[_did] = grid_rewards.read_ha(homeassistant._states_cache, _ents)
                            _gr_tibber_active = _gr_tibber_active or bool(_det.active or _gr_ha[_did].get("active"))
                            # Avfärdsgaranti: förbi senaste starttid / sista timmen tar EW tillbaka.
                            if _t_dt is not None:
                                _g = grid_rewards.guarantee(
                                    _gr_now_ts, _t_dt.timestamp(), car_soc.get(_did),
                                    _t_soc or _dev.get("target_soc"), _bkwh, _expected_w,
                                    external_active=bool(_det.active or _gr_ha[_did].get("active")))
                                if _g["action"] == "reclaim":
                                    _mins = max(15, int((_t_dt.timestamp() - _gr_now_ts) / 60) + 30)
                                    _gr_cfg_now, _ev = grid_rewards.manual_takeover(
                                        _gr_cfg_now, _did, _gr_now_ts, minutes=_mins)
                                    grid_rewards.save(_gr_cfg_now)
                                    _gr_hold[_did] = False
                                    _gr_force[_did] = int(_spec.get("max_a") or 16)
                                    _gr_events.append({"ts": _gr_now_ts, "device": _did, "kind": "guarantee_reclaim",
                                                       "text": f"{_dev['label']}: avfärdsgarantin tar tillbaka laddningen ({_g['reason']})"})
                                    notifier.send_emil(
                                        f"⏰ {_dev['label']}: EnergyWizard tar tillbaka laddningen",
                                        (f"Bilen behöver {_g['need_kwh']:.0f} kWh till avfärden och Tibbers paus "
                                         f"skulle göra att den inte hinner målet ({_g['reason']}). "
                                         if _g.get("need_kwh") is not None else
                                         f"Avfärdsgarantin tar tillbaka laddningen ({_g['reason']}). ") +
                                        f"EnergyWizard laddar nu och lämnar tillbaka till Tibber efteråt.",
                                        {"tag": f"grid_rewards_guarantee_{_did}"}, key="elbil")
                                    print(f"⏰ {_dev['label']}: avfärdsgarantin tar tillbaka laddningen ({_g['reason']}).")
                    else:  # battery: läses bara, SoC/effekt in i prognosen, inga börvärden
                        _bat_w = float((_battery_early or {}).get("power_w") or 0)
                        _gr_tibber_w += max(0.0, _bat_w)
                        if _gr_entitled:
                            _det = _gr_detectors.setdefault(_did, grid_rewards.DeviationDetector())
                            _res = _det.step({
                                "connected": HAS_BATTERY, "soc": (_battery_early or {}).get("soc_pct"),
                                "target_soc": _dev.get("target_soc") or 100.0,
                                "expected_w": _dev.get("max_power_w") or battery_cfg.get("max_power_w"),
                                "measured_w": abs(_bat_w), "manual_pause": False,
                                "fuse_derated": fuse_model.is_fresh() and fuse_model.check(
                                    _fuse_cfg["fuse_a"], _fuse_cfg["margin_a"])[0] != "ok",
                                "data_age_s": 0.0 if _battery_early else None,
                                "setpoint_age_s": 9999.0,
                            }, _gr_now_ts)
                            if _res and _res[0] == "started":
                                _gr_events.append({"ts": _gr_now_ts, "device": _did, "kind": "deviation_started",
                                                   "text": f"{_dev['label']}: sannolikt extern styrning (Grid Rewards)"})
                            _ents = _dev.get("entities") or grid_rewards.discover_entities(homeassistant._states_cache)
                            _gr_ents[_did] = _ents
                            _gr_ha[_did] = grid_rewards.read_ha(homeassistant._states_cache, _ents)
                            _gr_tibber_active = _gr_tibber_active or bool(_det.active or _gr_ha[_did].get("active"))
                            _view = grid_rewards.external_battery_view(
                                (_battery_early or {}).get("soc_pct"), _bat_w,
                                _dev.get("battery_kwh") or battery_cfg.get("capacity_kwh"))
                            ai_thoughts.append(f"🔋 Externt batteri (Tibber): {_view['soc']} % SoC, "
                                               f"{_bat_w:.0f} W - läses bara, inga börvärden sätts.")
                # Automatisk bokföring från HA-sensorn (earned today/month).
                # Shadow är standard: räknar "skulle bokföras" utan att röra
                # total nytta. Utan premium läses sensorn inte ens (reading=None
                # och grinden i auto_observe stoppar med loggad anledning).
                # Punkt 24: samma sensor (vald eller upptäckt) för bil och
                # batteri bokförs för EN enhet; övriga stoppas med varning.
                _gr_conflicts = grid_rewards.booking_sensor_conflicts(
                    _gr_cfg_now, _gr_ents, _gr_now_ts)
                # Punkt 23: bilens tajmningsnytta den här månaden är redan
                # räknad i styrningen och dras av GR-ersättningen. Räknas
                # högst en gång i timmen (dagssummor ur savings), bara när
                # en Tibber-bil finns och premium gäller.
                _gr_overlap_kr = 0.0
                if _gr_entitled and any(d["kind"] == "car" for d in
                                        grid_rewards.tibber_owned(_gr_cfg_now, _gr_now_ts)):
                    _month = now.strftime("%Y-%m")
                    if (_gr_overlap_cache["month"] != _month
                            or _gr_now_ts - _gr_overlap_cache["at"] > 3600):
                        try:
                            import savings as _sav
                            from database_engine import engine as _gr_eng
                            with _gr_eng.connect() as _gr_conn:
                                _rows = _sav.daily_rows(_gr_conn, days=35)
                            _gr_overlap_cache.update(
                                month=_month, at=_gr_now_ts,
                                kr=sum(float(r.get("ev_saved_kr") or 0)
                                       for r in _rows
                                       if str(r.get("day", ""))[:7] == _month))
                        except Exception as _ove:
                            print(f"🔌 Grid Rewards: tajmningsöverlappet kunde inte räknas ({_ove}); bokföringen väntar hellre än dubbelräknar.")
                            _gr_overlap_cache.update(month=_month, at=_gr_now_ts, kr=None)
                    _gr_overlap_kr = _gr_overlap_cache["kr"]
                for _dev in grid_rewards.tibber_owned(_gr_cfg_now, _gr_now_ts):
                    _did = _dev["id"]
                    if _dev["kind"] == "car" and _gr_overlap_kr is None and _gr_entitled:
                        # Överlappet okänt: bokför inte skarpt med gissad 0.
                        continue
                    _auto = grid_rewards.auto_observe(
                        _gr_cfg_now, _did,
                        _gr_ha.get(_did) if _gr_entitled else None,
                        _gr_now_ts, is_entitled=_gr_entitled,
                        today=now.date().isoformat(),
                        timing_overlap_kr=(_gr_overlap_kr or 0.0)
                        if _dev["kind"] == "car" else None,
                        duplicate_of=_gr_conflicts.get(_did))
                    _key = (_auto["action"], _auto.get("reason"),
                            _auto.get("booked_kr") if _auto["action"] == "booked" else None)
                    if _gr_auto_prev.get(_did) != _key:
                        _gr_auto_prev[_did] = _key
                        if _auto["action"] == "booked":
                            _gr_events.append({"ts": _gr_now_ts, "device": _did,
                                               "kind": "auto_booked",
                                               "text": f"{_dev['label']}: Grid Rewards-ersättning "
                                                       f"{_auto['booked_kr']:.2f} kr för {_auto['period']} "
                                                       f"bokförd automatiskt från Home Assistant-sensorn"})
                        elif _auto["action"] == "skipped" and _auto.get("reason") not in ("off",):
                            _gr_events.append({"ts": _gr_now_ts, "device": _did,
                                               "kind": "auto_skipped",
                                               "text": f"{_dev['label']}: automatisk bokföring hoppades över "
                                                       f"({_auto['reason_text']})"})
                            print(f"🔌 Grid Rewards auto-bokföring {_did}: {_auto['reason_text']}")
                if _gr_entitled and grid_rewards.tibber_owned(_gr_cfg_now, _gr_now_ts):
                    # Säkringssamordning: egna laster skjuts, överskridande larmar -
                    # skrivning mot Tibber-enheten sker aldrig (charger-grinden ovan).
                    _limit_w = max(0.0, float(_fuse_cfg["fuse_a"]) - float(_fuse_cfg["margin_a"])) * 230.0 * 3
                    _own_w = sum(max(0.0, float((car_charger_data.get(_c) or {}).get("power_kw") or 0)) * 1000.0
                                 for _c in car_ids if _c not in _gr_hold)
                    _coord = grid_rewards.fuse_coordination(_limit_w, _gr_tibber_w, _own_w)
                    if _coord["defer_own_w"] > 0:
                        ai_thoughts.append(f"⚡ Grid Rewards: Tibber-enheten drar {_gr_tibber_w:.0f} W, "
                                           f"egna laster får {_coord['allowed_own_w']:.0f} W under säkringen "
                                           f"(säkringstaket räknar uppmätt effekt).")
                    if _coord["alarm"] and not _gr_alarm["on"]:
                        _gr_alarm["on"] = True
                        _gr_events.append({"ts": _gr_now_ts, "device": "house", "kind": "fuse_alarm",
                                           "text": "Säkringen överskrids av Tibber-enheten ensam; egna laster dras ned"})
                        notifier.send_emil("⚡ Säkringen överskrids av Grid Rewards-enheten",
                                           f"Tibber-enheten drar {_gr_tibber_w:.0f} W och säkringstaket är "
                                           f"{_limit_w:.0f} W. EnergyWizard drar ned sina egna laster men "
                                           f"skriver aldrig mot Tibbers enhet. Kontrollera laddboxens tak.",
                                           {"tag": "grid_rewards_fuse"}, key="system")
                    elif not _coord["alarm"]:
                        _gr_alarm["on"] = False
                # Överlämningstak (#930): exakt en skrivning per ägarskapsbyte
                # för en bil — vid hand_back (inkl. övertagning/garanti som
                # löper ut) och vid takeover/garanti. Säkerhet, aldrig premium.
                # Under Tibber-fönstret skrivs inget annat mot enheten.
                # Taket är statiskt under Tibber-fönstret, så huslasten räknas
                # försiktigt: hela uppmätta fasströmmen (Tibber-bilens del
                # dras INTE av - den kan ligga på en fas). Okänd/frusen
                # mätare ger full säkring som huslast, dvs. tak 0, hellre än
                # ett tak räknat på gissad last 0.
                _gr_house_a = float(_fuse_cfg["fuse_a"])
                try:
                    if fuse_model.is_fresh():
                        _gr_house_a = max(0.0, max(fuse_model.filtered_a() or [0.0]))
                except Exception:
                    pass
                _gr_max_a = {c: int((CAR_SPECS.get(c) or {}).get("max_a") or 16)
                             for c in car_ids}
                _gr_actions, _gr_hstate = grid_rewards.handover_actions(
                    _gr_cfg_now, _gr_now_ts, _fuse_cfg["fuse_a"],
                    _fuse_cfg["margin_a"], _gr_house_a, _gr_max_a)
                for _act in _gr_actions:
                    _cid_box = car_charger_id.get(_act["device"])
                    if not _cid_box:
                        continue
                    _ok = charger_set_handover_cap(_cid_box, _act["cap_a"])
                    # I skuggläge är skrivningen bara loggad: markera inte som
                    # satt, taket skrivs en gång när skarp styrning börjar.
                    _gr_hstate = grid_rewards.handover_done(
                        _gr_hstate, _act, _gr_now_ts,
                        applied=bool(_ok) and not shadow.active())
                    if _ok:
                        last_sent_ev_limit[_act["device"]] = None
                        _ev_restart.clear(_act["device"])
                        _gr_events.append({
                            "ts": _gr_now_ts, "device": _act["device"],
                            "kind": "handover_cap",
                            "text": f"{_act['label']}: säkringstak {_act['cap_a']} A satt hos "
                                    f"laddboxen vid {'överlämning till Tibber' if _act['kind'] == 'hand_back' else 'övertagning'} "
                                    f"(säkring {_fuse_cfg['fuse_a']:g} A minus marginal och huslast)"})
                        print(f"🔌 Grid Rewards: {_gr_events[-1]['text']}")
                grid_rewards.save_handover_state(_gr_hstate)
                # Värme/spabad flyttas runt blocket (premium + opt-in): egna
                # laster skjuts undan under Grid Rewards-block/hård Tibber-
                # laddning, inom komfortgolven. Tibber-enheten rörs aldrig.
                _gr_shift = grid_rewards.load_shift(
                    _gr_cfg_now, _gr_now_ts, is_entitled=_gr_entitled,
                    tibber_active=_gr_tibber_active, tibber_w=_gr_tibber_w,
                    fuse_limit_w=max(0.0, float(_fuse_cfg["fuse_a"])
                                     - float(_fuse_cfg["margin_a"])) * 230.0 * 3,
                    heat_target_c=None, heat_floor_c=cfg.get("temp_expensive"),
                    spa_target_c=None, spa_floor_c=cfg.get("spa_low_temp"))
                _gr_shift_ctx = {"config": _gr_cfg_now, "entitled": _gr_entitled,
                                 "active": _gr_tibber_active, "tibber_w": _gr_tibber_w,
                                 "fuse_limit_w": max(0.0, float(_fuse_cfg["fuse_a"])
                                                     - float(_fuse_cfg["margin_a"])) * 230.0 * 3}
                if _gr_shift["active"]:
                    ai_thoughts.append(f"🔌 {_gr_shift['reason']} "
                                       f"(värme mot {cfg.get('temp_expensive')} °C-golvet, "
                                       f"spabad till eco-golvet {cfg.get('spa_low_temp')} °C; "
                                       f"planen återgår när blocket släpper).")
                if _gr_events:
                    grid_rewards.append_events(_gr_events)
                    for _ev in _gr_events:
                        print(f"🔌 Grid Rewards: {_ev['text']}")
                _gr_prev_owners.clear()
                _gr_prev_owners.update({d["id"]: grid_rewards.effective_owner(_gr_cfg_now, d["id"], _gr_now_ts)
                                        for d in _gr_cfg_now.get("devices") or []})
                _gr_status = grid_rewards.status(_gr_cfg_now, _gr_now_ts, _gr_entitled,
                                                 detectors=_gr_detectors, ha=_gr_ha)
                _gr_status["shift"] = {"active": bool(_gr_shift.get("active")),
                                       "reason": _gr_shift.get("reason")}
                _gr_s = json.dumps(_gr_status, ensure_ascii=False, sort_keys=True)
                if _gr_s != _gr_status_stored["v"]:
                    logger.set_override("grid_rewards_status", _gr_s)
                    _gr_status_stored["v"] = _gr_s
            except Exception as _gre:
                # Fail-closed: vet vi inte vem som äger bilarna planerar
                # EnergyWizard ingen av dem det här varvet. Att fortsätta som
                # om Tibber-ägda bilar vore egna är dubbelstyrning.
                print(f"⚠️ Grid Rewards-fel ({type(_gre).__name__}: {_gre}) - "
                      "bilarna hålls det här varvet, ingen dubbelstyrning.")
                try:
                    for _cid in car_ids:
                        _gr_hold[_cid] = True
                except Exception:
                    pass

            # ============================================================
            # 🧠 GPM UTVÄRDERING
            # ============================================================
            _cost_for_planner = nordpool.cost_settings()
            try:
                _cost_for_planner = {
                    **_cost_for_planner,
                    "price_extra_confirmed": not confirm_defaults.price_unconfirmed(
                        _ew_settings.load(), _cost_for_planner),
                    "fuse_confirmed": bool(_fuse_cfg.get("chosen")),
                    "fuse_cap_a": _fuse_cfg.get("fuse_a"),
                }
            except Exception:
                pass  # status får aldrig stoppa planeringen; värdena gäller ändå
            gpm_state = {
                'now': now, 'current_price': current_price, 'all_prices': all_prices,
                'pv_power_w': solar_now, 'avg_net_w': solar_net_w, 'grid_net_w': avg_net,  # #787
                'predicted_base_load_kw': dynamic_predicted_base_load_kw,
                'consumed_kwh_this_hour': float(consumed_kwh_this_hour),
                'predicted_cooling_rate': predicted_cooling_rate,
                'peak_shaving_enabled': cfg.get("peak_shaving_enabled", True), 'solar_is_shaky': solar_is_shaky,
                'solar_auto_export': str(all_overrides.get("solar_auto_export", "true")).lower() != "false",
                'sun_soon': _sun_cache.get("soon"), 'sun_day': _sun_cache.get("day"),
                # Planner-kontraktet #9: fälten heat_mpc/hw_ml läser i privata
                # planeringen. Före detta skickades de aldrig, så MPC:ns
                # väderväg och batterimedvetna varmvatten-boost var döda i drift.
                'heat_mpc_enabled': _ew_settings.get("heat_mpc_enabled", True) is not False,
                'indoor_target': round(float(cfg.get("temp_cheap", 22.0) or 22.0) - 0.3, 1),
                'outdoor_forecast': _outdoor_forecast_now(now),
                'battery_soc': (reading.percent(_battery_early.get("soc_pct"), "husbatteriets laddnivå") if HAS_BATTERY else None),
                'indoor_temp': indoor_temp, 'indoor_humidity': ha_temps.get('indoor_humidity'), 'indoor_min': cfg.get("indoor_min", 19.0),
                'indoor_low2': indoor_low2, 'degree_minutes': (pump_data or {}).get('degree_minutes'), 'heat_aux_guard_dm': _ew_settings.get('heat_aux_guard_dm'),
                'forward_temp': (pump_data or {}).get('forward_temp'), 'calc_forward_temp': (pump_data or {}).get('calc_forward_temp'),
                'pump_setpoint': (pump_data or {}).get('room_temp_setpoint'), 'heat_cap_sp': (heat_capacity.cap(logger.get_db, (pump_data or {}).get('outdoor_temp')) if _ew_settings.get('heat_feedback') == "på" else None), 'heat_ml_w': heat_ml.model(now) if _ew_settings.get('heat_feedback') == "på" else None,
                'heat_horizon': _heat_horizon(now, dynamic_limit), 'heat_ml_bias': _heat_bias.value,
                'indoor_cold_confirmed': _cold_gpm_watch.update(indoor_temp is not None and indoor_temp < cfg.get("indoor_min", 19.0), now), 'indoor_max': cfg.get("indoor_max", 22.5),
                'water_temp': water_temp or 50.0, 'water_target_normal': wt_norm,
                # #980: komfortgränsens lägsta varmvatten är golv i motorns planering (gpm).
                'hot_water_min': (_ew_settings.get("comfort_limits") or {}).get("hot_water_min"),
                'brine_out_temp': pump_data.get("brine_out_temp") if pump_data else None,
                'spa_temp': gecko_data.get("current_temp") if gecko_data else None,
                'spa_measured_w': spa_power_w,  # 3-fas-mätt spa-effekt → gpm använder verkligt värde
                'spa_normal_temp': cfg.get("spa_normal_temp", 34.0), 'days_since_legionella': days_since_leg,
                'last_heartbeat': last_heartbeat, 'legionella_max_days': leg_max_days,
                'legionella_temp': leg_temp,
                'spa_force_heat': cfg.get("spa_force_heat", False), 'spa_force_temp': timed_override.spa_force_temp(all_overrides), 'spa_force_eco': all_overrides.get("spa_force_eco") == "on",
                'spa_max_temp': cfg.get("spa_max_temp", 40.0), 'spa_low_temp': cfg.get("spa_low_temp", 15.0),
                'spa_target_scheduled': _spa_sched_temp, 'spa_target_scheduled_active': spa_schedule_active,
                'spa_bath_note': spa_bath_note,
                'solar_order': _ew_settings.get("solar_order"),           # #430: ordningen för solöverskottet
                'spa_should_heat_now': spa_should_heat_now, 'away_mode_active': away_mode_enabled,
                'away_target_temp': cfg.get('away_target_temp', 15.0),
                'hw_probability': max_hw_prob, 'away_recovering': away_recovering, 'away_ramp_target': _away_ramp_target,
                'away_hw_block_status': _hw_block_status,
                'hw_profile': hw_profile, 'hw_ml': _ew_settings.get('hw_ml'),      # ML-styrt varmvatten (hw_ml.py)
                'temp_cheap': cfg.get("temp_cheap", 22.0), 'temp_expensive': cfg.get("temp_expensive", 20.0),
                'support_rate': support_rate,   # kr/kWh, elstöd (#606). Saknas: komfortavvägningen är som förut.
                'cost_settings': _cost_for_planner,   # husets avgifter + bekräftelsestatus till molnplaneraren
                'heat_feedback': _ew_settings.get("heat_feedback", "av"), 'heat_feedback_boost': float(_ew_settings.get("heat_feedback_boost", 1.0) or 1.0),
                'heat_feedback_min_sp': _ew_settings.get("heat_feedback_min_sp"), 'heat_feedback_max_sp': _ew_settings.get("heat_feedback_max_sp"),
                'heat_lead_minutes': _ew_settings.get("heat_lead_minutes"), 'heat_lead_up_minutes': _ew_settings.get("heat_lead_up_minutes"),
                'heat_ramp_minutes': _ew_settings.get("heat_ramp_minutes"), 'heat_ramp_step': _ew_settings.get("heat_ramp_step"), 'heat_ramp_step_cold': _ew_settings.get("heat_ramp_step_cold"),
                'indoor_sensors_missing': indoor_sensors_missing, 'heat_missing_min_sp': _ew_settings.get("heat_missing_min_sp"),
                'outdoor_avg_5d': _cached_outdoor_avg_5d,  # FIX: saknades → is_summer var alltid False (dött sommarläge)
                'outdoor_temp': outdoor_temp,              # FIX: saknades → Prio 9-watchdog antog alltid "kallt ute"
                'heat_stop_outdoor': (pump_data.get('heat_stop_outdoor') if pump_data else None),  # pumpens egen värmestopp-tröskel (reg 19) → GPM samverkar i stället för hårdkodad gräns
                'hysteresis': strategy.get("hysteresis", 0.10), 'dynamic_limit': dynamic_limit if dynamic_limit else 99.0,
                'all_prices_tou': strategy.get("prices_tou"),    # spot + tidstariff per kvart (#179), för pumpens prisval
                'prices_tomorrow_tou': nordpool.tomorrow_prices_tou(now),   # morgondagens dito när de är publicerade, annars None (varmvatten-ML över midnatt)
                'max_fuse_a': _fuse_cfg["fuse_a"], 'house_load_a': house_load_excluding_ev_a, 'ev_actual_a': 0,
                'ev_power_kw': sum(max(0.0, float((car_charger_data.get(_c) or {}).get("power_kw") or 0)) for _c in car_ids),
                'ev_fuse_cap_a': ev_fuse_cap_a, 'ev_load_cap_a': ev_load_cap_a,
                'ev_fuse_cap_fresh': _fuse_cap_fresh and _load_cap_fresh,
                'fuse_safety_margin_a': _fuse_cfg["margin_a"],
                'current_solar_limit_pct': current_solar_limit_pct, 'current_target_limit': current_target_limit,
                'ev_plan': ev_charge_plan,
                # Bilarna ur installationen: vilka som finns och deras laddboxars faser/maxström (gpm har inga bilnamn)
                # #926: direktel/luft-luft-zoner till premiumplaneringens förvärmning.
                # Öppna grunden (local) svarar tomt och enkel prisstyrning gäller.
                'electric_heat_zones': electric_heat_control.planner_zones((house_cfg or {}).get("electric_heat"), lambda e: homeassistant._get_numeric_attribute(e, "current_temperature")),
                'has_heat_pump': not isinstance(heat_pump_driver, house_config.NullHeatPumpDriver),
                'car_ids': list(car_ids), 'car_specs': ev_limits.effective_car_specs(CAR_SPECS, {
                    _c: homeassistant._get_numeric_state(((_EV_BY_ID.get(_c) or {}).get("entities") or {}).get("charging_amps") or "")
                    for _c in car_ids
                }), 'has_spa': HAS_SPA,
            }
            _process_charge_now_timeouts(all_overrides, car_soc)
            for _c in car_ids:      # per bil: <bil>_soc, _connected, _phases ... (samma nycklar gpm alltid läst)
                gpm_state.update({
                    f'{_c}_soc': car_soc.get(_c),
                    f'{_c}_connected': ev_connection_state[_c]['connected'] or ev_gps_state[_c]['approaching'],
                    f'{_c}_plugged': ev_connection_state[_c]['connected'],     # faktiskt inkopplad (utan GPS-förallokering)
                    f'{_c}_grid_allowed': ev_rules.get(_c)["grid"],            # #427 bara sol
                    f'{_c}_max_price': ev_rules.get(_c)["max_price"],          # #429 maxpris
                    f'{_c}_floor_soc': ev_rules.get(_c)["floor_soc"],          # #426 golvet per bil
                    f'{_c}_solar_soc': ev_rules.get(_c)["solar_soc"],          # #428 solmål, starttröskel, balanspunkt
                    f'{_c}_solar_start_kw': ev_rules.get(_c)["solar_start_kw"],
                    f'{_c}_solar_balance_w': ev_rules.get(_c)["solar_balance_w"],
                    f'{_c}_charge_completed': ev_connection_state[_c]['charge_completed'],
                    f'{_c}_phases': (car_charger_data.get(_c) or {}).get('phases'),
                    f'{_c}_phase_switch': (car_charger_data.get(_c) or {}).get('phase_switch_supported'),
                    f'{_c}_habit_profile': _cached_ev_profiles.get(_c, {}),
                    f'{_c}_prio': cfg.get(f'ev_{_c}_prio', 2),
                    f'{_c}_force_amps': _gr_force.get(_c) or _override_amps(all_overrides.get(f"{_c}_force_amps", "0")),  # #930 garanti
                    f'{_c}_force_phases': _override_amps(all_overrides.get(f"{_c}_force_phases", "0")),
                    f'{_c}_hold': _gr_hold.get(_c, False) or all_overrides.get(f"{_c}_hold") == "on",  # manuell paus / #930 Tibber-ägd
                })
            
            gpm_actions = _planner.evaluate(gpm_engine, gpm_state)      # local: samma som gpm_engine.evaluate; shadow: dessutom jämförelse mot planerarens egen process
            _core_api_publish(gpm_actions) if _core_api else None       # Core-API (steg 6a/6b): beslutet och planen
            gpm_actions["log"] = legionella_text.explain(gpm_actions["log"], days_since_leg, leg_max_days, leg_temp, shadow.active(), never=last_leg is None)   # #583
            if _hw_block_legionella is not None:
                # Spärren är släppt för legionella-värmning: målet vinner över
                # bortalägets sänkta varmvattenmål tills tanken är uppe.
                gpm_actions["water_target_temp"] = _hw_block_legionella
                gpm_actions["pump_run_water"] = True
            gpm_actions["log"] += _hw_block_log
            for _eh_line in electric_heat.plan((house_cfg or {}).get("electric_heat"), gpm_actions.get("pump_mode"),
                                              homeassistant.get_power_w):
                gpm_actions["log"].append(_eh_line)   # #431: börvärde och uppmätt effekt, ingen skrivning till elementet
            # Veckokoll 2026-12-30 punkt 1+2: planen märks ärligt när
            # den räknar på obekräftade standardvärden.
            if not _fuse_cfg.get("chosen") and confirm_defaults.FUSE_CAP_LOG not in gpm_actions["log"]:
                gpm_actions["log"].append(confirm_defaults.FUSE_CAP_LOG)
            if _cost_for_planner.get("price_extra_confirmed") is False \
                    and confirm_defaults.PRICE_UNCONFIRMED_LOG not in gpm_actions["log"]:
                gpm_actions["log"].append(confirm_defaults.PRICE_UNCONFIRMED_LOG)
            _hw_manual = (all_overrides.get("hotwater", "auto") != "auto"
                          or all_overrides.get("pump_smart_mode", "auto") == "manual")
            _hw_hygiene = bool(days_since_leg >= leg_max_days or (days_since_leg >= leg_max_days - 2
                and ((current_price is not None and current_price < 0) or (solar_net_w is not None and solar_net_w < -2000))))
            _hw_selected = hot_water_runtime.selected(house_cfg)
            if gpm_actions.get("heat_ml_rate") is not None:          # ML-börvärdet: nivårättning mot verkligt utfall
                _heat_bias.update(now, indoor_temp, gpm_actions["heat_ml_rate"])
            if ((house_cfg.get("heat_pump") or {}).get("hot_water_shadow") or {}).get("enabled") is True:
                _hot_water_monitor.submit(house_cfg, pump_data, now=now.timestamp(), shadow=shadow.active(),
                    manual=all_overrides.get("hotwater", "auto") != "auto", away=bool(away_mode_enabled),
                    hygiene=days_since_leg >= leg_max_days or (days_since_leg >= leg_max_days - 2
                        and ((current_price is not None and current_price < 0) or (solar_net_w is not None and solar_net_w < -2000))))
            try:
                _persist_solar_state(getattr(gpm_engine, 'ev_solar_charge_active', False), getattr(gpm_engine, 'ev_solar_target_amps', 0), getattr(gpm_engine, 'ev_solar_target_phases', 0), now)
            except Exception as _e:
                print(f"⚠️ Kunde inte spara sol-laddningsläge: {_e}")
            # --- Husbatteriet: beslut med hela husets läge som indata (battery_control.py) ---
            battery_state = {}
            _battery["decision_rule"] = None
            try:
                _battery_released = not system_test.active() and battery_driver.watchdog()
                if _battery_released:
                    _battery.update(last=None, at=None)
                battery_state = _battery_early or battery_driver.read_state() or {}   # redan läst ovan (husets förbrukning)
                if HAS_BATTERY:   # #800: implausibel SOC/effekt är saknad data i logg och beslut
                    battery_state = dict(battery_state,
                                         soc_pct=reading.percent(battery_state.get("soc_pct"), "husbatteriets laddnivå"),
                                         power_w=energy_balance.plausible_battery_w(
                                             battery_state.get("power_w"), getattr(battery_driver, "max_power_w", None)))
                _battery_settings = _ew_settings.load()
                battery_cfg = battery_limits.resolve(house_config.battery_settings(house_cfg), _battery_settings,
                                                     device_min_soc=battery_state.get("min_soc_pct"))  # #927
                battery_cfg["control"] = control_owners.battery_mode() or battery_cfg["control"]  # "Vem styr vad?": wd-valet vinner
                battery_cfg["control"] = grid_rewards.battery_control_override(battery_cfg["control"], _gr_config(), time.time())  # #930
                if _battery_settings.get("battery_full_charge_interval_days") is not None:
                    battery_cfg["full_charge_interval_days"] = battery_balance.full_charge_interval(
                        _battery_settings.get("battery_full_charge_interval_days"))
                if hasattr(battery_driver, "_maintenance_soc"):
                    _maint_targets = []
                    if battery_cfg["balance"]["full_charge_verified"] and battery_cfg["balance"]["standby_dwell_verified"]:
                        if battery_cfg["balance"]["enabled"]:
                            _maint_targets.append(battery_cfg["balance"]["target_soc"])
                        if battery_cfg.get("full_charge_interval_days"):
                            _maint_targets.append(battery_cfg["max_soc"])
                    try:
                        house_config.configure_maintenance_soc(
                            battery_driver, max(_maint_targets) if _maint_targets else None)
                    except ValueError as _me:
                        print(f"⚠️ Underhållsgränsen kunde inte sättas i drivrutinen: {_me}")
                for _bk, _bd in (("available_charge_w", "charge"), ("available_discharge_w", "discharge")):      # uppmätt av nattens batteriprov
                    if battery_state.get(_bk) is None:
                        _bm = battery_power_test.measured_w(_battery_settings.get(battery_power_test.SETTING_RESULT), _bd)
                        if _bm:
                            battery_state[_bk] = _bm
                _limits_key = (battery_cfg['normal_max_soc'], battery_cfg['discharge_floor_soc'],
                               battery_cfg['device_min_soc'])
                if _battery.get('limits_key') != _limits_key:
                    _battery.update(plan=None, plan_at=None, limits_key=_limits_key)
                _support_key = (_battery_settings.get("battery_support_arbitrage") is True
                                and _battery_settings.get("battery_allow_export", battery_cfg.get("allow_export", True)) is not False,
                                _battery_settings.get("battery_wear_ore_per_kwh"))   # #801: nytt slitage -> ny plan direkt
                if _battery.get("support_key") != _support_key:
                    _battery.update(plan=None, plan_at=None, support_key=_support_key)
                _floor_s = json.dumps({k: battery_cfg[k] for k in
                                       ('user_reserve_soc', 'device_min_soc', 'device_min_soc_source',
                                        'discharge_floor_soc', 'discharge_floor_source')}, sort_keys=True)
                if _battery.get('floor_status') != _floor_s:
                    logger.set_override("battery_floor_status", _floor_s)
                    _battery['floor_status'] = _floor_s
                if hasattr(battery_driver, 'configure_limits'):
                    try:
                        battery_driver.configure_limits(battery_cfg['normal_max_soc'],
                                                        battery_cfg['discharge_floor_soc'],
                                                        reserve_soc=battery_cfg['reserve_soc'])
                    except ValueError as _le:  # enhetens min-SoC över laddtaket: planen håller ändå, drivrutinen behåller sina gränser
                        print(f"⚠️ Batterigränserna kunde inte sättas i drivrutinen: {_le}")
                _water_reservation = hot_water_reservations.window(_hot_water_runtime, house_cfg, time.time())
                # #782: boostfönstret i flexprognosen även utan reservations-opt-in (batteriplanen
                # använder fortfarande window() ovan; elbilen/tidslinjen läser flexprognosen).
                try:
                    _hw_window = hot_water_reservations.planned_window(_hot_water_runtime, house_cfg, time.time())
                except Exception:
                    _hw_window = None
                _hw_entries = flex_load_forecast.window_entries(
                    "hot_water", _hw_window["start"], _hw_window["end"], _hw_window["power_kw"],
                    tz=now.tzinfo) if _hw_window else []
                if away_view:
                    _hw_entries = flex_load_forecast.filter_away(_hw_entries, away_view, tz=now.tzinfo)
                _update_flex_plan("hot_water", _hw_entries)
                _water_key = hot_water_reservations.identity(_water_reservation)
                if _battery.get('water_key') != _water_key:
                    _battery.update(plan=None, plan_at=None, water_key=_water_key)
                if ((house_cfg.get("battery") or {}).get("shadow_plan") or {}).get("enabled") is True:
                    _battery_shadow_monitor.submit(house_cfg["battery"]["shadow_plan"],
                        dict(battery_learning.apply(battery_cfg, _battery["model"]), away=away_view),
                        battery_state, dynamic_base_load_profile,
                        now=now, shadow=shadow.active())
                _bplan, _bdec = None, None
                _maint_permitted = (
                    battery_cfg["control"] == "styr" and battery_cfg.get("plan") and
                    bool(battery_cfg.get("capacity_kwh")) and
                    battery_driver.supports_maintenance() and
                    (not shadow.active() or getattr(battery_driver, '_live_in_shadow', False) is True))
                _balance = _battery_balance.update(battery_state, battery_cfg["balance"], time.time(),
                    _maint_permitted,
                    active=_battery.get("balance_active", False))
                _full_blocked = ("calibrating" if battery_state.get("calibrating")
                                 else "shadow" if shadow.active() and not getattr(battery_driver, '_live_in_shadow', False)
                                 else None)
                _full_charge = _battery_full_charge.update(
                    battery_state, battery_cfg.get("full_charge_interval_days", 0),
                    battery_cfg["max_soc"], time.time(),
                    _maint_permitted and not battery_state.get("calibrating"),
                    active=_battery.get("balance_active", False),
                    blocked_reason=_full_blocked)
                _maintenance_request = battery_balance.combine_requests(_balance, _full_charge)
                # A trigger, completion or loss of fresh module data invalidates
                # the cached maintenance plan immediately, not next quarter.
                _balance_key = (_maintenance_request.get("request"),
                                _maintenance_request.get("target_soc"),
                                _maintenance_request.get("hold_slots"),
                                _maintenance_request.get("deadline_slots"),
                                tuple(_maintenance_request.get("kinds") or ()),
                                battery_cfg.get("full_charge_interval_days", 0),
                                _away_plan_state["key"])
                if _battery.get("balance_key") != _balance_key:
                    _battery.update(plan=None, plan_at=None, balance_key=_balance_key)
                if solar_data is not None:
                    solar_data["battery_soc"] = battery_state.get("soc_pct")
                    solar_data["battery_power_w"] = battery_state.get("power_w")
                # SOC=None ska nå decide() nedan (stale -> auto släpper
                # styrningen till växelriktaren): beslutsblocket grindas
                # inte på SOC, bara plan och toppning längre ner gör det.
                if battery_cfg["control"] != "av":
                    # Elbilen räknas som laddande när laddboxarna faktiskt drar ström - inte när ström bara är beordrad
                    # (#174: ett laddtvång på en frånkopplad Tesla höll batteriet borta från planens urladdning i timmar)
                    _ev_on = ev_kw_now > 1.0
                    _ev_sol = bool(getattr(gpm_engine, "ev_solar_charge_active", False))
                    _q = nordpool.quarter_index(now)
                    # Dygnsplanen räknas om varje kvart (bara i läget styr, kräver kapacitet)
                    if battery_cfg["control"] == "styr" and battery_cfg.get("plan") and battery_cfg.get("capacity_kwh"):
                        # Lär om var 6:e timme ur historiken (battery_learning.py) - planen använder bara det som
                        # klarat rimlighetskontrollerna, annars configens värden.
                        if _battery["model_at"] is None or (now - _battery["model_at"]) > timedelta(hours=6):
                            try:
                                from database_engine import engine as _leng
                                _learned = battery_learning.learn_from_db(_leng, battery_cfg)
                                _battery["model"], _keep_reason = battery_learning.merge_previous(_battery["model"], _learned)
                                if _keep_reason:
                                    print(f"🔋 Batteriinlärning: {_keep_reason}")
                                _saved_model = battery_learning.model_to_dict(_battery["model"])
                                if _saved_model:
                                    _ew_settings.update(**{battery_learning.SETTING_MODEL: _saved_model})
                                print(f"🔋 Batteri: {battery_learning.describe(_battery['model'])}")
                            except Exception as _le:
                                print(f"⚠️ Batteriinlärningen hoppade över: {_le}")
                            _battery["model_at"] = now
                        if battery_state.get("soc_pct") is not None and (_battery["plan_at"] is None or now.minute % 15 == 0 or (now - _battery["plan_at"]) > timedelta(minutes=16)):
                            try:
                                from database_engine import engine as _peng
                                _battery["plan"] = battery_plan.plan_from_db(_peng, now, battery_state.get("soc_pct"),
                                                                             dict(battery_learning.apply(battery_cfg, _battery["model"], _ew_settings.get(battery_power_test.SETTING_RESULT)), balance_request=_maintenance_request,
                                                                                 away=away_view,
                                                                                 grid_limit_kw=_plan_grid_limit_kw(),
                                                                                 **_capacity_peak_settings(now)),
                                                                             dynamic_base_load_profile, battery_driver.supported_intents(),
                                                                             soc_evidence=battery_state,
                                                                             hot_water=_water_reservation, support_fuse_a=_fuse_cfg.get("fuse_a"))
                                _battery["plan_at"] = now
                            except Exception as _pe:
                                print(f"⚠️ Batteriplanen hoppade över: {_pe}")
                                _battery["plan"] = None
                    _bplan = _battery["plan"] if battery_cfg["control"] == "styr" else None
                    # #396: "Toppa nu till X %" - klart vid målet eller efter maxtiden, sedan tar planen över
                    try:
                        _tu_t = int(str(all_overrides.get("battery_topup_target") or "0") or 0)
                    except ValueError:
                        _tu_t = 0
                    _tu_t = min(_tu_t, battery_cfg['normal_max_soc'])
                    _tu_soc = battery_state.get("soc_pct")
                    if _tu_soc is None:
                        _tu_t = 0   # toppning kräver känd SOC; målet ligger kvar tills SOC är tillbaka
                    if _tu_t and (battery_cfg["control"] != "styr" or (_tu_soc is not None and _tu_soc >= min(_tu_t, battery_cfg.get("max_soc", 100)))
                                  or (timed_override.until(all_overrides, "battery_topup") or 0) <= time.time()):
                        if _tu_soc is not None and _tu_soc >= _tu_t:
                            print(f"🔋 Batteriet är toppat till {_tu_t} % - planen tar över.")
                            notifier.send_emil("🔋 Batteriet är toppat", f"Husbatteriet har nått {_tu_t} %. Planen tar över.")
                        for _k in ("battery_topup_target", "battery_topup_until"):
                            logger.set_override(_k, "")
                            all_overrides[_k] = ""
                        _tu_t = 0
                    _bstate = {
                        "soc": battery_state.get("soc_pct"), "price": current_price, "avg_net_w": avg_net,
                        "net_w": last_net_w, "battery_calibrating": bool(battery_state.get("calibrating")),
                        "currency_symbol": nordpool.cost_settings()["symbol"],
                        "battery_w": battery_state.get("power_w"),
                        "meter_fresh": _meter_ok_at["t"] is not None and time.time() - _meter_ok_at["t"] < 120,
                        "fuse_state": fuse_model.check(_fuse_cfg["fuse_a"], _fuse_cfg["margin_a"])[0],
                        "fuse_excess_a": fuse_model.check(_fuse_cfg["fuse_a"], _fuse_cfg["margin_a"])[1] if fuse_model.is_fresh() else 0,
                        "fuse_inst_over": fuse_model.instant_over(_fuse_cfg["fuse_a"], _fuse_cfg["margin_a"]),
                        "peak_reached": bool(cfg.get("peak_shaving_enabled", True)) and float(consumed_kwh_this_hour) >= float(allowed_kwh_now),
                        "ev_charging_grid": _ev_on and not _ev_sol, "ev_solar_active": _ev_on and _ev_sol,
                        "solar_yield_to": _solar_yield(gpm_actions, solar_net_w, battery_state.get("power_w")),     # #430
                        "prices_rest_of_day": (all_prices or [])[_q:],
                        "planned_action": (_bplan or {}).get("action_now"), "plan_saving_kr": (_bplan or {}).get("saving_kr"),
                        "planned_power_w": (_bplan or {}).get("power_now_w"),
                        "support_credit_kr_per_kwh": (_bplan or {}).get("support_credit_kr_per_kwh"),
                        "balance_target_soc": (_bplan or {}).get("balance_target_soc") if _maintenance_request["request"] else None,
                        "balance_hold_now": (_bplan or {}).get("balance_hold_now") if _maintenance_request["request"] else False,
                        "learned_note": _battery_note(_battery["model"], (_bplan or {}).get("live_charge_note")),
                        "fuse_charge_cap_w": _battery_fuse_cap_w(battery_state.get("power_w")),
                        "topup_target": _tu_t or None,
                    }
                    _bdec = battery_control.decide(_bstate, battery_cfg, battery_driver.supported_intents())
                    gpm_actions["log"].append(f"🔋 (BATTERI): {_bdec['reason']}")
                    _sofar = sofar_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _sofar:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_sofar}")
                        print(f"🔋 {_sofar}")
                    _growatt = growatt_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _growatt:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_growatt}")
                        print(f"🔋 {_growatt}")
                    _saj = saj_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _saj:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_saj}")
                        print(f"🔋 {_saj}")
                    _alpha = alphaess_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _alpha:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_alpha}")
                        print(f"🔋 {_alpha}")
                    _fox = foxess_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _fox:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_fox}")
                        print(f"🔋 {_fox}")
                    _deye = deye_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _deye:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_deye}")
                        print(f"🔋 {_deye}")
                    _zendure = zendure_shadow.observation((house_cfg.get("battery") or {}).get("shadow_recipe"), _bstate, battery_cfg)
                    if _zendure:
                        gpm_actions["log"].append(f"🔋 (BATTERI): {_zendure}")
                        print(f"🔋 {_zendure}")
                    if battery_cfg["control"] == "styr":
                        battery_driver.set_balancing(_bdec.get("rule") == "balance")
                    # Skarp-grind: pausat batteri får bara säkerhets-
                    # regler och auto (växelriktarens eget läge = lokal
                    # grund). Planens ladd/urladdning skickas inte och
                    # last minns inte beslutet, så det tillämpas när
                    # grinden släpper.
                    _gate_battery = bool(_sharp_gate.paused("battery")) \
                        and _bdec.get("rule") not in battery_control.SAFETY_RULES \
                        and _bdec.get("intent") != "auto"
                    if _gate_battery:
                        gpm_actions["log"].append(
                            "🔋 (BATTERI): skarp-grind pausad "
                            f"({_sharp_gate.paused('battery')}) — "
                            "växelriktarens eget läge gäller.")
                    if (battery_cfg["control"] == "styr" and not _gate_battery
                            and battery_control.keepalive_allowed(_bdec.get("rule"), _battery.get("last"))
                            and not system_test.active()):
                        battery_driver.refresh()       # håller pågående tvångsladdning och reservnivåns håll vid liv (Solis RC m.fl.)
                    if not _battery_released and not _gate_battery and not system_test.active() and battery_control.should_apply(    # pausas medan systemtestet pågår
                            _bdec, _battery["last"], _battery["at"], now, battery_cfg["min_change_minutes"]):
                        if battery_commands.apply(_battery_commands, battery_driver, _bdec["intent"], _bdec.get("power_w")):
                            _bat_order.update(intent=_bdec["intent"], power_w=_bdec.get("power_w"), t=time.time())
                            if _bdec["intent"] == "charge" and (not shadow.active() or getattr(battery_driver, '_live_in_shadow', False) is True):
                                _ramp.grant("battery", ((_bdec.get("power_w") or battery_cfg["max_power_w"])
                                                        - max(0.0, float(battery_state.get("power_w") or 0.0))) / 230.0 / battery_cfg["phases"])
                            _battery.update(last=_bdec, at=now)
                            print(f"🔋 Batteri: {_bdec['intent']} - {_bdec['reason']}")
                    if (not _battery_released and not _gate_battery and not system_test.active()
                            and battery_cfg["control"] == "styr"
                            and _bdec.get('rule') not in battery_control.SAFETY_RULES
                            and hasattr(battery_driver, 'supervise_power')):
                        battery_driver.supervise_power(_bdec['intent'], _bdec.get('power_w'), battery_state)
                    _battery["decision_rule"] = _bdec.get("rule")
                    if _battery_commands.current:
                        try:
                            _battery_commands.observe(_battery_commands.current["command_id"], battery_state, time.time(),
                                                      battery_cfg.get("reserve_soc"), (_bplan or {}).get("balance_target_soc") or battery_cfg.get("max_soc"))
                        except Exception:
                            pass  # Observability must not change existing follow/control behavior.
                    _battery_command_surface()
                    if (not _battery_released and not _gate_battery and not system_test.active() and not shadow.active()
                            and battery_cfg["control"] == "styr"
                            and _bdec.get("rule") not in battery_control.SAFETY_RULES):
                        try:
                            _rec = _battery_recovery.evaluate(
                                _battery_commands.last_event,
                                getattr(battery_driver, "supported_intents", frozenset({"auto"})),
                                time.time(),
                            )
                            if _rec and battery_commands.apply(_battery_commands, battery_driver, _rec["intent"], _rec.get("power_w")):
                                _battery.update(last={**_bdec, "intent": _rec["intent"], "power_w": _rec.get("power_w")}, at=now)
                                print(f"🔋 Batteri recovery ({_rec['action']}): {_rec['intent']}")
                        except Exception:
                            pass
                    # Följer batteriet det vi säger åt det? (battery_follow.py) - visas i appen/webben, notis vid avvikelse
                    _hub_maintenance = getattr(battery_driver, "hub_maintenance_active", lambda: False)()
                    if system_test.active():
                        # Under system-/batteriprov styr provet batteriet, inte motorn: ingen
                        # "följer inte"-varning för avvikelser provet själv orsakar.
                        _battery_follow.step(None, None, None, None, None, time.time())
                        _st, _txt, _new = None, "", False
                    elif _hub_maintenance or battery_state.get("calibrating"):
                        _battery_follow.step(None, None, None, None, None, time.time())
                        _st, _txt, _new = "maintenance", "", False
                    elif battery_cfg["control"] == "styr" and _battery.get("last"):
                        _bl = _battery["last"]
                        _st, _txt, _new = _battery_follow.step(_bl.get("intent"), _bl.get("power_w"), battery_state.get("power_w"),
                                                              battery_state.get("soc_pct"), battery_cfg.get("reserve_soc"), time.time(),
                                                              battery_state.get("available_charge_w"), battery_state.get("available_discharge_w"))
                        _journal.append(control_journal.check_battery(_st, _txt, _bl.get("intent")))
                    else:
                        _st, _txt, _new = None, "", False
                    _stored = json.dumps({"status": _st, "text": _txt}, ensure_ascii=False) if _st in ("maintenance", "not_following") else "ok"
                    if _stored != _battery.get("follow_stored"):
                        logger.set_override("battery_follow", _stored)
                        _battery["follow_stored"] = _stored
                    if _new:
                        print(f"🔋⚠️ Batteriet följer inte: {_txt}")
                        notifier.send_emil("🔋 Husbatteriet gör inte som det blir tillsagt",
                                           f"{_txt} Batteriet har inte sagt varför - kolla dess app eller display. "
                                           f"EnergyWizard fortsätter försöka.", key="batteri")
                _balance_text = battery_balance.display(_balance, _bplan, _bdec, _battery.get("last")) if battery_cfg["balance"]["enabled"] else ""
                _full_text = battery_balance.display_full(_full_charge, _bplan, _bdec, _battery.get("last")) if battery_cfg.get("full_charge_interval_days") else ""
                _battery["balance_active"] = (_balance_text == battery_balance.MESSAGES["active"]
                                              or _full_text == battery_balance.FULL_MESSAGES["active"])
                if _battery.get("balance_text") != _balance_text:
                    logger.set_override("battery_balance", json.dumps({"text": _balance_text}, ensure_ascii=False))
                    _battery["balance_text"] = _balance_text
                _full_payload = {"text": _full_text if _full_charge.get("state") in (
                                     "requested", "unsupported", "shadow", "calibrating",
                                     "missing_data", "storage_error", "timeout") or _full_text in (
                                     battery_balance.FULL_MESSAGES["active"],
                                     battery_balance.FULL_MESSAGES["paused"],
                                     battery_balance.FULL_MESSAGES["deferred"]) else "",
                                 "state": _full_charge.get("state"),
                                 "interval_days": battery_cfg.get("full_charge_interval_days", 0),
                                 "target_soc": _full_charge.get("target_soc"),
                                 "last_full_at": _full_charge.get("last_full_at"),
                                 "next_due_at": _full_charge.get("next_due_at"),
                                 "next_attempt_at": _full_charge.get("next_attempt_at")}
                _full_json = json.dumps(_full_payload, ensure_ascii=False)
                if _battery.get("full_charge_json") != _full_json:
                    logger.set_override("battery_full_charge", _full_json)
                    _battery["full_charge_json"] = _full_json
            except Exception as _be:
                print(f"⚠️ Batteribeslutet hoppade över: {_be}")
            ai_thoughts_list = gpm_actions["log"].copy()
            
            # EV-laddning: generisk loop över car_ids (Steg 4:4) - ersätter de tidigare
            # duplicerade nissan/tesla-blocken. gpm_actions['ev'][car_id] byggs redan
            # generiskt av gpm.py (se gpm.py:s kommentar vid actions['ev']); bara
            # fas-/stall-/laddar-hanteringen nedan var kvar att generalisera.
            ev_amps = {car_id: gpm_actions.get("ev", {}).get(car_id, {}).get("limit_a", 0) for car_id in car_ids}
            ev_set_phases = {car_id: gpm_actions.get("ev", {}).get(car_id, {}).get("set_phases") for car_id in car_ids}

            ev_reason_stop = {}
            for car_id in car_ids:
                if ev_amps[car_id] == 0:
                    for log_msg in reversed(gpm_actions["log"]):
                        if any(k in log_msg for k in ["EV", "PEAK", "Säkring"]) and "inaktiverat" not in log_msg:
                            ev_reason_stop[car_id] = log_msg; break

            # Gästbil (#131): en bil som inte finns i installationen laddas på den här bilens laddbox - kWh och ev.
            # klar-tid från appen (överstyrningen guest_<bil>), billigaste kvartarna, alltid under säkringen.
            for car_id in car_ids:
                try:
                    _g = guest_charge.parse(all_overrides.get(f"guest_{car_id}"))
                    if not _g:
                        _guest_state.pop(car_id, None)
                        continue
                    _st = _guest_state.get(car_id)
                    if not _st or _st["set_at"] != _g.get("set_at"):
                        _st = _guest_state[car_id] = {"kwh": 0.0, "t": time.time(), "set_at": _g.get("set_at"), "seen": False}
                    _cd = car_charger_data.get(car_id) or {}
                    _conn = charger_connected(_cd)
                    _dt = max(0.0, min(300.0, time.time() - _st["t"]))
                    _st["kwh"] += float(_cd.get("power_kw") or 0.0) * _dt / 3600.0
                    _st["t"] = time.time()
                    _st["seen"] = _st["seen"] or _conn
                    _done = (_st["seen"] and not _conn) or guest_charge.expired(_g, now) or _st["kwh"] >= float(_g["kwh"])
                    if _done:
                        logger.set_override(f"guest_{car_id}", "off")
                        _guest_state.pop(car_id, None)
                        print(f"🚗 Gästbilen på {CAR_SPECS.get(car_id, {}).get('name', car_id)}s laddbox är klar ({_st['kwh']:.1f} kWh).")
                        continue
                    _spec = CAR_SPECS.get(car_id, {})
                    _avail = float(_fuse_cfg.get("fuse_a") or 25) - float(house_load_excluding_ev_a or 0)
                    _a, _why = guest_charge.amps(now, _g, _st["kwh"], int(_spec.get("max_a") or 16),
                                                 1 if str(_spec.get("phases")) == "1" else 3, _avail,
                                                 lambda t: _guest_price.setdefault(t, nordpool.get_price_at(t)))
                    ev_amps[car_id], ev_set_phases[car_id], ev_reason_stop[car_id] = _a, None, _why
                    if len(_guest_price) > 400:
                        _guest_price.clear()
                    print(f"🚗 {_why}")
                except Exception as _ge:
                    print(f"⚠️ Gästbilen ({car_id}): {_ge}")

            # Switch-only-laddare (#876): utan strömgräns att strypa med drar laddaren full
            # ström (max_a) så fort den slås på. Den får därför bara gå när hela strömmen ryms
            # inom säkringstaket (efter andra bilars andel) - annars 0 A tills det ryms, även
            # vid manuell tvångsladdning. Undantag: egen lastbalansering med strömtång och
            # nätgräns under huvudsäkringen (own_load_balancing i installationen), då stryper
            # laddaren själv. Taket är den termiska modellens; utan färsk mätdata samma
            # reservformel som gpm.py (säkring - marginal - husets last).
            _so_cap = ev_fuse_cap_a if ev_fuse_cap_a is not None else max(
                0.0, float(_fuse_cfg["fuse_a"]) - float(_fuse_cfg["margin_a"]) - float(house_load_excluding_ev_a or 0))
            # Sista klampen: summan av bilarnas gränser får aldrig överstiga
            # det fasvisa nettotaket, och ingen bil får över huvudsäkringen
            # utan grinden (explicit max_a + verifierad laddarfallback +
            # färsk fasvis mätdata, fuse_guard.over_fuse_gate - FTW #2545),
            # oavsett väg hit (plan, force, sol, GR-garanti, gäst,
            # switch-only). Stale mätare: aldrig över säkringen (taket är
            # då redan <=10 A och grinden stängd). Switch-only-grinden
            # nedan räknar sedan per bil.
            _meter_fresh = _fuse_cap_fresh and _load_cap_fresh
            _ceilings = {_c: fuse_guard.per_car_ceiling_a(
                CAR_SPECS.get(_c) or {}, _fuse_cfg["fuse_a"], _fuse_cfg["margin_a"], _meter_fresh)
                for _c in car_ids}
            _clamped = fuse_guard.clamp_ev_limits_gated(
                {c: ev_amps.get(c, 0) for c in car_ids}, _so_cap, _ceilings)
            _over_fuse_notes = {}
            for _c in car_ids:
                if _clamped.get(_c, 0) < ev_amps.get(_c, 0):
                    print(f"⚡ {_c}: laddgränsen klampas {ev_amps[_c]} -> {_clamped[_c]} A "
                          f"mot säkringstaket ({_so_cap:g} A sammanlagt).")
                    ev_amps[_c] = _clamped[_c]
                # Ärlig förklaring i appen när bruttotaket binder för en bil
                # vars laddare kunde ha gått över säkringen.
                if ev_amps.get(_c, 0) >= _ceilings.get(_c, 0) > 0:
                    _note = fuse_guard.over_fuse_explanation(
                        CAR_SPECS.get(_c) or {}, _fuse_cfg["fuse_a"],
                        _fuse_cfg["margin_a"], _meter_fresh)
                    if _note:
                        _over_fuse_notes[_c] = _note
            for car_id in car_ids:
                _drv = physical_charger_drivers.get(car_charger_id.get(car_id))
                if ev_amps[car_id] <= 0 or not getattr(_drv, "switch_only", False):
                    _switch_only_blocked.pop(car_id, None)
                    continue
                _full_a = int((CAR_SPECS.get(car_id) or {}).get("max_a") or 16)
                _reserved = 0
                for _other in car_ids:
                    if _other == car_id or ev_amps[_other] <= 0:
                        continue
                    _odrv = physical_charger_drivers.get(car_charger_id.get(_other))
                    _reserved += int((CAR_SPECS.get(_other) or {}).get("max_a") or 16) \
                        if getattr(_odrv, "switch_only", False) else ev_amps[_other]
                _avail_a = _so_cap - _reserved
                _allowed, _why = fuse_guard.switch_only_decision(
                    _full_a, _avail_a, own_load_balancing=getattr(_drv, "own_load_balancing", False),
                    grid_limit_a=getattr(_drv, "grid_limit_a", None), fuse_a=_fuse_cfg["fuse_a"],
                    over_fuse_allowed=fuse_guard.over_fuse_gate(
                        CAR_SPECS.get(car_id) or {}, _fuse_cfg["fuse_a"],
                        _fuse_cfg["margin_a"], _meter_fresh)[0])
                if _allowed:
                    _switch_only_blocked.pop(car_id, None)
                    continue
                ev_amps[car_id] = 0
                ev_set_phases[car_id] = None
                if _why == "over_fuse_gate":
                    _note = fuse_guard.over_fuse_explanation(
                        CAR_SPECS.get(car_id) or {}, _fuse_cfg["fuse_a"],
                        _fuse_cfg["margin_a"], _meter_fresh) or (
                        f"Laddboxen kan bara slås på/av och drar då {_full_a} A, över huvudsäkringen "
                        f"({_fuse_cfg['fuse_a']} A), så laddningen väntar.")
                elif _why == "own_load_balancing_invalid":
                    _note = (f"Laddboxen kan bara slås på/av och drar då {_full_a} A. Egen lastbalansering är angiven "
                             f"men nätgränsen saknas eller ligger inte minst 1 A under huvudsäkringen "
                             f"({_fuse_cfg['fuse_a']} A), så laddningen väntar tills hela strömmen ryms inom säkringen.")
                else:
                    _note = (f"Laddboxen kan bara slås på/av och drar då {_full_a} A, men säkringen tillåter just nu "
                             f"{max(0, int(_avail_a))} A. Laddningen väntar tills hela strömmen ryms.")
                ev_reason_stop[car_id] = _note
                if _switch_only_blocked.get(car_id) != _note:
                    print(f"⚡ {(CAR_SPECS.get(car_id) or {}).get('name') or car_id}: {_note}")
                _switch_only_blocked[car_id] = _note

            # #1274: efter ett stopp väntar nästa start, så laddboxen inte låser sig.
            # Säkringsstopp och strömsänkning går fortfarande direkt.
            for car_id in car_ids:
                _held, _left = _ev_restart.hold(car_id, ev_amps.get(car_id, 0), time.time())
                if _left is None:
                    _ev_restart_logged.discard(car_id)
                    continue
                ev_amps[car_id] = _held
                ev_reason_stop[car_id] = _ev_restart.reason(_left)
                if car_id not in _ev_restart_logged:
                    print(f"⚡ {car_id}: {ev_reason_stop[car_id]}")
                    _ev_restart_logged.add(car_id)

            current_chosen_temp = (int(gpm_actions["pump_target_temp"] * 10)
                                   if gpm_actions.get("pump_target_temp") is not None else None)
            current_chosen_water = decisions.WATER_ON if gpm_actions.get("pump_run_water") else decisions.WATER_OFF
            current_mode = gpm_actions["pump_mode"]

            # Fasväxling - FIX: flagga pågående fasbyte så det vanliga EV-limit-blocket
            # nedan inte skickar tillbaka ström på laddaren medan fasbytestråden
            # förbereder kontaktorbrytning vid 0A.
            ev_phase_switch_active = {car_id: False for car_id in car_ids}
            # EW-A2R4B: återställning till 3-fas mot en box vars fasläge aldrig
            # ändras (enfasigt kopplad OCPP-box / mätvärden bara på L1) begärdes
            # varje minut; varje försök nollade gränsen och blockerade start.
            # Spärren ger växande paus mellan försöken och laddningen går
            # emellan på boxens verkliga faser. Nedväxling till 1-fas spärras
            # inte: där är pausen säkerheten (enfasorder på trefasbox vore
            # tredubbel effekt), och sol-logiken sätter redan 0 A vid mismatch.
            for _c in car_ids:
                _phase_switch_gate.note_current(
                    _c, ev_power.phase_count((car_charger_data.get(_c) or {}).get("phases")))
            cars_switching = [c for c in car_ids if ev_set_phases[c] and (
                ev_set_phases[c] != 3
                or _phase_switch_gate.should_attempt(c, 3, time.time()))]
            if cars_switching:
                print("⚡ Fasbyte begärt! Asynkron omstart startad för säker kontaktor-brytning...")
                def phase_switch_async(_cars=cars_switching, _ids=dict(car_charger_id), _phases=dict(ev_set_phases)):
                    for c in _cars:
                        charger_set_limit(_ids[c], 0, reason="Fasbyte förbereds")
                    time.sleep(15)
                    for c in _cars:
                        charger_set_phases(_ids[c], _phases[c])
                threading.Thread(target=phase_switch_async).start()
                for car_id in cars_switching:
                    last_sent_ev_limit[car_id] = 0
                    _ev_restart.note_sent(car_id, 0, time.time(), phase_switch=True)
                    ev_phase_switch_active[car_id] = True

            # EV Limit
            for car_id in car_ids:
                charger_data = car_charger_data.get(car_id)
                charger_id = car_charger_id.get(car_id)
                connected = charger_connected(charger_data)
                _log_charger_status_if_changed(car_id, charger_data)
                if connected and (charger_data.get("power_kw") or 0) > 0.5:
                    try:                                # lär bilens faser och egen maxström (ev_limits.py)
                        if _ev_learn.observe(car_id, [charger_data.get(k) for k in ("current_l1", "current_l2", "current_l3")], ev_amps[car_id]):
                            _ev_learn.apply(CAR_SPECS, _EV_EXPLICIT)
                        if time.time() - _ev_learn_saved["at"] > 900 and str(_ev_learn.data) != _ev_learn_saved["sig"]:
                            _ew_settings.update(learned_ev=_ev_learn.data)
                            _ev_learn.apply(CAR_SPECS, _EV_EXPLICIT)
                            _ev_learn_saved.update(at=time.time(), sig=str(_ev_learn.data))
                    except Exception as _le:
                        print(f"⚠️ Inlärning av bilens gränser ({car_id}): {_le}")
                if connected:
                    # FIX: hoppa över ström-sättning under pågående fasbyte (laddaren ska ligga på 0A)
                    if not ev_phase_switch_active[car_id]:
                        _drv = physical_charger_drivers.get(charger_id)
                        if not getattr(_drv, "switch_only", False):
                            # Hysteres bara uppåt +1 A (sänkning/start direkt):
                            # gränsen ska inte flappar med huslasten vid 0 A.
                            _held_from = _ev_limit_pending.get(car_id)
                            ev_amps[car_id], _pend = fuse_guard.damp_limit_increase(
                                last_sent_ev_limit.get(car_id), ev_amps[car_id],
                                _held_from, ts=time.time())
                            if _pend is None:
                                _ev_limit_pending.pop(car_id, None)
                            else:
                                if _held_from is None:
                                    print(f"⚡ {car_id}: håller laddgränsen {ev_amps[car_id]} A "
                                          f"(+1 A väntar, säkringstaket svänger).")
                                _ev_limit_pending[car_id] = _pend
                        if ev_amps[car_id] > 0 and getattr(_drv, "switch_only", False):
                            # #876: grinden ovan har släppt igenom den, så laddaren drar full
                            # ström - registrera det som skickat, annars ser nödbromsen (10 s)
                            # och rampbudgeten aldrig lasten. set_limit_a(>0) returnerar False
                            # för switch-only, det finns ingen gräns att skicka.
                            _full_a = int((CAR_SPECS.get(car_id) or {}).get("max_a") or 16)
                            if last_sent_ev_limit.get(car_id) != _full_a:
                                if not shadow.active():
                                    _ramp.grant("ev", _full_a - (last_sent_ev_limit.get(car_id) or 0))
                                last_sent_ev_limit[car_id] = _full_a
                                _ev_restart.note_sent(car_id, _full_a, time.time())
                        elif ev_amps[car_id] != last_sent_ev_limit.get(car_id):
                            if charger_set_limit(charger_id, ev_amps[car_id], reason=ev_reason_stop.get(car_id)):
                                if not shadow.active():
                                    _ramp.grant("ev", ev_amps[car_id] - (last_sent_ev_limit.get(car_id) or 0))
                                last_sent_ev_limit[car_id] = ev_amps[car_id]
                                _ev_restart.note_sent(car_id, ev_amps[car_id], time.time())
                        if ev_amps[car_id] > 0 and charger_data.get("status") in ["awaiting_start", "paused", "off"]:
                            charger_turn_on(charger_id)
                        _check_ev_stall(car_id, ev_amps[car_id], charger_data, charger_id, ev_phase_switch_active[car_id], now)
                        _check_ev_unpaused(car_id, ev_amps[car_id], charger_data, charger_id, ev_phase_switch_active[car_id], now)
                    try:                    # #385: varför bilen får mindre än vi bad om (visas i appen)
                        _ln = _switch_only_blocked.get(car_id) or _over_fuse_notes.get(car_id) or charger_limit.explain(last_sent_ev_limit.get(car_id), charger_data) or ""
                        if _ln != (all_overrides.get(f"{car_id}_limit_note") or ""):
                            logger.set_override(f"{car_id}_limit_note", _ln)
                            all_overrides[f"{car_id}_limit_note"] = _ln
                            if _ln:
                                print(f"🔌 {(CAR_SPECS.get(car_id) or {}).get('name') or car_id}: {_ln}")
                    except Exception as _lne:
                        print(f"⚠️ Förklaring av laddboxens gräns ({car_id}): {_lne}")
                    try:                    # #390: målet i fara - varna innan det är för sent (visas i appen, en avisering per mål)
                        _sp = CAR_SPECS.get(car_id) or {}
                        _cdp = globals().get("car_data_for_plan") or {}
                        _bkwh = float(_sp.get("battery_kwh") or decisions.DEFAULT_BATTERY_KWH)
                        _t_dt, _t_soc, _kwh, _ = decisions.get_car_plan_details(now, car_id, ev_schedule, car_soc.get(car_id), _bkwh,
                                                                              _cdp.get(f"{car_id}_ready_by"), _cdp.get(f"{car_id}_ready_soc"),
                                                                              floor_soc=ev_rules.get(car_id)["floor_soc"])   # mål utan klar-tid varnas inte
                        _ph = charger_data.get("phases") if str(charger_data.get("phases")) in ("1", "3") else _sp.get("phases")
                        _risk = _ev_missed_mod.goal_at_risk(car_soc.get(car_id), _t_soc, _t_dt, now, _bkwh,
                                                            _ev_missed_mod.effective_kw(_sp.get("max_a"), 3 if str(_ph) in ("3", "auto") else 1, charger_data))
                        _rt = _risk[0] if _risk else ""
                        if _rt != (all_overrides.get(f"{car_id}_goal_risk") or ""):
                            logger.set_override(f"{car_id}_goal_risk", _rt)
                            all_overrides[f"{car_id}_goal_risk"] = _rt
                        if _risk and _goal_risk_alerted.get(car_id) != _t_dt:
                            _goal_risk_alerted[car_id] = _t_dt
                            _gname = _sp.get("name") or car_id
                            print(f"⏰ {_gname}: {_rt}")
                            notifier.send_emil(f"⏰ {_gname} hinner inte målet", _rt, {"tag": f"goal_risk_{car_id}"}, key="elbil")
                    except Exception as _gre:
                        print(f"⚠️ Kontroll av laddmålet ({car_id}): {_gre}")
                else:
                    last_sent_ev_limit[car_id] = None
                    _ev_limit_pending.pop(car_id, None)
                    _ev_restart.clear(car_id)
                    _ev_restart_logged.discard(car_id)
                    _phase_switch_gate.clear(car_id)  # ny inkoppling = nytt fasbytesförsök
                    if all_overrides.get(f"{car_id}_limit_note"):
                        logger.set_override(f"{car_id}_limit_note", "")
                        all_overrides[f"{car_id}_limit_note"] = ""
                try:
                    _sib = any(
                        ((car_charger_data.get(_o) or {}).get("power_kw") or 0) > 0.5
                        for _o in car_ids if _o != car_id
                    )
                    _track_ev_need(car_id, car_soc.get(car_id), ev_amps.get(car_id, 0),
                                   charger_data if connected else None, _sib, now)
                except Exception as _twe:
                    print(f"⚠️ Missad-laddning-spårning ({car_id}): {_twe}")
                # Laddar bilen långsammare än vi beställt? Säg varför (ev_hold.py) - visas i appen och på webben
                try:
                    _ht = _ev_hold.step(car_id, ev_amps[car_id] if connected and not ev_phase_switch_active[car_id] else 0,
                                        charger_data, time.time())
                    if _ht:
                        _ev_hold_now[_EV_NAMES.get(car_id, car_id.capitalize())] = _ht
                    # #802: senaste laddstoppets skäl (laddaren/bilen/EW:s beslut, annars ärligt okänt)
                    # sparas för bilkortet; samma text förklarar journalens avvikelse i stället för "Laddade inte".
                    _car_state = (car_data.get(car_id) or {}).get("charging_state")
                    _stop = _ev_stop.step(car_id, connected=connected, reading=charger_data,
                                          ordered_a=ev_amps[car_id], car_charging_state=_car_state,
                                          ew_reason=ev_reason_stop.get(car_id),
                                          phase_switch=ev_phase_switch_active[car_id],
                                          data_age_min=_charger_data_age_min(car_id, now), now=now,
                                          shadow=shadow.active())
                    if _stop:
                        logger.set_override(f"{car_id}_stop_note", json.dumps(_stop, ensure_ascii=False))
                        all_overrides[f"{car_id}_stop_note"] = json.dumps(_stop, ensure_ascii=False)
                        print(f"🚗ℹ️ {_EV_NAMES.get(car_id, car_id.capitalize())}: {_stop['text']}")
                    if connected and not ev_phase_switch_active[car_id]:
                        _note = _ht
                        if not _note and ev_amps[car_id] > 0 and _ev_stop_mod.drawing(charger_data) is False:
                            _note = _ev_stop_mod.reason_text(ev_amps[car_id], charger_data, _car_state)[0]
                        _journal.append(control_journal.check_ev(_EV_NAMES.get(car_id, car_id.capitalize()), ev_amps[car_id],
                                                                 charger_data, _note,
                                                                 requested_a=homeassistant._get_numeric_state(
                                                                     ((_EV_BY_ID.get(car_id) or {}).get("entities") or {}).get("charging_amps") or "")))
                except Exception as _he:
                    print(f"⚠️ Laddförklaringen ({car_id}): {_he}")
            _hs = json.dumps(_ev_hold_now, ensure_ascii=False, sort_keys=True) if _ev_hold_now else "ok"
            if _hs != _ev_hold_state["stored"]:
                if _ev_hold_now:
                    print(f"🚗ℹ️ Laddar långsammare än planen: {'; '.join(_ev_hold_now.values())}")
                logger.set_override("ev_hold", _hs)
                _ev_hold_state["stored"] = _hs
            _ev_hold_now.clear()

            # Pump Setpoint
            ov_smart_mode = all_overrides.get("pump_smart_mode", "auto")
            _owners = control_owners.load()
            if control_owners.pump_self(_owners):
                # Pumpen sköter sig själv: inget rumsbörvärde skrivs, och en
                # kurvförskjutning EW satt nollställs en gång vid bytet.
                if not globals().get("_pump_self_reset_done"):
                    globals()["_pump_self_reset_done"] = True
                    if heat_pump_driver.reset_curve_offset():
                        print("♨️ Pumpen sköter sig själv: kurvförskjutningen nollställd, EnergyWizard rör inte pumpen.")
                    last_sent_temp = None
            else:
                globals()["_pump_self_reset_done"] = False
            if current_chosen_temp is not None and ov_smart_mode != "manual" and not control_owners.pump_self(_owners):
                ov_heat  = all_overrides.get("heat", "auto")
                if ov_heat == "on": current_chosen_temp = int(cfg["temp_cheap"] * 10)
                elif ov_heat == "off": current_chosen_temp = int(cfg["temp_expensive"] * 10)
                elif _gr_shift_ctx is not None:
                    # Grid Rewards-block: värmen flyttas undan mot komfortgolvet
                    # (premium+opt-in grindas i load_shift; manuell Varm/Sänkt ovan vinner).
                    _shift = grid_rewards.load_shift(
                        _gr_shift_ctx["config"], time.time(),
                        is_entitled=_gr_shift_ctx["entitled"],
                        tibber_active=_gr_shift_ctx["active"],
                        tibber_w=_gr_shift_ctx["tibber_w"],
                        fuse_limit_w=_gr_shift_ctx["fuse_limit_w"],
                        heat_target_c=current_chosen_temp / 10.0,
                        heat_floor_c=cfg.get("temp_expensive"))
                    if _shift["active"] and _shift["heat_target_c"] is not None:
                        current_chosen_temp = int(round(_shift["heat_target_c"] * 10))
                
                actual_pump_setpoint = pump_data.get("room_temp_setpoint") if pump_data else None
                # #978: målet kan ligga utanför pumpens registerintervall (Thermia 10-29 °C, t.ex. lågt
                # bortamål). Det som jämförs, journalförs och skrivs är det klampade värdet - annars
                # avvisas skrivningen med ❌, eller skrivs samma klampade värde om varje minut för att
                # pumpen aldrig kan visa det oklampade målet. Visat mål (current_chosen_temp) ändras inte.
                effective_chosen_temp = int(round(room_setpoint.clamp(heat_pump_driver, current_chosen_temp / 10.0) * 10))
                needs_update = False
                # #865: logga bara journalavvikelse när vi redan skickat detta börvärde i ett tidigare varv
                # (inte samma minut som vi precis byter måltemp, innan set_room_temp ens hunnit anropas).
                if last_sent_temp == effective_chosen_temp:
                    _journal.append(control_journal.check_pump(effective_chosen_temp / 10.0, actual_pump_setpoint))
                if actual_pump_setpoint is not None:
                    # #865: pumpar som lagrar hela grader (Thermia/Husdata läser tillbaka 18,7 som 18,0) ska inte
                    # få samma värde omskrivet via Modbus varje minut när vi redan skickat det.
                    _quant_ok = (
                        last_sent_temp == effective_chosen_temp
                        and actual_pump_setpoint == int(actual_pump_setpoint)
                        and 0.0 <= (effective_chosen_temp / 10.0 - actual_pump_setpoint) < 1.0
                    )
                    if not _quant_ok and abs(round(actual_pump_setpoint * 10) - effective_chosen_temp) > 5:
                        needs_update = True
                elif last_sent_temp != effective_chosen_temp:
                    needs_update = True

                _has_pump = not isinstance(heat_pump_driver, house_config.NullHeatPumpDriver)
                # #1121: simulerad skrivning (globalt skuggläge eller obekräftad
                # overifierad pump) journalförs av drivrutinen men skickas aldrig.
                # Den får varken sätta last_sent_temp eller blockera den första
                # verkliga skrivningen efter bekräftelse i 15 minuter.
                _gate_heat = _sharp_gate.paused("heat")
                _pump_simulated = shadow.active() or bool(_gate_heat) \
                    or not pump_shadow.allowed(
                        house_cfg.get("heat_pump") or {})
                if needs_update and not system_test.active() and (
                        not _space_heat.owns_room_control
                        and _pump_write_guard.should_attempt(
                            effective_chosen_temp, time.time(), has_pump=_has_pump,
                            simulated=_pump_simulated)):
                    if effective_chosen_temp != current_chosen_temp and not _pump_simulated:
                        _rng = room_setpoint.target_range(heat_pump_driver)
                        print(f"⚠️ Rumsbörvärde {current_chosen_temp/10.0:.1f} °C ligger utanför pumpens "
                              f"{_rng[0]:.0f}-{_rng[1]:.0f} °C - skriver {effective_chosen_temp/10.0:.1f} °C.")
                    # Drivrutinerna tar °C (HeatPumpDriver.set_room_temp); effective_chosen_temp är i tiondelar (issue #151:
                    # NIBE/myUplink/climate fick 200 °C i stället för 20,0). Thermia räknar om till tiondelar själv.
                    _pump_ok = heat_pump_driver.set_room_temp(effective_chosen_temp / 10.0)
                    _pump_write_guard.record(effective_chosen_temp, bool(_pump_ok), time.time(),
                                             simulated=_pump_simulated)
                    if _pump_simulated:
                        # Skuggläge/obekräftad pump (Thailand EW-KKBMJ: raden
                        # "Sätter pumpens måltemp..." sågs 1107 gånger trots
                        # skuggläge): säg rakt ut att inget skickats. Vakten
                        # stryper samma simulerade mål till en rad per kvart.
                        print(f"🧪 Skuggläge: skulle sätta pumpens måltemp till "
                              f"{effective_chosen_temp/10.0}°C – inte skickat till pumpen."
                              + (f" (skarp-grind pausad: {_gate_heat})"
                                 if _gate_heat and not shadow.active() else ""))
                    elif _pump_ok:
                        last_sent_temp = effective_chosen_temp
                        print(f"🔧 Sätter pumpens måltemp till {effective_chosen_temp/10.0}°C...")
                    elif not _pump_ok:
                        # Ärlig logg: obekräftat betyder att skrivningen kan ha landat men
                        # återläsningen inte hann med - inte bevisat att pumpen är tyst.
                        # Minnet nollställs så ett mål tillbaka till förra värdet skickas.
                        last_sent_temp = None
                        print(f"⚠️ Pumpens måltemp {effective_chosen_temp/10.0}°C obekräftat "
                              f"(skrivningen kan ha landat, återläsningen hann inte med) "
                              f"- försöker igen om {pump_write_guard.RETRY_S/60:.0f} min.")
            else:
                ov_pump_mode = all_overrides.get("pump_operating_mode", "auto")
                try:
                    manual_mode = int(ov_pump_mode)
                    if (manual_mode != last_sent_operating_mode
                            and not isinstance(heat_pump_driver,
                                               house_config.NullHeatPumpDriver)):
                        print(f"🔧 Överstyrning: Sätter pump manuellt till {manual_mode}")
                        if heat_pump_driver.set_operating_mode(manual_mode):
                            last_sent_operating_mode = manual_mode
                            pump_operating_mode_from_pump = manual_mode 
                except (ValueError, TypeError):
                    pass

            # Höll vi planen? (control_journal.py) - inget i skuggläge, där beställs ingenting
            if not shadow.active():
                try:                                   # #387: aviseringsrader som inte kunde sparas tidigare
                    import notify_log
                    notify_log.flush()
                except Exception:
                    pass
                control_journal.record(logger.get_db, _journal[-12:], time.time())
            _journal.clear()

            # Solar Limit
            new_solar_limit = gpm_actions.get("solar_limit_pct")
            # Flashminnet i växelriktaren tål begränsat antal skrivningar - start/stopp direkt,
            # finjustering högst var 5:e minut (solar_write_guard.py).
            if isinstance(new_solar_limit, (int, float)) and solar_write_guard.should_write(
                    new_solar_limit, last_sent_solar_limit, last_solar_write_at, now):
                if solar_driver.set_export_limit_pct(int(new_solar_limit)):
                    last_sent_solar_limit = new_solar_limit
                    last_solar_write_at = now
                    
            if new_solar_limit is not None:
                is_limiting = new_solar_limit < 100
                if is_limiting and not last_solar_notified_state:
                    if last_solar_notify_time is None or (now - last_solar_notify_time) > timedelta(hours=2):
                        if should_notify("notify_solar_limit"): notifier.notify_solar_limit_start(new_solar_limit)
                        last_solar_notified_state = True
                        last_solar_notify_time = now
                    solar_limit_debounce_counter = 0
                elif not is_limiting and last_solar_notified_state:
                    solar_limit_debounce_counter += 1
                    if solar_limit_debounce_counter >= 15:
                        if should_notify("notify_solar_limit"): notifier.notify_solar_limit_stop()
                        last_solar_notified_state = False
                        last_solar_notify_time = now
                        solar_limit_debounce_counter = 0
                elif is_limiting and last_solar_notified_state:
                    solar_limit_debounce_counter = 0

            # Spabad
            new_spa_target = gpm_actions["spa_target"]
            new_spa_eco = gpm_actions["spa_eco"]
            # Hård spärr (Anton 2026-12-17): målet får aldrig över inställd max,
            # och mål på/under eco-golvet är alltid eco — även om beslutet kom
            # från molnplaneraren med äldre kod. Annars går Balboa till high-range,
            # HA avvisar 10 °C och high-lägets gamla börvärde (~30) värmer badet.
            _spa_max = cfg.get("spa_max_temp")
            if new_spa_target is not None and _spa_max is not None:
                new_spa_target = min(float(new_spa_target), float(_spa_max))
            _spa_floor = cfg.get("spa_low_temp")
            if new_spa_target is not None and _spa_floor is not None and float(new_spa_target) <= float(_spa_floor):
                new_spa_eco = True
            if _gr_shift_ctx is not None and not cfg.get('spa_force_heat', False) \
                    and not spa_schedule_active:
                # Grid Rewards-block: spabadets uppvärmning skjuts till eco-golvet
                # och hämtas upp av planen när blocket släpper. Badtid/tvångsvärme vinner.
                _shift = grid_rewards.load_shift(
                    _gr_shift_ctx["config"], time.time(),
                    is_entitled=_gr_shift_ctx["entitled"],
                    tibber_active=_gr_shift_ctx["active"],
                    tibber_w=_gr_shift_ctx["tibber_w"],
                    fuse_limit_w=_gr_shift_ctx["fuse_limit_w"],
                    spa_target_c=new_spa_target, spa_floor_c=cfg.get("spa_low_temp"))
                if _shift["active"] and _shift["spa_target_c"] is not None:
                    new_spa_target = _shift["spa_target_c"]
                    new_spa_eco = True
            actual_spa_target = gecko_data.get("target_temp") if gecko_data else None
            actual_spa_eco = gecko_data.get("economy_mode") == 1.0 if gecko_data else None

            if HAS_SPA and cfg.get('spa_force_heat', False):
                print(f"🔥 [TVÅNGSVÄRME AKTIV] GPM Mål: {new_spa_target}°C, Eco: {new_spa_eco} | Faktiskt i HA: {actual_spa_target}°C")

            _spa_changed = (last_sent_spa_target != new_spa_target
                            or last_sent_spa_eco != new_spa_eco)
            _spa_drift = ((actual_spa_target is not None
                           and abs(actual_spa_target - new_spa_target) > 0.1)
                          or (actual_spa_eco is not None
                              and actual_spa_eco != new_spa_eco))
            # Samma mål skickas högst var 15:e minut: ett bad som avrundar
            # eller inte svarar ska inte få kommandon varje minut för evigt.
            _spa_throttled = (not _spa_changed and last_spa_send_at is not None
                              and (now - last_spa_send_at) < timedelta(minutes=15))
            if (HAS_SPA and _sharp_gate.paused("spa")
                    and (_spa_changed or _spa_drift)):
                # Skarp-grind: spabadets eget mål gäller tills mätaren
                # lever igen. last_sent rörs inte, så målet skickas
                # när grinden släpper.
                shadow.record("spabad (skarp-grind pausad)",
                              f"mål {new_spa_target} eco {new_spa_eco}")
            if (HAS_SPA and not control_owners.spa_off()
                    and not _sharp_gate.paused("spa")
                    and not system_test.active() and not _spa_throttled
                    and (_spa_changed or _spa_drift)):
                print(f"🛁 => SKICKAR NYA VÄRDEN TILL SPABADET! (Eco: {new_spa_eco}, Target: {new_spa_target}°C)")
                spa_driver.set_economy(new_spa_eco)
                time.sleep(0.5)
                spa_driver.set_target_temp(float(new_spa_target))
                last_spa_send_at = now
                if not shadow.active():
                    last_sent_spa_target = new_spa_target
                    last_sent_spa_eco = new_spa_eco

            # Notifieringsblock
            if current_target_limit > 0 and consumed_kwh_this_hour > allowed_kwh_now * 0.95 and allowed_kwh_now > 0:
                if last_peak_shaving_notify_time is None or (now - last_peak_shaving_notify_time) > timedelta(hours=2):
                    if should_notify("notify_peak_shaving"):
                        notifier.alert_peak_shaving_warning(consumed_kwh_this_hour, current_target_limit)
                    last_peak_shaving_notify_time = now

            if current_minute % 5 == 0:
                is_pump_running = pump_data and (pump_data.get("compressor_running", 0) == 1 or pump_data.get("pump_heat_running", 0) == 1)
                is_spa_heating = gecko_data and str(gecko_data.get("heater_state", "")).lower() == "heating"
                if not is_pump_running and not is_spa_heating and ev_kw_now < 0.5:
                    actual_base_load_kw = house_consumption_w / 1000.0 if house_consumption_w is not None else None
                    predicted_base_kw = learning.predict_base_load(now, dynamic_base_load_profile)
                    if actual_base_load_kw is not None and actual_base_load_kw > (predicted_base_kw * 1.5) and actual_base_load_kw > (predicted_base_kw + 1.0):
                        if last_anomaly_notify_time is None or (now - last_anomaly_notify_time) > timedelta(hours=24):
                            notifier.send_emil("🚨 Onormal Baslast Upptäckt!", f"Huset drar {actual_base_load_kw:.1f} kW.")
                            last_anomaly_notify_time = now

            weekday = now.weekday()
            notify_hour = 9 if weekday == 6 else 7
            today_date = now.date()
            if now.hour == notify_hour and now.minute == 0 and last_morning_notify_date != today_date:
                if all_prices and should_notify("notify_price_tip"):
                    notifier.morning_price_tip(all_prices, cfg["cheap_hours_count"], weekday)
                last_morning_notify_date = today_date

            if now.hour == 8 and now.minute == 0 and last_disk_check_date != today_date:
                asyncio.run(asyncio.to_thread(logger.downsample_old_data, 6))
                storage = logger.get_storage_info()
                last_disk_check_date = today_date
                if storage["disk_pct"] >= DISK_WARN_PCT:
                    notifier.alert_disk_warning(storage["disk_pct"], storage["disk_free_gb"], storage["db_total_gb"] or 0, storage["sensor_log_gb"] or 0)
                else:
                    print(f"💾 Disk OK: {storage['disk_pct']:.0f}%")

            if current_price is not None and all_prices:
                new_price_state = "normal"
                if decisions.is_price_high(current_price, all_prices): new_price_state = "high"
                elif decisions.is_price_low(current_price): new_price_state = "low"
                
                if new_price_state != last_price_state:
                    if new_price_state == "high" and should_notify("notify_high_low"):
                        notifier.alert_high_price(current_price, sum(all_prices)/len(all_prices) * decisions.PRICE_HIGH_MULTIPLIER)
                    elif new_price_state == "low" and should_notify("notify_high_low"):
                        notifier.alert_low_price(current_price)
                    last_price_state = new_price_state

            if pump_data and pump_data.get("alarm_active") == 1:
                alarm_code = pump_data.get("alarm_code", 0)
                if alarm_code != last_pump_alarm_code:
                    if should_notify("notify_pump_alarm"): notifier.alert_pump_alarm(alarm_code)
                    last_pump_alarm_code = alarm_code
            elif pump_data:
                last_pump_alarm_code = None

            if solar_data:
                inv_status = solar_data.get("status")
                if inv_status == 3 and not last_solar_error_sent:
                    if should_notify("notify_solar_error"): notifier.alert_solar_error(inv_status)
                    last_solar_error_sent = True
                elif inv_status != 3:
                    last_solar_error_sent = False

            if gecko_data:
                c_temp = gecko_data.get("current_temp")
                t_temp = gecko_data.get("target_temp")
                if c_temp is not None and t_temp is not None:
                    is_reached = c_temp >= t_temp and t_temp >= 26.5  # vintermål 10 °C är aldrig "redo att bada"
                    if is_reached and not last_spa_reached:
                        if cfg.get("notify_spa_ready", True) and (last_spa_ready_notify_time is None or (now - last_spa_ready_notify_time) > timedelta(hours=4)):
                            notifier.notify_spa_ready(c_temp)
                            last_spa_ready_notify_time = now
                    last_spa_reached = is_reached

            for _c in car_ids:                       # "laddningen startade" per bil (förut bara Nissan)
                _cd = car_charger_data.get(_c) or {}
                c_status = _cd.get("status")
                _pw = float(_cd.get("power_kw") or 0.0)
                # 2026-11-12: status kunde bli "charging" med 0 kW (Leaf) och gav falsk startnotis
                # samtidigt som Tesla faktiskt laddade - kräv uppmätt effekt.
                if c_status == "charging" and _pw >= 0.5 and last_ev_status.get(_c) not in (None, "charging"):
                    if cfg.get("notify_ev_start", True):
                        notifier.notify_ev_charging(CAR_SPECS.get(_c, {}).get("name", _c), _pw)
                last_ev_status[_c] = c_status

            for _an, _ast in appliance_states.items():
                _run = str(_ast).lower() not in ("off", "unavailable", "unknown", "none", "idle", "standby", "av", "0", "0.0")
                if _run and last_appliance_running.get(_an) is False and cfg.get("notify_washer_start", True):
                    notifier.send_emil(f"🧺 {_an} har startat", f"{_an} är igång.", key="ovrigt")
                last_appliance_running[_an] = _run

            # --- SÄKERHETSLARM: Kallt inomhus (slår INTE på värmen) ---
            # Viktigt när pumpen står i manuellt läge, då GPM:s automatiska kylskydd är ur spel.
            if indoor_temp is not None:
                # Borta hålls huset vid frostskyddsmålet (standard 15 °C): tröskeln
                # sänks så larmet inte falsklarmar, men larmar fortfarande tydligt
                # under målet (away_recovery.cold_alert_threshold_c, larsfrisk-idé).
                _cold_limit = away_recovery.cold_alert_threshold_c(
                    away_mode_enabled, cfg.get("away_target_temp"))
                _cold_confirmed = _cold_alert_watch.update(indoor_temp < _cold_limit, now)
                if _cold_confirmed and not indoor_cold_alerted:
                    pump_is_manual = all_overrides.get("pump_smart_mode") == "manual"
                    notifier.alert_indoor_cold(indoor_temp, _cold_limit, pump_is_manual)
                    indoor_cold_alerted = True
                elif indoor_temp >= _cold_limit + 1.0:
                    indoor_cold_alerted = False  # Återställ när vi stigit tydligt över golvet

            # Badtillfällen (spa_bath_learn.py): "i bruk"-sensorn, eller ett snabbt temperaturfall (se nedan). Loggen används för att
            # föreslå badtider i appen.
            try:
                _bath_hit = False
                _in_use_e = ((house_cfg.get("spa") or {}).get("entities") or {}).get("in_use")
                if HAS_SPA and _in_use_e and str(homeassistant._get_raw_state(_in_use_e)).lower() == "on":
                    _bath_hit = True
            except Exception:
                _bath_hit = False
            _fall_hit = False
            if gecko_data and cfg.get("notify_spa_open", True) and current_minute % 15 == 0:
                c_temp = gecko_data.get("current_temp")
                if c_temp is not None and outdoor_temp is not None:
                    temp_1h_ago = logger.get_spa_temp_ago(60)
                    if temp_1h_ago is not None:
                        actual_drop = temp_1h_ago - c_temp
                        if actual_drop > 0:
                            c_intercept, c_slope = learning.get_cooling_rate_model()
                            expected_drop = learning.predict_cooling_rate(outdoor_temp or 0.0, c_temp, c_intercept)
                            if actual_drop >= (expected_drop + 1.0) and actual_drop >= 1.5:
                                _fall_hit = True
                                if last_spa_open_alert_time is None or (now - last_spa_open_alert_time) > timedelta(hours=4):
                                    if should_notify("notify_spa_open"): notifier.alert_spa_cover(actual_drop, expected_drop)
                                    last_spa_open_alert_time = now

            if HAS_SPA and (_bath_hit or _fall_hit):
                try:
                    _blog, _is_new = spa_bath_learn.record(_ew_settings.get("spa_bath_log"), now.replace(tzinfo=None))
                    if _is_new:
                        _ew_settings.update(spa_bath_log=_blog)
                        print(f"🛁 Badtillfälle registrerat ({'i bruk' if _bath_hit else 'temperaturfall'}).")
                except Exception as _ble:
                    print(f"⚠️ Badloggen: {_ble}")

            if gecko_data:
                solar_boost_now = gpm_actions.get("spa_solar_boost_active", False)
                if solar_boost_now and not last_spa_solar_boost_active:
                    if last_spa_boost_start_time is None or (now - last_spa_boost_start_time) > timedelta(hours=4):
                        if should_notify("notify_spa_boost"): notifier.notify_spa_solar_boost_start()
                        last_spa_boost_start_time = now
                    last_spa_solar_boost_active = True
                    spa_solar_boost_grace_counter = 0
                elif not solar_boost_now and last_spa_solar_boost_active:
                    spa_solar_boost_grace_counter += 1
                    if spa_solar_boost_grace_counter >= 15:
                        if last_spa_boost_stop_time is None or (now - last_spa_boost_stop_time) > timedelta(hours=4):
                            c_temp = gecko_data.get("current_temp")
                            if c_temp is not None and should_notify("notify_spa_boost"):
                                notifier.notify_spa_solar_boost_stop(c_temp)
                            last_spa_boost_stop_time = now
                        last_spa_solar_boost_active = False
                        spa_solar_boost_grace_counter = 0
                elif solar_boost_now and last_spa_solar_boost_active:
                    spa_solar_boost_grace_counter = 0

            # COP Estimering
            cop = None
            _pump_el = energy_balance.pump_el(pump_data, _estimate_pump_el_w)   # med källmärkning (#900)
            avg_tot = _pump_el["w"]   # okänd = None/NULL, aldrig 0 (genomlysning 2026-12-16)
            if pump_data is not None:
                pump_data["compressor_power_source"] = _pump_el["source"]
            if pump_data and pump_data.get("compressor_running") == 1:
                cop = energy_balance.estimate_cop(pump_data.get("forward_temp"), pump_data.get("brine_in_temp"))
                # Saknas framledning eller köldbärare (givare ur) är COP och värmeeffekt okända, inte uppskattade på 0 °C
                pump_data["compressor_power_kw"] = None if cop is None else round((avg_tot / 1000.0) * cop, 2)
            else:
                if pump_data: pump_data["compressor_power_kw"] = 0.0

            # ============================================================
            # Bounded local hot-water owner: after EV/battery grants so the
            # same measured headroom is not allocated twice in this loop.
            _hw_summary_status = None
            if (_hw_selected or _hot_water_runtime.controller is not None) and not control_owners.hotwater_off():
                try:
                    _hw_cfg = ((house_cfg.get("heat_pump") or {}).get("hot_water_control") or {})
                    _hw_owned = (_hot_water_runtime.controller is not None and
                        _hot_water_runtime.controller.state.get("phase") in {"active", "start_pending", "release_pending"})
                    _hw_guard = hot_water_runtime.permitted(
                        meter_fresh=_meter_ok_at["t"] is not None and 0 <= time.time() - _meter_ok_at["t"] < 120,
                        fuse_fresh=fuse_model.is_fresh(), currents=fuse_model.last_a(), filtered=fuse_model.filtered_a(),
                        fuse_a=_fuse_cfg["fuse_a"], margin_a=_fuse_cfg["margin_a"] + _ramp.pending_a("hot_water"),
                        peak_ok=not bool(cfg.get("peak_shaving_enabled", True)) or
                            float(consumed_kwh_this_hour) < float(allowed_kwh_now),
                        additional_kw=0 if _hw_owned else (_hw_cfg.get("comfort_policy") or {}).get("electrical_power_kw", 0))
                    _hot_water_runtime.tick(house_cfg, hot_water_driver,
                        _hw_data.get("water_temp_observation") or {}, now=time.time(),
                        shadow=shadow.active(), manual=_hw_manual, away=bool(away_mode_enabled),
                        hygiene=_hw_hygiene, guard_ok=_hw_guard,
                        manual_request=all_overrides.get("hotwater") if all_overrides.get("hotwater") in {"on", "off"} else None,
                        hygiene_target_c=leg_temp)
                    if (not _hw_owned and _hot_water_runtime.controller is not None and
                            _hot_water_runtime.controller.state.get("phase") in {"start_pending", "active"}):
                        _ramp.grant("hot_water", _hw_cfg["comfort_policy"]["electrical_power_kw"] * 1000 / 230)
                except Exception as exc:
                    if not _hot_water_runtime.failed:
                        print(f'Hot-water engine integration blocked ({type(exc).__name__})')
                    _hot_water_runtime.failed = True
                    _hot_water_runtime.report = {"state": "unavailable"}
                if _hw_selected:
                    _hw_summary_status = {}
                    try:
                        _hw_summary_status = hot_water_status.snapshot(_hot_water_runtime, time.time()) or {}
                        _hot_water_status.submit(_hot_water_runtime, time.time())
                    except Exception:
                        pass  # Status expires; publication cannot change control.

            # 🔧 KVARTS-TASK – Exekvera modbus & tyngre uppgifter
            # ============================================================
            _summary = decision_summary.summarize(gpm_actions["log"], gpm_actions,
                                                  hot_water=_hw_summary_status, now=now, missing=_SUMMARY_MISSING)
            current_decision = _summary["headline"]
            current_decision_items = _summary["items"]
            if _space_heat.enabled:
                try:
                    _space_kw = _space_heat.cfg.get('start_power_kw')
                    _space_guard = (nibe_space_heating.finite(_space_kw) and 0 < _space_kw <= 15
                        and hot_water_runtime.permitted(
                            meter_fresh=_meter_ok_at['t'] is not None and 0 <= time.time() - _meter_ok_at['t'] < 120,
                            fuse_fresh=fuse_model.is_fresh(), currents=fuse_model.last_a(), filtered=fuse_model.filtered_a(),
                            fuse_a=_fuse_cfg['fuse_a'], margin_a=_fuse_cfg['margin_a'] + _ramp.pending_a('space_heat'),
                            peak_ok=not bool(cfg.get('peak_shaving_enabled', True)) or
                                float(consumed_kwh_this_hour) < float(allowed_kwh_now), additional_kw=_space_kw))
                    _water_cycle = (_hot_water_runtime.controller.state if _hot_water_runtime.controller else {})
                    _space_report = _space_heat.tick(
                        homeassistant._states_cache if homeassistant.last_update_ok else {}, now=time.time(),
                        price=smart_plugs.policy_price(current_price, strategy, now, nordpool.planning_buy_price),
                        indoor=indoor_temp, target=(current_chosen_temp / 10.0 if current_chosen_temp is not None else cfg.get('temp_expensive', 20.0)), shadow=shadow.active(),
                        plan_price_high=(gpm_actions.get('space_heat_price_high') is True and current_mode == 'EXPENSIVE'
                                         and all_overrides.get('heat', 'auto') == 'auto'),
                        plan_indoor_min=cfg.get('indoor_min', 19.0),
                        heat_allowed=(ov_smart_mode != 'manual' and all_overrides.get('heat') != 'off'
                                      and not control_owners.pump_self()
                                      and not away_mode_enabled and not system_test.active()),
                        hot_water_busy=(_hw_manual or _hw_hygiene or _hw_data.get('hot_water_boost_active') is True
                            or _water_cycle.get('phase') in ('active', 'release_pending')),
                        hot_water_start_pending=_water_cycle.get('phase') == 'start_pending',
                        start_allowed=_space_guard, write=homeassistant.set_number_once)
                    if _space_report in ('degree_minutes_sent', 'degree_minutes_transport_unconfirmed') and _space_heat.pending[3] is True:
                        _ramp.grant('space_heat', _space_kw * 1000 / 230)
                except Exception:
                    _space_heat.failed = True
                    _space_report = 'unavailable'
                if _space_report != _space_heat.last_report:
                    print(f'NIBE space heating: {_space_report}')
                    _space_heat.last_report = _space_report

            if current_quarter != last_quarter:
                if pump_operating_mode_from_pump == 0 and last_sent_operating_mode is not None and last_sent_operating_mode != 0:
                    warning_msg = f"🚨 VARNING: Pumpens driftläge är 0 (All off) men förväntade {last_sent_operating_mode}."
                    print(warning_msg)
                    ai_thoughts_list.append(warning_msg)

                print(f"\n{'='*55}")
                print(f"  GPM Master Logic Tree Utvärderad: {now.strftime('%H:%M:%S')}")
                print(f"{'='*55}")
                
                if HAS_SPA and spa_reboot_stage == 0 and not control_owners.spa_off():
                    spa_driver.set_plug_power(True)
                
                for log_msg in gpm_actions["log"]:
                    print(f"  {log_msg}")

                if (ov_smart_mode != "manual" and not control_owners.hotwater_off()
                        and (not _hw_selected or _hw_manual or _hw_hygiene)
                        and not (_hw_selected and hot_water_driver is not heat_pump_driver)):
                    water_sp.apply(heat_pump_driver, gpm_actions["water_target_temp"], sleep=time.sleep)
                        
                    ov_water = all_overrides.get("hotwater", "auto")
                    if ov_water == "on": print("🔧 Överstyrning: Varmvatten TILL")
                    elif ov_water == "off": print("🔧 Överstyrning: Varmvatten FRÅN")

                last_quarter = current_quarter

            # ============================================================
            # 💾 SPARA TILL DATABASEN (Varje minut)
            # ============================================================
            logger.log_status(
                current_price, indoor_temp, water_temp,
                (current_chosen_temp / 10.0 if current_chosen_temp is not None else None), current_chosen_water,
                forward_temp, return_temp, calc_forward, outdoor_temp,
                avg_hl1, avg_hl2, avg_hl3, avg_tot,  # Använder Tibber faser för loggning här
                consumed_kwh, current_kwh,
                cloud_cover, wind_speed, avg_net, wind_dir,
                solar_now, pump_data, dict(solar_data or {}, limit_pct=current_solar_limit_pct,
                    battery_plan_id=((_battery.get("plan") or {}).get("plan_id")
                                     if battery_cfg["control"] == "styr" and battery_cfg.get("plan") else None),
                    battery_plan_rule=_battery.get("decision_rule")), ha_temps,
                # Laddboxarna loggas i installationens ordning (första -> ev_*, andra -> ev_carport_*) och bilarna under
                # sina egna id:n (<bil>_soc, <bil>_soc_stale ...). logger.py skapar kolumnerna och vekar
                # versaler (Volvo_Ex40 -> volvo_ex40), annars syns bilen inte på översikten (#293).
                (_charger_list[0] if _charger_list else None), cop=cop, ev_carport=(_charger_list[1] if len(_charger_list) > 1 else None),
                car_data={k: v for _c in car_ids for k, v in {
                    f"{_c}_soc": car_soc.get(_c),
                    f"{_c}_soc_stale": 1 if car_soc_stale.get(_c) else 0,
                    f"{_c}_climate_temp": (car_data.get(_c) or {}).get("climate_temp"),
                    f"{_c}_climate_state": (car_data.get(_c) or {}).get("climate_state"),
                    f"{_c}_charge_completed": ev_connection_state[_c]['charge_completed'],
                }.items()},
                pump_operating_mode=pump_operating_mode_from_pump,
                shelly_l1_a=avg_hl1, shelly_l2_a=avg_hl2, shelly_l3_a=avg_hl3,
                ev_avail_a=sum(ev_amps.values()),
                forecast_temp=forecast_temp, gecko=gecko_data, spa_power_w=spa_power_w,
                ai_action_log="\n\n".join(ai_thoughts_list),
                active_mode=current_mode, active_decision=current_decision,
                decision_summary=json.dumps(current_decision_items, ensure_ascii=False),
                price_forecast=next_price, house_consumption_w=house_consumption_w,
                pi_p_term=pi_p_term, pi_i_term=pi_i_term,
                peak_shaving_active=peak_shaving_active, force_heating_active=force_heating_active,
                watchdog_trips=watchdog_trips, predicted_cooling_rate=predicted_cooling_rate,
                expected_energy_wh=expected_energy_wh, current_target_limit=current_target_limit,
                predicted_base_load_kw=dynamic_predicted_base_load_kw, allowed_kwh_now=allowed_kwh_now,
                energy_evidence=energy_source_evidence.capture(house_cfg, homeassistant._states_cache,
                                                              pump_data or {}, now=time.time()),
                # Historiken märker prisets verkliga källa/datum: gårdagens
                # fallback-profil lagras aldrig som dagens verkliga pris.
                price_source=(strategy or {}).get("price_source"),
                price_date=(strategy or {}).get("price_date")
            )

            last_minute = current_minute

            # Publicera smartbox-värden till Home Assistant (för dashboard-kort). Egen tråd, fel ignoreras.
            try:
                _r1 = lambda v, n=1: round(float(v), n) if v is not None else None
                _pub = {
                    "sensor.smartbox_inomhustemp": (_r1(indoor_temp), {"friendly_name": "Smartbox Inomhustemperatur", "unit_of_measurement": "°C", "device_class": "temperature", "state_class": "measurement"}),
                    "sensor.smartbox_luftfuktighet": (_r1(ha_temps.get("indoor_humidity")), {"friendly_name": "Smartbox Luftfuktighet", "unit_of_measurement": "%", "device_class": "humidity", "state_class": "measurement"}),
                    "sensor.smartbox_elpris": (_r1(current_price, 3), {"friendly_name": "Smartbox Elpris", "unit_of_measurement": f"{nordpool.cost_settings()['symbol']}/kWh", "icon": "mdi:cash", "nasta_pris": _r1(next_price, 3)}),
                    "sensor.smartbox_maltemperatur": (_r1(current_chosen_temp / 10.0 if current_chosen_temp is not None else None), {"friendly_name": "Smartbox Måltemperatur", "unit_of_measurement": "°C", "device_class": "temperature", "state_class": "measurement"}),
                    "sensor.smartbox_framledning": (_r1(forward_temp), {"friendly_name": "Smartbox Framledning", "unit_of_measurement": "°C", "device_class": "temperature", "retur": _r1(return_temp), "beraknad": _r1(calc_forward)}),
                    "sensor.smartbox_utetemperatur": (_r1(outdoor_temp), {"friendly_name": "Smartbox Utetemperatur", "unit_of_measurement": "°C", "device_class": "temperature"}),
                    "sensor.smartbox_varmvatten": (_r1(water_temp), {"friendly_name": "Smartbox Varmvatten", "unit_of_measurement": "°C", "device_class": "temperature"}),
                    "sensor.smartbox_cop": (_r1(cop, 2), {"friendly_name": "Smartbox COP", "icon": "mdi:heat-pump"}),
                    "sensor.smartbox_lage": (current_mode, {"friendly_name": "Smartbox Läge", "icon": "mdi:brain"}),
                    "sensor.smartbox_beslut": ((current_decision or "")[:250] or None, {"friendly_name": "Smartbox Beslut", "icon": "mdi:head-cog", "per_enhet": current_decision_items, "fullstandigt": (current_decision or "")[:1500]}),
                    # Per bil: sensor.smartbox_<ha_name eller id>_batteri (Emils Leaf har ha_name: leaf i installationen)
                    **{f"sensor.smartbox_{CAR_HA_NAME.get(_c, _c)}_batteri": (
                        _r1(car_soc.get(_c), 0),
                        {"friendly_name": f"Smartbox {CAR_SPECS.get(_c, {}).get('name', _c)} batteri", "unit_of_measurement": "%",
                         "device_class": "battery", "senast_kand": bool(car_soc_stale.get(_c)),
                         "alder_min": (round((now - _soc_mem[_c][1]).total_seconds() / 60) if car_soc_stale.get(_c) and _soc_mem[_c][1] else 0)})
                       for _c in car_ids},
                    # SpotNav-idé: säg till batterisystemet (Predbat, EMHASS, växelriktarens BESS) när bilen
                    # laddar från NÄTET, så det kan låta bli att tömma batteriet i bilen. Av vid solladdning.
                    "binary_sensor.smartbox_elbil_laddar_fran_natet": (
                        "on" if any((a or 0) >= EV_MIN_CHARGE_AMPS for a in ev_amps.values())
                                and not getattr(gpm_engine, "ev_solar_charge_active", False) else "off",
                        {"friendly_name": "Smartbox Elbil laddar från nätet", "icon": "mdi:transmission-tower-import",
                         "bilar": [c for c, a in ev_amps.items() if (a or 0) >= EV_MIN_CHARGE_AMPS]}),
                    "binary_sensor.smartbox_kompressor": ("on" if (pump_data and pump_data.get("compressor_running") == 1) else "off", {"friendly_name": "Smartbox Kompressor", "device_class": "running"}),
                }
                threading.Thread(target=homeassistant.publish_states, args=(_pub,), daemon=True).start()
            except Exception as _pe:
                print(f"⚠️ Kunde inte publicera till HA: {_pe}")

            # Fas-inlärning: logga per-fas-effekt + spabadets aktiviteter (1/min) → underlag för
            # learnern som lär sig vilken fas som driver värmare/pump/blåsare/…
            try:
                if HAS_SPA:                                   # #156: inget spabad -> ingen fas-loggning
                    _spa_act = spa_driver.read_activities()
                    logger.log_spa_phase(spa_power_data.get('phase_a_w'), spa_power_data.get('phase_b_w'),
                                         spa_power_data.get('phase_c_w'), _spa_act)
                    if _spa_filter.enabled and not control_owners.spa_off():
                        try:
                            _bath_at = _next_bath if _next_bath is not None else (
                                target_dt if spa_schedule_active and target_dt and target_dt > now else None)
                            _spa_filter.tick(
                                now, current_mode, _spa_act,
                                (gecko_data or {}).get("heater_state"), bool(_in_bath), _bath_at,
                                (spa_power_data or {}).get("total_w"), homeassistant.set_switch,
                                shadow.record, shadow.active())
                        except Exception as _sfe:
                            print(f"Spabadets filtercykel hoppade över: {_sfe}")
            except Exception as _spe:
                print(f"spa_phase-logg hoppade över: {_spe}")

            if _electric_heat.zones:
                try:
                    _eh_price = nordpool.planning_buy_price(current_price, now) if current_price is not None else None
                    _eh_phases = [x for x in (avg_hl1, avg_hl2, avg_hl3) if isinstance(x, (int, float))]
                    _eh_headroom = ((_fuse_cfg["fuse_a"] - max(_eh_phases) - _fuse_cfg["margin_a"]) * 230.0
                                    if _eh_phases else None)
                    electric_heat_run = _electric_heat.tick(
                        now, _eh_price, dynamic_limit, (strategy or {}).get("hysteresis", 0.10), solar_net_w,
                        is_summer_now, away_mode_enabled, bool(strategy and strategy.get("price_fallback")),
                        lambda entity: homeassistant._get_numeric_attribute(entity, "temperature"),
                        homeassistant.set_climate_temperature, shadow.record,
                        shadow.active() or bool(_sharp_gate.paused("heat")),
                        planner_targets=(gpm_actions or {}).get("electric_heat_targets"),
                        fuse_headroom_w=_eh_headroom,
                        read_mode=homeassistant._get_raw_state,
                        write_mode=homeassistant.set_climate_hvac_mode)
                    if electric_heat_run and _electric_heat.control and not shadow.active():
                        print("Elvärme: " + "; ".join(electric_heat_run))
                except Exception as _ehe:
                    print(f"Elvärme hoppade över: {_ehe}")

            if _night_charge.boxes:
                try:
                    def _night_price(t, _buy=nordpool.planning_buy_price, _spot=nordpool.get_price_at):
                        spot = _spot(t)
                        return None if spot is None else _buy(spot, t)
                    night_run = _night_charge.tick(
                        now, _night_price, ev_fuse_cap_a, homeassistant._get_raw_state,
                        homeassistant.call_service, shadow.record,
                        shadow.active() or bool(_sharp_gate.paused("ev")),
                        homeassistant.get_power_w)
                    if night_run and _night_charge.control and not shadow.active():
                        print("Nattladdning: " + "; ".join(night_run))
                except Exception as _nce:
                    print(f"Nattladdning hoppade över: {_nce}")

            # ── LAST-NEDBRYTNING & MPC-SKUGG-BACKTEST ─────────────────────────────────────
            _run_load_breakdown_and_alerts(
                now, _charger_list, car_charger_data, avg_tot, spa_power_w,
                house_consumption_w, solar_prod_w, avg_net, avg_hl1, avg_hl2, avg_hl3,
            )
            _run_weekly_mpc_backtest()

        time.sleep(10)
    except Exception as e:
        print(f"🔥 KRITISKT FEL I HUVUDLOOPEN: {e}")
        import traceback
        traceback.print_exc()
        # Kodplatsen (fil:rad i EnergyWizards egen kod), aldrig feltexten - så att felet går att hitta (2026-11-08: Hus 33
        # rapporterade bara "main_loop: TypeError")
        telemetry.report_error(house_cfg, "main_loop@" + telemetry.code_location(e.__traceback__), type(e).__name__)
        time.sleep(10)
