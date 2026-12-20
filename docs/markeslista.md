# Stödda märken

[← Tillbaka till README](../README.md)

## Ärlig nivå per märke

Genererad ur `smartbox/brand_control.py` (`scripts/generate_markeslista.py`)
— ändra registret, inte den här filen för hand.

- **✅ provad skarp:** kör skarpt i riktigt hus.
- **🕶️ styrbar i skuggläge:** styrkommandon kopplade mot integrationens
  dokumenterade entiteter/tjänster, men inte hårdvaruprovade. Börjar i
  skuggläge; skarp styrning kräver verifiering (provskrivning +
  återläsning) och ägarens påslag. Fallback släpper enheten till sitt
  eget normalläge.
- **👁️ läses:** EnergyWizard läser och planerar runt enheten, men styr
  den inte. Stängda system utan lokal väg markeras ärligt så här —
  ingen fake-styrning.
- **❌ saknas:** ingen lokal väg finns ännu.

## Ekosystemet återanvänds maximalt

Märkenas egna integrationer installeras av användaren i Home Assistant
(HACS-dörren guidar till rätt integration per märke); EnergyWizard
använder entiteter/tjänster via en tunn profil och kopierar aldrig
integrationer. Laddboxar med OCPP kopplas direkt mot EnergyWizards
inbyggda OCPP 1.6J-server. Homey: Athom-apparnas enheter via
manager:api först, egna drivrutiner bara för luckor. FTW Lua-katalogen
återanvänds redan. Licens: MIT/Apache-kod kan återanvändas med
attribution även slutet; AGPL bara i den öppna basen, aldrig i den
slutna Homey-appen. EnergyWizards egen kod är bara limmet:
igenkänning, adapterkontrakt, säkerhet, verifiering och plan.

Standardmotorer: laddboxar talar OCPP 1.6J mot den inbyggda servern.
Batterier och sol talar Modbus/SunSpec, inte OCPP. Värmepumpar talar
SG Ready (fyra lägen), och EEBus/Matter/OpenADR där pumpen eller
integrationen exponerar det via HA-entiteter. EnergyWizard bygger
ingen egen protokollserver som enheterna inte talar.

### 🌡️ Värmepump

- **✅ provad skarp:** Thermia (Husdata H66 Modbus)
- **🕶️ styrbar i skuggläge (ej hårdvaruprovad):** NIBE (S-serien lokalt API / F370/F730 preset / myUplink) · CTC (climate-preset) · Daikin (climate-preset (Onecta/Altherma)) · Mitsubishi (MELCloud climate-preset) · Panasonic (Aquarea via HeishaMon) · Qvantum (qvantum_qe6 preset) · IVT (climate-preset via HA (Rego/myUplink-väg)) · Bosch (climate-preset / myUplink) · Vaillant (climate-preset via HA (myVaillant)) · Viessmann (climate-preset via HA (ViCare)) · Ecoforest (climate-preset via HA) · Stiebel Eltron (climate-preset via HA (ISG)) · Toshiba (climate-preset via HA) · Hitachi (climate-preset via HA (Hi-Kumo)) · Fujitsu (climate-preset via HA) · Samsung (EHS climate-preset via HA (SmartThings)) · LG (Therma V climate-preset via HA (ThinQ)) · Mitsubishi Heavy (climate-preset via HA) · Atlantic (Cozytouch/Overkiz climate+water_heater (moln, modellberoende)) · Aira (SG Ready / climate via HA där den finns) · SG Ready (fyra lägen block/normal/extra/max via select/switch)

### 🔋 Husbatteri

- **🕶️ styrbar i skuggläge (ej hårdvaruprovad):** SolaX (solax_modbus (Charger Use Mode/Manual Mode)) · Growatt (solax_modbus Time 1 Mode) · Solis (solis_modbus RC Force Charge/Discharge) · Fronius (fronius_modbus Storage Control Mode) · FoxESS (foxess_modbus Work Mode / foxess-ha moln) · Huawei (huawei_solar forcible charge/discharge) · Sungrow (mkaiser Modbus EMS mode) · Sigenergy (Sigenergy-Local-Modbus Remote EMS) · SAJ (saj-h2-modbus Passive Mode) · AlphaESS (ha-alphaess-modbus dispatch) · Deye (Work Mode + max urladdningsström (ingen nätladdning)) · Sunsynk (Load Limit + max urladdningsström) · GoodWe (goodwe Inverter operation mode) · SolarEdge (solaredge-modbus-multi Storage Command Mode) · Emaldo (ha-emaldo set_slot_range) · Sonnen (ha_sonnenbatterie tjänster) · Victron (hass-victron ESS börvärde) · HomeWizard (homewizard Battery group charging strategy) · Solinteg (solax_modbus EMS BattCtrl) · Ferroamp (egen Modbus-drivrutin, opt-in) · GivEnergy (GivTCP mode Eco/Timed Charge/Timed Export) · Zendure (Zendure RestAPI operation_mode (lokalt)) · Sofar (solax_modbus Energy Storage Mode/Passive Mode) · EcoFlow (EcoFlow Energy lokal Modbus Automatic/Hold/Charge/Discharge) · Anker Solix (Anker Solix Official third_party_control / X1 Modbus) · E3/DC (hacs-e3dc RSCP set_power_mode (AI360 av)) · Tesla Powerwall (TEDAPI dispatch ladda/urladda + operation mode/backup reserve (odokumenterat, främst PW3)) · Kostal (extern batteristyrning via Modbus (installatör) + Min SoC i core) · Enphase (molnprofiler/reserv/charge-from-grid via ha-enphase-energy (lokal styrning borttagen i ny firmware)) · Fenecon (ha_openems läs/skriv mot FEMS/OpenEMS, REST-börvärde 60 s) · Pixii (pixiihome-controller beta charge/discharge (aggregator-varning))
- **👁️ läses, styrs inte:** SMA (HA läser bara; styrning kräver direkt Modbus/SunSpec-drivrutin) · Felicity (ha_felicity:s egen EMS styr; EW läser) · BYD (batteriet styrs alltid via växelriktaren (Fronius/SMA/Kostal/GoodWe)) · Pylontech (PYLON CAN/RS485 till växelriktaren; styrning via den) · Pytes (styrs via växelriktaren) · LG ESS (RESU via växelriktaren; Home 8/10 saknar HA-styrning) · RCT Power (HA läser bara; styrning kräver direkt protokolldrivrutin) · 1KOMMA5 (Heartbeat AI styr; API visar bara beslut) · KSTAR (exportgräns osäker; batteristyrning ej verifierad)

### ☀️ Solceller

- **✅ provad skarp:** SolarEdge (soleffekt + exportgräns) · Growatt (soleffekt via HA (summa))
- **🕶️ styrbar i skuggläge (ej hårdvaruprovad):** Huawei (exportgräns via huawei_solar-tjänster) · Sungrow (generisk exportgräns (W)) · Fronius (generisk exportgräns) · Enphase (exportgräns via moln (installatör, av som standard)) · APsystems (EZ1 output_limit / ECU zero export) · Hoymiles (OpenDTU/AhoyDTU effektgräns via MQTT/HA) · Solplanet (generisk exportgräns) · Kostal (generisk exportgräns) · Victron (ESS-börvärde styr nätflödet) · GoodWe (generisk exportgräns) · Deye (export via Work Mode) · SAJ (generisk exportgräns) · Sofar (feed-in limit via solax_modbus/core) · Sigenergy (generisk exportgräns) · Solinteg (generisk exportgräns) · SolaX (generisk exportgräns) · Solis (generisk exportgräns) · Atmoce (force charge/discharge + exportgräns via Modbus-gateway) · Ferroamp (exportgräns opt-in via egen Modbus)
- **👁️ läses, styrs inte:** SMA (läses via HA/Modbus; exportgräns kräver direktdrivrutin) · AlphaESS (soleffekt läses) · KSTAR (soleffekt läses) · Pixii (soleffekt läses) · Tigo (soleffekt läses; ingen exportgräns)

### ⚡ Elmätare

- **✅ provad skarp:** Tibber Pulse (effekt + fasström) · HomeWizard P1 (effekt + fasström)
- **👁️ läses, styrs inte:** Emporia (effekt läses via HA) · Sense (effekt läses via HA) · Aeotec (Home Energy Meter läses via HA) · Frient (HAN-mätare läses via HA) · Kamstrup (HAN/P1 läses via HA) · Shelly (effekt läses via HA) · Sourceful Zap (lokal REST effekt per fas)

### 🚗 Elbil

- **✅ provad skarp:** Tesla (climate + laddgräns) · Nissan (climate)
- **🕶️ styrbar i skuggläge (ej hårdvaruprovad):** Polestar (climate/laddgräns via HA där de finns) · Kia (Bluelink climate/laddgräns via HA) · Hyundai (Bluelink climate/laddgräns via HA) · Škoda (VW Group climate/laddgräns via HA) · Volvo (climate/laddgräns via HA) · Mercedes (climate/laddgräns via HA) · Audi (VW Group climate/laddgräns via HA) · Renault (climate/laddgräns via HA) · Peugeot (Stellantis climate/laddgräns via HA) · Citroën (Stellantis climate/laddgräns via HA) · Opel (Stellantis climate/laddgräns via HA) · Lexus (climate/laddgräns via HA) · Ford (climate/laddgräns via HA) · BYD (climate/laddgräns via HA) · Porsche (climate/laddgräns via HA) · Fiat (Stellantis climate/laddgräns via HA) · Jaguar (climate/laddgräns via HA) · XPeng (climate/laddgräns via HA) · Honda (climate/laddgräns via HA) · Mazda (climate/laddgräns via HA) · Subaru (climate/laddgräns via HA) · Smart (climate/laddgräns via HA)
- **👁️ läses, styrs inte:** Zeekr (SOC/range läses; climate/laddgräns osäkert, nycklar ur appen) · Volkswagen (ID via EU Data Act läsning; kommandon blockerade sedan 2026) · BMW (CarData SOC läses; climate/laddgräns osäkert) · Toyota (SOC läses; climate/laddgräns osäkert) · Cupra (läsning; kommandon blockerade sedan 2026) · Seat (läsning; kommandon blockerade sedan 2026)
- **❌ saknas (ingen lokal väg):** Nio (inget HA-repo hittat)

### 🔌 Laddbox

- **✅ provad skarp:** Easee (Easee-integration)
- **🕶️ styrbar i skuggläge (ej hårdvaruprovad):** Zaptec (max laddström + laddningsswitch) · Wallbox (pause/resume + max charging current) · NexBlue (charging switch + dynamisk strömgräns) · Charge Amps (uttagsswitch + max strömgräns) · GARO (garo_wallbox lägesväljare + strömgräns) · DEFA (ha-defa-power strömgräns) · go-e (HA-entiteter) · cFos (powerbrain current_limit_override) · Sungrow (ha-modbus-manager start/stopp + strömgräns) · FoxESS (A-serien via inbyggd OCPP 1.6J-server) · Alfen (OCPP 1.6J mot inbyggd server / HA-profil) · KEBA (OCPP 1.6J / HA-entiteter) · Mennekes (OCPP 1.6J mot inbyggd server) · ABB (Terra AC via OCPP 1.6J) · CTEK (CC2 via OCPP 1.6J / HA-profil) · myenergi zappi (myenergi-integration läge/strömgräns) · OpenEVSE (HA-entiteter / MQTT) · Etrel (OCPP 1.6J mot inbyggd server) · Hardy Barth (OCPP 1.6J mot inbyggd server) · Schrack (OCPP 1.6J mot inbyggd server) · EVBox (OCPP 1.6J mot inbyggd server) · Hypervolt (HA-entiteter) · Ohme (HA-entiteter (moln)) · Fronius Wattpilot (HA-entiteter) · Kostal Enector (OCPP 1.6J mot inbyggd server) · Huawei FusionCharge (OCPP 1.6J mot inbyggd server) · Growatt THOR (OCPP 1.6J mot inbyggd server) · SolaX EV Charger (OCPP 1.6J mot inbyggd server) · Sigenergy Sigen EV (OCPP 1.6J mot inbyggd server) · Webasto (OCPP 1.6J / HA-profil) · Ensto (OCPP 1.6J / HA-profil) · Schneider EVlink (OCPP 1.6J mot inbyggd server) · Ambibox (ambiCHARGE OCPP 1.6J/Modbus ström i mA)
- **👁️ läses, styrs inte:** Tesla Wall Connector (HA core läser bara; ingen OCPP - styr via bilens laddgräns) · Pod Point (moln läser status/energi; ingen styrning, supports_ocpp false) · Ferroamp DC2 (V2X utan dokumenterad lokal styrväg ännu)

### 🛁 Spabad

- **✅ provad skarp:** Gecko (climate/water_heater + givare)
- **🕶️ styrbar i skuggläge (ej hårdvaruprovad):** Balboa (climate / BWA water_heater) · Jacuzzi (SmartTub climate via HA där den finns) · Sundance (SmartTub climate via HA där den finns) · Arctic Spas (climate/water_heater via HA) · Lay-Z-Spa (Bestway climate via HA) · Bestway (climate via HA) · MSpa (climate/water_heater via HA) · Intex (climate via HA) · Shelly (relä + temperaturgivare)

## Repo/integration per märke

| Märke | Roll | Nivå | Repo/integration som används | Licens |
|---|---|---|---|---|
| SolaX | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wills106/homeassistant-solax-modbus (HACS) | Apache-2.0 |
| Growatt | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wills106/homeassistant-solax-modbus (HACS) | Apache-2.0 |
| Solis | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | Pho3niX90/solis_modbus (HACS) | se repo |
| Fronius | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | redpomodoro/fronius_modbus (HACS) | se repo |
| FoxESS | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | nathanmarlor/foxess_modbus + macxq/foxess-ha (HACS) | se repo |
| Huawei | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wlcrs/huawei_solar (HACS) | AGPL-3.0, bara öppna basen |
| Sungrow | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | mkaiser Sungrow-SHx Modbus YAML | se repo |
| Sigenergy | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | TypQxQ/Sigenergy-Local-Modbus (HACS) | se repo |
| SAJ | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | stanus74/home-assistant-saj-h2-modbus (HACS) | se repo |
| AlphaESS | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | senalse/ha-alphaess-modbus (HACS) | se repo |
| Deye | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Sunsynk | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| GoodWe | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core goodwe | core |
| SolarEdge | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | WillCodeForCats/solaredge-modbus-multi (HACS) | se repo |
| Emaldo | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wertigpar/ha-emaldo (HACS) | se repo |
| Sonnen | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | weltmeyer/ha_sonnenbatterie (HACS) | se repo |
| Victron | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | sfstar/hass-victron (HACS) | se repo |
| HomeWizard | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core homewizard | core |
| Solinteg | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wills106/homeassistant-solax-modbus (HACS) | Apache-2.0 |
| Ferroamp | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| GivEnergy | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | GivTCP add-on (MQTT) / givenergy-local (HACS) | se repo |
| Zendure | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | windsurf/hassio-zendure-restapi (HACS) | se repo |
| Sofar | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core sofar + wills106 solax-modbus Sofar-plugin | Apache-2.0/core |
| EcoFlow | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | shuette42/ecoflow-energy-ha (HACS) | se repo |
| Anker Solix | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | Anker Solix Official (HACS) / thomluther/ha-anker-solix | se repo |
| E3/DC | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | torbennehmer/hacs-e3dc RSCP (HACS) | se repo |
| Tesla Powerwall | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core tesla_fleet/teslemetry | core |
| Kostal | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core kostal_plenticore | core |
| SMA | battery | 👁️ läses, styrs inte | HA core sma (läsning) + FTW sma.lua Modbus | core/FTW |
| Felicity | battery | 👁️ läses, styrs inte | ha_felicity (HACS, egen EMS) | se repo |
| BYD | battery | 👁️ läses, styrs inte | bbr111/byd_hvs (läsning) + växelriktarens integration | se repo |
| Pylontech | battery | 👁️ läses, styrs inte | växelriktarens integration (PYLON CAN/RS485) | - |
| Pytes | battery | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| LG ESS | battery | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Enphase | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core enphase_envoy (läsning) | core |
| RCT Power | battery | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Fenecon | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| 1KOMMA5 | battery | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Pixii | battery | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| KSTAR | battery | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Thermia | heatpump | ✅ provad skarp | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| NIBE | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| CTC | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | CTC Local Easyconf/BMS community climate | se repo |
| Daikin | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core daikin/onecta climate | core |
| Mitsubishi | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core melcloud climate | core |
| Panasonic | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HeishaMon lokal HTTP | se repo |
| Qvantum | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| IVT | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA climate via Rego/myUplink-community | se repo |
| Bosch | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | myUplink / HA climate | se repo |
| Vaillant | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | myVaillant community (HACS) climate | se repo |
| Viessmann | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core vicare climate | core |
| Ecoforest | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Stiebel Eltron | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Toshiba | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Hitachi | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Fujitsu | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Samsung | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| LG | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Mitsubishi Heavy | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Atlantic | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Aira | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| SG Ready | heatpump | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Easee | charger | ✅ provad skarp | HA core easee | core |
| Zaptec | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | custom-components/zaptec (HACS) | se repo |
| Wallbox | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core wallbox | core |
| NexBlue | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core nexblue | core |
| Charge Amps | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | hass-chargeamps (HACS) | se repo |
| GARO | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | garo_wallbox (HACS) | se repo |
| DEFA | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | ha-defa-power (HACS) | se repo |
| go-e | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| cFos | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Sungrow | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | mkaiser Sungrow-SHx Modbus YAML | se repo |
| FoxESS | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | nathanmarlor/foxess_modbus + macxq/foxess-ha (HACS) | se repo |
| Alfen | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | OCPP 1.6J inbyggd server / HA ocpp | OCPP |
| KEBA | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core keba / OCPP 1.6J | core/OCPP |
| Mennekes | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| ABB | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| CTEK | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | OCPP 1.6J inbyggd server | OCPP |
| myenergi zappi | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | myenergi community (HACS) | se repo |
| Tesla Wall Connector | charger | 👁️ läses, styrs inte | HA-entiteter / bilens laddgräns | core |
| OpenEVSE | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Etrel | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Hardy Barth | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Schrack | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| EVBox | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Hypervolt | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Ohme | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Fronius Wattpilot | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Kostal Enector | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Huawei FusionCharge | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Growatt THOR | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| SolaX EV Charger | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Sigenergy Sigen EV | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Webasto | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Ensto | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Schneider EVlink | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Pod Point | charger | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Ambibox | charger | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Ferroamp DC2 | charger | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| SolarEdge | solar | ✅ provad skarp | WillCodeForCats/solaredge-modbus-multi (HACS) | se repo |
| Growatt | solar | ✅ provad skarp | wills106/homeassistant-solax-modbus (HACS) | Apache-2.0 |
| Huawei | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wlcrs/huawei_solar (HACS) | AGPL-3.0, bara öppna basen |
| Sungrow | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | mkaiser Sungrow-SHx Modbus YAML | se repo |
| Fronius | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | redpomodoro/fronius_modbus (HACS) | se repo |
| Enphase | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core enphase_envoy (läsning) | core |
| APsystems | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Hoymiles | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Solplanet | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Kostal | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core kostal_plenticore | core |
| SMA | solar | 👁️ läses, styrs inte | HA core sma (läsning) + FTW sma.lua Modbus | core/FTW |
| Victron | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | sfstar/hass-victron (HACS) | se repo |
| GoodWe | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core goodwe | core |
| Deye | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| SAJ | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | stanus74/home-assistant-saj-h2-modbus (HACS) | se repo |
| Sofar | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core sofar + wills106 solax-modbus Sofar-plugin | Apache-2.0/core |
| AlphaESS | solar | 👁️ läses, styrs inte | senalse/ha-alphaess-modbus (HACS) | se repo |
| KSTAR | solar | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Pixii | solar | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Sigenergy | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | TypQxQ/Sigenergy-Local-Modbus (HACS) | se repo |
| Solinteg | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wills106/homeassistant-solax-modbus (HACS) | Apache-2.0 |
| SolaX | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | wills106/homeassistant-solax-modbus (HACS) | Apache-2.0 |
| Solis | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | Pho3niX90/solis_modbus (HACS) | se repo |
| Atmoce | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Tigo | solar | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Ferroamp | solar | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Gecko | spa | ✅ provad skarp | HA gecko-integration | se repo |
| Balboa | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA core balboa / BWA MQTT | core |
| Jacuzzi | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | SmartTub community climate (HACS) | se repo |
| Sundance | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Arctic Spas | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Lay-Z-Spa | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Bestway | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | Bestway community climate (HACS) | se repo |
| MSpa | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Intex | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Shelly | spa | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Tesla | car | ✅ provad skarp | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Nissan | car | ✅ provad skarp | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Polestar | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Zeekr | car | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Kia | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Hyundai | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Škoda | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Volkswagen | car | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Volvo | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Mercedes | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| BMW | car | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Audi | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Renault | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Peugeot | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Citroën | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Opel | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Toyota | car | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Lexus | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Ford | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| BYD | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | bbr111/byd_hvs (läsning) + växelriktarens integration | se repo |
| Porsche | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Cupra | car | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Seat | car | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Fiat | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Jaguar | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| XPeng | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Nio | car | ❌ saknas (ingen lokal väg) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Honda | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Mazda | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Subaru | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Smart | car | 🕶️ styrbar i skuggläge (ej hårdvaruprovad) | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Tibber Pulse | meter | ✅ provad skarp | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| HomeWizard P1 | meter | ✅ provad skarp | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Emporia | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Sense | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Aeotec | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Frient | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Kamstrup | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Shelly | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
| Sourceful Zap | meter | 👁️ läses, styrs inte | HA-integration för märket (användaren installerar i HA/HACS) | integrationens egen licens; EW kopierar ingen kod |
