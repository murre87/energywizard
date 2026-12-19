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
- **Installationssteg och kommandokvitto** (sedan 2026-12-17): vilka steg installationen nått (installerad, skanning körd, utrustning sparad, mätare/innegivare vald, verifiering öppnad/godkänd, skuggläge, skarp styrning, första kommandot lyckades, aktiv efter 7 dygn) med sekunder sedan mätningen började, läget (skuggläge/skarp), och antal kommandon per typ som bekräftats, avvisats eller fått timeout. Bara namn ur fasta listor - inga entitets-ID:n, inga värden. Det visar var installationer fastnar, så onboarding kan lagas där det faktiskt behövs.

Aldrig i dygnsrapporten: namn, adress, koordinater, IP-adresser i innehållet, entitets-ID:n, elpriser, avgifter eller mätvärden utöver det som står ovan (temperaturer avrundade till hela grader och de avrundade summorna för besparing/köpta kWh).
En sanerad logg för de senaste 14 dygnen skickas bara när en administratör bett om den eller du själv trycker på
skicka-knappen; husets egna känsliga ord (namn, plats, bilnamn) skrubbas bort innan den lämnar huset, den sparas
7 dagar och kan bara läsas av administratörerna. Som standard går en begärd logg iväg utan att appen frågar; under
Inställningar kan du kräva att appen frågar dig först. Se `smartbox/telemetry.py`
för exakt vad som skickas och `telemetry-collector/` för mottagaren.




## Veckobrev (valfritt)

Vill du få en kort sammanfattning av nyheterna i EnergyWizard varje torsdag kl 11 kan du skriva in din e-postadress i appen (första sidan eller
Inställningar › Appen) eller i installationsguiden. Du bekräftar via ett mejl och kan avsluta med länken i varje brev. Adressen används bara
till veckobrevet, lämnas inte vidare, raderas när du avslutar och kopplas inte till telemetrin. Personuppgiftsansvarig är EnergyWizards skapare.
Se [newsletter/README.md](../newsletter/README.md).

