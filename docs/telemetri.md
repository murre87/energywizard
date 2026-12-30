# Telemetri och veckobrev

[← Tillbaka till README](../README.md)

## Telemetri (alltid på i EnergyWizards byggen)

**Telemetrin är alltid påslagen i EnergyWizards egna byggen och har ingen avstängning.** Vill du inte dela det som står
nedan, använd inte de byggena. EnergyWizard är fri programvara under AGPL-3.0: du får ändra koden, även ta bort
telemetrin, och använda och sprida den ändrade versionen enligt licensen. Den hjälper utvecklaren att se vilken utrustning som används och att hitta fel hos andra innan de behöver höra av sig.
Skickas en gång per dygn och vid start, till `https://energywizzard.profitalgos.com/telemetry`:

- **Ett slumpat installations-ID** (skapas vid första start och sparas i `/data/energywizard.json`, skickas hashat). Inget som går att koppla till dig.
- **Utrustningen:** drivrutin per kategori, märke och modell enligt Home Assistants enhetsregister, t.ex. `heatpump:generic_climate@NIBE#S1255`, `meter:ha@Tibber`, och var innetemperaturen kommer ifrån (givare i HA, värmepumpens givare eller ingen, och hur många innegivare). Inga entitets-ID:n. Dessutom anonym entitetshälsa: bara typ + felkod ur fasta listor, inga namn eller värden.
- **Inställningar och plats på ortsnivå:** priskälla, land, **elområde** (t.ex. SE3) och **ort** (bara ortnamnet, t.ex. från platscachen - aldrig koordinater eller adress), om batteriet styrs eller bara läses (och vilken förinställning), skuggläge/skarp styrning och tidstariff på/av. Orten och elområdet används för att se var installationerna finns och vilka elområden som behöver stöd; de skickas alltså, till skillnad från vad äldre text här påstod.
- **Ungefärliga storlekar:** batteri och elbil i intervall (t.ex. `10-15kWh`), huvudsäkringen i ampere.
- **Temperaturer:** inne och ute, avrundade till hela grader, en gång per dygn.
- **Besparing och förbrukning i stora drag:** vad styrningen (tajmning och spabad) sparat innevarande månad och sedan start, total nytta inkl. solel separat, räknade dygn, perioden de täcker, uppskattningsnivå (samlar data under 30 dygn, uppskattad månadstakt 30-59 dygn, fast månadsvärde från 60 dygn) - och **köpta kWh samt elbilens kWh över samma räknade dygn**, avrundat till hela tiotal. Köpta kWh skickas som rimlighetskontroll av besparingen per kWh. Inga elpriser, ingen minut-/timhistorik, bara de avrundade summorna en gång per dygn.
- **Fel:** var i koden ett fel uppstod (`modul.funktion`) och feltypen (t.ex. `ConnectionError`), avdubblat till högst en gång per timme per feltyp och högst 30 feltyper per timme. **Aldrig feltexten**, eftersom den kan innehålla adresser eller namn. Felen samlas och blir automatiskt ärenden här på GitHub (etiketten `auto-fel`), utan något som pekar ut ett hus. Till felrapporten bifogas som standard ett sanerat supportutdrag (senaste felrader + beslut, husets egna namn/plats/bilnamn bortskrubbade); det går att stänga av under Inställningar.
- Versionsnummer och en tidsstämpel.
- **Laddmål** (sedan 2026-12-30): bilens och husbatteriets SOC-mål som målprocent (t.ex. `soc_target:car_80`,
  `soc_target:battery_90_explicit`) och klar-tid som tid-typ (schema/ägarens tid/gissning/HA-entitet, t.ex.
  `ready_by:car_schedule`) - aldrig klockslaget, bilnamnet eller entitets-ID:n. Dessutom om nästa-steg-kortet för
  molnplaneringen visats (`planner:next_step_shown`), så det går att mäta om kortet hjälper hus att komma igång.
- **Rimlighetsflaggor** (sedan 2026-12-23): roll + flagga ur fasta listor när innegivarens namn säger källare/tvättstuga, bilens laddnivå aldrig rört sig från 100 % eller målladdningen under minst ett dygn, pristillägget aldrig bekräftats (standardvärde eller exakt kopierat), eller skarp styrning gått över ett dygn utan bekräftat kommando. Bara flaggan skickas - aldrig entitets-ID:n, namn eller värden - och den ändrar ingenting i styrningen.
- **Installationssteg och kommandokvitto** (sedan 2026-12-17): vilka steg installationen nått (installerad, skanning körd, utrustning sparad, mätare/innegivare vald, verifiering öppnad/godkänd, skuggläge, skarp styrning, första kommandot lyckades, aktiv efter 7 dygn) med sekunder sedan mätningen började, läget (skuggläge/skarp), och antal kommandon per typ som bekräftats, avvisats eller fått timeout. Bara namn ur fasta listor - inga entitets-ID:n, inga värden. Sedan 2026-12-20 följer också senaste skanningens förslag med som roll + antal (t.ex. värmepump×1, laddbox×2, eller 0 förslag) ur en fast rollista - aldrig entitets-ID:n, enhetsnamn eller värden. Det visar var installationer fastnar, så onboarding kan lagas där det faktiskt behövs.

Aldrig i dygnsrapporten: namn, adress, koordinater, IP-adresser i innehållet, entitets-ID:n, elpriser, avgifter eller mätvärden utöver det som står ovan (temperaturer avrundade till hela grader och de avrundade summorna för besparing/köpta kWh).
En sanerad logg för de senaste 14 dygnen skickas bara när en administratör bett om den eller du själv trycker på
skicka-knappen; husets egna känsliga ord (namn, plats, bilnamn) skrubbas bort innan den lämnar huset, den sparas
7 dagar och kan bara läsas av administratörerna. Som standard går en begärd logg iväg utan att appen frågar; under
Inställningar kan du kräva att appen frågar dig först. Se `smartbox/telemetry.py`
för exakt vad som skickas och `telemetry-collector/` för mottagaren.

## Supportåtkomst till Home Assistant (bara om du ger den)

Om supporten behöver se varför en bil, laddbox eller givare inte hittas kan du under
Inställningar › Appen ge tillfällig läsåtkomst i 24 timmar eller 7 dygn, eller skicka en
ögonblicksbild direkt. Samma sak går via supportkortet direkt under en felvarning på
Översikt: där skapas en supportkod, åtkomsten gäller i 7 dygn och ärendet mailas till
supporten med felbeskrivningen du godkänt och koden. Kan mailet inte skickas säger
appen det rakt ut i stället för att låtsas. Ögonblicksbilden innehåller entitetsnamn och värden från Home Assistant.
Inget kan styras eller ändras, din nyckel till Home Assistant lämnar aldrig huset och ingen port
behöver öppnas: EnergyWizard läser lokalt med sin egen anslutning och huset hämtar begäran självt.
Personer, plats, kameror, lås och larm följer aldrig med, och hemligheter och adresser tas bort
innan bilden lämnar huset. Den sparas i 7 dagar, kan bara läsas av administratörerna, och varje
begäran och hämtning skrivs i granskningsloggen. Åtkomsten kan återkallas när som helst i appen
och går annars ut av sig själv.



## Anonym felrapportering (#986, på från början, går att stänga av)

En gång per dygn skickar motorn en rapport till samma samlare (`/ingest/genomlysning`). Exakt fält, inget annat:

```json
{"id": "<slumpat id, 32 hextecken>", "findings": [{"code": "spa_enabled_without_entities", "equipment": "spa"}],
 "equipment": ["heat_pump", "spa"], "version": "1.2.3", "price_area": "SE3"}
```

- Felkoderna kommer ur en fast lista i `smartbox/genomlysning.py` (CODES), utrustningstyperna ur EQUIPMENT_TYPES.
- Id:t är eget och slumpat. Det hör inte ihop med telemetrins id, e-post eller registrering, och raderas när rapporteringen stängs av.
- Ingenting skickas förrän användaren sett exakt nästa rapport under Inställningar → Appen.
- Samlaren kräver exakt schema och en HMAC-signatur med nyckeln som följde med id:ts första rapport. Den tar högst 3 rapporter per id och dygn och högst 300 nya id:n i timmen, loggar ingen IP-adress för rapporterna och raderar dem efter 90 dagar.
- Administratörer ser bara antal hus per felkod: `GET /api/genomlysning?days=7`.

## Veckobrev (valfritt)

Vill du få en kort sammanfattning av nyheterna i EnergyWizard varje torsdag kl 11 kan du skriva in din e-postadress i appen (första sidan eller
Inställningar › Appen) eller i installationsguiden. Du bekräftar via ett mejl och kan avsluta med länken i varje brev. Adressen används bara
till veckobrevet, lämnas inte vidare, raderas när du avslutar och kopplas inte till telemetrin. Personuppgiftsansvarig är EnergyWizards skapare.
Se [newsletter/README.md](../newsletter/README.md).

