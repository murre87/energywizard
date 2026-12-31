# Batterier och växelriktare – vad EnergyWizard kan läsa och styra

Senast genomgången 2026-12-31. De 20 vanligaste husbatterierna och hybridväxelriktarna i Sverige och Norden, och hur
EnergyWizard pratar med var och en. Det finns tre vägar:

- **HA-förinställning**: Home Assistant-integrationen finns redan hos användaren. Installationsguiden känner igen den
  och fyller i styrningen själv (`smartbox/discovery.py`, `_battery_control_preset`). Lägesnamnen är integrationens
  egna och lästa i dess källkod, inte gissade.
- **FTW-drivrutin**: Sourcefuls Lua-drivrutin körs direkt mot enheten (Modbus TCP/HTTP/MQTT) utan HA-integration
  (`driver: ftw`, `smartbox/drivers/ftw_device.py`, 103 drivrutiner i `smartbox/ftw_drivers/`). Alltid läsande; styrning
  bara för verifierade drivrutiner eller med `control_unverified: true`.
- **Egen drivrutin**: skriven i EnergyWizard (Ferroamp).

"Verifierad" betyder provad på riktig hårdvara hos en användare. Allt annat är provat mot källkod och tester, och
bör köras i skuggläge först.

| # | Märke / modell | HA-integration | Läsa | Styra via HA | FTW-drivrutin | Status |
|---|---|---|---|---|---|---|
| 1 | Huawei SUN2000 + LUNA2000 | wlcrs/huawei_solar | ✅ | ✅ tjänster (tvångsladdning/-urladdning, 30 min åt gången) | `huawei` (läsande, styrning avstängd hos FTW) | Ny 2026-11-05, ej verifierad |
| 2 | SolarEdge + Home Battery / BYD (StorEdge) | solaredge_modbus_multi | ✅ | ✅ Storage Control/Command Mode | `solaredge` (sol, mätare, exportgräns) | Ny 2026-11-05, ej verifierad |
| 3 | Fronius GEN24 + BYD HVS | redpomodoro/fronius_modbus | ✅ | ✅ Storage Control Mode | `fronius`, `fronius_api` | Förinställning sedan 2026-11-03 |
| 4 | Sungrow SH-RT/RS + SBR | mkaiser/Sungrow-SHx (modbus-yaml) | ✅ | ✅ EMS mode + forced charge/discharge | `sungrow` (styrning finns i FTW) | Ny 2026-11-05, ej verifierad |
| 5 | Growatt SPH/MOD + ARK | wills106/solax-modbus (Growatt-plugin) | ✅ | ✅ Time 1 Mode | `growatt` | Förinställning |
| 6 | Solax X1/X3 Hybrid G4–G6 + Triple Power | wills106/solax-modbus | ✅ | ✅ Charger Use Mode + Manual Mode | `solax` | Förinställning |
| 7 | Solax Gen2 (SK-SU) | wills106/solax-modbus | ✅ | ✅ (Self Use / Back Up / Force Time Use) | – | **Verifierad** (#86, två växelriktare) |
| 8 | GoodWe ET/EH + Lynx | HA:s inbyggda goodwe | ✅ | ✅ Inverter operation mode (eco_charge/eco_discharge) | `goodwe` | Ny 2026-11-05, ej verifierad |
| 9 | FoxESS H3 + ECS | nathanmarlor/foxess_modbus, FoxESS Cloud | ✅ | ✅ Work Mode + Force Charge/Discharge | `foxess_h3_smart` | Förinställning |
| 10 | Solis RHI / S6 hybrid | Pho3niX90/solis_modbus | ✅ | ✅ RC Force Charge/Discharge | `solis`, `solis_string` | Förinställning |
| 11 | Ferroamp EnergyHub + ESO/ESM | (egen) | ✅ | ⚠️ egen Modbus-drivrutin, opt-in i Inställningar (Ferroamp-kortet) eller YAML | `ferroamp`, `ferroamp_modbus` | Egen drivrutin, **ej verifierad på riktig hårdvara** (0 verifierade hus) – skuggläge först, se nedan |
| 12 | Tesla Powerwall 2/3 | teslemetry / tesla_fleet | ✅ | ⚠️ bara självförbrukning ↔ backup (ingen tvingad urladdning i Teslas API) | – | Ny 2026-11-05 |
| 13 | Deye / Sunsynk | davidrapan/ha-solarman | ✅ | – (styrs via FTW-vägen) | `deye` (har styrning) | Styrning via `driver: ftw` (val i guiden), ej verifierad |
| 14 | SMA Sunny Tripower Smart Energy / Sunny Boy Storage | sma / pysmaplus | ✅ | ⏳ | `sma`, `sma_pv` (ingen styrning) | Läsning – styrning kräver SMA:s Modbus-register, planeras |
| 15 | Victron (ESS, Cerbo GX) | sfstar/hass-victron | ✅ | ✅ ESS-börvärde för nätet (+ ladda, − ladda ur) | `victron`, `victron_mqtt` | Ny 2026-11-06, ej verifierad |
| 16 | Sigenergy SigenStor | TypQxQ/Sigenergy-Local-Modbus | ✅ | ⚠️ via HA-integrationen: guiden föreslår Remote EMS-brytare (`enable_switch`) + lägesväljare (`sigenergy_ha`). Ej verifierad mot riktig anläggning. Fel rapporteras automatiskt av telemetrin som `battery_generic._ensure_enabled` | `sigenergy` (har styrning) | Styrning via `driver: ftw` (val i guiden), ej verifierad |
| 17 | Pixii PowerShaper / Home | – (ingen HA-integration) | ✅ via FTW | – | `pixii` (har styrning), `pixii_pv` | Styrning via `driver: ftw` (val i guiden), ej verifierad |
| 18 | Kostal Plenticore + BYD | HA:s inbyggda kostal_plenticore | ✅ | ⚠️ bara håll (lägsta laddnivå = nuvarande) | `kostal` | Ny 2026-11-06, ej verifierad |
| 19 | Alpha ESS SMILE | alphaess (moln) | ✅ | ⏳ (bara molnschema med anropsgränser) | `alphaess` | Läsning |
| 20 | Sonnen | weltmeyer/ha_sonnenbatterie | ✅ | ✅ manuellt läge + laddning/urladdning (tjänster) | `sonnen` | Ny 2026-11-06, ej verifierad |
| – | Enphase IQ Battery | HA:s inbyggda enphase_envoy | ✅ | ⚠️ bara självförbrukning ↔ full backup | – | Ny 2026-11-05 |
| – | Emaldo | [wertigpar/ha-emaldo](https://github.com/wertigpar/ha-emaldo) (via Emaldos moln) | ✅ laddnivå, batterieffekt (+ = urladdning, vänds automatiskt) och nät (`power_store_grid_power`, + = import) | ⚠️ förinställning `emaldo` (sedan 1.2.174): 15-minuterspass med `emaldo.set_slot_range` (`charge-100` / `discharge-low`), 30 minuter framåt, omskrivning var 5:e minut, auto = `reset_to_internal`. Tystnar EnergyWizard löper fönstret ut och batteriets AI tar över. Ingen effektstyrning, ingen håll | – | Byggd ur integrationens källa, inte provad på ett riktigt batteri (testare: #580). Solens aktuella effekt saknas i integrationen, den läses från växelriktaren. `ha-battery-optimizer` får inte styra samtidigt |
| – | HomeWizard Plug-In Battery | HA:s inbyggda homewizard | ✅ | ✅ laddstrategi | – | Förinställning |
| – | Solinteg MHT/MHS | Solinteg-plugin via Solax Modbus ([mappning](solinteg.md)) | ✅ via HA/FTW | – | `solinteg` (har styrning) | HA kräver annonserade lägen och signed effektbörvärde; annars bara mätning. Ej hårdvaruverifierad (#219), samarbete som standard. |
| – | SAJ H2 / HS2 / HS3 & eManager C1 Pro | – | ✅ via FTW (`saj`, `saj-emanager`) | – | `saj`, `saj-emanager` | Läser sol, batteri och mätare via Modbus TCP. **Läsning verifierad på riktig HS3** (med reservavläsning via växelriktarens batterispänning, #351). |
| – | Atmoce | – | ✅ via FTW (`atmoce`) | – | `atmoce` (har styrning) | Läser sol, batteri och mätare direkt via Modbus TCP. Styrning via `driver: ftw` ej verifierad på hårdvara. |
| – | Sofar Solar hybrid | – | ✅ via FTW (`sofar`) | – | `sofar` | Läser sol, batteri och mätare direkt via Modbus TCP. |
| – | KSTAR hybrid | – | ✅ via FTW (`kstar`) | – | `kstar` | Läser sol, batteri och mätare direkt via Modbus TCP. |
| – | VARTA storage | – | ✅ via FTW (`varta`) | – | `varta` | Läser batteri och mätare direkt via Modbus TCP. |
| – | OpenDTU / Hoymiles (bara sol) | – | ✅ via FTW (`opendtu`, `opendtu_mqtt`) | – | `opendtu`, `opendtu_mqtt` | Läser solproduktionen direkt via HTTP eller MQTT. |

## Ferroamp EnergyHub – egen drivrutin, overifierad, opt-in i Inställningar eller YAML

Ferroamp styrs inte via Home Assistant utan med EnergyWizards egen drivrutin
`ferroamp_modbus` lokalt via Modbus TCP (dokumenterad registermappning, se
[ferroamp-energyhub.md](ferroamp-energyhub.md)). Drivrutinen **kan** styra
(ladda/ladda ur/släppa till standardläge, plus exportgräns för sol), men den är
**inte verifierad på riktig hårdvara** (0 verifierade hus). Kör därför i
skuggläge först. Modbus måste vara påslaget av Ferroamp support, och
installationen sätts upp i Inställningar → Styrning (Ferroamp-kortet: adress,
Modbus/MQTT och intygen) eller för hand i YAML – guiden föreslår profilen,
men driftsättningen (verifiera att standardläget verkligen släpper
styrningen på just din firmware) görs på plats innan styrning slås på:

```yaml
battery:
  enabled: true
  driver: ferroamp_modbus
  control: samarbete            # läs bara; byt till styr först efter driftsättning
  default_mode_verified: false  # true först när standardlägets släppning verifierats på plats
  capacity_kwh: 10              # användbar kapacitet för planeringen, sätt verkligt värde
  reserve_soc: 20
  max_power_w: 3000
  modbus:
    host: 192.0.2.10            # exempel – byt mot din EnergyHubs adress
    port: 502
    unit_id: 1

solar:
  enabled: true
  driver: ferroamp_modbus
  control_enabled: false        # separat opt-in för exportgräns-skrivningar
  modbus:
    host: 192.0.2.10            # samma EnergyHub
    port: 502
    unit_id: 1
```

Styrning kräver alltså uttryckligt opt-in: `control: styr` **och**
`default_mode_verified: true` för batteriet, `control_enabled: true` separat
för sol/export. Väljs MQTT som kommandotransport (`command_transport: mqtt`
eller `modbus_mqtt_auto`) krävs dessutom egen `mqtt_control_verified: true` –
den ena transportens verifiering gäller aldrig den andra. En befintlig
`ferroamp_modbus`-konfiguration i filen skrivs inte över av guidens
generiska/avstängda generering vid Spara.

## Övriga drivrutiner i `smartbox/ftw_drivers/` (103 st, synkade från Sourceful)

`smartbox/ftw_drivers/` hålls automatiskt synkad mot [`srcfl/device-drivers`](https://github.com/srcfl/device-drivers) varje vecka (`.github/workflows/ftw-sync.yml`). Utöver hybridväxelriktarna ovan ingår även FTW-drivrutiner för:

- **Laddboxar (`capabilities = {"ev"}`):** `garo_glb` (GARO GLB), `myenergi_zappi` (myenergi zappi), `home_assistant_charger` (HA MQTT), samt `abb_terra`, `alfen`, `ctek`, `ctek_hybrid`, `ctek_v2`, `easee_cloud`, `etrel`, `goe`, `goe_http`, `hardybarth`, `keba`, `mennekes`, `openevse`, `schrack_ev`, `tesla_wall_connector`, `wallbox` och `zaptec_cloud`.
- **Värme & värmepumpar:** `ctc_ecozenith` (CTC EcoZenith i250/i255 via Modbus TCP), `lk_arc` (LK Systems LK Arc golvvärme via Modbus TCP), `wiser_heat` / `wiser_room` (Schneider Electric Wiser), samt `heishamon`, `myuplink` och `nibe_local`.

Observera att EnergyWizards `driver: ftw` (`smartbox/drivers/ftw_device.py`) i dag exponerar batteri och solceller; laddbox- och värmedrivrutinerna följer med i katalogen för framtida stöd och direkt Lua-testning.

## Drivrutinerna mot simulerade enheter (CI, utan hårdvara)

Två lager (se `tests/simulator/README.md`): våra egna drivrutiner — Ferroamp
Modbus/MQTT, Thermia/Husdata, NIBE, OCPP-laddbox — mot våra egna fake-enheter
över riktiga protokoll i vanlig CI, och FTW-drivrutinerna genom vår Lua-brygga
plus en simulerad OCPP-laddbox mot srcfl/device-simulator (MIT, Copyright
(c) 2026 Sourceful Labs AB) i GitHub Actions, även på pull requests som rör
drivrutinerna. Tecken kontrolleras strikt (FTW: `pv.w` negativ = produktion,
`battery.w` positiv = laddning, `meter.w` positiv = import; SDM630-mätaren
provas fasvis 900/600/300 W). Avvikelser rapporteras i artefakten
`ftw-simulator-rapport` och markeras xfail med orsak, aldrig tyst godkända.
Simulatorns Ferroamp-profil saknar RevD-registeruppsättningen, så Ferroamp
bevisas i det egna lagret i stället. Resultat 2026-11-06 (första lagret):

| Drivrutin | Läsning | Styrning (ladda 2 kW / ladda ur 2 kW) |
|---|---|---|
| sungrow | ✅ | ✅ följer båda |
| huawei | ✅ | – avstängd i FTW:s drivrutin (avsiktligt) |
| solaredge | ✅ (sol) | – inget batteri i simulatorns modell |
| solis, deye, pixii | ✅ | ⏳ kommandot godtas, men urladdningen syns inte inom 45 s – utreds |
| sma | ✅ | ❌ kommandot avvisas |
| fronius | ❌ solen läses som 0 W (känd avvikelse) | ❌ |

Simulatorverifiering räcker inte för att slå på styrning hos användare – det kräver fortfarande en riktig enhet –
men Sungrow är nu först i kön för `FTW_CONTROL_VERIFIED`.

## Så kommer vi vidare

1. **Verifiering**: varje "ej verifierad" behöver en användare som kör i skuggläge några dygn och sedan slår på
   styrningen och bekräftar att laddning, urladdning och återgång fungerar. Betatestare med utrustningen:
   Huawei LUNA (#144), Solax + Emaldo (#135, #580), Sungrow/GoodWe/SolarEdge – efterlys i Discord.
2. **FTW-styrning**: när en FTW-drivrutin provats med styrning på riktig hårdvara läggs den in i `FTW_CONTROL_VERIFIED`.
   Sungrow, Sonnen, Victron och SMA har styrvägar i FTW – de är först i kön.
3. **Deye/Sunsynk och Sigenergy via HA**: kräver att man skriver växelriktarens TOU-program eller Remote EMS-register.
   Görs när en testare finns (fel här kan låsa batteriet i fel läge).

## Behovsstyrd balansering

Se [behovsstyrd batteribalansering](battery-balancing.md) för opt-in-planering
utifrån modulernas laddnivåskillnad, stöd per telemetriväg och visning i EW.
