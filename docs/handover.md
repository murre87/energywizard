# Handover – EnergyWizard (uppdaterad 2027-01-01)

Läs den här filen först om du tar över. Repot är **publikt**: privata uppgifter
(serveradresser, SSH, IP utanför hemmanätet, andra användares namn, tokens)
skrivs aldrig här. De finns i Emils privata handover och i projektets minne.

> Issues-arbetet stoppades 15:24 och startades igen på Emils order 15:34
> ("lös alla issues i en lämplig prioordning, 1 och en, merga själv").
> Stoppar han igen: starta ingen ny loop utan ny order.

## Pågående 2027-01-01: appens nya design "Stram" (Emils order)
Emil: appen (`ewapp`) och Android byggs av samma sak, han testar själv först, sedan
ska den nya stilen ersätta alla andra ("Allt annat ska bort").
- Steg 1: Stram är ett eget val, Inställningar → Appen → Stil → "Stram (ny)"
  (`ew_style=stram`). Koden ligger i `ewapp/static/stram.js` och `stram.css`, och
  hakas in i `app.js` bakom `STRAM()`. Andra stilar ser ut som förut. Varje merge
  till main når husen direkt, så standardstilen får inte ändras i det här steget.
- Steg 2, först när Emil har testat och sagt ja: Stram blir enda stilen. Mjuk, Platt,
  Klassisk, glasdesign och dygnsfärger tas bort, och testerna som låser det gamla
  utseendet skrivs om medvetet.
- Android (`energywizard-android`, 0.5.0): skalet har bara en stil, så dess PR får
  inte släppas (tagg `v*`) före Emils ja. Provas via debug-APK från PR:ens CI.
- Facit i efterhand: backend från #1401 ingår, #1401 själv är orörd.
- Halvt: lampscheman ändras fortfarande bara i webbdashboarden.

## Pågående 2026-12-19 kväll (#1115 Zaptec Go + #629 HTTPError, Emils order 19:19)
Emil: "en PR, merga när CI grön, deploya nuc+Anton. Rör ej Pavan #1085."
- Gjort: drivers #31 mergad, v0.3.18 taggad (Zaptec connected_* → awaiting_start/
  charging/completed). Core-PR #1116 (gren claude/project-thread-lao91m): Zaptec
  "Charger mode" i upptäckten, bump v0.3.18, tom 400 under HA-omstart = ⚠️,
  climate/water_heater min_temp/max_temp-skydd, denna handover.
- 19:55: #1116 mergad, bild 1.2.367 publicerad, #1115 stängd (Fixes).
- Deploy klar: NUC 1.859 (19:53, 0 ❌). Anton (odlan) rapporterade 8d6e125 (innehåller
  #1116) 2026-12-19 21:54 via watchtower. Inga nya homeassistant._fail HTTPError från
  något hus efter 19:53 (kontroll 2026-12-20 02:30).
- Kvar: #629 öppen till ~2026-12-26; stäng om inga nya ❌ setts. #1115 väntar
  Zaptec-testarens hårdvarubekräftelse (issuen stängd av Fixes, återöppna vid fel).
- Ej rört: #1085 Pavan (väntar verifiering).

## Arbetssätt
- Verifiera live före varje påstående – mergat/deployat ändras ofta.
- Rapportera gjort / halvt / ej gjort separat, på svenska, direkt och praktiskt.
  Förklara förkortningar på enkel svenska. Krymp aldrig scope tyst.
- Frågar Emil "varför" eller säger svara bara/read-only: rotorsak först, ingen
  fix startad eller köad förrän han säger "kör".
- Vid beställningar: checklista med Emils exakta ord/bild, bocka av mot
  slutskärm/beteende på enhet. Gröna tester/ADB är inte bevis för telefon,
  röst eller fjärrstyrning.
- GitHub: lokalt först, verifiera på NUC:en, batcha skrivningar, rapportera
  varje issue separat. Merga direkt när CI är grön inom beställd omgång;
  nya/okända PR:er mergas inte på eget bevåg. Stående arbetskopia per repo.
- Uppdatera den här filen, issues och PR:er vid varje version och beslut.
  Skriv utförliga issues för ordentlig genomarbetning, inte lappning.

## Gjort, mergat och deployat 2026-12-18 morgon
- Antons hus (odlan): Husdata H66 tillbaka på fast adress i hemmanätet
  (192.168.1.227:502, MAC reserverad i routern; gamla .240 är död), EW-konfig
  uppdaterad, pumpstyrning verifierad, genomlysning tom. Growatt inloggad igen
  (507 borta); summasensorerna ger unknown vid unavailable, aldrig 0.
- #1043/#1044 verifiering: "Verifiera igen" borta på Emils och Antons hus,
  kvittot giltigt, bekräftelsekort visar värdena det frågar om, auto-heal
  rensar varningar, inga falska MQTT-/Docker-nätvarningar. Emil: "Funkar".
- #1051 molnplaneraren på hos Emil (den styrde redan; knappen ljög).
- #1052 + drivers #29 (v0.3.16): Homey fas 1, Sigrin/Qvantum-presets,
  Ferroamp-profil, Sungrow dual. Issues #1046–#1050 öppna tills hårdvaruverifiering.
- #1053 "Skicka loggen" på alla felställen, hus-ID mycket litet. Deployat och
  verifierat hos Emil och Anton, spa Eco 10,0 °C skarpt.
- Anton är VIP premium gratis för alltid (0 kr/mån), säkrat i planner-databasen.

## Gjort och mergat 2026-12-18 eftermiddag
Deploy av dessa på Emils NUC och hos Anton är **inte verifierad**.

| PR | Vad | Issue |
|---|---|---|
| #1055 | Gamla #1036 mot main (stängd), Ferroamp idrifttagningskort, Homey-upptäckt + YAML-förslag | #1046, #1049 |
| #1056 | ML-börvärde vid kurvförskjutning | #1054 stängd |
| #1058 | Priser från HA:s inbyggda Nord Pool och Tibber | #1041 stängd |
| #1060 | Robusthet: kontaktlarm (mätare 30 min, laddbox 2 h, bil 6 h, sol 26 h), vakthund startar om hängd motor efter 30 min (exit 70, run.sh loopar), Pausa släpps vid urkoppling, strategibyte återställer läge 4, SIGTERM släpper sol-gräns | |
| #1061 | Säkringskortet: undre gräns ur uppmätt fasström | #1013 del |
| #1070 | MQTT-broker föreslås från HA (Supervisor/integration), sparas först vid tryck; denna handover | #1013 del |
| #1064 | README variant A "Kort & tydlig" (312 → 72 rader), detaljer till docs/ och docs/en/ | |
| #1069 | README.md engelska som standard, svenska i README.sv.md, trasig bildlänk fixad | |
| #1062, #1057, #1067 | Sajt: engelska skärmdumpar, ombyggd sajt, hero-bild | |
| #1063, #1066, #1068 | Husanimering: Emils beslut **E och F valbara på dator, G på mobil**; A–D borttagna; bred Översikt. Förslagen: https://claude.ai/artifact/ChP34KqnL8pY6qdK4S6J2W | |

#1059 (maxbredd husbild) stängd utan merge, ersatt av #1063/#1066/#1068.

## Issues-omgång 2026-12-18 kväll (Emil: "lös alla issues ... 1 och en och merga sj")
Prioordning: fel → plug and play → drivrutiner → designval (beslutskort) → sådant som kräver Emil/andra.
- Stängda som redan fixade (#990/#999/#1009/#1011): #971, #978, #119, #983, #981, #980, #1010, #984.
- #629: PR #1073 skickar inte värden HA ändå avvisar (number utanför min/max, okänt
  select-alternativ). 2026-12-19: telemetriloggen läst (11 rapporter, 3 hus, 14 dygn).
  Tom "400: Bad Request" kom varje gång när HA startade om (tjänsten inte registrerad):
  nu ⚠️ om /api/config inte är RUNNING eller HA föll senaste 10 min. Climate/water_heater
  utanför min_temp/max_temp skickas inte (Balboa 10,0 mot 26,5–40, aldrig klampat).
  Stängs när inga nya ❌ syns på 1.859+ under en vecka.
- #1115 Zaptec Go (custom-components/zaptec v0.8.8): driftläget "Charger mode" hittas,
  connected_* översätts (drivers v0.3.18). Overifierat mot hårdvara, skuggläge först.
- #1013 stängd: #1061, #1070, #1071 (elområde, ingen tyst SE3), #1074 (Docker hittar HA).
- #1012 stängd: #1075 Husdata sparas med ett tryck, aldrig över annan pumpdrivrutin.
- #1014 stängd: #1076 "Prova mot gårdagen" i guidens mätarsteg.
- #1016 stängd: #1077 förkontroll token/klocka/version + djup-länkar + compose.
- #1021 öppen: #1083 följer namnbyten via HA:s entitetsregister (alias, notis).
  Kvar: IP via MAC, token-kort i UI, export/import.
- #1018 öppen: 24 profiler finns; anonym delning väntar på #986.
- #1022 öppen: PR #1084 (mergad) märker standardvärden som uppskattning. Kvar:
  nätbolag, avtalsimport, OCR.
- #1025 öppen: laddfasen mäts ur huvudmätarens fasströmmar och visas som förslag i
  bilkortet (`smartbox/phase_learn.py`). Kvar: kapacitet ur laddsessioner, tider ur
  kalender, värmetröghet, typskylt-foto.
- Senare samma kväll (alla mergade, CI grön):
  - Stängda som redan byggda: #955, #956, #957, #958 (Nordisk blå + husbild E/F/G),
    #901, #881. #1065 stängd (vy A borttagen).
  - #1023 del (#1088): "Installera" på sajten skriver docker-compose.yml ur tre frågor,
    HA OS hänvisas till tillägget, autouppdatering av som standard. Kvar: Unraid/
    TrueNAS/Portainer/Proxmox, uppdatering+rollback i UI, kanalval, kompatibilitetskoll.
  - #1020 del (#1089): Översikt visar köpt el ur HA:s energipanel (timstatistik 30 dygn)
    tills egen logg har 14 dygn, märkt importerad, inga kronor. Ej provat mot riktig HA.
  - #1085 (#1090): fast köp+sälj = priskälla "fixed" utan HA-sensor; död prissensor
    loggas högst 1 gång/timme och visar "Byt till fast pris"; "Menar du 0,33?".
    Öppen tills Pavans hus verifierat.
  - #869 stängd (#1091): motorn loggar vilken husfil den läser; `.env.example` har
    HOUSE_CONFIG_HOST_PATH.
  - #1021 del (#1095, ersatte #1092): diskvakt på Översikt (85 %/3 GB, 95 %/1 GB),
    dygn kvar ur databastillväxt, raderar inget.
  - Drivers #1046–#1050, #715, #395: koden finns, statuskommentar skriven, öppna tills
    hårdvara bevisat.
  - #986: beslutskort till Emil (bygga anonym felrapportering, 90 eller 30 dagar, eller vänta).

## Halvt – påstå aldrig mer än detta
- #1046–#1050: ingen ny drivrutin är hårdvaruverifierad; all ny styrning är
  shadow-first. Ferroamp-kort och Homey-upptäckt finns nu (#1055), Homey-guide
  saknas, Sungrow slave-skrivning i äkta master/slave obevisad.
- #1013: säkringsgräns och MQTT klart, elområde i #1071. Kvar: HA-token via
  Supervisor/mDNS i Docker, områdesnamn i guiden, klart-när ej provat på riktigt hus.
- #981 kod mergad (drivers v0.3.12), live-koll återstår. #984 byggt i #999,
  Emils visuella koll återstår.
- Vakthundens omstartsloop (#1060) ej provad på riktig HAOS.
- Grå-linje-buggen i `.flowline`: klassen finns inte längre på main efter
  #1066; Emil bekräftar visuellt.
- Visuell mobilkoll för Emil: loggknapp, litet hus-ID, bock/radio, toppbar,
  kundportalen (planner PR #18), husanimering E/F/G. README-skärmdumpen är
  gamla temat; nya Nordisk blå-bilder saknas på sajt/README.
- Molnplanerare-diff: api_version-handskakning, molnversion i WD,
  kostnadsinställningar på tråden och set_phases-diff (1 != None, Easee 1-fas) återstår.
- Externa källor: fruset värde kan passera som färskt, Growatt-summan kan tyst
  tappa en växelriktare, Pulse-frysning upptäcks först efter 600 s, Husdata
  transport_error i drivers-repot ej byggt.
- Lampor D: funktion komplett inkl. HA-gruppimport, inte kompakt lista.
  Kundtabell + sidopanel finns i privata plannern; plan per kund finns inte
  i öppna repot (telemetrin är anonym med flit).
- Veckobrev: trigger torsdag 11 med larm om fil saknas, innehållet skrivs för
  hand, w51-filen saknas. Android-versionsavisering klar server-side, appens banner kvar.
- Genomlysning som CI-test (PR #985): alla 85 endpoints + skärmbildstester
  återstår. Drivers-taggar v0.3.10–v0.3.12 obekräftade (v0.3.16 taggad).
- Möjlig konflikt: timed_override avslutar `spa_force_eco` efter 24 h medan
  Antons manuella eco ska ligga kvar; gpm tvingar eco ändå vid ≤ 10 °C. Bevaka.

## Ej gjort / väntar
- Plug and play #1012, #1014–#1025 – bara efter ny order.
- #986 anonym felrapportering: väntar Emils designgodkännande. Samtycke på med
  opt-out; aldrig personuppgifter, temperaturer, priser, förbrukning eller entitetsnamn.
- Variantval: Inställningar, Nyheter + Om, ewapp/Android-omdesign (HTML-förslag
  finns). Designförslag visas som fyra realistiska 16:9-varianter av samma
  skärm, staplade, rekommendation markerad – inte bakom flikar.
- Anton: Kia saknar SOC/completed-bevis (seeda aldrig manuellt), legionella
  60 °C ej uppmätt, Duplicati-fel, ddclient-varning, mobilappen 8502 på http,
  en orapporterad logg.
- Andra beta-hus väntar hårdvaruverifiering (Zaptec/Huawei, Fox via Modbus/OCPP
  utan "lägg till bil manuellt", Sungrow-hus skarpt med obevisat batterikommando,
  NIBE S1256, Sigrin-testare, F730, HAOS-tillägg). Ingen SSH till användares servrar.
- Säkerhet: en HA-token klistrades i chatten 2026-12-16, revokering obekräftad.
  Använd/upprepa den aldrig, påminn Emil. Inga lösenord/tokens i chatten.
- energywizard-android #18: röd build, hör till Android-tråden.

## Antons hus (odlan) – fakta som styr beslut
- Elområde SE3. Huvudmätare Tibber Pulse. Ingen separat värmepumpsmätare.
- Thermia Atria Optimum 8 kW (2008) via Husdata H66. Ackumulatortankens volym
  är OKÄND – gissa aldrig.
- Sol: två Growatt via HA-moln (6 + 10 kW), ingen exportbegränsning möjlig.
  **Inget husbatteri hos Anton eller Emil** – batterierna är bilarna.
- Kia Optima SW PHEV 2019: 1-fas, max 16 A / 3,3 kW, 11,26 kWh, Easee Lite via
  Tibber (Tibbers smarta laddning av). Regler: sol+nät, aldrig över 3,0 kr/kWh,
  mål 100 %, max 24 h väntan, start vid 1,4 kW överskott, morgongolv 100 %.
- Spa Balboa: håll 10 °C eco. Mål **aldrig över 10 °C** utan Antons beslut;
  manuell eco PÅ är avsiktlig. Balboa tar bara 26,5–40 °C som mål – under det
  alltid eco-preset, annars värmer badet mot gammalt börvärde (incidenten 2026-12-17).
- Innegivare Matkällare + Tvättstuga – byt inte.
- Skarp styrning på, molnplanerare aktiv, verifiering giltig.

## Regler som aldrig får brytas
- Plug and play: systemet hittar själv fel/nya entiteter och erbjuder ett tryck,
  en enda väg (sök föreslår, manuellt val i samma kort), rekommendation med varför,
  aldrig dubbel styrning, aldrig tyst sparande. Varna aldrig för valt/fungerande.
- AGPL-basen förblir gratis/lokal och ostympad. Premium = privat molnplanerare,
  gratis under beta, därefter låg månadsavgift – sägs ärligt. Led aldrig med "MPC".
  Elstöd är uppskattat stöd, aldrig "stödtjänster". Leverantörs-AI av.
- Siffror: bara verkliga. Netto snittpris = (köpt kr inkl. avgifter − sålt kr) /
  köpta kWh. Total nytta aldrig omärkt "besparing"; månadstakt märks från ~30 dygn.
- Design: WD är platt Nordisk blå (ingen glas/gradient). ewapp och Android-appen
  kör Soft Nordisk i ljust och mörkt tema med kombo-regeln: 3D/kupigt bara på det
  man kan trycka på (en 3D-ratt måste gå att dra i, annars platt ring), mjukt
  upphöjda kort för det man bara läser, aktivt läge = färg + nedsänkt. Förklaringsbalk A
  längst ner, inga ?-knappar. WD/ewapp mobil aldrig sidledsscroll. Rör inte innehållet
  i "Just nu", beslutsrubriken eller snittpriskortet. Skarp-styrning-knappen uppe till
  höger, Moln på/av bredvid, hus-ID mycket litet.
- Vendored drivers (t.ex. `smartbox/drivers/thermia_pump.py`): fixa i
  energywizard-drivers, tagga, synka med `scripts/sync_drivers.py --bump`.
  Planner har ingen publicerad image: bygg om `energywizard-planner:local` från
  main. NUC:ens planner-kopia har någon annans lokala ändring i planner/gpm.py – rör inte.
- NUC: kolla last och fritt RAM före tunga jobb, stoppa (inte pausa) tunga
  containrar, strategidb stoppas under APK-byggen och verifieras efter.
  `watchtower` och `profitalgos-worker` står stoppade – starta dem aldrig.

## Praktiskt för nästa AI
- Lokala tester: `service postgresql start` (lösen "test"),
  `POSTGRES_HOST=localhost python3 -m pytest -q -p no:cacheprovider` (~6 min).
- Nya svenska UI-texter behöver en- och cs-poster i `smartbox/i18n/*.json`.
- Ändringslogg: fragment i `changelog.d/`, rör aldrig CHANGELOG.md.
- `sensor_log.avg_w_l1..3` är fasströmmar i ampere trots namnet.
