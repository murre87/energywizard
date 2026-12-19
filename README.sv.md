# EnergyWizard

**Styr hela husets el efter priset — värmepump, elbil, batteri, solceller och spabad tillsammans, inte var för sig.**

EnergyWizard planerar dygnet kvart för kvart: huset köper el när den är billig och låter bli när den är dyr, utan att det blir kallt inne eller bilen står oladdad. Det bygger på [Home Assistant](https://www.home-assistant.io/) och pratar med hårdvara som redan fungerar där.

🇸🇪 Svenska · 🇬🇧 [English](README.md) · Licens [AGPL-3.0](LICENSE)

[![Tester](https://github.com/murre87/energywizard/actions/workflows/tester.yml/badge.svg)](https://github.com/murre87/energywizard/actions/workflows/tester.yml)
[![Sajten](https://img.shields.io/badge/sajt-murre87.github.io%2Fenergywizard-22d3a0)](https://murre87.github.io/energywizard/)

![EnergyWizard Översikt (exempelhus, exempeldata)](docs/skarmdumpar/oversikt-desktop.png)

*Skärmdump: exempelhus med exempeldata — dina siffror kommer från ditt eget hus.*

## Installera

**Home Assistant OS?** Lägg till EnergyWizard som tillägg — allt ingår, sätt bara ett lösenord. Ärligt märkt: tillägget stöder amd64/aarch64 (inte 32-bitars armv7) och har ännu inte körts mot en riktig Supervisor-installation.

[![Öppna i Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmurre87%2Fenergywizard)

**Docker** (Raspberry Pi, NUC, NAS):

```bash
curl -fsSL https://raw.githubusercontent.com/murre87/energywizard/main/install.sh | bash
```

Öppna sedan `http://din-dator:8503`. Startguiden kopplar Home Assistant och hittar dina prylar — ingen fil behöver redigeras. Vill du prova säkert först finns **skuggläge**: EnergyWizard planerar som vanligt men skickar ingenting till prylarna, och du ser vad den *hade* gjort.

Mer om installation och utveckling: [docs/installation-och-utveckling.md](docs/installation-och-utveckling.md)

## Vad den styr

| | |
|---|---|
| **Värmepump** | Värmer när elen är billig, glider på lagrad värme när den är dyr. Komforten hålls. |
| **Elbil & laddbox** | Laddar till vald tid och nivå på de billigaste timmarna. |
| **Husbatteri & solceller** | Dygnsplan för att ladda, spara och ladda ur. Exporten stryps vid minuspris. |
| **Spabad** | Svalnar till ett eco-golv mellan badtiderna och är varmt i tid till nästa bad. |
| **Huvudsäkringen** | Effektvakt så att säkringen aldrig överbelastas. |

App för mobilen, vy för dator/surfplatta och kort till Home Assistant ingår. Riktiga siffror från ett riktigt hus: [murre87.github.io/energywizard](https://murre87.github.io/energywizard/)

## Gratis och premium — rakt sagt

| Gratis och öppet (detta repo, AGPL-3.0) | Premium (molnoptimeraren) |
|---|---|
| Drivrutiner, Home Assistant-integration, dashboard, app, din egen historik och alla lokala säkerhetsspärrar. Fungerar lokalt, även utan abonnemang. | Den avancerade planeringen: värmepump, spabad, elbil, batteri och varmvatten optimerade tillsammans över dygnet. **Gratis under öppen beta**, därefter en låg månadsavgift. Ingen reklam, ingen försäljning av användardata. |

Aktivera premium i dashboarden med din e-post — ett klick, inga nycklar. Android-appen (signerad APK) laddas ner från [sajten](https://murre87.github.io/energywizard/#android).

## Stödda märken

Thermia, NIBE, Panasonic, Daikin, Mitsubishi, CTC, Bosch, IVT · Huawei, Growatt, Sungrow, SAJ, Solis, Fronius, Ferroamp, FoxESS, Sigenergy, Deye m.fl. · Easee, Zaptec, go-e och OCPP-laddboxar (även EnergyWizards inbyggda OCPP-server) · Tesla, Nissan, Polestar, Zeekr och alla bilar i Home Assistant · Tibber Pulse och P1/HAN-mätare · Gecko- och Balboa-spabad.

Vad som styrs, vad som bara läses och vad som väntar på hårdvaruverifiering står i [märkeslistan](docs/markeslista.md). Saknas ditt märke? Generiska drivrutiner täcker det mesta som redan fungerar i Home Assistant.

## Mer

- [Dokumentation & kunskapsbank](https://murre87.github.io/energywizard/)
- [Telemetri — exakt vad som skickas](docs/telemetri.md)
- [Kort till Home Assistant](https://github.com/murre87/energywizard-cards) (separat arkiv — Marknadsplatsen installerar inte arkiv med appar)
- [Översätt](TRANSLATING.md) · [Roadmap](ROADMAP.md) · [Rapportera fel](https://github.com/murre87/energywizard/issues)

## ❤️ Stöd projektet

EnergyWizard byggs på kvällar och helger. [Sponsring](https://github.com/sponsors/murre87) går till hårdvara att verifiera mot och drift.

Senaste hälsningarna från dem som bjudit på en kaffe (uppdateras varje natt av `.github/workflows/buy-me-a-coffee.yml`):

<!--START_SECTION:buy-me-a-coffee-->
<!--END_SECTION:buy-me-a-coffee-->

**Licens:** [AGPL-3.0](LICENSE)
