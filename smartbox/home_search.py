"""Sök i mitt hem A (#1012 #1013 #1014 #1016 #1018).

Emil valde variant A (artefakt energywizard-sok-i-mitt-hem-forslag): en knapp
söker parallellt i Home Assistant, MQTT, Modbus och lokala nätverket, samma
fysiska enhet blir ETT kort med förslag först, och ägaren (vägen som får
styra) är explicit — andra vägen är bara läsning/reserv, aldrig
dubbelstyrning.

Modulen är mest ren logik (dedupe, rekommendation, profiler, energipanel,
historikbevis, förkontroll, supportpaket) så den går att testa syntetiskt.
Proberna längst ner är läsande, taktbegränsade och körs bara efter
användarens samtycke i webben; de skriver aldrig något hos enheterna.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import statistics
import struct
import time

SOURCES = ("ha", "mqtt", "modbus", "lan", "http", "ftw")
SOURCE_NAMES = {"ha": "Home Assistant", "mqtt": "MQTT", "modbus": "Modbus",
                "lan": "Lokala nätverket", "http": "Lokalt API",
                "ftw": "FTW-drivrutin (direkt)"}

# ---------------------------------------------------------------- profiler
# #1018: känd profil = hela mappningen föreslås på en gång. verified_houses
# är ärligt: 0 betyder overifierad profil, skuggläge först, aldrig gissad
# styrning från liknande modell.
PROFILES = (
    # #1047: Genesis-plattformen (Sigrin/Calibra/Atlas) har INTE Husdatas
    # registermapp - den profilen nedan får aldrig träffa dem, så den här
    # står först och husdata-matchningen utesluter modellerna uttryckligen.
    {"id": "thermia_sigrin", "kind": "heat_pump", "maker": "Thermia",
     "match": r"sigrin|calibra|thermia.*(genesis|atlas)|(genesis|atlas).*thermia",
     "driver": "ha_entities", "preset": "thermia_sigrin", "verified_houses": 0,
     "mapping": {"room_target": "komfortratt (number) eller climate-entitet",
                 "water_start": "varmvatten start (number)",
                 "water_stop": "varmvatten stopp (number) eller water_heater (bara stopp)",
                 "outdoor_temp": "utegivare", "indoor_temp": "rumsgivare",
                 "forward_temp": "framledning", "water_temp": "varmvattentemperatur"},
     "pitfalls": "Overifierad profil (0 verifierade hus): skuggläge först. Aldrig Husdata/Modbus-registermappen - Genesis-plattformen (Sigrin/Calibra/Atlas) pratar inte den. Komfortratten är inte rumstemperatur: kalibrera med target_offset_c och wheel_normal (skrivning kläms till wheel_normal ±3). Varmvattenläget Smart/Extra/Off byts aldrig av EnergyWizard - står pumpen i Off värms inget varmvatten oavsett start/stopp."},
    # #1048: Qvantum har egna givarkoder - NIBE-mappningen (BT2 = framledning)
    # och generic_climate är båda fel väg för den.
    {"id": "qvantum_qe6", "kind": "heat_pump", "maker": "Qvantum",
     "match": r"qvantum",
     "driver": "ha_entities", "preset": "qvantum_qe6", "verified_houses": 0,
     "mapping": {"room_target": "climate-entitet eller rumsbörvärde (number)",
                 "water_heater": "water_heater-entitet (bara stopp, start kan inte sättas)",
                 "indoor_temp": "rumsgivare (BT2 är inne på Qvantum)",
                 "outdoor_temp": "utegivare", "forward_temp": "framledning (aldrig BT2)",
                 "water_temp": "varmvattentemperatur"},
     "pitfalls": "Overifierad profil (0 verifierade hus): skuggläge först. BT2 är innetemperatur på Qvantum, inte framledning som på NIBE - koppla aldrig NIBE:s BT-mappning eller generic_climate. room_temp_external är en extern givaringång och får aldrig skrivas som rumsbörvärde. Varmvatten via water_heater kan bara sätta stopp/mål; start svarar ärligt False."},
    {"id": "husdata_thermia", "kind": "heat_pump", "maker": "Husdata",
     "match": r"^(?!.*(sigrin|genesis|calibra|atlas)).*(husdata|thermia.*modbus|modbus.*thermia)",
     "driver": "thermia_husdata", "verified_houses": 2,
     "mapping": {"outdoor_temp": "register", "room_temp": "register",
                 "curve_offset": "register (styr)"},
     "pitfalls": "En Modbus-klient i taget: pollar Home Assistant redan pumpen ska den vägen väljas eller HA-pollningen stängas av. Gäller aldrig Thermia Genesis/Sigrin/Calibra/Atlas - de har egen profil (thermia_sigrin via HA-entiteter)."},
    {"id": "thermiq", "kind": "heat_pump", "maker": "ThermIQ",
     "match": r"thermiq", "driver": "thermiq", "verified_houses": 1,
     "mapping": {"outdoor_temp": "sensor.<prefix>_outdoor_t",
                 "room_temp": "sensor.<prefix>_indoor_t"},
     "pitfalls": "MQTT-topics måste vara kända och availability svara, annars är HA-omslaget tryggare."},
    {"id": "heishamon", "kind": "heat_pump", "maker": "HeishaMon",
     "match": r"heishamon|panasonic.*aquarea", "driver": "heishamon",
     "verified_houses": 0,
     "mapping": {"outdoor_temp": "/json", "room_temp": "/json"},
     "pitfalls": "Overifierad profil: skuggläge först."},
    {"id": "ferroamp", "kind": "battery", "maker": "Ferroamp",
     "match": r"ferroamp", "driver": "ferroamp_modbus", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"power": "Modbus TCP (EnergyHub)",
                 "soc": "Modbus TCP (EnergyHub)"},
     "pitfalls": "Egen Modbus-drivrutin (ferroamp_modbus) kan styra, men är "
                 "overifierad på riktig hårdvara (0 verifierade hus): "
                 "skuggläge först, styrning bara med uttryckligt opt-in i "
                 "Inställningar → Styrning (Ferroamp-kortet) eller "
                 "YAML (control: styr + default_mode_verified efter "
                 "driftsättning på plats; MQTT-transport kräver dessutom "
                 "egen mqtt_control_verified). Modbus måste vara påslaget "
                 "av Ferroamp support."},
    {"id": "easee", "kind": "charger", "maker": "Easee",
     "match": r"easee", "driver": "easee", "verified_houses": 2,
     "mapping": {"status": "statusgivare", "power": "effektgivare",
                 "lifetime_kwh": "livstidsenergi"},
     "pitfalls": "Serienumret behövs för tjänsterna; molnväg, så lokal mätare går före som huvudmätare."},
    {"id": "tibber_pulse", "kind": "meter", "maker": "Tibber",
     "match": r"tibber.*pulse|pulse.*tibber", "driver": "ha_entities",
     "verified_houses": 3,
     "mapping": {"power": "effektgivare (W)", "energy": "energi (kWh)"},
     "pitfalls": "Bästa huvudmätaren när den finns: sitter på inkommande el."},
    {"id": "homewizard_p1", "kind": "meter", "maker": "HomeWizard",
     "match": r"homewizard", "driver": "ha_entities", "verified_houses": 1,
     "mapping": {"power": "effektgivare (W)", "energy": "energi (kWh)"},
     "pitfalls": "Lokal P1-mätare: bra huvudmätare."},
    {"id": "growatt", "kind": "solar", "maker": "Growatt",
     "match": r"growatt", "driver": "ha_entities", "verified_houses": 1,
     "mapping": {"power": "soleffekt (W)", "energy": "solenergi (kWh)"},
     "pitfalls": "Två växelriktare behöver en summa-hjälpare; molnintegrationen kan vara långsam."},
    {"id": "shelly", "kind": "meter", "maker": "Shelly",
     "match": r"shelly", "driver": "ha_entities", "verified_houses": 1,
     "mapping": {"power": "effektgivare (W)", "energy": "energi (kWh)"},
     "pitfalls": "Delmätare om den inte sitter på inkommande el."},
    {"id": "go_e", "kind": "charger", "maker": "go-e",
     "match": r"go-?e\b|goecharger", "driver": "ha_entities",
     "verified_houses": 1,
     "mapping": {"status": "statusgivare", "power": "effektgivare"},
     "pitfalls": "Laddboxens mätare är aldrig husets huvudmätare."},
    {"id": "fronius", "kind": "solar", "maker": "Fronius",
     "match": r"fronius", "driver": "ha_entities", "verified_houses": 0,
     "mapping": {"power": "soleffekt (W)"},
     "pitfalls": "Overifierad profil: skuggläge först."},
    {"id": "zeekr_7x", "kind": "car", "maker": "Zeekr",
     "match": r"zeekr", "driver": "generic_ev", "verified_houses": 0,
     "mapping": {"soc": "sensor.<prefix>_battery_level", "range": "sensor.<prefix>_range",
                 "plugged_in": "binary_sensor.<prefix>_plugged_in"},
     "pitfalls": "Overifierad profil (#1029): bilen måste finnas i Home Assistant först "
                 "(community-integration, en session i taget mot Zeekr-appen). 7X Long Range "
                 "föreslås som 95 kWh användbart, bekräfta alltid. Skuggläge först."},
    {"id": "fox_a_charger", "kind": "charger", "maker": "FoxESS",
     "match": r"fox ?ess.*(a ?(7300|011|022)|a[- ]series|ev ?charger)|(a ?(7300|011|022)|ev ?charger).*fox",
     "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "statusgivare", "switch": "charge control/charging",
                 "current_limit": "session_current_limit (OCPP) eller max charging current (Modbus)"},
     "pitfalls": "Foxcloud ger bara växelriktare/batteri i HA, aldrig laddboxen. Laddboxen "
                 "styrs via OCPP 1.6J (inte 2.0.1, firmwarefel i strömgränsen) eller Modbus TCP. "
                 "Overifierad profil (#1029): skuggläge först."},
    {"id": "huawei_luna", "kind": "battery", "maker": "Huawei",
     "match": r"huawei|luna2000|sun2000",
     "driver": "huawei", "verified_houses": 0,
     "mapping": {"soc": "sensor.<prefix>_state_of_capacity",
                 "power": "batterieffekt (W)",
                 "max_discharge_power": "number.<prefix>_maximum_discharging_power (håll)"},
     "pitfalls": "Egen drivrutin med håll (urladdningsgräns 0, solen får ladda). "
                 "Effektgräns-entiteterna kräver 'parameter configuration' på i "
                 "huawei_solar-integrationen, annars stöds inte håll. "
                 "Overifierad profil: skuggläge först."},
    {"id": "solax_battery", "kind": "battery", "maker": "SolaX",
     "match": r"solax",
     "driver": "generic", "preset": "solax_modbus_solax", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"soc": "sensor.<prefix>_battery_capacity (laddnivå i %, "
                        "trots namnet aldrig batteriets storlek)",
                 "power": "batterieffekt (W)",
                 "capacity_kwh": "sensor.<prefix>_battery_install_capacity "
                                 "eller _battery_system_installed_capacity "
                                 "(kWh, ofta avstängd som standard)"},
     "pitfalls": "Via wills106/homeassistant-solax-modbus i Home Assistant: "
                 "en Modbus-master i taget, så EnergyWizard läser och styr "
                 "via HA-entiteterna i stället för direkt mot växelriktaren. "
                 "Gen4-6 styrs med Charger Use Mode + Manual Mode Select, "
                 "Gen2 bara med Charger Use Mode och vidöppna laddfönster "
                 "(tiderna skrivs aldrig om). Installerad kapacitet är "
                 "avstängd som standard på flera generationer: slå på "
                 "entiteten i Home Assistant eller fyll i batteriets "
                 "storlek för hand. Overifierad profil (0 verifierade "
                 "hus): skuggläge först."},
    {"id": "solis_battery", "kind": "battery", "maker": "Solis",
     "match": r"solis",
     "driver": "generic", "preset": "solis_modbus", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"soc": "sensor.<prefix>_battery_soc eller "
                        "_remaining_battery_capacity (laddnivå i %, "
                        "aldrig batteriets storlek)",
                 "power": "batterieffekt (W)",
                 "capacity_kwh": "batteriets storlek i kWh, fylls i för "
                                 "hand om ingen kapacitetsgivare finns"},
     "pitfalls": "Via solis_modbus i Home Assistant: RC Force "
                 "Charge/Discharge med effekt i W, omskriven före RC "
                 "Timeout. Växelriktarens eget Storage Mode rörs aldrig. "
                 "Datalogger-modellen avgör om Modbus TCP fungerar alls, "
                 "och direktanslutning kan slå ut SolisCloud: en "
                 "Modbus-master i taget. Overifierad profil "
                 "(0 verifierade hus): skuggläge först."},
    {"id": "zaptec", "kind": "charger", "maker": "Zaptec",
     "match": r"zaptec",
     "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "driftläge/statusgivare",
                 "current_limit": "number.<prefix>_max_laddstrom",
                 "power": "sensor.<prefix>_total_laddeffekt"},
     "pitfalls": "Entiteterna 'max laddström' och 'total laddeffekt' måste vara "
                 "aktiverade i Home Assistant, annars kan strömgränsen inte sättas. "
                 "Overifierad profil: skuggläge först."},
    {"id": "polestar", "kind": "car", "maker": "Polestar",
     "match": r"polestar",
     "driver": "generic_ev", "verified_houses": 0,
     "mapping": {"soc": "sensor.<prefix>_battery_charge_level",
                 "plugged_in": "binary_sensor.<prefix>_charging_connection_status"},
     "pitfalls": "Bilen läses via Home Assistant; laddningen styrs via laddboxen. "
                 "Overifierad profil: skuggläge först."},
    {"id": "wallbox", "kind": "charger", "maker": "Wallbox",
     "match": r"(?<!garo )\bwallbox\b", "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "sensor.<prefix>_status_description",
                 "switch": "switch.<prefix>_pause_resume",
                 "current_limit": "number.<prefix>_max_charging_current (A)",
                 "power": "sensor.<prefix>_charging_power (kW)"},
     "pitfalls": "Molnväg (MyWallbox, ~90 s uppdatering). Max ICP current är "
                 "lastbalanseringens tak, inte laddgränsen. Paus kan avsluta boxens eget "
                 "schema/Eco-Smart. Overifierad profil: skuggläge först."},
    {"id": "nexblue", "kind": "charger", "maker": "NexBlue",
     "match": r"nex ?blue", "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "sensor.<prefix>_charging_state",
                 "switch": "switch.<prefix>_charging",
                 "current_limit": "number.<prefix>_current_limit (A, dynamisk)",
                 "power": "sensor.<prefix>_charging_power (kW)"},
     "pitfalls": "Molnväg. Den dynamiska strömgränsen kan enligt HA-dokumentationen bara "
                 "ändras under pågående laddning. NexBlue Zen är en smartmätare, ingen laddbox. "
                 "Overifierad profil: skuggläge först."},
    {"id": "chargeamps", "kind": "charger", "maker": "Charge Amps",
     "match": r"charge ?amps", "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "sensor.<prefix>_status", "switch": "uttagets switch",
                 "current_limit": "number max strömgräns (A) om den finns, annars "
                                  "tjänsten chargeamps.set_max_current (föreslås automatiskt)",
                 "power": "sensor.<prefix>_power (W)"},
     "pitfalls": "Molnväg via hass-chargeamps (API-nyckel). Äldre integration saknar "
                 "number-gräns; då föreslår skanningen tjänsten chargeamps.set_max_current "
                 "automatiskt (chargepoint ur enhetens identifierare, connector ur vald "
                 "switch). Flera boxar/uttag: kontrollera att förslaget pekar på rätt uttag. "
                 "Overifierad profil: skuggläge först."},
    {"id": "garo_wallbox", "kind": "charger", "maker": "GARO",
     "match": r"\bgaro\b", "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "laddstatussensor", "mode_select": "select On/Off/Schedule",
                 "current_limit": "number.<prefix>_current_limit (A)",
                 "power": "effektsensor (W)"},
     "pitfalls": "Lokal väg via garo_wallbox (GLB); Entity Pro stöds inte av den "
                 "integrationen. Charge limiter-switchen är inte start/stopp. Stäng av "
                 "boxens eget schema. Overifierad profil: skuggläge först."},
    {"id": "defa_power", "kind": "charger", "maker": "DEFA",
     "match": r"\bdefa\b", "driver": "generic", "verified_houses": 0,
     "mapping": {"status": "sensor.<prefix>_charging_state",
                 "current_limit": "number.<prefix>_ampere (A, min 6)"},
     "pitfalls": "Molnväg via ha-defa-power (CloudCharge); eRange bara delvis stödd. "
                 "Integrationens dokumentation namnger inte start/stopp-entiteten, så den "
                 "gissas aldrig. Overifierad profil: skuggläge först."},
    {"id": "opendtu", "kind": "solar", "maker": "OpenDTU",
     "match": r"opendtu|ahoydtu", "driver": "ha_entities",
     "verified_houses": 0,
     "mapping": {"power": "MQTT soleffekt (W)"},
     "pitfalls": "MQTT-vägen vinner bara med kända topics och availability."},
    # Alla märken styrbara i skuggläge (2026-12-20): tunna profiler mot
    # integrationernas dokumenterade entiteter. Användaren installerar
    # integrationen i HA (HACS-dörren guidar), EW kopierar ingen kod.
    {"id": "givenergy", "kind": "battery", "maker": "GivEnergy",
     "match": r"givenergy|givtcp", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"mode_select": "select mode Eco/Timed Charge/Timed Export",
                 "charge_power": "battery charge rate", "discharge_power": "battery discharge rate"},
     "pitfalls": "GivTCP add-on (MQTT) krävs. Overifierad: skuggläge först."},
    {"id": "zendure", "kind": "battery", "maker": "Zendure",
     "match": r"zendure|solarflow", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"mode_select": "operation_mode standby/smart_matching/quick charge/quick discharge"},
     "pitfalls": "Lokal API måste slås på och Zendures egen ZENKI-styrning av. Skuggläge först."},
    {"id": "ecoflow_powerocean", "kind": "battery", "maker": "EcoFlow",
     "match": r"ecoflow|powerocean", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"mode_select": "Automatic/Hold/Charge/Discharge (lokal Modbus)"},
     "pitfalls": "Lokal Modbus måste aktiveras av EcoFlow support/installatör. Skuggläge först."},
    {"id": "anker_solix", "kind": "battery", "maker": "Anker Solix",
     "match": r"anker|solix", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"mode_select": "operating_mode third_party_control/custom_mode"},
     "pitfalls": "Third-Party Control/Modbus TCP slås på i Anker-appen. Skuggläge först."},
    {"id": "sofar", "kind": "battery", "maker": "Sofar",
     "match": r"sofar", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"mode_select": "Energy Storage Mode Self Use/Passive Mode"},
     "pitfalls": "Passive Mode är externa EMS-vägen; skriv aldrig lägen ofta (EEPROM). Skuggläge först."},
    {"id": "sma_battery", "kind": "battery", "maker": "SMA",
     "match": r"\bsma\b|sunny boy storage|tripower", "driver": "generic", "verified_houses": 0,
     "mapping": {"soc": "battery_soc_total", "power": "battery power"},
     "pitfalls": "HA:s SMA-integration läser bara. Styrning kräver direkt Modbus/SunSpec - sägs ärligt, ingen fake-styrning."},
    {"id": "byd_battery", "kind": "battery", "maker": "BYD",
     "match": r"byd.*(hvs|hvm|battery)|battery[- ]?box", "driver": "generic", "verified_houses": 0,
     "mapping": {"soc": "SOC (läsning)", "power": "effekt (läsning)"},
     "pitfalls": "BYD styrs alltid via växelriktaren (Fronius/SMA/Kostal/GoodWe). Välj den profilen för styrning."},
    {"id": "pylontech", "kind": "battery", "maker": "Pylontech",
     "match": r"pylontech|pytes", "driver": "generic", "verified_houses": 0,
     "mapping": {"soc": "SOC (läsning)"},
     "pitfalls": "Styrs via växelriktaren (PYLON CAN/RS485). Välj växelriktarens profil för styrning."},
    {"id": "ivt", "kind": "heat_pump", "maker": "IVT",
     "match": r"\bivt\b", "driver": "generic_climate", "preset": "ivt_ha", "verified_houses": 0,
     "mapping": {"climate": "climate-entitet (rumsbörvärde)"},
     "pitfalls": "Overifierad preset: skuggläge först, varmvatten styrs inte."},
    {"id": "bosch_hp", "kind": "heat_pump", "maker": "Bosch",
     "match": r"\bbosch\b", "driver": "generic_climate", "preset": "bosch_ha", "verified_houses": 0,
     "mapping": {"climate": "climate-entitet (rumsbörvärde)"},
     "pitfalls": "Overifierad preset: skuggläge först."},
    {"id": "vaillant", "kind": "heat_pump", "maker": "Vaillant",
     "match": r"vaillant|arotherm", "driver": "generic_climate", "preset": "vaillant_ha", "verified_houses": 0,
     "mapping": {"climate": "climate-entitet (rumsbörvärde)"},
     "pitfalls": "Overifierad preset: skuggläge först."},
    {"id": "viessmann", "kind": "heat_pump", "maker": "Viessmann",
     "match": r"viessmann|vitocal", "driver": "generic_climate", "preset": "viessmann_ha", "verified_houses": 0,
     "mapping": {"climate": "climate-entitet (rumsbörvärde)"},
     "pitfalls": "Overifierad preset: skuggläge först."},
    {"id": "sg_ready", "kind": "heat_pump", "maker": "SG Ready",
     "match": r"sg.?ready", "driver": "sg_ready", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"mode_select": "select block/normal/extra/max"},
     "pitfalls": "Fyra lägen i stället för börvärde. Overifierad: skuggläge först."},
    {"id": "ocpp_charger_brand", "kind": "charger", "maker": "OCPP",
     "match": r"alfen|keba|mennekes|abb|terra|ctek|evbox|enector|fusioncharge|thor|evlink|etrel|hardy|schrack|webasto|ensto",
     "driver": "ocpp", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"status": "OCPP status", "current_limit": "OCPP strömgräns (A)"},
     "pitfalls": "Koppla laddboxen mot EnergyWizards inbyggda OCPP 1.6J-server (port 9000, hemnätverket). Skuggläge först."},
    {"id": "zappi", "kind": "charger", "maker": "myenergi",
     "match": r"zappi|myenergi", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"status": "statusgivare", "switch": "laddningsswitch", "current_limit": "strömgräns (A)"},
     "pitfalls": "Overifierad profil: skuggläge först."},
    {"id": "tesla_wall_connector", "kind": "charger", "maker": "Tesla",
     "match": r"tesla wall|wall connector", "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"status": "statusgivare", "current_limit": "strömgräns (A)"},
     "pitfalls": "Saknas styrentiteter i HA styrs laddningen via bilens laddgräns. Skuggläge först."},
    {"id": "generic_spa", "kind": "spa", "maker": "Spabad",
     "match": r"jacuzzi|sundance|smarttub|arctic|lay-?z|bestway|mspa|intex",
     "driver": "generic", "verified_houses": 0,
     "can_control": True, "shadow_first": True,
     "mapping": {"climate": "climate/water_heater måltemperatur"},
     "pitfalls": "Overifierad profil: skuggläge först."},
)


# #1018: handprofilerna ovan täcker de märken som har egna fallgropar.
# Alla andra märken i brand_control-registret (175 profiler, PR #1144)
# ska också kännas igen när skanningen hittar dem - annars står en
# Sungrow/Sigenergy/Alfen/CTC som "okänd enhet" trots att nivån, vägen
# och fallgroparna redan är kända. Registret är fallback, aldrig
# gissad styrning: nivån (provad/skuggläge/läses/saknas) följer med.
_ROLE_BY_KIND = {"heat_pump": "heatpump", "battery": "battery",
                 "charger": "charger", "solar": "solar", "spa": "spa",
                 "car": "car", "meter": "meter"}
# Märkesnamn som också är vanliga ord: kräver tillverkarfältet, annars
# blir varje "smart"-enhet en Smart-bil.
_GENERIC_BRANDS = {"smart", "sense", "lg", "abb"}
_BRAND_ALIASES = {"myenergi": "myenergi zappi", "zappi": "myenergi zappi",
                  "wattpilot": "Fronius Wattpilot",
                  "enector": "Kostal Enector",
                  "fusioncharge": "Huawei FusionCharge",
                  "tibber": "Tibber Pulse", "homewizard": "HomeWizard P1"}
_REGISTRY_MAPPING = {
    "battery": {"soc": "laddnivå i %", "power": "batterieffekt i W",
                "mode_select": "lägesväljare (auto/ladda/urladda/håll)",
                "charge_power": "laddeffekt i W",
                "discharge_power": "urladdningseffekt i W"},
    "charger": {"status": "laddstatus", "switch": "start/stopp",
                "current_limit": "strömgräns i A", "power": "laddeffekt i W"},
    "heat_pump": {"climate": "climate-entitet (rumsbörvärde)",
                  "water_heater": "varmvatten",
                  "outdoor_temp": "utegivare", "indoor_temp": "rumsgivare"},
    "solar": {"power": "soleffekt i W", "export_limit": "exportgräns"},
    "spa": {"climate": "climate/water_heater måltemperatur",
            "water_temp": "vattentemperatur"},
    "car": {"soc": "laddnivå i %", "plugged_in": "inkopplad",
            "climate": "climate", "charge_limit": "laddgräns i %"},
    "meter": {"power": "effekt i W", "energy": "energi i kWh"},
}


def _registry_row(brand: str, role: str):
    import brand_control
    return next((r for r in brand_control.BRANDS
                 if r[0] == brand and r[1] == role), None)


def brand_summary(text, kind: str) -> dict | None:
    """Igenkänt märke ur brand_control-registret för en sort, eller None.

    `text` är tillverkare/modell/namn/integration. Längsta märkesnamnet
    vinner (Tesla Wall Connector före Tesla, Charge Amps före Amps).
    """
    role = _ROLE_BY_KIND.get(kind or "")
    blob = str(text or "")
    if not role or not blob.strip():
        return None
    import brand_control
    rows = sorted((r for r in brand_control.BRANDS if r[1] == role),
                  key=lambda r: -len(r[0]))
    for brand, _role, level, path, desc in rows:
        if brand.lower() in _GENERIC_BRANDS:
            if not re.match(rf"\s*{re.escape(brand)}\b", blob, re.I):
                continue
        pattern = r"(?<![a-z0-9åäö])" + re.escape(brand).replace(
            r"\ ", r"[\s_-]+") + r"(?![a-z0-9åäö])"
        alias_hit = any(target == brand and re.search(
            rf"(?<![a-z0-9åäö]){re.escape(alias)}(?![a-z0-9åäö])",
            blob, re.I) for alias, target in _BRAND_ALIASES.items())
        if alias_hit or re.search(pattern, blob, re.I):
            prof = brand_control.profile(brand, role)
            return {"brand": brand, "role": role, "level": level,
                    "level_sv": brand_control.LEVEL_SV[level],
                    "path": path, "description": desc,
                    "integration": prof["integration"],
                    "pitfalls": prof["pitfalls"],
                    "can_control": level in ("provad", "styrbar_skugglage"),
                    "shadow_first": level == "styrbar_skugglage"}
    return None


def _enrich_with_registry(out: dict, device: dict) -> dict:
    """Nivå ur registret på handprofilen; läses/saknas slår av styrning."""
    role = _ROLE_BY_KIND.get(out.get("kind") or device.get("kind") or "")
    maker = out.get("maker") or ""
    brand = _BRAND_ALIASES.get(maker.lower(), maker)
    row = _registry_row(brand, role) if role else None
    if row is None and role:
        # Generisk handprofil (OCPP-laddboxar, Spabad): verkliga märket
        # står i enhetsnamnet, nivån ska vara märkets, inte generisk.
        text = " ".join(str(device.get(k) or "")
                        for k in ("maker", "model", "name"))
        summary = brand_summary(text, out.get("kind") or device.get("kind"))
        # Bara när registermärket hör till handprofilens tillverkare
        # (Tesla -> Tesla Wall Connector, OCPP/Spabad -> verkligt märke);
        # ThermIQ får aldrig Thermias provad-nivå via namnet.
        if summary and (maker in ("OCPP", "Spabad")
                        or summary["brand"].lower().startswith(maker.lower())):
            row = _registry_row(summary["brand"], role)
    if row is not None:
        import brand_control
        out["registry_brand"] = row[0]
        out["level"] = row[2]
        out["level_sv"] = brand_control.LEVEL_SV[row[2]]
        if row[2] in ("lases", "saknas"):
            out["can_control"] = False
            out["shadow_first"] = False
        elif row[2] == "styrbar_skugglage":
            out.setdefault("can_control", True)
            out["shadow_first"] = True
    try:
        import brand_control
        out["install"] = brand_control.install_card(
            out.get("registry_brand") or maker, role) if role else None
    except Exception:
        out["install"] = None
    return out


def match_profile(device: dict) -> dict | None:
    """Profil ur fingeravtrycket (integration/tillverkare/modell/topic/mDNS).

    Handprofil först (egna fallgropar), annars märkesregistret
    (brand_control, 175 profiler) så hittad utrustning blir igenkänt
    märke med ärlig nivå i stället för tyst generic/okänd (#1018).
    """
    blob = " ".join(str(device.get(k) or "") for k in
                    ("name", "maker", "model", "integration", "fingerprint"))
    for path in device.get("paths") or []:
        blob += " " + str(path.get("detail") or "")
    for profile in PROFILES:
        # Samma tillverkare gör flera sorters enheter (Huawei: telefon och
        # LUNA-batteri) - profilen gäller bara sin egen sort.
        if device.get("kind") in ("heat_pump", "battery", "charger", "meter",
                                  "solar", "car", "spa") \
                and profile["kind"] != device["kind"]:
            continue
        if re.search(profile["match"], blob, re.I):
            out = {k: v for k, v in profile.items() if k != "match"}
            return _enrich_with_registry(out, device)
    kind = device.get("kind") or ""
    summary = brand_summary(
        " ".join(str(device.get(k) or "") for k in
                 ("maker", "model", "name", "integration")), kind)
    if not summary:
        return None
    level_note = {
        "provad": "Provad skarp i riktiga hus.",
        "styrbar_skugglage": "Overifierad profil: skuggläge först, "
                             "styrning låses upp efter verifiering.",
        "lases": "Läses bara: EnergyWizard föreslår ingen styrning "
                 "för det här märket.",
        "saknas": "Ingen lokal väg ännu: EnergyWizard kan varken läsa "
                  "eller styra den här vägen.",
    }[summary["level"]]
    out = {
        "id": "brand_" + re.sub(r"[^a-z0-9]+", "_",
                                summary["brand"].lower()).strip("_"),
        "kind": kind, "maker": summary["brand"],
        "driver": "ocpp" if summary["path"] == "ocpp" else "generic",
        "verified_houses": 0,
        "mapping": dict(_REGISTRY_MAPPING.get(kind) or {}),
        "pitfalls": f"{summary['description']}. {summary['pitfalls']}. "
                    f"{level_note}",
        "can_control": summary["can_control"],
        "shadow_first": summary["shadow_first"],
    }
    return _enrich_with_registry(out, device)


def proposed_mapping(device: dict) -> list[dict]:
    """Föreslagen mappning med verkliga entiteter (#1018).

    Rader ur profilens mappning; entiteten är den skanningen faktiskt
    hittade (entity_roles från discovery), annars beskrivningen av vad
    som kopplas vid godkännande - aldrig en påhittad entitet.
    """
    roles: dict[str, str] = {}
    for path in device.get("paths") or []:
        for key, entity in (path.get("entity_roles") or {}).items():
            if isinstance(entity, str) and entity:
                roles.setdefault(key, entity)
    profile = device.get("profile") or {}
    rows, used = [], set()
    for key, description in (profile.get("mapping") or {}).items():
        entity = roles.get(key)
        if entity:
            used.add(key)
        rows.append({"key": key, "description": description,
                     "entity": entity})
    for key, entity in roles.items():
        if key not in used and entity not in [r["entity"] for r in rows]:
            rows.append({"key": key, "description": "", "entity": entity})
    return rows[:8]


def device_diagnostics(device: dict) -> list[dict]:
    """Adaptermotorns ärliga diagnostik, inkopplad i produkten (#1018).

    Bara för igenkänt märke ur registret; entiteterna är de skanningen
    hittade. Läses/saknas-märken får rakt besked i stället för
    styrförslag, saknad styrväg sägs som den är.
    """
    profile = device.get("profile") or {}
    brand = profile.get("registry_brand")
    role = _ROLE_BY_KIND.get(device.get("kind") or "")
    if not brand or not role:
        return []
    ents, seen = [], set()
    for path in device.get("paths") or []:
        for entity in list(path.get("entities") or []) + \
                list((path.get("entity_roles") or {}).values()):
            if isinstance(entity, str) and entity not in seen:
                seen.add(entity)
                ents.append({"e": entity})
    try:
        import adapter_engine
        return adapter_engine.diagnostics(brand, role, ents)
    except Exception:
        return []


def unknown_guidance(device: dict) -> dict:
    """#1018: okänd enhet får alltid en väg framåt, aldrig tomt resultat."""
    kind = device.get("kind") or "device"
    wanted = {
        "heat_pump": ["utetemperatur", "innetemperatur eller rumsgivare",
                      "värdet som styr värmen (börvärde eller kurva)"],
        "meter": ["effekt i W just nu", "energi i kWh totalt",
                  "om den sitter på inkommande el"],
        "solar": ["soleffekt i W just nu", "solenergi i kWh totalt",
                  "växelriktarens storlek i kWp"],
        "battery": ["effekt i W (+ laddar)", "laddnivå i %",
                    "batteriets storlek i kWh"],
        "charger": ["status (laddar/pausad/klar)", "effekt i W",
                    "energi totalt i kWh"],
        "car": ["laddnivå i %", "om bilen är inkopplad",
                "räckvidd eller batteristorlek i kWh"],
        "spa": ["vattentemperatur just nu", "måltemperaturen",
                "om värmen går att ändra eller bara läsa"],
    }.get(kind, ["värdet just nu", "enheten (W, kWh, °C eller %)",
                 "om värdet går att ändra eller bara läsa"])
    name = " ".join(str(device.get(k)) for k in ("maker", "model")
                    if device.get(k)) or device.get("name")
    if name and name != "Okänd enhet":
        why = (f"Vi känner inte igen din {name} ännu. Peka ut tre "
               "värden så kopplar vi den ändå, i skuggläge först.")
    else:
        why = ("Vi känner inte igen den här enheten ännu. Peka ut tre "
               "värden så kopplar vi den ändå, i skuggläge först.")
    return {"known": False, "wanted": wanted, "why": why}


def anonymized_fingerprint(device: dict) -> dict:
    """#1018/#986: delbart fingeravtryck utan identifierande husdata.

    Bara integration/tillverkare/modell/topic-mönster och mappningens nycklar.
    Aldrig serienummer, MAC, IP, namn, koordinater eller entitets-id.
    """
    profile = device.get("profile") or match_profile(device) or {}
    topics = []
    for path in device.get("paths") or []:
        for topic in path.get("topics") or []:
            topics.append(re.sub(r"[0-9a-f]{6,}|[0-9]+", "<id>", str(topic),
                                 flags=re.I))
    return {
        "kind": device.get("kind"),
        "maker": device.get("maker") or profile.get("maker"),
        "model": _strip_ids(device.get("model")),
        "integration": _strip_ids(device.get("integration")),
        "profile": profile.get("id"),
        "topic_patterns": sorted(set(topics)),
        "mapping_keys": sorted((profile.get("mapping") or {}).keys()),
        "sources": sorted({p.get("source") for p in device.get("paths") or []
                           if p.get("source")}),
    }


def _strip_ids(value):
    if not value:
        return None
    cleaned = re.sub(r"\b[0-9a-f]{8,}\b|\b\d{6,}\b", "<id>", str(value),
                     flags=re.I)
    return cleaned[:80]


# ------------------------------------------------------- dedupe + förslag
def _norm(text) -> str:
    return re.sub(r"[^a-z0-9åäö]", "", str(text or "").lower())


def _same_device(a: dict, b: dict) -> tuple[bool, bool]:
    """(samma, säker). Serienummer/MAC är säkert; IP+modell eller
    namn+korrelerat livevärde är troligt och märks osäkert."""
    for key in ("serial", "mac"):
        va, vb = _norm(a.get(key)), _norm(b.get(key))
        if va and va == vb:
            return True, True
    if a.get("kind") != b.get("kind"):
        return False, False
    if a.get("ip") and a.get("ip") == b.get("ip"):
        if _norm(a.get("model")) and _norm(a.get("model")) == _norm(b.get("model")):
            return True, True
        if _norm(a.get("maker")) and _norm(a.get("maker")) == _norm(b.get("maker")):
            return True, False
    na, nb = _norm(a.get("name")), _norm(b.get("name"))
    if na and nb and (na in nb or nb in na):
        va, vb = _live(a), _live(b)
        if va is not None and vb is not None and abs(va - vb) <= max(5.0, abs(va) * 0.02):
            return True, False
        if _norm(a.get("maker")) and _norm(a.get("maker")) == _norm(b.get("maker")):
            return True, False
    return False, False


def _live(device: dict):
    for path in device.get("paths") or []:
        value = path.get("live_value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def dedupe(devices: list[dict]) -> list[dict]:
    """Samma fysiska enhet via flera vägar blir ett kort (#1012)."""
    merged: list[dict] = []
    for device in devices or []:
        if not isinstance(device, dict) or not device.get("paths"):
            continue
        target = None
        certain = True
        for existing in merged:
            same, sure = _same_device(existing, device)
            if same:
                target, certain = existing, sure
                break
        if target is None:
            merged.append(_clean_device(device))
            continue
        for key in ("serial", "mac", "ip", "maker", "model", "integration",
                    "area"):
            if not target.get(key) and device.get(key):
                target[key] = device[key]
        seen = {p["source"] for p in target["paths"]}
        for path in device["paths"]:
            if path["source"] not in seen:
                target["paths"].append(_clean_path(path))
                seen.add(path["source"])
        if not certain:
            target["uncertain"] = True
    for device in merged:
        device["profile"] = match_profile(device)
        # Ärlig nivå vinner över vägens påstående: läses/saknas-märke
        # får aldrig en ägare som "får styra" (#1018).
        if (device["profile"] or {}).get("level") in ("lases", "saknas"):
            for path in device["paths"]:
                path["can_control"] = False
        device["guidance"] = None if device["profile"] else unknown_guidance(device)
        device["proposed_mapping"] = proposed_mapping(device)
        device["diagnostics"] = device_diagnostics(device)
        device["recommendation"] = recommend(device)
        device["id"] = _device_id(device)
    merged.sort(key=lambda d: (d.get("kind") or "", (d.get("name") or "").lower()))
    return merged


def _clean_device(device: dict) -> dict:
    out = {k: device.get(k) for k in
           ("kind", "name", "maker", "model", "serial", "mac", "ip",
            "integration", "area", "fingerprint") if device.get(k)}
    out["kind"] = out.get("kind") or "device"
    # Äkta namn först: märke/modell/integration säger mer än "Okänd enhet".
    out["name"] = (out.get("name")
                   or " ".join(str(out[k]) for k in ("maker", "model") if out.get(k))
                   or out.get("integration") or "Okänd enhet")
    out["paths"] = [_clean_path(p) for p in device.get("paths") or []
                    if isinstance(p, dict) and p.get("source") in SOURCES]
    if device.get("uncertain"):
        out["uncertain"] = True
    return out


def _clean_path(path: dict) -> dict:
    return {
        "source": path["source"],
        "source_name": SOURCE_NAMES[path["source"]],
        "can_read": bool(path.get("can_read", True)),
        "can_control": bool(path.get("can_control")),
        "local": bool(path.get("local", path["source"] != "ha")),
        "cloud": bool(path.get("cloud")),
        "interval_s": path.get("interval_s"),
        "live_value": path.get("live_value"),
        "unit": path.get("unit"),
        "missing": list(path.get("missing") or []),
        "detail": path.get("detail") or "",
        "entities": list(path.get("entities") or []),
        "entity_roles": {str(k): v for k, v in
                         (path.get("entity_roles") or {}).items()
                         if isinstance(v, str) and v},
        "topics": list(path.get("topics") or []),
        "availability": path.get("availability"),
        "single_client": bool(path.get("single_client")),
        "ftw": path.get("ftw") if isinstance(path.get("ftw"), dict) else None,
    }


def _device_id(device: dict) -> str:
    basis = "|".join(str(device.get(k) or "") for k in
                     ("kind", "serial", "mac", "ip", "maker", "model", "name"))
    return hashlib.sha256(basis.encode()).hexdigest()[:12]


def _path_score(path: dict) -> int:
    score = 0
    if path.get("can_control"):
        score += 40
    if path.get("can_read"):
        score += 20
    if path.get("local") and not path.get("cloud"):
        score += 25
    if path.get("cloud"):
        score -= 20
    interval = path.get("interval_s")
    if isinstance(interval, (int, float)):
        if interval <= 10:
            score += 10
        elif interval >= 300:
            score -= 15
    score -= 8 * len(path.get("missing") or [])
    if path["source"] == "ha":
        score += 12          # minst nytt att underhålla, namnen finns redan
    if path["source"] == "mqtt" and not path.get("availability"):
        score -= 25          # MQTT vinner bara med kända topics + availability
    if path.get("single_client"):
        score -= 5
    return score


def recommend(device: dict) -> dict:
    """Förslag med en mening om varför; exakt en ägare får styra."""
    paths = device.get("paths") or []
    if not paths:
        return {"owner": None, "why": "Ingen väg hittades ännu."}
    ranked = sorted(paths, key=_path_score, reverse=True)
    best = ranked[0]
    others = [p for p in ranked[1:]]
    ha = next((p for p in paths if p["source"] == "ha"), None)
    if best["source"] in ("modbus", "mqtt", "http") and ha is not None:
        if ha.get("cloud"):
            why = (f"Vi föreslår {best['source_name']}: Home Assistant-vägen "
                   "går via molnet, den här är lokal.")
        elif not ha.get("can_control") and best.get("can_control"):
            why = (f"Vi föreslår {best['source_name']}: Home Assistant kan "
                   "bara läsa, den här vägen kan även styra.")
        elif ha.get("missing"):
            why = (f"Vi föreslår {best['source_name']}: Home Assistant "
                   "saknar värden som styrningen behöver.")
        else:
            why = (f"Vi föreslår {best['source_name']}: den är lokal, "
                   "komplett och snabbare än Home Assistant-vägen.")
    elif best["source"] == "ftw":
        why = ("Vi föreslår FTW-drivrutinen: den provkördes läsande mot "
               "enheten på ditt nätverk och rapporterade rimliga värden. "
               "Styrning är av, skuggläge först.")
    elif best["source"] == "ha":
        # Sann motivering per enhet (Emil 2026-12-18): säg aldrig "lokal,
        # komplett" om vägen går via molnet, saknar värden eller inte kan
        # styra - det var samma mening på varje kort, även Tibber/Balboa.
        if best.get("cloud"):
            why = ("Vi föreslår Home Assistant: det är vägen som finns, "
                   "men den går via molnet.")
        elif best.get("missing"):
            why = ("Vi föreslår Home Assistant: den finns redan där, men "
                   "saknar värden som styrningen behöver.")
        elif not best.get("can_control"):
            why = ("Vi föreslår Home Assistant: den är lokal och du har "
                   "redan namngett allt där, men den kan bara läsa.")
        elif best.get("live_value") is None:
            why = ("Vi föreslår Home Assistant: den är lokal och du har "
                   "redan namngett allt där, men inget värde syns ännu.")
        else:
            why = ("Vi föreslår Home Assistant: den är lokal, komplett "
                   "och du har redan namngett allt där.")
    else:
        why = (f"Vi föreslår {best['source_name']}: det är den kompletta "
               "lokala vägen till enheten.")
    if device.get("uncertain"):
        why += " Osäkert om vägarna är samma enhet: bekräfta, skuggläge först."
    return {
        "owner": best["source"],
        "why": why,
        "reserve": [p["source"] for p in others],
        "never_double": "Bara ägaren får styra. Övriga vägar är läsning "
                        "och reserv, aldrig en andra skrivare.",
        "shadow_first": bool(device.get("uncertain")
                             or (device.get("profile") or {}).get(
                                 "level") == "styrbar_skugglage"
                             or (device.get("profile") or {}).get(
                                 "verified_houses", 1) == 0
                             or (best["source"] == "ftw" and
                                 (best.get("ftw") or {}).get("verification")
                                 not in ("production", "tested"))),
    }


def apply_owner(device: dict, owner: str) -> dict:
    """Användarens val flyttar ägarskapet; exakt en skrivare kvarstår."""
    sources = [p["source"] for p in device.get("paths") or []]
    if owner not in sources:
        return {"ok": False,
                "why": "Den vägen hittades inte för enheten."}
    rec = dict(device.get("recommendation") or recommend(device))
    rec["owner"] = owner
    rec["reserve"] = [s for s in sources if s != owner]
    rec["chosen_by_user"] = True
    return {"ok": True, "recommendation": rec}


# ------------------------------------------------- godkänn allt (topp 3)
# Emil 2026-12-23: ett godkänn-allt-kort med rekommendation + varför i
# stället för ett kort per enhet. Bara enheter systemet är säker på
# rekommenderas för ett tryck; osäkra får egna val som förut. Ett tryck
# sparar ägarvalet (exakt en skrivare per enhet) — det slår aldrig på
# skarp styrning, skuggläge gäller tills verifieringen är grön.
_SINGLE_KINDS = ("meter", "heat_pump", "battery", "spa")
_KIND_SV = {"meter": "elmätare", "heat_pump": "värmepumpar",
            "battery": "hembatterier", "spa": "spabad"}


def _approval_row(device: dict, reasons: list) -> dict:
    rec = device.get("recommendation") or {}
    owner = next((p for p in device.get("paths") or []
                  if p.get("source") == rec.get("owner")), None)
    profile = device.get("profile") or {}
    return {
        "id": device.get("id"), "kind": device.get("kind"),
        "name": device.get("name"),
        "maker": device.get("maker"), "model": device.get("model"),
        "area": device.get("area"),
        "owner": rec.get("owner"),
        "owner_name": (owner or {}).get("source_name"),
        "reserve": list(rec.get("reserve") or []),
        "sources": [p.get("source") for p in device.get("paths") or []],
        "why": rec.get("why") or "",
        "can_control": bool((owner or {}).get("can_control")),
        "local": bool((owner or {}).get("local")
                      and not (owner or {}).get("cloud")),
        "cloud": bool((owner or {}).get("cloud")),
        "interval_s": (owner or {}).get("interval_s"),
        # Faktiska värden, aldrig påhittade: det sökningen läste just nu.
        "live_value": (owner or {}).get("live_value"),
        "unit": (owner or {}).get("unit"),
        "entities": list((owner or {}).get("entities") or []),
        "level": profile.get("level"),
        "level_sv": profile.get("level_sv"),
        "verified_houses": profile.get("verified_houses"),
        "shadow_first": bool(rec.get("shadow_first")),
        "reserve_device": False,
        "likely_of_many": None,
        "reasons": reasons,
    }


def approval_plan(devices: list) -> dict:
    """Dela sökresultatet i rekommenderade (ett tryck) och osäkra (egna val).

    Osäker = systemet kan inte ärligt rekommendera den utan användarens
    ögon: osäker sammanslagning, okänt märke som kan styras, märke utan
    stöd, saknade värden, inget aktuellt värde, vägen svarar inte, eller
    flera enheter av en sort där bara en kan gälla (dubbelstyrning/
    fel mätare). Okända enheter som varken känns igen eller kan styras
    är brus och ingår inte alls (de visas ihopfällda som förut).
    """
    recommended, uncertain, skipped_unknown = [], [], 0
    for device in devices or []:
        if not isinstance(device, dict):
            continue
        paths = device.get("paths") or []
        profile = device.get("profile")
        # Bocholtz 2026-12-24: känd sort ur discovery (elmätare/sol/
        # värmepump/bil/laddbox...) får aldrig sväljas som okänt brus —
        # minst osäker med Spara ändå-knapp. Bara okänd sort utan
        # profil och utan styrning är brus.
        _known_kind = device.get("kind") in (
            "meter", "solar", "heat_pump", "battery", "charger",
            "car", "spa", "radiator")
        if not profile and not _known_kind and not any(
                p.get("can_control") for p in paths):
            skipped_unknown += 1
            continue
        rec = device.get("recommendation") or recommend(device)
        owner = next((p for p in paths
                      if p.get("source") == rec.get("owner")), None)
        reasons = []
        if device.get("uncertain"):
            reasons.append("Osäkert om vägarna är samma enhet — "
                           "bekräfta att det är en enhet.")
        if not profile:
            reasons.append("Okänd enhet — vi känner inte igen märket än, "
                           "så styrningen är inte provad.")
        elif (profile or {}).get("level") == "saknas":
            reasons.append("Märket saknar stöd ännu — EnergyWizard kan "
                           "varken läsa eller styra den här vägen.")
        if owner is None:
            reasons.append("Ingen väg hittades ännu.")
        else:
            if owner.get("missing"):
                reasons.append("Saknar värden som styrningen behöver.")
                reasons.append(", ".join(str(m) for m in owner["missing"]))
            if owner.get("availability") is False:
                reasons.append("Vägen svarar inte just nu.")
            if owner.get("live_value") is None:
                reasons.append("Inget aktuellt värde syns ännu — vi kan "
                               "inte se att det är rätt enhet.")
            _ftw = owner.get("ftw") if isinstance(owner.get("ftw"), dict) else {}
            if str(_ftw.get("driver") or "").startswith(
                    ("50-125k-svk", "konja-261-svk")):
                # Karlskrona: C&I/SvK-drivrutin rekommenderas aldrig
                # med ett tryck för ett hembatteri.
                reasons.append(
                    "Drivrutinen är för kommersiella SvK-anläggningar "
                    "(50–125 kW / 261 kWh), inte ett vanligt "
                    "hembatteri. Spara bara om anläggningen verkligen "
                    "är en sådan.")
        row = _approval_row({**device, "recommendation": rec}, reasons)
        (uncertain if reasons else recommended).append(row)
    # Flera av en sort där bara en kan gälla (Emil 2026-12-24 punkt 3):
    # den troligaste rekommenderas, övriga blir reserv med egen
    # "Spara ändå i skuggläge"-knapp — aldrig två som styr samma sak,
    # och ingen återvändsgränd där alla kräver ett val ingen förstår.
    # Troligast = verifierat märke, kan styra, lokal väg, aktuellt
    # värde och flest kopplade entiteter. Vid exakt lika poäng är det
    # oavgjort: då rekommenderas ingen tyst (fel huvudmätare/pump är
    # värre än ett extra val) och alla får spara-ändå-knapp.
    def _likely(row):
        return ((row.get("verified_houses") or 0) * 4
                + (10 if row.get("can_control") else 0)
                + (6 if row.get("local") else 0)
                + (4 if row.get("live_value") is not None else 0)
                + min(len(row.get("entities") or []), 8))
    for kind in _SINGLE_KINDS:
        same = [r for r in recommended if r["kind"] == kind]
        if len(same) > 1:
            ranked = sorted(same, key=_likely, reverse=True)
            tied = _likely(ranked[0]) == _likely(ranked[1])
            for row in same:
                recommended.remove(row)
            if tied:
                for row in ranked:
                    row["reasons"] = [
                        f"Flera {_KIND_SV[kind]} hittades och ingen är "
                        "tydligt troligast — välj vilken som gäller, så "
                        "styr vi aldrig fel enhet."]
                    row["reserve_device"] = True
                    uncertain.append(row)
            else:
                best = ranked[0]
                best["likely_of_many"] = kind
                recommended.append(best)
                for row in ranked[1:]:
                    row["reasons"] = [
                        f"Reserv: flera {_KIND_SV[kind]} hittades och en "
                        "annan rekommenderas. Sparar du den här i "
                        "stället gäller den, i skuggläge — aldrig båda "
                        "samtidigt."]
                    row["reserve_device"] = True
                    uncertain.append(row)
    return {
        "recommended": recommended,
        "uncertain": uncertain,
        "skipped_unknown": skipped_unknown,
        "why": "Ett tryck godkänner de rekommenderade. Bara ägaren får "
               "styra varje enhet, övriga vägar är läsning och reserv. "
               "Aktiv styrning är standard: skarp styrning slås på "
               "automatiskt först när verifiering och provskrivning "
               "är gröna. Skuggläge går att välja i stället.",
    }


# ------------------------------------------------------------- HA-vägen
_KIND_BY_KEY = {"heat_pump": "heat_pump", "solar": "solar",
                "battery": "battery", "spa": "spa", "power_meter": "meter"}


def ha_candidates(discovery_result: dict) -> list[dict]:
    """Discovery-resultatet som enhetskort med HA-väg (#1012)."""
    d = discovery_result or {}
    out = []
    for key, kind in _KIND_BY_KEY.items():
        item = d.get(key)
        if not isinstance(item, dict) or not item:
            continue
        out.append(_ha_device(kind, item))
    for charger in d.get("chargers") or []:
        if isinstance(charger, dict):
            out.append(_ha_device("charger", charger))
    for car in d.get("cars") or []:
        if isinstance(car, dict):
            out.append(_ha_device("car", car))
    return out


def _ha_device(kind: str, item: dict) -> dict:
    entities = []
    entity_roles: dict[str, str] = {}
    for source in (item.get("entities"),
                   (item.get("generic_suggestion") or {}).get("entities"),
                   (item.get("control_preset") or {}).get("entities")):
        for key, value in (source or {}).items():
            if isinstance(value, str):
                entities.append(value)
                entity_roles.setdefault(str(key), value)
            elif isinstance(value, list):
                entities += [v for v in value if isinstance(v, str)]
    for key, role in (("entity", "entity"), ("power_entity", "power"),
                      ("soc_entity", "soc"), ("status_entity", "status"),
                      ("climate_entity", "climate"),
                      ("plugged_in_entity", "plugged_in")):
        if isinstance(item.get(key), str):
            entities.append(item[key])
            entity_roles.setdefault(role, item[key])
    driver = str(item.get("driver") or "")
    cloud = bool(item.get("cloud")) or driver in ("easee", "tibber")
    can_control = bool(item.get("can_control", kind in
                       ("heat_pump", "charger", "battery", "spa")))
    if item.get("unverified"):
        can_control = False
    return {
        "kind": kind,
        "name": (item.get("name") or item.get("device_name")
                 or item.get("value_name") or item.get("id")
                 or " ".join(str(item[k]) for k in ("maker", "manufacturer", "model")
                             if item.get(k))
                 or item.get("integration")
                 or {"meter": "Elmätare", "solar": "Solceller",
                     "heat_pump": "Värmepump"}.get(kind)
                 or driver or "Enhet i Home Assistant"),
        "maker": item.get("maker") or item.get("manufacturer"),
        "model": item.get("model"),
        "serial": item.get("serial") or item.get("charger_id"),
        "ip": item.get("host") or item.get("ip"),
        "integration": item.get("integration") or driver or None,
        "area": item.get("area"),
        "paths": [{
            "source": "ha", "can_read": True, "can_control": can_control,
            "local": not cloud, "cloud": cloud,
            "interval_s": item.get("interval_s"),
            "live_value": next((item[k] for k in
                                ("power_w", "value_now_w", "state",
                                 "soc_state") if item.get(k) is not None),
                               None),
            "unit": item.get("unit") or (
                "W" if item.get("power_w") is not None
                or item.get("value_now_w") is not None
                else "%" if item.get("soc_state") is not None else None),
            "missing": list(item.get("missing") or []),
            "detail": driver,
            "entities": sorted(set(entities)),
            "entity_roles": entity_roles,
        }],
    }


# ----------------------------------------------------------- MQTT-vägen
_MQTT_PATTERNS = (
    (re.compile(r"^homeassistant/[^/]+/([^/]+)/config$"), "ha_discovery"),
    (re.compile(r"^zigbee2mqtt/([^/]+)$"), "zigbee2mqtt"),
    (re.compile(r"^(thermiq[^/]*)/"), "thermiq"),
    (re.compile(r"^extapi/data/"), "ferroamp"),
    (re.compile(r"^solar/([^/]+)/"), "opendtu"),
)


def mqtt_candidates(messages: list[dict]) -> list[dict]:
    """Retained discovery + kända topic-mönster som enhetskort (#1012).

    Bara läsning: meddelandena kommer från en kort prenumeration, inget
    publiceras. Availability/LWT avgör om MQTT-vägen får vinna.
    """
    devices: dict[str, dict] = {}
    availability: dict[str, bool] = {}
    for msg in messages or []:
        topic = str(msg.get("topic") or "")
        payload = msg.get("payload")
        if topic.endswith(("/availability", "/status", "/LWT")):
            key = topic.rsplit("/", 1)[0]
            availability[key] = str(payload).lower() in (
                "online", "on", "true", "1")
            continue
        for pattern, family in _MQTT_PATTERNS:
            match = pattern.search(topic)
            if not match:
                continue
            name = match.group(1) if match.groups() else family
            if str(name).lower().startswith("energywizard"):
                continue
            key = f"{family}:{name}"
            device = devices.setdefault(key, {
                "kind": _mqtt_kind(family, topic, payload),
                "name": _mqtt_name(name, payload),
                "maker": _mqtt_maker(family, payload),
                "model": _payload_field(payload, "model"),
                "serial": _payload_field(payload, "serial_number")
                          or _payload_field(payload, "identifiers"),
                "integration": family,
                "paths": [{"source": "mqtt", "can_read": True,
                           "can_control": False, "local": True,
                           "topics": [], "detail": family}],
            })
            path = device["paths"][0]
            if topic not in path["topics"]:
                path["topics"].append(topic)
            break
    for key, device in devices.items():
        path = device["paths"][0]
        base = path["topics"][0].rsplit("/", 1)[0] if path["topics"] else ""
        path["availability"] = availability.get(base, availability.get(key))
        if path["availability"] is None:
            path["missing"] = ["availability svarar inte ännu"]
    return list(devices.values())


def _mqtt_kind(family, topic, payload):
    blob = f"{family} {topic} {_payload_field(payload, 'device_class') or ''}"
    if re.search(r"thermiq|heat|climate|pump", blob, re.I):
        return "heat_pump"
    if re.search(r"ferroamp|battery|eso", blob, re.I):
        return "battery"
    if re.search(r"solar|opendtu|inverter", blob, re.I):
        return "solar"
    if re.search(r"charg|wallbox", blob, re.I):
        return "charger"
    return "device"


def _mqtt_maker(family, payload):
    return {"thermiq": "ThermIQ", "ferroamp": "Ferroamp",
            "opendtu": "OpenDTU"}.get(family) or _payload_field(
                payload, "manufacturer")


def _mqtt_name(name, payload):
    return _payload_field(payload, "name") or str(name).replace("_", " ")


def _payload_field(payload, field):
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (ValueError, TypeError):
            return None
    if not isinstance(payload, dict):
        return None
    value = payload.get(field)
    if value is None and isinstance(payload.get("device"), dict):
        value = payload["device"].get(field)
    if isinstance(value, list):
        value = value[0] if value else None
    return str(value)[:80] if value else None


def probe_mqtt(broker: dict | None, seconds: float = 4.0) -> dict:
    """Kort läsande prenumeration på kända discovery-topics. Publicerar
    aldrig något. Utan broker sägs det rakt ut i stället för tomt resultat."""
    if not broker or not broker.get("host"):
        # Ingen broker inställd = valt bort, inte ett fel. configured=False
        # så förkontrollen inte varnar för MQTT som är av med flit.
        return {"ok": False, "configured": False, "devices": [],
                "why": "Ingen MQTT-broker är inställd ännu. Hitta den via "
                       "Home Assistants MQTT-integration eller fyll i den "
                       "under Home Assistant via MQTT."}
    try:
        import paho.mqtt.client as mqtt
    except Exception:
        return {"ok": False, "devices": [],
                "why": "MQTT-biblioteket saknas i den här installationen."}
    messages: list[dict] = []

    def on_message(_client, _userdata, msg):
        if len(messages) < 500 and len(msg.payload or b"") <= 65536:
            messages.append({"topic": msg.topic,
                             "payload": msg.payload.decode("utf-8", "replace")})

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id="energywizard-home-search")
    if broker.get("user"):
        client.username_pw_set(broker["user"], broker.get("password"))
    client.on_message = on_message
    try:
        client.connect(broker["host"], int(broker.get("port") or 1883),
                       keepalive=10)
        for topic in ("homeassistant/#", "zigbee2mqtt/+",
                      "zigbee2mqtt/+/availability", "thermiq/#",
                      "extapi/data/#", "solar/#"):
            client.subscribe(topic)
        client.loop_start()
        time.sleep(max(0.5, min(seconds, 10.0)))
        client.loop_stop()
        client.disconnect()
    except Exception:
        return {"ok": False, "devices": [],
                "why": "MQTT-brokern svarade inte. Kontrollera adressen "
                       "och att brokern kör."}
    return {"ok": True, "devices": mqtt_candidates(messages),
            "why": f"{len(messages)} meddelanden lästa, inget skickat."}


# ------------------------------------------------------------ LAN-vägen
def parse_ssdp(response: str, addr: str) -> dict | None:
    """SSDP/UPnP-svar som enhetskort; okänd tjänst namnges ärligt."""
    headers = {}
    for line in str(response or "").splitlines()[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().upper()] = value.strip()
    server = headers.get("SERVER", "")
    st = headers.get("ST", "")
    blob = f"{server} {st} {headers.get('LOCATION', '')}"
    kind = "device"
    if re.search(r"homewizard|p1|meter", blob, re.I):
        kind = "meter"
    elif re.search(r"shelly", blob, re.I):
        kind = "meter"
    elif re.search(r"inverter|solar|fronius|growatt", blob, re.I):
        kind = "solar"
    elif re.search(r"charg|wallbox|go-?e", blob, re.I):
        kind = "charger"
    elif re.search(r"home ?assistant", blob, re.I):
        kind = "home_assistant"
    return {"kind": kind, "name": server or st or "Enhet på nätverket",
            "ip": addr, "integration": "ssdp",
            "fingerprint": blob[:120],
            "paths": [{"source": "lan", "can_read": True,
                       "can_control": False, "local": True,
                       "detail": st or server}]}


def probe_ssdp(seconds: float = 2.0) -> dict:
    """SSDP M-SEARCH på lokala nätverket, bara läsning. I Docker bridge-nät
    kan multicast inte höras: noll träffar presenteras aldrig som bevis."""
    request = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
               "MAN: \"ssdp:discover\"\r\nMX: 1\r\nST: ssdp:all\r\n\r\n")
    devices, seen = [], set()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(max(0.5, min(seconds, 5.0)))
        sock.sendto(request.encode(), ("239.255.255.250", 1900))
        deadline = time.time() + max(0.5, min(seconds, 5.0))
        while time.time() < deadline:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                break
            if addr[0] in seen:
                continue
            seen.add(addr[0])
            device = parse_ssdp(data.decode("utf-8", "replace"), addr[0])
            if device:
                devices.append(device)
        sock.close()
    except OSError:
        return {"ok": False, "devices": [],
                "why": "Nätverkssökningen kunde inte köras härifrån."}
    return {"ok": True, "devices": devices,
            "why": "Enheter som ropar ut sig på nätverket. Hörs inga kan "
                   "installationen sitta i ett Docker-nät som inte hör "
                   "dem, det betyder inte att de saknas."}


def mdns_query(service: str = "_http._tcp.local") -> bytes:
    """Minimal mDNS PTR-fråga (läsning) utan nytt beroende."""
    labels = b"".join(bytes([len(p)]) + p.encode()
                       for p in service.split(".") if p) + b"\x00"
    return struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + labels + \
        struct.pack(">HH", 12, 1)


def parse_mdns_names(data: bytes) -> list[str]:
    names = []
    for match in re.finditer(rb"[\x20-\x7e]{4,80}\._[a-z]+\._tcp\.local",
                             data or b""):
        name = match.group(0).decode("ascii", "replace")
        if name not in names:
            names.append(name)
    return names


def probe_mdns(seconds: float = 2.0) -> dict:
    devices = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(max(0.5, min(seconds, 5.0)))
        for service in ("_http._tcp.local", "_home-assistant._tcp.local",
                        "_shelly._tcp.local"):
            sock.sendto(mdns_query(service), ("224.0.0.251", 5353))
        deadline = time.time() + max(0.5, min(seconds, 5.0))
        while time.time() < deadline:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                break
            for name in parse_mdns_names(data):
                devices.append({
                    "kind": "home_assistant" if "home-assistant" in name
                            else "device",
                    "name": name, "ip": addr[0], "integration": "mdns",
                    "fingerprint": name,
                    "paths": [{"source": "lan", "can_read": True,
                               "can_control": False, "local": True,
                               "detail": name}]})
        sock.close()
    except OSError:
        return {"ok": False, "devices": [],
                "why": "mDNS kunde inte köras härifrån."}
    return {"ok": True, "devices": devices,
            "why": "mDNS hörs inte alltid genom Docker-nät; tomt svar är "
                   "inte bevis för att enheter saknas."}


def modbus_candidates(found: list[dict]) -> list[dict]:
    """Husdata-träffar (läsande registersignatur) som enhetskort. Öppen
    port 502 ensam räcker aldrig: scan_for_husdata bekräftar signaturen."""
    out = []
    for item in found or []:
        if not isinstance(item, dict) or not item.get("ip"):
            continue
        out.append({
            "kind": "heat_pump", "name": "Thermia via Husdata",
            "maker": "Husdata", "model": item.get("model"),
            "ip": item["ip"], "integration": "modbus",
            "fingerprint": "husdata modbus",
            "paths": [{"source": "modbus", "can_read": True,
                       "can_control": True, "local": True,
                       "interval_s": 60, "single_client": True,
                       "detail": "Husdata registersignatur läst, "
                                 "inget skrivet"}]})
    return out


def ftw_candidates(proposals: list[dict]) -> list[dict]:
    """Auto-upptäckta FTW-förslag som enhetskort. Vägen kan läsa direkt
    utan HA; styrning föreslås aldrig (overifierad drivrutin, skuggläge)."""
    out = []
    for item in proposals or []:
        if not isinstance(item, dict) or not item.get("driver"):
            continue
        values = item.get("values") or {}
        live = values.get("pv_w", values.get("meter_w",
                                              values.get("battery_w")))
        out.append({
            "kind": item.get("kind") or "battery",
            "name": item.get("name") or item["driver"],
            "maker": item.get("manufacturer") or None,
            "model": values.get("model"),
            "ip": item.get("host"), "integration": "ftw",
            "fingerprint": f"ftw {item['driver']}",
            "paths": [{"source": "ftw", "can_read": True,
                       "can_control": False, "local": True,
                       "interval_s": 5, "single_client": True,
                       "live_value": live, "unit": "W" if live is not None
                       else None,
                       "detail": item.get("why") or "",
                       "ftw": {k: item.get(k) for k in
                               ("driver", "host", "port", "unit_id",
                                "values", "found", "verification",
                                "setup_hint", "battery", "solar",
                                "config")}}]})
    return out


# #1016: kopiera-klistra för docker-compose.yml (tjänsterna som söker i nätet).
COMPOSE_HOST_NETWORK = """services:
  smartbox:
    network_mode: host
  webdashboard:
    network_mode: host"""


def docker_bridge_hint(interfaces: list[str], ha_ip: str | None) -> dict | None:
    """#1016: bridge-nät som döljer LAN:et sägs rakt ut med vägen ut."""
    addrs = []
    for raw in interfaces or []:
        try:
            addrs.append(ipaddress.ip_address(str(raw).split("/")[0]))
        except ValueError:
            continue
    private = [a for a in addrs if a.is_private and not a.is_loopback]
    docker_like = [a for a in private
                   if str(a).startswith(("172.17.", "172.18.", "172.19.",
                                          "172.20.", "172.21."))]
    if docker_like and len(docker_like) == len(private):
        return {"blocked": True,
                "why": "Installationen ser ut att köra i ett Docker-nät "
                       "som inte hör enheter som ropar ut sig på "
                       "hemnätverket.",
                "action": "Kör med host network i compose eller som Home "
                          "Assistant-tillägg, så hörs hela nätverket. "
                          "Sökningen i Home Assistant och Modbus mot känd "
                          "adress fungerar ändå.",
                "compose": COMPOSE_HOST_NETWORK}
    return None


# ------------------------------------------- #1013 energipanel + fakta
def energy_panel_suggestions(prefs: dict | None) -> list[dict]:
    """HA:s energipanel återanvänds: valet är redan gjort en gång."""
    prefs = prefs if isinstance(prefs, dict) else {}
    out = []

    def add(role, entity, why):
        if isinstance(entity, str) and "." in entity:
            out.append({"role": role, "entity": entity,
                        "source": "Home Assistants energipanel",
                        "why": why})

    for source in prefs.get("energy_sources") or []:
        if not isinstance(source, dict):
            continue
        kind = source.get("type")
        if kind == "grid":
            for flow in source.get("flow_from") or []:
                add("grid_import", (flow or {}).get("stat_energy_from"),
                    "Du har redan valt den som nätimport i Home Assistant.")
            for flow in source.get("flow_to") or []:
                add("grid_export", (flow or {}).get("stat_energy_to"),
                    "Du har redan valt den som nätexport i Home Assistant.")
        elif kind == "solar":
            add("solar", source.get("stat_energy_from"),
                "Du har redan valt den som solel i Home Assistant.")
        elif kind == "battery":
            add("battery_in", source.get("stat_energy_from"),
                "Du har redan valt den som batteri i Home Assistant.")
            add("battery_out", source.get("stat_energy_to"),
                "Du har redan valt den som batteri i Home Assistant.")
    for device in prefs.get("device_consumption") or []:
        if isinstance(device, dict):
            add("device", device.get("stat_consumption"),
                "Redan med i Home Assistants energipanel.")
    seen, unique = set(), []
    for row in out:
        if (row["role"], row["entity"]) not in seen:
            seen.add((row["role"], row["entity"]))
            unique.append(row)
    return unique


def fuse_suggestion(meter: dict | None) -> dict | None:
    """Säkring föreslås ur mätarens faser/maxström, aldrig tyst 25 A."""
    meter = meter or {}
    amps = meter.get("max_current_a") or meter.get("fuse_a")
    phases = meter.get("phases")
    try:
        amps = float(amps)
    except (TypeError, ValueError):
        return None
    standard = [10, 16, 20, 25, 32, 35, 40, 50, 63]
    pick = min(standard, key=lambda s: abs(s - amps))
    return {"fuse_a": pick, "phases": phases,
            "source": "huvudmätaren",
            "why": f"Mätaren klarar {amps:g} A. Stämmer huvudsäkringen "
                   f"{pick} A? Den står på mätarskåpet, oftast tre lika "
                   "stora säkringar."}


def size_suggestions(device: dict) -> list[dict]:
    """kWp/kWh/faser föreslås ur modell/attribut: stämmer detta?"""
    out = []
    attrs = device.get("attributes") or {}
    checks = (("solar_kwp", "kWp", "Solcellernas storlek"),
              ("battery_kwh", "kWh", "Batteriets storlek"),
              ("charger_phases", "faser", "Laddboxens faser"),
              ("car_battery_kwh", "kWh", "Bilens batteri"))
    for key, unit, what in checks:
        value = attrs.get(key) or device.get(key)
        if isinstance(value, (int, float)) and value > 0:
            out.append({"key": key, "value": value, "unit": unit,
                        "source": "enhetens uppgifter i Home Assistant",
                        "why": f"{what} ser ut att vara {value:g} {unit}. "
                               "Stämmer det?"})
    return out


def known_house_facts(ha_config: dict | None, guide_known: dict | None) -> dict:
    """Ort/land/tidszon/valuta/enheter/elområde härleds, frågas aldrig."""
    cfg = ha_config if isinstance(ha_config, dict) else {}
    known = dict(guide_known or {})
    facts = {
        "place_name": known.get("place_name"),
        "country": cfg.get("country") or known.get("country"),
        "time_zone": cfg.get("time_zone"),
        "currency": cfg.get("currency") or known.get("currency"),
        "unit_system": (cfg.get("unit_system") or {}).get("length")
                       if isinstance(cfg.get("unit_system"), dict)
                       else cfg.get("unit_system"),
        "price_area": known.get("price_area"),
        "price_area_suggestion": known.get("price_area_suggestion"),
        "language": cfg.get("language"),
    }
    facts["source"] = "Home Assistant"
    facts["why"] = ("Det här vet vi redan från Home Assistant, så guiden "
                    "frågar det inte. Allt går att ändra.")
    return facts


# --------------------------------------------- #1014 historikbevis m.m.
def analyze_history(series: list, unit: str | None,
                    role: str = "grid") -> dict:
    """24 h-repris: tecken, enhet och storleksordning före Spara."""
    values = []
    for row in series or []:
        value = row.get("value") if isinstance(row, dict) else row
        try:
            values.append(float(value))
        except (TypeError, ValueError):
            continue
    if len(values) < 4:
        return {"ok": False, "verdict": "warn",
                "why": "För lite historik för att bevisa valet ännu. "
                       "Skuggläge först, så ser vi mer i morgon."}
    peak = max(values, key=abs)
    mean = statistics.fmean(values)
    warnings = []
    if unit in ("kWh", "Wh", "MWh"):
        warnings.append("Det här är energi (kWh), inte effekt (W). "
                        "Välj effektgivaren.")
    if role == "grid" and abs(peak) > 60000:
        warnings.append("Värdena är orimligt stora för ett hus. "
                        "Troligen fel givare eller fel enhet.")
    if role == "grid" and all(v <= 0 for v in values):
        warnings.append("Kurvan är aldrig positiv. Tecknet kan vara "
                        "vänt, eller så är det en delmätare.")
    if role == "solar" and all(v == 0 for v in values):
        warnings.append("Solelen har visat 0 hela dygnet. Är det en "
                        "prognos i stället för en mätare?")
    return {"ok": not warnings,
            "verdict": "warn" if warnings else "ok",
            "points": len(values), "peak": round(peak, 1),
            "mean": round(mean, 1), "unit": unit,
            "why": " ".join(warnings) or
                   "Så här såg dygnet ut. Tecken, enhet och storlek "
                   "stämmer för rollen."}


def compare_meters(candidates: list[dict]) -> list[dict]:
    """Vilken kandidat beter sig som huvudmätare respektive delmätare?"""
    rows = []
    for cand in candidates or []:
        series = [float(r["value"]) if isinstance(r, dict) else float(r)
                  for r in cand.get("series") or []
                  if _is_number(r.get("value") if isinstance(r, dict) else r)]
        if not series:
            continue
        rows.append({"entity": cand.get("entity"),
                     "name": cand.get("name"),
                     "peak": max(series, key=abs),
                     "mean": statistics.fmean(series),
                     "both_signs": min(series) < 0 < max(series)})
    if not rows:
        return []
    biggest = max(abs(r["peak"]) for r in rows) or 1
    # Huvudmätaren känns igen på båda tecknen (köp och sälj), inte bara
    # största toppen: en laddbox kan dra mer än huset köper just då.
    signed = [r for r in rows if r["both_signs"]]
    main = max(signed, key=lambda r: abs(r["peak"])) if signed else None
    for row in rows:
        share = abs(row["peak"]) / biggest
        if main is not None and row is main:
            row["role"] = "main"
            row["why"] = ("Beter sig som huvudmätare: både köp och sälj "
                          "i kurvan.")
        elif share >= 0.8 and main is None:
            row["role"] = "main_maybe"
            row["why"] = "Störst kurva, men bara ett tecken. Kontrollera."
        else:
            row["role"] = "sub"
            row["why"] = ("Beter sig som delmätare: kurvan är en del av "
                          "husets total.")
    rows.sort(key=lambda r: -abs(r["peak"]))
    return rows


def _is_number(value):
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def duplicate_warning(picks: list[dict]) -> list[dict]:
    """Samma laddbox/bil/mätare två gånger stoppas med förklaring."""
    seen, warnings = {}, []
    for pick in picks or []:
        key = (pick.get("kind"), _norm(pick.get("serial")
                                        or pick.get("entity")
                                        or pick.get("name")))
        if key[1] and key in seen:
            warnings.append({
                "kind": pick.get("kind"), "name": pick.get("name"),
                "why": "Samma enhet är vald två gånger. Ta bort den ena, "
                       "annars räknas den dubbelt."})
        elif key[1]:
            seen[key] = pick
    return warnings


def sum_helper_plan(entities: list[str], name: str = "Solel totalt") -> dict:
    """Summa-hjälpare med förhandsvisning, backup och ångra (#1014).

    Anton-fallet: två Growatt ska lösas i guiden utan handbyggd template.
    Planen skapas aldrig tyst: webben visar den, användaren godkänner,
    och hjälparen märks som skapad av EnergyWizard.
    """
    clean = [e for e in entities or []
             if isinstance(e, str) and e.startswith("sensor.")
             and 8 <= len(e) <= 140
             and all(c.islower() or c.isdigit() or c == "_"
                     for c in e[7:])]
    if len(clean) < 2:
        return {"ok": False,
                "why": "Det behövs minst två givare för en summa."}
    template = "{{ " + " + ".join(
        f"states('{e}') | float(0)" for e in clean) + " }}"
    return {
        "ok": True, "kind": "template_sensor", "name": name,
        "entities": clean, "template": template, "unit": "W",
        "marked": "Skapad av EnergyWizard",
        "preview": f"{name} = summan av {len(clean)} givare",
        "backup": "Befintlig konfiguration sparas före ändringen.",
        "undo": "Hjälparen kan tas bort i Home Assistant eller härifrån; "
                "originalgivarna rörs aldrig.",
        "why": "Två växelriktare ska räknas ihop. EnergyWizard skapar "
               "summan åt dig efter att du godkänt förhandsvisningen.",
    }


def provocation_result(before: dict, after: dict) -> dict:
    """Guidad provokation: vilken entitet rörde sig när bilen kopplades in?"""
    moved = []
    for entity, value in (after or {}).items():
        old = (before or {}).get(entity)
        if _is_number(value) and _is_number(old):
            delta = float(value) - float(old)
            if abs(delta) >= 100:
                moved.append({"entity": entity, "delta_w": round(delta)})
    moved.sort(key=lambda r: -abs(r["delta_w"]))
    if not moved:
        return {"ok": False, "moved": [],
                "why": "Ingen givare rörde sig tydligt. Prova igen eller "
                       "välj manuellt."}
    return {"ok": True, "moved": moved,
            "why": f"{moved[0]['entity']} rörde sig mest "
                   f"({moved[0]['delta_w']} W). Det är troligen rätt enhet."}


# ------------------------------------------ #1016 förkontroll + paket
def precheck(checks: dict) -> list[dict]:
    """Varje fel: vad, trolig orsak, konkret nästa steg med djup-länk."""
    spec = {
        "ha_reachable": ("Home Assistant svarar inte",
                         "Fel adress, eller så kör Home Assistant inte.",
                         "Kontrollera adressen och att Home Assistant kör.",
                         "/config/integrations"),
        "ha_token": ("Nyckeln till Home Assistant gäller inte",
                     "Tokenen kan vara borttagen eller felkopierad.",
                     "Skapa en ny långlivad token i din profil.",
                     "/profile/security"),
        "mqtt_broker": ("MQTT-brokern svarar inte",
                        "Brokern kör inte eller adressen är fel.",
                        "Starta Mosquitto-tillägget eller kontrollera "
                        "MQTT-integrationen.",
                        "/config/integrations/integration/mqtt"),
        "modbus_port": ("Modbus-porten svarar inte",
                        "Enheten kan ha Modbus avstängt eller annan adress.",
                        "Slå på Modbus/TCP i enhetens inställningar.",
                        None),
        "clock_dns": ("Klocka eller DNS stämmer inte",
                      "Fel tid ger fel elpriser och trasiga certifikat.",
                      "Ställ in tidszon och kontrollera nätverket.",
                      "/config/general"),
        "disk": ("Lite diskutrymme kvar",
                 "Full disk stoppar databasen och historiken.",
                 "Frigör utrymme och starta om.",
                 "/config/system"),
        "version": ("En nyare EnergyWizard finns",
                    "Gamla versioner bär gamla fel.",
                    "Uppdatera innan du felsöker vidare.",
                    "/config/updates"),
        "docker_bridge": ("Docker-nätet döljer hemnätverket",
                          "Bridge-nät hör inte enheter som ropar ut sig.",
                          "Kör med host network eller som HA-tillägg.",
                          None),
    }
    out = []
    for key, ok in (checks or {}).items():
        if key not in spec:
            continue
        what, cause, action, link = spec[key]
        out.append({"check": key, "ok": bool(ok), "what": what,
                    "cause": cause, "action": action, "ha_link": link})
    out.sort(key=lambda r: r["ok"])
    return out


_SECRET_KEY = re.compile(
    r"token|password|passwd|secret|api[_-]?key|authorization|cookie|"
    r"latitude|longitude|coord|serial|mac|ip$|_ip$|host|url", re.I)


def sanitize(value, _depth=0):
    """Supportpaket utan hemligheter: tokens/lösenord/koordinater/IP bort."""
    if _depth > 6:
        return "…"
    if isinstance(value, dict):
        return {k: ("<borttaget>" if _SECRET_KEY.search(str(k))
                    else sanitize(v, _depth + 1))
                for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v, _depth + 1) for v in value[:100]]
    if isinstance(value, str):
        text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "<ip>", value)
        text = re.sub(r"\b[0-9a-f]{2}(?::[0-9a-f]{2}){5}\b", "<mac>",
                      text, flags=re.I)
        text = re.sub(r"(?i)(bearer|token|password)\s+\S+", r"\1 <borttaget>",
                      text)
        return text[:2000]
    return value


def support_package(version, checks, search_result, chosen, errors) -> dict:
    """Enknapps supportpaket, granskningsbart före delning (#1016)."""
    devices = []
    for device in (search_result or {}).get("devices") or []:
        devices.append({
            "kind": device.get("kind"), "maker": device.get("maker"),
            "model": _strip_ids(device.get("model")),
            "sources": [p.get("source") for p in device.get("paths") or []],
            "owner": (device.get("recommendation") or {}).get("owner"),
            "profile": (device.get("profile") or {}).get("id"),
        })
    package = {
        "version": version,
        "precheck": precheck(checks or {}),
        "devices": devices,
        "chosen": sanitize(chosen or {}),
        "errors": sanitize(list(errors or [])[-20:]),
        "why": "Granska paketet innan du delar det. Det innehåller inga "
               "tokens, lösenord, koordinater eller IP-adresser.",
    }
    return sanitize(package)


def config_snapshot(config: dict, label: str = "före guiden") -> dict:
    """Snapshot före ändring + återställning med en knapp (#1016)."""
    body = json.dumps(config or {}, sort_keys=True, ensure_ascii=False)
    return {"label": label, "at": int(time.time()),
            "sha256": hashlib.sha256(body.encode()).hexdigest(),
            "config": json.loads(body),
            "why": "Återställning sätter tillbaka exakt den här "
                   "konfigurationen."}


def demo_house() -> dict:
    """Demohus: prova guiden med låtsasdata, tydligt märkt exempel."""
    devices = dedupe([
        {"kind": "heat_pump", "name": "Thermia värmepump (exempel)",
         "maker": "Thermia", "model": "Diplomat", "ip": "192.0.2.10",
         "paths": [{"source": "ha", "can_read": True, "can_control": False,
                    "local": True, "live_value": 21.5, "unit": "°C"}]},
        {"kind": "heat_pump", "name": "Thermia via Husdata (exempel)",
         "maker": "Husdata", "model": "Diplomat", "ip": "192.0.2.10",
         "fingerprint": "husdata modbus",
         "paths": [{"source": "modbus", "can_read": True,
                    "can_control": True, "local": True,
                    "live_value": 21.5, "unit": "°C",
                    "single_client": True}]},
        {"kind": "meter", "name": "Tibber Pulse (exempel)",
         "maker": "Tibber", "model": "Pulse",
         "paths": [{"source": "ha", "can_read": True, "can_control": False,
                    "local": True, "live_value": 1840, "unit": "W"}]},
    ])
    return {"demo": True, "devices": devices,
            "approval": approval_plan(devices),
            "why": "Exempeldata. Inget i ditt riktiga hus rörs."}


def search_home(ha_devices=None, mqtt_result=None, modbus_found=None,
                lan_results=None, energy_prefs=None, checks=None,
                ftw_result=None) -> dict:
    """Orkestrering: alla ben ihop till kort A med förslag först."""
    candidates = list(ha_devices or [])
    sources = {"ha": {"ok": ha_devices is not None,
                      "why": "Home Assistant skannat." if ha_devices
                             else "Home Assistant gav inga enheter."}}
    mqtt_result = mqtt_result or {}
    candidates += mqtt_result.get("devices") or []
    sources["mqtt"] = {"ok": bool(mqtt_result.get("ok")),
                       "why": mqtt_result.get("why") or ""}
    candidates += modbus_candidates(modbus_found or [])
    sources["modbus"] = {
        "ok": modbus_found is not None,
        "why": "Modbus sökte bara efter kända registersignaturer, "
               "läste bara, skrev inget."}
    lan_devices = []
    for result in lan_results or []:
        lan_devices += (result or {}).get("devices") or []
    candidates += lan_devices
    sources["lan"] = {"ok": bool(lan_results),
                      "why": " ".join((r or {}).get("why") or ""
                                      for r in lan_results or [])}
    ftw_result = ftw_result or {}
    candidates += ftw_candidates(ftw_result.get("proposals") or [])
    sources["ftw"] = {"ok": bool(ftw_result.get("ok")),
                      "why": ftw_result.get("why") or ""}
    devices = dedupe(candidates)
    return {
        "devices": devices,
        "approval": approval_plan(devices),
        "sources": sources,
        "energy_panel": energy_panel_suggestions(energy_prefs),
        "precheck": precheck(checks or {}),
        "consent": "Vi letar bara i ditt lokala nätverk, läser bara "
                   "och ändrar inget.",
        "why": "Ett kort per enhet. Förslaget står först, ägaren som får "
               "styra är märkt, övriga vägar är läsning och reserv.",
    }
