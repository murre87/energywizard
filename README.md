# EnergyWizard

Versionskontroll för Docker/Kubernetes med schemalagda och manuella kontroller:
[konfigurationsguide](docs/image-updates.md).

**🇸🇪 Svenska · 🇬🇧 [English](README.en.md)**

[![Sponsra på GitHub](https://img.shields.io/badge/Sponsra-%E2%9D%A4-db61a2?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/murre87)
[![Licens: AGPL-3.0](https://img.shields.io/badge/licens-AGPL--3.0-blue)](LICENSE)
[![Tester](https://github.com/murre87/energywizard/actions/workflows/tester.yml/badge.svg)](https://github.com/murre87/energywizard/actions/workflows/tester.yml)
[![Sajten](https://img.shields.io/badge/sajt-murre87.github.io%2Fenergywizard-22d3a0)](https://murre87.github.io/energywizard/)
[![Översätt](https://img.shields.io/badge/%C3%B6vers%C3%A4tt-svenska%20%C2%B7%20English%20%C2%B7%20ditt%20spr%C3%A5k-38bdf8)](TRANSLATING.md)

> **Syfte:** Ett system som syftar till att få så lågt snittpris (kr/kWh) som möjligt utan att tappa komfort.

> [!IMPORTANT]
> **Om detta repo & den privata optimeringsmotorn (`energywizard-planner`):**
> **Detta publika repo används inte längre för utveckling av själva styr- och optimeringsmotorn.**
> - **Detta repo (AGPL-3.0, öppet & lokalt):** Hårdvarudrivrutiner, Home Assistant-integration, dashboard, mobilapp, din egen historik/databas och alla **lokala säkerhetsspärrar** (huvudsäkringsskydd, kompressorskydd, temperaturgolv och automatisk lokal fallback).
> - **Optimeringsmotorn (`energywizard-planner`, privat molntjänst):** All ny och avancerad styrning utvecklas exklusivt i vår privata motor — bl.a. **top-of-the-art Värmepumps-MPC (Model Predictive Control)** med 6–24 timmars dynamisk programmering, adaptiv spabadsförvärmning, samt smart elbil-, batteri- och varmvattenoptimering.
> - **Så får du tillgång (helt gratis under öppen beta / Early Access):**
>   1. Installera EnergyWizard via **Home Assistant Add-on** eller **Docker** nedan.
>   2. Öppna dashboarden → skriv din e-post i kortet **"Aktivera EnergyWizards molnoptimerare"** och klicka **"Aktivera gratis"** (1-klicksregistrering, inga manuella nycklar eller omstarter!).
>   3. Android-appen (signerad APK) laddas ner direkt från [murre87.github.io/energywizard](https://murre87.github.io/energywizard/#android).
> - *Varför privat motor?* Utvecklingen har kostat hundratals timmar, miljoner och åter miljoner AI-tokens, testning mot riktig hårdvara och serverdrift. Under öppen beta är motorn helt gratis; på sikt finansieras den via en låg månadsavgift (en liten bråkdel av vad EnergyWizard sparar åt huset) – helt utan reklam och utan försäljning av användardata.

**Ett komplett energistyrsystem som fattar minut-för-minut-beslut för hela huset efter
elpriset** – inte en punktlösning för en enda sak. Elbilsladdning, värmepump,
solcellsexport, husbatteri, spabad och huvudsäkringen koordineras tillsammans, byggt
ovanpå [Home Assistant](https://www.home-assistant.io/) så det pratar med
hårdvara som redan fungerar där.

![EnergyWizard webdashboard - Översikt](docs/skarmdumpar/webdashboard-oversikt.png)

- 🚗 **Elbil** - laddar till vald tid/nivå på de billigaste timmarna.
- 🌡️ **Värmepump** - sänker värmen automatiskt när elen är dyr, "laddar"
  husets egen värmetröghet när den är billig.
- 🔋 **Husbatteri** - dygnsplan kvart för kvart: när det ska ladda, spara och ladda ur.
- ☀️ **Solcellsexport** - vid minuspris regleras exporten ner till noll (solen täcker fortfarande huset och
  laddar batteriet, bara det som skulle säljas stryps). Över 0 kr exporteras överskottet som vanligt.
- 🛁 **Spabad med badtider** - ställ in vilka dagar och tider ni brukar bada. Utanför dem får badet
  svalna till ett eco-golv och värms upp i tid till nästa badtid, på de billigaste timmarna.
  Kört mot vår egen historik: 25-34 % mindre el till badet, ca 22 % även vintertid
  ([så funkar det](https://murre87.github.io/energywizard/kunskapsbank/spabad.html)).
- ⚡ **Effektvakt** - håller koll på huvudsäkringen så du slipper överträdelser.
- 📱 **Egen app** (`ewapp`, mobil/PWA) och **dator-/surfplattevy**
  (`webdashboard`) med full styrning, inte bara avläsning.

| Appen: Just nu | Appen: huset | Dagens plan |
|---|---|---|
| ![Just nu - vad som ger och drar el](docs/skarmdumpar/app-just-nu.png) | ![Huset i appen](docs/skarmdumpar/app-hus.png) | ![Planklockan](docs/skarmdumpar/planklocka.png) |

**Just nu** överst i appen och på webbens Översikt visar samma sak på samma sätt: sol, nät och batteri till
vänster, huset i mitten och det som drar el till höger (värmepump, varmvatten, spabad, elbil), med prickar som
rör sig åt det håll elen går.

![Webbens elbilsvy](docs/skarmdumpar/webdashboard-elbil.png)

Se [energywizard-sidan](https://murre87.github.io/energywizard/) för riktiga
siffror: styrningens egen besparing (tajmning och spabad) separat från solelens
värde, och total nytta inkl. solel märkt som det (mätt mot vad samma el hade
kostat med ett vanligt hushålls förbrukningsprofil, inte en gissad procentsats),
plus en kunskapsbank om hur styrningen fungerar. Månadstakt visas uppskattad
efter 30 räknade dygn och som fast värde efter 60; under 30 dygn samlas data.

## Lokal inlärning, inte en svart låda

Kärnan är en deterministisk prioritetsmotor (`smartbox/gpm.py`), inte en
gissande AI - men den förstärks av enkel maskininlärning som tränas lokalt på
**ditt eget hus** historik (`smartbox/learning.py`): hur fort huset och
spabadet värms upp och svalnar, beroende på utetemperatur och solinstrålning.
Modellerna räknas om automatiskt när ny data finns och används av
`smartbox/mpc.py` för att förutsäga hur mycket uppvärmning som faktiskt
behövs innan elen blir dyr. Ju längre systemet kört hos dig, desto bättre
anpassat blir det till just ditt hus - men det är per hus, ingen data delas
mellan installationer (en delad/poolad modell är en idé på
[ROADMAP](ROADMAP.md), inte byggd än).

**Status:** huvudstyrloopen (`smartbox/`) går sedan nyligen via en drivrutins-
arkitektur (`smartbox/drivers/`, se `smartbox/house_config.py`) istället för
hårdkodat mot ett specifikt hus. Det gör det genuint möjligt för andra att koppla
in sin egen hårdvara - men bara för de märken som redan har en drivrutin (se
nedan). Fler märken är ett väntat, naturligt sätt att bidra.

## Kör som Home Assistant-tillägg (Supervisor/HAOS)

[![Open your Home Assistant instance and show the add-on repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmurre87%2Fenergywizard)

Innehåller allt: huvudmotorn, webdashboard (port 8503, med entitetsväljaren)
och mobilappen (port 8502), plus en egen databas. Sätt bara ett
`dashboard_password` i tilläggets inställningar. Se
[ha-addon/smartbox/DOCS.md](ha-addon/smartbox/DOCS.md) för vad som är
verifierat och vad som inte är det (aldrig testat mot en riktig Supervisor-
installation).

## Komma igång (Docker, en rad)

Har du Home Assistant OS? Använd tillägget ovan i stället.

Annars, på en dator med Docker (t.ex. en Raspberry Pi, NUC eller NAS):

```bash
curl -fsSL https://raw.githubusercontent.com/murre87/energywizard/main/install.sh | bash
```

Öppna sedan `http://din-dator:8503`. Startguiden i webben tar resten:

1. **Välj ett lösenord.**
2. **Koppla Home Assistant.** Skriv in adressen och klistra in en token. Guiden testar anslutningen innan den sparar.
3. **Välj dina prylar.** Entitetsväljaren hittar dem i Home Assistant. Kryssa i det du har och tryck **Spara och starta**.

Ingen fil behöver redigeras. Allt sparas i `~/energywizard/data`, och EnergyWizard uppdaterar sig själv.

🕶️ **Vill du prova säkert först?** Slå på **Skuggläge** under Inställningar. Då räknar och planerar EnergyWizard som vanligt
bredvid ditt nuvarande system, men skickar ingenting till prylarna, och du ser en lista över vad den *hade* gjort.

Vill du hellre göra det själv räcker det med `docker-compose.enkel.yml`, som du sparar som
`docker-compose.yml` och startar med `docker compose up -d`. Eller utan compose:

```bash
docker run -d --name energywizard --restart unless-stopped -p 8503:8503 -p 8502:8502 -v energywizard:/data ghcr.io/murre87/energywizard:latest
```

<details>
<summary>Utvecklare: köra från källkoden med docker-compose.yml (flera containrar)</summary>

1. Klona repot. Kopiera `.env.example` till `.env` och fyll i `HA_URL` (t.ex.
   `http://192.168.1.10:8123`), `HA_TOKEN` och Postgres-uppgifterna. Kopiera
   `secrets/dashboard.env.example` till `secrets/dashboard.env` och sätt ett lösenord.
2. Skapa `config/house_config.yaml`. En fil med bara `house_id: "mitt-hus"` räcker för
   att starta. Se `config/house_config.example.yaml` för allt som går att ställa in, och
   `config/examples/emil_house.yaml` för ett riktigt, ifyllt hus.
   Sätt `HOUSE_CONFIG_HOST_PATH=./config/house_config.yaml` i `.env`.
3. `docker compose --profile webdashboard up -d --build`. Utan `--build` startar
   Docker den publicerade avbilden, och koden i klonen används inte. Kör inte
   Watchtower mot de här containrarna medan du provar egen kod: etiketten på
   tjänsterna gör att den byter tillbaka till den publicerade avbilden.
   Motorn (`smartbox`) syns i `docker compose logs -f smartbox`, webben på port 8503.
4. En egen drivrutin måste registreras i `smartbox/house_config.py` under samma
   namn som `heat_pump.driver` (eller motsvarande register för bil, laddbox, sol,
   spabad eller batteri), med `enabled: true`. Ett namn som inte står i registret
   läses men styr inget.
5. Knappen **Skapa house_config.yaml från de här valen** i guiden bygger en ny fil
   från kryssen. Den är inte filen motorn läser. Värmepump och säkring som du
   skrivit i `config/house_config.yaml` syns med **Ladda ner filen motorn läser**.

Mobilappen (`ewapp`) har ingen egen port. Den nås via en reverse proxy, se
kommentarerna i `docker-compose.yml`. Vill du köra EnergyWizard under samma adress
som Home Assistant (Container-installation utan Supervisor), se
[kunskapsbanksartikeln](https://murre87.github.io/energywizard/kunskapsbank/ha-gateway.html).
</details>

## Kort i Home Assistant

Sex kort i appens stil: **Hemmet** (energiflöde, elpris med planklocka, bilar), **Värme** (termostatratt, varmvatten), **Bil**
(laddnivå och planerade pass över elpriset), **Ekonomi** (köpt och såld el, sparat genom tajmning) **Sol och batteri** (produktion, prognos och batteriets plan) och **Varmvatten och spabad** (temperatur och nästa badtid). De fungerar likadant för tillägget och Docker. De installeras via det separata kortarkivet [`murre87/energywizard-cards`](https://github.com/murre87/energywizard-cards) i Marknadsplatsen (HA 2026.11+) eller HACS (HA 2026.10 och äldre) – detta arkiv innehåller EnergyWizard-appen och Marknadsplatsen installerar inte arkiv med appar (#736). Se [ha-cards/README.md](ha-cards/README.md).

## Vilka märken stöds idag

Allt går via enhetens egen Home Assistant-integration eller ett lokalt API, aldrig via egen
protokollkod mot okända register. Det som körs i skarp drift är markerat ✅. Resten är byggt mot
integrationernas källkod och väntar på en betatestare med riktig hårdvara.

| Delsystem | Stöds |
|---|---|
| 🌡️ **Värmepump** | ✅ Thermia via Husdata · ✅ alla med `climate`-entitet i HA · NIBE S-serien (lokalt API) · NIBE/Bosch/Atlantic/Daikin via myUplink · Panasonic Aquarea via HeishaMon · Thermia via ThermIQ (HA-integrationen) |
| 🔋 **Husbatteri** | styr: Solax Gen4-6 och Growatt (Solax Modbus), Solis (solis_modbus) och Fronius Gen24 (fronius_modbus), t.ex. med BYD HVS, FoxESS (lokalt och moln), HomeWizard Plug-In Battery · läser: Felicity, SolarEdge, GivEnergy, Huawei Luna, Sonnen, Victron m.fl., samt direkt i nätverket via `driver: ftw` (98 medföljande Sourceful FTW-drivrutiner): ✅ **SAJ (H2/HS2/HS3**, hårdvaruläst), **SAJ eManager, Deye/Sunsynk, Sigenergy, Solinteg, Pixii, Atmoce, Sofar, KSTAR, VARTA, AlphaESS, FoxESS H3-Smart** m.fl. Planeringsstil i fem steg och val om batteriet får sälja till nätet. |
| ☀️ **Solceller** | ✅ SolarEdge · Huawei SUN2000 · Growatt · Sungrow · Fronius · generisk exportgräns (Solis, Solplanet, Sigenergy m.fl.) · direkt via `driver: ftw` (SAJ, Deye, Sigenergy, Solinteg, Atmoce, Sofar, KSTAR, AlphaESS, OpenDTU/Hoymiles m.fl.) |
| ⚡ **Elmätare** | ✅ Tibber Pulse · HomeWizard P1 · P1/HAN-mätare med effekt i HA |
| 🚗 **Elbil** | ✅ Tesla · ✅ Nissan · generisk (valfri HA-entitet) |
| 🔌 **Laddbox** | ✅ Easee · OCPP (t.ex. Charge Amps, cFos, FoxESS) · Sungrow via ha-modbus-manager ([docs](docs/sungrow-wallbox.md), ej provad på hårdvara) · generisk (`switch`/`number`) |
| 🛁 **Spabad** | ✅ Gecko · Balboa · Shelly-relä |

### Alla fabrikat

Bara tillverkarna, utan modellnamn. Detaljerna, vad som styrs och vad som bara läses, står i tabellen ovan och på [sajten](https://murre87.github.io/energywizard/#utrustning).

- **🌡️ Värmepump:** Atlantic · Bosch · Daikin · IVT · NIBE · Panasonic · Thermia · alla med en klimatentitet i Home Assistant
- **🔋 Husbatteri:** AlphaESS · Deye · Emaldo · Enphase · Ferroamp · Fox ESS · Fronius · GivEnergy · GoodWe · Growatt · HomeWizard · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Sonnen · Sungrow · Sunsynk · Tesla · Varta · Victron
- **☀️ Solceller:** AlphaESS · APsystems · Deye · Enphase · Ferroamp · Fox ESS · Fronius · GoodWe · Growatt · Hoymiles · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Solplanet · Sungrow · Victron
- **⚡ Elmätare:** HomeWizard · Tibber · alla P1/HAN-mätare som finns i Home Assistant
- **🚗 Elbil:** Nissan · Tesla · alla bilar som finns i Home Assistant (t.ex. Kia, Škoda, Volkswagen, Volvo)
- **🔌 Laddbox:** Charge Amps · cFos · Easee · Fox ESS · Sungrow · alla OCPP-laddboxar
- **🛁 Spabad:** Balboa · Gecko · Shelly (relä)

Hur batteriet fungerar beroende på dina val, med bilder:
[Har du ett husbatteri?](https://murre87.github.io/energywizard/kunskapsbank/husbatteri.html) ·
värmepumparna: [Så styrs värmepumpen](https://murre87.github.io/energywizard/kunskapsbank/styra-varmepump-efter-elpris.html).

**Flera växelriktare?** Med den generiska soldrivrutinen (`driver: generic_number`) kan `pv_power_w` och `today_kwh`
vara en lista. Lägg till `sum_inverters: true` under `entities` så summeras de. Utan den är listan en reserv i tur och
ordning, t.ex. samma växelriktare via Modbus först och molnet som reserv.

**"Klar senast" från Home Assistant:** varje bil kan få en `ready_by`-entitet (en `input_datetime` med datum och tid,
bara tid, eller en sensor med tidsstämpel) och valfritt `ready_soc` (laddnivå i %). När tiden ligger framåt går den
före veckoschemat, och ändras den räknas laddplanen om direkt:

```yaml
evs:
  - id: bil
    entities:
      ready_by: input_datetime.bil_klar_senast
      ready_soc: input_number.bil_klar_procent   # valfritt, annars 100 %
```

**NIBE utan rumsbörvärde** (t.ex. via nibegw och integrationen Nibe Heat Pump): guiden kopplar värmekurvans
förskjutning (47011) som `curve_offset`, och EnergyWizard styr pumpen med den. Standard är 2 steg per grad kring 20,5 °C
inom −5…+5 (`offset_steps_per_c`, `offset_base_c`, `offset_min`, `offset_max` under `heat_pump:`).

**Egna laster** (t.ex. smartpluggar på tvättmaskin eller bastu) syns som egna rader i "Vad drar strömmen" och räknas
bort från det oförklarade:

```yaml
loads:
  - name: Tvättmaskin
    power: sensor.tvattmaskin_power
  - name: Bastu
    power: [sensor.bastu_l1_power, sensor.bastu_l2_power]   # en lista summeras
```

Saknas ditt märke? De generiska drivrutinerna (`generic_*`) täcker redan de
flesta fall så länge enheten redan fungerar i Home Assistant - ingen egen
protokollkod behövs. För riktigt märkesspecifik styrning - se
`smartbox/drivers/*.py` för gränssnitten och skicka gärna ett bidrag.

Se [ROADMAP.md](ROADMAP.md) för vad som är nästa rimliga steg och varför.

## Telemetri (alltid på i EnergyWizards byggen)

**Telemetrin är alltid påslagen i EnergyWizards egna byggen och har ingen avstängning.** Vill du inte dela det som står
nedan, använd inte de byggena. EnergyWizard är fri programvara under AGPL-3.0: du får ändra koden, även ta bort
telemetrin, och använda och sprida den ändrade versionen enligt licensen. Den hjälper utvecklaren att se vilken utrustning som används och att hitta fel hos andra innan de behöver höra av sig.
Skickas en gång per dygn och vid start, till `https://energywizzard.profitalgos.com/telemetry`:

- **Ett slumpat installations-ID** (skapas vid första start och sparas i `/data/energywizard.json`, skickas hashat). Inget som går att koppla till dig.
- **Utrustningen:** drivrutin per kategori, märke och modell enligt Home Assistants enhetsregister, t.ex. `heatpump:generic_climate@NIBE#S1255`, `meter:ha@Tibber`, och var innetemperaturen kommer ifrån (givare i HA, värmepumpens givare eller ingen). Inga entitets-ID:n.
- **Inställningar:** priskälla, land, om batteriet styrs eller bara läses (och vilken förinställning), skuggläge och tidstariff på/av.
- **Ungefärliga storlekar:** batteri och elbil i intervall (t.ex. `10-15kWh`), huvudsäkringen i ampere.
- **Temperaturer:** inne och ute, avrundade till hela grader, en gång per dygn.
- **Besparing:** vad styrningen (tajmning och spabad) sparat innevarande månad och sedan start, total nytta inkl. solel separat, samt räknade dygn och uppskattningsnivå (samlar data under 30 dygn, uppskattad månadstakt 30–59 dygn, fast månadsvärde från 60 dygn), avrundat till hela tiotal i din valuta, en gång per dygn. Inga elpriser eller förbrukning, bara de avrundade summorna.
- **Fel:** var i koden ett fel uppstod (`modul.funktion`) och feltypen (t.ex. `ConnectionError`), högst en gång per dygn och fel. **Aldrig feltexten**, eftersom den kan innehålla adresser eller namn. Felen samlas och blir automatiskt ärenden här på GitHub (etiketten `auto-fel`), utan något som pekar ut ett hus.
- Versionsnummer och en tidsstämpel.

Aldrig i dygnsrapporten: namn, adress, plats, IP-adresser i innehållet, andra mätvärden, elpriser, avgifter eller historik.
En sanerad logg för de senaste 14 dygnen skickas bara när en administratör bett om den. Som standard går den då iväg. Under Inställningar kan du kräva att appen frågar dig först. Se `smartbox/telemetry.py`
för exakt vad som skickas och `telemetry-collector/` för mottagaren.


## Veckobrev (valfritt)

Vill du få en kort sammanfattning av nyheterna i EnergyWizard varje torsdag kl 11 kan du skriva in din e-postadress i appen (första sidan eller
Inställningar › Appen) eller i installationsguiden. Du bekräftar via ett mejl och kan avsluta med länken i varje brev. Adressen används bara
till veckobrevet, lämnas inte vidare, raderas när du avslutar och kopplas inte till telemetrin. Personuppgiftsansvarig är EnergyWizards skapare.
Se [newsletter/README.md](newsletter/README.md).

## 🌍 Översätt

Webben och mobilappen finns på svenska och engelska. Språket väljs i startguiden och kan bytas
under Inställningar. Vem som helst kan rätta en text eller lägga till ett nytt språk direkt på
GitHub, utan att programmera: se [TRANSLATING.md](TRANSLATING.md).

## ❤️ Stöd projektet

EnergyWizard är gratis, utan abonnemang och utan reklam - och ska förbli så.
Det byggs på kvällar och helger, och det dyraste är inte koden utan att
**verifiera mot riktig hårdvara**: en växelriktare, värmepump eller laddbox
som ingen i projektet har kan bara stödjas på riktigt om någon testar den.

Mycket av koden skrivs, granskas och testas tillsammans med Claude, en AI som kostar pengar för varje timme
den arbetar. De senaste veckorna har det kostat runt 1 000 € att utveckla EnergyWizard, och allt delas gratis
med alla som använder det. Tycker du att projektet är värt det blir vi väldigt tacksamma för en sponsring,
stor som liten.

<p>
  <a href="https://github.com/sponsors/murre87"><img src="https://img.shields.io/badge/Sponsra_på_GitHub-%E2%9D%A4-db61a2?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsra på GitHub"></a>
</p>

| Ditt stöd går till | |
|---|---|
| 🔌 **Hårdvara att verifiera mot** | drivrutiner för fler märken (NIBE S, Huawei, Sungrow, Fronius, OCPP-laddare) |
| ☁️ **Drift** | telemetrimottagaren och testmiljön |
| ⏱️ **Tid** | snabbare svar på ärenden och fler funktioner från [ROADMAP](ROADMAP.md) |

Andra sätt att hjälpa, som är minst lika mycket värda:

- ⭐ **Stjärnmärk repot** - det gör projektet lättare att hitta.
- 🙋 **Bli betatestare** - hör av dig om du har något av märkena som är
  markerade "overifierat" i [kunskapsbanken](https://murre87.github.io/energywizard/kunskapsbank/vaxelriktare.html).
- 🐛 **Rapportera fel** med loggen - [öppna ett ärende](https://github.com/murre87/energywizard/issues).

Senaste hälsningarna från dem som bjudit på en kaffe (uppdateras varje natt av
`.github/workflows/buy-me-a-coffee.yml`):

<!--START_SECTION:buy-me-a-coffee-->
<!--END_SECTION:buy-me-a-coffe-->

## Licens

EnergyWizard Open är fri programvara under [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0).
Du får använda, ändra och sprida koden fritt. Den som sprider en ändrad version, eller kör den som en tjänst
åt andra, ska dela sin källkod under samma licens.

## Struktur

- `smartbox/` – styrmotorn (huvudloopen, drivrutinerna, prioritetsmotorn).
- `webdashboard/` – ny dator-/surfplatte-dashboard. `ewapp/` – mobilappen (PWA).
- `docs/` – den publika sidan (GitHub Pages).
- Bilderna byggs av GitHub (`.github/workflows/docker.yml`) till
  `ghcr.io/murre87/energywizard-*` och hämtas automatiskt av Watchtower.
