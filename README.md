# EnergyWizard

**Control your whole home's electricity by price — heat pump, EV, battery, solar and hot tub together, not one by one.**

EnergyWizard plans the day quarter-hour by quarter-hour: the house buys electricity when it is cheap and holds off when it is expensive, without going cold or leaving the car uncharged. It builds on [Home Assistant](https://www.home-assistant.io/) and talks to hardware that already works there.

🇬🇧 English · 🇸🇪 [Svenska](README.sv.md) · License [AGPL-3.0](LICENSE)

[![Tests](https://github.com/murre87/energywizard/actions/workflows/tester.yml/badge.svg)](https://github.com/murre87/energywizard/actions/workflows/tester.yml)
[![Site](https://img.shields.io/badge/site-murre87.github.io%2Fenergywizard-22d3a0)](https://murre87.github.io/energywizard/en/)

![EnergyWizard overview (example house, example data)](docs/skarmdumpar/en/oversikt-desktop.png)

*Screenshot: example house with example data — your numbers come from your own house.*

## Install

**Home Assistant OS?** Add EnergyWizard as an add-on — everything is included, just set a password. Honestly labelled: the add-on supports amd64/aarch64 (not 32-bit armv7) and has not yet been run against a real Supervisor installation.

[![Open in Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmurre87%2Fenergywizard)

**Docker** (Raspberry Pi, NUC, NAS):

```bash
curl -fsSL https://raw.githubusercontent.com/murre87/energywizard/main/install.sh | bash
```

Then open `http://your-computer:8503`. The setup guide connects Home Assistant and finds your devices — no file editing needed. To try it safely first there is **shadow mode**: EnergyWizard plans as usual but sends nothing to your devices, and you see what it *would* have done.

More on installation and development: [docs/en/installation-and-development.md](docs/en/installation-and-development.md)

## What it controls

| | |
|---|---|
| **Heat pump** | Heats when electricity is cheap, coasts on stored heat when it is expensive. Comfort is kept. |
| **EV & charger** | Charges to your chosen time and level in the cheapest hours. |
| **Home battery & solar** | A daily plan for charging, saving and discharging. Export is curtailed at negative prices. |
| **Hot tub** | Cools to an eco floor between bath times and is warm in time for the next bath. |
| **Main fuse** | A power guard so the fuse is never overloaded. |

A mobile app, a desktop/tablet view and Home Assistant cards are included. Real figures from a real house: [murre87.github.io/energywizard/en](https://murre87.github.io/energywizard/en/)

## Free and premium — plainly

| Free and open (this repo, AGPL-3.0) | Premium (the cloud optimiser) |
|---|---|
| Drivers, Home Assistant integration, dashboard, app, your own history and all local safety interlocks. Works locally, even without a subscription. | The advanced planning: heat pump, hot tub, EV, battery and hot water optimised together across the day. **Free during the open beta**, then a low monthly fee. No ads, no sale of user data. |

Activate premium in the dashboard with your email — one click, no keys. The Android app (signed APK) downloads from [the site](https://murre87.github.io/energywizard/en/#android).

## Supported brands

Thermia, NIBE, Panasonic, Daikin, Mitsubishi, CTC, Bosch, IVT · Huawei, Growatt, Sungrow, SAJ, Solis, Fronius, Ferroamp, FoxESS, Sigenergy, Deye and more · Easee, Zaptec, go-e and OCPP chargers (incl. EnergyWizard's built-in OCPP server) · Tesla, Nissan, Polestar, Zeekr and every car in Home Assistant · Tibber Pulse and P1/HAN meters · Gecko and Balboa hot tubs.

What is controlled, what is only read and what awaits hardware verification is in the [hardware list](docs/en/supported-hardware.md). Missing your brand? Generic drivers cover most things that already work in Home Assistant.

## More

- [Documentation & knowledge base](https://murre87.github.io/energywizard/en/)
- [Telemetry — exactly what is sent](docs/en/telemetry.md)
- [Home Assistant cards](https://github.com/murre87/energywizard-cards) (separate repository — the Marketplace does not install app repositories)
- [Translate](TRANSLATING.md) · [Roadmap](ROADMAP.md) · [Report a bug](https://github.com/murre87/energywizard/issues)

## ❤️ Support the project

EnergyWizard is built in evenings and weekends. [Sponsorship](https://github.com/sponsors/murre87) goes to hardware to verify against and running costs.

Latest messages from those who bought a coffee (updated nightly by `.github/workflows/buy-me-a-coffee.yml`):

<!--START_SECTION:buy-me-a-coffee-->
<!--END_SECTION:buy-me-a-coffee-->

**License:** [AGPL-3.0](LICENSE)
