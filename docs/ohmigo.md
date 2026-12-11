# Ohmigo / falsk utetemperatur i EnergyWizard (#600)

Har du en äldre värmepump som saknar smart styrning/Modbus, men använder en **Ohmigo** (OhmOnWiFi, Ohmigo-USB via t.ex. `nsg/ohmigon`, `eklofmar/Ohmigo-in-Home-Assistant` eller ESPHome) på värmepumpens utegivaringång?

EnergyWizard har nu inbyggt stöd via drivrutinen `ohmigo` (`drivers/heatpump_ohmigo.py`) — helt lokalt via Home Assistant utan moln.

## Hur det fungerar
- EnergyWizard beräknar husets önskade värmeläge mot elpris, väderprognos och innetemperatur.
- **Billiga timmar (förvärmning):** skickar en något lägre falsk utetemperatur till Ohmigo (högst `max_boost_c: 5.0 °C` kallare än verklig utetemperatur, aldrig under `min_fake_temp: -15.0 °C`) — **inbyggt elpatron-skydd** så pumpen inte luras in i tillsats.
- **Dyra timmar (broms):** skickar en högre falsk utetemperatur (högst `max_brake_c: 12.0 °C` varmare, max `25.0 °C`) så pumpen vilar lugnt under pristoppen.
- **Fail-safe:** om den verkliga utetemperatursensorn (`outdoor_temp`) saknas eller är otillgänglig skickar EnergyWizard **ingenting**.
- **Skuggläge:** respekteras automatiskt (alla skrivningar går via HA `number.set_value`). Börja alltid i skuggläge ett par dagar!

## Exempel i `house_config.yaml`

```yaml
heat_pump:
  enabled: true
  driver: ohmigo
  neutral_room_temp: 21.0   # rumsbörvärde som motsvarar verklig utetemperatur
  gain: 2.5                 # °C skift på falsk utetemp per °C rumsdelta
  max_boost_c: 5.0          # max kallare än verklig utetemp (elpatron-skydd)
  max_brake_c: 12.0         # max varmare än verklig utetemp vid dyra timmar
  min_fake_temp: -15.0      # absolut lägsta falska utetemp
  max_fake_temp: 25.0       # absolut högsta falska utetemp
  entities:
    fake_outdoor_temp: number.ohmigo_outdoor_temp
    outdoor_temp: sensor.utomhustemperatur
    indoor_temp: sensor.inomhustemperatur
```

## Relaterade Home Assistant-projekt
- [nsg/ohmigon](https://github.com/nsg/ohmigon) (Home Assistant-tillägg för Ohmigo-USB)
- [eklofmar/Ohmigo-in-Home-Assistant](https://github.com/eklofmar/Ohmigo-in-Home-Assistant)
- [JohanAlvedal/PumpSteer](https://github.com/JohanAlvedal/PumpSteer) (AGPL-3.0 — inspiration för principen med virtuell utetemperatur)
