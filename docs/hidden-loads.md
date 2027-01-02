# Dolda laster: kliv mot utetemperatur och alltid-på-last (#1174)

Insiktskort på Historik-sidan i webben, byggt enbart på läsning ur husets
egen historik (`sensor_log`). Det fungerar i skuggläge, skriver aldrig till
någon enhet och stänger aldrig av något.

## Vad kortet visar

1. **Kliv mot utetemperatur.** Nattimmarnas förbrukning (22–05) passas mot
   modellen `effekt = a + b·utetemperatur + kliv·(temp < tröskel)`, så en jämn
   uppvärmningslutning inte misstas för ett kliv. Kända laster som mäts
   (kompressor, spa, elbil, batteriladdning) dras bort först. Ett kliv visas
   bara om det är minst 150 W, har minst 40 timmar och 10 dygn på varje sida
   om tröskeln och är minst fyra gånger sin osäkerhet. Exempel: en värmekabel
   som drar ~1,1 kW under −1 °C.
2. **Alltid-på-last / standby.** Lägsta stadiga nattförbrukning (nattminimum
   00–04 per natt). Nivån tas från nätter på minst 12 °C när det finns minst
   sju sådana, annars från de 30 varmaste nätterna, så vintervärme inte blir
   standby (#1222). Värmepumpens effekt dras bort när den finns
   (`compressor_power_w`, annars `avg_w_tot`). Går värmen inte att skilja
   från standby visas ingen årsiffra. Varning om nattminimum stigit minst
   50 W och 20 % mot föregående period (trasig kyl, glömd värmare).

Årskostnaden räknas med husets verkliga köpkostnad per kWh
(`nordpool.full_buy_cost`: spot + moms + nätöverföring + skatt + tidstariff)
under de timmar klivet faktiskt är på, respektive över året för alltid-på.
Saknas pris för merparten av timmarna visas kWh utan pengar. Täckning
(dygns historik) och osäkerhet (± W) står alltid vid siffrorna; årsvärdet är
en uppskattning projicerad från observerad period, inte ett löfte.

Användaren kan namnge eller avfärda varje insikt. Det sparas lokalt i
`overrides`-tabellen (`hidden_loads_user`) och styr ingenting. Ett avfärdat
kliv gäller bara samma tröskel (±1 °C) — ett nytt kliv på annan temperatur
visas igen.

## Säkerhet

- EnergyWizard **visar och föreslår bara**. En frostskyddskabel får aldrig
  pausas automatiskt; kortet varnar uttryckligen för det. Automatisk
  styrning av sådana laster kräver lokal fallback som fungerar även om
  EnergyWizard dör och är inte en del av #1174.
- Inga okända laster stängs av. Lås, larm och garage rörs aldrig.
- Utan historik, eller med för lite historik, visas en ärlig tomvy med
  täckningen hittills — inga påhittade siffror. Kan historiken inte läsas
  visas det rakt ut i stället för gamla eller gissade värden.

## Förhållande till #217

#217 (intelligent energibesparing/standby/occupancy) överlappar. Redan byggt
sedan tidigare: opt-in smartplug-policy med priströskel, standby- och
frånvaroavstängning för uttryckligen inskrivna icke-kritiska kontakter
(`docs/smart-plug-price-policy.md`), read-only status- och sparhistorik i
webben. Den här ändringen lägger till den säkra standby-insikten för hela
huset: alltid-på-nivå, årskostnad och stigande-varning — utan någon ny
automatisk avstängning.

Kvarstår i #217 efter detta: inställnings-UI i webben för smartplug-policyn
(i dag YAML), enhetsprofiler/prioriteter som UI, Area Occupancy
Detection-integration som signal, och koordinering av säkring/fas vid
återställning. #217 hålls därför öppen.

## Verifiering

Syntetisk historik i `tests/test_hidden_loads.py`: kliv vid −1 °C hittas med
rätt storlek och kostnad; jämn last och ren uppvärmningslutning ger inget
falskt kliv; stigande nattminimum varnar; utan pris visas inga gissade
pengar. Verifiering mot verklig historik i ett riktigt hus återstår innan
#1174 stängs.
