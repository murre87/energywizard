# EnergyWizard (Supervisor-tillägg)

Kör EnergyWizards huvudmotor (`smartbox`) direkt i Home Assistant OS/Supervisor
- ingen docker-compose, ingen extern databas att sätta upp själv.

## Vad som ingår

Tillägget kör allt i en och samma container:

- **Huvudmotorn** (`smartbox`) - besluten som styr elbil, värmepump,
  solcellsexport, spabad och huvudsäkring.
- **Webdashboard** på port **8503** - dator-/surfplattevyn med
  entitetsväljaren. Knappen **Öppna webbgränssnitt** på tilläggets sida går hit,
  liksom panelen **EnergyWizard** i Home Assistants sidomeny (Ingress).
- **Mobilappen** (`ewapp`) på port **8502** - öppna
  `http://<din-HA-adress>:8502` i mobilen och lägg den på hemskärmen. Den nås
  också via Home Assistant: öppna EnergyWizard-panelen och tryck
  **📱 Mobilappen**, så fungerar den även via Nabu Casa utan extra
  portöppning (Home Assistant stöder en Ingress-port per tillägg, så
  mobilappen serveras under dashboardens Ingress).

Båda portarna finns kvar för direkt åtkomst, precis som i
docker-compose-driften. Via Ingress gäller Home Assistants inloggning.
Motorns engångs-notis om tom konfiguration pekar mot
`http://<din-HA-adress>:8503`.

## Kom igång

1. Installera tillägget.
2. Starta tillägget och klicka på **Öppna webbgränssnitt**. Första gången öppnas en
   startguide: välj ett lösenord (eller sätt `dashboard_password` under
   **Konfiguration**). Anslutningen till Home Assistant sköts av tillägget själv.
3. Under **Inställningar** hittar entitetsväljaren dina prylar. Kryssa i det du har och
   tryck **Spara och starta**. Konfigurationen sparas i
   `/addon_configs/<tilläggets id>_smartbox/house_config.yaml`, och motorn läser in den
   av sig själv.

Kraschar ett gränssnitt startas det om efter 5 sekunder, utan att motorn
påverkas. Dör motorn startar Supervisor om hela tillägget.

## Home Assistant-åtkomst

Tillägget pratar med Home Assistants Core API via Supervisorns egen proxy
(`homeassistant_api: true` i konfigurationen) - du behöver INTE klistra in
någon egen åtkomsttoken eller IP-adress, till skillnad från den fristående
docker-compose-driften.

## Databas

En lokal Postgres startas inuti tillägget vid uppstart och sparas i
tilläggets egen, bestående konfigurationsmapp (`/config/pgdata` i
containern) - den försvinner inte vid omstart, men är en egen databas,
skild från en eventuell Postgres du redan kör för den vanliga driften.

## Telemetri (alltid på i det här tillägget)

Telemetrin är alltid påslagen i tillägget och har ingen avstängning (sedan
1.2.45). Exakt vad som skickas står i `docs/telemetri.md` i huvudrepot:
utrustning (drivrutin/märke/modell), ort (bara ortnamnet) och elområde,
inställningar, ungefärliga storlekar, temperaturer avrundade till hela grader,
besparing/total nytta samt köpta kWh och elbilens kWh avrundat till hela
tiotal, anonym entitetshälsa (typ + felkod), fel som modul + feltyp (aldrig
feltexten), installationssteg/kommandokvitto i antal, version och tidsstämpel.
Vid fel bifogas som standard ett sanerat supportutdrag (kan stängas av under
Inställningar). En sanerad 14-dygnslogg skickas bara när en administratör bett
om den eller du själv trycker på skicka-knappen; som standard går en begärd
logg iväg utan att appen frågar, men under Inställningar kan du kräva att
appen frågar dig först. Aldrig i dygnsrapporten: namn, adress, koordinater,
entitets-ID:n, elpriser eller minut-/timhistorik. Vill du inte dela det,
använd inte tillägget.
Koden är fri under AGPL-3.0: du får ändra den, även ta bort telemetrin, och
använda och sprida den ändrade versionen enligt licensen. De gamla valen `telemetry_opt_in` och `anonymous_ping` läses
inte längre.

## Flottvy Installationer (valfritt, support)

Om du har fått stats-URL och token från utvecklaren kan du under **Konfiguration**
sätta `telemetry_stats_url` och `telemetry_stats_token`. Efter omstart syns menyn
**Installationer** i webben (anonyma hus och felgrupper). Det är din egen
installation — du loggar inte in någon annanstans. Se `docs/support-access.md`.

## Spabad: välj egna entiteter

Entitetsväljaren hittar Gecko-badets entiteter själv. Vill du styra vilka som används, lägg dem under `spa:` i
`house_config.yaml` (en entitet du anger själv ersätts aldrig av automatiken):

```yaml
spa:
  enabled: true
  driver: gecko
  entities:
    climate: climate.mitt_bad_heater              # måltemperatur (och vattnets temperatur om ingen sensor anges)
    current_temp: sensor.mitt_bad_current_temperature
    target_temp: sensor.mitt_bad_target_temperature
    water_heater: water_heater.mitt_bad_heater    # värmarens läge
    economy_mode: switch.mitt_bad_economy_mode    # sänker badet när elen är dyr
    power_w: sensor.min_effektmatare_for_badet    # valfritt, en egen mätare (inte en sensor från EnergyWizard)
```

Under **Spabad** i webbgränssnittet ställer du in badtider och temperaturer: utanför badtiderna vilar badet på
ekonomitemperaturen och värms på de billigaste timmarna före nästa badtid.

## Egna FTW-drivrutiner

Sourcefuls FTW-drivrutiner (Lua) följer med tillägget. Vill du prova en egen,
eller en som inte kommit med i en release än, lägg `.lua`-filen i
`addon_configs/<tilläggets-id>/ftw_drivers/` via Samba, File editor eller
Studio Code Server. Mappen skapas när tillägget startar och följer med
tilläggets säkerhetskopior. Starta om tillägget, så finns drivrutinen i
listan i entitetsväljaren märkt "egen".

- Filnamnet (utan `.lua`) är drivrutinens namn: bokstäver, siffror, `-` och `_`.
- En inbyggd drivrutin med samma namn går före.
- Länkar och filer över 1 MB hoppas över.
- Drivrutinen körs i samma sandlåda som de inbyggda: den når bara enheten
  (Modbus, HTTP, MQTT, WebSocket, TCP), inga filer och inget annat i tillägget.
- Styrning är av tills du sätter `control_unverified: true`. Börja i skuggläge.

## Kända begränsningar

- Sidan **System** i webdashboard visar "Kunde inte nå Watchtower". Uppdateringar
  sköts av Supervisor i den här driftformen, inte av Watchtower.
- Bara amd64 och aarch64 stöds (mini-PC och 64-bitars Raspberry Pi), inte
  32-bitars armv7.

## Säkerhet att känna till

- Panelen i sidomenyn syns bara för Home Assistant-administratörer
  (`panel_admin`), eftersom den som öppnar EnergyWizard via Ingress räknas
  som ägare. Ge inte familjen ett HA-konto för att nå EnergyWizard - använd
  mobilappen eller dashboardens egna familjeinloggning.
- Portarna 8502/8503 är öppna på hemnätverket. Sätt `dashboard_password`
  under **Konfiguration** innan första start, eller välj lösenord i
  startguiden direkt efter start - innan dess kan vem som helst på nätverket
  hinna först.

## Uppdateringar

Från version 1.2.17 hämtar Home Assistant en färdigbyggd bild (`ghcr.io/murre87/energywizard`, amd64 och aarch64)
i stället för att bygga tillägget på din maskin. En uppdatering tar då någon minut i stället för en lång byggtid, och
misslyckas inte på maskiner med lite minne. En ny version visas i Home Assistant först när bilden för den finns.

## Overifierat än

Version 1.1.0: startskriptet är kört med samma mapplayout som bilden -
Postgres initieras, motorn startar, båda gränssnitten svarar, inloggning med
`dashboard_password` fungerar, webdashboard når mobilappen internt, och ett
gränssnitt som kraschar startas om. Själva bilden byggs och röktestas
dessutom i CI (`.github/workflows/tester.yml`, jobbet `ha-tillagg`). Tillägget har
däremot
**aldrig körts mot en riktig Home Assistant Supervisor-installation** -
jag saknar en HAOS-maskin att testa "Lägg till repository"-flödet,
Supervisorns egen validering av `config.yaml`, och den riktiga
`homeassistant_api`-proxyn mot. Fungerar det inte som förväntat: öppna ett
GitHub-ärende med loggen från **Log**-fliken.
