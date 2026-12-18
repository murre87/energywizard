# Handover – EnergyWizard (uppdaterad 2026-12-18 15:30)

Läs den här filen först om du tar över. Repot är **publikt**: privata uppgifter
(serveradresser, SSH, IP utanför hemmanätet, andra användares namn, tokens)
skrivs aldrig här. De finns i Emils privata handover och i projektets minne.

> **Stopp:** issues-arbetet stoppades på Emils order 2026-12-18 15:24.
> Starta **ingen** issues-loop utan ny order från Emil.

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

## Öppet just nu
- PR #1071 (#1013): elområdet föreslås ur HA:s prissensor eller hemmets
  position i stället för tyst SE3, bekräftas under Elpris. Byggd före stoppet.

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
- Design Nordisk blå, platt, ingen glas/gradient. Förklaringsbalk A längst ner,
  inga ?-knappar. WD mobil aldrig sidledsscroll. Rör inte innehållet i "Just nu",
  beslutsrubriken eller snittpriskortet. Skarp-styrning-knappen uppe till höger,
  Moln på/av bredvid, hus-ID mycket litet.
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
