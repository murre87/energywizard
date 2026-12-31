# Simulator-test av drivrutiner (utan hårdvara)

Två lager, båda över riktiga socketar på localhost:

## 1. Våra egna drivrutiner mot våra egna fake-enheter (vanlig CI)

`fake_devices.py` är EnergyWizards egen kod: en Modbus TCP-enhet med
registerbanker och felinjektion, en minimal MQTT 3.1.1-broker med simulerad
Ferroamp extapi-sida, och en minimal OCPP 1.6J-laddbox.
`test_own_drivers_simulated.py` kör dem i vanlig CI (`tester.yml`) och i
`simulator.yml`.

Märken: Ferroamp EnergyHub (Modbus RevD + MQTT extapi), Thermia/Husdata H66,
NIBE S-serie (rymdvärme), generisk OCPP 1.6-laddbox.

Felklasser: float32-ordordning (lågt/högt ord först), tecken
(laddning/urladdning, produktion, minusgrader som 65536-komplement,
gradminuter), kW mot W, register-exception, NaN/orimlig SOC, fel
enhets-id/tyst enhet, MQTT nak/tystnad (aldrig fake-success), OCPP
fasströmmar/obalans/enfasbil och profilavslag utan fasväxling (omräkning
eller paus, aldrig tredubbel ström).

## 2. FTW-drivrutiner + OCPP-box mot Sourcefuls simulator (GitHub Actions)

`test_ftw_simulated.py` och `test_ocpp_simulated.py` kör mot
[srcfl/device-simulator](https://github.com/srcfl/device-simulator) —
**MIT License, Copyright (c) 2026 Sourceful Labs AB** — i låst version.
Simulatorn checkas ut och byggs bara i GitHub Actions
(`.github/workflows/simulator.yml`, även på pull requests som rör
drivrutinerna); ingen FTW-kod kopieras in i det här repot. FTW:s
Lua-drivrutiner i `smartbox/ftw_drivers/` är AGPL och har sina egna
notiser där.

Märken: Sungrow, Huawei, SolarEdge, Fronius, SMA, Solis, Deye, Pixii och
Ferroamp (`ferroamp_modbus`) som växelriktare/batteri, Eastron SDM630 som
mätare (fasströmmar 900/600/300 W import), samt simulatorns OCPP-laddbox
mot vår egen OCPP-server (gräns 10 A på tre faser, paus 0 A).

Tecken kontrolleras strikt efter FTW:s konvention (`pv.w` negativ =
produktion, `battery.w` positiv = laddning, `meter.w` positiv = import).
Avvikelser rapporteras i `out/report.json` (artefakt) och markeras xfail
med orsak — de passerar aldrig tyst. Kända avvikelser: Fronius läser solen
som 0 W mot simulatorn; simulatorns Ferroamp-profil saknar
RevD-registeruppsättningen, så den vägen bevisar inget om Ferroamp ännu
(vår egen Ferroamp-drivrutin bevisas i lager 1 i stället).

Första körningen hittade ett riktigt fel i vår OCPP-drivrutin: profilen
saknade `startSchedule` (krävs för Absolute i OCPP 1.6), så simulatorboxen
svarade Accepted på 10 A men bilen drog ändå 16 A. Fixat i
`smartbox/ocpp_charger.py` och låst med test i båda lagren.

Simulatorverifiering ersätter inte riktig hårdvara: styrning slås på hos
användare först efter prov på verklig enhet, som förut.

## Köra lokalt

```bash
python -m pytest -q tests/simulator/test_own_drivers_simulated.py --noconftest
# FTW-lagret kräver simulatorbinären (Go): se simulator.yml för bygge,
# sedan start_sims.sh <binär> och EW_DEVSIM_BIN=<binär> pytest tests/simulator
```
