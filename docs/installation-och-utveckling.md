# Installation, utveckling och struktur

[← Tillbaka till README](../README.md)

Versionskontroll för Docker/Kubernetes med schemalagda och manuella kontroller: [konfigurationsguide](image-updates.md).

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
[ROADMAP](../ROADMAP.md), inte byggd än).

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
[ha-addon/smartbox/DOCS.md](../ha-addon/smartbox/DOCS.md) för vad som är
verifierat och vad som inte är det (aldrig testat mot en riktig Supervisor-
installation; bara amd64 och aarch64 stöds, inte 32-bitars armv7).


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

Ingen fil behöver redigeras. Allt sparas i `~/energywizard/data`. Den medföljande
Watchtower uppdaterar EnergyWizard var sjätte timme till senaste versionen, utan
att fråga och utan automatisk återställning om en version krånglar. Vill du
bestämma själv: ta bort `watchtower`-tjänsten och etiketten
`com.centurylinklabs.watchtower.enable=true` ur `docker-compose.yml` och
uppdatera med `docker compose pull && docker compose up -d`, eller pinna en
version i image-raden (t.ex. `ghcr.io/murre87/energywizard:1.2.355`) så att du
kan gå tillbaka. Sajten genererar en compose-fil där automatisk uppdatering är
ett uttryckligt val (standard: nej). Samma svar ger också mallar för
Portainer, Unraid och TrueNAS och ett Proxmox-skript. De är inte
provade på de värdarna än. Före installationen kan du på sajten välja
utrustning och se vad som kan styras, vad som bara läses och vad som
börjar i skuggläge.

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
   Motorns logg börjar med `📄 Husets konfiguration:` och visar filen, house_id och vad som är påslaget,
   så du ser att det är din fil som läses. En huvudsäkring som ändras i appen efteråt går före filen.
3. `docker compose --profile webdashboard up -d --build`. Utan `--build` hämtas den
   publicerade imagen och källkoden i repot används inte. Kör inte Watchtower mot
   de här containrarna medan du provar egen kod: etiketten på tjänsterna gör att
   den byter tillbaka till den publicerade imagen.
   Motorn (`smartbox`) syns i `docker compose logs -f smartbox`, webben på port 8503.
4. En egen drivrutin måste registreras i `smartbox/house_config.py` under samma
   namn som `heat_pump.driver` (eller motsvarande register för bil, laddbox, sol,
   spabad eller batteri), med `enabled: true`. Ett namn som inte står i registret
   läses men styr inget.
5. Guidens knapp **Skapa house_config.yaml från de här valen** bygger en ny fil
   från kryssen och tar med värmepump och säkring från filen motorn läser.
   **Ladda ner filen motorn läser** ger den monterade filen oförändrad.

Mobilappen (`ewapp`) har ingen egen port. Den nås via en reverse proxy, se
kommentarerna i `docker-compose.yml`. Vill du köra EnergyWizard under samma adress
som Home Assistant (Container-installation utan Supervisor), se
[kunskapsbanksartikeln](https://murre87.github.io/energywizard/kunskapsbank/ha-gateway.html).
</details>


## Kort i Home Assistant

Sex kort i appens stil: **Hemmet** (energiflöde, elpris med planklocka, bilar), **Värme** (termostatratt, varmvatten), **Bil**
(laddnivå och planerade pass över elpriset), **Ekonomi** (köpt och såld el, sparat genom tajmning) **Sol och batteri** (produktion, prognos och batteriets plan) och **Varmvatten och spabad** (temperatur och nästa badtid). De fungerar likadant för tillägget och Docker. De installeras via det separata kortarkivet [`murre87/energywizard-cards`](https://github.com/murre87/energywizard-cards) i Marknadsplatsen (HA 2026.11+) eller HACS (HA 2026.10 och äldre) – detta arkiv innehåller EnergyWizard-appen och Marknadsplatsen installerar inte arkiv med appar (#736). Se [ha-cards/README.md](../ha-cards/README.md).


## 🌍 Översätt

Webben och mobilappen finns på svenska och engelska. Språket väljs i startguiden och kan bytas
under Inställningar. Vem som helst kan rätta en text eller lägga till ett nytt språk direkt på
GitHub, utan att programmera: se [TRANSLATING.md](../TRANSLATING.md).


## ❤️ Stöd projektet

Den öppna grunden är gratis och fungerar lokalt utan abonnemang. Premiumplaneringen är gratis under öppen beta och får därefter en låg månadsavgift. Ingen reklam, ingen försäljning av användardata.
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
| ⏱️ **Tid** | snabbare svar på ärenden och fler funktioner från [ROADMAP](../ROADMAP.md) |

Andra sätt att hjälpa, som är minst lika mycket värda:

- ⭐ **Stjärnmärk repot** - det gör projektet lättare att hitta.
- 🙋 **Bli betatestare** - hör av dig om du har något av märkena som är
  markerade "overifierat" i [kunskapsbanken](https://murre87.github.io/energywizard/kunskapsbank/vaxelriktare.html).
- 🐛 **Rapportera fel** med loggen - [öppna ett ärende](https://github.com/murre87/energywizard/issues).



## Licens

EnergyWizard Open är fri programvara under [GNU Affero General Public License v3.0](../LICENSE) (AGPL-3.0).
Du får använda, ändra och sprida koden fritt. Den som sprider en ändrad version, eller kör den som en tjänst
åt andra, ska dela sin källkod under samma licens.

Det gäller även telemetrin: den är påslagen i våra egna byggen och har ingen avstängningsknapp, men den är
inget användningsvillkor. Du får ändra bort den och använda och sprida den ändrade versionen enligt AGPL-3.0.

Lua-drivrutinerna i `smartbox/ftw_drivers/` kommer från
[srcfl/device-drivers](https://github.com/srcfl/device-drivers) (Sourceful/FTW) och används och sprids enligt
upstreams AGPL-3.0, med upstreams licenstext och notiser medföljande oförändrade (`UPSTREAM-*` i samma mapp).
Inget separat tillstånd från Sourceful finns eller påstås; en tidigare formulering om ett "OK" var en
övertolkning och är struken (se #231). Lokala ändringar mot upstream står i tabellen i
`smartbox/ftw_drivers/NOTICE.md`, och rättningar skickas i första hand tillbaka till källan som pull requests.

**Gränsen mot de stängda delarna.** Homey-appen och den privata planeraren (premium) är separata program som
inte innehåller kod från den här AGPL-basen: Homey-appen är en tunn klient med egna drivrutiner, och planeraren
är en separat tjänst som basen pratar med över nätverket. Säkerhet och lokal styrning ligger alltid i den öppna
basen. Det är en kodgräns, inte ett juridiskt utlåtande: kopieras AGPL-kod in i en stängd del gäller AGPL-3.0
för den delen, och det ska i så fall sägas rakt ut i stället för att gömmas.


## Struktur

- `smartbox/` – styrmotorn (huvudloopen, drivrutinerna, prioritetsmotorn).
- `webdashboard/` – ny dator-/surfplatte-dashboard. `ewapp/` – mobilappen (PWA).
- `docs/` – den publika sidan (GitHub Pages).
- Bilderna byggs av GitHub (`.github/workflows/docker.yml`) till
  `ghcr.io/murre87/energywizard-*` och hämtas automatiskt av Watchtower.

## Avinstallera — släpp styrningen först

Ta inte bara bort containern/tillägget medan EnergyWizard styr skarpt: en
laddbox, pump eller batteri kan stå kvar i det läge systemet senast satte
(t.ex. sänkt laddström eller eco-läge). Slå först på **skuggläge** (eller stäng
av styrningen per enhet under Vem styr vad), vänta en minut så att prylarna
släpps tillbaka till sina egna scheman, och ta sedan bort containern/tillägget.
Dina data ligger kvar i datamappen tills du själv raderar den.

## Månadsrapport på mejl kräver egen SMTP

Arkiv, läsning, PDF och manuell sändning av månadsrapporten är öppna för alla.
Automatisk notis och automatiskt mejl den 2:a kräver registrering/premium, och
mejlet skickas via **din egen SMTP-server** (inställd i webben eller med
`EW_SMTP_*`-miljövariabler) — det finns ingen extern mejltjänst. Utan SMTP köas
mejlet ärligt i stället för att låtsas skickat.

## Android-appen bor i ett eget repo

Den riktiga Android-appen (QR-parning, widgets, pushnotiser via UnifiedPush med
distributörs-app som ntfy) utvecklas i
[murre87/energywizard-android](https://github.com/murre87/energywizard-android)
och laddas ner som signerad APK från sajten. Mappen `android/` i det här repot
är en gammal dubblett (0.1.0, utan push) som bara ligger kvar som historik —
bygg inte från den.
