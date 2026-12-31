"""Alla märken styrbara i skuggläge (Emil 2026-12-20).

Ordningen är medveten:

1. Generiska vägar först, de täcker flest märken: HA climate/switch/
   number/select, inbyggd OCPP-server för laddboxar, Modbus/SunSpec för
   batteri/sol, SG Ready för värmepumpar, MQTT-entiteter via HA.
2. Märkesprofiler där generiskt inte räcker (dokumenterade entitetsnamn
   och lägesalternativ ur integrationernas egen dokumentation, aldrig
   gissade kommandon).
3. Varje profil har en adapterkontrakt-deklaration (adapter_contract)
   med kommandon, skuggläge först och verifiering (provskrivning +
   återläsning + ägarens påslag) innan skarp styrning.
4. Ärlig nivå per märke, genererad ur registret nedan: provad /
   styrbar i skuggläge / läses / saknas. Stängda system utan lokal väg
   markeras ärligt som läsning eller saknas — ingen fake-styrning.

Modulen är ren logik: den mappar HA-entiteter (samma form som
discovery.read_all_entities ger) till preset-dictar som de generiska
drivrutinerna redan verkställer (battery_generic modes, charger_generic
entities, generic_climate, spa_generic). Den skriver aldrig själv.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ nivåer
LEVELS = ("provad", "styrbar_skugglage", "lases", "saknas")
LEVEL_SV = {
    "provad": "✅ provad skarp",
    "styrbar_skugglage": "🕶️ styrbar i skuggläge (ej hårdvaruprovad)",
    "lases": "👁️ läses, styrs inte",
    "saknas": "❌ saknas (ingen lokal väg)",
}

# ------------------------------------------------------- märkesregistret
# (märke, roll, nivå, väg, integration/vägbeskrivning)
# Väg: ha = HA-entiteter, ocpp = inbyggd OCPP-server, modbus = direkt
# Modbus/SunSpec, sg_ready, mqtt, inverter = via växelriktaren,
# cooperation = leverantörens egen EMS styr, closed = stängt system.
BRANDS = (
    # --- husbatteri / hybridväxelriktare ---
    ("SolaX", "battery", "styrbar_skugglage", "ha", "solax_modbus (Charger Use Mode/Manual Mode)"),
    ("Growatt", "battery", "styrbar_skugglage", "ha", "solax_modbus Time 1 Mode"),
    ("Solis", "battery", "styrbar_skugglage", "ha", "solis_modbus RC Force Charge/Discharge"),
    ("Fronius", "battery", "styrbar_skugglage", "ha", "fronius_modbus Storage Control Mode"),
    ("FoxESS", "battery", "styrbar_skugglage", "ha", "foxess_modbus Work Mode / foxess-ha moln"),
    ("Huawei", "battery", "styrbar_skugglage", "ha", "huawei_solar forcible charge/discharge"),
    ("Sungrow", "battery", "styrbar_skugglage", "ha", "mkaiser Modbus EMS mode"),
    ("Sigenergy", "battery", "styrbar_skugglage", "ha", "Sigenergy-Local-Modbus Remote EMS"),
    ("SAJ", "battery", "styrbar_skugglage", "ha", "saj-h2-modbus Passive Mode"),
    ("AlphaESS", "battery", "styrbar_skugglage", "ha", "ha-alphaess-modbus dispatch"),
    ("Deye", "battery", "styrbar_skugglage", "ha", "Work Mode + max urladdningsström (ingen nätladdning)"),
    ("Sunsynk", "battery", "styrbar_skugglage", "ha", "Load Limit + max urladdningsström"),
    ("GoodWe", "battery", "styrbar_skugglage", "ha", "goodwe Inverter operation mode"),
    ("SolarEdge", "battery", "styrbar_skugglage", "ha", "solaredge-modbus-multi Storage Command Mode"),
    ("Emaldo", "battery", "styrbar_skugglage", "ha", "ha-emaldo set_slot_range"),
    ("Sonnen", "battery", "styrbar_skugglage", "ha", "ha_sonnenbatterie tjänster"),
    ("Victron", "battery", "styrbar_skugglage", "ha", "hass-victron ESS börvärde"),
    ("HomeWizard", "battery", "styrbar_skugglage", "ha", "homewizard Battery group charging strategy"),
    ("Solinteg", "battery", "styrbar_skugglage", "ha", "solax_modbus EMS BattCtrl"),
    ("Ferroamp", "battery", "styrbar_skugglage", "modbus", "egen Modbus-drivrutin, opt-in"),
    ("GivEnergy", "battery", "styrbar_skugglage", "ha", "GivTCP mode Eco/Timed Charge/Timed Export"),
    ("Zendure", "battery", "styrbar_skugglage", "ha", "Zendure RestAPI operation_mode (lokalt)"),
    ("Sofar", "battery", "styrbar_skugglage", "ha", "solax_modbus Energy Storage Mode/Passive Mode"),
    ("EcoFlow", "battery", "styrbar_skugglage", "ha", "EcoFlow Energy lokal Modbus Automatic/Hold/Charge/Discharge"),
    ("Anker Solix", "battery", "styrbar_skugglage", "ha", "Anker Solix Official third_party_control / X1 Modbus"),
    ("E3/DC", "battery", "styrbar_skugglage", "ha", "hacs-e3dc RSCP set_power_mode (AI360 av)"),
    ("Tesla Powerwall", "battery", "styrbar_skugglage", "ha", "TEDAPI dispatch ladda/urladda + operation mode/backup reserve (odokumenterat, främst PW3)"),
    ("Kostal", "battery", "styrbar_skugglage", "modbus", "extern batteristyrning via Modbus (installatör) + Min SoC i core"),
    ("SMA", "battery", "lases", "modbus", "HA läser bara; styrning kräver direkt Modbus/SunSpec-drivrutin"),
    ("Felicity", "battery", "lases", "cooperation", "ha_felicity:s egen EMS styr; EW läser"),
    ("BYD", "battery", "lases", "inverter", "batteriet styrs alltid via växelriktaren (Fronius/SMA/Kostal/GoodWe)"),
    ("Pylontech", "battery", "lases", "inverter", "PYLON CAN/RS485 till växelriktaren; styrning via den"),
    ("Pytes", "battery", "lases", "inverter", "styrs via växelriktaren"),
    ("LG ESS", "battery", "lases", "inverter", "RESU via växelriktaren; Home 8/10 saknar HA-styrning"),
    ("Enphase", "battery", "styrbar_skugglage", "ha", "molnprofiler/reserv/charge-from-grid via ha-enphase-energy (lokal styrning borttagen i ny firmware)"),
    ("RCT Power", "battery", "lases", "closed", "HA läser bara; styrning kräver direkt protokolldrivrutin"),
    ("Fenecon", "battery", "styrbar_skugglage", "ha", "ha_openems läs/skriv mot FEMS/OpenEMS, REST-börvärde 60 s"),
    ("1KOMMA5", "battery", "lases", "cooperation", "Heartbeat AI styr; API visar bara beslut"),
    ("Pixii", "battery", "styrbar_skugglage", "ha", "pixiihome-controller beta charge/discharge (aggregator-varning)"),
    ("KSTAR", "battery", "lases", "ha", "exportgräns osäker; batteristyrning ej verifierad"),
    # --- värmepump ---
    ("Thermia", "heatpump", "provad", "modbus", "Husdata H66 Modbus"),
    ("NIBE", "heatpump", "styrbar_skugglage", "ha", "S-serien lokalt API / F370/F730 preset / myUplink"),
    ("CTC", "heatpump", "styrbar_skugglage", "ha", "climate-preset"),
    ("Daikin", "heatpump", "styrbar_skugglage", "ha", "climate-preset (Onecta/Altherma)"),
    ("Mitsubishi", "heatpump", "styrbar_skugglage", "ha", "MELCloud climate-preset"),
    ("Panasonic", "heatpump", "styrbar_skugglage", "ha", "Aquarea via HeishaMon"),
    ("Qvantum", "heatpump", "styrbar_skugglage", "ha", "qvantum_qe6 preset"),
    ("Sigrin", "heatpump", "styrbar_skugglage", "ha", "thermia_sigrin preset (Genesis, aldrig Husdata)"),
    ("IVT", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA (Rego/myUplink-väg)"),
    ("Bosch", "heatpump", "styrbar_skugglage", "ha", "climate-preset / myUplink"),
    ("Vaillant", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA (myVaillant)"),
    ("Viessmann", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA (ViCare)"),
    ("Ecoforest", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA"),
    ("Stiebel Eltron", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA (ISG)"),
    ("Toshiba", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA"),
    ("Hitachi", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA (Hi-Kumo)"),
    ("Fujitsu", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA"),
    ("Samsung", "heatpump", "styrbar_skugglage", "ha", "EHS climate-preset via HA (SmartThings)"),
    ("LG", "heatpump", "styrbar_skugglage", "ha", "Therma V climate-preset via HA (ThinQ)"),
    ("Mitsubishi Heavy", "heatpump", "styrbar_skugglage", "ha", "climate-preset via HA"),
    ("Atlantic", "heatpump", "styrbar_skugglage", "ha", "Cozytouch/Overkiz climate+water_heater (moln, modellberoende)"),
    ("Aira", "heatpump", "styrbar_skugglage", "sg_ready", "SG Ready / climate via HA där den finns"),
    ("SG Ready", "heatpump", "styrbar_skugglage", "sg_ready", "fyra lägen block/normal/extra/max via select/switch"),
    # --- laddbox ---
    ("Easee", "charger", "provad", "ha", "Easee-integration"),
    ("Zaptec", "charger", "styrbar_skugglage", "ha", "max laddström + laddningsswitch"),
    ("Wallbox", "charger", "styrbar_skugglage", "ha", "pause/resume + max charging current"),
    ("NexBlue", "charger", "styrbar_skugglage", "ha", "charging switch + dynamisk strömgräns"),
    ("Charge Amps", "charger", "styrbar_skugglage", "ha", "uttagsswitch + max strömgräns"),
    ("GARO", "charger", "styrbar_skugglage", "ha", "garo_wallbox lägesväljare + strömgräns"),
    ("DEFA", "charger", "styrbar_skugglage", "ha", "ha-defa-power strömgräns"),
    ("go-e", "charger", "styrbar_skugglage", "ha", "HA-entiteter"),
    ("cFos", "charger", "styrbar_skugglage", "ha", "powerbrain current_limit_override"),
    ("Sungrow", "charger", "styrbar_skugglage", "ha", "ha-modbus-manager start/stopp + strömgräns"),
    ("FoxESS", "charger", "styrbar_skugglage", "ocpp", "A-serien via inbyggd OCPP 1.6J-server"),
    ("Alfen", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server / HA-profil"),
    ("KEBA", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J / HA-entiteter"),
    ("Mennekes", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("ABB", "charger", "styrbar_skugglage", "ocpp", "Terra AC via OCPP 1.6J"),
    ("CTEK", "charger", "styrbar_skugglage", "ocpp", "CC2 via OCPP 1.6J / HA-profil"),
    ("myenergi zappi", "charger", "styrbar_skugglage", "ha", "myenergi-integration läge/strömgräns"),
    ("Tesla Wall Connector", "charger", "lases", "closed", "HA core läser bara; ingen OCPP - styr via bilens laddgräns"),
    ("OpenEVSE", "charger", "styrbar_skugglage", "ha", "HA-entiteter / MQTT"),
    ("Etrel", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Hardy Barth", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Schrack", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("EVBox", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Hypervolt", "charger", "styrbar_skugglage", "ha", "HA-entiteter"),
    ("Ohme", "charger", "styrbar_skugglage", "ha", "HA-entiteter (moln)"),
    ("Fronius Wattpilot", "charger", "styrbar_skugglage", "ha", "HA-entiteter"),
    ("Kostal Enector", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Huawei FusionCharge", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Growatt THOR", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("SolaX EV Charger", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Sigenergy Sigen EV", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Webasto", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J / HA-profil"),
    ("Ensto", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J / HA-profil"),
    ("Schneider EVlink", "charger", "styrbar_skugglage", "ocpp", "OCPP 1.6J mot inbyggd server"),
    ("Pod Point", "charger", "lases", "closed", "moln läser status/energi; ingen styrning, supports_ocpp false"),
    ("Ambibox", "charger", "styrbar_skugglage", "ocpp", "ambiCHARGE OCPP 1.6J/Modbus ström i mA"),
    ("Ferroamp DC2", "charger", "lases", "closed", "V2X utan dokumenterad lokal styrväg ännu"),
    # --- sol (läsning + exportgräns) ---
    ("SolarEdge", "solar", "provad", "ha", "soleffekt + exportgräns"),
    ("Growatt", "solar", "provad", "ha", "soleffekt via HA (summa)"),
    ("Huawei", "solar", "styrbar_skugglage", "ha", "exportgräns via huawei_solar-tjänster"),
    ("Sungrow", "solar", "styrbar_skugglage", "ha", "generisk exportgräns (W)"),
    ("Fronius", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Enphase", "solar", "styrbar_skugglage", "ha", "exportgräns via moln (installatör, av som standard)"),
    ("APsystems", "solar", "styrbar_skugglage", "ha", "EZ1 output_limit / ECU zero export"),
    ("Hoymiles", "solar", "styrbar_skugglage", "mqtt", "OpenDTU/AhoyDTU effektgräns via MQTT/HA"),
    ("Solplanet", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Kostal", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("SMA", "solar", "lases", "modbus", "läses via HA/Modbus; exportgräns kräver direktdrivrutin"),
    ("Victron", "solar", "styrbar_skugglage", "ha", "ESS-börvärde styr nätflödet"),
    ("GoodWe", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Deye", "solar", "styrbar_skugglage", "ha", "export via Work Mode"),
    ("SAJ", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Sofar", "solar", "styrbar_skugglage", "ha", "feed-in limit via solax_modbus/core"),
    ("AlphaESS", "solar", "lases", "ha", "soleffekt läses"),
    ("KSTAR", "solar", "lases", "ha", "soleffekt läses"),
    ("Pixii", "solar", "lases", "ha", "soleffekt läses"),
    ("Sigenergy", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Solinteg", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("SolaX", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Solis", "solar", "styrbar_skugglage", "ha", "generisk exportgräns"),
    ("Atmoce", "solar", "styrbar_skugglage", "ha", "force charge/discharge + exportgräns via Modbus-gateway"),
    ("Tigo", "solar", "lases", "ha", "soleffekt läses; ingen exportgräns"),
    ("Ferroamp", "solar", "styrbar_skugglage", "modbus", "exportgräns opt-in via egen Modbus"),
    # --- spa ---
    ("Gecko", "spa", "provad", "ha", "climate/water_heater + givare"),
    ("Balboa", "spa", "styrbar_skugglage", "ha", "climate / BWA water_heater"),
    ("Jacuzzi", "spa", "styrbar_skugglage", "ha", "SmartTub climate via HA där den finns"),
    ("Sundance", "spa", "styrbar_skugglage", "ha", "SmartTub climate via HA där den finns"),
    ("Arctic Spas", "spa", "styrbar_skugglage", "ha", "climate/water_heater via HA"),
    ("Lay-Z-Spa", "spa", "styrbar_skugglage", "ha", "Bestway climate via HA"),
    ("Bestway", "spa", "styrbar_skugglage", "ha", "climate via HA"),
    ("MSpa", "spa", "styrbar_skugglage", "ha", "climate/water_heater via HA"),
    ("Intex", "spa", "styrbar_skugglage", "ha", "climate via HA"),
    ("Shelly", "spa", "styrbar_skugglage", "ha", "relä + temperaturgivare"),
    # --- bil (laddning styrs via laddboxen; climate/laddgräns via HA) ---
    ("Tesla", "car", "provad", "ha", "climate + laddgräns"),
    ("Nissan", "car", "provad", "ha", "climate"),
    ("Polestar", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA där de finns"),
    ("Zeekr", "car", "lases", "ha", "SOC/range läses; climate/laddgräns osäkert, nycklar ur appen"),
    ("Kia", "car", "styrbar_skugglage", "ha", "Bluelink climate/laddgräns via HA"),
    ("Hyundai", "car", "styrbar_skugglage", "ha", "Bluelink climate/laddgräns via HA"),
    ("Škoda", "car", "styrbar_skugglage", "ha", "VW Group climate/laddgräns via HA"),
    ("Volkswagen", "car", "lases", "ha", "ID via EU Data Act läsning; kommandon blockerade sedan 2026"),
    ("Volvo", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Mercedes", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("BMW", "car", "lases", "ha", "CarData SOC läses; climate/laddgräns osäkert"),
    ("Audi", "car", "styrbar_skugglage", "ha", "VW Group climate/laddgräns via HA"),
    ("Renault", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Peugeot", "car", "styrbar_skugglage", "ha", "Stellantis climate/laddgräns via HA"),
    ("Citroën", "car", "styrbar_skugglage", "ha", "Stellantis climate/laddgräns via HA"),
    ("Opel", "car", "styrbar_skugglage", "ha", "Stellantis climate/laddgräns via HA"),
    ("Toyota", "car", "lases", "ha", "SOC läses; climate/laddgräns osäkert"),
    ("Lexus", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Ford", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("BYD", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Porsche", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Cupra", "car", "lases", "ha", "läsning; kommandon blockerade sedan 2026"),
    ("Seat", "car", "lases", "ha", "läsning; kommandon blockerade sedan 2026"),
    ("Fiat", "car", "styrbar_skugglage", "ha", "Stellantis climate/laddgräns via HA"),
    ("Jaguar", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("XPeng", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Nio", "car", "saknas", "closed", "inget HA-repo hittat"),
    ("Honda", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Mazda", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Subaru", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    ("Smart", "car", "styrbar_skugglage", "ha", "climate/laddgräns via HA"),
    # --- elmätare (läsning är hela funktionen) ---
    ("Tibber Pulse", "meter", "provad", "ha", "effekt + fasström"),
    ("HomeWizard P1", "meter", "provad", "ha", "effekt + fasström"),
    ("Emporia", "meter", "lases", "ha", "effekt läses via HA"),
    ("Sense", "meter", "lases", "ha", "effekt läses via HA"),
    ("Aeotec", "meter", "lases", "ha", "Home Energy Meter läses via HA"),
    ("Frient", "meter", "lases", "ha", "HAN-mätare läses via HA"),
    ("Kamstrup", "meter", "lases", "ha", "HAN/P1 läses via HA"),
    ("Shelly", "meter", "lases", "ha", "effekt läses via HA"),
    ("Sourceful Zap", "meter", "lases", "ha", "lokal REST effekt per fas"),
)

ROLE_SV = {"battery": "🔋 Husbatteri", "heatpump": "🌡️ Värmepump",
           "charger": "🔌 Laddbox", "solar": "☀️ Solceller",
           "spa": "🛁 Spabad", "car": "🚗 Elbil", "meter": "⚡ Elmätare"}

# Kommandon per roll (contracts.COMMANDS) som en styrbar profil lovar.
ROLE_COMMANDS = {
    "battery": ("apply_intent", "set_mode"),
    "heatpump": ("set_room_temp", "set_curve_offset", "set_operating_mode"),
    "charger": ("set_limit_a", "turn_on", "turn_off"),
    "solar": ("set_export_limit_pct",),
    "spa": ("set_target_temp", "set_economy"),
    "car": ("set_climate",),
    "meter": (),
}


def brand_rows(role=None):
    return [r for r in BRANDS if role is None or r[1] == role]


def declaration(brand, role):
    """Adapterkontrakt-deklaration för ett märke ur registret."""
    import adapter_contract
    row = next((r for r in BRANDS if r[0] == brand and r[1] == role), None)
    if row is None:
        raise ValueError(f"okänt märke: {brand}/{role}")
    _, _, level, path, _desc = row
    contract_role = {"heatpump": "heatpump"}.get(role, role)
    writable = list(ROLE_COMMANDS.get(role, ())) \
        if level in ("provad", "styrbar_skugglage") else []
    return adapter_contract.interface_declaration(
        contract_role, driver=f"{brand.lower().replace(' ', '_')}_{role}",
        name=f"{brand} ({role})", manufacturer=brand, protocol=path,
        verification="tested" if level == "provad" else "experimental",
        writable=writable)


def markeslista_markdown():
    """Genererad märkeslista ur registret — driver aldrig ifrån koden."""
    lines = []
    for role in ("heatpump", "battery", "solar", "meter", "car", "charger", "spa"):
        lines.append(f"### {ROLE_SV[role]}")
        lines.append("")
        for level in LEVELS:
            names = [f"{b} ({desc})" for b, r, lv, _p, desc in BRANDS
                     if r == role and lv == level]
            if names:
                lines.append(f"- **{LEVEL_SV[level]}:** " + " · ".join(names))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------- generiska HA-mappningar
def _blob(e):
    return f"{e.get('n') or ''} {e['e'].replace('_', ' ')}".lower()


def _find(ents, domain, pattern, units=None):
    rx = re.compile(pattern, re.I)
    return next((e for e in ents if e["e"].startswith(domain + ".")
                 and (units is None or e.get("u") in units)
                 and rx.search(_blob(e))), None)


# Lägesalternativ -> avsikt. Bara alternativ entiteten faktiskt erbjuder
# mappas; okända alternativ rörs aldrig.
_MODE_SYNONYMS = {
    "auto": ("auto", "automatic", "self use", "self-use", "self consumption",
             "maximum self consumption", "eco", "normal", "general",
             "smart matching", "net zero", "zero", "load first",
             "general mode", "self powered", "ai schedule"),
    "charge": ("force charge", "forced charge", "charge", "charging",
               "quick charge", "timed charge", "battery first",
               "charge from grid", "command charging", "charge from solar power and grid"),
    "discharge": ("force discharge", "forced discharge", "discharge",
                  "quick discharge", "timed export", "feed-in first",
                  "feed in first", "grid first", "command discharging",
                  "discharge to grid", "selling first"),
    "hold": ("hold", "standby", "backup", "back up", "back-up", "pause",
             "stop charge and discharge", "block discharging",
             "zero charge only", "battery no discharge"),
    "idle": ("idle", "off", "stop"),
}


def _mode_map(select_e):
    """{avsikt: alternativ} ur selectens egna options, eller {}.

    Kräver ett auto-läge (återvägen) plus minst en styrande avsikt —
    utan återväg föreslås ingen styrning.
    """
    options = select_e.get("options") if select_e else None
    if not isinstance(options, list) or not options:
        return {}
    offered = {str(o).strip().lower().replace("_", " "): o for o in options if isinstance(o, str)}
    modes = {}
    for intent, synonyms in _MODE_SYNONYMS.items():
        hit = next((offered[s] for s in synonyms if s in offered), None)
        if hit is not None:
            modes[intent] = hit
    # Sofar Passive Mode: ett läge för extern EMS, effekten sätts separat.
    if "passive mode" in offered and "auto" in modes:
        for intent in ("charge", "discharge", "hold"):
            modes.setdefault(intent, offered["passive mode"])
    if "auto" not in modes or len(modes) < 2:
        return {}
    return modes


def generic_battery_preset(ents, brand=""):
    """Generisk batteristyrning ur HA-entiteter på enheten.

    Vägar, i ordning: lägesväljare med kända alternativ (GivEnergy,
    Zendure, EcoFlow, Anker, Sofar, E3/DC …), force charge/discharge-
    switchar, ladd-/urladdningseffekt som number. Returnerar preset-dict
    för battery_generic eller None när ingen säker styrväg finns.
    """
    sw = lambda e, on: {"service": "switch.turn_on" if on else "switch.turn_off",
                        "data": {"entity_id": e}}
    # 1) Lägesväljare.
    for sel in (e for e in ents if e["e"].startswith("select.")):
        if not re.search(r"mode|strategy|operation|working|ems|control", _blob(sel)):
            continue
        modes = _mode_map(sel)
        if not modes:
            continue
        out = {"name": "generic_ha_battery", "entities": {"mode_select": sel["e"]},
               "modes": modes, "shadow_first": True,
               "note": f"{brand or 'Batteriet'} via Home Assistant: lägena "
                       f"{', '.join(sorted(modes))} kopplas från lägesväljaren. "
                       "Inte provad på riktig hårdvara - börja i skuggläge och "
                       "godkänn först efter verifiering (provskrivning + återläsning)."}
        for key, pat in (("charge_power", r"(force |max |manual )?charge (power|rate)$"),
                         ("discharge_power", r"(force |max |manual )?discharge (power|rate)$")):
            num = _find(ents, "number", pat, units=("W", "kW"))
            if num:
                out["entities"][key] = num["e"]
        return out
    # 2) Force charge/discharge-switchar.
    chg = _find(ents, "switch", r"force charg|forced charg|passive charge control|ac charge")
    dis = _find(ents, "switch", r"force discharg|forced discharg|passive discharge control|enable discharge")
    if chg and dis:
        modes = {"auto": [sw(chg["e"], False), sw(dis["e"], False)],
                 "charge": [sw(dis["e"], False), sw(chg["e"], True)],
                 "discharge": [sw(chg["e"], False), sw(dis["e"], True)]}
        return {"name": "generic_ha_battery", "entities": {}, "modes": modes,
                "shadow_first": True,
                "note": f"{brand or 'Batteriet'} via Home Assistant: force charge/discharge-"
                        "switchar kopplas som laddning/urladdning. Inte provad på riktig "
                        "hårdvara - börja i skuggläge."}
    return None


# Switchar som aldrig är start/stopp på en laddbox.
_CHARGER_SWITCH_EXCLUDE = re.compile(
    r"eco|limiter|limit|rfid|schedule|schema|lock|alarm|garage|led|light|"
    r"display|availability|available|internet|wifi|bluetooth", re.I)


def generic_charger_preset(ents, brand=""):
    """Generisk laddboxstyrning: status + säker switch/lägesväljare +
    strömgräns i A + effekt. Eco/limiter/RFID/schema-switchar väljs aldrig.
    """
    status = _find(ents, "sensor", r"status|charging state|state$")
    if not status:
        return None
    out = {"status": status["e"]}
    switch = next((e for e in ents if e["e"].startswith("switch.")
                   and not _CHARGER_SWITCH_EXCLUDE.search(_blob(e))
                   and re.search(r"charg|enable|start|pause|resume|on.?off|laddar|laddning",
                                 _blob(e))), None)
    mode = None
    if not switch:
        for sel in (e for e in ents if e["e"].startswith("select.")):
            opts = {str(o).strip().lower(): o for o in (sel.get("options") or [])
                    if isinstance(o, str)}
            on = next((opts[k] for k in ("on", "always_on", "charging", "charge") if k in opts), None)
            off = next((opts[k] for k in ("off", "always_off", "paused", "pause", "stop") if k in opts), None)
            if on and off:
                mode = (sel, on, off)
                break
    if switch:
        out["switch"] = switch["e"]
    elif mode:
        out["mode_select"], out["mode_on"], out["mode_off"] = mode[0]["e"], mode[1], mode[2]
    else:
        return None
    limits = [e for e in ents if e["e"].startswith("number.")
              and e.get("u") == "A"
              and re.search(r"current|ström|ampere", _blob(e))
              and not re.search(r"icp|installation|available|phase|fas|"
                                r"min[ _]?(charge[ _]?)?(current|laddstr)|min_laddstr",
                                _blob(e))]
    limit = next((e for e in limits
                  if re.search(r"max[ _]?(charge[ _]?)?(current|laddstr)|charger[ _]?max",
                               _blob(e))), None) or (limits[0] if limits else None)
    if limit:
        out["current_limit"] = limit["e"]
    power = _find(ents, "sensor", r"charging power|charge power|laddeffekt|power$", units=("W", "kW"))
    if power:
        out["power"] = power["e"]
    return {"name": "generic_ha_charger", "entities": out, "complete": True,
            "shadow_first": True,
            "note": f"{brand or 'Laddboxen'} via Home Assistant: start/stopp och "
                    + ("strömgräns kopplas. " if limit else "ingen strömgräns hittades, bara på/av. ")
                    + "Inte provad på riktig hårdvara - börja i skuggläge. "
                      "Stödjer boxen OCPP 1.6J kan den också kopplas direkt mot "
                      "EnergyWizards inbyggda OCPP-server."}


# SG Ready: fyra lägen. Select-alternativ eller två switchar (relä 1/2).
_SG_READY_OPTIONS = {
    "block": ("block", "blocked", "evu", "lock", "off", "1"),
    "normal": ("normal", "standard", "2"),
    "extra": ("extra", "recommended", "boost", "3"),
    "max": ("max", "maximum", "force", "4"),
}


def sg_ready_preset(ents):
    """SG Ready-lägesväljare ur HA-entiteter, eller None."""
    for sel in (e for e in ents if e["e"].startswith("select.")):
        if not re.search(r"sg.?ready|smart.?grid", _blob(sel)):
            continue
        offered = {str(o).strip().lower(): o for o in (sel.get("options") or [])
                   if isinstance(o, str)}
        modes = {}
        for intent, synonyms in _SG_READY_OPTIONS.items():
            hit = next((offered[s] for s in synonyms if s in offered), None)
            if hit is not None:
                modes[intent] = hit
        if "normal" in modes and len(modes) >= 3:
            return {"name": "sg_ready", "entities": {"mode_select": sel["e"]},
                    "modes": modes, "shadow_first": True,
                    "note": "SG Ready: fyra lägen (block/normal/extra/max) kopplas från "
                            "lägesväljaren. Inte provad på riktig pump - börja i skuggläge."}
    return None


# ------------------------------------------------- ekosystemet återanvänds
# Emil 2026-12-20: hitta märkenas egna repository/integrationer och
# använd dem utan att skriva egen kod. HA-integrationer installeras av
# användaren i HA; EW använder entiteter/tjänster via tunn profil och
# kopierar aldrig integrationer. HACS-dörren guidar till rätt
# integration per märke. Homey: Athom-apparnas enheter via manager:api
# först, egna drivrutiner bara för luckor. FTW Lua-katalogen återanvänds
# redan (smartbox/ftw_drivers). Licens: MIT/Apache-kod kan återanvändas
# med attribution även slutet; AGPL bara i öppna basen, aldrig i den
# slutna Homey-appen. Egen kod är bara limmet: igenkänning,
# adapterkontrakt, säkerhet, verifiering, plan.
REUSE = {
    "Huawei": ("wlcrs/huawei_solar (HACS)", "AGPL-3.0, bara öppna basen"),
    "SolaX": ("wills106/homeassistant-solax-modbus (HACS)", "Apache-2.0"),
    "Solis": ("Pho3niX90/solis_modbus (HACS)", "se repo"),
    "Growatt": ("wills106/homeassistant-solax-modbus (HACS)", "Apache-2.0"),
    "Sofar": ("HA core sofar + wills106 solax-modbus Sofar-plugin", "Apache-2.0/core"),
    "GivEnergy": ("GivTCP add-on (MQTT) / givenergy-local (HACS)", "se repo"),
    "Zendure": ("windsurf/hassio-zendure-restapi (HACS)", "se repo"),
    "EcoFlow": ("shuette42/ecoflow-energy-ha (HACS)", "se repo"),
    "Anker Solix": ("Anker Solix Official (HACS) / thomluther/ha-anker-solix", "se repo"),
    "E3/DC": ("torbennehmer/hacs-e3dc RSCP (HACS)", "se repo"),
    "Fronius": ("redpomodoro/fronius_modbus (HACS)", "se repo"),
    "FoxESS": ("nathanmarlor/foxess_modbus + macxq/foxess-ha (HACS)", "se repo"),
    "Sigenergy": ("TypQxQ/Sigenergy-Local-Modbus (HACS)", "se repo"),
    "SAJ": ("stanus74/home-assistant-saj-h2-modbus (HACS)", "se repo"),
    "AlphaESS": ("senalse/ha-alphaess-modbus (HACS)", "se repo"),
    "GoodWe": ("HA core goodwe", "core"),
    "SolarEdge": ("WillCodeForCats/solaredge-modbus-multi (HACS)", "se repo"),
    "Emaldo": ("wertigpar/ha-emaldo (HACS)", "se repo"),
    "Sonnen": ("weltmeyer/ha_sonnenbatterie (HACS)", "se repo"),
    "Victron": ("sfstar/hass-victron (HACS)", "se repo"),
    "HomeWizard": ("HA core homewizard", "core"),
    "Solinteg": ("wills106/homeassistant-solax-modbus (HACS)", "Apache-2.0"),
    "Sungrow": ("mkaiser Sungrow-SHx Modbus YAML", "se repo"),
    "Tesla Powerwall": ("HA core tesla_fleet/teslemetry", "core"),
    "Kostal": ("HA core kostal_plenticore", "core"),
    "SMA": ("HA core sma (läsning) + FTW sma.lua Modbus", "core/FTW"),
    "Felicity": ("ha_felicity (HACS, egen EMS)", "se repo"),
    "BYD": ("bbr111/byd_hvs (läsning) + växelriktarens integration", "se repo"),
    "Pylontech": ("växelriktarens integration (PYLON CAN/RS485)", "-"),
    "Enphase": ("HA core enphase_envoy (läsning)", "core"),
    "IVT": ("HA climate via Rego/myUplink-community", "se repo"),
    "Bosch": ("myUplink / HA climate", "se repo"),
    "Vaillant": ("myVaillant community (HACS) climate", "se repo"),
    "Viessmann": ("HA core vicare climate", "core"),
    "CTC": ("CTC Local Easyconf/BMS community climate", "se repo"),
    "Daikin": ("HA core daikin/onecta climate", "core"),
    "Mitsubishi": ("HA core melcloud climate", "core"),
    "Panasonic": ("HeishaMon lokal HTTP", "se repo"),
    "Alfen": ("OCPP 1.6J inbyggd server / HA ocpp", "OCPP"),
    "KEBA": ("HA core keba / OCPP 1.6J", "core/OCPP"),
    "CTEK": ("OCPP 1.6J inbyggd server", "OCPP"),
    "myenergi zappi": ("myenergi community (HACS)", "se repo"),
    "Tesla Wall Connector": ("HA-entiteter / bilens laddgräns", "core"),
    "Easee": ("HA core easee", "core"),
    "Zaptec": ("custom-components/zaptec (HACS)", "se repo"),
    "Wallbox": ("HA core wallbox", "core"),
    "NexBlue": ("HA core nexblue", "core"),
    "Charge Amps": ("hass-chargeamps (HACS)", "se repo"),
    "GARO": ("garo_wallbox (HACS)", "se repo"),
    "DEFA": ("ha-defa-power (HACS)", "se repo"),
    "Jacuzzi": ("SmartTub community climate (HACS)", "se repo"),
    "Bestway": ("Bestway community climate (HACS)", "se repo"),
    "Balboa": ("HA core balboa / BWA MQTT", "core"),
    "Gecko": ("HA gecko-integration", "se repo"),
}


def reuse_for(brand):
    return REUSE.get(brand, ("HA-integration för märket (användaren installerar i HA/HACS)",
                             "integrationens egen licens; EW kopierar ingen kod"))


def reuse_markdown():
    lines = ["| Märke | Roll | Nivå | Repo/integration som används | Licens |",
             "|---|---|---|---|---|"]
    for brand, role, level, _path, _desc in BRANDS:
        repo, lic = reuse_for(brand)
        lines.append(f"| {brand} | {role} | {LEVEL_SV[level]} | {repo} | {lic} |")
    return "\n".join(lines) + "\n"


# ------------------------------------------------ datadrivna profiler
# Profil = integration, entitetsmönster, kommandon, återställning,
# fällor, adapterkontrakt, skuggläge. Genereras ur registret ovan —
# inget handkod per märke. Facit: repo-per-märke-matrisen 2026-12-20.
ENTITY_PATTERNS = {
    "battery": ("select.*mode* (auto/charge/discharge/hold-alternativ)",
                "number.*charge*power/rate (W)", "number.*discharge*power/rate (W)",
                "switch force charge/discharge", "sensor SOC %", "sensor batteri-effekt W"),
    "heatpump": ("climate.* (rumsbörvärde)", "water_heater.* (varmvatten)",
                 "number kurvförskjutning", "select SG Ready block/normal/extra/max"),
    "charger": ("sensor status", "switch laddning (aldrig eco/RFID/schema)",
                "number strömgräns A", "sensor laddeffekt W", "OCPP 1.6J SetChargingProfile"),
    "solar": ("sensor soleffekt W", "number exportgräns W/%"),
    "spa": ("climate/water_heater måltemperatur", "select range low/high eller preset eco"),
    "car": ("sensor SOC %", "climate.*", "number laddgräns %"),
    "meter": ("sensor effekt W", "sensor fasström A"),
}
RESTORE = {
    "battery": "auto-läge (Self Use/Eco/Automatic) — krävs i profilen, annars ingen styrning",
    "heatpump": "normalt börvärde / SG Ready normal",
    "charger": "strömgräns släpps, laddning tillåts",
    "solar": "exportgräns tas bort (max)",
    "spa": "eco av, normalt mål",
    "car": "climate av, laddgräns orörd",
    "meter": "-",
}
PITFALLS = {
    "battery": "installatör måste slå på Modbus/styrning på flera märken; en Modbus-master; egen AI/schema av (dubbelstyrning); entiteter avstängda som standard slås på av användaren",
    "heatpump": "en Modbus-klient (Husdata/CTC); molnkvoter (Vaillant/Viessmann/Daikin); luft/luft säljs aldrig som luft/vatten; SG Ready tvångsläge används aldrig",
    "charger": "OCPP ger start/stopp+strömgräns, inte fasbyte; DEFA bara OCPP 2.0; molnboxar kan rate-limita strömändringar",
    "solar": "exportgräns kan kräva installatör; flash-slitage på äldre APsystems (max var 300 s)",
    "spa": "app-/firmwarebyten kan bryta inloggning (Bestway, Arctic, Gecko in.touch2-moln 2028)",
    "car": "inofficiella app-API:er kan brytas (VW 2026); pollning 15-30 min; aldrig enda vägen för kritiskt",
    "meter": "lokal mätare före moln för säkringsvakt i realtid",
}


def profile(brand, role):
    """Datadriven profil för ett märke ur registret."""
    row = next((r for r in BRANDS if r[0] == brand and r[1] == role), None)
    if row is None:
        raise ValueError(f"okänt märke: {brand}/{role}")
    _, _, level, path, desc = row
    repo, lic = reuse_for(brand)
    return {
        "brand": brand, "role": role, "level": level, "path": path,
        "integration": repo, "license": lic, "description": desc,
        "entity_patterns": ENTITY_PATTERNS[role],
        "commands": ROLE_COMMANDS[role] if level in ("provad", "styrbar_skugglage") else (),
        "restore": RESTORE[role], "pitfalls": PITFALLS[role],
        "shadow_first": level == "styrbar_skugglage",
        "verification": "provskrivning + återläsning + ägarens påslag",
        "fallback": "släpper enheten till normalläge vid fel/timeout",
        "declaration": declaration(brand, role),
        "test_house_needed": level == "styrbar_skugglage",
    }


def profiles(role=None):
    return [profile(b, r) for b, r, *_ in BRANDS if role is None or r == role]


# ------------------------------------------- Docker/WD installationskort
# Docker-EW kör utanför HA: integrationen bor i HA, token skapas i HA
# och klistras bara in lokalt i EW. WD kan inte installera HACS-
# integrationer åt användaren (kräver HA-admin) och lovar aldrig det.
# Utan HA: direktväg OCPP/Modbus/MQTT där den finns, annars ärligt.
REPO_URLS = {
    "Huawei": "https://github.com/wlcrs/huawei_solar",
    "SolaX": "https://github.com/wills106/homeassistant-solax-modbus",
    "Solis": "https://github.com/Pho3niX90/solis_modbus",
    "GivEnergy": "https://github.com/britkat1980/giv_tcp",
    "Zendure": "https://github.com/Zendure/Zendure-HA",
    "EcoFlow": "https://github.com/shuette42/ecoflow-energy-ha",
    "Anker Solix": "https://github.com/anker-charging/ha-anker-solix-official",
    "E3/DC": "https://github.com/torbennehmer/hacs-e3dc",
    "FoxESS": "https://github.com/nathanmarlor/foxess_modbus",
    "Sigenergy": "https://github.com/TypQxQ/Sigenergy-Local-Modbus",
    "Fenecon": "https://github.com/Lamarqe/ha_openems",
    "IVT": "https://github.com/SoftwareSchmied/ha-bosch-buderus-heating",
    "Bosch": "https://github.com/SoftwareSchmied/ha-bosch-buderus-heating",
    "Vaillant": "https://github.com/signalkraft/mypyllant-component",
    "Ecoforest": "https://github.com/bytestorm/ecoforest_ecogeo",
    "Aira": "https://github.com/Invy55/ha-airahome",
    "Zaptec": "https://github.com/custom-components/zaptec",
    "myenergi zappi": "https://github.com/CJNE/ha-myenergi",
    "Jacuzzi": "https://www.home-assistant.io/integrations/smarttub/",
    "Bestway": "https://github.com/cdpuk/ha-bestway",
    "MSpa": "https://github.com/DTekNO/mspa-homeassistant",
    "Intex": "https://github.com/mathieu-mp/homeassistant-intex-spa",
    "Arctic Spas": "https://github.com/riversen/arctic_spa",
}
ENABLE_ENTITIES = {
    "battery": ("lägesväljaren (mode/operation mode)", "ladd-/urladdningseffekt (W)",
                "SOC och batteri-effekt"),
    "heatpump": ("climate-entiteten (rumsbörvärde)", "ute-/innetemperatur",
                 "varmvatten om den finns"),
    "charger": ("status", "laddningsswitch eller lägesväljare", "strömgräns (A)", "laddeffekt (W)"),
    "solar": ("soleffekt (W)", "exportgräns om den finns"),
    "spa": ("climate/water_heater måltemperatur", "aktuell vattentemperatur"),
    "car": ("SOC", "climate", "laddgräns om den finns"),
    "meter": ("effekt (W)", "fasström (A)"),
}
DIRECT_PATH = {
    "ocpp": "Utan Home Assistant: koppla laddboxen direkt mot EnergyWizards inbyggda OCPP 1.6J-server (port 9000, hemnätverket).",
    "modbus": "Utan Home Assistant: direkt Modbus/SunSpec där profilen säger det; annars behövs HA-integrationen.",
    "mqtt": "Utan Home Assistant: MQTT direkt där profilen säger det; annars behövs HA-integrationen.",
    "sg_ready": "Utan Home Assistant: SG Ready med två reläer (block/normal/extra, aldrig tvångsläget).",
}


_BRAND_ALIAS = {"myenergi": "myenergi zappi", "Spabad": "Jacuzzi", "OCPP": "Alfen"}


def install_card(brand, role, has_ha=True):
    """WD-kort: rätt integration, länk, entiteter att slå på, fällor, nästa steg."""
    brand = _BRAND_ALIAS.get(brand, brand)
    prof = profile(brand, role)
    steps = []
    if has_ha and prof["level"] in ("lases", "saknas"):
        steps = [
            f"Installera {prof['integration']} i Home Assistant (HACS eller HA core). "
            "EnergyWizard kan inte installera den åt dig - det kräver HA-admin.",
            "Slå på entiteterna nedan i integrationen (vissa är avstängda som standard).",
            "Tryck Sök i mitt hem igen och godkänn förslaget. "
            + ("EnergyWizard läser bara det här märket och föreslår ingen styrning."
               if prof["level"] == "lases" else
               "Det finns ingen lokal väg ännu, så EnergyWizard kan varken läsa eller styra den här vägen."),
        ]
    elif has_ha:
        steps = [
            f"Installera {prof['integration']} i Home Assistant (HACS eller HA core). "
            "EnergyWizard kan inte installera den åt dig - det kräver HA-admin.",
            "Slå på entiteterna nedan i integrationen (vissa är avstängda som standard).",
            "Docker: EnergyWizard kör utanför HA. Skapa en långlivad token i HA och "
            "klistra in den bara lokalt i EnergyWizard, aldrig i molnet.",
            "Tryck Sök i mitt hem igen och godkänn förslaget. Aktiv styrning "
            "är standard när verifiering och provskrivning är gröna; "
            "skuggläge går att välja i stället.",
        ]
    else:
        steps = [DIRECT_PATH.get(prof["path"],
                                 "Utan Home Assistant finns ingen styrväg för det här märket ännu. "
                                 "Installera Home Assistant + integrationen, eller kör i skuggläge/läsning.")]
    return {
        "brand": brand, "role": role, "level": prof["level"],
        "integration": prof["integration"], "link": REPO_URLS.get(brand),
        "enable_entities": list(ENABLE_ENTITIES[role]),
        "pitfalls": prof["pitfalls"] + " " + prof["description"],
        "steps": steps, "auto_install": False,
    }


# ------------------------------------------------------- standardmotorer
# OCPP är laddboxstandard — batterier/värmepumpar talar inte OCPP.
# Ingen egen protokollserver som enheterna inte talar byggs.
STANDARDS = {
    "battery": "Modbus/SunSpec (register) via HA-integration eller direktdrivrutin; OCPP gäller inte batterier",
    "solar": "Modbus/SunSpec exportgräns; OCPP gäller inte växelriktare",
    "heatpump": "SG Ready fyra lägen; EEBus/Matter/OpenADR där pumpen/integrationen exponerar det via HA-entiteter",
    "charger": "OCPP 1.6J mot inbyggd server (start/stopp + strömgräns, inte fasbyte)",
    "spa": "HA climate/water_heater (ingen egen standardserver)",
    "car": "HA climate/laddgräns; laddning styrs via laddboxen (OCPP/HA)",
    "meter": "P1/HAN/Zigbee/Z-Wave läsning via HA",
}
