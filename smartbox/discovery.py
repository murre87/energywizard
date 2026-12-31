"""Entitetsväljare med auto-discovery - hittar kandidat-entiteter i husets Home
Assistant per EnergyWizard-kategori (bil/värmepump/sol/spa/laddare), så en ny
installation inte behöver leta upp entity-id:n för hand i house_config.yaml.

Mönstret (Jinja2-mall mot HA:s /api/template, kategori-regexer, "hittat men
ingen drivrutin"-flaggning) är portat från /home/emil/opt/Familjetavla/src/
server/src/discovery.ts - ett annat av Emils projekt som redan bevisat
fungera för det här ändamålet. Skiljer sig medvetet där EnergyWizard skiljer
sig: en egen laddar-heuristik (Familjetavla är bilcentrerad, har ingen), och
resultatet används för att GENERERA en nedladdningsbar house_config.yaml,
inte för att skriva direkt till en levande config (se husets house_config.yaml
är read-only-monterad i produktion, kräver en omstart - se planen).
"""
from __future__ import annotations

import os
import re

import requests

import brand_control
import homeassistant
import spa_entities
from logger import get_db
from house_config import (
    CAR_DRIVER_REGISTRY, CHARGER_DRIVER_REGISTRY, HEAT_PUMP_DRIVER_REGISTRY,
    SOLAR_DRIVER_REGISTRY, SPA_DRIVER_REGISTRY,
)
# BATTERY_DRIVER_REGISTRY importeras medvetet INTE - ingen märkesspecifik batteri-
# drivrutin finns eller planeras (se drivers/battery.py), så upptäckta batterier
# föreslår alltid "generic" rakt av, aldrig en driver_known-koll mot registret.

# --- Kategori-regexer, portade från Familjetavlas discovery.ts ---
# The official HA integration reports "Škoda Auto"; accept both spellings without a tracker (#225).
CAR_MAKERS = re.compile(r"tesla|nissan|volvo|polestar|kia|hyundai|volkswagen|vw|[sš]koda|audi|bmw|mini|mercedes|renault|peugeot|citro|opel|toyota|lexus|ford|byd|porsche|cupra|seat|fiat|jaguar|zeekr|xpeng|nio|honda|mazda|subaru|smart", re.I)
PHONE_MAKERS = re.compile(r"^(samsung|apple|google|oneplus|xiaomi|huawei|oppo|motorola|sony|nokia|nothing|fairphone|realme|vivo|honor)\b", re.I)
# #393: bilmärke bara som helt ord i början av tillverkaren. Ur modellnamnet räknas inte "mini" och "smart"
# (gav "YUKA mini 600" = robotgräsklippare, "Smart Smoke Detector" och "Smart-UPS" som elbil).
# Slut på märket: inte följt av en gemen bokstav ("Kia_offline", "VolvoCars" räknas, "Kiaxx" inte).
CAR_MAKER_START = re.compile(r"^(" + CAR_MAKERS.pattern + r")(?-i:(?![a-zåäö]))", re.I)
CAR_MODEL_START = re.compile(r"^(" + CAR_MAKERS.pattern.replace("|mini", "").replace("|smart", "") + r")(?-i:(?![a-zåäö]))", re.I)
# Har batteri-% och ofta positionsspårare, men är aldrig elbil eller husbatteri (telemetri 2026-11-13, #393)
NOT_CAR_OR_HOME_BATTERY = re.compile(
    r"^_tz|\b(aqara|lumi|mammotion|yuka|luba|husqvarna|automower|worx|landroid|segway|navimow|ecovacs|roborock|dreame|irobot|"
    r"roomba|apc|eaton|cyberpower|lenovo|tb\d{3}|teclast|pritom|tractive|tuya|ikea|sonoff|shelly|philips|signify|netatmo|"
    r"verisure|ajax|ring|nest|garmin|fitbit|withings|airthings|ecowitt|frient|zbeacon|athom|smartthings|"
    r"pixel|iphone|ipad|galaxy|mobile_app|awow|computer|laptop|notebook|"
    r"chromebook|macbook|thinkpad|tablet|surfplatta)\b", re.I)
# Bil-specifikt (veckokoll punkt 5): SmartShunt/telefon/dator har
# batteriprocent men är aldrig elbil. Victron/SmartShunt får INTE ligga
# i NOT_CAR_OR_HOME_BATTERY ovan — en Victron-anläggning är ett riktigt
# husbatteri. Därför egen koll bara i bilslingan, mot hela enhetens
# entiteter (tillverkare/modell kan vara tomma, namnet bär signalen).
NOT_CAR_THING = re.compile(
    r"smart ?shunt|\bshunt\b|mobile[._ ]app|smartphone|\btelefon\b|"
    r"awow|\bcomputer\b|\bdator\b|laptop|notebook|chromebook|macbook|"
    r"thinkpad|surfplatta", re.I)
# Prognostjänster (inte fysiska mätare eller växelriktare) — får aldrig väljas som elmätare eller solgivare.
FORECAST_SERVICES = re.compile(r"forecast\.?solar|solcast|open.?meteo|met\.no|weather|väder|prognos", re.I)
# Givare som bara en bil har (räckvidd, mätarställning, laddkabel/laddlucka, laddgräns). En positionsspårare
# ensam räcker inte: telefoner och plattor med HA-appen, hundhalsband och gräsklippare har också en.
CAR_EVIDENCE = re.compile(r"range|räckvidd|odometer|mätarställning|plugged|plug\b|laddkabel|laddlucka|charge ?port|"
                          r"charge ?limit|charging ?(rate|power|current)|laddgräns|laddström|tire|däck|fuel|bränsle", re.I)
SOLAR = re.compile(r"solar|solcell\w*|solpanel\w*|sol(el|ar)?\b|pv\b|photovolt|inverter|växelriktare|produktion|production|yield", re.I)
INVERTER_MAKERS = re.compile(r"solaredge|huawei|fronius|sma\b|growatt|enphase|goodwe|solis|sungrow|deye|victron|ferroamp|solax|kostal|apsystems|fox ?ess|givenergy|zendure|solarflow|sofar|ecoflow|powerocean|anker|solix|e3/?dc|rct|fenecon|solplanet|kstar|pixii|sigenergy|solinteg|atmoce|tigo|hoymiles|opendtu", re.I)
HEATPUMP = re.compile(r"husdata|h60|h66|nibe|thermia|sigrin|calibra|ivt|ctc|bosch|daikin|altherma|onecta|mitsubishi|melcloud|ecodan|ecozenith|ecoair|ecoheat|panasonic|vaillant|viessmann|heat ?pump|värmepump|bergvärme|luft.?vatten|ecoforest|qvantum|nordic|stiebel|toshiba|hitachi|fujitsu|samsung.*ehs|therma ?v|lg.*heat|aira|sg.?ready|smart.?grid.?ready", re.I)
SPA = re.compile(r"balboa|gecko|spa\b|spabad|jacuzzi|sundance|smarttub|hot ?tub|bubbelpool|lay-?z|bestway|mspa|intex|softub|arctic spa|bwa", re.I)
CFOS_POWERBRAIN = re.compile(r"c[ _-]?fos|power[ _-]?brain", re.I)
CHARGER_MAKERS = re.compile(r"easee|zaptec|wallbox|charge ?amps|garo|ctek|go-?e|webasto|ensto|defa|nex ?blue|alfen|keba|mennekes|abb|terra|zappi|myenergi|tesla wall|openevse|etrel|hardy ?barth|schrack|evbox|hypervolt|ohme|wattpilot|enector|fusioncharge|thor|sigen|evlink|pod ?point|ambibox", re.I)
# #1029: bilmärket kan stå bara i entitets-id/namn (Zeekr-integrationen ger t.ex.
# sensor.zeekr_<vin>_battery_level med tom tillverkare/modell i HA:s register).
# Bara entydiga EV-märken som helt ord, aldrig "mini"/"smart"/"vw" (för lätta att träffa fel).
CAR_ENTITY_BRAND = re.compile(
    r"(?<![a-z])(zeekr|xpeng|nio|byd|tesla|polestar|kia|hyundai|nissan|volvo|[sš]koda|audi|bmw|"
    r"mercedes|renault|peugeot|toyota|lexus|ford|porsche|cupra|honda|mazda|subaru)(?![a-z])", re.I)
# #1029: Fox/FoxESS gör både växelriktare/batteri OCH A-series laddbox. "Fox" ensamt får
# aldrig klassa växelriktaren som laddbox: laddbox kräver A-modell eller laddboxord i
# enhet/entiteter, statusgivare och en styrbar switch/strömgräns, och ingen
# växelriktar-signatur (Work Mode, Bat SoC, PV/feed-in) på samma enhet.
# Foxcloud (macxq/foxess-ha) exponerar bara växelriktare/batteri; laddboxen når HA via
# OCPP 1.6J (lbbrhzn/ocpp, redan stödd ovan) eller Modbus TCP-integration.
FOX_MAKER = re.compile(r"fox ?ess|\bfox\b", re.I)
FOX_CHARGER_MODEL = re.compile(r"\ba ?(7300|011|022)|a[- ]series|ev ?charger|charging station|wallbox", re.I)
FOX_INVERTER_EVIDENCE = re.compile(
    r"work mode|bat ?soc|battery soc|pv\d? ?power|feed.?in|grid consumption|inverter|force (charge|discharge) power", re.I)
# lbbrhzn/ocpp (den vanliga HA-integrationen som kör en OCPP-server inuti Home
# Assistant) namnger entiteterna efter laddarens egen "charge point ID", inte efter
# ett märke - entitets-ID:t, inte enhetens tillverkartext, är den pålitliga signalen.
# Matchar alltså mot entity_id-suffix, inte mot CHARGER_MAKERS/_candidate().
OCPP_SWITCH_SUFFIX = re.compile(r"charge_control$", re.I)
OCPP_NUMBER_SUFFIX = re.compile(r"(maximum_current|session_current_limit)$", re.I)
# Sessionens gräns, inte laddboxens bestående tak (maximum_current) - se drivers/charger_generic.py.
OCPP_SESSION_LIMIT = re.compile(r"session_current_limit$", re.I)
OCPP_STATION_MAX = re.compile(r"maximum_current$", re.I)
# "tesla" ensamt är INTE med här (krockar med CAR_MAKERS - Powerwall kräver "powerwall"
# uttryckligen i texten för att skiljas från en Tesla-bil).
# Stationärt husbatteri, inte en bil: BYD gör både och, och BYD:s batteriintegrationer (bbr111/byd_hvs,
# redpomodoro/byd_battery_box) har tillverkaren "BYD" - förut hamnade BYD HVS bland bilarna (2026-11-03).
STATIONARY_BATTERY = re.compile(r"powerwall|energy site|battery[- ]?box|\bhv[sm]\b|\blv[sl]\b|\bbmu?\b|\bbms\b|cell ?(volt|temp)|soc diagnosis", re.I)
BATTERY_MAKERS = re.compile(r"givenergy|powerwall|huawei luna|luna2000|pytes|fox ?ess|alpha ?ess|sonnen|pylontech|lg (chem|ress|ess)|byd battery|byd hv|battery[- ]?box|solax battery|victron battery|felicity|zendure|solarflow|ecoflow|powerocean|anker|solix|e3/?dc|rct|fenecon|1komma5|heartbeat|sofar|sma|enphase|kostal", re.I)
# Nätimport/elmätare: ett hus kan ha Tibber Pulse, en smartmätare (HAN/P1-port) eller
# båda samtidigt - inte antingen-eller (Emils egen poäng, 2026-10-30). Förslaget blir en
# power_meter:-sektion (homeassistant.configure_power_meter): en Tibber Pulse med spänning +
# ström per fas om en sådan finns, annars första nätmätarens effektsensor (power_w).
# P1/HAN som hela ord: "A022KP1" (Fox-laddbox, #1029) är ingen P1-mätare.
# Färjestaden/Krimpen 2026-12-27: hus fastnade utan huvudmätare för att
# skanningen aldrig föreslog någon - GRID kände bara Pulse/P1/HAN/
# consumption, inte DSMR ("Electricity currently delivered", NL:s
# standard-P1), HomeWizard, "grid/net power" eller nederländska namn.
GRID = re.compile(r"tibber pulse|(?<![a-z0-9])p1\b|(?<![a-z0-9])han\b|power ?meter|elmätare|smart ?meter|nätimport|grid import|consumption|homewizard|dsmr|slimme meter|grid ?power|net ?power|currently delivered|huidig verbruik|actueel verbruik|stroomverbruik|electricity meter", re.I)

# Märke -> drivrutinsnyckel, bara för märken som FAKTISKT har en registrerad
# drivrutin idag. Ett hittat märke som inte finns här flaggas som "ingen
# drivrutin än" istället för att tyst väljas fel eller gömmas.
_HEATPUMP_BRAND_TO_DRIVER = {"husdata": "thermia_husdata", "thermia": "thermia_husdata"}

# Namngivna preset för märken som når HA som climate + givare, byggda mot
# integrationernas publika dokumentation (2026-12-17), INTE mot riktig hårdvara:
# - CTC: ingen officiell HA-integration; community-integrationerna (CTC Local
#   Easyconf / CTC Heat Pump BMS, Modbus TCP) exponerar climate för värmekretsen
#   plus givare för ute/framledning/retur/varmvatten/gradminuter.
# - Daikin: HA:s inbyggda Daikin AC (climate, inne-/utegivare, uppskattad effekt)
#   och Onecta/Altherma-vägen (climate för rum resp. leaving water, water_heater
#   för varmvatten). Leaving-water-climate är framledning, aldrig rumsbörvärde.
# - Mitsubishi Electric: HA:s MELCloud/MELCloud Home (climate per zon, givare för
#   rum/ute/systemets fram-/returledning/tank, water_heater för varmvatten).
#   Climate-börvärdet gäller bara i Room-läge, inte Flow/Curve.
# Preseten styr därför bara rumsbörvärdet via generic_climate, läser givarna som
# faktiskt finns på enheten och rör aldrig varmvatten eller av/på. Overifierad:
# skuggläge först (pump_shadow), aktiv styrning kräver ägarens bekräftelse.
_HEATPUMP_PRESETS = (
    {"preset": "ctc_ha", "brand": "CTC",
     "match": re.compile(r"\bctc\b|ecozenith|ecoair|ecoheat|ecopart|ecologic", re.I),
     "name_sv": "CTC via Home Assistant", "name_en": "CTC via Home Assistant",
     "note_sv": "CTC-preset via Home Assistant (t.ex. CTC Local Easyconf/BMS): styr bara "
                "rumsbörvärdet via climate-entiteten och läser givarna som finns; varmvatten styrs inte. "
                "Overifierad mot en riktig CTC-pump – skuggläge först, aktiv styrning kräver din bekräftelse.",
     "note_en": "CTC preset via Home Assistant (e.g. CTC Local Easyconf/BMS): controls only the room "
                "setpoint through the climate entity and reads the sensors that exist; hot water is not "
                "controlled. Unverified on a real CTC pump – shadow mode first, active control needs your confirmation."},
    {"preset": "daikin_ha", "brand": "Daikin",
     "match": re.compile(r"\bdaikin\b|altherma|\bonecta\b", re.I),
     "name_sv": "Daikin via Home Assistant", "name_en": "Daikin via Home Assistant",
     "note_sv": "Daikin-preset via Home Assistant (Daikin AC/Onecta/Altherma): styr bara rumsbörvärdet "
                "via climate-entiteten och läser givarna som finns; en leaving-water-climate (framledning) "
                "väljs aldrig som rum, och varmvatten styrs inte. Overifierad mot en riktig Daikin-pump – "
                "skuggläge först, aktiv styrning kräver din bekräftelse.",
     "note_en": "Daikin preset via Home Assistant (Daikin AC/Onecta/Altherma): controls only the room "
                "setpoint through the climate entity and reads the sensors that exist; a leaving-water "
                "climate (flow temperature) is never picked as the room, and hot water is not controlled. "
                "Unverified on a real Daikin pump – shadow mode first, active control needs your confirmation."},
    {"preset": "mitsubishi_ha", "brand": "Mitsubishi",
     "match": re.compile(r"\bmitsubishi\b(?! heavy)|melcloud|ecodan", re.I),
     "name_sv": "Mitsubishi via Home Assistant", "name_en": "Mitsubishi via Home Assistant",
     "note_sv": "Mitsubishi-preset via Home Assistant (MELCloud/MELCloud Home/Ecodan): styr bara "
                "rumsbörvärdet i zon 1 via climate-entiteten och läser givarna som finns; börvärdet gäller "
                "bara när zonen står i Room-läge (inte Flow/Curve), varmvatten styrs inte och MELClouds "
                "systemvida av/på rörs inte. Overifierad mot en riktig Mitsubishi-pump – skuggläge först, "
                "aktiv styrning kräver din bekräftelse.",
     "note_en": "Mitsubishi preset via Home Assistant (MELCloud/MELCloud Home/Ecodan): controls only the "
                "zone 1 room setpoint through the climate entity and reads the sensors that exist; the "
                "setpoint only applies while the zone is in Room mode (not Flow/Curve), hot water is not "
                "controlled and MELCloud's system-wide power is never touched. Unverified on a real "
                "Mitsubishi pump – shadow mode first, active control needs your confirmation."},
)
# Fler namngivna värmepumpsmärken (Emil 2026-12-20: alla märken styrbara
# i skuggläge). Samma ärliga form som CTC/Daikin/Mitsubishi ovan: bara
# rumsbörvärdet via climate-entiteten, givarna som finns läses, varmvatten
# och av/på rörs aldrig, overifierad = skuggläge först.
def _hp_preset(preset, brand, match):
    return {"preset": preset, "brand": brand, "match": re.compile(match, re.I),
            "name_sv": f"{brand} via Home Assistant", "name_en": f"{brand} via Home Assistant",
            "note_sv": f"{brand}-preset via Home Assistant: styr bara rumsbörvärdet via "
                       "climate-entiteten och läser givarna som finns; varmvatten styrs inte. "
                       f"Overifierad mot en riktig {brand}-pump – skuggläge först, aktiv "
                       "styrning kräver din bekräftelse.",
            "note_en": f"{brand} preset via Home Assistant: controls only the room setpoint "
                       "through the climate entity and reads the sensors that exist; hot water "
                       f"is not controlled. Unverified on a real {brand} pump – shadow mode "
                       "first, active control needs your confirmation."}


_HEATPUMP_PRESETS = _HEATPUMP_PRESETS + tuple(_hp_preset(*row) for row in (
    ("ivt_ha", "IVT", r"\bivt\b|rego"),
    ("bosch_ha", "Bosch", r"\bbosch\b|compress"),
    ("vaillant_ha", "Vaillant", r"vaillant|myvaillant|arotherm"),
    ("viessmann_ha", "Viessmann", r"viessmann|vicare|vitocal"),
    ("ecoforest_ha", "Ecoforest", r"ecoforest"),
    ("stiebel_ha", "Stiebel Eltron", r"stiebel|eltron"),
    ("toshiba_ha", "Toshiba", r"toshiba|estia"),
    ("hitachi_ha", "Hitachi", r"hitachi|hi-?kumo|yutaki"),
    ("fujitsu_ha", "Fujitsu", r"fujitsu"),
    ("samsung_ha", "Samsung", r"samsung.*(ehs|heat)|ehs.*samsung"),
    ("lg_ha", "LG", r"therma ?v|\blg\b.*(heat|therma)"),
    ("mitsubishi_heavy_ha", "Mitsubishi Heavy", r"mitsubishi heavy|mhi"),
    ("aira_ha", "Aira", r"\baira\b"),
))
_SOLAR_BRAND_TO_DRIVER = {"solaredge": "solaredge"}
_SOLAREDGE_LEGACY_LIMIT = "number.solaredge_modbus_active_power_limit"   # drivers/solar_solaredge.py:s hårdkodade entitet
_SPA_BRAND_TO_DRIVER = {"gecko": "gecko", "balboa": "balboa", "bwa": "balboa"}
_CHARGER_BRAND_TO_DRIVER = {"easee": "easee"}

_TEMPLATE = """{% set ns = namespace(out=[]) %}
{% for s in states %}
  {% set d = device_id(s.entity_id) %}
  {% set ns.out = ns.out + [{
      "e": s.entity_id,
      "n": s.name,
      "a": area_name(s.entity_id),
      "d": d,
      "dn": (device_attr(d, 'name_by_user') or device_attr(d, 'name')) if d else none,
      "m": device_attr(d, 'manufacturer') if d else none,
      "mo": device_attr(d, 'model') if d else none,
      "dc": s.attributes.device_class | default(none),
      "sc": s.attributes.state_class | default(none),
      "u": s.attributes.unit_of_measurement | default(none),
      "st": s.state,
      "options": s.attributes.options | default(none) if s.entity_id.startswith('select.') else none,
      "members": s.attributes.entity_id | default(none) if s.entity_id.startswith('light.') else none,
      "ci": s.attributes.id | default(none) if s.entity_id.startswith('sensor.') and (s.attributes.id | default(none)) is string else none,
      "ids": (device_attr(d, 'identifiers') | list) if d else none
  }] %}
{% endfor %}
{{ ns.out | tojson }}"""


def _easee_mapping(ents: list, status_e: dict) -> dict:
    """Easee-laddboxens entiteter ur dess enhet, oavsett språk och vad användaren döpt boxen till (2026-11-07: guiden
    kopplade bara status och skrev in utvecklarens boxnamn). id = laddboxens serienummer (attributet "id", t.ex.
    EH123456) som integrationens tjänster kräver. Avstängda entiteter finns inte i listan och kopplas inte."""
    def pick(domain, name_rx, dc=None, unit=None):
        rx = re.compile(name_rx, re.I)
        for e in ents:
            if not e["e"].startswith(domain + "."):
                continue
            if dc and e.get("dc") != dc:
                continue
            if unit and e.get("u") not in unit:
                continue
            if rx.search(e.get("n") or "") or rx.search(e["e"]):
                return e["e"]
        return None
    m = {
        "status": status_e["e"],
        "power_kw": pick("sensor", r"effekt|power", dc="power"),
        # Huvudströmmen (med fasströmmarna som attribut), inte krets- eller begränsningsströmmar
        "current_a": next((e["e"] for e in ents if e["e"].startswith("sensor.") and e.get("dc") == "current"
                           and re.search(r"(^|_)(strom|ström|current)$", e["e"], re.I)), None),
        "session_kwh": pick("sensor", r"session", unit=("kWh", "Wh")),
        "lifetime_kwh": pick("sensor", r"livstid|lifetime", unit=("kWh", "Wh")),
        "dynamic_limit": pick("sensor", r"dynamisk.?laddbox|dynamisk.?laddar|dynamic.?charger"),
        "output_limit": pick("sensor", r"total.?begr|output.?limit"),
        "max_limit": pick("sensor", r"max.?laddbox|max.?laddar|max.?charger"),
        "circuit_limit": pick("sensor", r"dynamisk.?krets|dynamic.?circuit"),      # #385
        "reason_no_current": pick("sensor", r"anledning|reason"),
        "online": pick("binary_sensor", r"online"),
    }
    out = {"easee_entities": {k: v for k, v in m.items() if v}}
    # Laddboxen på/av ("Laddboxen aktiverad" / "Charger enabled") - inte touchknappen, kabellåset eller smart laddning
    sw = pick("switch", r"(laddbox|laddare|charger)\w*.?(aktiverad|enabled)|is.?enabled$")
    if sw:
        out["enable_switch"] = sw
    cid = next((e.get("ci") for e in ents if e.get("ci") and re.fullmatch(r"[A-Z0-9]{6,12}", str(e.get("ci")))), None)
    if cid:
        out["charger_id"] = cid
    return out


def read_all_entities() -> list[dict]:
    """POST:ar Jinja2-mallen mot HA:s /api/template. Om svaret blir för stort
    (HA svarar 400) hämtas det i bitar istället, om 150 åt gången - samma
    fallback discovery.ts redan bevisat behövs för hus med många entiteter."""
    try:
        r = requests.post(f"{homeassistant._BASE}/template", headers=homeassistant._HEADERS,
                           json={"template": _TEMPLATE}, timeout=30, verify=homeassistant._VERIFY)
        if r.status_code == 200:
            import json
            return json.loads(r.text)
    except Exception as e:
        print(f"⚠️ discovery: fullständig /api/template-hämtning misslyckades ({e}), provar i bitar.")

    out = []
    batch = 150
    i = 0
    import json
    while True:
        chunk_template = _TEMPLATE.replace(
            "{% for s in states %}", f"{{% for s in (states | list)[{i}:{i + batch}] %}}"
        )
        try:
            r = requests.post(f"{homeassistant._BASE}/template", headers=homeassistant._HEADERS,
                               json={"template": chunk_template}, timeout=30, verify=homeassistant._VERIFY)
            # Ett helt 150-block kan också överskrida HA:s svarsstorlek (#1186).
            # Prova samma startindex med en mindre sida innan vi ger upp.
            if r.status_code == 400 and batch > 1:
                batch = max(1, batch // 2)
                continue
            if r.status_code == 400 and batch == 1:
                # En enda entitet fäller mallen (Pajala 62819ea7
                # 2026-12-29: entitet 65 gav 400 varje gång, skanningen
                # bröt och hittade 0 utrustning fast huset hade mer).
                # Hoppa över den entiteten och fortsätt med resten —
                # en giftig entitet får aldrig döda hela skanningen.
                print(f"⚠️ discovery: entitet {i} ger 400 i mallen, hoppar över den.")
                i += 1
                batch = 150
                continue
            r.raise_for_status()
            rows = json.loads(r.text)
        except Exception as e:
            print(f"⚠️ discovery: hämtning av entiteter {i}-{i + batch} misslyckades: {e}")
            break
        if not rows:
            break
        out.extend(rows)
        i += batch
    return out


def _has(text, pattern) -> bool:
    return bool(text and pattern.search(text))


def _candidate(e: dict) -> str:
    return f"{e.get('m') or ''} {e.get('mo') or ''} {e.get('n') or ''} {e.get('dn') or ''}"


# NIBE:s givarkoder i entiteternas namn - samma på alla språk (myUplink- och nibe_heatpump-integrationerna i HA).
# Koden får stå mellan understreck i entity-id:t (sensor.hot_water_top_bt7_30009, #945 S1256), så
# gränsen är "ingen bokstav/siffra före, ingen siffra efter": BT1 matchar aldrig BT10/BT11.
# #162: myUplink-entiteter saknar ibland BT-koden men har pumpens parameternummer i namnet ("F750 Cu Utomhustemperatur
# (40004)"). F-serien: 40004 ute, 40008 framledning, 40012 retur, 40013/40014 varmvatten, 40033 rum.
# S-serien (#945, S1256): BT7 topp 30009, BT6 laddning 30010, BT5 startgivare 32015.


def _bt(code):
    return rf"(?<![a-z0-9])BT{code}(?![0-9])"


_NIBE_BT = {"outdoor_temp": [_bt(1), r"[(_](40004|30002)\b"], "forward_temp": [_bt(2), r"[(_](40008|30006)\b"],
            "return_temp": [_bt(3), r"[(_](40012|30008)\b"],
            # #938/#945: BT7 (topp, tillgängligt varmvatten), BT6 (laddning, tappningskänslig) och
            # BT5 (startgivare - en temperaturgivare, inte startbörvärdet) var för sig.
            "water_temp_top": [_bt(7), r"[(_](40013|30009)\b"],
            "water_temp_mid": [_bt(6), r"[(_](40014|30010)\b"],
            "water_temp_start": [_bt(5), r"[(_]32015\b"],
            "indoor_temp": [_bt(50), r"[(_](40033|30027)\b", r"roomsensor.?1-1"]}
# S1255 via nibe_heatpump: medel-BT1 (30038) och tillopp på EP21–EP23 får inte
# vinna över aktuell BT1 (30002) och huvudkretsens BT2/BT3. Otillgänglig givare
# lämnas när en levande kandidat finns (#1396).
_NIBE_TEMP_PREFER = {
    "outdoor_temp": (r"current.?outdoor|aktuell.{0,20}(ute|outdoor)|[(_]30002\b", r"[(_]40004\b"),
    "forward_temp": (r"supply line \(bt2\)|framledning \(bt2\)|[(_]30006\b", r"[(_]40008\b"),
    "return_temp": (r"return line \(bt3\)|retur(ledning)? \(bt3\)|[(_]30008\b", r"[(_]40012\b"),
    "indoor_temp": (r"roomsensor.?1-1|[(_]30027\b", r"[(_]40033\b"),
}
_NIBE_TEMP_AVOID = {
    "outdoor_temp": r"average|medel|az30",
    "forward_temp": r"ep2[123]-bt2|external supply|bt25",
    "return_temp": r"ep(15|2[123])-bt3",
    "indoor_temp": r"roomsensor.?[2-8]",
}
# #938: varmvattnets start/stopp per komfortläge (NIBE F-serien, nibe_heatpump/myUplink i HA).
# Registernumret i entitetens namn/id är samma på alla språk. 47046 (stopp periodisk höjning,
# legionella) kopplas med flit aldrig - den rör EnergyWizard inte.
_NIBE_WATER = {"water_start_luxury": "47043", "water_start": "47044", "water_start_economy": "47045",
               "water_stop_luxury": "47047", "water_stop": "47048", "water_stop_economy": "47049"}


def _water_name(kind, mode):
    # Båda ordningarna: "Start temperature HW Normal" och "Hot water start temperature Normal" (#945).
    hw = r"(hw|hot.?water|varmvatten)"
    return (rf"({kind}.{{0,24}}{hw}|{hw}.{{0,24}}{kind}).{{0,20}}{mode}|{mode}.{{0,16}}{kind}")


_NIBE_WATER_NAME = {  # reserv när registernumret saknas i namnet (engelska/svenska registernamn)
    "water_start": _water_name("start", "normal"),
    "water_stop": _water_name("stop", "normal"),
    "water_start_economy": _water_name("start", "(economy|ekonomi)"),
    "water_stop_economy": _water_name("stop", "(economy|ekonomi)"),
    "water_start_luxury": _water_name("start", "(luxury|lyx)"),
    "water_stop_luxury": _water_name("stop", "(luxury|lyx)"),
}
# #971: komfortläget (47041) läses bara, så entiteten kan vara select, input_select eller en
# sensor som visar läget - alla HA:s select-entiteter (t.ex. belysningsscener) är däremot
# aldrig kandidater. Rimlig kandidat: namn/id säger komfort/varmvatten/47041, eller
# select-alternativen är komfortlägena (Economy/Normal/Luxury).
_COMFORT_MODE_RX = re.compile(
    r"[(_](47041|31039)\b|hot.?water.?comfort|current.?hot.?water.?mode|"
    r"varmvatten.{0,16}komfort|komfortl[äa]ge|comfort.?mode", re.I)
_COMFORT_OPTIONS = {"economy", "ekonomi", "eco", "normal", "luxury", "lyx"}


def _is_comfort_candidate(e) -> bool:
    if e["e"].split(".")[0] not in ("select", "input_select", "sensor"):
        return False
    if _COMFORT_MODE_RX.search(f"{e.get('n') or ''} {e['e']}"):
        return True
    opts = {str(o).strip().lower() for o in (e.get("options") or [])}
    return len(opts & _COMFORT_OPTIONS) >= 2


_DEGREE_MIN = re.compile(r"degree.?minutes|gradminuter|gradminutter|astemin|[(_](40940|43005)\b", re.I)


def _nibe_control_note(bt: dict) -> str:
    """Ärlig styrväg i söknotisen — aldrig "styr via kurvförskjutning"
    när varken börvärde eller förskjutning hittades (Karlskrona)."""
    if bt.get("room_target"):
        return ("NIBE-preset: styr via rumsbörvärde, skuggläge tills "
                "du bekräftar aktiv styrning.")
    if bt.get("curve_offset"):
        return ("NIBE-preset: styr via kurvförskjutning, skuggläge "
                "tills du bekräftar aktiv styrning.")
    return ("NIBE-preset: inget rumsbörvärde eller kurvförskjutning "
            "hittades, så pumpen kan bara läsas tills du väljer "
            "börvärdesentiteten under Inställningar → Utrustning.")


def _nibe_live_temp(x) -> bool:
    try:
        float(str(x.get("st")).replace(",", "."))
        return True
    except (TypeError, ValueError):
        return False


def _nibe_pick_temp(ents, key, pats):
    """Välj en temperaturgivare: levande värde före otillgänglig, aktuell BT1
    före medel, huvudkretsens BT2/BT3 före EP21–EP23 (#1396)."""
    hits = []
    prefer = _NIBE_TEMP_PREFER.get(key) or ()
    avoid = _NIBE_TEMP_AVOID.get(key)
    for x in ents:
        if not x["e"].startswith("sensor."):
            continue
        blob = f"{x.get('n') or ''} {x['e']}"
        if not any(re.search(pat, blob, re.I) for pat in pats):
            continue
        score = 0
        if _nibe_live_temp(x):
            score += 8
        for i, pref in enumerate(prefer):
            if re.search(pref, blob, re.I):
                score += 4 - i
        if avoid and re.search(avoid, blob, re.I):
            score -= 10
        hits.append((score, x["e"]))
    if not hits:
        return None
    hits.sort(key=lambda t: (-t[0], t[1]))
    return hits[0][1]


def _nibe_bt_entities(ents, *, require_temps=True) -> dict:
    """#158: värmepumpens entiteter ur NIBE:s givarkoder (BT1 ute, BT2 framledning, BT3 retur, BT7/BT6/BT5
    varmvatten, BT50 rum) och gradminuter. #938/#945: BT7/BT6/BT5 var för sig (topp/laddning/startgivare)
    plus varmvattnets start/stopp per komfortläge och komfortlägesväljaren. Bara sensor-entiteter för
    temperaturerna - BT5 är en givare, aldrig startbörvärdet (det är en number-entitet).
    Tom dict om färre än två temperaturgivare hittas, utom när anropet redan vet att
    enheten är NIBE (require_temps=False): då räcker climate, water_heater eller en givare
    (#1396: nibe_heatpump har climate och water_heater på som standard, givarna är av)."""
    out = {}
    for key, pats in _NIBE_BT.items():
        hit = _nibe_pick_temp(ents, key, pats)
        if hit:
            out[key] = hit
    if out.get("water_temp_top") or out.get("water_temp_mid") or out.get("water_temp_start"):
        # Huvudgivare: topp före laddning före startgivare (som förut, BT5 sist - #945).
        out["water_temp"] = out.get("water_temp_top") or out.get("water_temp_mid") or out["water_temp_start"]
    dm = next((x["e"] for x in ents if x["e"].split(".")[0] in ("sensor", "number")
               and _DEGREE_MIN.search(f"{x.get('n') or ''} {x['e']}")), None)
    if dm:
        out["degree_minutes"] = dm
    # #184: kompressorns frekvens eller status (myUplink: "Kompressorfrekvens, aktuell" / "Compressor frequency" /
    # "Compressor status"), så att flödet vet om pumpen går. Frekvens > 0 = går (heatpump_ha_entities.py).
    comp = next((x["e"] for x in ents if x["e"].split(".")[0] in ("sensor", "binary_sensor")
                 and re.search(r"kompressor|compressor", f"{x.get('n') or ''} {x['e']}", re.I)
                 and re.search(r"frekvens|frequency|hz|status|drift|running|state", f"{x.get('n') or ''} {x['e']} {x.get('u') or ''}", re.I)
                 and not re.search(r"start|tid|time|hours|timmar|count|antal|max|min\b|setpoint|börvärde", f"{x.get('n') or ''} {x['e']}", re.I)), None)
    if comp:
        out["compressor"] = comp
    # #200: värmekurvans förskjutning (NIBE 47011 / "Heating offset climate system 1" / "Värmeförskjutning") - styr
    # pumpen när det inte finns något rumsbörvärde
    off = next((x["e"] for x in ents if x["e"].startswith("number.")
                and re.search(r"47011|heat(ing)?.?offset|v[äa]rmef[öo]rskjutning|kurvf[öo]rskjutning|curve.?offset|offset.{0,20}(climate|klimat).?system.?1|f[öo]rskjutning.{0,12}v[äa]rmekurva",
                              f"{x.get('n') or ''} {x['e']}", re.I)), None)
    if off:
        out["curve_offset"] = off
    # #644: minst två temperaturgivare krävs fortfarande (varmvatten räknas en gång, #938).
    # Driftprioritering (14950) och momentan effekt (22130) delas bara upp när pumpen redan
    # känns igen. En energimätare i kWh är inte den momentana effekten.
    _temp_roles = {k for k in out if k in ("indoor_temp", "outdoor_temp", "forward_temp", "return_temp")}
    if out.get("water_temp"):
        _temp_roles.add("water_temp")
    # Karlskrona 8741750c: pumpen sparades utan room_target och utan
    # curve_offset och kunde bara läsa. Rumsbörvärdet kopplas nu när
    # det är entydigt: NIBE 47398 ("Room setpoint"), S-serien 40207
    # ("Room sensor set point"), number-entitet som namnger rumsbörvärde,
    # eller pumpens egen climate-entitet. Flera klimatsystem: S1 vinner
    # (#1396). Extern givaringång, varmvatten och beräknad framledning
    # skrivs aldrig. Tvetydigt = ingen koppling, då säger onboarding-kortet
    # exakt vad som saknas i stället för att gissa en skrivväg.
    def _blob2(x):
        return f"{x.get('n') or ''} {x['e'].replace('_', ' ')}"
    _room_excl = re.compile(
        r"external|extern|water|varmvatten|flow|framledning|supply|"
        r"calc|ber[äa]knad|curve|kurv|offset|f[öo]rskjutning", re.I)
    room = next((x["e"] for x in ents if x["e"].startswith("number.")
                 and re.search(r"[(_](47398|40207)\b", f"{x.get('n') or ''} {x['e']}")), None)
    if not room:
        room = next((x["e"] for x in ents if x["e"].startswith("number.")
                     and re.search(r"room.{0,24}(set[ .]?point|target)|"
                                   r"rum.{0,16}b[öo]rv[äa]rde|"
                                   r"b[öo]rv[äa]rde.{0,16}rum|desired room|"
                                   r"rumsb[öo]rv[äa]rde", _blob2(x), re.I)
                     and not _room_excl.search(_blob2(x))), None)
    if not room:
        climates = [x for x in ents if x["e"].startswith("climate.")
                    and not _room_excl.search(_blob2(x))]
        s1 = [x for x in climates
              if re.search(r"climate system s?1\b|klimatsystem.?s?1\b|"
                           r"climate.?system.?1\b", _blob2(x), re.I)]
        named = [x for x in climates
                 if re.search(r"heat|v[äa]rme|room|rum|climate system|"
                              r"klimatsystem", _blob2(x), re.I)]
        if len(s1) == 1:
            room = s1[0]["e"]
        elif len(named) == 1:
            room = named[0]["e"]
        elif len(climates) == 1:
            room = climates[0]["e"]
    if room:
        out["room_target"] = room
    heaters = [x["e"] for x in ents if x["e"].startswith("water_heater.")]
    if len(heaters) == 1:
        out["water_heater"] = heaters[0]
    if require_temps and len(_temp_roles) < 2:
        return {}
    if not require_temps and not out:
        return {}
    # #938: varmvattnets start/stopp (number) och komfortläge (select, 47041). Bara när pumpen
    # redan känns igen på givarkoderna - annars kan en främmande number-entitet kopplas fel.
    for key, reg in _NIBE_WATER.items():
        hit = next((x["e"] for x in ents if x["e"].startswith("number.")
                    and re.search(rf"[(_]{reg}\b", f"{x.get('n') or ''} {x['e']}", re.I)), None)
        if not hit:
            hit = next((x["e"] for x in ents if x["e"].startswith("number.")
                        and re.search(_NIBE_WATER_NAME[key], f"{x.get('n') or ''} {x['e']}", re.I)
                        # BT5/BT6/BT7 är temperaturgivare (#945), periodisk höjning rörs aldrig.
                        and not re.search(r"periodic|periodisk|47046|(?<![a-z0-9])bt[567](?![0-9])|[(_](30009|30010|32015)\b",
                                          f"{x.get('n') or ''} {x['e']}", re.I)), None)
        if not hit:
            # S-serien (S1255): Normal start/stopp 40060/40064, inte F-seriens 47044/47048.
            s_reg = {"water_start": "40060", "water_stop": "40064"}.get(key)
            if s_reg:
                hit = next((x["e"] for x in ents if x["e"].startswith("number.")
                            and re.search(rf"[(_]{s_reg}\b", f"{x.get('n') or ''} {x['e']}", re.I)), None)
        if hit:
            out[key] = hit
    # Varmvatten-spärr i bortaläge (Nibe S-serien AUX via Modbus, funktion 34
    # Block hot water): 42740 = funktion, 42741 = på/av i nibe_heatpump.
    # Bara entydiga number-entiteter med registernumret i namnet kopplas -
    # utan dem vilar varmvattnet med sänkta temperaturer, ärligt märkt.
    for key, reg in (("aux_function", "42740"), ("aux_control", "42741")):
        hits = [x["e"] for x in ents if x["e"].startswith("number.")
                and re.search(rf"[(_]{reg}\b", f"{x.get('n') or ''} {x['e']}", re.I)]
        if len(hits) == 1:
            out[key] = hits[0]
    comfort = next((x["e"] for x in sorted(ents, key=lambda x: not x["e"].startswith("select."))
                    if _is_comfort_candidate(x)), None)
    if comfort:
        out["water_comfort_mode"] = comfort
    def blob(x):
        return f"{x.get('n') or ''} {x['e']}"
    duty = next((x["e"] for x in ents if x["e"].startswith("sensor.")
                 and re.search(r"[(_]14950\b|driftprioritering|operating.?priorit", blob(x), re.I)), None)
    if duty:
        out["duty"] = duty
    power = next((x["e"] for x in ents if x["e"].startswith("sensor.")
                  and re.search(r"[(_]22130\b|momentan.{0,24}effekt|current used power", blob(x), re.I)
                  and not re.search(r"kwh|energi|energy|ackum|total|produc", blob(x), re.I)), None)
    if power and "power_w" not in out:
        out["power_w"] = power
    return out


# #1047/#1048: Thermia Genesis-plattformen (Sigrin/Calibra/Atlas) och Qvantum QE6
# via HA-entiteter. Enkel namnbaserad mappning (sv/en) - inga gissade register.
# Genesis-modellerna får ALDRIG Husdatas registermapp (thermia_husdata), och
# Qvantum får aldrig NIBE:s BT-mappning (BT2 är inne där, framledning på NIBE)
# eller generic_climate. Båda preseten är overifierade: skuggläge först.
_THERMIA_GENESIS = re.compile(r"sigrin|calibra|genesis|atlas", re.I)
_QVANTUM = re.compile(r"qvantum", re.I)


def _e_blob(x) -> str:
    return f"{x.get('n') or ''} {x['e'].replace('_', ' ')}"


def _pick_e(ents, domains, pattern, exclude=None):
    rx = re.compile(pattern, re.I)
    ex = re.compile(exclude, re.I) if exclude else None
    return next((x["e"] for x in ents if x["e"].split(".", 1)[0] in domains
                 and rx.search(_e_blob(x)) and not (ex and ex.search(_e_blob(x)))), None)


def _named_sensors(ents, indoor_exclude=r"setpoint|börvärde|target|external|extern"):
    """Gemensamma givare på namn (sv/en) för Sigrin/Qvantum. Bara sensor-entiteter."""
    out = {}
    picks = {
        "outdoor_temp": (r"outdoor|utetemp|utomhus|outside|ute ?temp", r"setpoint|börvärde|target"),
        "indoor_temp": (r"indoor|room ?temp|rumstemp|inne ?temp|room temperature", indoor_exclude),
        "forward_temp": (r"supply|framledning|flow ?temp|heating flow", r"return|retur|setpoint|börvärde"),
        "return_temp": (r"return|retur", r"setpoint|börvärde"),
        "water_temp": (r"tap ?water|hot ?water|varmvatten|tappvarmvatten",
                       r"start|stop|stopp|setpoint|börvärde|mode|läge|lage|periodic|legionella"),
    }
    for key, (pat, ex) in picks.items():
        hit = _pick_e(ents, ("sensor",), pat, ex)
        if hit:
            out[key] = hit
    comp = _pick_e(ents, ("sensor", "binary_sensor"),
                   r"(compressor|kompressor).*(status|frequency|frekvens|running|drift|hz)",
                   r"start|hours|timmar|count|antal")
    if comp:
        out["compressor"] = comp
    return out


def _tap_water_numbers(ents):
    """Varmvattnets start/stopp som number-entiteter (sv/en), legionella aldrig."""
    out = {}
    hw = r"(tap ?water|hot ?water|varmvatten|tappvarmvatten)"
    for key, kind in (("water_start", "start"), ("water_stop", r"stop|stopp")):
        hit = _pick_e(ents, ("number",), rf"({hw}.{{0,24}}({kind})|({kind}).{{0,24}}{hw})",
                      r"periodic|periodisk|legionella")
        if hit:
            out[key] = hit
    return out


def _tap_water_mode(ents):
    """Varmvattenlägets select (Smart/Extra/Off) - läses bara, byts aldrig."""
    hit = _pick_e(ents, ("select", "input_select"),
                   r"(tap ?water|hot ?water|varmvatten).{0,16}(mode|läge|lage|setting)")
    if hit:
        return hit
    return next((x["e"] for x in ents if x["e"].startswith(("select.", "input_select."))
                 and len({str(o).strip().lower() for o in (x.get("options") or [])}
                         & {"smart", "extra", "off"}) >= 2), None)


def _sigrin_entities(ents) -> dict:
    """#1047: Thermia Sigrin/Calibra/Atlas (Genesis) ur HA-entiteterna: komfortratt
    (number) eller climate som rumsbörvärde, varmvattnets start/stopp, givare."""
    out = _named_sensors(ents)
    room = (_pick_e(ents, ("number",), r"comfort ?wheel|komfortratt|comfort.{0,12}wheel")
            or _pick_e(ents, ("climate",), r"comfort|room|heating|värme|heat|rum")
            or _pick_e(ents, ("climate",), r".")
            or _pick_e(ents, ("number",),
                       r"room.{0,16}(setpoint|target)|rum.{0,16}börvärde|börvärde.{0,16}rum|desired room",
                       r"external|extern"))
    if room:
        out["room_target"] = room
    out.update(_tap_water_numbers(ents))
    wh = _pick_e(ents, ("water_heater",), r".")
    if wh:
        out["water_heater"] = wh
    mode = _tap_water_mode(ents)
    if mode:
        out["water_comfort_mode"] = mode
    return out


def _qvantum_entities(ents) -> dict:
    """#1048: Qvantum QE6 ur HA-entiteterna. BT2 är INNETEMPERATUR här (framledning
    på NIBE - därför aldrig _nibe_bt_entities), och room_temp_external är en extern
    givaringång som aldrig kopplas som börvärde (eller givare)."""
    out = _named_sensors(ents)
    if "indoor_temp" not in out:
        bt2 = _pick_e(ents, ("sensor",), r"(?<![a-z0-9])bt ?2(?![0-9])", r"external|extern|setpoint|börvärde")
        if bt2:
            out["indoor_temp"] = bt2
    _fwd = next((x for x in ents if x["e"] == out.get("forward_temp")), None)
    if _fwd and re.search(r"(?<![a-z0-9])bt ?2(?![0-9])", _e_blob(_fwd), re.I):
        del out["forward_temp"]           # BT2 är aldrig framledning på Qvantum
    room = (_pick_e(ents, ("climate",), r"heating|room|värme|heat|comfort|rum", r"external|extern")
            or _pick_e(ents, ("climate",), r".", r"external|extern")
            or _pick_e(ents, ("number",),
                       r"room.{0,16}(setpoint|target)|rum.{0,16}börvärde|börvärde.{0,16}rum|desired room",
                       r"external|extern"))
    if room and "external" not in room and "extern" not in room:
        out["room_target"] = room
    out.update(_tap_water_numbers(ents))
    wh = _pick_e(ents, ("water_heater",), r".")
    if wh:
        out["water_heater"] = wh
    mode = _tap_water_mode(ents)
    if mode:
        out["water_comfort_mode"] = mode
    # SmartControl/adaptiv kurva (#1048): läses bara. Står den på styr pumpen
    # själv efter eget schema - EnergyWizard varnar, byter aldrig läget.
    smart = _pick_e(ents, ("switch", "select", "input_boolean", "binary_sensor"),
                    r"smart ?control|adaptive (curve|heating)|adaptiv kurva")
    if smart:
        out["smart_control"] = smart
    return out


def _heatpump_preset_for(head) -> dict | None:
    """Namngiven preset (CTC/Daikin/Mitsubishi) ur enhetens tillverkare/modell/namn, annars None."""
    blob = _candidate(head)
    # Mitsubishi Heavy har egen preset (annat bolag/integration än MELCloud).
    return next((p for p in _HEATPUMP_PRESETS if p["match"].search(blob)), None)


def _preset_blob(x) -> str:
    return f"{x.get('n') or ''} {x['e'].split('.', 1)[-1].replace('_', ' ')}".lower()


# Börvärden, beräknade värden och gränser är aldrig mätgivare.
_NOT_MEASURED = re.compile(r"target|setpoint|börvärde|desired|calculated|beräknad|limit|gräns|\bmax\b|\bmin\b", re.I)


def _heatpump_preset_entities(ents) -> dict:
    """Entiteterna generic_climate faktiskt läser/styr, ur SAMMA enhets entiteter
    och deras namn på svenska/engelska (integrationernas dokumenterade givare).
    Inget gissas: saknas en givare utelämnas nyckeln. En climate för framledning
    (leaving water/flow) eller varmvatten väljs aldrig som rumsbörvärde."""
    out, used = {}, set()

    def pick(cands, score):
        ranked = sorted(((score(x), i, x) for i, x in enumerate(cands) if x["e"] not in used),
                        key=lambda t: (-t[0], t[1]))
        if not ranked or ranked[0][0] < 0:
            return None
        used.add(ranked[0][2]["e"])
        return ranked[0][2]["e"]

    def climate_score(x):
        b = _preset_blob(x)
        if re.search(r"leaving water|flow temp|framledning|hot water|varmvatten|\bdhw\b|tank", b):
            return -1                      # framledning/varmvatten, inte rum
        s = 0
        if re.search(r"\broom\b|\brum\b|rumstemperatur", b):
            s += 3
        if re.search(r"zone ?1|zon ?1", b):
            s += 3
        if re.search(r"zone ?2|zon ?2", b):
            s -= 2
        return s

    climate = pick([x for x in ents if x["e"].startswith("climate.")], climate_score)
    if climate:
        out["climate"] = climate

    temps = [x for x in ents if x["e"].startswith("sensor.") and _is_temperature(x)
             and not _NOT_MEASURED.search(_preset_blob(x))]

    def temp_role(pattern, prefer=None, avoid=None):
        def score(x):
            b = _preset_blob(x)
            if not re.search(pattern, b) or (avoid and re.search(avoid, b)):
                return -1
            s = 0
            if prefer and re.search(prefer, b):
                s += 2
            if re.search(r"zone ?2|zon ?2", b):
                s -= 1
            return s
        return pick(temps, score)

    # Ordningen hindrar överlapp: varmvatten/ute före framledning/retur/rum.
    roles = (
        ("water_temp", r"tank water|hot water|varmvatten|\bdhw\b|tank temp",
         r"upper|övre|top|topp", r"return|retur|flow|framledning"),
        ("outdoor_temp", r"outside|outdoor|utomhus|utetemperatur|ute ?temp", None, None),
        ("forward_temp", r"system flow|flow temp|supply|framledning|leaving water",
         r"system|leaving|framledning", r"return|retur|boiler|panna|mixing|condensing|hot water|varmvatten|\bdhw\b|tank"),
        ("return_temp", r"return|retur", r"system", r"boiler|panna|mixing|condensing"),
        ("indoor_temp", r"room temp|rumstemp|inside temp|indoor temp|inomhustemp",
         r"zone ?1|zon ?1", None),
    )
    for key, pattern, prefer, avoid in roles:
        hit = temp_role(pattern, prefer, avoid)
        if hit:
            out[key] = hit

    dm = pick([x for x in ents if x["e"].startswith("sensor.")
               and re.search(r"degree ?minutes|gradminuter", _preset_blob(x))], lambda x: 0)
    if dm:
        out["degree_minutes"] = dm

    def power_score(x):
        b = _preset_blob(x)
        # Elpatron/tillsats är inte kompressorns effekt; energi (kWh) är inte effekt.
        if x.get("u") not in ("W", "kW") or not re.search(r"power|effekt", b) \
                or re.search(r"immersion|booster|elpatron|tillsats|heater|energy|energi|max|limit|rated|demand", b):
            return -1
        return 1 if "estimated" in b or "uppskattad" in b else 0

    power = pick([x for x in ents if x["e"].startswith("sensor.")], power_score)
    if power:
        out["power_w"] = power
    return out


def _is_temperature(x) -> bool:
    return x.get("dc") == "temperature" or x.get("u") in ("°C", "°F")


def _check_configured_heat_pump() -> dict | None:
    """Pumpen kan redan prata Modbus DIREKT med smartbox (husets PUMP_IP) utan att gå via
    HA alls - main.py anropar redan pump.read_sensors() varje cykel och loggar resultatet
    till sensor_log. Läser BARA den loggen (ingen ny Modbus-anslutning härifrån - en andra,
    parallell anslutning till samma pump skulle riskera att störa den körande styrningen).
    Returnerar None om ingen färsk rad finns, annars ett fynd i samma form som HA-sökningen.

    #162 (2026-11-06): förut räckte en färsk innetemperatur i sensor_log - men den kommer lika gärna från rumsgivare i
    HA, så en NIBE-ägare fick "Husdata redan ansluten". Nu krävs att installationen faktiskt kör Husdata-drivrutinen
    och att pumpen själv loggat framledning de senaste 10 minuterna."""
    try:
        import os
        import house_config
        hp = (house_config.load_house_config(os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")).get("heat_pump") or {})
    except Exception:
        hp = {}
    if not hp.get("enabled") or hp.get("driver") != "thermia_husdata":
        return None
    try:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT 1 FROM sensor_log
                WHERE forward_temp IS NOT NULL AND timestamp > NOW() - INTERVAL '10 minutes'
                ORDER BY timestamp DESC LIMIT 1
            """)
            if cur.fetchone() is None:
                return None
    except Exception as e:
        print(f"⚠️ discovery: kunde inte kolla sensor_log för redan konfigurerad värmepump: {e}")
        return None
    return {
        "device_name": "Husdata (redan ansluten)", "maker": "Husdata",
        "driver": "thermia_husdata", "driver_known": True,
        "source": "modbus_configured_on_server",
        "note": "Redan ansluten via Modbus direkt på den här servern (PUMP_IP) - går inte via Home Assistant.",
    }


def _find(ents, domain, rx):
    return next((x for x in ents if x["e"].startswith(domain + ".") and _has(x.get("n") or x["e"], rx)), None)


# Use measurement names, not the device's shared "inverter" label: hybrid
# inverters expose grid, battery and load sensors on the very same device.
_NOT_PV = re.compile(r"\b(grid|import|export|feed|battery|batteri|storage|charge|charging|discharge|discharging|load|consumption|reactive|apparent)\b", re.I)
_PV_INPUT = re.compile(r"\b(pv|solar|solcell\w*|solpanel\w*|sol|solel|photovolt\w*|mppt|dc|string)\b", re.I)
_PV_TOTAL = re.compile(r"\b(total|combined|sum)\b", re.I)


def _measurement_name(entity):
    return re.sub(r"[_\W]+", " ", entity["e"].split(".", 1)[-1] + " " + (entity.get("n") or ""))


def _solar_rank(entity):
    name = _measurement_name(entity)
    # Prefer explicit PV inputs, then retain the existing known-maker fallback.
    # Stable ordering prevents HA's entity order from changing the suggestion.
    return (bool(_PV_INPUT.search(name)), bool(_has(_candidate(entity), INVERTER_MAKERS)),
            bool(_PV_TOTAL.search(name)), entity["e"])


# Nummer före "power": mppt_module_0_dc_power. "pv_power_1" (siffran sist) är ingen modul.
_PV_MODULE = re.compile(r"(mppt.?module.?|mppt.?|pv.?|string.?)(\d+).*(dc.?)?power", re.I)
_TODAY_ENERGY = re.compile(r"today|idag|dag", re.I)


def _pv_module(entity):
    return _PV_MODULE.search(entity["e"])


def _explicit_pv(entity) -> bool:
    name = _measurement_name(entity)
    return bool(_PV_INPUT.search(name) or _PV_TOTAL.search(name))


def _entity_suffix_key(x) -> str:
    """Växelriktarnyckel ur namnet (#1050): "inv 1"/"inv 2", "master"/"slave"
    eller HA:s _2 i entity-id. Tom = ingen markör."""
    name = (x.get("n") or "").lower()
    m = re.search(r"\binv ([1-3])\b", name) or re.search(r"_inv_([1-3])\b", x["e"])
    if m:
        return "inv" + m.group(1)
    m = re.search(r"\b(master|slave)\b", name) or re.search(r"_(master|slave)\b", x["e"])
    if m:
        return m.group(1)
    dup = re.search(r"_([2-9])$", x["e"])
    return "_" + dup.group(1) if dup else ""


def _pv_power_selection(candidates: list[dict]) -> list[dict]:
    """En avläsning per växelriktare. Strängar och MPPT-moduler tas bara med när växelriktaren
    saknar en egen solgivare, så en total och dess strängar inte räknas två gånger."""
    groups: dict = {}
    for entity in candidates:
        if entity.get("d"):
            key = ("d", entity["d"])
        else:
            # mkaiser-kopior saknar HA-enhet: suffixet skiljer växelriktarna åt,
            # annars räknas bara den ena solgivaren (#1050).
            key = ("dn", entity.get("dn") or "", _entity_suffix_key(entity))
        groups.setdefault(key, []).append(entity)
    chosen = []
    for ents in groups.values():
        whole = [e for e in ents if _explicit_pv(e) and not _pv_module(e)]
        mods = [e for e in ents if _pv_module(e)]
        if whole:
            chosen.append(max(whole, key=_solar_rank))
        elif len(mods) > 1:
            best = max(mods, key=_solar_rank)
            prefix = _pv_module(best).group(1).lower()
            chosen.extend(e for e in mods if _pv_module(e).group(1).lower() == prefix)
        else:
            chosen.append(max(ents, key=_solar_rank))
    by_id = {}
    for entity in chosen:
        by_id.setdefault(entity["e"], entity)
    return [by_id[key] for key in sorted(by_id)]


def _today_energy(entities: list[dict], device) -> dict | None:
    """Dagens solenergi på en växelriktare. Nät, batteri och last räknas inte."""
    if not device:
        return None
    cands = [e for e in entities if e["e"].startswith("sensor.") and e.get("u") in ("kWh", "Wh")
             and e.get("d") == device and not _NOT_PV.search(_measurement_name(e))
             and _has(e.get("n"), _TODAY_ENERGY)]
    return max(cands, key=_solar_rank) if cands else None


_CHG_W = re.compile(r"(storage|battery|batteri|batt|bat)\w*[ _](charging|charge|laddning|laddar)[ _]power$|(storage|battery)_charging_power$", re.I)
_DIS_W = re.compile(r"(storage|battery|batteri|batt|bat)\w*[ _](discharging|discharge|urladdning|laddar[ _]ur)[ _]power$|(storage|battery)_discharging_power$", re.I)
_NOT_W = re.compile(r"max|limit|rate|setpoint|target|total|energy|kwh", re.I)


def _split_battery_power(ents) -> dict:
    """#139: batterier som har EN givare för laddeffekt och EN för urladdningseffekt (båda positiva, t.ex. Fronius GEN24
    "Storage charging power"/"Storage discharging power") - då används de i stället för en ensam effektgivare, som
    annars kan bli fel givare. {} om inte båda finns."""
    def pick(rx):
        return next((x["e"] for x in ents if x["e"].startswith("sensor.") and x.get("u") in ("W", "kW")
                     and rx.search(x["e"]) and not _NOT_W.search(x["e"])), None)
    chg, dis = pick(_CHG_W), pick(_DIS_W)
    return {"power_charge": chg, "power_discharge": dis} if chg and dis else {}


_SOC_NAME = re.compile(r"battery|batteri|state of charge|soc\b|laddniv", re.I)
_AUX_BATTERY = re.compile(r"12 ?v\b|auxiliary|\baux\b|car battery|starter|startbatteri|hjälpbatteri", re.I)
_TRACTION_BATTERY = re.compile(r"ev battery|traction|high.?voltage|\bhv\b|state of charge|battery level|battery_level|laddniv|\bsoc\b", re.I)


def _soc_state_live(x) -> bool:
    """#983: en laddnivåsensor som står på 0/unknown/unavailable ger ingen
    laddnivå (t.ex. PHEV med AC-laddning på odlan) och ska inte föreslås."""
    raw = str(x.get("st") or "").strip().replace(",", ".")
    try:
        return float(raw) > 0
    except ValueError:
        return False


def _car_soc_candidates(ents, live_only: bool = False) -> list:
    """Alla %-sensorer som kan vara bilens laddnivå, traktionsbatteriet först och 12 V-batteriet sist (#596).
    live_only: bara sensorer som faktiskt visar en laddnivå just nu (#983).
    Målladdning/target är börvärdet, aldrig laddnivån (planner-lärdom 1,
    Antons Kia PHEV: SOC-entiteten var målladdningen 100 % och planeraren
    trodde bilen alltid var full) — den föreslås eller väljs aldrig."""
    import planner_sanity
    cand = [x for x in ents if x["e"].startswith("sensor.") and x.get("u") == "%"
            and (x.get("dc") == "battery" or _has(x.get("n"), _SOC_NAME))
            and not planner_sanity.is_target_soc(x["e"], x.get("n"))
            and (not live_only or _soc_state_live(x))]

    def rank(x):
        name = f"{x.get('n') or ''} {x['e']}"
        return (1 if _has(name, _AUX_BATTERY) else 0, 0 if _has(name, _TRACTION_BATTERY) else 1)

    cand.sort(key=rank)                # stabil: oförändrat val när allt är lika
    return cand


def _soc_option(x) -> dict:
    raw = str(x.get("st") or "").strip().replace(",", ".")
    name = x.get("n") if isinstance(x.get("n"), str) and x.get("n") else x["e"]
    return {"entity": x["e"], "name": name[:80], "state": raw if re.fullmatch(r"-?\d+(?:\.\d+)?", raw) else None}


def soc_options(entities: list[dict], current: str | None) -> list[dict]:
    """Laddnivåsensorer på samma enhet som den valda. Nuvarande värde finns alltid med, även om det är 12 V-batteriet."""
    current = current if isinstance(current, str) else None
    device = next((e.get("d") for e in entities if e.get("e") == current and e.get("d")), None)
    pool = [e for e in entities if device and e.get("d") == device]
    options, seen = [], set()
    for row in _car_soc_candidates(pool):
        if row["e"] in seen:
            continue
        seen.add(row["e"])
        options.append(_soc_option(row))
    if current and current not in seen and re.fullmatch(r"sensor\.[a-z0-9_]{1,128}", current):
        options.insert(0, {"entity": current, "name": current, "state": None})
    return options


def _car_soc_sensor(ents):
    """Bilens laddnivå (%) ur enhetens entiteter. Många bilintegrationer har två batterier: traktionsbatteriet och 12 V-batteriet
    (Kia/Hyundai: "Car battery level" är 12 V, "EV battery level" är laddnivån; #596). 12 V-batteriet väljs bara om inget annat finns,
    och namn som tydligt är traktionsbatteriet går före allmänna "battery"."""
    cand = _car_soc_candidates(ents)
    return cand[0] if cand else None


# #1186: en bil som inaktiverats i Home Assistant (enhet, entitet eller hela
# integrationen, t.ex. Tesla + Tessie dubbelt) syns inte alls i states, så
# skanningen sa bara "Bilar hittade (0)" utan ledtråd. Entitetsregistret ser
# även inaktiverade entiteter (disabled_by), så där går det att peka ut exakt
# vilken laddnivåentitet användaren ska aktivera igen. Bara läsning.
_DISABLED_CAR_SOC = re.compile(r"battery|batteri|soc\b|laddniv|state.?of.?charge|charge.?level", re.I)
_NOT_DISABLED_CAR = re.compile(r"powerwall|energy.?site|wall.?connector|charger|laddbox|12 ?v|auxiliary", re.I)


def disabled_car_hints(entries) -> list:
    """Inaktiverade laddnivåentiteter som ser ut att höra till en bil, ur
    HA:s entitetsregister. Konservativt: sensordomän, bilplattform/märke
    (Tesla/Tessie m.fl.) och laddnivå i id/namn; Powerwall/laddbox/12 V aldrig."""
    hints, seen = [], set()
    for e in entries or []:
        if not isinstance(e, dict) or not e.get("disabled_by"):
            continue
        eid = str(e.get("entity_id") or "")
        if not eid.startswith("sensor.") or eid in seen:
            continue
        blob = " ".join(str(e.get(k) or "") for k in
                        ("platform", "entity_id", "name", "original_name"))
        if _NOT_DISABLED_CAR.search(blob) or not _DISABLED_CAR_SOC.search(blob):
            continue
        if not (re.search(r"tessie", blob, re.I) or CAR_MAKERS.search(blob)):
            continue
        seen.add(eid)
        hints.append({"entity": eid,
                      "name": str(e.get("name") or e.get("original_name") or eid)[:80],
                      "platform": str(e.get("platform") or "")[:40],
                      "disabled_by": str(e.get("disabled_by"))[:20]})
        if len(hints) >= 10:
            break
    return hints


def disabled_car_hints_live() -> list:
    """Registret live via websocket (samma läsning som entity_follow).
    Fel/ingen koppling ger tom lista - skanningen ska aldrig falla på det här."""
    try:
        import entity_follow
        return disabled_car_hints(entity_follow._fetch_registry())
    except Exception:
        return []


def _battery_control_preset(ents, all_ents=None):
    """Känner igen batteristyrning från wills106/homeassistant-solax-modbus och föreslår hela
    lägesmappningen (drivers/battery_generic.py). Lägesnamnen är integrationens egna (plugin_solax.py /
    plugin_growatt.py), inte gissade."""
    # Solinteg via wills106, pinned plugin_solinteg.py 0c715ee6 (2026-11-13):
    # signed battery target in kW; negative charges. Require actual advertised
    # modes and the exact power entities on this device, never infer by brand alone.
    if any(_has(x.get("m"), re.compile(r"^solinteg$", re.I)) for x in ents):
        mode = _find(ents, "select", re.compile(r"working.mode$", re.I))
        target = _find(ents, "number", re.compile(r"(?:battery.|ems.battctrl.)charge.discharge.power.target$", re.I))
        power = _find(ents, "sensor", re.compile(r"battery.power$", re.I))
        if power and power.get("u") in ("W", "kW"):
            result = {"name": "solinteg_modbus", "entities": {"power": power["e"]}, "modes": {},
                      "power_invert": True}
            if mode and {"General", "EMS BattCtrl"} <= set(mode.get("options") or []) and target and target.get("u") in ("W", "kW"):
                result["entities"]["mode_select"] = mode["e"]
                select = lambda option: {"service": "select.select_option", "data": {"entity_id": mode["e"], "option": option}}
                dispatch = lambda sign: [{"number": target["e"], "sign": sign, "power_units": True}, select("EMS BattCtrl")]
                result["modes"] = {"auto": [select("General")], "charge": dispatch(-1), "discharge": dispatch(1),
                                   "hold": [{"number": target["e"], "value": 0}, select("EMS BattCtrl")]}
            result["ftw_fallback"] = not bool(result["modes"])
            return result
    # Felicity Solar via partach/ha_felicity: BARA avläsning. Integrationen har en egen prisstyrning (EMS) som
    # skriver växelriktarens Economic-regler, och dess "Operating Mode"-val skriver Economic (2) även när man väljer
    # Backup (1) på T-REX 5/10K (type_specific.py _handle_operating_mode, läst 2026-11-03). Att styra därifrån vore
    # att slåss med EMS:en och få fel läge, så EnergyWizard visar SOC/effekt och låter ha_felicity styra.
    if any(_has(x.get("m"), re.compile(r"felicity", re.I)) for x in ents):
        return {"name": "felicity_monitor", "entities": {}, "modes": {},
                "note": "Styrs av ha_felicity:s egen EMS. EnergyWizard läser bara. Kontrollera effektens tecken "
                        "(+ ska vara laddning, annars power_invert: true)."}
    # Solis hybrid (S6-EH1P/EH3P m.fl.) via Pho3niX90/solis_modbus: "RC Force Charge/Discharge" (register 43135)
    # med alternativen None / Solis RC Force Battery Charge / Solis RC Force Battery Discharge, och effekten i W
    # (43136/43129). Läst i integrationens källa 2026-11-03 (sensor_data/select_sensors.py, hybrid_sensors.py).
    # Fjärrstyrningen släpper efter RC Timeout (43282, standard 5 min) - därför keepalive_s. "Storage Mode"
    # (växelriktarens eget läge, sparas i flash) rörs aldrig: auto = None = det läge användaren valt.
    # Ingen ren "håll"-motsvarighet finns, så den utelämnas hellre än gissas.
    rc = _find(ents, "select", re.compile(r"rc force charge/discharge$", re.I))
    if rc:
        r = rc["e"]
        out = {"name": "solis_modbus", "entities": {}, "keepalive_s": 180,
               "note": "Solis via solis_modbus: styrningen är inte verifierad mot en riktig anläggning. "
                       "Börja i skuggläge och rapportera fel i ett ärende. Storage Mode rörs aldrig.",
               "modes": {"auto": {r: "None"}, "charge": {r: "Solis RC Force Battery Charge"},
                         "discharge": {r: "Solis RC Force Battery Discharge"}}}
        cp = _find(ents, "number", re.compile(r"rc force battery charge power$", re.I))
        dp = _find(ents, "number", re.compile(r"rc force battery discharge power$", re.I))
        if cp:
            out["entities"]["charge_power"] = cp["e"]
        if dp:
            out["entities"]["discharge_power"] = dp["e"]
        return out
    # Fronius Gen24 (Primo/Symo) via redpomodoro/fronius_modbus, t.ex. med BYD HVS: "Storage Control Mode"
    # (Auto, Charge from Grid, Discharge to Grid, Block Discharging ...) och effekten i W (Grid charge/discharge
    # power). Läst i integrationens källa 2026-11-03 (const.py STORAGE_EXT_CONTROL_MODE). Läget ligger kvar tills
    # något annat väljs - EnergyWizard sätter Auto vid start och avstängning, som för alla batterier.
    scm = _find(ents, "select", re.compile(r"storage control mode$", re.I))
    if scm and not _find(ents, "select", re.compile(r"storage command mode$", re.I)):     # SolarEdge har båda (nedan)
        s = scm["e"]
        out = {"name": "fronius_modbus", "entities": {"mode_select": s},
               "modes": {"auto": "Auto", "hold": "Block Discharging", "charge": "Charge from Grid",
                         "discharge": "Discharge to Grid"}}
        gc = _find(ents, "number", re.compile(r"grid charge power$", re.I))
        gd = _find(ents, "number", re.compile(r"grid discharge power$", re.I))
        if gc:
            out["entities"]["charge_power"] = gc["e"]
        if gd:
            out["entities"]["discharge_power"] = gd["e"]
        out["entities"].update(_split_battery_power(all_ents or ents))       # #139: laddning/urladdning var för sig
        return out
    # HomeWizard Plug-In Battery (HA:s inbyggda homewizard-integration): "Battery group charging strategy" ligger på
    # P1-/kWh-mätaren, inte på batteriet - därför letas den bland alla entiteter (all_ents). Alternativen är HA:s
    # interna nycklar ur homeassistant/components/homewizard (select.py + strings.json), inte visningsnamnen:
    # zero = Net zero, zero_charge_only, zero_discharge_only, to_full = One-time full charge, standby.
    # "Ladda ur" utelämnas: närmast vore zero_discharge_only, men den säljer aldrig till nätet - auto täcker huset ändå.
    if any(_has(x.get("m"), re.compile(r"homewizard", re.I)) for x in ents):
        hw = _find(all_ents or ents, "select", re.compile(r"battery group (charging strategy|mode)$", re.I))
        if hw:
            return {"name": "homewizard", "entities": {"mode_select": hw["e"]},
                    "modes": {"auto": "zero", "hold": "zero_charge_only", "idle": "standby", "charge": "to_full"}}
    # Solax Gen4-6: "Charger Use Mode" + "Manual Mode Select"
    use = _find(ents, "select", re.compile(r"charger use mode$", re.I))
    manual = _find(ents, "select", re.compile(r"manual mode select$", re.I))
    if use and manual:
        u, m = use["e"], manual["e"]
        return {"name": "solax_modbus_solax", "entities": {},
                "note": "SolaX via solax_modbus: styrningen är inte verifierad mot en riktig anläggning. "
                        "Börja i skuggläge och rapportera fel i ett ärende.",
                "modes": {
            "auto": {u: "Self Use Mode"}, "hold": {u: "Back Up Mode"},
            "idle": {u: "Manual Mode", m: "Stop Charge and Discharge"},
            "charge": {u: "Manual Mode", m: "Force Charge"}, "discharge": {u: "Manual Mode", m: "Force Discharge"}}}
    # Solax Gen2 (t.ex. SK-SU5000E): samma "Charger Use Mode" men utan "Manual Mode Select" och med andra val:
    # Self Use Mode / Force Time Use / Back Up Mode. Gen2 känns igen på sina urladdningsfönster (discharge_start_1,
    # finns bara på Gen2). Uppgifterna kommer från MJP-76 (issue #86), verifierade mot två riktiga SK-SU5000E och
    # solax-modbus-källan. Bara lägesbyte: tidsfönstren skrivs aldrig om - de ska stå vidöppna (t.ex. laddfönster 2
    # 00:01-23:59), och Force Time Use laddar då från nätet. Ingen urladdning: Gen2 har inget sådant läge utan att
    # programmera om fönstren, och Self Use täcker huset ändå. Flera Gen2-växelriktare (vanligt, en per batteribank)
    # byter läge tillsammans.
    if use and not manual and _find(ents, "time", re.compile(r"discharge start 1$", re.I)):
        gen2 = [use["e"]] + sorted({x["e"] for x in (all_ents or []) if x["e"] != use["e"] and x["e"].startswith("select.")
                                    and _has(x.get("n") or x["e"], re.compile(r"charger use mode$", re.I))
                                    and any(y.get("d") == x.get("d") and y["e"].startswith("time.")
                                            and _has(y.get("n") or y["e"], re.compile(r"discharge start 1$", re.I))
                                            for y in all_ents)})
        both = lambda opt: {e: opt for e in gen2}
        return {"name": "solax_modbus_gen2", "entities": {},
                "modes": {"auto": both("Self Use Mode"), "hold": both("Back Up Mode"), "charge": both("Force Time Use")},
                "note": "Solax Gen2: laddfönstren ska stå vidöppna i växelriktaren (t.ex. 00:01-23:59) - EnergyWizard "
                        "byter bara Charger Use Mode och skriver aldrig om tiderna."}
    # Sigenergy via TypQxQ/Sigenergy-Local-Modbus (HA, lokalt Modbus). Fjärrstyrningen måste slås på med brytaren
    # "Remote EMS" innan "Remote EMS control mode" går att välja (enable_switch, bekräftas i drivrutinen). Lägesnamnen
    # ur integrationens docs/MODBUS_ENTITIES.md. Bara lägen som selecten erbjuder föreslås. "Håll" saknas: inget läge
    # låter batteriet varken ladda eller ladda ur. EJ VERIFIERAT mot en riktig Sigenergy (2026-11-22).
    sg_mode = _find(ents, "select", re.compile(r"remote ems control mode$", re.I))
    sg_sw = _find(all_ents or ents, "switch", re.compile(r"remote ems( \(controlled by home assistant\))?$", re.I))
    if sg_mode and sg_sw:
        opts = sg_mode.get("options")
        known = {"auto": "Maximum Self Consumption", "charge": "Command Charging (Grid First)",
                 "discharge": "Command Discharging (ESS First)"}
        modes = {k: v for k, v in known.items() if not isinstance(opts, list) or v in opts}
        return {"name": "sigenergy_ha", "entities": {"mode_select": sg_mode["e"], "enable_switch": sg_sw["e"]},
                "modes": modes if "auto" in modes else {},
                "note": "Sigenergy: styrningen är inte verifierad mot en riktig anläggning. Slå på skuggläget först, "
                        "och rapportera fel i ett ärende. EnergyWizard slår på Remote EMS och väntar på bekräftelse "
                        "innan ett läge väljs."}
    # --- SAJ, AlphaESS, Deye/Sunsynk och SMA (2026-12-17). Läges-/entitetsnamnen är integrationernas egna,
    # lästa i deras publika dokumentation samma dag, aldrig gissade. Bara lägen som entiteten faktiskt
    # erbjuder föreslås, och varje preset säger rakt ut att den är overifierad mot riktig hårdvara.
    # Saknas styrentiteterna returneras inget här och skuggreceptet (#395) står kvar som förut. ---
    blob = " ".join([_candidate(x) for x in ents] + [x["e"] for x in ents])
    sw = lambda e, on: {"service": "switch.turn_on" if on else "switch.turn_off", "data": {"entity_id": e}}
    # SAJ H2/HS2 (Ampere.StoragePro är samma plattform) via stanus74/home-assistant-saj-h2-modbus (HACS):
    # Passive Mode med switch.saj_passive_charge_control / switch.saj_passive_discharge_control och
    # number.saj_passive_bat_charge_power / _discharge_power i promille av märkeffekten (0-1000).
    # wills106/solax-modbus har ingen SAJ-plugin. Passivt läge löper inte ut av sig självt - EnergyWizard
    # måste aktivt slå av brytarna (auto), vilket integrationen då återgår till egenförbrukning från.
    # Effekten sätts till 1000 (full effekt): promille kan inte översättas till planens watt utan
    # märkeffekten, så planens effekt följs inte. "Håll" = båda börvärdena 0 med laddbrytaren på.
    if re.search(r"\bsaj\b|ampere", blob, re.I):
        chg_sw = _find(ents, "switch", re.compile(r"passive charge control$", re.I))
        dis_sw = _find(ents, "switch", re.compile(r"passive discharge control$", re.I))
        if chg_sw and dis_sw:
            chg_num = _find(ents, "number", re.compile(r"passive (?:bat|battery) charge power(?: \(input\))?$", re.I))
            dis_num = _find(ents, "number", re.compile(r"passive (?:bat|battery) discharge power(?: \(input\))?$", re.I))
            modes = {"auto": [sw(chg_sw["e"], False), sw(dis_sw["e"], False)],
                     "charge": ([{"number": chg_num["e"], "value": 1000}] if chg_num else [])
                               + [sw(dis_sw["e"], False), sw(chg_sw["e"], True)],
                     "discharge": ([{"number": dis_num["e"], "value": 1000}] if dis_num else [])
                                  + [sw(chg_sw["e"], False), sw(dis_sw["e"], True)]}
            if chg_num and dis_num:
                modes["hold"] = [{"number": chg_num["e"], "value": 0}, {"number": dis_num["e"], "value": 0},
                                 sw(dis_sw["e"], False), sw(chg_sw["e"], True)]
            return {"name": "saj_h2_modbus", "entities": {}, "modes": modes,
                    "note": "SAJ H2/HS2 via SAJ H2 Modbus-integrationens Passive Mode: laddning/urladdning på full "
                            "effekt (1000 promille av märkeffekten), planens effekt i watt följs inte. Passivt läge "
                            "löper inte ut av sig självt. Inte verifierat mot en riktig SAJ (HS3 är inte provad alls) "
                            "- börja i skuggläge och rapportera fel i ett ärende."}
    # AlphaESS SMILE/Storion via senalse/ha-alphaess-modbus (lokalt Modbus): dispatch-brytarna
    # "Force Charging" / "Force Discharging" (effekt, varaktighet och cutoff-SOC ställs i integrationen),
    # plus "Force Charging Hold" som håller laddningen igång efter varaktigheten. wills106-pluginen
    # (plugin_alphaess) exponerar bara tidsfönster, inga dispatch-brytare, och får därför ingen styrning här.
    # Ingen ren "håll" finns. Omskrivning var tionde minut ifall dispatch-varaktigheten löpt ut.
    if re.search(r"alpha ?ess|storion", blob, re.I):
        chg_sw = _find(ents, "switch", re.compile(r"force charging$", re.I))
        dis_sw = _find(ents, "switch", re.compile(r"force discharging$", re.I))
        if chg_sw and dis_sw:
            hold_sw = _find(ents, "switch", re.compile(r"force charging hold$", re.I))
            out = {"name": "alphaess_modbus", "entities": {}, "keepalive_s": 600,
                   "modes": {"auto": [sw(chg_sw["e"], False), sw(dis_sw["e"], False)]
                                     + ([sw(hold_sw["e"], False)] if hold_sw else []),
                             "charge": [sw(dis_sw["e"], False)]
                                       + ([sw(hold_sw["e"], True)] if hold_sw else []) + [sw(chg_sw["e"], True)],
                             "discharge": [sw(chg_sw["e"], False), sw(dis_sw["e"], True)]},
                   "note": "AlphaESS via ha-alphaess-modbus dispatch-brytare (Force Charging/Force Discharging). "
                           "Effekt, varaktighet och cutoff-SOC ställs i integrationen; ingen ren 'håll' finns. "
                           "Inte verifierat mot ett riktigt AlphaESS-batteri - börja i skuggläge."}
            for key, rx in (("charge_power", r"force charging power$"), ("discharge_power", r"force discharging power$")):
                num = _find(ents, "number", re.compile(rx, re.I))
                if num and num.get("u") in ("W", "kW"):
                    out["entities"][key] = num["e"]
            return out
    # Deye/Sunsynk: två dokumenterade HA-vägar. "Work Mode" (deye-modbus-ha m.fl.) med Selling First /
    # Zero Export To Load / Zero Export To CT, och Kellerzas Sunsynk-add-on med "Load Limit" =
    # Allow Export / Essentials / Zero Export. Bara alternativ selecten erbjuder mappas. Urladdning =
    # export tillåts (Selling First/Allow Export); den faktiska batteriurladdningen styrs också av
    # växelriktarens Time-of-Use-program. Laddning från nätet föreslås INTE: den kräver att
    # Time-of-Use-programmet skrivs om, vilket EnergyWizard inte gör. "Håll" går via
    # Battery Max Discharge current = 0 A, och auto återställer värdet som gällde vid upptäckten.
    if re.search(r"deye|sunsynk", blob, re.I):
        for sel_rx, auto_opts, dis_opts in (
                (r"work mode$", ("Zero Export To CT", "Zero Export to CT"), ("Selling First",)),
                (r"load limit$", ("Zero Export",), ("Allow Export",))):
            sel = _find(ents, "select", re.compile(sel_rx, re.I))
            if not sel or not isinstance(sel.get("options"), list):
                continue
            offered = {str(o).lower(): o for o in sel["options"] if isinstance(o, str)}
            auto = next((offered[o.lower()] for o in auto_opts if o.lower() in offered), None)
            if not auto:
                continue
            discharge = next((offered[o.lower()] for o in dis_opts if o.lower() in offered), None)
            sel_call = lambda opt: {"service": "select.select_option",
                                    "data": {"entity_id": sel["e"], "option": opt}}
            modes = {"auto": [sel_call(auto)]}
            if discharge:
                modes["discharge"] = [sel_call(discharge)]
            dis_cur = _find(ents, "number", re.compile(
                r"battery max discharg(?:e|ing) current$", re.I))
            try:
                restore_a = float(str(dis_cur.get("st")).replace(",", ".")) if dis_cur else 0
            except (TypeError, ValueError):
                restore_a = 0
            if dis_cur and dis_cur.get("u") == "A" and restore_a > 0:
                modes["auto"] = [{"number": dis_cur["e"], "value": restore_a}, sel_call(auto)]
                if discharge:
                    modes["discharge"] = [{"number": dis_cur["e"], "value": restore_a}, sel_call(discharge)]
                modes["hold"] = [{"number": dis_cur["e"], "value": 0}, sel_call(auto)]
            return {"name": "deye_sunsynk_ha", "entities": {"mode_select": sel["e"]}, "modes": modes,
                    "note": "Deye/Sunsynk: urladdning tillåter export (Selling First/Allow Export), men den "
                            "faktiska batteriurladdningen styrs också av växelriktarens Time-of-Use-program - "
                            "kontrollera även att Solar Sell är på om batteriet ska sälja. Laddning från nätet "
                            "föreslås inte, den kräver omskrivet Time-of-Use-program. 'Håll' sätter max "
                            "urladdningsström till 0 A och auto återställer värdet från upptäckten; ändrar du "
                            "strömgränsen själv, kör guiden igen. Inte verifierat mot en riktig Deye/Sunsynk "
                            "- börja i skuggläge."}
    # SMA (Sunny Boy Storage, Sunny Island, Tripower Smart Energy): HA:s inbyggda SMA Solar-integration
    # och SMA Devices Plus är bara avläsning, inga skrivbara entiteter (kontrollerat 2026-12-14).
    # Styrning finns via Modbus direkt mot växelriktaren, men inte via Home Assistant - ärlig notis
    # i stället för gissade lägen, som Felicity ovan.
    if re.search(r"\bsma\b|sunny (?:boy storage|island)|tripower smart energy", blob, re.I) \
            and _find(ents, "sensor", re.compile(r"battery.*(?:state of charge|soc|charge)", re.I)):
        return {"name": "sma_monitor", "entities": {}, "modes": {},
                "note": "SMA: Home Assistants SMA-integration kan bara läsa, inte styra batteriet. EnergyWizard "
                        "läser laddnivå och effekt och låter växelriktaren/Home Manager styra (samarbete). "
                        "Kontrollera effektens tecken (+ ska vara laddning, annars power_invert: true)."}
    # FoxESS via nathanmarlor/foxess_modbus (lokalt, Modbus): "Work Mode" har Force Charge/Force
    # Discharge när integrationens fjärrstyrning är påslagen, och effekten sätts i kW.
    work = _find(ents, "select", re.compile(r"work mode$", re.I))
    fcp = _find(ents, "number", re.compile(r"force charge power$", re.I))
    fdp = _find(ents, "number", re.compile(r"force discharge power$", re.I))
    if work and (fcp or fdp):
        w = work["e"]
        out = {"name": "foxess_modbus", "entities": {"mode_select": w},
               "modes": {"auto": "Self Use", "hold": "Back-up", "charge": "Force Charge", "discharge": "Force Discharge"}}
        if fcp:
            out["entities"]["charge_power"] = fcp["e"]
        if fdp:
            out["entities"]["discharge_power"] = fdp["e"]
        return out
    # FoxESS via macxq/foxess-ha (FoxESS Cloud): bara lägena. Molnet har en daglig anropsgräns,
    # och EnergyWizard byter läge högst var femte minut. Laddning från nätet styrs inte här.
    cloud = next((x for x in ents if x["e"].startswith("select.") and "fox" in str(x.get("m") or "").lower()
                  and _has(x.get("n") or x["e"], re.compile(r" - work mode$", re.I))), None)
    if cloud:
        return {"name": "foxess_cloud", "entities": {"mode_select": cloud["e"]},
                "modes": {"auto": "Self-Use", "hold": "Backup"}}
    # Growatt via Solax Modbus: "Time 1 Mode" (sparas lokalt) + knappen "Time 1 Update"
    tmode = _find(ents, "select", re.compile(r"time 1 mode$", re.I))
    tbtn = _find(ents, "button", re.compile(r"time 1 update$", re.I))
    if tmode and tbtn:
        out = {"name": "solax_modbus_growatt", "entities": {"mode_select": tmode["e"], "mode_apply_button": tbtn["e"]},
               "modes": {"auto": "Load First", "hold": "Battery First", "charge": "Battery First", "discharge": "Grid First"}}
        chg = _find(ents, "sensor", re.compile(r"battery charge power$", re.I))
        dis = _find(ents, "sensor", re.compile(r"battery discharge power$", re.I))
        if chg and dis:
            out["entities"].update(power_charge=chg["e"], power_discharge=dis["e"])
        return out
    # --- Fler förinställningar (2026-11-05). Lägesnamnen är integrationernas egna, lästa i källkoden samma dag. ---
    # GoodWe (HA:s inbyggda goodwe-integration, select.py): "Inverter operation mode" med de interna nycklarna
    # general / eco_charge / eco_discharge (backup laddar också från nätet, så den används inte som "håll").
    gw = _find(ents, "select", re.compile(r"inverter operation mode$", re.I))
    if gw:
        g = gw["e"]
        options = gw.get("options")
        if not isinstance(options, list) or not all(isinstance(x, str) for x in options):
            options = []
        # #181: exposed alternatives vary by integration/firmware. Never invent
        # eco modes, and do not suggest forcing a mode without a known return path.
        known = {"auto": "general", "charge": "eco_charge", "discharge": "eco_discharge"}
        modes = {intent: option for intent, option in known.items() if option in options} if "general" in options else {}
        note = ("GoodWe: endast lägen som Home Assistant erbjuder föreslås. "
                "Eco-lägenas funktion och effekt-/SOC-gränser måste verifieras för din integration och firmware.")
        if not modes:
            note = ("GoodWe: lägeslistan eller normalläget general saknas. "
                    "Läsning utan styrning föreslås tills lägena har verifierats i Home Assistant.")
        return {"name": "goodwe", "entities": {"mode_select": g}, "modes": modes, "note": note}
    # SolarEdge med batteri via WillCodeForCats/solaredge-modbus-multi (const.py STORAGE_CONTROL_MODE / STORAGE_MODE):
    # "Storage Control Mode" = Remote Control + "Storage Command Mode". Urladdning = "Discharge to Minimize Import"
    # (säljer aldrig från batteriet). Laddning från nätet kräver att AC Charge Policy tillåter det i växelriktaren.
    scm2 = _find(ents, "select", re.compile(r"storage control mode$", re.I))
    cmd = _find(ents, "select", re.compile(r"storage command mode$", re.I))
    if scm2 and cmd:
        c, m = scm2["e"], cmd["e"]
        out = {"name": "solaredge_modbus_multi", "entities": {}, "keepalive_s": 600,
               "modes": {"auto": {c: "Maximize Self Consumption"},
                         "hold": {c: "Remote Control", m: "Charge from Solar Power"},
                         "idle": {c: "Remote Control", m: "Solar Power Only (Off)"},
                         "charge": {c: "Remote Control", m: "Charge from Solar Power and Grid"},
                         "discharge": {c: "Remote Control", m: "Discharge to Minimize Import"}},
               "note": "SolarEdge: laddning från nätet kräver att 'AC Charge Policy' är 'Always Allowed'. Fjärrstyrningen "
                       "släpper efter 'Storage Command Timeout' - EnergyWizard skriver om kommandot var tionde minut."}
        cl = _find(ents, "number", re.compile(r"storage charge limit$", re.I))
        dl = _find(ents, "number", re.compile(r"storage discharge limit$", re.I))
        if cl:
            out["entities"]["charge_power"] = cl["e"]
        if dl:
            out["entities"]["discharge_power"] = dl["e"]
        return out
    # Huawei SUN2000 + LUNA2000 via wlcrs/huawei_solar: riktiga drivrutinen
    # (drivers/battery_huawei.py). Tvång via tjänsterna forcible_charge/discharge
    # (30 min + omskrivning var 15:e min), "håll" via number-entiteten för högsta
    # urladdningseffekt = 0 - 0 W i ett tvångskommando släpper bara tvångsläget.
    if any(_has(x.get("m"), re.compile(r"huawei", re.I)) for x in ents) and _find(ents, "sensor", re.compile(r"state of capacity$|battery.*soc$", re.I)):
        dev = ents[0].get("d")
        if dev:
            data = {"device_id": dev, "duration": 30}
            hw_ents = {"device_id": dev}
            for key, pat in (("max_discharge_power", r"maximum discharging power$|högsta urladdningseffekt$"),
                             ("max_charge_power", r"maximum charging power$|högsta laddningseffekt$")):
                hit = _find(all_ents or ents, "number", re.compile(pat, re.I))
                if hit:
                    hw_ents[key] = hit["e"]
            note = ("Huawei LUNA2000: egen drivrutin med håll (urladdningsgräns 0, solen får ladda). "
                    "Inte verifierad på riktig hårdvara ännu - börja i skuggläge.")
            if "max_discharge_power" not in hw_ents:
                note += (" Effektgräns-entiteterna saknas i Home Assistant, så håll stöds inte ännu: slå på "
                         "'parameter configuration' i huawei_solar-integrationen och skanna igen.")
            return {"name": "huawei_solar", "driver": "huawei", "entities": hw_ents, "keepalive_s": 900,
                    "modes": {"auto": {"service": "huawei_solar.stop_forcible_charge", "data": {"device_id": dev}},
                              "charge": {"service": "huawei_solar.forcible_charge", "data": data, "power_field": "power"},
                              "discharge": {"service": "huawei_solar.forcible_discharge", "data": data, "power_field": "power"}},
                    "note": note}
    # Emaldo Power Core/Power Store via wertigpar/ha-emaldo (services.yaml, README, läst 2026-11-23, issue #580):
    # styrningen är 15-minuterspass: set_slot_range(start_time, end_time, action) med charge-100 (ladda mot 100 %) eller
    # discharge-low (ladda ur mot lägre markören). {slot_start}/{slot_end} fylls i av drivrutinen (30 min framåt, omskrivning
    # var 5:e minut). Slutar EnergyWizard skriva löper fönstret ut och batteriet går på sitt eget AI-schema. Auto =
    # reset_to_internal(all). Effekten sätts inte (batteriet väljer själv). Batterieffektens tecken är + = URladdning (README).
    # Ingen "håll": idle stänger både ladd och urladdning, vilket inte är samma sak. EJ VERIFIERAT mot ett riktigt batteri.
    if any(_has(x.get("m"), re.compile(r"emaldo", re.I)) or _has(x.get("e"), re.compile(r"power_store_", re.I)) for x in ents) \
            and _find(ents, "sensor", re.compile(r"battery soc$|battery_soc$", re.I)):
        slot = {"start_time": "{slot_start}", "end_time": "{slot_end}"}
        return {"name": "emaldo", "entities": {}, "keepalive_s": 300, "power_invert": True,
                "modes": {"auto": {"service": "emaldo.reset_to_internal", "data": {"all": True}},
                          "charge": {"service": "emaldo.set_slot_range", "data": {**slot, "action": "charge-100"}},
                          "discharge": {"service": "emaldo.set_slot_range", "data": {**slot, "action": "discharge-low"}}},
                "note": "Emaldo: styrs med 15-minuterspass via integrationens tjänster. Inte verifierat mot ett riktigt batteri - "
                        "börja i skuggläge. Stäng av ha-battery-optimizer (och andra som skriver Emaldos schema) innan "
                        "EnergyWizard tar över, annars skriver de över varandra."}
    # --- 2026-11-06: Sonnen, Victron och Kostal (integrationernas källkod lästa samma dag) ---
    # Sonnen via weltmeyer/ha_sonnenbatterie (services.yaml/service.py): charge_battery/discharge_battery(device_id, power)
    # skriver API:ets börvärde, som bara gäller i manuellt läge - därför först set_operating_mode manual. Auto = automatic.
    if any(_has(x.get("m"), re.compile(r"sonnen", re.I)) for x in ents) and ents[0].get("d"):
        dev = ents[0]["d"]
        manual = {"service": "sonnenbatterie.set_operating_mode", "data": {"device_id": dev, "mode": "manual"}}
        return {"name": "sonnenbatterie", "entities": {}, "keepalive_s": 600,
                "modes": {"auto": {"service": "sonnenbatterie.set_operating_mode", "data": {"device_id": dev, "mode": "automatic"}},
                          "charge": [manual, {"service": "sonnenbatterie.charge_battery", "data": {"device_id": dev}, "power_field": "power"}],
                          "discharge": [manual, {"service": "sonnenbatterie.discharge_battery", "data": {"device_id": dev}, "power_field": "power"}]},
                "note": "Sonnen: styrs med integrationens tjänster (manuellt läge + börvärde). Provad mot källkoden, inte på "
                        "riktig hårdvara - börja i skuggläge."}
    # Victron via sfstar/hass-victron (const.py): settings_ess_acpowersetpoint (register 2700, W, + = köp från nätet).
    # Ladda = börvärde +effekt (batteriet laddas med det huset inte använder), ladda ur = -effekt (matar ut), auto = 0.
    vsp = next((x["e"] for x in (all_ents or ents) if re.fullmatch(r"number\.victron_settings_ess_acpowersetpoint(_\d+)?", x["e"])), None)
    if vsp:
        return {"name": "victron_ess", "entities": {},
                "modes": {"auto": {"number": vsp, "value": 0}, "charge": {"number": vsp, "sign": 1},
                          "discharge": {"number": vsp, "sign": -1}},
                "note": "Victron ESS: styrs med nätets börvärde (ESS-läge 'Optimized'/'Keep charged' i GX). Laddning från nätet = "
                        "börvärde + effekt minus husets förbrukning. Provad mot källkoden - börja i skuggläge."}
    # Kostal Plenticore (HA:s inbyggda kostal_plenticore, number.py): "Battery min SoC" (Battery:MinSoc). Integrationen
    # kan inte tvinga laddning/urladdning - men "håll" går: lägsta laddnivån höjs till nuvarande, så sparas batteriet
    # till de dyra timmarna. Auto = tillbaka till 5 %.
    if any(_has(x.get("m"), re.compile(r"kostal", re.I)) for x in ents):
        ms = _find(all_ents or ents, "number", re.compile(r"battery min soc$", re.I))
        if ms:
            return {"name": "kostal_plenticore", "entities": {},
                    "modes": {"auto": {"number": ms["e"], "value": 5}, "hold": {"number": ms["e"], "value": "soc"}},
                    "note": "Kostal Plenticore: bara 'håll' (lägsta laddnivå = nuvarande), ingen tvingad laddning/urladdning "
                            "i integrationen. Auto sätter tillbaka lägsta nivån till 5 %."}
    # Tesla Powerwall via HA:s teslemetry / tesla_fleet (select.py): "Operation mode" med self_consumption / backup /
    # autonomous. backup laddar batteriet fullt (från nätet om nätladdning är tillåten i Tesla-appen). Ingen
    # tvingad urladdning finns i Teslas API.
    if any(_has(x.get("m"), re.compile(r"tesla", re.I)) for x in ents) and not any(x["e"].startswith("device_tracker.") for x in ents):
        op = _find(ents, "select", re.compile(r"operation mode$", re.I))
        if op:
            return {"name": "tesla_powerwall", "entities": {"mode_select": op["e"]},
                    "modes": {"auto": "self_consumption", "charge": "backup"},
                    "note": "Powerwall: 'charge' = Backup (laddar fullt). Ingen tvingad urladdning i Teslas API. Byt läge "
                            "sparsamt - Teslas moln har anropsgränser."}
    # Enphase IQ Battery via HA:s enphase_envoy (select.py storage_mode): self_consumption / backup / savings.
    if any(_has(x.get("m"), re.compile(r"enphase", re.I)) for x in ents):
        st = _find(ents, "select", re.compile(r"storage mode$", re.I))
        if st:
            return {"name": "enphase", "entities": {"mode_select": st["e"]},
                    "modes": {"auto": "self_consumption", "charge": "backup"},
                    "note": "Enphase: 'charge' = Full backup. Ingen tvingad urladdning via integrationen. "
                            "Ny firmware kan ha tagit bort lokal styrning - verifiera med provskrivning "
                            "och återläsning innan skarp styrning."}
    # Generisk HA-väg (Emil 2026-12-20): märken med dokumenterad lägesväljare
    # eller force-switchar i HA (GivEnergy/GivTCP, Zendure RestAPI, EcoFlow
    # lokal Modbus, Anker Solix, Sofar Passive Mode, E3/DC RSCP m.fl.) får
    # styrning i skuggläge ur entiteterna som faktiskt finns. Bara alternativ
    # entiteten erbjuder mappas, och auto-läge (återvägen) krävs.
    brand = next((str(x.get("m")) for x in ents if x.get("m")), "")
    return brand_control.generic_battery_preset(ents, brand)


def _sungrow_mkaiser(all_ents):
    """Sungrow SH* via mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant (modbus_sungrow.yaml): mallentiteterna saknar
    enhet i HA, så de hittas bland alla entiteter. "EMS mode" + "Battery forced charge discharge", effekten i
    "Battery forced charge discharge power" (W), nivån i "Battery level" och effekten i "Battery charging power signed"
    (+ = laddar). Lägesnamnen ur yaml-filens egna kartor (läst 2026-11-05).

    Flera växelriktare (#1050): yaml-paketet kopieras per växelriktare och entiteterna döps om med
    suffix i friendly name ("EMS mode inv 1", "Battery level inv 2", ...), eller så behåller kopian
    samma namn och HA skiljer bara entity-id med _2. Entiteterna grupperas per suffix och varje bank
    kräver hela trion EMS + forced + SOC med SAMMA suffix - en halv bank föreslås aldrig. En bank vars
    kapacitetsgivare står på 0 är en fantombank (paketet kopierat men ingen andra växelriktare/batteri
    bakom) och hoppas över. Två eller fler riktiga banker blir ETT batteri med listor (soc/power/
    charge_power/discharge_power) och alla bankernas selectar i varje läge; en enda bank ger exakt
    samma skalära form som förut."""
    # (nyckel, domän, basnamn) - basnamnet följs av valfritt " inv N" i friendly name.
    kinds = (("ems", "select", r"ems mode"),
             ("fcd", "select", r"battery forced charge discharge"),
             ("soc", "sensor", r"battery level"),
             ("power", "sensor", r"battery charging power signed"),
             ("num", "number", r"battery forced charge discharge power"),
             ("capacity", "sensor", r"battery (?:rated |total |nominal )?capacity"))
    banks = {}          # suffixnyckel -> {kind: entitet}
    roles = {}          # suffixnyckel -> "master"/"slave" ur namnet, om angivet
    for key, domain, base in kinds:
        # Suffix kan bära topologin: "EMS mode master", "Battery level inv 2 slave".
        rx = re.compile(r"^" + base + r"(?: inv ([1-3]))?(?: (master|slave))?$", re.I)
        for x in all_ents:
            if not x["e"].startswith(domain + "."):
                continue
            m = rx.match((x.get("n") or "").strip())
            if not m:
                continue
            if m.group(1):
                suffix = " inv " + m.group(1)
            elif m.group(2):
                suffix = " " + m.group(2).lower()
            else:
                # Samma friendly name som första kopian: HA:s _2 i entity-id är det enda som skiljer bankerna.
                dup = re.search(r"_([2-9])$", x["e"])
                suffix = "_" + dup.group(1) if dup else ""
            banks.setdefault(suffix, {}).setdefault(key, x)
            if m.group(2):
                roles[suffix] = m.group(2).lower()
    order = {"": 0, " inv 1": 1, " inv 2": 2, " inv 3": 3}
    real = []
    for suffix in sorted(banks, key=lambda s: (order.get(s, 10), s)):
        bank = banks[suffix]
        if not all(bank.get(k) for k in ("ems", "fcd", "soc")):
            continue                                    # ofullständig trio: aldrig en halv bank
        cap = bank.get("capacity")
        if cap is not None and cap.get("u") in (None, "kWh", "Wh", "Ah"):
            try:
                if float(cap.get("st")) == 0:
                    continue                            # fantombank: kapacitet 0 = inget batteri bakom
            except (TypeError, ValueError):
                pass                                    # okänd kapacitet bevisar ingenting - behåll banken
        real.append((suffix, bank))
    if not real:
        return None
    intent_options = {"auto": ("Self-consumption mode (default)", "Stop (default)"),
                      "idle": ("Forced mode", "Stop (default)"),
                      "charge": ("Forced mode", "Forced charge"),
                      "discharge": ("Forced mode", "Forced discharge")}
    if len(real) == 1 and roles.get(real[0][0]) == "slave":
        # Bara slave syns: läsning, aldrig styrning (#1050 topologigrind).
        _, bank = real[0]
        return {"device_name": "Sungrow", "maker": "Sungrow",
                "soc_entity": bank["soc"]["e"],
                "power_entity": bank["power"]["e"] if bank.get("power") else None,
                "driver": None, "driver_known": False, "control_preset": None,
                "topology": "slave_utan_master",
                "note": ("Sungrow (mkaiser): bara slave-växelriktaren syns. Batteriet läses, "
                         "men EnergyWizard styr det inte förrän master-växelriktarens "
                         "entiteter också finns i Home Assistant.")}
    if len(real) == 1:
        _, bank = real[0]
        e, f = bank["ems"]["e"], bank["fcd"]["e"]
        ents = {"soc": bank["soc"]["e"]}
        if bank.get("power"):
            ents["power"] = bank["power"]["e"]
        if bank.get("num"):
            ents["charge_power"] = ents["discharge_power"] = bank["num"]["e"]
        return {"device_name": "Sungrow", "maker": "Sungrow", "soc_entity": bank["soc"]["e"],
                "power_entity": ents.get("power"),
                "driver": None, "driver_known": False, "control_preset": "sungrow_mkaiser",
                "generic_suggestion": {"driver": "generic", "preset": "sungrow_mkaiser", "entities": ents,
                                       "modes": {intent: {e: ems_opt, f: fcd_opt}
                                                 for intent, (ems_opt, fcd_opt) in intent_options.items()}},
                "note": "Sungrow (mkaiser): provad mot yaml-filen, inte på riktig hårdvara - börja i skuggläge."}
    ents = {"soc": [bank["soc"]["e"] for _, bank in real]}
    # Effektlistor bara när ALLA banker har givaren - annars skulle listans index inte längre
    # motsvara bankerna (bank_kwh-vikterna) och summan/fördelningen bli tyst fel.
    if all(bank.get("power") for _, bank in real):
        ents["power"] = [bank["power"]["e"] for _, bank in real]
    labels = ["Sungrow" + (suffix if suffix.startswith(" inv") else " " + suffix if suffix else "")
              for suffix, _ in real]
    # Topologigrind (#1050): äkta master/slave (namnen säger det) aggregerar
    # läsningen men styr BARA master - slavens selectar skrivs aldrig, för
    # master styr redan båda och en slavskrivning är obevisad på hårdvara.
    # Slave utan master är läsning: inget styrförslag alls. Utan markörer är
    # bankerna oberoende och styrs båda (skuggläge först som alltid).
    bank_roles = [roles.get(suffix) for suffix, _ in real]
    masters = [bank for (_, bank), role in zip(real, bank_roles) if role == "master"]
    slaves = [bank for (_, bank), role in zip(real, bank_roles) if role == "slave"]
    if slaves and not masters:
        return {"device_name": "Sungrow", "maker": "Sungrow",
                "soc_entity": ", ".join(ents["soc"]),
                "power_entity": ", ".join(ents["power"]) if ents.get("power") else None,
                "driver": None, "driver_known": False, "control_preset": None,
                "banks": labels, "topology": "slave_utan_master",
                "note": (f"Sungrow (mkaiser): {len(real)} växelriktare/batteribankar "
                         f"({', '.join(labels)}) hittades, men bara slave-sidan syns. "
                         "Batteriet läses ihop, men EnergyWizard styr det inte förrän "
                         "master-växelriktarens entiteter också finns i Home Assistant.")}
    master_slave = len(masters) == 1 and bool(slaves) and all(bank_roles)
    control_banks = masters if master_slave else [bank for _, bank in real]
    if master_slave:
        if masters[0].get("num"):
            ents["charge_power"] = ents["discharge_power"] = masters[0]["num"]["e"]
    elif all(bank.get("num") for _, bank in real):
        ents["charge_power"] = [bank["num"]["e"] for _, bank in real]
        ents["discharge_power"] = list(ents["charge_power"])
    modes = {}
    for intent, (ems_opt, fcd_opt) in intent_options.items():
        modes[intent] = {}
        for bank in control_banks:
            modes[intent][bank["ems"]["e"]] = ems_opt
            modes[intent][bank["fcd"]["e"]] = fcd_opt
    topology_note = ("Master/slave: laddnivå och effekt räknas ihop från båda, "
                     "men bara master styrs - slave skrivs aldrig. "
                     if master_slave else
                     "Fyll i varje banks storlek (bank_kwh) så vägs laddnivå och effektfördelning rätt. ")
    return {"device_name": "Sungrow", "maker": "Sungrow",
            "soc_entity": ", ".join(ents["soc"]),
            "power_entity": ", ".join(ents["power"]) if ents.get("power") else None,
            "driver": None, "driver_known": False, "control_preset": "sungrow_mkaiser",
            "banks": labels,
            "topology": "master_slave" if master_slave else "oberoende",
            "generic_suggestion": {"driver": "generic", "preset": "sungrow_mkaiser", "entities": ents,
                                   "modes": modes},
            "note": (f"Sungrow (mkaiser): {len(real)} växelriktare/batteribankar "
                     f"({', '.join(labels)}) räknas som ett batteri och styrs tillsammans. "
                     + topology_note
                     + "Provad mot yaml-filen, inte på riktig hårdvara - börja i skuggläge.")}


SUNGROW = re.compile(r"sungrow", re.I)


def _sungrow_wallbox_entities(ents):
    """Sungrow AC007/AC011E/AC22E via TCzerny/ha-modbus-manager (mallen sungrow_ac011e_wallbox).

    Kräver hela kontraktet: statussensor, strömgräns i A och start-/stoppknappar. En Sungrow-
    växelriktare har inget av det och blir därför aldrig en laddare. Charger Enable (21210) är
    laddboxens tillgänglighet, inte start/stopp - se drivers/charger_generic.py.
    """
    def pick(domain, suffix, units=None):
        rx = re.compile(r"(?:^|_)" + re.escape(suffix) + r"$", re.I)
        return next((e for e in ents if e["e"].startswith(domain + ".")
                     and (units is None or e.get("u") in units)
                     and any(rx.search(re.sub(r"[ -]+", "_", value))
                             for value in (e["e"].split(".", 1)[1], e.get("n") or ""))), None)
    status = pick("sensor", "charging_status")
    limit = pick("number", "output_current", {"A"})
    start = pick("button", "start_charging")
    stop = pick("button", "stop_charging")
    if not (status and limit and start and stop):
        return None
    out = {"status": status["e"], "current_limit": limit["e"],
           "start_button": start["e"], "stop_button": stop["e"]}
    enable = pick("switch", "charger_enable")
    power = pick("sensor", "charging_power", {"W", "kW"})
    current = pick("sensor", "phase_a_charging_current", {"A"})
    if enable:
        out["switch"] = enable["e"]
    if power:
        out["power"] = power["e"]
    if current:
        out["current_import"] = current["e"]
    return out


def _cfos_charger_entities(ents):
    """mb-software/homeassistant-powerbrain: session override in A, not rule switches (#226)."""
    def pick(domain, suffix, units=None):
        rx = re.compile(r"(?:^|_)" + re.escape(suffix) + r"$", re.I)
        return next((e for e in ents if e["e"].startswith(domain + ".")
                     and (units is None or e.get("u") in units)
                     and any(rx.search(re.sub(r"[ -]+", "_", value))
                             for value in (e["e"].split(".", 1)[1], e.get("n") or ""))), None)
    status = pick("sensor", "state")
    enabled = pick("switch", "charging_enabled")
    limit = pick("number", "current_limit_override", {"A"})
    if not (status and enabled and limit):
        return None
    out = {"status": status["e"], "switch": enabled["e"], "current_limit": limit["e"]}
    power = pick("sensor", "charging_power", {"W", "kW"})
    current = pick("sensor", "current_l1", {"A"})
    if power:
        out["power"] = power["e"]
    if current:
        out["current_import"] = current["e"]
    return out


ZAPTEC = re.compile(r"zaptec", re.I)


def _zaptec_charger_entities(ents):
    """Zaptec Go/Go 2/Pro via custom-components/zaptec (molnintegrationen i HA).

    Kontraktet på laddbox-enheten: driftläge (sensor; "Charger mode" i v0.8.x,
    tidigare "Charger operation mode", #1115), laddningsswitch, max
    laddström (number, A - Zaptecs maxChargeCurrent, den externa överstyrningen)
    och total laddeffekt (sensor, W). Namnen följer HA:s språk, så matcha både
    engelska entity-id-suffix och svenska namn (laddeffekt/laddström/driftläge).
    Installationens available_current ligger på en annan enhet och är
    installationens tak, inte laddboxens gräns - den väljs aldrig här.
    Kräver status + switch; gräns/effekt tas med när de finns (de kan vara
    avstängda i HA, då ska förslaget ändå visa vad som saknas i verifieringen).
    """
    def pick(domain, suffixes, units=None):
        for suffix in suffixes:
            rx = re.compile(r"(?:^|_)" + re.escape(suffix) + r"$", re.I)
            hit = next((e for e in ents if e["e"].startswith(domain + ".")
                        and (units is None or e.get("u") in units)
                        and any(rx.search(re.sub(r"[ -]+", "_", value).replace("ö", "o").replace("Ö", "o"))
                                for value in (e["e"].split(".", 1)[1], e.get("n") or ""))), None)
            if hit:
                return hit
        return None
    status = pick("sensor", ["charger_operation_mode", "operation_mode", "charger_mode",
                             "driftläge", "laddstatus", "laddningsstatus", "status"])
    switch = pick("switch", ["charging", "laddning", "laddar", "charger_operation_mode"])
    if not (status and switch):
        return None
    out = {"status": status["e"], "switch": switch["e"]}
    limit = pick("number", ["charger_max_current", "max_charge_current",
                            "max_laddstrom"], {"A"})
    power = pick("sensor", ["total_charge_power", "total_laddeffekt", "charge_power", "laddeffekt"], {"W", "kW"})
    if limit:
        out["current_limit"] = limit["e"]
    if power:
        out["power"] = power["e"]
    return out


def _pick_suffix(ents, domain, suffixes, units=None):
    """Första entiteten i domänen vars entity-id eller namn slutar på ett av suffixen.

    Namnen följer HA:s språk, så listorna bär engelska integrationsnamn (ur
    integrationens dokumentation) plus svenska begrepp för samma sak
    (laddning/laddeffekt/max laddström, samma ord som Zaptec-mallen ovan).
    Suffixmatchning är avsiktlig: sensor.*_max_icp_current ska aldrig bli
    strömgräns bara för att den innehåller "current".
    """
    for suffix in suffixes:
        rx = re.compile(r"(?:^|_)" + re.escape(suffix) + r"$", re.I)
        hit = next((e for e in ents if e["e"].startswith(domain + ".")
                    and (units is None or e.get("u") in units)
                    and any(rx.search(re.sub(r"[ -/]+", "_", value))
                            for value in (e["e"].split(".", 1)[1], e.get("n") or ""))), None)
        if hit:
            return hit
    return None


def _preset(name, entities, note, complete=True, current_limit_service=None):
    out = {"name": name, "entities": entities, "note": note, "complete": complete}
    if current_limit_service:
        out["current_limit_service"] = current_limit_service
    return out


def _wallbox_charger_preset(ents):
    """Wallbox (Pulsar m.fl.) via HA:s officiella wallbox-integration (MyWallbox-moln).

    Dokumenterade entiteter: sensor Status description, sensor Charging power
    (kW), number Max charging current (A, kräver rättigheter) och en switch
    för pause/resume (switch.*_pause_resume). Max ICP current är
    lastbalanseringens tak, aldrig laddgränsen. Molnet uppdateras var 90:e
    sekund enligt dokumentationen.
    """
    status = _pick_suffix(ents, "sensor", ["status_description", "status"])
    switch = _pick_suffix(ents, "switch", ["pause_resume"])
    if not (status and switch):
        return None
    out = {"status": status["e"], "switch": switch["e"]}
    limit = _pick_suffix(ents, "number", ["max_charging_current", "max_laddström"], {"A"})
    power = _pick_suffix(ents, "sensor", ["charging_power", "laddeffekt"], {"W", "kW"})
    if limit:
        out["current_limit"] = limit["e"]
    if power:
        out["power"] = power["e"]
    missing = [label for key, label in (("current_limit", "max laddström"), ("power", "laddeffekt"))
               if key not in out]
    note = ("Wallbox via HA-integrationen (moln, uppdateras ungefär var 90:e sekund): "
            "switchen pausar/återupptar och strömgränsen är max laddström. "
            + (f"Saknas i HA: {', '.join(missing)} (gränsen kräver rättigheter på kontot). " if missing else "")
            + "Paus kan avsluta laddboxens eget schema/Eco-Smart tills Resume schedule trycks i HA. "
              "Inte provad på riktig hårdvara - börja i skuggläge.")
    return _preset("wallbox", out, note)


def _nexblue_charger_preset(ents):
    """NexBlue via HA:s officiella nexblue-integration (moln, uppdateras varje minut).

    Dokumenterade entiteter: sensor Charging state, sensor Charging power
    (kW), en laddningsswitch och number Current limit (dynamisk gräns
    6-32 A). Gränsen kan enligt dokumentationen bara ändras under pågående
    laddning, ligger kvar efter sessionen och rensas när boxen startar om;
    den är unavailable om boxen inte rapporterar någon dynamisk gräns.
    Sensor Max charging current är konfigurerat tak, inte den dynamiska
    gränsen, och väljs aldrig som current_limit. Zen är en smartmätare,
    ingen laddbox.
    """
    status = _pick_suffix(ents, "sensor", ["charging_state", "laddningsstatus", "charging_status"])
    switch = _pick_suffix(ents, "switch", ["charging", "laddning"])
    if not (status and switch):
        return None
    out = {"status": status["e"], "switch": switch["e"]}
    limit = _pick_suffix(ents, "number", ["current_limit", "strömgräns"], {"A"})
    power = _pick_suffix(ents, "sensor", ["charging_power", "laddeffekt"], {"W", "kW"})
    if limit:
        out["current_limit"] = limit["e"]
    if power:
        out["power"] = power["e"]
    missing = [label for key, label in (("current_limit", "strömgräns"), ("power", "laddeffekt"))
               if key not in out]
    note = ("NexBlue via HA-integrationen (moln): strömgränsen är den dynamiska gränsen och kan "
            "enligt dokumentationen bara ändras under pågående laddning. "
            + (f"Saknas i HA: {', '.join(missing)}. " if missing else "")
            + "Inte provad på riktig hårdvara - börja i skuggläge.")
    return _preset("nexblue", out, note)


def _chargeamps_charger_preset(ents):
    """Charge Amps (Halo/Aura/Dawn) via hass-chargeamps (HACS, moln, API-nyckel).

    Integrationens README: sensorer Status/Power (W)/Total Energy, switchar
    som slår på/av uttagen, number för max strömgräns (A). Äldre versioner
    saknar number-entiteten; då sätter tjänsten chargeamps.set_max_current
    gränsen (pearldrums fork, inarbetad i drivrutinen). Skanningen föreslår
    tjänsten automatiskt: chargepoint läses ur enhetens identifierare
    (integrationen sätter identifiers={(chargeamps, charge_point_id)}) och
    connector ur vald switch. Saknas identifieraren utelämnas chargepoint -
    tjänsten använder då första laddpunkten som standard, vilket notisen
    säger rakt ut. Twin-uttagsvalet (Aura/Halo schuko) är overifierat.
    """
    status = _pick_suffix(ents, "sensor", ["status"])
    switches = [e for e in ents if e["e"].startswith("switch.")]
    switch = _pick_suffix(ents, "switch", ["charging", "laddning", "enable", "connector_1"]) \
        or next((e for e in switches if re.search(r"_1$", e["e"])), None) \
        or (switches[0] if switches else None)
    if not (status and switch):
        return None
    out = {"status": status["e"], "switch": switch["e"]}
    limit = _pick_suffix(ents, "number",
                         ["max_current", "maximum_current", "max_charge_current",
                          "current_limit", "max_laddström"], {"A"})
    power = _pick_suffix(ents, "sensor", ["power", "laddeffekt", "effekt"], {"W", "kW"})
    if limit:
        out["current_limit"] = limit["e"]
    if power:
        out["power"] = power["e"]
    note = "Charge Amps via HA-integrationen (moln): switchen slår på/av uttaget. "
    service = None
    if not limit:
        # Ingen number-gräns: föreslå integrationens egen tjänst i stället
        # för att kräva handskriven config. Connector ur vald switch
        # (connector_2 / "... 2"), annars 1. Chargepoint ur identifieraren.
        m = re.search(r"connector[ _-]?(\d+)|[ _](\d+)$",
                      f"{switch['e']} {switch.get('n') or ''}", re.I)
        connector = int(m.group(1) or m.group(2)) if m else 1
        data = {"connector": connector}
        chargepoint = next((str(pair[1]) for e in ents for pair in (e.get("ids") or [])
                            if isinstance(pair, (list, tuple)) and len(pair) == 2
                            and pair[0] == "chargeamps" and pair[1]), None)
        if chargepoint:
            data = {"chargepoint": chargepoint, **data}
        service = {"service": "chargeamps.set_max_current", "field": "max_current",
                   "data": data}
        note += ("Ingen number-entitet för strömgräns hittades, så strömgränsen sätts med "
                 "tjänsten chargeamps.set_max_current"
                 + (f" för uttag {connector} på laddpunkten i förslaget. " if chargepoint else
                    f" för uttag {connector} på första laddpunkten (integrationen gav inget "
                    "laddpunkts-id - har du flera Charge Amps-boxar, kontrollera att det är "
                    "rätt box). "))
    if len(switches) > 1:
        note += "Flera uttag hittades - kontrollera att vald switch är rätt uttag. "
    note += "Inte provad på riktig hårdvara - börja i skuggläge."
    return _preset("chargeamps", out, note, current_limit_service=service)


def _garo_charger_preset(ents):
    """GARO GLB via garo_wallbox (HACS, lokalt). Entity Pro stöds inte av den.

    README: sensorer för laddstatus/ström/effekt/energi, select för laddläge
    (On/Off/Schedule, t.ex. select.garage_charger), number för
    strömgräns (t.ex. number.garage_charger_current_limit) och switch för
    charge limiter. Limiter-switchen är INTE start/stopp och mappas aldrig
    som switch - start/stopp är lägesväljaren, som core växlar via
    entities.mode_select (house_config). Alternativtexterna läses ur
    entitetens egna options när HA rapporterar dem.
    """
    status = _pick_suffix(ents, "sensor", ["charging_status", "laddningsstatus", "status"])
    selects = [e for e in ents if e["e"].startswith("select.")]
    mode = next((e for e in selects
                 if {str(o).strip().lower() for o in (e.get("options") or [])} & {"on", "always_on", "på"}
                 and {str(o).strip().lower() for o in (e.get("options") or [])} & {"off", "always_off", "av"}),
                None) or _pick_suffix(ents, "select", ["charge_mode", "mode", "laddläge", "läge"])
    limit = _pick_suffix(ents, "number",
                         ["current_limit", "charge_current_limit", "strömgräns", "laddbegränsning"], {"A"})
    power = _pick_suffix(ents, "sensor", ["charging_power", "laddeffekt", "power", "effekt"], {"W", "kW"})
    if not status:
        return None
    out = {"status": status["e"]}
    if limit:
        out["current_limit"] = limit["e"]
    if power:
        out["power"] = power["e"]
    if not mode:
        return _preset("garo_wallbox", out,
                       "GARO via garo_wallbox: ingen lägesväljare (On/Off/Schedule) hittades, så "
                       "EnergyWizard kan läsa status/gräns men inte starta/stoppa. Charge limiter-"
                       "switchen är inte start/stopp och väljs medvetet inte. Entity Pro stöds inte "
                       "av garo_wallbox-integrationen.",
                       complete=False)
    options = [str(o) for o in (mode.get("options") or [])]
    out["mode_select"] = mode["e"]
    out["mode_on"] = next((o for o in options if o.strip().lower() in ("on", "always_on", "på")), "On")
    out["mode_off"] = next((o for o in options if o.strip().lower() in ("off", "always_off", "av")), "Off")
    missing = [label for key, label in (("current_limit", "strömgräns"), ("power", "laddeffekt"))
               if key not in out]
    note = ("GARO via garo_wallbox (lokalt): start/stopp växlar lägesväljaren On/Off och "
            "strömgränsen är number-entiteten. Charge limiter-switchen rörs inte. "
            + (f"Saknas i HA: {', '.join(missing)}. " if missing else "")
            + "Stäng av laddboxens eget schema så två styrningar inte slåss. "
              "Inte provad på riktig hårdvara - börja i skuggläge.")
    return _preset("garo_wallbox", out, note)


def _defa_charger_preset(ents):
    """DEFA Power/eRange via ha-defa-power (HACS, CloudCharge-moln).

    README lovar start/stopp, strömgräns (min 6 A, hård gräns), eco-läge och
    scheman, men namnger inga entiteter. Ur HA-forumet (integrations-
    författaren) är entitetsnycklarna charging_state och ampere kända.
    Eco-/schema-switchar är inte start/stopp: en laddningsswitch krävs med
    känt suffix, annars föreslås ingen styrning alls i stället för en
    gissning. Fasval går inte via integrationen (bara installatörsappen).
    """
    status = _pick_suffix(ents, "sensor",
                          ["charging_state", "laddningsstatus", "charging_status", "status"])
    if not status:
        return None
    out = {"status": status["e"]}
    limit = _pick_suffix(ents, "number",
                         ["ampere", "current_limit", "charging_current_limit",
                          "strömgräns", "max_laddström"], {"A"})
    power = _pick_suffix(ents, "sensor", ["charging_power", "laddeffekt", "power", "effekt"], {"W", "kW"})
    if limit:
        out["current_limit"] = limit["e"]
    if power:
        out["power"] = power["e"]
    switch = _pick_suffix(ents, "switch", ["charging", "laddning", "charge"])
    if not switch:
        return _preset("defa_power", out,
                       "DEFA via ha-defa-power (moln): status"
                       + (" och strömgräns" if limit else "")
                       + " hittades, men ingen laddningsswitch med känt namn - integrationens "
                         "dokumentation namnger inte entiteterna, och eco-/schema-switchar är inte "
                         "start/stopp, så EnergyWizard gissar inte. Ingen styrning föreslås förrän "
                         "start/stopp-entiteten är bekräftad på riktig box.",
                       complete=False)
    out["switch"] = switch["e"]
    missing = [label for key, label in (("current_limit", "strömgräns"), ("power", "laddeffekt"))
               if key not in out]
    note = ("DEFA via ha-defa-power (moln): strömgränsen har hård undre gräns 6 A och fasval "
            "går inte via integrationen. "
            + (f"Saknas i HA: {', '.join(missing)}. " if missing else "")
            + "Stäng av eco-läge/schema i DEFA-appen så två styrningar inte slåss. "
              "Inte provad på riktig hårdvara - börja i skuggläge.")
    return _preset("defa_power", out, note)


# Märke -> preset. Ordningen spelar roll: en GARO-enhet kan heta "Garo
# Wallbox" och ska aldrig träffa Wallbox-preseten. GARO/DEFA får aldrig
# falla tillbaka på generisk switch-gissning (charge limiter respektive
# eco-switch är inte start/stopp), så de returnerar ett ofullständigt
# preset med ärlig notis även när entiteter saknas.
_BRAND_CHARGER_PRESETS = (
    (re.compile(r"\bgaro\b", re.I), _garo_charger_preset, True),
    (re.compile(r"\bdefa\b", re.I), _defa_charger_preset, True),
    (re.compile(r"charge ?amps", re.I), _chargeamps_charger_preset, False),
    (re.compile(r"nex ?blue", re.I), _nexblue_charger_preset, False),
    (re.compile(r"\bwallbox\b", re.I), _wallbox_charger_preset, False),
)


def _brand_charger_preset(head, ents):
    """Namngivet laddbox-preset för märket, eller None (generisk väg gäller)."""
    candidate = _candidate(head)
    for brand_rx, preset_fn, no_fallback in _BRAND_CHARGER_PRESETS:
        if not _has(candidate, brand_rx):
            continue
        if preset_fn is _nexblue_charger_preset and _has(
                candidate, re.compile(r"\bzen\b|smart ?meter", re.I)) \
                and not _pick_suffix(ents, "sensor", ["charging_state"]):
            return {"name": "nexblue_zen", "entities": {}, "skip": True,
                    "note": "NexBlue Zen är en smartmätare, ingen laddbox.", "complete": False}
        preset = preset_fn(ents)
        if preset or not no_fallback:
            return preset
        return _preset(preset_fn.__name__.strip("_").replace("_charger_preset", ""), {},
                       "Laddboxen hittades men entiteterna räckte inte till ett säkert "
                       "styrförslag, och EnergyWizard gissar inte vilken switch som är "
                       "start/stopp. Kontrollera integrationen i Home Assistant.",
                       complete=False)
    # Fox A-series har egen väg nedan (Foxcloud-notis + OCPP/Modbus, #1029):
    # generiska presetet får aldrig skriva över den ärliga Fox-notisen.
    if _has(candidate, FOX_MAKER):
        return None
    # Generisk HA-väg för övriga märken (Alfen, KEBA, Mennekes, ABB, CTEK,
    # zappi, Tesla Wall Connector, EVBox, Hypervolt, Ohme, Wattpilot m.fl.):
    # status + säker switch/lägesväljare + strömgräns, skuggläge först.
    # Eco/limiter/RFID/schema-switchar väljs aldrig som start/stopp.
    return brand_control.generic_charger_preset(ents, str(head.get("m") or ""))


# HA kan läsa de här märkena men inte styra batteriet. Guiden namnger FTW-drivrutinen
# och väljer den inte själv: användaren fyller i IP, och styrning förblir av.
_FTW_WHEN_HA_CANNOT_CONTROL = (
    (re.compile(r"deye|sunsynk", re.I), "deye", True),
    (re.compile(r"sigenergy|sigenstor", re.I), "sigenergy", True),
    (re.compile(r"solinteg", re.I), "solinteg", True),
    (re.compile(r"pixii", re.I), "pixii", False),
)


def ftw_control_suggestion(battery, solar):
    """Drivrutin att nämna i guiden, eller None när HA redan kan styra.

    Returnerar driver, om den också läser sol, och en notis. Ingen config skrivs här.
    """
    if (battery or {}).get("control_preset") or ((battery or {}).get("generic_suggestion") or {}).get("modes"):
        return None
    parts = []
    for obj in (battery, solar):
        if not isinstance(obj, dict):
            continue
        for key in ("maker", "device_name", "soc_entity", "power_entity", "pv_power_entity"):
            if obj.get(key):
                parts.append(str(obj[key]))
    blob = " ".join(parts)
    folder = os.path.join(os.path.dirname(__file__), "ftw_drivers")
    for rx, driver, also_solar in _FTW_WHEN_HA_CANNOT_CONTROL:
        if not rx.search(blob):
            continue
        if not re.fullmatch(r"[a-z0-9_]{1,40}", driver) or not os.path.isfile(os.path.join(folder, driver + ".lua")):
            return None
        return {"driver": driver, "battery": True, "solar": also_solar, "note": (
            f"Home Assistant kan läsa den här enheten men inte styra batteriet. "
            f"Välj FTW-drivrutinen {driver} nedan och fyll i IP-adressen om EnergyWizard ska läsa den direkt. "
            f"Styrning är av tills du kryssar i den. Drivrutinen är inte provad på riktig hårdvara, så börja i skuggläge.")}
    return None


def _entity_power_w(e) -> float | None:
    """Aktuell effekt i W ur en entitets state (kW räknas om), annars None."""
    try:
        v = float(str((e or {}).get("st")).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return round(v * 1000 if (e or {}).get("u") == "kW" else v)


def discover_house(entities: list[dict] | None = None) -> dict:
    """Returnerar kandidater per EnergyWizard-kategori. `entities` kan skickas
    in (t.ex. i tester mot ett syntetiskt svar) - annars hämtas de live."""
    if entities is None:
        entities = read_all_entities()
    # EnergyWizards egna publicerade entiteter (sensor.smartbox_*, sensor.energywizard_*) är vår utdata och aldrig en källa.
    # Förut valdes sensor.smartbox_effekt_spa som spabadets effektsensor, och värdet matades tillbaka in (#570).
    entities = [e for e in entities if not spa_entities.is_own(e.get("e") or "")]

    by_device: dict[str, list[dict]] = {}
    for e in entities:
        if e.get("d"):
            by_device.setdefault(e["d"], []).append(e)

    # --- Bilar: enhet med battery-% + (device_tracker eller känt bilmärke) ---
    cars = []
    car_device_ids = set()
    for device_id, ents in by_device.items():
        battery = _car_soc_sensor(ents)
        if not battery:
            continue
        maker = ents[0].get("m") or ""
        model = ents[0].get("mo") or ""
        dname = ents[0].get("dn") or ""
        if (_has(maker, PHONE_MAKERS) or _has(maker, NOT_CAR_OR_HOME_BATTERY)
                or _has(model, NOT_CAR_OR_HOME_BATTERY) or _has(dname, NOT_CAR_OR_HOME_BATTERY)):
            continue
        tracker = next((x for x in ents if x["e"].startswith("device_tracker.")), None)
        stationary = tracker is None and any(_has(f"{x.get('n') or ''} {x.get('dn') or ''} {x.get('mo') or ''}", STATIONARY_BATTERY)
                                             for x in ents)
        # #1029: märket kan finnas bara i entitets-id/namn (Zeekr: sensor.zeekr_<vin>_battery_level,
        # tom tillverkare/modell). Kräv då också bilbevis (räckvidd/plugged/laddning) så en
        # batteriprocent på en namngiven pryl inte blir en bil.
        entity_blob = " ".join(f"{x['e'].replace('_', ' ')} {x.get('n') or ''}" for x in ents)
        # Telefon/dator/SmartShunt föreslås aldrig som bil, inte ens
        # med tracker + laddningsgivare (HA-appen ger båda). Ett
        # riktigt bilmärke vinner alltid.
        if _has(f"{maker} {model} {dname} {entity_blob}", NOT_CAR_THING) \
                and not _has(maker, CAR_MAKER_START) \
                and not _has(entity_blob, CAR_ENTITY_BRAND):
            continue
        entity_brand = _has(entity_blob, CAR_ENTITY_BRAND)
        car_brand = _has(maker, CAR_MAKER_START) or _has(model, CAR_MODEL_START)
        car_sensors = any(_has(x.get("n"), CAR_EVIDENCE) or _has(x["e"].replace("_", " "), CAR_EVIDENCE)
                          for x in ents)
        is_car = not stationary and (car_brand or (entity_brand and car_sensors)
                                     or (tracker is not None and car_sensors))
        if not is_car:
            continue
        plugged = next((x for x in ents if x["e"].startswith("binary_sensor.") and (x.get("dc") == "plug"
                        or _has(x.get("n"), re.compile(r"plugged|ansluten", re.I))
                        or re.search(r"plugged|charge.?port", x["e"], re.I))), None)
        climate = next((x for x in ents if x["e"].startswith("climate.")), None)
        charge_limit = next((x for x in ents if x["e"].startswith("number.")
                             and x.get("u") == "%"
                             and _has(f"{x['e'].replace('_', ' ')} {x.get('n') or ''}",
                                      re.compile(r"charge limit|charging limit|laddgräns|target soc|charge target", re.I))), None)
        driver = "nissan" if _has(maker, re.compile("nissan", re.I)) else "tesla" if _has(maker, re.compile("tesla", re.I)) else "generic_ev"
        car_device_ids.add(device_id)
        # #983: föreslå bara laddnivåsensorer som lever (inte 0/unknown), och
        # aldrig 60 kWh som standard för en laddhybrid. Känd modell får rätt
        # förslag (Kia Optima SW PHEV = 11,26 kWh, samma siffra som ?-hjälpen);
        # okänd modell lämnas tom så användaren fyller i själv.
        cands = _car_soc_candidates(ents, live_only=True)
        blob = f"{maker} {model} {dname} {entity_blob}"
        kwh_suggestion = 11.26 if re.search(r"optima", blob, re.I) and re.search(r"phev|plug.?in", blob, re.I) else None
        # #1029 Zeekr 7X: Long Range/Privilege/Performance/AWD = 100 kWh nominellt (~95 användbart),
        # Core = 75 kWh (~71 användbart). Bara "7X" utan utförande ger inget förslag - användaren
        # bekräftar alltid siffran, den skrivs aldrig tyst.
        if re.search(r"zeekr", blob, re.I) and re.search(r"\b7 ?x\b", blob, re.I):
            if re.search(r"long range|\blr\b|privilege|performance|\bawd\b", blob, re.I):
                kwh_suggestion = 95.0
            elif re.search(r"\bcore\b", blob, re.I):
                kwh_suggestion = 71.0
        cars.append({
            "device_name": ents[0].get("dn") or maker, "maker": maker or None,
            "model": model or None, "battery_kwh_suggestion": kwh_suggestion,
            "soc_entity": cands[0]["e"] if cands else None,
            # Levande laddnivå följer med så skanningskortet visar värdet
            # ("25 %") i stället för "inget värde ännu" (Pavan/Zeekr).
            "soc_state": _soc_option(cands[0])["state"] if cands else None,
            "soc_candidates": [_soc_option(x) for x in cands],
            "plugged_in_entity": plugged["e"] if plugged else None,
            "climate_entity": climate["e"] if climate else None,
            "charge_limit_entity": charge_limit["e"] if charge_limit else None,
            "driver": driver, "driver_known": driver in CAR_DRIVER_REGISTRY,
        })

    # --- Sol: power-sensor som matchar SOLAR och/eller en känd växelriktartillverkare ---
    power = [e for e in entities if e["e"].startswith("sensor.") and e.get("dc") == "power"]
    # Elmätarnas "production"/"produktion" (Tibber Pulse, HomeWizard P1, Husdata ...) är exporten till nätet, inte solen
    # (telemetri 2026-11-07: solar:generic_number@Tibber#Price Sensor). Bara givare från en växelriktartillverkare
    # får komma från en sådan enhet.
    _meter_dev = re.compile(r"tibber|homewizard|husdata|easee equalizer|\bp1\b|\bhan\b|kaifa|aidon|kamstrup|landis", re.I)
    power_sol = [e for e in power
                 if not _has(_candidate(e) + " " + (e.get("e") or ""), FORECAST_SERVICES)
                 and not (_has(_candidate(e), _meter_dev) and not _has(_candidate(e), INVERTER_MAKERS))
                 and not _NOT_PV.search(_measurement_name(e))
                 and (_has(e.get("n"), SOLAR) or _PV_INPUT.search(_measurement_name(e))
                      or _has(_candidate(e), INVERTER_MAKERS))]
    # En egen summasensor (sensor.solceller_total_effekt på odlan) plus varje
    # växelriktares total dubbelräknar om förslaget sparas — summasensorn ensam räcker.
    _sum_sensors = [e for e in power_sol if re.search(r"solceller.*(total|summa)|total.*solceller", e.get("e") or "", re.I)]
    if _sum_sensors and len(power_sol) > len(_sum_sensors):
        power_sol = _sum_sensors[:1]
    # Growatt hos Anton: varje anläggning har BÅDE en totalenhet
    # (sensor.hus_total_uteffekt) och växelriktarens egen enhet
    # (sensor.pzl0chp0nf_uteffekt) med samma uteffekt. De är olika
    # HA-enheter, så en-per-enhet-valet tog alla fyra och förslaget
    # dubbelräknade solen. Finns totaler av samma mätning är de ensamma
    # sanningen; komponenterna under dem tas bort.
    _totals = [e for e in power_sol if re.search(r"_total_(uteffekt|output|power)$", e.get("e") or "", re.I)]
    if _totals:
        _suffixes = {re.search(r"_total_(\w+)$", e["e"], re.I).group(1).lower() for e in _totals}
        power_sol = [e for e in power_sol if e in _totals or not any(
            re.search(rf"_{s}$", e.get("e") or "", re.I) for s in _suffixes)]
    solar_e = max(power_sol, key=_solar_rank, default=None)
    solar = None
    if solar_e:
        selected = _pv_power_selection(power_sol)
        solar_e = max(selected, key=_solar_rank)
        power_ids = [e["e"] for e in selected]
        multi = len(power_ids) > 1
        today_rows = []
        seen_today = set()
        for src in selected:
            row = _today_energy(entities, src.get("d"))
            if row and row["e"] not in seen_today:
                seen_today.add(row["e"])
                today_rows.append(row)
        if not today_rows and _sum_sensors:
            # Summasensorn för effekt har en syster för idag
            # (sensor.solceller_idag): den ensam, aldrig plus varje
            # anläggnings idag-sensor (dubbelräkning igen).
            _today_sum = [e for e in entities if e["e"].startswith("sensor.")
                          and e.get("u") in ("kWh", "Wh")
                          and re.search(r"solceller.*(idag|today)", e["e"], re.I)]
            today_rows = _today_sum[:1]
        today_rows.sort(key=lambda e: e["e"])
        today_ids = [e["e"] for e in today_rows]
        today_kwh = today_rows[0] if len(today_rows) == 1 else None
        brand = next((b for b in _SOLAR_BRAND_TO_DRIVER if _has(_candidate(solar_e), re.compile(b, re.I))), None)
        driver = _SOLAR_BRAND_TO_DRIVER.get(brand)
        if multi:
            # Märkesdrivrutinen läser en växelriktare. Flera stycken summeras av den generiska.
            driver = None
        if driver == "solaredge" and not any(e["e"] == _SOLAREDGE_LEGACY_LIMIT for e in entities):
            # Den handbyggda SolarEdge-drivrutinen pekar på entitetsnamn från en äldre HACS-integration.
            # Utan dem: den officiella solaredge_modbus (HA 2026.10+) har "Active power limit" i % på
            # växelriktarens enhet - den generiska drivrutinen nedan räcker och följer entiteterna som finns.
            driver = None
        _solar_w = [_entity_power_w(e) for e in selected]
        solar = {
            "pv_power_entity": ", ".join(power_ids) if multi else power_ids[0],
            "today_kwh_entity": (", ".join(today_ids) if len(today_ids) > 1 else today_ids[0]) if today_ids else None,
            # Bocholtz 2026-12-24: godkänn-kortet läser name/maker/power_w;
            # utan dem blev enheten osynlig/osäker trots att den hittats.
            "name": solar_e.get("dn") or solar_e.get("n"),
            "maker": solar_e.get("m"), "driver": driver, "driver_known": driver in SOLAR_DRIVER_REGISTRY,
            "power_w": (sum(w for w in _solar_w if w is not None)
                        if any(w is not None for w in _solar_w) else None),
        }
        if multi:
            solar["note"] = "Flera växelriktare: effekten summeras. En växelriktares strängar tas inte med när den har en egen solgivare."
        if driver is None:
            # Känt märke saknas, men finns en number-entitet för exportgräns på samma
            # enhet kan grundläggande strypning ändå fungera via GenericNumberSolarDriver.
            # Bara en gräns i PROCENT: GenericNumberSolarDriver skriver 0-100 %. En gräns i watt
            # (t.ex. Sungrow-Modbus "Export power limit", Huawei "maximum feed grid power") skulle
            # annars få värdet 0-100 och strypa exporten till ~100 W.
            suggested = {"pv_power_w": power_ids if multi else power_ids[0]}
            if multi:
                suggested["sum_inverters"] = True
            # En växelriktare: MPPT-moduler summeras när det inte finns en hel solgivare (#139).
            # Flera växelriktare: en givare var, aldrig sträng + total på samma enhet.
            if len(today_ids) > 1:
                suggested["today_kwh"] = today_ids
            elif today_kwh:
                suggested["today_kwh"] = today_kwh["e"]
            # Exportgräns + switch (#1050): paras per växelriktare - samma HA-enhet,
            # eller samma suffix i namnet (mkaiser-kopior saknar enhet: "Export power
            # limit inv 2" hör till solgivaren "inv 2", aldrig till master). Förr
            # föreslogs varken switch eller någon gräns alls vid flera växelriktare,
            # och sol från slave kunde paras med masters gräns. Listor bara när ALLA
            # växelriktare har samma form (% eller W) - en delvis strypt anläggning
            # föreslås aldrig. Äkta master/slave: masters gräns ensam styr båda.
            _suffix_key = _entity_suffix_key

            def _paired(pv, domain, units, pattern):
                cands = [e for e in entities if e["e"].startswith(domain + ".")
                         and e.get("u") in units
                         and _has(e.get("n"), re.compile(pattern, re.I))]
                same_dev = [e for e in cands if pv.get("d") and e.get("d") == pv.get("d")]
                if same_dev:
                    return same_dev[0]
                key = _suffix_key(pv)
                same_key = [e for e in cands if key and _suffix_key(e) == key]
                if len(same_key) == 1:
                    return same_key[0]
                if not multi and len(cands) == 1 and _has(cands[0].get("n"),
                                                          re.compile(r"^export power limit", re.I)):
                    return cands[0]      # mkaiser utan enhet, enda gränsen i huset
                return None

            pcts = [_paired(pv, "number", ("%",), r"export|limit|gräns|power.?limit") for pv in selected]
            watts = [_paired(pv, "number", ("W",), r"export|feed|gräns|power.?limit") for pv in selected]
            switches = [_paired(pv, "switch", (None,), r"export.*limit|limit.*export") for pv in selected]
            if all(pcts):
                suggested["export_limit_pct"] = [e["e"] for e in pcts] if multi else pcts[0]["e"]
            elif all(watts):
                # Gräns i WATT: drivrutinen räknar om procent mot entitetens max.
                suggested["export_limit_w"] = [e["e"] for e in watts] if multi else watts[0]["e"]
            elif multi:
                # Master/slave: bara master har gräns (och switch) - den styr båda.
                master_limits = [e for e in entities if e["e"].startswith("number.")
                                 and e.get("u") in ("%", "W") and _suffix_key(e) == "master"
                                 and _has(e.get("n"), re.compile(r"export|feed|gräns|power.?limit", re.I))]
                if len(master_limits) == 1 and any(_suffix_key(pv) == "slave" for pv in selected):
                    form = "export_limit_pct" if master_limits[0].get("u") == "%" else "export_limit_w"
                    suggested[form] = master_limits[0]["e"]
                    solar["topology"] = "master_slave"
                    msw = [e for e in entities if e["e"].startswith("switch.")
                           and _suffix_key(e) == "master"
                           and _has(e.get("n"), re.compile(r"export.*limit|limit.*export", re.I))]
                    if len(msw) == 1:
                        suggested["export_limit_switch"] = msw[0]["e"]
            if ("export_limit_pct" in suggested or "export_limit_w" in suggested) \
                    and "export_limit_switch" not in suggested and all(switches):
                # Switch som måste vara på för att gränsen ska gälla (Sungrow).
                suggested["export_limit_switch"] = ([e["e"] for e in switches]
                                                    if multi else switches[0]["e"])
            if not multi and _has(_candidate(solar_e), re.compile("huawei", re.I)) and solar_e.get("d"):
                # wlcrs/huawei_solar: exportgränsen styrs via integrationens tjänster mot
                # växelriktarens enhet (drivers/solar_huawei.py), inte via en entitet.
                suggested = {k: v for k, v in suggested.items() if k in ("pv_power_w", "today_kwh")}
                suggested["device_id"] = solar_e["d"]
                solar["generic_suggestion"] = {"driver": "huawei_solar", "entities": suggested}
            else:
                solar["generic_suggestion"] = {"driver": "generic_number", "entities": suggested}

    # --- Elmätare/nätimport: Pulse, smartmätare, eller BÅDA samtidigt (inte
    # antingen-eller) - alla matchande power-sensorer listas, inte bara den första.
    grid_meters = []
    # Delsensorer på samma mätare (t.ex. HomeWizard P1: "Power phase 1", "Battery group power", "Average demand")
    # är inte husets nettoeffekt - förut kunde den första av dem väljas.
    not_total = re.compile(r"phase|fas\b|l[123]\b|battery|batteri|production|produktion|reactive|apparent|average|peak|demand|target|charging|charger|wallbox|currently returned|teruglevering", re.I)
    # Emaldo (ha-emaldo): "Grid power" är nätet (+ = import, README), "Consumption" och "...load power" är husets last, inte nätet.
    emaldo_grid = re.compile(r"(^|\.)power_store_grid_power$", re.I)
    emaldo_load = re.compile(r"(^|\.)power_store_(consumption|additional_load_power|other_load_power)$", re.I)
    for e in power:
        if _has(e["e"], emaldo_load) or _has(_candidate(e) + " " + (e.get("e") or ""), FORECAST_SERVICES):
            continue
        if e is solar_e or not (_has(_candidate(e) + " " + (e.get("n") or ""), GRID) or _has(e["e"], emaldo_grid)) \
                or (_has(e.get("n"), not_total) and not _has(e["e"], emaldo_grid)):
            continue
        kind = "pulse" if _has(_candidate(e), re.compile("tibber", re.I)) else "smartmätare"
        grid_meters.append({"power_entity": e["e"], "name": e.get("dn") or e.get("n"),
                            "maker": e.get("m"), "kind": kind,
                            "power_w": _entity_power_w(e)})
    # Huvudmätaren för solöverskott/säkring: Pulse först, sedan givare som uttryckligen
    # heter grid/nät/net/import (Foxcloud: "Grid Consumption Power", #1029) före
    # generiska consumption-givare som kan vara husets last.
    grid_meters.sort(key=lambda g: (0 if g["kind"] == "pulse" else
                                    1 if re.search(r"grid|nät|net|import", g["power_entity"], re.I) else 2))
    # ESPHome p1reader exposes total and per-phase active import/export sensors.
    # Match upstream names (also with a device prefix), keeping phases separate
    # from totals/reactive power and never joining different physical meters.
    p1 = None
    for candidate in power:
        dev = candidate.get("d")
        if not dev:
            continue
        same_device = [e for e in entities if e.get("d") == dev and e["e"].startswith("sensor.")]

        def unique(suffix, units):
            matches = [e["e"] for e in same_device if e.get("u") in units
                       and re.search(rf"(?:^|[_.]){suffix}$", e["e"], re.I)]
            return matches[0] if len(matches) == 1 else None

        imp = unique("momentary_active_import", {"W", "kW"})
        exp = unique("momentary_active_export", {"W", "kW"})
        phases = {}
        for ph in (1, 2, 3):
            for direction in ("import", "export"):
                entity = unique(rf"momentary_active_{direction}_phase_{ph}", {"W", "kW"})
                if entity:
                    phases[f"{direction}_l{ph}_w"] = entity
        if (imp and exp) or len(phases) == 6:
            p1 = {"import_w": imp, "export_w": exp} if imp and exp else {}
            p1.update(phases)
            for ph in (1, 2, 3):
                cur = unique(rf"current_phase_{ph}", {"A"})
                if cur:
                    p1[f"current_l{ph}"] = cur
            break
    # DSMR (NL P1): köp och sälj är två sensorer, ingen av dem är netto.
    # Parets import blir grid_meter-kandidat (funnel/godkänn-kortet ser
    # mätaren) och power_meter bär båda så tecknet blir rätt.
    dsmr = None
    _delivered = next((e for e in power if re.search(
        r"currently[_ ]delivered|huidig[_ ]verbruik", e["e"] + " " + (e.get("n") or ""), re.I)), None)
    _returned = next((e for e in power if re.search(
        r"currently[_ ]returned|teruglevering", e["e"] + " " + (e.get("n") or ""), re.I)), None)
    if _delivered and _returned and _delivered is not _returned:
        dsmr = {"import_w": _delivered["e"], "export_w": _returned["e"]}
        if not any(g["power_entity"] == _delivered["e"] for g in grid_meters):
            grid_meters.append({"power_entity": _delivered["e"],
                                "name": _delivered.get("dn") or _delivered.get("n"),
                                "maker": _delivered.get("m"), "kind": "smartmätare",
                                "power_w": _entity_power_w(_delivered)})
    if not grid_meters:
        # Samma förslag som mätareditorn (#974) skulle ge: skanningen får
        # aldrig vara tyst om en mätare editorn rekommenderar. Bara
        # nätmätar-källor (pulse/p1/grid, rank <= 2) - en vanlig
        # effektplugg eller laddboxens mätare föreslås aldrig här.
        try:
            import meter_choice
            _cands = [{"entity": e["e"], "name": e.get("n") or e["e"],
                       "state_class": e.get("sc"), "unit": e.get("u"),
                       "maker": f"{e.get('m') or ''} {e.get('dn') or ''}"}
                      for e in power if e is not solar_e
                      and not _has(e.get("n"), not_total)]
            _rec = meter_choice.recommend_main(_cands)
            if _rec and _rec.get("rank", 9) <= 2:
                _e = next(e for e in power if e["e"] == _rec["entity"])
                grid_meters.append({"power_entity": _e["e"],
                                    "name": _e.get("dn") or _e.get("n"),
                                    "maker": _e.get("m"), "kind": "smartmätare",
                                    "power_w": _entity_power_w(_e)})
        except Exception:
            pass
    from homeassistant import detect_tibber_pulse
    pulse = detect_tibber_pulse([e["e"] for e in entities])
    if pulse:
        power_meter = {"driver": "tibber_pulse", "entities": pulse}
    elif p1:
        power_meter = {"driver": "power_w", "entities": p1}
    elif dsmr:
        power_meter = {"driver": "power_w", "entities": dsmr}
    elif grid_meters:
        power_meter = {"driver": "power_w", "entities": {"power_w": grid_meters[0]["power_entity"]}}
        # Strömmen per fas på samma mätare (HomeWizard P1/kWh-mätare: "Current phase 1-3", avstängda som standard
        # i HA) ger säkringsskyddet riktiga ampere. HomeWizard: effekten är + vid köp, - vid export (som vi vill).
        dev = next((e.get("d") for e in entities if e["e"] == grid_meters[0]["power_entity"]), None)
        for ph in (1, 2, 3):
            cur = next((e for e in entities if dev and e.get("d") == dev and e["e"].startswith("sensor.") and e.get("u") == "A"
                        and _has(e.get("n"), re.compile(rf"(current|ström).*(phase|fas|l) ?{ph}\b", re.I))), None)
            if cur:
                power_meter["entities"][f"current_l{ph}"] = cur["e"]
    else:
        power_meter = None

    # #888: UI:t ska säga rakt ut vad säkringsskyddet får. En Pulse kan hittas på
    # köp/sälj-effekten även när spänning/ström per fas är avstängda i HA; då är
    # fasdata saknad, inte bara osynlig i kryssrutans text.
    _pm_entities = (power_meter or {}).get("entities") or {}
    _current_entities = [_pm_entities.get(f"current_l{ph}") for ph in (1, 2, 3)]
    meter_phase_status = {
        "pulse_detected": bool(
            (power_meter or {}).get("driver") == "tibber_pulse"
            or any(g.get("kind") == "pulse" for g in grid_meters)
            or any("tibber_pulse" in e["e"] or "pulse" in str(e.get("dn") or "").lower()
                   for e in entities)),
        "phase_data_found": all(_current_entities),
        "current_entities": [e for e in _current_entities if e],
        "missing_current_phases": [ph for ph, e in enumerate(_current_entities, 1) if not e],
    }

    # --- Värmepump: enhet vars tillverkare/modell/namn matchar HEATPUMP ---
    heat_pump = None
    # Thermia via ThermIQ (thermiq/thermiq_mqtt-ha): entity_id "sensor.thermiq_mqtt_<id>_outdoor_t" m.fl. Känns igen
    # på namnet (integrationen sätter entity_id själv), oavsett enhet - drivers/heatpump_thermiq.py.
    _tiq = next((m.group(1) for m in (re.fullmatch(r"sensor\.(thermiq_mqtt_[a-z0-9_]+?)_outdoor_t", e["e"])
                                       for e in entities) if m), None)
    if _tiq:
        heat_pump = {"device_name": "Thermia (ThermIQ)", "maker": "ThermIQ", "driver": "thermiq",
                     "driver_known": True, "prefix": _tiq,
                     "entity_count": sum(1 for e in entities if f".{_tiq}_" in e["e"]),
                     "note": "Läser och styr via ThermIQ:s HA-integration. Ej verifierad mot en riktig pump - kör i skuggläge först."}
    for device_id, ents in ([] if heat_pump else by_device.items()):
        head = ents[0]
        # #158: en värmepump har temperaturgivare eller en climate-entitet. Nätverksskannrar (t.ex. NetAlertX) gör en
        # "enhet" per pryl i nätverket döpt efter nätverkskortets tillverkare ("Nibe") - den är ingen värmepump.
        if not any(_is_temperature(x) or x["e"].startswith(("climate.", "water_heater.")) for x in ents):
            continue
        # #198/#221: these HA climate controllers have manufacturer metadata rather
        # than a heat-pump brand in the device name. Require climate: these makers
        # also expose fans, air-quality sensors and other non-heating devices.
        known_climate = (_has(head.get("m"), re.compile(r"^(midea|innova|sensibo)\b", re.I))
                         and any(x["e"].startswith("climate.") for x in ents))
        if _has(_candidate(head), HEATPUMP) or known_climate:
            # #1047/#1048 före allt annat: modellen kan stå i modell/namn eller
            # bara i entitets-id:n. Genesis (Sigrin/Calibra/Atlas) är aldrig
            # Husdata, Qvantum är aldrig NIBE-BT eller generic_climate.
            _dev_blob = _candidate(head) + " " + " ".join(_e_blob(x) for x in ents)
            _preset = None
            if _QVANTUM.search(_dev_blob):
                _preset = ("qvantum_qe6", _qvantum_entities(ents),
                           "Qvantum-preset (overifierad): BT2 är innetemperatur, room_temp_external "
                           "kopplas aldrig som börvärde, varmvatten via water_heater kan bara sätta "
                           "stopp. Skuggläge tills du bekräftar aktiv styrning.")
            elif _THERMIA_GENESIS.search(_dev_blob):
                _preset = ("thermia_sigrin", _sigrin_entities(ents),
                           "Thermia Sigrin-preset (overifierad, Genesis-plattformen - aldrig Husdata): "
                           "komfortratt/climate som rumsbörvärde (kalibrera med target_offset_c/"
                           "wheel_normal), varmvattnets start/stopp, läget Smart/Extra/Off byts aldrig. "
                           "Skuggläge tills du bekräftar aktiv styrning.")
            brand = next((b for b in _HEATPUMP_BRAND_TO_DRIVER if _has(_candidate(head), re.compile(b, re.I))), None)
            driver = None if _preset else _HEATPUMP_BRAND_TO_DRIVER.get(brand)
            _hp_power = next((e for e in ents if e.get("dc") == "power"
                              and _entity_power_w(e) is not None), None)
            heat_pump = {
                "device_name": head.get("dn") or head.get("m"), "maker": head.get("m"),
                "name": head.get("dn") or head.get("m"),
                "power_w": _entity_power_w(_hp_power) if _hp_power else None,
                "driver": driver, "driver_known": driver in HEAT_PUMP_DRIVER_REGISTRY,
                "entity_count": len(ents),
            }
            if _preset:
                heat_pump.update({"driver": "ha_entities", "driver_known": True,
                                  "entities": _preset[1], "preset": _preset[0], "unverified": True,
                                  "note": f"{heat_pump['device_name']} via Home Assistant ({len(ents)} entiteter). "
                                          f"Läser {', '.join(sorted(_preset[1])) or 'inga kända entiteter'}. {_preset[2]}"})
                break
            bt = _nibe_bt_entities(ents, require_temps=False) if driver is None else {}
            if bt:
                # NIBE via HA-integration (myUplink, nibe_heatpump): läses via entiteterna, #158
                heat_pump.update({"driver": "ha_entities", "driver_known": True, "entities": bt,
                                  "preset": "nibe_f730", "unverified": True,
                                  "note": f"{heat_pump['device_name']} via Home Assistant ({len(ents)} entiteter). Läser "
                                          f"{', '.join(sorted(bt))}. " + _nibe_control_note(bt)})
            elif driver is None:
                preset = _heatpump_preset_for(head)
                if preset:
                    # Namngiven preset (CTC/Daikin/Mitsubishi): märkets givare kopplas
                    # namngivet, men styrningen är generisk climate och overifierad -
                    # förslaget kräver fortfarande användarens kryss, och preset +
                    # unverified följer med till house_config (skuggläge först).
                    mapped = _heatpump_preset_entities(ents)
                    heat_pump.update({"preset": preset["preset"], "unverified": True,
                                      "preset_name_sv": preset["name_sv"],
                                      "preset_name_en": preset["name_en"],
                                      "note": preset["note_sv"], "note_en": preset["note_en"]})
                    if mapped.get("climate"):
                        heat_pump["generic_suggestion"] = {
                            "driver": "generic_climate", "preset": preset["preset"],
                            "unverified": True, "entities": mapped}
                    else:
                        heat_pump["entities"] = mapped
                        heat_pump["note"] += (" Ingen climate-entitet för rumsbörvärdet hittades på enheten, "
                                               "så ingen styrning föreslås – bara givarna ovan läses.")
                        heat_pump["note_en"] += (" No climate entity for the room setpoint was found on the "
                                                  "device, so no control is suggested – only the sensors above are read.")
                elif brand_control.sg_ready_preset(ents):
                    sg = brand_control.sg_ready_preset(ents)
                    heat_pump.update({"driver": "sg_ready", "driver_known": True,
                                      "entities": sg["entities"], "modes": sg["modes"],
                                      "preset": "sg_ready", "unverified": True,
                                      "note": sg["note"]})
                else:
                    # Känt märke saknas, men finns en climate-entitet kan grundläggande
                    # prisstyrning ändå fungera via GenericClimateHeatPumpDriver - föreslå
                    # det istället för en ren återvändsgränd.
                    climate_e = next((e for e in ents if e["e"].startswith("climate.")), None)
                    if climate_e:
                        heat_pump["generic_suggestion"] = {"driver": "generic_climate", "entities": {"climate": climate_e["e"]}}
            break
    if heat_pump is None:
        # #1047/#1048: Qvantum/Sigrin-entiteter utan avslöjande enhet fångas på
        # namnet FÖRE NIBE:s BT-mappning - BT2 betyder olika saker på dem.
        for _rx, _preset_name, _mapper, _label in (
                (_QVANTUM, "qvantum_qe6", _qvantum_entities, "Qvantum"),
                (re.compile(r"sigrin|calibra|thermia.*(genesis|atlas)|(genesis|atlas).*thermia", re.I),
                 "thermia_sigrin", _sigrin_entities, "Thermia Sigrin")):
            _brand_ents = [x for x in entities if _rx.search(f"{_candidate(x)} {_e_blob(x)}")]
            if _brand_ents:
                _mapped = _mapper(_brand_ents)
                heat_pump = {"device_name": f"{_label} (Home Assistant)", "maker": _label.split()[0],
                             "driver": "ha_entities", "driver_known": True, "entities": _mapped,
                             "entity_count": len(_brand_ents), "preset": _preset_name, "unverified": True,
                             "note": f"{_label} via Home Assistant. Läser {', '.join(sorted(_mapped)) or 'inga kända entiteter'}. "
                                     "Overifierad preset: skuggläge tills du bekräftar aktiv styrning."}
                break
    if heat_pump is None:
        # #162: NIBE-entiteterna kan ligga på en enhet vars namn/tillverkare inte avslöjar en värmepump - leta givarkoder
        # och myUplink-parameternummer bland ALLA temperaturgivare innan vi ger upp
        bt = _nibe_bt_entities([x for x in entities if _is_temperature(x)
                                or x["e"].startswith(("number.", "select.", "climate.", "water_heater."))
                                or re.search(r"kompressor|compressor", f"{x.get('n') or ''} {x['e']}", re.I)])
        if bt:
            heat_pump = {"device_name": "NIBE (Home Assistant)", "maker": "NIBE", "driver": "ha_entities",
                         "driver_known": True, "entities": bt, "entity_count": len(bt),
                         "preset": "nibe_f730", "unverified": True,
                         "note": f"NIBE via Home Assistant. Läser {', '.join(sorted(bt))}. "
                                 + _nibe_control_note(bt)}
    if heat_pump is None:
        # #600: Ohmigo / OhmOnWiFi / falsk utetemperatur i Home Assistant (number.* eller input_number.*)
        ohm_re = re.compile(r"ohmigo|ohmonwifi|fake[ _-]?outdoor", re.I)
        ohm_e = next(
            (x for x in entities if x["e"].startswith(("number.", "input_number.")) and _has(_candidate(x), ohm_re)),
            None,
        )
        if ohm_e:
            out_e = next((x for x in entities if x["e"].startswith("sensor.") and _is_temperature(x)
                          and _has(_candidate(x), re.compile(r"outdoor|utetemp|utomhus|outside", re.I))), None)
            ohm_ents = {"fake_outdoor_temp": ohm_e["e"]}
            if out_e:
                ohm_ents["outdoor_temp"] = out_e["e"]
            heat_pump = {
                "device_name": ohm_e.get("dn") or ohm_e.get("n") or "Ohmigo (Home Assistant)",
                "maker": ohm_e.get("m") or "Ohmigo",
                "driver": "ohmigo",
                "driver_known": True,
                "entities": ohm_ents,
                "entity_count": len(ohm_ents),
                "note": f"Ohmigo / falsk utetemperatur via Home Assistant ({ohm_e['e']}). Styr värmepumpen via utegivaringången med inbyggt elpatron-skydd.",
            }
    if heat_pump is None:
        # HA-skanningen gav inget, men pumpen kan redan prata Modbus DIREKT med smartbox
        # (husets PUMP_IP, går aldrig via HA) - kolla om den faktiskt svarar innan vi ger
        # upp, istället för att visa en onödig återvändsgränd.
        heat_pump = _check_configured_heat_pump()

    # --- Spa: climate/water_heater-entitet, eller enhet, som matchar SPA ---
    spa = None

    def _spa_blob(e):
        # entity_id räknas med: BWA döper ofta entiteten bwa_* medan visningsnamnet är "Hot Tub".
        return f"{_candidate(e)} {e.get('e') or ''}"

    spa_e = next((e for e in entities if (e["e"].startswith("climate.") or e["e"].startswith("water_heater.")) and _has(_spa_blob(e), SPA)), None)
    if spa_e:
        brand = next((b for b in _SPA_BRAND_TO_DRIVER if _has(_spa_blob(spa_e), re.compile(b, re.I))), None)
        power_e = next((e for e in entities if e["e"].startswith("sensor.") and e.get("dc") == "power" and _has(e.get("n"), SPA)), None)
        driver = _SPA_BRAND_TO_DRIVER.get(brand)
        spa = {
            "current_temp_entity": spa_e["e"], "power_entity": power_e["e"] if power_e else None,
            "maker": spa_e.get("m"), "driver": driver, "driver_known": driver in SPA_DRIVER_REGISTRY,
        }
        if driver == "balboa":
            # Officiella HA-integrationen är en climate. BWA Link (MQTT, #715) är en water_heater
            # på samma enhet som temperaturområde, pumpar och ljus.
            start = {"climate": spa_e["e"]} if spa_e["e"].startswith("climate.") else {"water_heater": spa_e["e"]}
            done = spa_entities.complete_bwa(start, {e["e"]: e.get("n") or "" for e in entities},
                                             {e["e"]: e.get("d") for e in entities if e.get("d")})
            spa["entities"] = {k: v for k, v in done.items() if v}
            if spa_e["e"].startswith("water_heater."):
                spa["note"] = ("Balboa via BWA (MQTT till Home Assistant). Temperaturen sätts på water_heater. "
                               "Inte provad mot ett riktigt bad — börja i skuggläge.")
        if driver is None:
            # Generisk spa-väg (Jacuzzi/Sundance, Arctic, Lay-Z-Spa/Bestway,
            # MSpa, Intex m.fl.): climate/water_heater-entiteten styr
            # måltemperaturen via spa_generic, skuggläge först.
            start = {"climate": spa_e["e"]} if spa_e["e"].startswith("climate.") else {"water_heater": spa_e["e"]}
            if power_e:
                start["power"] = power_e["e"]
            spa["driver"] = "generic"
            spa["driver_known"] = True
            spa["entities"] = start
            spa["unverified"] = True
            spa["note"] = (f"{spa_e.get('m') or 'Spabadet'} via Home Assistant: måltemperaturen "
                           "styrs via climate/water_heater-entiteten. Inte provad på riktigt "
                           "bad - börja i skuggläge.")
        if driver == "gecko":
            # Gecko-badet har flera entiteter med samma namnstam; drivrutinen behöver dem (#570)
            start = {"climate": spa_e["e"]} if spa_e["e"].startswith("climate.") else {"water_heater": spa_e["e"]}
            done = spa_entities.complete_gecko(start, {e["e"]: e.get("n") or "" for e in entities},
                                               {e["e"]: e.get("d") for e in entities if e.get("d")})
            spa["entities"] = {k: v for k, v in done.items() if v}
            if done.get("current_temp") and done["current_temp"].startswith("sensor."):
                spa["current_temp_entity"] = done["current_temp"]

    # --- Laddare: enhet vars tillverkare/modell/namn matchar kända laddarmärken ---
    chargers = []
    charger_device_ids = set()       # #1085: en laddbox blir aldrig husbatteri
    for device_id, ents in by_device.items():
        head = ents[0]
        is_ocpp = (
            any(e["e"].startswith("switch.") and OCPP_SWITCH_SUFFIX.search(e["e"]) for e in ents)
            and any(e["e"].startswith("number.") and OCPP_NUMBER_SUFFIX.search(e["e"]) for e in ents)
        )
        is_cfos = not is_ocpp and _has(_candidate(head), CFOS_POWERBRAIN)
        sungrow_entities = _sungrow_wallbox_entities(ents) if not is_ocpp and _has(_candidate(head), SUNGROW) else None
        if not is_ocpp and _has(_candidate(head), SUNGROW) and not sungrow_entities:
            continue  # växelriktare, eller laddbox utan hela kontraktet: "Wallbox" i namnet räcker inte för en gissning
        # #1029 Fox A-series: se FOX_CHARGER_MODEL ovan. Växelriktaren (Foxcloud/Modbus)
        # har Work Mode/Bat SoC/PV på samma enhet och ska aldrig bli laddbox.
        fox_blob = " ".join(f"{_candidate(e)} {e['e'].replace('_', ' ')}" for e in ents)
        is_fox_charger = bool(_has(_candidate(head), FOX_MAKER) or _has(fox_blob, re.compile(r"fox ?ess", re.I))) \
            and _has(fox_blob, FOX_CHARGER_MODEL) and not _has(fox_blob, FOX_INVERTER_EVIDENCE) \
            and any(e["e"].startswith("sensor.") and _has(e.get("n"), re.compile("status", re.I)) for e in ents) \
            and any(e["e"].startswith(("switch.", "number.")) for e in ents)
        if not (_has(_candidate(head), CHARGER_MAKERS) or is_ocpp or is_cfos or sungrow_entities
                or is_fox_charger):
            continue
        zaptec_entities = _zaptec_charger_entities(ents) if not is_ocpp and _has(_candidate(head), ZAPTEC) else None
        preset_entities = (_cfos_charger_entities(ents) if is_cfos else None) or sungrow_entities or zaptec_entities
        if is_cfos and not preset_entities:
            continue  # do not classify a cFos meter/hub or guess incomplete control mappings
        brand_preset = _brand_charger_preset(head, ents) if not is_ocpp and not preset_entities else None
        if brand_preset and brand_preset.get("skip"):
            continue  # t.ex. NexBlue Zen: smartmätare, ingen laddbox
        status_e = next((e for e in ents if e["e"].startswith("sensor.") and _has(e.get("n"), re.compile("status", re.I))), None)
        if preset_entities:
            status_e = next(e for e in ents if e["e"] == preset_entities["status"])
        elif brand_preset and brand_preset["entities"].get("status"):
            status_e = next(e for e in ents if e["e"] == brand_preset["entities"]["status"])
        if not status_e:
            # Ingen statussensor = sannolikt integrationens egen konto-/hubb-enhet (t.ex.
            # Easees molnkonto som en egen "enhet" i HA:s register), inte en fysisk laddare -
            # en riktig laddare har alltid en statussensor. Bekräftat live: en sån hubb-enhet
            # hade bara 1 entitet totalt, mot 19-20 för de riktiga laddarna.
            continue
        brand = next((b for b in _CHARGER_BRAND_TO_DRIVER if _has(_candidate(head), re.compile(b, re.I))), None)
        driver = _CHARGER_BRAND_TO_DRIVER.get(brand)
        charger = {
            "device_name": head.get("dn") or head.get("m"), "maker": head.get("m"),
            "status_entity": status_e["e"] if status_e else None,
            "driver": driver, "driver_known": driver in CHARGER_DRIVER_REGISTRY,
        }
        if preset_entities:
            charger["generic_suggestion"] = {"driver": "generic", "entities": preset_entities}
            if sungrow_entities:
                charger["note"] = ("Sungrow (ha-modbus-manager): provad mot mallen och evcc:s drivrutin, "
                                   "inte på riktig hårdvara - börja i skuggläge.")
            if zaptec_entities:
                missing = [label for key, label in (("current_limit", "max laddström"), ("power", "total laddeffekt"))
                           if key not in zaptec_entities]
                charger["note"] = ("Zaptec via HA-integrationen: strömgränsen är max laddström. "
                                   + (f"Saknas i HA (aktivera entiteten där): {', '.join(missing)}. " if missing else "")
                                   + "Börja i skuggläge.")
            chargers.append(charger)
            charger_device_ids.add(device_id)
            continue
        if brand_preset:
            # Namngivet märkesspecifikt preset (Wallbox/NexBlue/Charge Amps/GARO/DEFA).
            # Ofullständigt preset (complete=False) får medvetet ingen
            # generic_suggestion: styrning som inte kan stoppa laddningen
            # ska aldrig erbjudas som om den kunde det.
            charger["preset"] = brand_preset["name"]
            charger["note"] = brand_preset["note"]
            if brand_preset["complete"]:
                charger["generic_suggestion"] = {"driver": "generic", "preset": brand_preset["name"],
                                                 "entities": brand_preset["entities"]}
                if brand_preset.get("current_limit_service"):
                    charger["generic_suggestion"]["current_limit_service"] = \
                        brand_preset["current_limit_service"]
            elif brand_preset["entities"]:
                charger["entities"] = brand_preset["entities"]
            chargers.append(charger)
            charger_device_ids.add(device_id)
            continue
        if driver == "easee":
            charger.update(_easee_mapping(ents, status_e))
        if is_fox_charger or (is_ocpp and _has(fox_blob, FOX_MAKER)):
            charger["note"] = ("Fox A-series: Foxcloud ger bara växelriktare/batteri i Home Assistant - "
                               "laddboxen styrs via OCPP 1.6J eller Modbus TCP. Kör OCPP 1.6J, inte 2.0.1 "
                               "(firmwarefel i strömgränsen), och börja i skuggläge: profilen är inte "
                               "verifierad på riktig hårdvara än (#1029).")
        if driver is None:
            # Känt märke saknas, men finns en switch-entitet kan grundläggande på/av-
            # styrning ändå fungera via GenericChargerDriver - föreslå det istället för
            # en ren återvändsgränd. Strömgräns (number) är valfri, inte ett krav.
            # Föredra laddningsswitch framför t.ex. RFID-/schemaswitchar på samma enhet (#1029).
            switches = [e for e in ents if e["e"].startswith("switch.")]
            switch_e = next((e for e in switches if re.search(
                r"charge_control|charging|charge|enable|start", f"{e['e']} {e.get('n') or ''}", re.I)),
                switches[0] if switches else None)
            if switch_e:
                suggested = {"switch": switch_e["e"]}
                if status_e:
                    suggested["status"] = status_e["e"]
                if is_ocpp:
                    # OCPP: sessionens strömgräns - ALDRIG laddboxens bestående maximum_current (SpotNav-lärdom).
                    number_e = next((e for e in ents if e["e"].startswith("number.") and OCPP_SESSION_LIMIT.search(e["e"])), None)
                    imp = next((e for e in ents if e["e"].startswith("sensor.") and re.search(r"current_import$", e["e"])), None)
                    if imp:
                        suggested["current_import"] = imp["e"]
                    sw = next((e for e in ents if e["e"].startswith("switch.") and OCPP_SWITCH_SUFFIX.search(e["e"])), None)
                    if sw:
                        suggested["switch"] = sw["e"]
                    st = next((e for e in ents if e["e"].startswith("sensor.") and re.search(r"status_connector$", e["e"])), None)
                    if st:
                        suggested["status"] = st["e"]
                else:
                    # Fox Modbus: "Max Charging Current" ÄR den skrivbara gränsen (register
                    # 0x3001), till skillnad från OCPP:s maximum_current ovan.
                    number_e = next((e for e in ents if is_fox_charger and e["e"].startswith("number.")
                                      and _has(f"{e['e']} {e.get('n') or ''}",
                                               re.compile(r"max(imum)?[ _]?(charging[ _]?)?current|"
                                                          r"charging[ _]?current[ _]?limit|current[ _]?limit", re.I))), None) \
                        or next((e for e in ents if e["e"].startswith("number.")
                                 and _has(f"{e['e']} {e.get('n') or ''}",
                                          re.compile(r"max[ _]?(charge[ _]?)?(current|laddstr[öo]m)|"
                                                     r"charger[ _]?max[ _]?current", re.I))
                                 and not re.search(r"min[ _]?(charge[ _]?)?(current|laddstr)",
                                                   f"{e['e']} {e.get('n') or ''}", re.I)
                                 and not OCPP_STATION_MAX.search(e["e"])), None) \
                        or next((e for e in ents if e["e"].startswith("number.")
                                 and _has(e.get("n"), re.compile("current|ström|limit|gräns", re.I))
                                 and not re.search(r"min[ _]?(charge[ _]?)?(current|laddstr)|min_laddstr",
                                                   f"{e['e']} {e.get('n') or ''}", re.I)
                                 and not OCPP_STATION_MAX.search(e["e"])), None)
                    power_e = next((e for e in ents if e["e"].startswith("sensor.") and e.get("dc") == "power"
                                    and _has(f"{e['e']} {e.get('n') or ''}",
                                             re.compile(r"charging|charge|active power|laddeffekt|laddningseffekt", re.I))), None)
                    if power_e:
                        suggested["power"] = power_e["e"]
                if number_e:
                    suggested["current_limit"] = number_e["e"]
                charger["generic_suggestion"] = {"driver": "generic", "entities": suggested}
        chargers.append(charger)
        charger_device_ids.add(device_id)

    # --- Husbatteri: känt märke, ELLER en battery-%-sensor på en enhet som inte redan
    # är en bil (viktig avgränsning - en bils batteriprocent ska aldrig feltolkas som
    # ett husbatteri). Ingen märkesspecifik drivrutin finns eller planeras (Predbat
    # underhåller redan den kompatibiliteten) - föreslår alltid "generic".
    battery, battery_candidates = None, []
    for device_id, ents in by_device.items():
        if device_id in car_device_ids or device_id in charger_device_ids:
            continue
        head = ents[0]
        # #1085 (Pavan): en Fox A-series-laddbox som inte hittades som laddbox (t.ex. utan status-sensor) blev
        # husbatteri utan laddnivå och effekt. Laddboxmodell utan växelriktartecken är aldrig ett husbatteri.
        _blob = " ".join(f"{_candidate(e)} {e['e'].replace('_', ' ')}" for e in ents)
        if _has(_blob, FOX_MAKER) and _has(_blob, FOX_CHARGER_MODEL) and not _has(_blob, FOX_INVERTER_EVIDENCE):
            continue
        maker = head.get("m") or ""
        _has_bat_power = any(x["e"].startswith("sensor.") and x.get("dc") == "power" and _has(x.get("n"), re.compile(r"battery|batteri", re.I))
                             for x in ents)
        # Huawei gör både telefoner och LUNA-batterier. Androids HA-app har också en "Battery Power"-givare (#393:
        # Pixel och Samsung valdes som husbatteri), så det krävs tecken på ett riktigt husbatteri.
        if _has(maker, PHONE_MAKERS) and not (_has_bat_power and (_has(_candidate(head), BATTERY_MAKERS)
                                                                  or _has(_candidate(head), INVERTER_MAKERS)
                                                                  or _has(_candidate(head), re.compile(r"luna|sun2000|inverter|växelriktare", re.I)))):
            continue
        if (_has(maker, NOT_CAR_OR_HOME_BATTERY) or _has(head.get("mo"), NOT_CAR_OR_HOME_BATTERY)
                or _has(head.get("dn"), NOT_CAR_OR_HOME_BATTERY)):
            continue
        is_known_brand = _has(_candidate(head), BATTERY_MAKERS)
        # Pavan/FoxESS Cloud 2026-12-19: enheten har Bat SoC + Bat SoC1/SoC2
        # (unknown vid ett batteri) + Bat SoH + minSoC, alla i %. Första
        # %-träffen kunde bli en unknown-SoC1 (hela enheten hoppades över
        # nedan) eller SoH/minSoC (fel värde som laddnivå). Rangordna:
        # riktig laddnivå först, hälsa/gränser aldrig, unknown aldrig.
        def _soc_rank(x):
            blob = f"{x.get('n') or ''} {x['e'].replace('_', ' ')}"
            if _has(blob, re.compile(r"soh|state of health|min ?soc|max ?soc|reserve|target|limit", re.I)):
                return None
            if not (x.get("dc") == "battery" or _has(blob, re.compile(r"battery|batteri|state of charge|\bsoc\b|bat soc", re.I))):
                return None
            try:
                value = float(str(x.get("st")).replace(",", "."))
            except (TypeError, ValueError):
                return None
            if not 0 <= value <= 100:
                return None
            exact = _has(blob, re.compile(r"bat soc$|battery soc$|state of charge$|battery level$|laddniv", re.I))
            return (0 if exact else 1, 0 if value > 0 else 1)
        _soc_cands = [(r, x) for x in ents if x["e"].startswith("sensor.") and x.get("u") == "%"
                      for r in [_soc_rank(x)] if r is not None]
        soc_e = min(_soc_cands, key=lambda t: t[0])[1] if _soc_cands else None
        # Effekt: bara batteriets egen (battery/bat/storage). Aldrig PV/grid/
        # last/generation/reactive som batteriets effekt (#1029, Pavan:
        # "Generation Power" passerade det gamla fallback-filtret).
        power_e = next((x for x in ents if x["e"].startswith("sensor.") and x.get("dc") == "power"
                        and _has(f"{x['e'].replace('_', ' ')} {x.get('n') or ''}",
                                 re.compile(r"battery|batteri|\bbat\b|storage", re.I))
                        # Delad ladd-/urladdningseffekt hanteras av _split_battery_power;
                        # en kombinerad "Charge/Discharge power" (Huawei) är en ensam givare.
                        and not _has(f"{x['e'].replace('_', ' ')} {x.get('n') or ''}",
                                     re.compile(r"(bat|battery|batteri|storage) (charge|discharge) power$|charging|charger|max|limit|target", re.I))), None)
        # Ett eget batteri-%-värde räcker INTE ensamt (bekräftat live: en vanlig
        # temperatur-/fuktgivare med eget myntcellsbatteri gav en falsk träff) - kräver
        # också en effektsensor, om inget känt husbatterimärke redan matchat.
        if not is_known_brand and not (soc_e and (power_e or _split_battery_power(ents))):
            continue
        # Bekräftat live: SolarEdges integration skapar ALLTID en "Lagringsnivå"-sensor
        # (på en egen enhet, inte ens växelriktarens - ett antagande om samma enhet
        # höll INTE) oavsett om man faktiskt har batteri - state blir "unknown" utan
        # ett. Ett SOC-värde vi inte ens kan läsa är inget att visa som "hittat".
        battery = {
            "device_name": head.get("dn") or maker, "maker": maker or None,
            "soc_entity": soc_e["e"] if soc_e else None, "power_entity": power_e["e"] if power_e else None,
            "soc_state": soc_e.get("st") if soc_e else None,
            "power_state": power_e.get("st") if power_e else None,
            "driver": None, "driver_known": False,
        }
        if soc_e or power_e or _split_battery_power(ents):
            suggested = {}
            if soc_e:
                suggested["soc"] = soc_e["e"]
            if power_e:
                suggested["power"] = power_e["e"]
            battery["generic_suggestion"] = {"driver": "generic", "entities": suggested}
            split = _split_battery_power(ents)
            if split:                                       # laddning/urladdning var för sig går före en ensam effekt
                battery["generic_suggestion"]["entities"].pop("power", None)
                battery["generic_suggestion"]["entities"].update(split)
            preset = _battery_control_preset(ents, entities)
            if preset:
                if "power_charge" in preset["entities"]:
                    battery["generic_suggestion"]["entities"].pop("power", None)
                battery["generic_suggestion"]["entities"].update(preset["entities"])
                battery["generic_suggestion"]["modes"] = preset["modes"]
                battery["generic_suggestion"]["preset"] = preset["name"]
                if preset.get("driver"):
                    battery["generic_suggestion"]["driver"] = preset["driver"]
                if "power_invert" in preset:
                    battery["generic_suggestion"]["power_invert"] = preset["power_invert"]
                battery["control_preset"] = preset["name"]
                if preset.get("ftw_fallback"):
                    battery["control_preset"] = None  # mapping readings is not a control capability
                if preset.get("note"):
                    battery["note"] = preset["note"]
                if preset.get("keepalive_s"):
                    battery["generic_suggestion"]["keepalive_s"] = preset["keepalive_s"]
        # Installerad kapacitet (kWh) är batteriets storlek. SolaX kallar
        # laddnivån "Battery Capacity" i % - den får aldrig bli storlek.
        # Kapacitetsentiteten är ofta avstängd som standard i
        # solax_modbus; saknas den säger profilen i Sök i mitt hem till.
        _cap = next((x for x in ents if x["e"].startswith("sensor.")
                     and x.get("u") == "kWh"
                     and _has(f"{x['e'].replace('_', ' ')} {x.get('n') or ''}",
                              re.compile(r"(battery|batteri).*(install|installed|rated|nominal|total).*capacity|"
                                         r"(install|installed).*capacity", re.I))), None)
        if _cap:
            try:
                _cap_kwh = float(str(_cap.get("st")).replace(",", "."))
            except (TypeError, ValueError):
                _cap_kwh = None
            if _cap_kwh and 0 < _cap_kwh <= 200:
                battery["battery_kwh_suggestion"] = _cap_kwh
        # #395: Sofar HYD har inga lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(r"sofar", _candidate(head), re.I):
            battery["shadow_recipe"] = "sofar_g3"
            extra = ("Sofar HYD: ett skuggrecept (#395) kan logga vilket registerläge EnergyWizard skulle valt. "
                     "Inga register skrivs, och styrningen lämnas i samarbete tills en installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # #395: Growatt utan Time 1 Mode har inga lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(r"growatt", _candidate(head), re.I):
            battery["shadow_recipe"] = "growatt_hybrid"
            extra = ("Growatt utan lägen i Home Assistant: ett skuggrecept (ärende 395) kan logga vilket registerläge "
                     "EnergyWizard skulle valt. Inga register skrivs, och styrningen lämnas i samarbete tills en "
                     "installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # #395: SAJ utan lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(r"saj", _candidate(head), re.I):
            battery["shadow_recipe"] = "saj_h2"
            extra = ("SAJ utan lägen i Home Assistant: ett skuggrecept (ärende 395) kan logga vilket registerläge "
                     "EnergyWizard skulle valt. Inga register skrivs, och styrningen lämnas i samarbete tills en "
                     "installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # #395: AlphaESS SMILE har inga lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(
                r"alpha[\s-]*ess|storion", _candidate(head), re.I):
            battery["shadow_recipe"] = "alphaess_smile"
            extra = ("AlphaESS utan lägen i Home Assistant: ett skuggrecept (ärende 395) kan logga vilket "
                     "registerläge EnergyWizard skulle valt. Inga register skrivs, och styrningen lämnas i "
                     "samarbete tills en installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # #395: FoxESS utan Work Mode har inga lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(
                r"fox\s*ess", _candidate(head), re.I):
            battery["shadow_recipe"] = "foxess_h3"
            extra = ("FoxESS utan lägen i Home Assistant: ett skuggrecept (ärende 395) kan logga vilket "
                     "registerläge EnergyWizard skulle valt. Inga register skrivs, och styrningen lämnas i "
                     "samarbete tills en installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # #395: Deye och Sunsynk har samma registerkarta och inga lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(
                r"deye|sunsynk", _candidate(head), re.I):
            battery["shadow_recipe"] = "deye_hybrid"
            extra = ("Deye eller Sunsynk utan lägen i Home Assistant: ett skuggrecept (ärende 395) kan logga "
                     "vilket registerläge EnergyWizard skulle valt. Inga register skrivs, och styrningen lämnas i "
                     "samarbete tills en installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # #395: Zendure Solarflow har inga lägen i Home Assistant. Skuggreceptet loggar bara.
        if not (battery.get("generic_suggestion") or {}).get("modes") and re.search(
                r"zendure|solarflow", _candidate(head), re.I):
            battery["shadow_recipe"] = "zendure_solarflow"
            extra = ("Zendure utan lägen i Home Assistant: ett skuggrecept (ärende 395) kan logga vilka "
                     "värden EnergyWizard skulle skickat till den lokala API:n. Ingenting skrivs, och "
                     "styrningen lämnas i samarbete tills en installation verifierat den.")
            battery["note"] = (str(battery.get("note") or "") + " " + extra).strip()
        # En hybridväxelriktare utan inkopplat batteri (t.ex. Growatt/Solax med bara solceller) visar ofta
        # batterisensorer som står på 0 % och 0 W. Det är inget batteri att föreslå (samma fel som srcfl/ftw#1669).
        def _num(x):
            try:
                return float(x.get("st")) if x else None
            except (TypeError, ValueError):
                return None
        # Delad ladd-/urladdningseffekt är bevis på ett riktigt batteri även
        # när båda står på 0 (tomt batteri på kvällen, Pavan 2026-12-19) -
        # power_e är None för delad effekt, så den får inte kastas här.
        if (not is_known_brand and soc_e and _num(soc_e) == 0
                and _num(power_e) in (0, None) and not _split_battery_power(ents)):
            battery["maybe_absent"] = True
            battery["note"] = "Laddnivå 0 % och ingen effekt - troligen inget batteri inkopplat på den här växelriktaren."
        battery_candidates.append(battery)
    # Kandidater som troligen saknar batteri föreslås inte
    battery_candidates = [b for b in battery_candidates if not b.get("maybe_absent")]
    if not battery_candidates:
        sg = _sungrow_mkaiser(entities)
        if sg:
            battery_candidates.append(sg)
    # Flera träffar (t.ex. Solis/Fronius-växelriktaren OCH en BYD-integration som bara läser): välj den som går att
    # styra - batteriet laddas alltid via växelriktaren. Annars den första, som förut.
    battery = next((b for b in battery_candidates if (b.get("generic_suggestion") or {}).get("modes")),
                   battery_candidates[0] if battery_candidates else None)
    # Flera växelriktare/batteribankar av samma märke (issue #86: två Solax Gen2 med var sitt Pylontech-batteri) blir ETT
    # batteri: laddnivån vägs ihop, effekten summeras (drivers/battery_generic.py). Förinställningen styr redan alla
    # växelriktarnas lägen (t.ex. Gen2 byter Charger Use Mode på båda); bankarnas storlek fylls i av användaren.
    if battery and battery.get("maker") and battery.get("soc_entity"):
        same = [b for b in battery_candidates if b is not battery and b.get("maker") == battery["maker"] and b.get("soc_entity")
                and b.get("control_preset") == battery.get("control_preset")]
        if same:
            banks = [battery] + same
            gs = battery.setdefault("generic_suggestion", {"driver": "generic", "entities": {}})
            ents = gs.setdefault("entities", {})
            ents["soc"] = [b["soc_entity"] for b in banks]
            pw = [b.get("power_entity") for b in banks]
            if all(pw) and "power_charge" not in ents:
                ents["power"] = pw
            battery["banks"] = [b.get("device_name") for b in banks]
            battery["soc_entity"] = ", ".join(ents["soc"])
            if isinstance(ents.get("power"), list):
                battery["power_entity"] = ", ".join(ents["power"])
            battery["note"] = ((battery.get("note") or "") + f" {len(banks)} växelriktare/batteribankar räknas som ett batteri "
                               f"({', '.join(battery['banks'])}). Fyll i varje banks storlek (bank_kwh) så vägs laddnivån rätt.").strip()

    # Alla effektsensorer, för fritt val av elmätare (issue #86: en IAMMETER för hela huset hittas inte som "nätmätare")
    # maker/device_name följer med så mätarvalet kan rangordna källan
    # (Pulse/P1 före växelriktare före laddbox, installationsguide A).
    power_sensors = sorted(({"entity": e["e"], "name": e.get("n") or e["e"], "unit": e.get("u"), "state": e.get("st"), "state_class": e.get("sc"),
                             "maker": e.get("m"), "device_name": e.get("dn")}
                            for e in entities if e["e"].startswith("sensor.") and (e.get("dc") == "power" or e.get("u") in ("W", "kW"))),
                           key=lambda x: x["name"].lower())
    hint = ftw_control_suggestion(battery, solar)
    if hint:
        target = battery if battery is not None else solar
        if isinstance(target, dict):
            prev = str(target.get("note") or "").strip()
            target["note"] = (prev + " " + hint["note"]).strip()
    # Status sensors can contain text (e.g. NIBE "Kör"/"Från"). They must not
    # be limited to numeric temperature/power candidates in the setup wizard.
    compressor_sensors = sorted((
        {"entity": e["e"], "name": e.get("n") or e["e"], "state": e.get("st")}
        for e in entities if e["e"].split(".")[0] in ("sensor", "binary_sensor")
        and re.search(r"kompressor|compressor|43427", f"{e.get('n') or ''} {e['e']}", re.I)
    ), key=lambda e: e["name"].lower())
    # Direktel och luft-luft med egen climate-entitet (#431, #926): Adax,
    # Nobö/Nobo och Mill-termostater, element/golvvärme, samt luft-luft via
    # egen integration eller Broadlink + SmartIR. Värmepumpens (luft-vatten/
    # bergvärme) climate-entitet hör inte hit. En enda effektgivare på samma
    # enhet följer med. kind säger guiden vilken sort det är.
    _hp_climate = (((heat_pump or {}).get("generic_suggestion") or {}).get("entities") or {}).get("climate")
    _heater = re.compile(
        r"(?:^|[^a-z0-9])(?:golvv(?:ä|a)rme|floor.?heat|panel.?heat|radiator|"
        r"elv(?:ä|a)rme|electric.?heat|varmepanel|panelovn|element)(?:[^a-z0-9]|$)", re.I)
    _air_air = re.compile(
        r"luft.?luft|air.?condition|smartir|broadlink|\bac\b|klimat ?anl(?:ä|a)ggning", re.I)
    _direct_makers = {"adax", "nobö", "nobo", "nobø", "mill", "glen dimplex", "dimplex"}

    def _heater_kind(e):
        if not e["e"].startswith("climate.") or e["e"] == _hp_climate:
            return None
        maker = str(e.get("m") or "").strip().casefold()
        text = f"{e.get('n') or ''} {e.get('dn') or ''} {e.get('m') or ''} {e.get('mo') or ''} {e['e']}"
        if maker in _direct_makers:
            return "direct"
        if _air_air.search(text):
            return "air_air"
        if _heater.search(text):
            return "direct"
        return None

    def _zone_power(e):
        dev = e.get("d")
        if not dev:
            return None
        hits = [x["e"] for x in entities if x.get("d") == dev and x["e"].startswith("sensor.")
                and (x.get("dc") == "power" or x.get("u") in ("W", "kW"))]
        return hits[0] if len(hits) == 1 else None

    radiators = []
    for e in entities:
        kind = _heater_kind(e)
        if not kind:
            continue
        row = {"entity": e["e"], "name": e.get("n") or e["e"], "area": e.get("a"), "kind": kind,
               "maker": "Adax" if str(e.get("m") or "").strip().casefold() == "adax" else e.get("m")}
        power = _zone_power(e)
        if power:
            row["power"] = power
        radiators.append(row)
    radiators.sort(key=lambda e: (e["name"].casefold(), e["entity"]))
    # #900: kandidater till F730/F370-presetens entitetsväljare i guiden - sök/välj
    # bland HA-entiteter i stället för hårdkodade namn.
    def _cands(pred):
        return sorted(({"entity": e["e"], "name": e.get("n") or e["e"], "state": e.get("st"),
                        "unit": e.get("u")} for e in entities if pred(e)),
                      key=lambda x: x["name"].lower())
    heat_pump_candidates = {
        "temperature": _cands(lambda e: e["e"].startswith("sensor.") and _is_temperature(e)),
        "number": _cands(lambda e: e["e"].startswith("number.")),
        # #971: bara rimliga komfortlägeskandidater, inte husets alla select-entiteter (scener m.m.).
        "select": _cands(_is_comfort_candidate),
        "climate": _cands(lambda e: e["e"].startswith("climate.")),
        "water_heater": _cands(lambda e: e["e"].startswith("water_heater.")),
        "setpoint": _cands(lambda e: e["e"].startswith(("climate.", "number."))),
    }
    # Givar-/mätargap som guide-steg (veckokoll punkt 5): innegivarkandidater
    # med verkligt värde ur samma skanning, så förslaget kan visas med ett
    # tryck utan omskanning. Samma rumheuristik som givarkortet
    # (webdashboard /api/sensors): källare/tvättstuga/ute föreslås aldrig.
    _room_hint = re.compile(r"inne|inomhus|vardagsrum|sovrum|kök|kok|hall|kontor|living|bedroom|kitchen|room|rum|indoor|matter|zigbee|aqara|timmerflotte|esp|tempsensor|temperaturgivare", re.I)
    _not_room = re.compile(r"cpu|processor|battery|batteri|tesla|leaf|car|bil|inverter|växelriktare|framledning|retur|forward|return|brine|köldbärare|varmvatten|hot ?water|dhw|spa|pool|bad|tank|frys|kyl|freezer|fridge|motor|chip|disk|nas|router|compressor|kompressor|wled|esp32 internal|board|matkällare|tvättstuga|garage|uterum|förråd|källare|basement|laundry|verisure|rökdetektor|rokdetektor|brandvarnare|smoke|fire ?alarm", re.I)
    _outdoor_hint = re.compile(r"\bute\b|utomhus|outdoor|outside|ute_|_ute", re.I)
    indoor_sensors = []
    for e in entities:
        if not e["e"].startswith("sensor.") or not _is_temperature(e):
            continue
        # Enhetsnamn + tillverkare med: en givare som heter bara
        # "Temperature" på enheten "Aqara Vardagsrum" ska hittas.
        text_ = (f"{e['e']} {e.get('n') or ''} {e.get('a') or ''} "
                 f"{e.get('dn') or ''} {e.get('m') or ''}")
        try:
            val = float(str(e.get("st")).replace(",", "."))
        except (TypeError, ValueError):
            continue
        if e.get("u") == "°F":
            val = (val - 32) * 5 / 9
        suggest = bool(_room_hint.search(text_)) and not _not_room.search(text_) \
            and not _outdoor_hint.search(text_) and 10 <= val <= 30
        if suggest:
            indoor_sensors.append({"entity": e["e"], "name": e.get("n") or e["e"],
                                   "value": round(val, 1), "area": e.get("a")})
    # Rekommenderad först: värde närmast normal rumstemperatur.
    indoor_sensors.sort(key=lambda x: abs(x["value"] - 21.0))
    # Mätarens verkliga värde just nu, så förslaget visar vad den mäter.
    if power_meter:
        _pm_ents = (power_meter.get("entities") or {})
        _main_ent = _pm_ents.get("power_w") or _pm_ents.get("import_w")
        _row = next((e for e in entities if e["e"] == _main_ent), None)
        if _row is not None:
            _w = _entity_power_w(_row)
            power_meter = {**power_meter,
                           "name": _row.get("dn") or _row.get("n") or _main_ent,
                           "maker": _row.get("m"),
                           "power_w": _w,
                           "value_now_w": _w,
                           "value_entity": _main_ent,
                           "value_name": _row.get("n") or _main_ent}
    found = {"cars": cars, "heat_pump": heat_pump, "solar": solar, "spa": spa, "chargers": chargers,
             "radiators": radiators, "indoor_sensors": indoor_sensors,
             "compressor_sensors": compressor_sensors,
             "heat_pump_candidates": heat_pump_candidates,
             "grid_meters": grid_meters, "power_meter": power_meter, "meter_phase_status": meter_phase_status,
             "battery": battery, "power_sensors": power_sensors}
    if hint:
        found["ftw_suggestion"] = hint
    return found
