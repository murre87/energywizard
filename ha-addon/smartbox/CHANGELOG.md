# Ändringar

❤️ EnergyWizard är gratis och öppet. Om det sparar pengar hemma hos dig kan du hålla det så med en sponsring (runt 10 USD i månaden räcker långt): https://github.com/sponsors/murre87

## 1.2.499 (2027-01-02)
- **Tydligare laddplan på Bil.** Den valda timmen visar om bilen laddar eller inte, i stället för vad värmen gör, och siffrorna vid stapeldiagrammet trängs inte längre.
- **Utetemperaturen på statusraden.** Den står till höger på raden "Huset svarar" på alla sidor och är samma siffra som i väderraden.
- **Nattens autouppdatering hittar sina containrar igen (Docker).** När en ny version hade hämtats stannade uppdateringen med "Hittade inga EnergyWizard-containrar att uppdatera" och huset låg kvar på den gamla. HA-tillägget var inte berört.

## 1.2.498 (2027-01-02)
- **Bevisföring: facit i efterhand och varför.** Sparat-kortet i appen och webdashboarden visar hur nära bästa möjliga tajmning styrningen låg senaste 30 dygn (samma köpta el och timpriser, billigaste timmarna i efterhand), och "Varför gjorde huset så här?" visar beslut per enhet och senaste beslutsväxlingarna. Ingen siffra visas utan tillräckligt mätunderlag.

## 1.2.497 (2027-01-02)
- **Döda givare upptäcks, väcks och varnas exakt.** En vald solmätare, värmepumpsgivare, innegivare eller laddbox som slutat svara eller frusit visas nu på Översikt och i appen med exakt entitet, hur länge den varit tyst, vad EnergyWizard inte kan göra tills den svarar och vad du kan kontrollera. EnergyWizard ber Home Assistant läsa av givaren igen automatiskt (bara läsning, även i skuggläge) och varningen försvinner av sig själv när givaren svarar igen. Sol på 0 W en vinternatt räknas inte längre som frusen givare.
- **Ärligare flottstatistik.** Tomma engångsinstallationer som aldrig återkommer räknas inte längre som hus på gammal version, och provkörningar registrerar sig inte hos planeraren.
- Tomma starter (ingen utrustning, guiden ej klar) räknas inte längre som användare/aktiva hus och får ingen nyinstallationsdigest. Molnplaneringen registrerar huset som väntande vid start men gör inget första anrop förrän huset slås skarpt eller planerar på riktigt, så provperioden bränns inte av en tom start.

## 1.2.496 (2027-01-01)
- **Ny stil i appen: Stram.** Ett nytt kantigt utseende med fast meny längst ner, inställningar som en lista och raka staplar med belopp i kronor. Välj det under Inställningar, Appen, Stil. Dagens utseende är oförändrat.
- **Facit i efterhand och "Varför gjorde huset så här?" i appen.** I stilen Stram visar Historik hur nära bästa möjliga tajmning huset kom och vilka beslut som togs.
- **Lampgrupper i appen.** I stilen Stram väljer du under Inställningar, Lampor vilka grupper som ska gå att tända och släcka från Hem.

## 1.2.495 (2027-01-01)
- **Autouppdatering påslaget som standard för alla.** Nya versioner installeras på natten, provas och rullas själv tillbaka om en version krånglar; en version som fallit provas aldrig automatiskt igen och skuggläget flippas aldrig till skarpt. Opt-out-brytaren i appen/webben finns kvar för den som hellre uppdaterar själv. Docker får uppdateringsvakten som standardtjänst i compose-filerna i stället för Watchtower, och HA-tillägget installerar via Home Assistant med backup först.

## 1.2.494 (2026-12-31)
- **Snabbare webb och automatisk versionskontroll.** Webbens filer skickas nu komprimerade och versionsmärkta filer cachas i webbläsaren, så Översikt laddar märkbart snabbare. Versionskontrollen på System är konfigurerad automatiskt från start — ingen manuell image/digest behöver anges — och autouppdateringsraden klipps inte längre på smala skärmar.

## 1.2.493 (2026-12-31)
- **Inställningsknapparna får plats och versionsraden syns alltid.** Flikraden i Inställningar blåste upp panelens bredd så knapparna såg högerställda och tomma ut och språkvalet klipptes av bottenmenyn; nu är texten centrerad, alla knappar syns och språkvalet radbryts tre per rad. Versionsraden "Du kör vX · senaste vY" syns alltid i appen och på webdashboardens Översikt, och ett tryck uppdaterar med provkörning och automatisk återgång vid fel.

## 1.2.492 (2026-12-31)
- **Koppla din egen AI når fram via webben.** MCP/OAuth proxas nu genom webdashboarden så adressen i AI-kortet fungerar utifrån, med kopiera-knapp och tre steg i AI-kortet under Inställningar. Kopplingen är av som standard och slås på per hus med EW_AI_ASSISTANT=1.
- **Versionerat kontrakt mellan molnplaneraren och huset.** Planeraren föreslår, huset validerar och bestämmer, och säkerhetsspärrarna är alltid lokala. En plan med fel kontraktversion eller som blivit för gammal avvisas ärligt (orsaken syns i appen) och den lokala grunden styr i stället — en gammal plan förlängs aldrig tyst när molnet är tyst.

## 1.2.491 (2026-12-31)
- **Agentvänlig dokumentation och riktig demo.** Sajten har nu llms.txt, en maskinläsbar referens (MCP-verktyg, API-karta, drivrutinskatalog, felkoder) genererad ur källkoden, och en demo där den riktiga batteriplaneraren körs i webbläsaren på fejkdata — inget hus kopplat, på alla 15 språk.

## 1.2.490 (2026-12-31)
- Drivrutinskatalog med ärlig status: sök märke/modell på sajten, i appen och på webben före installation och se vad som styrs, vad som bara läses och hur det är bevisat (riktig hårdvara, FTW-verifiering, simulator eller skuggläge först). Katalogen genereras ur drivrutinsregistren så den inte ruttnar, på alla 15 språk.

## 1.2.489 (2026-12-31)
- **Autouppdatering på som standard (opt-out).** Nya versioner installeras automatiskt på natten (02–05) och provas: i Docker hämtar uppdateringsvakten själv bilderna och rullar tillbaka vid fel, som HA-tillägg installeras via Home Assistant med backup först (ingen automatisk återgång där). Brytare i appen, webben och Android-appen för den som hellre uppdaterar själv. Ännu grindad av flagga och bara aktiv i testhuset tills den godkänts för alla hus.

## 1.2.488 (2026-12-31)
- **Drivrutinerna provas mot simulerade enheter i CI.** Ferroamp (Modbus och MQTT), Thermia/Husdata, NIBE och OCPP-laddboxar körs nu mot simulerade enheter över riktiga protokoll i varje CI-körning, och FTW-drivrutinerna plus en simulerad OCPP-box mot Sourcefuls enhetssimulator (MIT) även på pull requests. Teckenfel (laddning/urladdning, produktion, fasströmmar), registerfel och tysta enheter fångas utan hårdvara; avvikelser rapporteras öppet i stället för att passera tyst. Simulatorn hittade direkt ett riktigt fel: OCPP-gränsen saknade startSchedule, så en box kunde svara Accepted men aldrig tillämpa gränsen - nu skickas den med.

## 1.2.487 (2026-12-31)
- Uppdateringsknappen kan provköra nya versionen och själv rulla tillbaka vid krasch, fel eller provtidens slut (bakom flagga, avstängt som standard; Docker via uppdateringsvakten, HA-tillägget med backup först).

## 1.2.486 (2026-12-31)
- **AI-assistent med scope.** Koppla din egen AI (ChatGPT, Claude eller Cursor) till huset via MCP-adressen under Inställningar → AI-assistent (appen och webben). Standard är bara läsning (live, plan, historik, hälsa); diagnostik och styrning ger du separat tillstånd till med utgångstid och gränser, bestående ändringar bekräftar du alltid själv i appen, och åtkomsten kan återkallas när som helst.

## 1.2.485 (2026-12-31)
- **Ingen spatext för hus utan spabad.** Borta-texten, inställningar, notisval och spabadskortet i appen och webdashboarden nämner bara spabadet när huset har ett, och beslutsloggen säger inte längre "Spabad i dvala" för hus utan bad. Idé från larsfrisk, tack!

## 1.2.484 (2026-12-31)
- **Installationsdigesten säger rätt sak om fastnade hus.** Utrustning och mätare som syns i telemetrin räknas som sparade även när steget saknas från en gammal klient, tysta hus beskrivs som tysta först, och varje rad visar exakt vad som saknas.

## 1.2.483 (2026-12-30)
- **Tvångsvärme med tillfällig temperatur och sluttid.** När du slår på spabadets tvångsvärme i appen eller webdashboarden väljer du nu vilken temperatur badet ska värmas till och när tvångsvärmen ska sluta. Den tillfälliga temperaturen och sluttiden visas tydligt, du kan avbryta när som helst, och när tiden gått ut följer badet sitt schema igen. Temperaturen kan aldrig sättas över badets max.

## 1.2.482 (2026-12-30)
- **Discord-länk i appen och webdashboarden.** Under Inställningar (och Om EnergyWizard i webdashboarden) finns nu en länk till EnergyWizards Discord, där du kan fråga andra användare, få hjälp och följa utvecklingen.

## 1.2.481 (2026-12-30)
- **Skarp-grindens paus syns i Android-appen.** ewapps `/api/shadow` bär nu samma `sharp_gate`-fält som webdashboarden (död elmätare pausar all laststyrning, död innegivare bara värmen, orsaken visas ärligt och pausen släpper av sig själv när givaren lever), så den native Android-appen visar pausen med orsak överst på skärmen. Nästa-steg-kortet i ewapp visar nu också serverns verkliga orsakstext i stället för reservtexten.
- **Varmvattnet spärras av pumpen själv i bortaläge (Nibe S1155/S1255).** Sänkta temperaturer räckte inte alltid - tanken kunde ändå laddas. Nu slår EnergyWizard på pumpens egen spärr (Block hot water) i bortaläge, återläser den varje timme och häver den inför hemkomst, med legionella-värmning till 60 °C om tanken svalnat. Pumpar utan spärr vilar varmvattnet med sänkta temperaturer, och det står ärligt så i appen. Idé från larsfrisk, tack!

## 1.2.480 (2026-12-30)
- **Köp och kundportal direkt i appen.** Köpknapparna 49/399 skapar nu en Stripe-session kopplad till huset via planeraren, och betalande hus får en "Hantera Premium"-knapp som öppnar kundportalen direkt utan e-postkod. Betalande ser aldrig köpknappar, så ingen köper dubbel prenumeration; misslyckas sessionen öppnas betalningslänken i stället.

## 1.2.479 (2026-12-30)
- **Laddmål syns i telemetrin och planner-väntande hus får ett konkret nästa steg.** Bilens och husbatteriets SOC-mål skickas som målprocent och klar-tid som tid-typ (aldrig klockslag eller namn), så det går att se om hus målladdar till 100 %. Hus som väntat på molnplaneringen i över ett dygn får ett nästa-steg-kort i webdashboarden och appen med en Anslut-knapp (anonymt, skuggläget ändras inte) och kan avstå för alltid.
- **Pristillägg och huvudsäkring bekräftas i ett kort.** Obekräftade pristillägg visas nu på Översikt med det faktiska värdet och bekräftas med ett tryck, i samma kort som huvudsäkringen. Tills säkringen är vald räknar planen med högst 16 A, så ett obekräftat standardvärde på 25 A aldrig ger en farlig plan. Standardvärden kopieras inte längre in som om de vore valda.

## 1.2.478 (2026-12-30)
- **Molnplaneringen ansluts automatiskt, utan tryck.** Första anropet till planeraren görs direkt efter registrering och vid start när nyckel redan finns, i stället för att vänta på motorloopen — hus som aldrig evaluerade stod förut registrerade men aldrig anslutna. Skugg-/skarpläget ändras inte, och avstängning respekteras som förut.

## 1.2.477 (2026-12-30)
- **Skarp-grind mot trasig grunddata (veckokoll 2026-12-30).** Skarp styrning utan elmätare eller med död/frusen innegivare pausas nu till skugga för den berörda styrningen tills givaren lever igen, med orsaken i klartext på Översikt och som nästa steg — husets egen grundstyrning och säkerhetsregler fortsätter alltid, och en levande givare bland flera pausar ingenting.
- **Givar-sanity vid val.** Rökdetektor (Verisure) som innegivare, telefon/dator/SmartShunt som bil, Tibber Price Sensor som elmätare och Forecast.Solar som solmätare föreslås aldrig som rekommenderat, och befintliga felval flaggas i verifieringen med byt-knapp. Innegivare i garage/förråd/uterum får en konkret åtgärd i stället för tystnad.

## 1.2.476 (2026-12-30)
- **Bilen väcks, vågor och utetemperatur (idéer från larsfrisk-forken).** Efter värmeknappen visar Bil-sidan "Bilen väcks…" tills värmen bevisat är på (och "Stänger av…" vid stopp), knappen visar att den väntar, bilkortet får orange värmevågor eller blå kylvågor när klimatet går, och husbilden på Hem visar utetemperaturen.

## 1.2.475 (2026-12-30)
- **Uppdateringsbanner även för allt-i-ett-Docker.** Hus som kör den färdiga bilden med commit som version får nu samma uppdateringsbanner som andra när de bevisat ligger efter, och tom skanning på gammal version säger uppdatera först — en fix kan redan finnas.

## 1.2.474 (2026-12-29)
- **Plan-knapparna fastnar inte längre i gammal kod.** Startade appen med en cachad äldre version kunde Planen/Laddschema visa gamla beteendet fast fixen var deployad. Nu jämförs serverns version med den kod som faktiskt körs och appen laddar om sig själv direkt vid start, och Plan-knapparna har större tryckyta.

## 1.2.473 (2026-12-29)
- **Premium-påminnelse överst i betalfönstret.** När gratisperioden har högst 3 dagar kvar (eller har tagit slut) ligger en banner överst på Hem i appen och på Översikt i webbdashboarden, med e-postfält om e-post saknas och betalknappar direkt — hus utan e-post nås aldrig av mejlpåminnelsen och premiumkortet gick att gömma i kortvalet. Bannern går att stänga för dagen och visas aldrig för admin/VIP eller den som stängt av molnplaneringen.

## 1.2.472 (2026-12-29)
- **Bilklimatet visas ärligt.** Kyler bilen kupén står det nu "Kylningen är på" i blått i stället för "Värmen är på"; vet bilen inte riktningen står det neutralt "Klimatet är på". Gäller bilkortet, kompaktkortet och webbdashboarden.

## 1.2.471 (2026-12-29)
- **Betalande Premium-kunder slipper gratisperiods-påminnelser.** När planeraren svarar att ingen gratisperiod pågår rensas det gamla provdatumet i installationen, så premiumkortet och den dagliga påminnelsen tystnar direkt efter betalning.

## 1.2.470 (2026-12-29)
- **Bilvalet högst upp och Plan-flikar som syns.** På Bil-sidan ligger Tesla/Nissan-knapparna nu i sidhuvudet bredvid rubriken och följer aldrig med scrollen bort. På Plan-sidan ligger Planen/Laddschema-knapparna fast överst och innehållet under skiljer sig direkt.

## 1.2.469 (2026-12-29)
- **Appen, fler videofel.** Ny flik öppnas längst upp i stället för mitt i scrollen, innehåll klipps inte mot sidhuvudet, Ladda nu utan kabel ser avstängd ut, vald bil syns tydligt, meddelanden är mindre och lägger sig inte över dialoger, bilvärme markeras varmt i stället för rött som ett fel, och en hemkomsttid som redan passerat visas inte som aktuell.

## 1.2.468 (2026-12-29)
- Plan-flikarna Planen och Laddschema visar nu olika innehåll: Laddschema visar bara laddschemat i stället för samma plankort med schemat längst ner.

## 1.2.467 (2026-12-29)
- **Skanningen dör inte längre på en enda entitet.** En entitet som Home Assistant vägrar i mallen hoppas över och sökningen fortsätter med resten, i stället för att hitta noll utrustning.
- **Nästa steg-kortet går inte att gömma.** Kortet med exakt nästa steg (till exempel verifieringen före skarp styrning) visas alltid tills steget är gjort, som varningarna.

## 1.2.466 (2026-12-29)
- **Bilvalet ligger fast överst på Bil-sidan.** Knapparna för bilarna (t.ex. Nissan/Tesla) följer med när du scrollar, i stället för att försvinna uppåt.

## 1.2.465 (2026-12-29)
- **Appen klipper inte längre kort.** Hem, Bil, Hus och Plan scrollar alltid i stället för att krympa korten (flödesbild, planklocka och tiles klipptes), flödesbilden har ingen min-höjd som sträcker den, gästbilens kWh-knappar bryts inte, meddelanden lägger sig inte över dialoger och kortare kort sträcks inte tomma bredvid högre.

## 1.2.464 (2026-12-29)
- **Bilens värme.** Värmeknappen säger inte längre felaktigt att bilen inte svarade när bilens entitet bara släpar i tillverkarens moln (kommandot är skickat och uppföljningen verifierar), och avstängning av värmen följs nu upp och skickas om tills bilen faktiskt stängt av.

## 1.2.463 (2026-12-29)
- **Appens utseende.** Planklockan på Plan krymps/klipps inte längre och Spela upp-knappen är en pill igen i stället för en cirkel över förklaringstexten; Skyline/Klocka ligger på egen rad. Bil visar inte tomma Mål/Plan-rutor när ingen laddplan finns, Spabadets knappar (Auto/Värm nu/Eco) ryms i rutan, och Hem-flödet klipps inte upptill.

## 1.2.462 (2026-12-28)
- **Planen i appen.** Planklockan krymps inte längre ihop på Plan-sidan (sidan scrollar i stället, även i Klassisk stil), Skyline/Klocka-knapparna ligger inte längre över klockans Spela upp-knapp, och "imorgon" upprepas inte på varje rad i planlistan.

## 1.2.461 (2026-12-28)
- **GitHub-releaser.** När en versionstagg (v*) pushas skapas nu en GitHub-release med ändringsloggens avsnitt för samma version, så släppen syns och går att följa även utanför Home Assistant-tillägget.

## 1.2.460 (2026-12-28)
- **Molnplaneringen tystnar inte längre när e-post läggs till.** Registreringen roterar nyckeln på servern; nu sparas den nya nyckeln också där planeringsbryggan läser den, och hus som redan fastnat med gammal nyckel självläker vid uppdatering.
- **Webdashboard (WD) i Soft Nordisk + flyttbar Översikt & Kommande körningar**: WD delar nu samma Soft Nordisk-utseende i ljust och mörkt tema som mobilappen och Android-appen (med val att växla till *Platt* och automatisk temasynk mot `/mobile`), fixar mörkerlägets varningspiller, visar mini-tidslinjen *Kommande körningar* (12 h framåt) på Översikten i alla skärmbredder, låter användaren anpassa/flytta/dölja Översiktens block via `✎ Anpassa` (sparat i `api/ui-prefs`) och uppdaterar fliken *App* samt `#android` på sajten med alla tre skalbara hemskärmswidgetarna på alla 15 språk.

## 1.2.459 (2026-12-28)
- **Flyttbara kort på skärmen, Kommande körningar och modulärt widget-underlag.** Håll in på ett kort (eller tryck *Anpassa*) i appen för att dra korten i önskad ordning och slå på/av valfria kort som *Kommande körningar* (mini-tidslinje över planerade körningar) och *Prisgraf*. `/api/widget/summary` levererar nu även timstaplar, billigaste fönster och kommande körningar till hemskärmswidgetarna, samt direktlänk till senaste Android-APK vid uppdatering.

## 1.2.458 (2026-12-28)
- **Stilarna Platt och Klassisk fungerar igen.** Efter det nya utseendet saknade Platt och Klassisk layout för bland annat priskortet och energiflödet (jätteikon och pris som knapp). Nu har alla tre stilarna samma layout med egna ytor, och spotpriset i Soft Nordisk är läsbart i både ljust och mörkt tema.

## 1.2.457 (2026-12-28)
- **Nytt utseende i appen (Soft Nordisk) och direktuppdatering på Android.** Appen och Android-appen har fått ljust och mörkt Soft Nordisk-tema där knappar och reglage som går att trycka på har kupigt djup medan korten som läses är mjukt upphöjda (Platt och Klassisk finns kvar under Inställningar → Appen → Stil). Alla som öppnar appen får en kort nyhetsruta, och Android-användare med äldre app får en uppdateringsrad i appen när en nyare appversion finns att hämta.

## 1.2.456 (2026-12-28)
- **Hela appen exakt som mocken.** Svart 3D i mörkt läge (lila sken, kolgrå upphöjda kort, ratt med tick-märken på Hus, togglar, sliders, chip-rader och pill-meny) och Vit mjuk i ljust läge (off-white neumorfism, orange accent) - samma skärmar och innehåll, bara färg och skugga byts. Hem har priskort, energiflöde med solida nodkort (inga linjer över text), Mer just nu, Sparat med slider, nästa steg, varningar och premiumkort i mockens ordning.
- **Ändra kort.** Tryck på Ändra kort längst ner på en skärm (eller Inställningar → Appen) för att välja vilka kort som visas, i vilken ordning och på vilken skärm. Valet sparas per användare på enheten, varningar kan flyttas men aldrig döljas, och Återställ korten ger tillbaka standardordningen.

## 1.2.455 (2026-12-28)
- **HGW-notisen falsklarmar inte längre vid 59 °C.** Den beräknade HGW-detektorn kräver nu att tanktoppen ligger minst 2 °C under varmvattenmålet innan en stabil hög topp räknas som HGW; en tank som bara står stilla 1 °C under målet ger ingen notis.

## 1.2.454 (2026-12-28)
- **Såld solel skiljs från el som batteriet säljer.** Återbetalningen, besparingarna och månadsrapporten räknade all export som solel, även el från batteriet som säljs på natten. Nu räknas högst det solcellerna ger just då som såld solel. Resten visas som Sålt från batteriet och ingår inte i solcellernas nytta. Tidigare månader rättas en gång om mätvärdena finns kvar. Felrapport och idé från Lars Frisk (larsfrisk/energywizard, AGPL-3.0).
- **Lugnare logg.** "1-minutslogg sparad" skrivs inte längre varje minut, bara efter en start och när sparandet fungerar igen efter ett fel. Mätvärdena sparas varje minut som förut, och misslyckade sparningar syns i loggen. Från Lars Frisk (larsfrisk/energywizard, AGPL-3.0).
- Ändringar i inställningsfilen läses alltid in, även när de kommer tätt efter varandra.

## 1.2.453 (2026-12-28)
- **Nya gränssnittet syns nu på riktigt i appen.** Flödet på Hem är ombyggt till den godkända A-designen med cirkelnoder och huset i mitten; förut låg gamla rektangelkorten kvar. Inga flödeslinjer går över text.
- **Hela appen i A-designen.** Alla skärmar (Hem, Bil, Hus, Plan, Historik, Nyheter, ark och inställningar) har nu samma svarta 3D-stil som mocken: upphöjda kort och knappar, 3D-ratt på Bil, flytande pill-meny och gradientnamn.

## 1.2.452 (2026-12-28)
- **Ny Hem-skärm "Flöden först" i svart 3D-design.** Just nu-flödet ligger först med upphöjda kort, djupa skuggor, blå/cyan kontrast och lite lila accent; grönt för sparat och aktiv styrning, gult bara för spotpris och varning. Inga flödeslinjer går över text. Allt befintligt innehåll finns kvar: pris, väder, sparat, varningar, premiumkort och bottennav.
- **Alla texter översatta till alla 15 språk.** Cirka 1 800 tidigare engelsk-/svenskidentiska värden är nu översatta i alla kataloger, saknade ewapp-texter är inlagda, veckodagarna är rättade på alla språk och en ny testvakt fäller flerordiga oöversatta värden så det inte återkommer.

## 1.2.451 (2026-12-28)
- **Mobilappen säger inte längre felaktigt att värmepumpen saknar adress.** Pumpens adress (PUMP_IP) når nu även enkel-installationens container, och ett test vaktar att alla ytor — motor, webb och mobilapp — alltid får samma pumpadress, så kortet "värmepumpen saknar adress" bara visas när adressen verkligen saknas.

## 1.2.450 (2026-12-28)
- **Börvärden kontrolleras mot pumpen, inte bara skickas.** myUplink och Homey visar nu rumsbörvärdet pumpen faktiskt har, myUplink läser tillbaka varmvattnets start/stopp, och HeishaMon visar värmekurvans verkliga förskjutning. En varmvatten-skrivning som pumpen säger nej till försöks igen nästa kvart med varning i loggen, medan fält pumpen saknar (till exempel separat starttemperatur) inte längre ger varningar.
- **Börvärden som landar långsamt räknas inte längre som fel.** Efter en skrivning till Home Assistant (number, climate, water_heater) läses värdet tillbaka vid 0, 2, 5 och 10 sekunder i stället för att ge upp efter 2 — långsamma integrationer hinner ikapp utan att kommandot skickas om. Står ett climate-börvärde redan rätt kvitteras det direkt utan att skickas igen.
- **Fasströmmen får rätt tecken vid export.** Mätare som bara rapporterar strömmens belopp (RMS) såg ut att importera även när huset exporterade, vilket kunde få säkringsskyddet att strypa elbilsladdningen i onödan. Nu tecknas fasströmmen med faseffekten (eller nettot när faseffekt saknas), export över säkringen rapporteras separat utan att strypa bilen, och Ferroamp-drivrutinerna (MQTT och Modbus) skickar tecknad fasström — saknas faseffekten utelämnas strömmen i stället för att skickas som 0.
- **Export över säkringen stoppar batteriets urladdning, inte bilen.** Passerar exporten huvudsäkringen håller husbatteriet i stället för att ladda ur ovanpå exporten (solöverskott tas fortfarande upp); elbilsladdningen stryps aldrig för export, eftersom mindre bil-last bara skulle öka den. Ferroamp-drivrutinernas teckenfix bevaras nu också vid uppdatering av FTW-drivrutinerna.
- **Batteriets gränser gäller nu även äldre inställningar och FTW-drivrutiner.** Ett laddtak under 100 % utan separat vardagstak stoppar nu laddningen vid taket även vid solöverskott, Deye och Ferroamp via FTW får användarens reserv- och laddgränser om inga egna värden satts i ftw.config, och jämförelsen mot självförbrukning räknas inom samma gränser som styrningen får använda.
- **Gammal FTW-data räknas inte längre som färsk.** Slutar en FTW-drivrutin rapportera batteri eller solceller åldras värdena var för sig och räknas som saknad data efter två minuter, i stället för att gamla värden såg nya ut för evigt. Saknas batteriets laddnivå släpps styrningen nu tillbaka till växelriktaren i stället för att ett gammalt kommando hålls vid liv, och sonnen rapporterar inte längre 0 % när laddnivån saknas i svaret.

## 1.2.449 (2026-12-28)
- **Värmepump utan börvärde och batteri med fel drivrutin sägs rakt ut.** En HA-värmepump utan rumsbörvärde eller kurvförskjutning räknas inte längre som styrbar: sökningen kopplar entydigt rumsbörvärde (NIBE 47398/climate), annars visar onboarding och verifiering exakt vad som saknas med åtgärden i samma kort. FTW-sökningen provar SvK/C&I-drivrutiner (50–125 kW/261 kWh) sist och aldrig som stark träff för ett hembatteri utan modellbevis, så vanligt Solis/Deye föreslås först; ett redan sparat hembatteri med SvK-drivrutin varnas och kan sökas om.

## 1.2.448 (2026-12-28)
- **Appen säger till när skanningen hittar ingenting.** Hittade sökningen ingen utrustning visade appen ingenting alls; nu visas samma kort som i webdashboarden — "Vi hittade ingen utrustning än", en förklaring om att det inte betyder att den saknas och en "Sök i mitt hem"-knapp.

## 1.2.447 (2026-12-28)
- **Molnplaneringen styr igen.** Planerarens svar bär gratisperiodens nedräkning som metadata; bryggan tog bara bort en av tre nycklar och avvisade därför varje remote-beslut (lokal väg styrde). Alla tre tas nu bort före valideringen och nyckeldiffen loggas vid avvisning. Rumänska sajtens 27 tomma rubriker (och en fransk) är ifyllda.

## 1.2.446 (2026-12-27)
- **Full laddning minst var 14:e/30:e/90:e dag (opt-in).** Ett vanligt husbatteri kan nu väljas att laddas till målnivån och hållas där i två timmar med valt intervall, planerat under de billigaste timmarna i webben och appen. En naturlig full laddning nollställer intervallet, och statusen visar senaste och nästa fulla laddning.
- **Bortaläget når batteriplanen.** Före uppvärmning och hemkomst räknar batteriplanen med husets inlärda låga tomt-hus-last i stället för att förvänta sig folk hemma, och spa-/varmvattenkvartar reserveras inte medan huset är borta. Från uppvärmningen gäller den vanliga profilen igen.

## 1.2.445 (2026-12-27)
- **Installationsmejlen sammanfattas — ett mejl per dygn i stället för ett per hus.** Nyinstallationsmejlen (efter 1 timme, uppföljning efter 1 och 7 dygn) köas nu och skickas som en enda sammanfattning per dygn efter klockan 09:00, fastnade hus först med nästa hjälp och loggnummer. Loggen begärs fortfarande automatiskt direkt när ett hus fastnar. Dessutom känns provkörningshus igen (generisk utrustning, ingen ort, alla installationssteg på exakt 0 sekunder — sådant som våra egna tester på servern skapar) och får inga installationsmejl alls; den 27 december blev det 155 sådana mejl på en dag.

## 1.2.444 (2026-12-27)
- Betalning låser nu upp rätt hus även via generisk länk: webhooken kopplar via e-post, påminnelsemejl och sajt bär hus-id i Stripe-länkarna.

## 1.2.443 (2026-12-27)
- **Värmepumpen saknar adress — nu säger EnergyWizard det rakt ut.** En Thermia/Husdata-pump som hittades i Home Assistant men aldrig fick adressen till Husdata-boxen fastnade förut tyst i skuggläge: onboarding sa "slå på skarp styrning", verifieringen bad om gatewayens registerlista och entitetshälsan sa "kontrollera gatewayen". Nu visar Översikt och appen kortet "Värmepumpen saknar adress" med knappen "Sök Husdata på nätverket" (adressen sparas automatiskt) och manuell IP-inmatning som reserv, nästa steg blir att koppla pumpen före skarp styrning, och godkänn-sparandet räknar aldrig en pump utan adress som sparad styrbar.

## 1.2.442 (2026-12-27)
- **Premiumkortet visar båda besparingarna.** Premiumkortet i appen och webbdashboarden visar nu båda besparingarna: snitt sparat per månad störst (så det går att jämföra mot 49 kr/mån) och totalt sparat hittills under. Månadssiffran är samma ärliga räkning som besparingskortet — uppskattad vid 30–59 räknade dygn, fast vid 60+, och ingen månadssiffra alls innan 30 dygn.

## 1.2.441 (2026-12-27)
- **Premiumbetalningen låser upp rätt hus.** Månads- och årsknapparna i appen och webbdashboarden skickar nu med husets id till Stripe, så betalningen kopplas till just det huset och molnplaneringen slås på automatiskt.

## 1.2.440 (2026-12-27)
- **Aktiv styrning är en brytare, inte två.** Skarp styrning och molnplaneringen är nu samma sak: toppbaren visar en pill ("Aktiv styrning på" eller "Skuggläge"), plankortet och inställningarna i webben och appen har samma på/av, och stänger du av aktiv styrning stängs molnet av och huset går i skuggläge — aldrig skarpt utan moln. Är molnet avstängt eller prenumerationen pausad gäller skuggläge tills du slår på aktiv styrning igen (verifieringen krävs som förut). Molnplaneringen är fortfarande på från början, gratis under öppen beta med låg avgift på sikt, och lås, larm och garage rörs aldrig.
- **Skarp styrning slås på automatiskt om 7 dagar om allt ser bra ut.** Kör huset i skuggläge men utrustningen är godkänd, verifieringen grön, elmätaren vald, huvudsäkringen bekräftad, alla enheter svarar och planen körs, meddelar EnergyWizard (notis + kort på Hem i webben och appen, e-post om husets egen mailtjänst finns) att skarp styrning slås på automatiskt om 7 dagar om du inte säger annat. "Stanna i skuggläge" är ett permanent nej och "Slå på skarpt nu" väntar inte. Efter 7 dagar kontrolleras allt igen och provskrivningen körs innan påslaget; håller kraven inte skjuts påslaget upp med orsaken synlig i kortet. Lås, larm och garage rörs aldrig.
- **Hemsidan: premiumvillkoren uppdaterade på alla 15 språk.** 49 kr/månad eller 399 kr/år, minst 30 dagar gratis för alla med 7 dagar skuggläge först och sedan aktiv styrning automatiskt om allt ser bra ut; efter 30 dagar krävs e-postadress och betalning, annars går systemet tillbaka till skuggläge. Gamla \"gratis i beta\"-texter borttagna.
- **Skarp styrning har alltid molnplaneringen på.** Slår du på skarpt kopplas molnplaneringen direkt, inte först vid nästa omstart, och ett gammalt bortklickat e-postkort stoppar inte längre ett hus som styr skarpt. Har du uttryckligen stängt av molnplaneringen respekteras det fortfarande alltid.

## 1.2.439 (2026-12-27)
- **Premiumkortet visar beviset och nedräkningen (Kombo A+B).** I appen och webbdashboarden visas nu husets verkliga besparing med smartstyrning störst, bredvid priset 49 kr/mån eller 399 kr/år (cirka €4,40/€35,60 på andra språk, debiteras i SEK), med en ring som räknar ner gratisperiodens dagar och en tidslinje: nu, notis + mejl 3 dagar innan, köp eller paus. Saknas besparingsdata visas ärlig text utan siffra, och saknas slutdatum från planeraren visas ingen nedräkning alls. Efter gratisperioden krävs e-post för att molnplaneringen ska fortsätta — mejl/konto-steget visas tydligt i kortet före slutdatumet, samma konto i appen och webbdashboarden. Utan e-post, eller utan betalning, går huset automatiskt över i skuggläge där molnplaneringen bara jämför och inte styr; den lokala grunden och säkerheten fortsätter alltid. Admin, vip och beta ser aldrig säljkortet.

## 1.2.438 (2026-12-27)
- **Entitetshälsa ensam larmar inte längre SOS första timmen.** Nyinstallationsmejlet går direkt som vanligt lägesmejl när bara givare ännu inte svarat, utan automatisk loggbegäran; kvarstår taggarna vid dygnsuppföljningen, eller finns fel/avvisade kommandon, larmar det fortfarande.

## 1.2.437 (2026-12-27)
- **Aktiv styrning är standard vid installation, skuggläge är ett val.** Godkänn-kortet (Översikt, Inställningar och appen) sparar med ett tryck, provskriver styrningen med återläsning och återställning, och slår på skarp styrning automatiskt först när verifiering och prov är gröna — molnplaneringen är på från början som förut. Vill du hellre bara se vad EnergyWizard hade gjort väljer du "Spara och starta i skuggläge i stället"; skuggläge kan slås på och av när som helst. Befintliga hus ändras inte: den som kör i skuggläge stannar där tills den själv trycker aktivt, och skarpa hus förblir skarpa. Overifierade enheter förblir skuggade tills de bekräftats, och lås, larm och garage rörs aldrig.
- **Inställningsfilens cache luras inte av snabba omskrivningar.** En lagad eller trasig energywizard.json läses nu alltid färskt när filen ändrats, så skugglägets fail-closed-skydd aldrig fastnar i ett gammalt läge.

## 1.2.436 (2026-12-27)
- **Skarpt, verifierat och första kommandot är tre skilda milstolpar.** Ett hus som styr skarpt men ännu inte godkänt verifieringen visas nu som just det i telemetrin och nyinstallationsmejlen, i stället för felaktigt som ännu inte skarpt.

## 1.2.435 (2026-12-27)
- **Huvudmätaren föreslås i skanningen.** DSMR/HomeWizard/grid-power-mätare och mätareditorns förslag hittas nu av sökningen, godkänn-kortet säger rakt när ingen mätare hittades med nästa tryck, och appen visar alltid nästa steg när mätaren saknas.

## 1.2.434 (2026-12-27)
- **Tvättmaskin utan effektsensor räknas som känd last.** Vitvaror som Miele, som i Home Assistant bara ger status och energiräknare, får beräknad effekt ur räknaren (loads: energy + status) så tvätten inte längre larmar som oförklarad hög last.

## 1.2.433 (2026-12-26)
- **Notis även när tillsatsen trappar upp till steg 2.** Förut kom en notis när tillsatsen startade, men ingen ny om den gick vidare från steg 1 till steg 2 under samma körning. Nu ger varje steg (1 och 2) en egen notis, högst en gång per körning, och HGW-notisen fungerar som förut. Stängs av under Inställningar → Notiser som förut.

## 1.2.432 (2026-12-26)
- **Pumpens börvärde frågas om innan det räknas som misslyckat.** En Nibe-pump som visar gamla värdet strax efter en skrivning räknas inte längre som tyst: EnergyWizard frågar om värdet i några sekunder (utan att skicka det två gånger), och ett obekräftat värde nollställer minnet så nästa mål verkligen skickas. Idé från larsfrisk.

## 1.2.431 (2026-12-26)
- **Status fastnar inte som okänd efter omstart.** Moln-/Skarp-knapparna och skugg-/kontrollvarningarna på Översikt försöker igen själva och rättar sig när servern svarar, i stället för att ligga kvar som "kunde inte läsas" efter en uppdatering.

## 1.2.430 (2026-12-26)
- **Molnplaneringen är på från början.** Alla som skaffar EnergyWizard via Home Assistant eller Docker får molnplaneringen påslagen automatiskt och anonymt, utan extra tryck och utan e-post — gratis under den öppna betan, med en låg avgift på sikt. Huset stannar i skuggläge tills du själv godkänner skarp styrning, säkerhetsspärrarna körs alltid lokalt och lås, larm och garage rörs aldrig. Vill du inte ha den stänger du av den med en knapp i premiumkortet eller under Om EnergyWizard; e-post är valfri och behövs bara för månadsrapporten.

## 1.2.429 (2026-12-25)
- **Databasen återhämtar sig själv efter en fastnad anslutning.** En transaktion som legat stilla i två minuter stängs nu av databasen i stället för att hålla sin plats för alltid - förut kunde alla platser ta slut i timmar så att styrningen föll med databasfel varje timme (hus 83189ec8). Aviseringshistoriken säkrar också sitt schema en gång per start i stället för vid varje avisering.

## 1.2.428 (2026-12-25)
- **Skannat men osparat fastnar inte längre.** Osäkra enheter (till exempel en generisk elmätare) har nu en egen Spara ändå i skuggläge-knapp direkt på Översikt och i appen, inte bara gömd under Inställningar. Ett delvis sparat hus där bara elmätaren återstår får godkänn-kortet igen vid öppning ur senaste sökningen, utan omskanning. Redan sparat erbjuds aldrig att spara igen, och Home Assistant-påminnelsen släcker inte längre påminnelsekortet i EnergyWizard.
- **HA-fel loggas som en episod, inte varje minut.** När Home Assistant eller en integration (t.ex. SolarEdge-gränsen eller spabadets plugg) inte svarar stoppades kommandona redan med backoff, men varje avstått försök loggades ändå och läsningar provades om varje varv. Nu skrivs samma fel en gång, upprepningar sammanfattas, läsningar backar av med växande intervall, och när det svarar igen sägs återhämtningen en gång med antalet undertryckta upprepningar. Inget räknas som lyckat utan återläst värde, precis som förut.

## 1.2.427 (2026-12-25)
- **Bortaläget följer med i larmet och planen.** "Kallt inomhus!" falsklarmar inte längre när huset frostskyddas borta (tröskeln sänks under bortalägesmålet, men larmar fortfarande tydligt under det), kallhus-räddningen är tyst borta, och planklockan, plantexten, dygnsgrafen och HA-korten visar bortaläge och uppvärmning inför hemkomst i stället för prisplanens värmeperioder. Husets bortalägesmål (standard 15 °C) är en inställning som styrning och visning delar. Idé från larsfrisks fork (AGPL-3.0), koden är vår egen.

## 1.2.426 (2026-12-25)
- **Så räknar planen på batterikortet.** Husbatteriets kort i webben och appen visar nu planens antaganden: energi i kWh, kapacitet, verkningsgrad, max laddning/urladdning, reserv och laddtak — med standardvärden märkta som standard, så tysta antaganden (0,9 verkningsgrad, 5 kW) syns i stället för att gömmas. Historiken har fått perioden Igår med batteri in/ut.

## 1.2.425 (2026-12-24)
- **Elmätaren försvinner inte längre ur godkänn-kortet.** Skanningen skickar nu namn, märke och aktuellt värde för elmätare, solceller och värmepump, kända enheter blir minst osäkra med egen Spara ändå-knapp i stället för osynliga, och efter delvis sparande visas exakt vad som återstår innan installationen är klar.

## 1.2.424 (2026-12-24)
- **Försiktig planeringsstil är ny standard för husbatteriet.** Prognoser slår fel åt båda håll, så planen räknar nu som standard med lite mindre sol och lite mer förbrukning än prognosen. Det ger färre överraskningar och ärligare besparing. Har du själv valt en annan stil i appen eller i inställningsfilen behålls ditt val precis som förut.

## 1.2.423 (2026-12-24)
- **Uppdateringsbannern når flottan igen.** Collectorn läser senaste version med stdlib i stället för ett bibliotek som saknades i imagen och tyst föll tillbaka på en gammal version.
- **Inga kommandon mot en Home Assistant som inte svarar.** Efter upprepade läsfel avstår EnergyWizard helt tills HA svarar igen, och kommandon mot fel entitetstyp skickas aldrig.

## 1.2.422 (2026-12-24)
- **Premiumstatus synkar mellan app och webb.** Admin-, vip- och beta-hus ser aldrig längre säljkortet för den fria grunden i mobilappen när premiumplaneringen arbetar; app och webb läser nu samma delade status.

## 1.2.421 (2026-12-24)
- **Veckokoll: exakt nästa steg, uppdateringstryck och ärligare siffror.** Översikt och appen visar det enda nästa steget (godkänn utrustning, slå på skarp styrning eller kör systemtestet) i stället för att lämna dig att gissa. Uppdateringsbannern visas först när huset ligger mer än två versioner efter, med ett tryck till uppdateringen och möjlighet att stänga den för versionen. Saknad innegivare eller elmätare föreslås med verkligt värde ur skanningen och sparas med ett tryck, utan omskanning. Styrningsnytta över 0,75 kr per köpt kWh visas som intervall med förklaring tills mätaren verifierats, även i månadsrapporten.

## 1.2.420 (2026-12-24)
- **Godkänn-kortet sparar på riktigt.** Ett tryck på ”Ett tryck sparar allt och startar i skuggläge” sparar nu den rekommenderade utrustningen i house_config.yaml med ångra, i stället för att bara spara ett ägarval som ingen läste. Kortet visas direkt på Översikt vid första öppning (och i appen), osäkra enheter har alltid en ”Spara ändå i skuggläge”-knapp, och vid flera enheter av samma sort rekommenderas den troligaste medan övriga blir reserv.

## 1.2.419 (2026-12-24)
- **Pristillägg per hus och avgångstid för bilen.** Pristillägg som ingen bekräftat mot det egna elavtalet märks obekräftade, och total nytta visas som intervall tills avtalet bekräftats med ett tryck. Nätnyttan ställs in på ett ställe, datumstyrd (Jönköping Energi 1,7 öre/kWh, 2,7 från 2027-01-01 kan bekräftas med ett tryck), och solkalkylens gamla nätnytta räknas inte längre dubbelt. Bilen frågar en gång när den oftast åker; utan svar märks avgångstiden som gissning, och ett morgongolv på 100 % varnas eftersom bilen då laddar alltid direkt, med ett tryck för att sänka golvet till 50 %.
- **Givare och laddnivå som ljuger fångas, motsägelser blir frågor.** Innegivare i källare/tvättstuga räknas inte in i innetemperaturen förrän ägaren bekräftat dem, och en bilentitet som heter målladdning/target — eller stått på 100 % i minst en vecka — läses som okänd laddnivå i stället för full bil. Verifieringen frågar med ett tryck att byta till rätt givare/entitet ur skanningen eller bekräfta valet. Inställningar som säger emot varandra (effektvakt av med höglastfönster på, spa i inga-bad-läge med badtider, effekttak utan effektavgift) ändras aldrig tyst utan blir en fråga med ett tryck att rätta åt valt håll.
- **Kommandon räknas bara som lyckade när värdet lästs tillbaka.** Misslyckas samma kommando upprepade gånger slutar EnergyWizard skicka det och provar igen med längre och längre paus, med en varning som säger orsaken och vad som ska kontrolleras — i stället för hundratals försök mot fel entitet eller värde.
- **Planerarens fallback syns i appen med orsak.** Även när premiumplaneringen hunnit återhämta sig visas senaste avbrottet med tid och orsak under ett dygn, så det syns när den lokala grunden styrde. Planeraranrop glesas dessutom i skuggläge för adminhus först: oförändrat läge anropas var femte minut, pris- eller laddnivåändring direkt.

## 1.2.418 (2026-12-24)
- **Offline enheter får inte längre kommandon om och om igen.** Är en entitet unavailable i Home Assistant (t.ex. ett spabad som tappat nätet) skickar EnergyWizard ingenting förrän den svarar igen, i stället för att hänga på timeout var 15:e minut. Misslyckade kommandon backar av med växande paus (15/30/60 minuter) och samma ogiltiga värde räknas bara en gång.

## 1.2.417 (2026-12-23)
- **Ladda snabbare än huvudsäkringen på sol - bara med verifierad fallback.** En 32 A-laddare på en 21 A-säkring med stor solanläggning hölls förut alltid inom säkringen i plan och solladdning, trots att det fasvisa nettotaket redan räknade in solen. Nu kan den ladda upp till laddarens max när sol/batteri förser resten - men bara om maxströmmen är angiven i installationen och laddarens egen fallback-ström är verifierad (fallback_a + fallback_verified i house_config), så att säkringen är säker även om styrningen dör. Utan det gäller samma tak som förut, och appen/loggen förklarar varför.

## 1.2.416 (2026-12-23)
- **Kopplingar flyttat till System.** Kortet visas nu under System och på Översikt bara när en koppling inte svarar, aldrig som grönt kort överst.

## 1.2.415 (2026-12-23)
- **Skanningen kör sig själv vid första öppning.** Saknas utrustning och ingen skanning har körts letar EnergyWizard automatiskt i Home Assistant (bara läsning, ingen nätverkssökning) och visar godkänn-alla-kortet direkt, i stället för att vänta på ett tryck.
- **En påminnelse efter ett dygn utan mål, med svarsruta.** Den som inte kommit i mål får en enda påminnelse i EnergyWizard och Home Assistant som säger exakt vad som saknas, med en ruta att skriva sin utrustning i så vi kan hjälpa vidare. Den som avstår påminns aldrig igen.

## 1.2.414 (2026-12-23)
- Skuggläge släpper nu OCPP-laddboxen till egen styrning: en gammal 0 A-profil från skarp paus eller systemtest tas bort en gång per anslutning i stället för att blockera laddstart, och systemtestet återställer aldrig 0 A i skuggläge.
- Bilkortet säger nu ärligt när laddningen inte startar för att EnergyWizard är i skuggläge, tillsammans med planens pausskäl.

## 1.2.413 (2026-12-23)
- **Laddaren startade aldrig på enfasig OCPP-box (EW-A2R4B).** Motorn begärde återställning till 3-fas varje minut mot en box vars fasläge aldrig ändras, och varje försök nollade laddgränsen och blockerade starten. Fasbytesförsök mot samma mål får nu växande paus, och laddningen går emellan på boxens verkliga faser.
- **Godkänn allt i Sök i mitt hem.** Rekommenderade enheter visas nu i ett kort med rekommendation, varför och faktiska värden och godkänns med ett tryck; osäkra enheter får egna val som förut. Bara ägaren får styra varje enhet och skuggläge gäller tills verifieringen är grön.
- **Verifieringen körs i bakgrunden.** Under skuggläge kontrolleras allt automatiskt och skarpt-knappen blir grön när det är klart. Skarpt-trycket innehåller provskrivning med återläsning och återställning, och skarp styrning slås på först när provet är grönt — misslyckas det blir skuggläget kvar och felet visas.

## 1.2.412 (2026-12-23)
- **Sajten visar EnergyWizard i telefoner.** Hero-bilden på startsidan är nu tre iPhone-telefoner (översikt, plan och besparing) med texterna översatta på alla 15 språk, och citatbandet hålls inom samma bredd som resten av sidan.

## 1.2.411 (2026-12-23)
- **Batterihåll, hemkomst och elstödsregler (från larsfrisk/energywizard lokal, AGPL-3.0).** Ett håll för batteriet förnyas nu under alla regler utom gammal data, så det inte släpper vid laddtaket och laddar ur mot huset, och efter ett systemtest skickar motorn sitt beslut på nytt. Hemkomstdatum går att sätta i appen och webben: huset värms upp i tid med rampat börvärde, gamla datum stänger inte av nästa bortaläge, och skuggläget skriver/tänder ingenting vid hemkomst. Elstödets tröskel, tak och månader går att ändra av ägaren där besparingen visas, med den aktiva regeln synlig; elstöd är uppskattat stöd och betalas ut separat.

## 1.2.410 (2026-12-23)
- **FTW-lärdomar: enhets-id, SunSpec-kedja, ramp och Pixii-kalibrering.** Auto-upptäckten provar nu alla deklarerade enhets-id (t.ex. SMA 1 och 3) och filens deklarerade portar vinner, SolarEdge-varianten väljs på om modellkedjan har en mätare, batteriets peak-dimensionering räknas på ögonblicksvärden under ramp, och ett kalibrerande Pixii-batteri visas ärligt på Översikt utan att få kommandon.
- **FTW-drivrutiner synkade till srcfl/device-drivers 9a9bd701 (102 drivrutiner).** Ferroamp Modbus läser nu RMS-fasström (2.2.4) så säkringsskyddet ser hela fasströmmen, Huawei/SolarEdge deklarerar portar och SMA/Victron enhets-id i filerna, HeishaMon är read-only uppströms (0.9.0, vår egen drivrutin styr pumpen). Veckosynken hade fallit tyst på ferroamp-patchens ankare sedan upstream ändrade SoC-läsningen; ankare anpassade och testade.

## 1.2.409 (2026-12-23)
- **Mobilappen: "Alla data", "alla rum", "Badtider" och "Effekttoppar denna månad" är inte klippta längre.** Länkarnas extra tryckyta stack ut i sidled och såg ut som avklippt text för den nattliga självkontrollen; den växer nu bara på höjden, så texterna syns hela och kontrollen larmar bara vid äkta klipp.

## 1.2.408 (2026-12-22)
- **Mobilappen laddar snabbare.** Hem visas direkt utan att vänta på besparingskortet, som fylls i efteråt; senast kända data visas direkt vid kallstart medan färsk hämtas, och appens filer skickas komprimerade och cachas med versionsnummer så de inte laddas ner igen vid varje start.
- **Långsamma mätare, ärlig historik, husets tidszon.** Molnpollade elmätare (t.ex. Fox via Home Assistant) döms inte längre frusna hela dagen: värdet loggas för historik med åldersmärkning, medan styrning och säkringsskydd behåller 120-sekundersgränsen. History visar köpt/sålt som okänt med täckningsprocent i stället för 0 när mätardata saknas, perioder räknas från husets egen midnatt, och snö på panelerna påstås aldrig när hemmets position är okänd.

## 1.2.407 (2026-12-22)
- **Dolda laster räknar rätt med husbatteri (#1188).** Kortet drog bort batteriladdningen två gånger, så hus som laddar batteriet på natten fick för låg eller negativ nattlast och alltid-på-lasten kunde försvinna. Nu räknas den en gång.
- **Inaktiverad bil hittas igen (#1186).** Hittar skanningen ingen bil men bilens laddnivåentitet finns inaktiverad i Home Assistant (t.ex. Tesla/Tessie) säger guiden exakt vilken entitet som ska aktiveras och var, i stället för bara "0 bilar".
- **Databasen nere syns i gränssnittet (#457).** Är databasen nere, oftast för att disken är full, visas en tydlig varning med åtgärd även på Översiktens felläge, och telemetrin återöppnar inte längre ärendet för ett hus vars enda fel är full disk.

## 1.2.406 (2026-12-22)
- **Planklockans förklaring ljuger inte längre om priset (#1180).** En dyr dag där värmen sänks kunde få texten "Billigt – därför körs det nu", eftersom förklaringen bara tittade på prisets läge inom dygnet. Nu följer den det verkliga styrläget ("Dyrt – därför sänks värmen från värmepumpen"), namnger lasterna som körs, och relativ prisnivå sägs ärligt som "jämfört med resten av dygnet".
- **Thailand och andra länder utanför Nord Pool-området (#1085).** Thailand har nu en egen prisprofil (baht, Asia/Bangkok) och fast pris förväljs i frågan "Hur betalar du för elen?" i alla länder utanför Nord Pool-området utom Tjeckien — en Nord Pool-sensor är aldrig förval där den inte täcker landet. En vald Nord Pool-sensor i fel land, eller en sensor som svarar men ger inga priser för idag, visar nu frågan med ärlig text i stället för tyst prislucka. I skuggläge loggar pumpen "skulle sätta … inte skickat till pumpen" i stället för att se ut att styra.
- **Plug-and-play-rester (#1025, #988, #1018, #986, #1022, #256).** Huset lär sig bilbatteriets storlek och sin tidskonstant ur egen historik och föreslår värdena med osäkerhet — användarens rättelse vinner alltid och inget skrivs över tyst. Laddboxhistoriken visar summan för senaste 12 hela månaderna (saknad månad ger ingen summa i stället för för liten). Skanningen rapporterar hittad men okänd utrustning per roll till funnelns prioriterade drivrutinlista (bara roll och antal, inga märkesnamn). Den anonyma felrapporteringen visas synligt i startguiden med avstängning direkt, aggregatet syns på adminsidan med feltyp → issue, och varje felkod har ett syntetiskt testhus. Mälarenergi Elnät och Gotlands Elnät finns nu bland nätbolagen med prislistor lästa hos bolagen själva. Senaste batterikommandots utfall visas i klartext på Översikt — obekräftat och skuggläge sägs rakt ut.

## 1.2.405 (2026-12-22)
- **Drivrutiner: topologigrind, skrivtak och skugggrindar (#1050, #1049, #1048, #1047, #977, #491).** Sungrow dual: äkta master/slave räknar ihop laddnivå/effekt men styr bara master (slave skrivs aldrig, slave utan master är läsning), och exportgräns + switch föreslås nu per växelriktare (listor vid flera, parat per enhet/suffix så sol från slave aldrig paras med masters gräns). Ferroamp: FTW:s läs-stubb märks "läser bara" och pekar till Ferroamp-kortet i Inställningar i stället för att se ut som styrning. Qvantum QE-6: SmartControl/adaptiv kurva upptäcks och varnas (exklusivitet), läget byts aldrig av EnergyWizard. Thermia Sigrin: komfortratten vrids högst ~12 gånger per dygn. Husdata: blockerat kartkort berättar hur registerlistan skickas in så fler Rego-modeller kan stödjas. Panasonic Aquarea/HeishaMon: overifierad pump får samma skugggrind som övriga overifierade pumpar (bekräftelse före skarp styrning, `control: false` = helt läsande). Allt skuggläge först; ingen ny drivrutin är hårdvaruprovad.

## 1.2.404 (2026-12-22)
- **Bekräfta nätbolag i stället för öre/kWh (#1022).** Under Inställningar → Elpris och avgifter föreslås nätbolag ur postnummer/ort med överföringsavgift, fast avgift, effektavgift och energiskatt ur bolagets publicerade prislista (källa och datum visas). En bekräftelse fyller i elområde, moms och avgifter vid köp; elhandlarens påslag läggs till manuellt. Ändras avgiften föreslås den nya i stället för att gamla värden lever vidare, och saknas bolaget i databasen sägs det rakt ut med manuell väg kvar.
- **Dolda laster hittas i historiken (#1174).** Nytt insiktskort på Historik-sidan visar förbrukning som hoppar upp vid en viss utetemperatur (t.ex. en värmekabel under −1 °C) och husets alltid-på-last med varning om den stiger, med årskostnad räknad på husets verkliga elpris. Du kan namnge eller avfärda varje insikt. EnergyWizard visar bara detta och stänger aldrig av någon last — frostskydd varnas det uttryckligen för. Fungerar även i skuggläge.
- **Säkrare bildpublicering (#480).** Varje bild byggs och säkerhetsgranskas nu en gång, och kanalerna flyttas först när allt är grönt — ett rött steg publicerar ingenting. Pillow, som bara behövs för appikonerna vid bygge, följer inte längre med i den körande bilden.

## 1.2.403 (2026-12-21)
- **Batterikommandots utfall bevisas, inte bara antas (#256).** EnergyWizard skiljer nu tydligt på att en order skickades, att enheten bekräftade den, att referensen lästes tillbaka och att uppmätt effekt verkligen följde ordern — med drivrutinspecifika toleranser, fel riktning skild från för liten respons, och gammal eller saknad mätdata som aldrig räknas som bevis. Utfallet syns ärligt i loggen och statuskanalen, även i skuggläge där inget fysiskt kommando skickas. Inga automatiska omförsök har lagts till.

## 1.2.402 (2026-12-21)
- **Ny version syns även när Home Assistant inte märkt den (#1023).** EnergyWizard frågar nu själv efter senaste add-on-/Docker-version i stället för att bara lita på Home Assistants egen uppgift, som kan vara gammal — så ingen sitter kvar på en gammal version utan att se bannern. Bannern säger också exakt hur man uppdaterar: Inställningar → Tillägg → ⋮ → Sök efter uppdateringar, öppna sedan EnergyWizard → Uppdatera. Ingen tvingas uppdatera; det är fortfarande du som trycker.

## 1.2.401 (2026-12-21)
- **Hittad utrustning blir igenkänt märke (#1018).** Sök i mitt hem känner nu igen alla märken i märkeslistan, inte bara handprofilerna: kortet visar märke, ärlig nivå (provad/skuggläge/läses/saknas), föreslagen koppling med de verkliga entiteterna och kända fallgropar. Märken som bara läses får aldrig en styrägare, okänd enhet namnges med tre värden att peka ut, och auto-hitta-kortet på Översikt visar samma profil och nivå.

## 1.2.400 (2026-12-21)
- **Premiumplaneringen syns nu på Översikt och i mobilappen (#1119).** Överst i plankortet står det ärligt om premiumplaneringen arbetar, när den senast räknade en plan och vad som planerats härnäst — eller om den väntar på första planen, är pausad eller inte svarar, då den fria lokala grunden styr huset som vanligt. Utan premium visas lugnt vad premium tillför, utan att grunden känns låst; säkerhetsspärrarna är alltid lokala och husets skuggläge märks som simulering.

## 1.2.399 (2026-12-21)
- **Batterikalibrering med evidensgrind och laddkurva nära fullt.** Uppmätt verkningsgrad och användbar kapacitet används först när laddnings- och urladdningspassen spänner över minst två dagar, är samstämmiga och laddnivån rör sig åt samma håll som effekten - annars gäller konfigurerade värden och gränssnittet säger att kalibreringen väntar på mer bevis. Dessutom mäts hur långsamt batteriet laddar nära fullt (bara från minuter då huset samtidigt exporterade, så det bevisligen erbjöds mer än det tog) och planen räknar med den avtrappningen i stället för full effekt ända upp till maxnivån.

## 1.2.398 (2026-12-21)
- **Skuggläge rör aldrig batteriet, och okänt är inte senaste värdet.** Det schemalagda nattliga batteriprovet körs inte längre i skuggläge (bara knappen du själv trycker på går igenom, som systemtestet). Svarar en av flera växelriktare eller batteribankar inte är totalen nu okänd i stället för summan av resten, så en tyst enhet aldrig ser ut som 0 eller som sitt senaste värde.

## 1.2.397 (2026-12-21)
- **OCPP-laddboxar och faser.** EnergyWizard läser nu om boxen kan växla mellan 1 och 3 faser. Kan den inte det räknas en enfasorder om till de faser boxen är kopplad på, så 6 A enfas aldrig blir 6 A på tre faser mot huvudsäkringen.
- **OCPP efter omstart.** När laddboxen startat om skickas strömgränsen om på riktigt i stället för att boxen kan bli stående på 0 A trots pågående laddning.
- **Snö på panelerna.** Solprognosen sätts till 0 när panelerna bevisligen är snötäckta (minst 1 cm snö sedan de senast producerade, eller ingen produktion trots prognos), så batteriet inte planerar för sol som aldrig kommer. Inlärningen påverkas inte.

## 1.2.396 (2026-12-21)
- **Översättningar i hela appen.** Kurvlabb, import av månader från fakturorna och många andra texter stod kvar på svenska i andra språk. Nu finns de på alla 15 språk, och testet som vaktar översättningarna letar även i underkataloger så att ingen sida missas igen.

## 1.2.395 (2026-12-21)
- **Batteriet laddar ur på dyr kväll även innan morgondagens priser publicerats.** Energin kvar vid midnatt värderas nu till nästa laddnings kostnad (senaste veckans billiga timmar) i stället för kvällens dyra timmar, så planen inte hamstrar i onödan.
- **Inlärningen nollställs inte av uppdateringar.** Batteriets inlärda verkningsgrad, kapacitet och sol-/lastprofiler behålls över omstarter och drivrutinsuppdateringar så länge mätningen betyder samma sak; ändras betydelsen loggas orsaken och det lärs om.

## 1.2.394 (2026-12-21)
- **Sök i mitt hem hittar fler enheter och väntar på långsamma.** Huawei via SDongle (port 6607), SolarEdge och Kostal (port 1502) och Victron GX (unit 100) hittas nu på sina verkliga portar, bara matchande drivrutiner provas på varje port, och en långsam enhet får upp till tolv sekunder på sig att svara innan den döms ut. Allt läsande i skuggläge som förut.

## 1.2.393 (2026-12-21)
- Systemtestet lämnar inte längre laddboxen på 0 A i skuggläge: tidigare gräns återställs, OCPP-profilen tas bort så boxens egen gräns gäller igen, och texten säger ärligt vad som gjordes.

## 1.2.392 (2026-12-21)
- **Snabbare och snällare enhetssökning.** SunSpec-enheter (Fronius, Pixii, SolarEdge, Kostal, SMA) identifieras nu med en enda läsning av enhetens identitetsblock i stället för att varje drivrutin läser samma block mot samma långsamma enhet. Sökningen går fortare och belastar enheten mindre.

## 1.2.391 (2026-12-21)
- **"Testa ditt system" ljuger inte längre om batteriets tjänster (#1129, tack Tiilin).** Batteriets styrsteg anger tjänster i Home Assistant (t.ex. `huawei_solar.forcible_charge_soc`), men systemtestet läste dem som entiteter och rapporterade "Service – Finns inte i Home Assistant" fast konfigurationen var rätt. Nu kontrolleras tjänster — batteriets och laddboxens strömgränstjänst — mot Home Assistants egen tjänstelista: befintlig tjänst visas som OK, en felstavad tjänst blir ett ärligt fel med tjänstens namn, och går tjänstelistan inte att hämta varnas det som okontrollerat i stället för att felrapporteras.

## 1.2.390 (2026-12-21)
- **Fastnade installationer får exakt besked.** Översikten visar nu ett kort som namnger exakt vad som saknas — utrustning att styra, elmätare, vald huvudsäkring, innetemperaturgivare — med åtgärdsknappen i samma kort. Kortet räknas live och försvinner av sig självt när allt är på plats; det går inte att klicka bort ett blockerande fel för alltid. Skarp styrning kan inte längre startas eller visas som på utan styrbar utrustning, och nyinstallationsmejlet namnger exakt vad som saknas. En elmätare via drivrutin (t.ex. Tibber Pulse) räknas nu som mätare även utan entiteter i configen.
- **Delvis hus räcker direkt (#1020) och kopplingarna får kvitto (#1021).** Ett hus med bara huvudmätare och elpris når översikten direkt, även innan första loggminuten; det som saknas (innegivare, pump, bil, batteri, sol) märks ärligt på ett kort och kompletteras senare under Inställningar utan att guiden körs igen. Översikten visar också per koppling om elmätare, bil, laddbox och sol svarar just nu, och om Home Assistant bytt IP-adress kan den hittas på nätet och adressen bytas med ett tryck — token provas mot den nya adressen innan något sparas.
- **"Hur betalar du för elen?" med tre val (#1085).** Utanför Nord Pool-området visas nu frågan i klartext i Inställningar med fast pris, tidsstyrt pris och spotpris via sensor som val med exempel, fast pris förvalt där det är vanligast (t.ex. Perth) och frågan öppen direkt i stället för gömd ihopfälld. Ihopfällt syns priserna som faktiskt används, ett komplett pris på räkningen förklaras så avgifter inte läggs ovanpå, och ett land utan färdig profil (t.ex. Nya Zeeland) ärvs från Home Assistant i stället för att huset tyst blir Sverige med Nord Pool som förval.

## 1.2.389 (2026-12-21)
- **Delvis hus räcker direkt (#1020) och kopplingarna får kvitto (#1021).** Ett hus med bara huvudmätare och elpris når översikten direkt, även innan första loggminuten; det som saknas (innegivare, pump, bil, batteri, sol) märks ärligt på ett kort och kompletteras senare under Inställningar utan att guiden körs igen. Översikten visar också per koppling om elmätare, bil, laddbox och sol svarar just nu, och om Home Assistant bytt IP-adress kan den hittas på nätet och adressen bytas med ett tryck — token provas mot den nya adressen innan något sparas.

## 1.2.388 (2026-12-21)
- **Charge Amps utan number-entitet får strömgräns automatiskt.** Äldre hass-chargeamps sätter maxström med tjänsten `chargeamps.set_max_current` i stället för en number-entitet (pearldrums fork). Skanningen föreslår nu tjänsten själv — chargepoint läses ur enhetens identifierare och connector ur vald switch — och förslaget följer med hela vägen till house_config.yaml, i stället för att kräva handskriven config. Finns number-entiteten används den som förut. Inte provad på riktig hårdvara: börja i skuggläge.

## 1.2.387 (2026-12-21)
- **Exportstyrningen gråas ut och fälls ihop när växelriktaren inte kan styras.** Korten på Solceller-sidan såg aktiva ut fast exportgränsen inte gick att sätta (en animation skrev över gråtonen). Nu är de utgråade och ihopfällda som standard med avstängd toggle; förklaringen syns när man fäller ut. Samma ärliga gråton i appens exportblad.

## 1.2.386 (2026-12-21)
- **Husbilden F Raka ledningar är nu standard i webbläsaren.** Den som själv valt E Energibalans behåller sitt val, och mobilen visar fortfarande G In och ut.

## 1.2.385 (2026-12-21)
- **Home Assistant som startar om ger inte längre felrapporter.** Svarar Home Assistant 400 på läsningen (till exempel under en omstart eller uppdatering) väntar EnergyWizard lugnt med en varning i loggen i stället för att rapportera det som ett programfel, och lägesväljare vars alternativ bara skiljer i stor/liten bokstav (Low mot low) skickas nu med Home Assistants egen stavning.

## 1.2.384 (2026-12-21)
- **Återbetalningen ihopfälld.** Uppgifter om anläggningen (inköpskostnad med mera) är nu ihopfällda på Solceller-sidan även innan kostnaden fyllts i, så formuläret inte tar upp hela sidan.

## 1.2.383 (2026-12-21)
- **Databasen svarar inte fryser inte längre hela huset.** Står databasen still (full disk, överbelastad dator) väntade varje del av styrningen på databasen var för sig, så allt stod still i minuter och historiken fick hål. Nu pausas databasförsöken en kort stund med växande mellanrum och styrningen fortsätter direkt med senast kända värden tills databasen svarar igen.

## 1.2.382 (2026-12-21)
- **Skicka felrapport med meddelande.** Där ett fel visas kan du nu skicka en felrapport med ett frivilligt meddelande och kontaktuppgift, loggen bara om du kryssar i den, och du får en EW-kod som kvitto. Samma flöde i webbgränssnittet, appen och Homey.

## 1.2.381 (2026-12-21)
- **Alla märken styrbara i skuggläge.** Generiska vägar först (Home Assistant climate/switch/number/select, inbyggd OCPP-server, SG Ready, MQTT), sedan namngivna profiler: GivEnergy, Zendure, EcoFlow, Anker Solix, Sofar och E3/DC-batterier, IVT/Bosch/Vaillant/Viessmann med flera värmepumpar, Alfen/KEBA/CTEK/zappi/Tesla Wall Connector med flera laddboxar, Jacuzzi/Bestway/MSpa-spabad och bilens laddgräns. Allt nytt börjar i skuggläge och kräver verifiering plus ditt påslag innan skarp styrning. Stängda system utan lokal väg (SMA, Enphase, BYD/Pylontech via växelriktaren med flera) markeras ärligt som läsning i den genererade märkeslistan — ingen fake-styrning.

## 1.2.380 (2026-12-21)
- **HA_IP=none låser inte längre installationen.** En ogiltig HA-adress i .env (till exempel `HA_IP=none`) räknas nu som inte ifylld: startguiden tar över och kan laga det i webben, felspammet var 5:e sekund är borta och hus utan utrustning rapporterar skuggläge i stället för skarp styrning.

## 1.2.379 (2026-12-20)
- **SolaX- och Solis-profiler i Sök i mitt hem.** Batterier via solax_modbus/solis_modbus känns nu igen med rätt laddnivå, effekt och installerad kapacitet, och preseten säger rakt ut att styrningen är overifierad: skuggläge först.

## 1.2.378 (2026-12-20)
- **Homey-installationer larmar inte längre falskt i nyinstallationsmejlet.** Ett Homey-hus som godkänt utrustning och kör i skuggläge räknas som igång, inte som fastnat vid "utrustning ej sparad"; bara uteblivet godkännande eller rapporterade fel ger SOS, och loggen begärs inte automatiskt av Homey-appen.

## 1.2.377 (2026-12-20)
- **Adapterkontrakt för drivrutiner.** Varje drivrutin deklarerar nu ärligt vad den kräver, kan läsa, kan styra och inte kan, och om den är provad på riktig hårdvara eller börjar i skuggläge. Flera batterier vägs efter kapacitet, en okänd källa gör totalen okänd i stället för en delsumma, och dubbla elmätare valideras mot varandra i stället för att summeras.

## 1.2.376 (2026-12-20)
- **Startsidan fungerar på mobil igen.** Språkvalet på hemsidan är nu en menyknapp i stället för fjorton språkpiller på rad, som gjorde sidan bredare än telefonskärmen med avklippt innehåll och scroll i sidled.

## 1.2.375 (2026-12-20)
- Skanningens förslag (roll + antal, inga entitets-ID:n) sparas nu och syns i supportloggen och nyinstallationsmejlet, så det går att se vad skanningen hittade när en installation fastnar efter den.

## 1.2.374 (2026-12-20)
- **Värmepumpens bekräftelse överlever omstart och uppdatering (#1121).** Har du bekräftat aktiv styrning av en overifierad värmepump (t.ex. NIBE F730/F370) gäller bekräftelsen nu även efter omstart och Watchtower-uppdatering, så länge pumpens inställningar är desamma. Förut föll pumpen tyst tillbaka till skuggläge vid varje omstart fast gränssnittet visade skarp styrning. Ändrar du pump eller entiteter krävs en ny bekräftelse, och det syns nu tydligt i gränssnittet när värmepumpen väntar på bekräftelse. Den första riktiga skrivningen efter bekräftelse går dessutom direkt, utan 15 minuters väntan.
- **Zaptec laddar igen efter paus (#1123).** Zaptecs läge `connected_finished` visades även när EnergyWizard pausat laddningen, men tolkades som "bilen är klar" – då startades laddningen aldrig igen fast bilen inte var full. Läget räknas nu som pausad, så planerad laddning återupptas. Pausvakten larmar inte heller längre om att laddaren "drar 16 A" när det bara är den inställda gränsen och effekten är 0 W, och appen säger inte att laddboxdatan är timmar gammal när boxen rapporterar färskt fast statusen stått stilla.

## 1.2.373 (2026-12-20)
- **Översikten blinkar inte längre med gamla vyn på telefon.** Skelettet släpper aldrig på tid, långsam laddning sägs rakt ut i skelettet, och "Just nu"-kortet dubblerar inte längre motiveringen.

## 1.2.372 (2026-12-20)
- **Notis vid HGW och tillsats.** HGW-notisen är nu på som standard (förut dold miljövariabel) och tillsats (elpatron) har fått ett eget reglage – båda stängs av var för sig under Inställningar → Notiser, i webben och appen. En notis per körning, inte igen förrän HGW/tillsatsen varit av en stund.

## 1.2.371 (2026-12-20)
- Husbatteri/laddbox (Pavan EW-FY37S): verifieringskortet för hittade husbatterisensorer visas nu även på System-sidan där felet syns, och en tom sökning medan Home Assistant startar om gömmer inte längre kortet i 10 minuter.
- OCPP-laddbox som är ansluten men statuslös får nu färsk status/mätvärden begärd efter boot-svaret, när den blir konfigurerad efter boot, och igen vid varje heartbeat tills den svarar. Entitetshälsa/systemtest säger ärligt "ansluten, status okänd" i stället för frisk/offline, och avvisade TriggerMessage loggas.
- Samma pumpbörvärde skrivs/loggas inte längre varje minut när det inte går att läsa tillbaka; nytt mål går direkt.
- Referenstexten efter "Skicka loggen" översätts nu helt (engelska/tjeckiska).

## 1.2.370 (2026-12-20)
- **Nyinstallationsmejlet ljuger inte längre om läget.** Ett hus som inte godkänt verifieringen kallas inte skarpt, och den färdiga texten till användaren är skriven i du-form så den går att klistra in direkt.

## 1.2.369 (2026-12-19)
- **Nyinstallationsmejlet hjälper fastnade användare igång.** Mejlet väntar nu en timme och visar plats, vald utrustning, installationssteg och fel — och begär loggen automatiskt vid strul så loggnumret följer med. Uppföljning efter 1 och 7 dygn om huset ännu inte styr skarpt, så ingen blir kvar i skuggläge utan att det märks.

## 1.2.368 (2026-12-19)
- **Avgifter får samma rimlighetskoll som fast pris (#1085).** Skriver du 33 i avgiftsfältet när 0,33 menas frågar EnergyWizard "Menar du 0,33?" i stället för att spara tyst och förstöra kostnaderna. "Byt till fast pris" byter och sparar direkt med ett tryck när fasta priser redan finns sparade.

## 1.2.367 (2026-12-19)
- **Zaptec Go hittas med zaptec-integrationen v0.8.x (#1115).** Driftläget heter nu "Charger mode" i integrationen, och laddboxen föreslås igen med laddningsswitch, max laddström och laddeffekt. Lägena connected_requesting, connected_charging och connected_finished förstås som väntar på start, laddar och klar. Overifierat mot riktig Zaptec: börja i skuggläge.
- **Färre falska felärenden när HA startar om (#629).** En tom "400: Bad Request" från HA medan HA startar eller stänger av (tjänsten finns inte än) loggas nu som driftvarning, inte som fel. Kör HA normalt är det fortfarande ett fel. Termostater (climate och varmvatten) får inte heller en temperatur utanför sitt min/max-intervall; värdet skickas inte och ändras aldrig.

## 1.2.366 (2026-12-19)
- **OCPP-laddboxen kommer tillbaka efter omstart och testet säger sanningen.** Servern försöker igen om porten är upptagen, kända boxar syns som offline med åtgärd i stället för att försvinna, gammal session/gräns glöms vid återanslutning, och systemtestet skiljer på offline laddbox, okänd status och ingen bil inkopplad.
- **Ingen värmepump, ingen måltemp-spam.** Hus utan läsbar värmepump loggar inte längre "Sätter pumpens måltemp" varje minut, och misslyckade skrivningar provas igen med paus i stället för varje minut.
- **Ingen fantomvärme i varma hus (#1085-helheten).** Hus utan värmepump planerar/loggar/grafar ingen måltemp, okänd utetemperatur är aldrig svensk vår, och över 24,5 °C ute skickas ingen värmebeställning till en AC som sparats som värmepump.
- **Priset hittar landet själv (#1085).** Nytt hus ärver land/tidszon/valuta från Home Assistant, ingen prissensor provas där ingen finns, misslyckad probe väntar 15 minuter, och orimliga lagrade priser styr aldrig.
- **Fryst solgivare är okänd, exportgolvet märks uppskattat.** Entitetsföljarfel loggas högst en gång i timmen, och systemtestets värdebärande texter finns på engelska/tjeckiska med test som stoppar svenska läckor.

## 1.2.365 (2026-12-19)
- **Tomt husbatteri på 0 % hittas nu automatiskt.** Ett husbatteri som står på exakt 0 % på kvällen föreslås med en knapp när batteriets ladd-/urladdningseffekt finns i Home Assistant, i stället för att tyst utebli som en död sensor. Unknown föreslås fortfarande aldrig.

## 1.2.364 (2026-12-19)
- **Husbatteriets sensorer kopplas automatiskt.** Är husbatteriet sparat utan laddnivå- och effektsensorer men Home Assistant har dem (t.ex. FoxESS Cloud med Bat SoC och Bat Charge/Discharge Power) visar Översikt ett kort med de verkliga värdena och en knapp som kopplar sensorerna - ingen ny skanning behövs. Skanningen väljer nu riktig laddnivå bland Bat SoC/SoC1/SoC2/SoH/minSoC, och systemtestet varnar i stället för att fela när batteriet styrs av ett annat system (samarbete).

## 1.2.363 (2026-12-19)
- Anonym felrapportering (#986). En gång per dygn skickas bara felkoder ur en fast lista, typer av utrustning, version och elområde, från ett eget slumpat id. Den är på från början, men ingenting skickas förrän du sett exakt innehåll under Inställningar → Appen, där du också stänger av den med ett tryck (då raderas id:t). Samlaren kräver exakt schema och signatur, loggar ingen IP-adress för rapporterna och raderar dem efter 90 dagar.

## 1.2.362 (2026-12-19)
- **Skärmbildsfel rättade.** Råa engelska JS-feltexter visas aldrig för användaren (System-sidan rasar inte längre hel av ett kortfel), "undefined"-knappen på Årets förbrukning är borta, Historik visar svenska decimalkomman, Om-titeln klipps inte på mobil, lampor visas inte dubbelt som "light.x (light.x)", Ctrl/Cmd-texten visas inte på touch, localhost-adress förifylls inte som telefonadress, Förklaring-balken reserverar plats i scrollcontainern, loggsökens platshållare klipps inte, spabadets värmare säger "okänt" i stället för "av" utan givare och temperaturer visar motorns standardvärden, husbilden på mobil visar aldrig påhittad 0,0 kW när förbrukningen är okänd, och alla sidor tål tomma/ofullständiga API-svar utan JS-fel.

## 1.2.361 (2026-12-19)
- **HGW (beräknad) i pumpvyn (#587).** Husdata saknar HGW-register, så för pumpar med `heat_pump.hgw_estimated: true` räknas HGW ur kompressor, växelventil, hetgas och tanktoppens stigning (minst 2 °C) och visas ärligt märkt "HGW (beräknad)" med valfri notis en gång per körning.

## 1.2.360 (2026-12-19)
- **Supportåtkomst till Home Assistant i läsläge.** Under Inställningar › Appen kan du ge supporten tillfällig läsåtkomst i 24 timmar eller 7 dygn, eller skicka en ögonblicksbild med entitetsnamn och värden direkt, så att en bil eller laddbox som inte hittas kan felsökas utan att du skickar din HA-nyckel eller öppnar en port. Inget kan styras eller ändras, personer/plats/kameror/lås/larm följer aldrig med, bilden sparas i 7 dagar och åtkomsten kan återkallas när som helst.
- **Supportkort under felvarningen.** När något strular syns nu ett supportkort direkt under varningen på Översikt: ett tryck öppnar bekräftelsen med felbeskrivningen förifylld, och Skicka skapar en supportkod, ger 7 dygns läsåtkomst och mailar ärendet med felbeskrivning och kod till supporten. Bekräftelsen visar koden och en Återkalla åtkomst-knapp. Ingen nyckel till Home Assistant skapas eller skickas.

## 1.2.359 (2026-12-19)
- **Förklaring-balken skymmer inte längre bottenmenyn på mobilen.** Den ligger ovanför menyn och sidans slut går att scrolla fram.
- **Sök i mitt hem på enkel svenska.** Kortet säger vad sökningen gör utan tekniska ord, och sökknappen aktiveras först när du kryssat i att sökningen får leta i ditt lokala nätverk.
- **Entitetsföljaren kraschar inte längre varje minut.** Den fick tiden i fel format och loggade TypeError i stället för att följa namnbyten i Home Assistant en gång i timmen.
- **Molnplaneraren räknar med husets egna avgifter.** Kostnadsinställningarna följer med till planeringen, och premiumvärmens pumpmål räknas som väntad skillnad i stället för fel i loggen.
- **Skuggläget håller vad det lovar.** FTW-drivrutiner (t.ex. Sungrow) kan inte längre skriva till hårdvara i skuggläge, en trasig inställningsfil slår inte längre av skuggläget tyst, och när skarp styrning slås på skickas laddgränser och börvärden på riktigt i stället för att tros redan satta.
- **Ägarbyten respekteras överallt.** Batteriets håll-vid-liv och systemtestet skriver inte längre på enheter som Tibber eller enheten själv styr, gästbilen laddar inte fullt när säkringsutrymmet är 0 eller okänt, och en frusen elmätare räknas som okänd i stället för färsk.
- **Skuggrapportens knapp öppnar verifieringen** i stället för att försöka slå på skarpt direkt och bara visa ett fel.
- **Äldre historik räknas rätt igen.** Månader äldre än ett halvår gallras till var 15:e minut, men pengarna räknades som om varje rad var en minut, så äldre köpt/såld el och kronor krympte till ungefär en femtondel i efterhand. Nu tidsviktas varje rad, och ett glapp i loggen räknas inte som förbrukning.
- **Gårdagens elpris låtsas inte vara dagens.** Saknas dagens priser styr systemet vidare på gårdagens profil, men historiken märker nu prisets verkliga datum och källa i stället för att skriva det som dagens verkliga pris. En partiell prisdag fylls på och märks som partiell.
- **Månadsrapporten fryser aldrig ett tillfälligt fel.** Ett nätfel den 2:a, ett elstöd vars snittpris ännu saknas eller en obekräftad Grid Rewards-ersättning gör rapporten preliminär med skälen angivna, och den räknas om tills underlaget är komplett. Elstöd utanför förslaget (okt-dec 2026) visas som "gäller inte" i stället för "okänt" för alltid.
- **Supportloggen skrubbas med husets egna ord** (namn, plats, bilnamn) innan den lämnar huset, och telemetridokumentationen säger nu exakt vad som skickas - inklusive ort, elområde och köpta kWh avrundat till tiotal.
- **Orimliga beslut från molnplaneraren avvisas.** Null, NaN, oändliga eller absurda börvärden (t.ex. spabad 9999 °C) används inte längre i styrningen; den lokala planeringen styr det varvet och felet loggas ärligt.
- **Första installationen kastas inte längre till inloggningen.** Temperaturerna i toppbaren hämtades före inloggning och ett 401 gömde setupformuläret mitt i guiden; nu hämtas de bara inloggad och setupflödet överlever fel. Guidens steg 3 (välj dina prylar) visas nu också, "Jag vet inte" markerar bara klart när ett val faktiskt gjordes, och priskällan antar inte Sverige.
- **Första lösenordet skyddas av en engångskod** som står i serverloggen, så ingen annan på nätverket hinner välja lösenord före dig. Via Home Assistant-tillägget behövs ingen kod. Inloggning över vanlig http på lokala nätverket loopar inte längre.
- **Verifieringen skriver inte över bilarnas laddscheman.** Bara klockslaget ändras för påslagna scheman; dagar och laddnivå behålls, kortet visar de faktiska värdena, och misslyckas något sägs det rakt ut i stället för "Bekräftat".
- **Guiden rekommenderar inte längre parallell batteristyrning.** EnergyWizard styr allt själv; annan styrning och leverantörens AI ska stängas av.
- **Lampornas "Tänd nu" sparar inte längre hela inställningen** (osparade raderingar blev verklighet), mätareditorn stoppar byte av huvudmätare när givarna inte kan läsas, och varningar/Skarp-/Moln-knappar/brytare visar okänt eller återställs vid serverfel i stället för att försvinna tyst eller ljuga.
- **install.sh tar backup** av en befintlig docker-compose.yml innan den ersätts, och huvud-compose startar webben på port 8503 med generisk hus-config i stället för utvecklarens hus.
- **Android-appen parar mot IPv6 på lokala nätverket och Tailscale** (fd00::/fe80::/::1) över http; globala adresser kräver fortfarande https.
- **Pengar: ingen krona räknas två gånger**
- EV-skuggsimuleringen i månadsrapporten räknar tidstariffen en gång
  (råa spotpriser, inte redan tidstariff-pålagda rader).
- Grid Rewards automatiska bokföring drar av bilens tajmningsnytta för
  samma flytt, så styrning och ersättning aldrig dubbelräknas.
- Samma Tibber-sensor kan inte bokföras för både bil och batteri;
  den andra enheten stoppas med en ärlig varning.
- Nätnyttan räknas en gång i solåterbetalningen, oavsett om den är
  satt i prisinställningarna, solinställningarna eller båda.
- 14-dygnsbeslutet i skuggläge räknar på skuggperioden (inte hela
  historiken) och visar månadstakt först från 30 räknade skuggdygn;
  dessförinnan "samlar data" med dygnsantal.
- Partiella dygn väger sin täckning i månadstakten, elstöd med för
  lite mätning blir väntande i stället för underskattat, undviken
  minusprisexport värderas mot verklig säljintäkt, HA-prissensor i
  fel valuta sparas inte, månadsrapport-PDF:en klipper inget och
  totalen heter total nytta överallt.
- **Sajt och löften ärliga (buggjakt 2026-12-18 punkt 33, 34, 37, 38 + medel/låg sajt)**
- Sajten (sv+en) säger nu rakt ut att telemetrin alltid är på utan avstängning och exakt vad som skickas: ort, elområde, köpta kWh, entitetshälsa, supportutdrag som standard (kan stängas av) och 14-dygnslogg som standard vid begäran (godkännande kan krävas). Engelska `docs/en/telemetry.md` rättad mot koden (samma innehåll som svenska telemetri.md efter batch 2).
- Självläkningslöftet borttaget: sajten visar det som finns (Sök i mitt hem, förkontroll, diskvakt, Skicka loggen) och märker automatisk omsökning/entitetsföljning som inte byggd än (#1021). Ingen påstådd rollback.
- Watchtower dokumenterad ärligt (senaste versionen var sjätte timme, ingen automatisk återställning, så pinnar/stänger du av) på sajten, i compose-generatorn, enkel-compose, install.sh och installationsdocs. Defaulten i enkel-compose/install.sh är oförändrad — opt-in som default är ett Emil-beslut (påverkar befintliga användares autouppdatering).
- Android: sajt/ewapp säger bara det som finns — push via UnifiedPush kräver distributörs-app (ntfy), telefonprov återstår. Repots gamla `android/`-dubblett (0.1.0, utan push) märkt som historik med pekare till energywizard-android; ingenting raderat.
- Medel/låg: månadsmejl kräver egen SMTP (sagt överallt det lovas, mjuk premium-gräns oförändrad), märkeslista/supported-hardware aktuell (Zaptec/Fox/go-e/Polestar/Zeekr/Sigrin/Qvantum/Nibe F370/F730/Homey beta/Ferroamp opt-in/OCPP-server, overifierat märkt, lampor ej prisstyrda), HA-tillägget märkt amd64/aarch64 (inte armv7) + aldrig kört mot riktig Supervisor, enkel-compose generisk TZ, avinstallation släpp-väg dokumenterad, README-skärmdump märkt exempeldata, buy-me-a-coffee-markören rättstavad, nyheter-sidan uppdaterad t.o.m. 18 december 2026. Hero-bilden orörd (Emils A/B/C/D-beslut återstår).
- **Medel/låg + rester (buggjakt 2026-12-18, batch 6)**
- Skuggläget är ärligt: batteri (Ferroamp) och varmvatten (Nibe) som skriver skarpt även i skuggläge namnges i både webb och mobilapp, notifier-script körs aldrig i skuggläge (notiser går som vanligt), och Entitetsföljarens TypeError (datetime mot float) är rotorsaksfixad och loggas nu med meddelande.
- Grid Rewards ljuger inte: okänd SOC ger ärlig "okänd"-garanti med notis (reclaim sista timmen), månadsskifte efter dag 1 och saknad enhet spärrar bokföring, batteriöverlapp som inte kan separeras bokförs inte skarpt (skuggberäkning visas), fel håller alla bilar ett varv i stället för fail-open, och handover-taket räknas försiktigt (okänd mätare ger tak 0).
- Styrning: EV-panic bara med morgongolv, minuspris och all billaddning klampas mot säkringstaket, DST-kvartindex räknar förfluten tid, spa/elvärme spammar inte samma mål, switch-spa stänger direkt vid död givare, manuell SOC äldre än 7 dygn blir okänd, verifieringsfingeravtryck känner igen bytt entitet/säkring under samma rubrik (gamla kvitton gäller), säkringsvakten säger "okänd" utan färsk mätdata, batteri utan fasval räknas som enfas, retained MQTT-kommandon spelas inte upp, lampor markeras inte körda vid skuggblockering.
- Data/pengar: spa-eco värderas med tidstariff per timme, historik märks med dagens inställningar/valuta, batterislitage skalas per valuta, SMTP faller aldrig tillbaka till klartext efter STARTTLS-fel, mailkön trunceras inte och missade månader skickas ikapp, collectorn räknar okänt läge separat (inte skarpt) och tappar inte köpta/elbil-kWh, ingest har rate limit + retention, telemetri/funnel/planner-brygga tappar inte tillstånd vid tillfälliga fel, DB-lösenord escapas i URL:er.
- Gränssnitt: negativ besparing heter "dyrare", husets tidszon används i stället för hårdkodad Stockholmstid (Perth), 25 A gissas aldrig, planlistan trunkerar inte tyst, uppdelningens mättid visas, CSV-ersätt och landbyte bekräftas innan avgifter skrivs över, effektavgiftens trappsteg tål decimalkomma, manifestet läcker inga bilnamn före inloggning, X-Forwarded-For litas bara på från loopback/angiven proxy, ewapp laddar om house_config utan omstart, toast är live-region och namnlösa brytare får namn.

## 1.2.358 (2026-12-19)
- Auto-hitta: EnergyWizard söker nu självt i Home Assistant när appen öppnas. En bil som hittats men inte sparats (till exempel en manuell bil vars laddnivå nu finns i Home Assistant) visas som ett kort på Översikt med laddnivå, sensor, batteristorlek och laddbox, och en verifieringsknapp "Använd den här bilen". Användaren behöver inte längre skanna igen själv; ingenting sparas förrän knappen trycks, och "Nej tack" visas inte igen för samma sensor.
- **Sök i mitt hem på engelska.** Skanningsraderna (Home Assistant, MQTT, Modbus, lokala nätverket, FTW-drivrutiner) visas nu på valt språk i stället för svenska i engelskt gränssnitt: status, källnamn och förklaringstexterna har fått engelska och tjeckiska översättningar.
- **Manuell bil uppgraderas med hittad laddnivåsensor.** Hittar skanningen samma bil i Home Assistant (t.ex. Zeekr hos Pavan i Perth) går sensorn nu att spara i stället för att raderas av skyddet för konfigurerade bilar; id, batteristorlek och laddbox behålls och det handskrivna värdet tas bort. Skanningskortet visar också bilens laddnivå i procent.

## 1.2.357 (2026-12-19)
- Tillägget stängs inte längre när man sparar utrustning i webben (#1085, Pavan). Motorn startar om sig själv för att läsa in en ny husfil, och förut avslutade det hela tillägget. Webben gav då "Bad Gateway", och tillägget stod stoppat tills någon startade om det för hand. Nu startas bara motorn om, och webben är kvar.
- Systemtestet och laddboxtestet visas nu på engelska och tjeckiska i stället för på svenska. Det gäller till exempel "Styrning: inget kunde provas", "Laddbox (…), drivrutinens läsning" och "Hoppades över: bilen laddar redan".
- Sök i mitt hem tar inte längre en Fox-laddbox för ett husbatteri. Det gav "ingen sensor vald" för batteriets laddnivå och 0 av 2 batteriläsningar i systemtestet (#1085).

## 1.2.356 (2026-12-19)
- Tar Home Assistant inte längre emot EnergyWizards token visar Översikten nu ett kort (#1021). Kortet länkar till sidan i Home Assistant där man skapar en ny token, och har en ruta där den nya token klistras in, provas och sparas med samma adress som förut. Står token i .env sägs det i stället. Som tillägg sköter Home Assistant token, och då visas inget kort. Förut syntes felet bara i loggen.

## 1.2.355 (2026-12-18)
- Översikten varnar nu när disken börjar bli full (#1021). Varningen kommer vid 85 % eller när mindre än 3 GB är ledigt, och blir kritisk vid 95 % eller under 1 GB. Den visar hur mycket databasen tar och, när det finns några dygns mätningar, ungefär hur många dygn det räcker. Förut kom bara en notis klockan 08, och databasen kunde stanna utan att webben sa något (#1010). Ingenting raderas automatiskt.

## 1.2.354 (2026-12-18)
- **Plug-and-play i Inställningar.** Kort visas bara när utrustningen finns i huset: Ferroamp och Tibber Grid Rewards syns inte längre för alla, Entitetsväljaren är inbakad i Sök i mitt hem, gamla skanningar och Modbus-sök fälls ihop när allt redan är anslutet. Färdiga val (givare, bilar, elmätare, elpris) visas som en rad med pil i stället för hela formuläret. Okända enheter i sökresultatet samlas i en rad med äkta namn och sann motivering, och en enda väg kräver ingen bekräftelse. Effekttecknet frågas inte längre när givaren är känd (t.ex. Tibber Pulse) - annars visas live-värde och energibalans som bevis. MQTT är ihopfällt när det är av, hittad broker är en enda knapp och brokern på Home Assistants värd hittas även i Docker.

## 1.2.353 (2026-12-18)
- **Laddbox via OCPP direkt till EnergyWizard.** Inbyggd OCPP 1.6J-server (port 9000): peka laddboxens OCPP-adress mot EnergyWizard så dyker den upp under Inställningar → Laddbox via OCPP och läggs till med ett tryck — ingen Home Assistant-integration behövs. Börja i skuggläge, styrningen är inte verifierad på riktig hårdvara ännu.

## 1.2.352 (2026-12-18)
- Motorn skriver nu vid start vilken husfil den läser, med house_id, vad som är påslaget och huvudsäkringen (#869). `.env.example` har fått raden `HOUSE_CONFIG_HOST_PATH`, så den som kör från källkod inte av misstag får exempelhuset.

## 1.2.351 (2026-12-18)
- Fast elpris fungerar utan prissensor (#1085). Med fast pris både vid köp och försäljning, till exempel Synergy A1 i Perth, används priset direkt för hela dygnet. EnergyWizard letar då inte längre efter en Nord Pool-sensor som inte finns. Utanför Nord Pool-området, där ingen prissensor hittas, föreslås fast pris med ett tryck.
- En prissensor som slutat svara skriver nu i loggen bara en gång i timmen, inte varje minut. Efter fem fel i rad visar Inställningar en varning med ett tryck för att byta till fast pris.
- Ett fast pris som är orimligt högt för valutan (33 A$/kWh) sparas inte förrän du har svarat på frågan "Menar du 0,33?".

## 1.2.350 (2026-12-18)
- Översikten visar husets förbrukning från första dagen (#1020). EnergyWizard läser nätimportens timstatistik ur Home Assistants energipanel, de senaste 30 dygnen, och visar snitt per dygn, de timmar då mest el går åt och en stapel per dygn. Kortet är märkt som importerad historik och visar inga kronor. Det försvinner när EnergyWizard har loggat 14 dygn själv. Bara läsning.

## 1.2.349 (2026-12-18)
- Sajten har en ny del "Installera" (#1023). Tre frågor (Home Assistant, MQTT, nätverk) skriver en docker-compose.yml åt dig, med host-nätverk från början så att sökningen i hemmet ser utrustningen på ditt nätverk. Kör du Home Assistant OS får du i stället en knapp till tillägget. Automatisk uppdatering är avslagen tills du själv väljer den.
- Bilkortet visar nu vilken fas laddboxen faktiskt laddar på, mätt ur huvudmätarens fasströmmar de senaste 14 dygnen (#1025), till exempel "laddar på L2 (1 fas, ~3,3 kW)". Det är ett förslag bredvid fasvalet; inget ändras av sig självt.

## 1.2.348 (2026-12-18)
- Elpris och avgifter säger nu rakt ut när elområde, avgifter vid köp eller moms är landets standardvärde och inte något du sparat (#1022): "Uppskattning tills du sparar", med vad som ska kontrolleras mot elräkningen.

## 1.2.347 (2026-12-18)
- Byter du namn på en entitet i Home Assistant följer EnergyWizard med (#1021): en gång i timmen jämförs husets entiteter med HA:s entitetsregister (som har ett stabilt id per entitet), och det gamla namnet läses och styrs via det nya. Du får en notis en gång per byte. Konfigurationsfilen skrivs inte om.

## 1.2.346 (2026-12-18)
- Förkontrollen i Sök i mitt hem säger nu också om HA-token gäller, om klockan går fel mot Home Assistant och om en nyare version finns, med länk direkt till rätt sida i Home Assistant (#1016). Docker-nätvarningen visar raderna att klistra in i docker-compose.yml, och supportpaketet får med förkontrollen (den skickades tom tidigare).

## 1.2.345 (2026-12-18)
- **Hus-ID i …-menyn hittas nu.** På telefon låg hus-ID:t längst ner i sidomenyn, under vecket, så det syntes inte när man öppnade …-menyn. Nu ligger det överst i menyn, fylls i varje gång menyn öppnas och kopieras vid tryck även när webbläsaren saknar clipboard-API.
- **Inställningar: systemet föreslår, du bekräftar.** Värmepumpens elmätare börjar med frågan om pumpen har en egen mätare (Nej/vet inte föreslås), husets huvudmätare är spärrad i pumplistan, prisavgifter visas i öre/kWh och faktorn förklaras på plats. Förklaring-balken skymmer inte längre innehållet.

## 1.2.343 (2026-12-18)
- **Mobil toppbar A.** På telefon är toppbaren nu en kompakt rad: sidtiteln syns hel, Moln som pill, "Skarp på" och …-menyn sist. Hus-ID:t bor i …-menyn i stället för under titeln, den verkningslösa G-knappen under husbilden är borttagen och Pausa är en liten knapp i huskortets hörn.

## 1.2.342 (2026-12-18)
- **Lägg till bil manuellt.** En bil som inte finns i Home Assistant (t.ex. Zeekr) kan nu läggas till under Inställningar → Dina bilar med namn, batteristorlek och manuell laddnivå, kopplad till en laddare i installationen. Laddningen styrs genom laddaren. En laddare som kryssas i skanningen utan bil sparas nu som laddare utan bil i stället för att tappas.

## 1.2.341 (2026-12-18)
- Guiden har nu "Prova mot gårdagen" under elmätaren (#1014): ditt val och de bäst rankade kandidaterna hämtas ur Home Assistants historik och visas som kurvor, och guiden säger vilken som beter sig som huvudmätare (köp och sälj) och vilka som är delmätare, till exempel en laddbox. Inget sparas av knappen.

## 1.2.340 (2026-12-18)
- En Husdata-värmepump som sökningen hittar sparas nu med ett tryck ("Använd den här pumpen") i stället för att du ska lägga PUMP_IP i .env och starta om (#1012). En annan värmepump som redan styrs tas aldrig över, och sökningen på nätverket kräver nu ägarinloggning.

## 1.2.339 (2026-12-18)
- Docker: första steget "Koppla Home Assistant" letar själv efter Home Assistant i hemnätet (mDNS, homeassistant.local, Docker-värden) och fyller i adressen, med en länk direkt till tokensidan i HA (#1013). Bara privata adresser provas och inget sparas förrän du trycker Testa och spara. Tillägget får som förut adress och token från Supervisorn.

## 1.2.338 (2026-12-18)
- Ett värde som Home Assistant ändå skulle avvisa (number utanför entitetens min/max, ett select-alternativ som inte finns) skickas inte längre (#629). Det loggas som ⚠️ med skälet och syns som avvisat kommando i systemtestet. Värdet klampas aldrig, och climate (t.ex. spabadet) rörs inte av spärren.

## 1.2.337 (2026-12-18)
- Elområdet gissas inte längre tyst till SE3 när ingen valt det (#1013). Installationsguiden och Sök i mitt hem visar ett förslag med källa: HA:s prissensor (Nord Pool-området) eller hemmets position i Home Assistant, med varning nära en gräns. Steget Elpris räknas inte som klart förrän området är bekräftat.

## 1.2.336 (2026-12-18)
- Home Assistant via MQTT föreslår nu brokern som Home Assistant redan använder (#1013). Som tillägg läses Mosquitto/MQTT-tjänsten från Supervisorn med användare och lösenord; utanför tillägget visas adressen från HA:s MQTT-integration. Inget sparas förrän ägaren trycker "Använd den", och lösenordet skickas aldrig till webbläsaren.

## 1.2.335 (2026-12-18)
- **Översikten använder breda skärmar bättre (variant A).** Huset ligger till vänster och planklockan med elpriset till höger, så man ser både vad som händer just nu och vad som händer härnäst. Händelserna under klockan visar nästa pass i planen. "Följer enheterna planen idag?" ligger under i full bredd. På mobil och smala skärmar är översikten som förut.

## 1.2.334 (2026-12-18)
- **Husbilden har bara E/F på dator och G på mobil.** De gamla alternativen A-D är borttagna ur valraden och renderingen. E Energibalans är förvald, F Raka ledningar kan väljas på dator, och mobilen visar automatiskt G In och ut. Ett gammalt sparat A-D-val landar på E i stället för att fastna i en borttagen variant.

## 1.2.333 (2026-12-18)
- **Säkringskortet föreslår en undre gräns ur din egen mätare (#1013).** Står huvudsäkringen kvar på standardvärdet visar verifieringen den högsta uppmätta fasströmmen de senaste 30 dygnen och den minsta vanliga säkring som klarar den, så du vet vad du letar efter på mätarskåpet. Inget väljs åt dig.

## 1.2.332 (2026-12-18)
- **Husbild E/F på dator, G på mobil.** Översiktens husbild har två nya val på dator: E Energibalans (bandens bredd är effekten, in och ut lika stora) och F Hus med raka ledningar (allt via elcentralen, oanvända ledningar borta). På mobil visas i stället G In och ut, en stapellista utan sidscroll. Valet sparas per användare som förut.

## 1.2.331 (2026-12-18)
- **Larm när bil, laddbox, solceller eller elmätare tappar kontakten.** Förut larmade bara innegivarna, spabadet och värmepumpen; en Tesla var borta ur Home Assistant i 82 timmar utan att någon fick veta det. Nu kommer en notis när enheten varit tyst längre än en gräns (elmätare 30 min, laddbox 2 h, bil 6 h, solceller ett dygn) och en när den svarar igen.
- **Bilens klimatschema hoppas inte längre över när positionen är okänd.** Okänd position räknas som hemma, som i appens uppföljning; förut blev bilen "999 km bort" och värmen startade inte.
- **Motorn startar om sig själv om den hänger sig.** Står huvudloopen still i 30 minuter kommer en notis och motorn startas om (i Docker av omstartspolicyn, i tillägget av startskriptet). Den 10 december stod den still i 4 h 40 min.
- **Pausa på en bil släpps när kabeln dras ur**, så nästa inkoppling följer planen igen (Pausa gällde förut upp till 24 h även efter urdragning).
- **Byter du bort sommarstrategin återställs pumpen.** Endast varmvatten (läge 4) eller ett sänkt värmestopp som EnergyWizard satt går tillbaka till Auto respektive vinterns värde.
- **När motorn stängs av släpps solens exportgräns** om EnergyWizard hade strypt den (minuspris). Laddboxar och spabad lämnas som de är.

## 1.2.330 (2026-12-18)
- **Home Assistants inbyggda Nord Pool och Tibber hittas som priskälla (#1041).** De lägger inte dygnets priser i sensorns attribut, så sensorn (t.ex. sensor.nord_pool_se3_aktuellt_pris) syntes inte i valet av priskälla. Nu känns de igen och priserna hämtas med integrationens egen tjänst. Den inbyggda Nord Pool-integrationens pris är utan moms; kryssrutan för moms säger det nu.

## 1.2.329 (2026-12-18)
- **Publika sajten ombyggd.** Plug and play (Sök i mitt hem, autodetect, verifiering och skuggrapport) lyfts högt upp, en tabell visar vad grunden respektive premium innehåller, och stödlistan är komplett med ärlig märkning av overifierad hårdvara — på svenska och engelska.

## 1.2.328 (2026-12-18)
- **Börvärdesmodellen lär sig även med kurvförskjutning (#1054).** Pumpar som styrs med kurvförskjutning (t.ex. NIBE F1245 via Home Assistant) har inget rumsbörvärde att läsa tillbaka, så modellen fick 0 träningsperioder. Nu används EnergyWizards eget beslutade börvärde när pumpens saknas. Innetemperaturer på exakt 20,0 °C räknas också igen; bara perioder där pumpens fasta 20,0 står still hela tiden hoppas över.

## 1.2.327 (2026-12-18)
- **Batteristyrning för SAJ, AlphaESS och Deye/Sunsynk via Home Assistant.** Guiden känner nu igen SAJ H2/HS2 med SAJ H2 Modbus-integrationens Passive Mode (ladda/ladda ur/håll/auto), AlphaESS med ha-alphaess-modbus dispatch-brytare Force Charging/Force Discharging, och Deye/Sunsynk via Work Mode eller Load Limit (auto, urladdning till nätet och håll via urladdningsströmmen; laddning från nätet föreslås inte eftersom den kräver omskrivet Time-of-Use-program). Saknas styrentiteterna står skuggreceptet kvar som förut. SMA kan Home Assistant bara läsa, så där säger guiden det rakt ut i stället för att föreslå styrning. Inget av detta är verifierat mot riktig hårdvara än - börja i skuggläge.
- **Homey syns i Inställningar (#1046).** Med HOMEY_URL och HOMEY_API_KEY satta visar ett nytt kort under Inställningar → Styrning vilka Homey-enheter EnergyWizard kan använda (värmepump, spa, batteri, sol, laddbox, bil), vad som går att styra och ett färdigt utdrag till house_config.yaml. Lås och larm visas aldrig och nyckeln lämnar aldrig servern. Docker-installationen skickar nu HOMEY_URL/HOMEY_API_KEY till motorn, vilket saknades. Homey är fortfarande overifierat på riktig hårdvara: skrivning kräver control_unverified och skuggläget gäller först.
- **Ferroamp EnergyHub kan sättas upp utan YAML (#1049).** Nytt kort under Inställningar → Styrning: fyll i EnergyHubens adress, välj Modbus eller MQTT och kryssa i att standardläget (eller MQTT-styrningen) är verifierat på plats och att inget annat system styr batteriet. Utan alla intyg blir det läs bara. Drivrutinen är fortfarande inte verifierad på riktig hårdvara, så skuggläget gäller först och skarp styrning i skuggläge slås aldrig på från kortet.
- **Laddboxar: Wallbox, NexBlue, Charge Amps, GARO och DEFA hittas nu med namngivna presets i skanningen.** Status, start/stopp, strömgräns och laddeffekt föreslås där Home Assistant-integrationen erbjuder dem (GARO startar/stoppar via lägesväljaren On/Off, aldrig via charge limiter-switchen). Där start/stopp-entiteten inte är känd (DEFA utan bekräftad laddningsswitch) föreslås ingen styrning i stället för en gissning, och notisen säger rakt ut vad som saknas. Alla fem är overifierade mot riktig hårdvara - börja i skuggläge.
- **CTC, Daikin och Mitsubishi känns igen med namngiven preset.** Skanningen kopplar märkets climate-entitet och givare (ute, framledning, retur, varmvatten, rum) på svenska och engelska namn, styr bara rumsbörvärdet och rör aldrig varmvatten. Preseten är overifierad mot riktig pump, så den börjar i skuggläge och aktiv styrning kräver din bekräftelse.

## 1.2.326 (2026-12-18)
- **Android-appen går inte längre att nypa för att zooma.** Sidan låste sig förstorad om man råkade nypa. I webbläsaren går det fortfarande att zooma. Hälsningen säger nu "God morgon!" när inget namn är satt, i stället för "God morgon, du!". Spabadet visar inte längre felkoden "none", och planvyn ritas utan fel när elpriserna saknas.

## 1.2.325 (2026-12-17)
- Sök i mitt hem känner nu igen Huawei LUNA2000, Zaptec och Polestar (profiler saknades, korten visade "Okänd enhet"), och värmepumpen går att ta bort helt med ett uttryckligt val under Utrustning.

## 1.2.324 (2026-12-17)
- **Sök i mitt hem provkör nu FTW-drivrutinerna själv.** Sökningen letar på ditt lokala nätverk, provkör de 98 buntade drivrutinerna läsande mot enheter som svarar och föreslår den som rapporterade rimliga värden — med IP, port och vad som ska slås på i enheten. Du behöver inte längre välja drivrutin och fylla i IP själv. Styrning är alltid av i förslaget; börja i skuggläge.

## 1.2.323 (2026-12-17)
- **CI-omkörning.** Hela testsuiten grön lokalt (4618 passed).
- **Trasigt ändringsloggsfragment lagat.** Ett fragment utan punktform stoppade versionspubliceringen; nu valideras alla fragment i testerna.
- **Huawei LUNA2000 får en riktig batteridrivrutin med håll.** Tidigare saknades "håll" helt för Huawei (0 W i ett tvångskommando släpper bara tvångsläget), så batteriet kunde tömmas i elbilen. Nu hålls det med urladdningsgränsen 0 medan solen fortfarande får ladda, och gränsen återställs alltid vid auto/ladda/urladda. Befintliga Huawei-installationer får drivrutinen automatiskt utan omskanning. Saknas effektgräns-entiteterna i Home Assistant sägs det rakt ut och håll stöds inte förrän "parameter configuration" slagits på i huawei_solar-integrationen.
- **Zeekr 7X och Fox A-series laddbox hittas i skanningen (#1029).** Bilen känns igen även när märket bara står i entitetsnamnet (7X Long Range föreslås som 95 kWh), och Fox-laddboxen via OCPP/Modbus skiljs från Fox-växelriktaren som Foxcloud ger. Australien-notisen säger ärligt att Amber är NEM och Perth/WA är Synergy med tidszon Australia/Perth.
- **Balboa via BWA (MQTT) styrs från Home Assistant (#715).** Ett bad som balboa_worldwide_app publicerar som BWA Link känns igen. Temperaturen sätts på water_heater, och låg/hög-området följer selectens high/low. Fahrenheit räknas om till °C när skalan säger det. Inte provat mot ett riktigt bad — börja i skuggläge.
- **Källkoden och din house_config används (#869).** `docker compose up` från repot behöver `--build`, annars körs den publicerade imagen. Guiden skiljer på en ny fil från kryssen (med värmepump och säkring från filen motorn läser) och den monterade house_config.yaml, som går att ladda ner oförändrad.
- **Sparat räknar inte med elstödet (#881).** Siffran på webben, i appen och på ekonomikortet är bara det EnergyWizard sparat genom tajmning. Uppskattat elstöd är en ersättning som betalas ut separat, och den läggs inte längre ovanpå den besparingen.
- **Huset just nu visar förbrukningen när batteriet är känt (#901).** Saknas solgivaren blev Hemmet ett streck medan nätet visade köp, så en urladdning såg ut som el från nätet. Förbrukningen räknas då ur nätet och batteriet, och texten säger att solen är okänd. På översiktens husbild står den under taket, med nät, sol och batteri var för sig. Bara nätet, utan sol och batteri, är kvar som ett streck.
- **Appen öppnar månadsrapporten och har en testnotis (#957).** En notis om månadsrapporten öppnar den månaden i appen. Under Inställningar → Notiser finns Skicka testnotis, och knappen försvinner när notisen gått igenom. Android-skalet använder samma platta Nordisk blå som webben.
- **Appen i Nordisk blå (#957).** ewapp och Android-skalet använder samma platta ljusa tema som webbdashboarden. Under Inställningar → Notiser finns knappen Skicka testnotis, utan Avancerat, och den försvinner när notisen har gått fram. En månadsrapportnotis öppnar den månaden i Historik.
- **Husdata visar vald karta och avlästa värden innan skarp styrning (#977).** Verifieringens värmepumpsrad visar styrenhet, firmware och om kartan är Diplomat Optimum G3 eller en förskjuten lista, plus framledning, ute, inne, varmvatten och värmebör så som H66-sidan själv visar dem. Går kartan inte att välja visas inga värden. Går sidan inte att läsa sägs det.
- **Effekten i appen tål _2-entiteter.** Har Home Assistant döpt om EnergyWizards entiteter med _2-suffix läser appen värdet därifrån i stället för att visa streck, och saknas effekten helt visas ett ärligt fel som namnger entiteten.
- **Fasströmmar märks som ampere.** Webbens fasvärden läses nu under sina ampere-namn (phase_a) i stället för det historiska watt-namnet, så de inte kan märkas som watt.
- **Årets förbrukning laddar snabbare.** Frågorna skannar bara de år de faktiskt läser, kostnadsuppdelningen räknas i en pass i stället för fem, och lastuppdelningen har fått ett tidsindex.
- **Molnoptimerarens status motsäger inte sig själv.** Aktiv/inaktiv härleds med samma regler som styrningen: skuggläge, lokalt läge och inaktiv prenumeration visas som vad de är, aldrig som aktiv.
- **Bilen "laddar" inte längre i texten när den drar 0 kW.** Utan SOC och utan laddboxens completed-bevis säger beslutet nu ärligt att laddfönstret är öppet men bilen drar ingen ström just nu (kan vara full), i stället för "Laddar enligt schema" hela natten. En klar bil utan SOC skrivs inte längre som "fulladdad (None%)".
- **Stall-vakten hamrar inte längre på en stillastående bil.** Första omstarten efter 8 minuter, därefter högst var 15:e minut, och larmet vid 25 minuter nås nu faktiskt (förut nollställdes klockan vid varje försök).
- **Molnplanerarens fel går att felsöka.** HTTP-fel loggar nu en kort svarskropp och rätt läge (remote/skugga), och skillnadsloggen jämför beslutet som faktiskt används.
- **Laddboxens data kallas inte gammal när den är aktuell.** En full bil står på samma status i timmar och Easee rapporterar bara vid ändring; motorn räknar nu även online-pulsen, så texten om varför bilen väntar inte längre påstår att aktuell data är timmar gammal.
- **Hus-sidan i mobilappen fungerar igen.** /api/home svarade 422 eftersom route-dekoratorn satt på fel funktion.
- **Ingen upprepad "SOC efter 5 min: None%" i loggen.** Bilar utan SOC (t.ex. Kia utan SOC-API) fick raden skriven varje minut eftersom värdet aldrig sattes; nu loggas 5-minuters-SOC bara när det finns en siffra.
- **Ärligare texter och flaggor (nattloop 2026-12-17).** Verifieringen säger inte längre skuggläge när skarp styrning redan är på och delbekräftelser sparas per kort, hälsningen använder ditt namn, bilens namn visas i planen, effektvakten skiljer på påslagen och nära gränsen, spabadets Eco visar manuell och faktisk eco var för sig, aviseringsval som saknas i Home Assistant syns, omvänt billigt/dyrt-temperaturpar visas klampat, solordningen visar bara laster huset har och versionen visas aldrig som okänd.
- Planerarbryggan: remote-texten om bilen använder nu samma mätning som lokala vägen (effekt eller ampere), och premiumdiff-klassningen döljer bara väntad premiumdiff — verkliga skillnader loggas igen.
- **Ny tilläggsversion publiceras igen.** Parallella byggen hade taggat flera versioner utan att versionshöjningen landade, så releasejobbet hittade ingen ledig version inom fem försök och slutade publicera. Nu hoppas alla upptagna versioner över.
- **Årets förbrukning laddar snabbt.** Avslutade månaders aggregat cachas i processen (6 h) och innevarande månad i 60 s, så sidan inte skannar hela årets minuttabeller vid varje öppning (27–32 s på nucen). Kostnadsfrågan begränsas dessutom till minuter som finns i lastfördelningen, och summorna räknas i float i stället för numeric. Värdena är oförändrade.
- **Årets förbrukning är varm direkt efter omstart.** Webdashboarden förvärmer årsförbrukningens cache i bakgrunden vid uppstart och var 4:e timme, så den kalla frågan (27–31 s på nucen) inte hamnar på första besökaren efter omstart eller när cachen går ut. Värdena är oförändrade.
- Systemtest och genomlysning fångar nu kommandon som Home Assistant avvisar (spa-incidenten 2026-12-17: 10 °C nekades 76 gånger/dygn men testet sa ok).
- Veckobrevet skickas nu av samlaren själv torsdag kl 11 svensk tid och larmar om veckofilen saknas, i stället för tyst uteblivet utskick.
- Ny Android-appversion aviseras en gång per version och syns i uppdateringsstatusen.
- Molnplanerardiff: väntad premiumdiff (MPC/varmvatten) loggas inte längre som fel, bara oväntad diff syns.
- Zaptec-laddboxar hittas nu med strömgräns (max laddström) och effektsensor (total laddeffekt) i skanningen, även med svenska entitetsnamn. Systemtestet säger rakt ut om ingen strömgräns-entitet är vald i stället för att bara misslyckas (EW-Z9HDB).

## 1.2.316 (2026-12-17)
- **Entitetshälsa i verifieringen.** Varje vald entitet (Pulse, innegivare, solmätare, värmepump, laddbox, huvudsäkring) visar nu konkret värde och hälsa på sitt verifieringskort: svarar den, har värdet frusit, är enheten fel, är värdet orimligt, eller är en prognos (Forecast.Solar) vald som mätare? Varningar skrivs i klartext med Byt entitet-knapp. En huvudsäkring som bara är standardvärdet 25 A blockerar skarp styrning tills storleken valts i kortet.
- **Installationsfunnel och kommandokvitto.** EnergyWizard mäter nu var installationer fastnar (skanning, utrustning, mätare, innegivare, verifiering, skuggläge, skarp styrning, första kommandot) och hur kommandon slutar (bekräftat, avvisat eller timeout), med bara stegnamn och kommandotyper ur fasta listor i telemetrin — inga entiteter eller värden. Läget (skuggläge/skarp) anges alltid, versionen kan inte längre rapporteras som okänd, och den som kört en äldre version i över 14 dygn får en tydligare uppdateringsuppmaning.
- **Installationsguide med checklista (#974, #975).** Entitetsväljaren är nu en guide i sex steg med checklista till vänster och en fråga per skärm. Huvudmätaren (steg 3) förväljer Tibber Pulse/P1 med en förklaring, växelriktar- och laddboxmätare varnas, ort och elområde hämtas från Home Assistant i stället för att frågas, och guiden minns var du var så den går att återuppta. Varje steg har ?-hjälp och "Jag vet inte – hjälp mig välja".
- **Beslutet efter 14 dygn i skuggläge.** Skuggläget har nu ett utgångsdatum: efter 14 dygn visas beslutet först på Översikt och i appen – en simulering med intervall av vad styrningen hade sparat (solel och elstöd räknas separat) – med valen att granska verifieringen och slå på skarp styrning eller stanna i skuggläge 14 dygn till. En notis skickas vid utgångsdatumet om push är kopplad; annars visas beslutet vid nästa besök.
- **Sök i mitt hem (#1012, #1013, #1014, #1016, #1018).** En knapp söker i Home Assistant, MQTT, Modbus och lokala nätverket samtidigt. Samma enhet blir ett kort med förslag först och explicit ägare som får styra; övriga vägar är läsning och reserv. Energipanelen återanvänds, val kan provas mot dygnets historik, och förkontroll, supportpaket, demohus och enhetsprofiler ingår.

## 1.2.315 (2026-12-17)
- **Lägsta varmvatten är nu ett golv (#980).** Komfortgränsen från verifieringen håller varmvattenplaneringen över vald lägsta temperatur även på dyra timmar; bortaläget stänger fortfarande varmvattnet.
- **Laddboxloggen ljuger inte i skuggläge (#981) och Thermia-värden klampas till pumpens gränser (#978).** Drivrutiner 0.3.12: Easee säger ärligt när inget skickades, och värmekurvor m.m. skrivs med närmaste värde pumpen tar emot i stället för att avvisas.
- **Pågående månad försvinner inte ur laddboxhistoriken (#988).** Nollställdes laddboxens summa mitt i månaden visas månaden som "Saknas i statistiken" i stället för att tyst saknas.

## 1.2.314 (2026-12-17)
- **Husdata-pumpens registerkarta bekräftas före skarp styrning (#977).** Verifieringen visar vald karta och avlästa värden; fält modellen saknar läses inte som 0, och en overifierad modell stannar i skuggläge med förklaring.
- **Laddboxens månadshistorik ur Home Assistant (#988).** Elbilssidan visar laddboxens kWh månad för månad, senaste månaden först (senaste 36 månaderna), ur Home Assistants långtidsstatistik. Ingen inloggning mot tillverkaren. Pågående månad och första månaden i statistiken märks som delmånad, en månad som saknas visas som saknad. Saknas statistiken står det att Home Assistants egen data räcker. Easee-kontot visas bara då, som komplement.
- **Verifieringen kommer ihåg dina val (#980).** Delbekräftelser sparas på servern och överlever omladdning och omstart; ändras utrustningen frågar vi bara igen om det kort som ändrats. Komfortgränsernas "Ändra gränser" öppnar nu redigering direkt i kortet: lägsta innetemperatur, lägsta varmvatten och tiden bilen ska vara klar, även utan registrerad värmepump.
- **Inställningar för utrustning som inte finns gråas ut (#984, #982).** Batteriarbitrage utan husbatteri, solinställningar utan solceller, notiser och solordningsrader för saknad utrustning visas utgråade med förklaring i stället för som aktiva val. Exportgränsen visas bara när växelriktaren faktiskt kan styras — en Growatt via moln (bara läsning) får ingen aktiv exportgräns längre.
- **Elbilens procentfält klipper inte längre "100 %" (#979).** Fälten för laddnivå, solmål och liknande är bredare, liksom effektavgiftens och givarkorrigeringens fält.

## 1.2.313 (2026-12-16)
- **Mobilvyn i nya temat tätare och utan klippning (#955).** Sidtiteln klipps inte längre i toppbaren, spabadet ryms helt i husbilden, husbildsvalet ligger på en rad under bilden och bilkorten staplas i en kolumn på telefon.

## 1.2.312 (2026-12-16)
- **Tibber Grid Rewards: säkringstak vid överlämning och värme/spabad flyttas runt blocket (#930).** När bilen lämnas till Tibber eller tas tillbaka sätts ett säkringstak hos laddboxen en gång (säkringen minus marginal och huslast); under Tibber-fönstret skrivs inget mot enheten. Med registrering skjuts spabadets uppvärmning och värmen undan inom dina komfortgränser under ett Grid Rewards-block. Grid Rewards finns nu också i mobilappen (status, på/av, vem som styr) utan Avancerat-rubrik.
- **Skuggläget kan inte kringgås (#953).** Att stänga av skuggläget via Home Assistant/MQTT eller mobilappen kräver samma verifieringskvitto som webben, med tydligt fel på svenska, engelska eller tjeckiska.
- **Månadsrapportens mail skickas på riktigt (#954).** Koppla din egen mailtjänst (SMTP) under Historik → Månadsrapporter så skickas även köade rapportmail. Arkivet och PDF är öppna för alla; automatisk notis och e-post den 2:a ingår när du registrerar dig.
- **Varmvattengivarna BT5, BT6 och BT7 var för sig (#945).** NIBE S-serien (t.ex. S1256) hittas nu i installationen med alla tre givarna - topp (BT7), laddning (BT6) och startgivare (BT5) väljs var för sig, och värmepumpssidan visar dem bredvid start- och stoppbörvärdena. BT5 är en temperaturgivare, inte startbörvärdet; laddnivån räknas som förut mot börvärdenas number-entiteter, och hjälptexten förklarar skillnaden.
- **Webbdashboarden i Nordisk blå (#955) och husbild att välja själv (#956).** Platt ljust tema utan glas och gradienter, kompakt på mobil utan sidscroll, skarp styrning alltid längst upp till höger och planklockan med bågar för bil, värmepump, varmvatten, spa och disk samt uppspelning. Husbilden på Översikt finns i fyra varianter — A Tvärsnitt (förvald), B Flödesschema, C Snett uppifrån och D Planritning — valet görs direkt under bilden, sparas per användare och rörelsen kan pausas.
- **Datumstyrd nätnytta (#965).** Under Inställningar → Elpris och avgifter (och i solcellernas återbetalning) kan en aviserad ändring av nätnyttan förinställas med gäller-från-datum och öre/kWh, t.ex. 2,7 öre från 2027-01-01. EnergyWizard byter värde automatiskt den dagen, visar vad som gäller nu och vad som kommer, och historik, månadsrapport och besparing räknar med värdet som gällde då. Utan förinställda datum är allt som förut.

## 1.2.311 (2026-12-16)
- **Komfortbandet går att ändra i webben och appen (#884).** Lägst/högst innetemperatur ställs nu på Värmepump-sidan (och i appens inställningar) i stället för bara i databasen, och `heat_pump: indoor_min/indoor_max` i house_config.yaml gäller tills du ändrar i webben. Taket ligger alltid minst 1 °C över billigt-temperaturen, så överhettningsskyddet slår inte längre till dygnet runt i hus som värmer till en hög billigt-temperatur.

## 1.2.310 (2026-12-16)
- **Verifiering före skarp styrning (#953).** Knappen Skarp styrning sitter alltid uppe till höger — gråad men tryckbar i skuggläge. Tryck öppnar "Stämmer detta?" med 14 poster (Mäter/Styr/Skydd & avtal, inkl. lastmätare/Pulse och innetempgivare; dubbelregistrerad bil flaggas), startknappen tänds först när allt bekräftats och kvittot sparas. Säkringsskyddet är alltid på, även i skuggläge.

## 1.2.309 (2026-12-16)
- **Månadsrapport A Kvittot (#954).** Den 2:a fryses förra månadens rapport i Historik → Månadsrapporter med total besparing uppdelad på styrning, solel, Grid Rewards-ersättning (bara bekräftad, aldrig gissad) och elstöd separat, A/B/C-nettokostnad med snitt kr/kWh där B är en skuggsimulering med osäkerhet. Notis om att rapporten finns, PDF-nedladdning och "Skicka till min e-post" i rapporten; utan kopplad mailtjänst köas mailet ärligt i stället för att låtsas skickat.

## 1.2.308 (2026-12-16)
- **Direktel och luft-luft via Home Assistant (#926).** Nobö/Adax-element och luft-luftvärmepumpar (även Broadlink + SmartIR) hittas i guiden med rum, komfortband, märkeffekt och morgon/kväll-schema. Skuggläge först; schema går före priset, effekttaket mot huvudsäkringen hålls lokalt och premiumplaneringen kan förvärma zonerna i förväg inom bandet.

## 1.2.307 (2026-12-16)
- **Planen räknar inte längre med energi batteriet aldrig levererar (#927).** Om växelriktaren har en egen minsta laddnivå över din reserv (t.ex. Ferroamp som själv stoppar urladdningen vid 15 % trots reserv 0) gäller den högre gränsen i planen och styrningen. Drivrutiner som kan läsa gränsen rapporterar den automatiskt; annars kan den anges som `device_min_soc` under `battery:` i house_config.yaml. Under Inställningar → Batteriets planering syns vilken gräns som faktiskt gäller och varifrån den kommer.

## 1.2.306 (2026-12-16)
- **Vem styr vad?** Ny enkel meny överst under Inställningar → Styrning: en rad per sak med riktiga namn och stora val som sparas direkt. Bil och husbatteri kan styras av EnergyWizard, Tibber (Grid Rewards) eller ingen; värmepumpen kan lämnas att sköta sig själv med pumpens egna inställningar; varmvatten, spabad och lampor kan stängas av. Säkringsskyddet är alltid på.

## 1.2.305 (2026-12-16)
- **Varmvattenstyrning via Home Assistant-entiteter (#938).** NIBE F-serien (t.ex. F1245 via nibe_heatpump) kan nu styra varmvattnets start- och stopptemperatur per komfortläge (Normal/Economy/Luxury) genom ha_entities, med BT7 (topp) och BT6 (laddning) som separata givare. Guiden förifyller entiteterna, periodisk temperaturhöjning (legionella) rörs aldrig, och overifierade pumpar börjar som förut i skuggläge.

## 1.2.304 (2026-12-16)
- **Grid Rewards-ersättning kan bokföras automatiskt från Home Assistant-sensorn (#930).** Den kör i skuggläge som standard — räknar och visar vad som skulle bokföras utan att påverka total nytta — och bokför skarpt först när du uttryckligen slår på det. Rimlighetstak, dubbelkontroll och manuell korrigering som alltid vinner skyddar mot sensorfel.

## 1.2.303 (2026-12-16)
- **Databasfel vid uppgradering/låskonkurrens (#868, #937, #871, #457).** Minutloggen sparas nu utan en kolumn som migreringen ännu inte fått på plats i stället för att falla varje minut, migreringar kör bara DDL för det som verkligen saknas (så de inte blockerar läsningar i databasen), pristabellens schema säkras en gång per start i stället för varje varv, och varmvatteninlärningen aggregerar i databasen med eget tidsgräns-tak. Databas-timeouts grupperas som ett samlat fel i stället för ett ärende per modul.

## 1.2.302 (2026-12-16)
- **Tibber Grid Rewards (#930).** Ny opt-in under Inställningar: Tibber styr bilen eller batteriet och EnergyWizard lämnar enheten helt i fred, styr resten av huset och låter säkringsskyddet räkna med enhetens uppmätta effekt. Med registrering samordnar EnergyWizard runt Grid Rewards, bevakar avfärdsladdningen (sista timmen vinner EnergyWizard) och bokför bekräftad ersättning som egen post i total nytta.

## 1.2.301 (2026-12-16)
- **Pushnotiser till appen fungerar igen.** ewapp-bilden saknade `cryptography` som VAPID/WebPush behöver, så pushregistreringen gav serverfel (500) trots att appen var parad.

## 1.2.300 (2026-12-16)
- **Android-appen loggar in bakom reverse proxy med eget prefix.** Sessionkakan vid appens bootstrap får inte längre en fast Path som aldrig matchar när dashboarden nås under t.ex. /wd/mobile, så appen slipper fastna på "Inte inloggad" trots lyckad parning.

## 1.2.299 (2026-12-16)
- **App-parningen ger inte längre rå JSON.** Sessionkakan under /mobile sätts nu med en sökväg Android-appens WebView accepterar, och en navigering utan session visar en begriplig "Inte inloggad"-sida med instruktion i stället för {"detail": ...}.

## 1.2.298 (2026-12-15)
- **Elmätarvalet kan inte längre tyst ta bort fasdata (#888).** Installationsguiden visar om ström per fas hittades eller saknas, guidar till att aktivera Tibber Pulse-entiteterna i Home Assistant när de är avstängda, och stoppar ett aggregerat sensorval som skulle skriva över L1–L3.

## 1.2.297 (2026-12-15)
- **Alla manuella överstyrningar går tillbaka till Auto av sig själva (#877).** Värme och varmvatten gäller högst 6 h, spabadets Eco och bilens Pausa högst 24 h, spabadets Värm nu till midnatt och Ladda nu högst 24 h även utan mål — en glömd inställning ligger inte kvar för evigt. Tiden som återstår syns i appen ("Auto om …"), och en överstyrning som redan var satt får sin tidsgräns från första gången motorn ser den.

## 1.2.296 (2026-12-15)
- **Laddbox som bara kan slås på/av startar inte över säkringen (#876).** En laddare utan strömgräns att strypa med drar full ström direkt, så den startas nu bara när hela strömmen ryms inom säkringstaket — annars väntar laddningen och appen förklarar varför. Har laddaren egen lastbalansering med strömtång anges `own_load_balancing: {grid_limit_a: …}` i installationen, med nätgränsen minst 1 A under huvudsäkringen.

## 1.2.295 (2026-12-15)
- **Planeringen får väderprognos, komfortmål och batterinivå.** Core skickar nu timprognosen för utetemperatur, komfortcentrum, MPC på/av och husbatteriets laddnivå i planner-kontraktet (v1.3.0) — fälten planeringen läste men aldrig fick, så vädermedveten förvärmning och batterimedveten varmvatten-boost nu fungerar i drift.

## 1.2.294 (2026-12-15)
- **Skugglägesrapport efter 30 dygn.** Kör du i skuggläge får du efter 30 räknade dygn en rapport på Hem och som notis: styrningsbesparingen i kr/mån (uppskattad vid 30–59 dygn, fast värde vid 60+ dygn då rapporten uppdateras en gång), total nytta inkl. solel separat och solel/elstöd som egna poster — samma siffror som Sparat-kortet. Rapporten säger rakt ut att EnergyWizard ännu inte styrt något och vad som händer när du slår på skarp styrning eller registrerar dig gratis. Den går att klicka bort med "Inte nu" och notisen stängs av med notiskategorin System.

## 1.2.293 (2026-12-15)
- **Solgivare-validering (#913).** En ackumulerad energigivare (kWh) vald som effektgivare, eller fel skala, blåser inte längre upp besparingen: orimliga dygn (produktion på natten, monotont stigande "dagsenergi", orimlig egenförbrukning) räknas inte in i solposten, Sparat-kortet varnar och telemetrin märker huset tills givaren är rätt. Energigivare avvisas också direkt vid läsning i generisk/Huawei/Modbus-soldrivrutin.

## 1.2.292 (2026-12-15)
- **NIBE F730/F370-preset, pumpmätare och mätareditor (#900).** Guiden förifyller pumpens givare (BT1/BT2/BT3/BT6/BT50, kompressorfrekvens, kurvförskjutning 47011) med sök/välj bland Home Assistant-entiteter, och overifierade pumpar börjar i skuggläge tills ägaren uttryckligen bekräftar aktiv styrning. Pumpens eleffekt valideras strikt (energiräknare avvisas, faser summeras bara komplett) och märks alltid med källa, och elmätare kan bytas i Inställningar utan att köra om guiden. Idéerna kommer från hittepos fork, implementationen är egen.

## 1.2.291 (2026-12-15)
- **Ingen sidscroll på mobil i dashboarden.** Tabellerna Pris och komfort och Årets förbrukning på Ekonomi-sidan får nu plats på telefonens bredd: den första med fast kolumnlayout och radbrytande rubriker, den andra som ett kort per månad med etikett på varje värde. Periodknapparna radbryts också i stället för att sticka ut.

## 1.2.290 (2026-12-15)
- **Besparing: samma definition överallt, uppskattad månadstakt redan efter 30 dygn.** Styrningens egen besparing (tajmning och spabad) är nu huvudvärdet i Sparat-kortet på webben, i appen, i telemetrin och på sajten, och total nytta inkl. solel (och elstöd) visas separat märkt som det. Under 30 räknade dygn visas ingen månadssiffra (samlar data), 30–59 dygn visas en uppskattad styrningsbesparing per månad med dygnsantal, och från 60 dygn gäller det fasta månadsvärdet som förut.

## 1.2.289 (2026-12-15)
- **Lampmeny med grupper och scheman (#889).** Registrerade användare kan under Inställningar välja lampor från Home Assistant, göra grupper och sätta scheman för tändning och släckning med fasta tider eller soluppgång/solnedgång. Scheman körs lokalt och fortsätter fungera även om molnet är nere; befintliga lampknappar och grupper fungerar som förut utan registrering.

## 1.2.288 (2026-12-13)
- **Laddboxen går tillbaka till 3-fas efter solladdningen.** Förut blev en laddbox som solladdningen ställt på 1-fas kvar där så länge bilen var inkopplad, och nattens planerade laddning gick då på ungefär en tredjedel av effekten och fick fortsätta dagtid till högre pris. Nu ställs den tillbaka till 3-fas så fort solladdningen slutat, fasläget läses rätt från Easees fassensor (som säger "single"/"three") och det senast satta läget minns även efter en omstart.

## 1.2.287 (2026-12-12)
- **Minutloggen läker sig själv när en kolumn saknas.** Avbröts databasens uppgradering vid start, till exempel för att webben läste historiken samtidigt, föll 1-minutsloggen varje minut fram till nästa omstart. Nu görs uppgraderingen om automatiskt.

## 1.2.286 (2026-12-12)
- **Egna FTW-drivrutiner.** Lägg en `.lua`-fil i `addon_configs/<tilläggets-id>/ftw_drivers/` så går den att välja i
  entitetsväljaren utan ny release. Idén kommer från Sourcefuls HA-tillägg. Lua-sandlådan är samtidigt tätare: en
  drivrutin når inte längre Python inuti EnergyWizard.

## 1.2.285 (2026-12-11)
- Visar inne- och utetemperatur (`Inne X° · Ute Y°`) direkt i toppraden i `wd2` (`webdashboard/static/wd2/wd2.js`, `webdashboard/static/wd2/wd2.css`).

## 1.2.284 (2026-12-11)
- Fixade radbrytningar och högerkantsspill på mobil i `wd2` och klassiska vyer (`webdashboard/static/wd2/wd2.css`, `webdashboard/static/wd2/wd2.js`, `webdashboard/static/app.js`):
  - `Spotpris`, `Inne` och `Ute` som egna kapslade chip så `(mål 21,0)` inte bryts mitt i, samt synlig `Mobilappen`-etikett i toppraden.
  - `white-space: nowrap` på tabellsiffror i Ekonomi och på `kW`-värden i Kurvlabb.
  - Ihopparade `[switch + tid]`-par i elbilens kupévärmeschema.
  - Skalbar sifferstorlek och korrekt radbrytning i Installationer samt radbrytning av långa URL:er under App-fliken.

## 1.2.283 (2026-12-11)
- **Android-appen visar inte längre webbdashboarden inuti appen.** När appens inloggning hade gått ut skickades den till dashboardens startsida, med två menyer och en "finns som Android-app"-banner. Nu får appen ett 401-svar, loggar in igen och visar mobilvyn. Bannern visas inte heller i appen.

## 1.2.282 (2026-12-11)
- Fixade mobilvyn i `wd2` (`webdashboard/static/wd2/wd2.css`): kompakta ikonknappar i toppraden så `Översikt` inte kapas och `Logga ut` inte radbryts, samt `minmax(0,1fr)` + `overflow-x: clip` så korten inte klipps i högerkanten.

## 1.2.281 (2026-12-11)
- Visar även månadsgenomsnittet för smartstyrning (`varav ≈ X kr/mån smartstyrning`) på den publika sidan (`docs/app.js`).

## 1.2.280 (2026-12-11)
- **Alla fabrikat på en lista.** README (svenska och engelska) och sajten har nu en lista med alla tillverkare som stöds per delsystem, utan modellnamn.

## 1.2.279 (2026-12-11)
- Synkade den publika statistikexporten (`scripts/export_public_stats.py` och `docs/app.js`) med samma `total_benefit()`-beräkning som appen och webbgränssnittet (inklusive såld solel, spabadets eco-styrning, undviken minusprisexport och uppskattat elstöd).

## 1.2.278 (2026-12-11)
- Förbättrade hemsidans design och pedagogik (`docs/index.html`, `docs/en/index.html`, `docs/site.css`, `docs/app.js`): tydligare hero med primära CTA:er och snabbvalslänkar, sök- och kategorifiltrering samt statusfärgade chips i utrustningssektionen (`#utrustning`), balanserade 2-kolumnskort i `#nytt` och "Hur det fungerar".

## 1.2.277 (2026-12-11)
- Webbdashboard (`wd2`): ny dynamisk husbild ur `/api/flow` med gitterstolpe för elnät, solpaneler på taket, en laddstolpe och bil per laddbox, spabad med ånga samt klickbar navigering till respektive sida.

## 1.2.276 (2026-12-11)
- Värmepump (Thermia via Husdata H66): slutade gissa `hgw_running` ur +1 °C i varmvattentoppen, eftersom det falsktriggade HGW-notiser och driftläge på vanlig givaravrundning/skiktning.

## 1.2.275 (2026-12-11)
- Webbdashboard: det nya gränssnittet (`wd2`) ersätter nu den klassiska vyn som standard på `/`, med ljust/mörkt tema, mobil bottenmeny och Kurvlabb (länkar till `/wd2/` skickas vidare till `/`).

## 1.2.274 (2026-12-10)
- Mobilappen (`ewapp`): tomt tillstånd på Bil-fliken visar nu tydligt nästa steg (*Gå till Hem* eller *Försök igen* vid fel) i stället för en återvändsgränd (#774).

## 1.2.273 (2026-12-10)
- Mobilappen (`ewapp`): klickbara kort och ytor har nu `role="button"`, `tabindex="0"` och tangentbordsstöd (Enter/Space) för skärmläsare och tangentbordsnavigering (#774).

## 1.2.272 (2026-12-10)
- Webbdashboard: `lineChart` visar nu enhet på y-axeln och tooltip vid hovring/tryck för elpris och utetemperatur (#774).

## 1.2.271 (2026-12-10)
- Dokumentation: Home Assistant-korten hänvisar nu till det separata kortarkivet [`murre87/energywizard-cards`](https://github.com/murre87/energywizard-cards) för både Marknadsplatsen och HACS (#736).

## 1.2.270 (2026-12-10)
- Översättningar: lade till saknade engelska och tjeckiska översättningar för App-fliken i webbdashboarden.
- Batteristyrning: Stage B av #256 (`smartbox/battery_recovery.py`) med begränsad, drivrutinspecifik återhämtning och kapabilitetsstyrd fallback (avstängd som standard, aktiveras med `EW_BATTERY_RECOVERY=1` efter hårdvaruvalidering).

## 1.2.269 (2026-12-10)
- **FTW-batterier: läser batterinivån ur `SoC_nom_fract`.** Synkar `energywizard-drivers` `v0.2.8` så Lua-drivrutiner som skickar `battery.SoC_nom_fract` (bl.a. SAJ, SolaX, Deye, Sigenergy, AlphaESS, Varta och Victron MQTT) rapporterar korrekt batterinivå i procent.

## 1.2.268 (2026-12-10)
- **Spabad döljs i Årets förbrukning när huset inte har något.** Raden Spabad och kolumnen Spabad visades med 0 kWh även utan spabad. Nu döljs de när installationen saknar spa, precis som på resten av Elförbrukning-sidan. Finns det ändå spabadsdata (inskriven eller uppmätt) visas de som förut.

## 1.2.267 (2026-12-10)
- Webb och mobilapp: kräv bekräftelse innan måndagens laddschema skriver över hela veckan, och höj minsta träffyta till 44 px på mobilappens knappar (#774).

## 1.2.266 (2026-12-10)
- **Måltemperaturen sparas som långtidsstatistik i Home Assistant.** `sensor.smartbox_maltemperatur` har nu `state_class: measurement`, precis som inomhustemperatur och luftfuktighet.
- **"Sol producerar 113 W" i mörkret är borta.** Golvet som höjer solproduktionen till minst nätexporten (för fryst solgivare) gäller nu bara när solen är uppe. En liten export på natten (mätbrus, eller ett medelvärde som släpar efter när batteriet nyss slutat ladda ur) visades annars som sol i översikten och lastnedbrytningen.
- **Solgolvet från exporten kan stängas av** med inställningen `pv_floor_from_export: false` i `energywizard.json`. För den som har en pålitlig solgivare och en annan källa bakom samma mätare, till exempel ett batteri med stödtjänster som exporterar, där exporten annars tolkas som sol även på dagen.

## 1.2.265 (2026-12-10)
- Mobilappen (`ewapp`): tillåt zoom i webbläsaren/appen och visa bekräftelse innan huset sätts i Borta-läge eller innan måndagens förvärmningsschema skriver över hela veckan (#774).

## 1.2.264 (2026-12-10)
- **Menyn är grupperad och adressen visar sidan (#774).** Översikt, Ekonomi och Elförbrukning ligger under Hus. Utrustning, Tid och System är egna grupper. Temperaturerna ligger på Värmepumpen när den finns, och aviseringarna ligger under Inställningar. Händelserna som stod längst ner på Historik ligger i Logg. Adressen blir till exempel #/ekonomi, och flikens namn följer sidan.

## 1.2.263 (2026-12-10)
- **Värmepumpsdrivrutin för Rego 6xx (`rego6xx`).** Stöd för IVT/Bosch/Carrier-värmepumpar med Rego 6xx-styrning via Home Assistant-integrationen `regoheatpump-ha` (avläsning, effektestimat, kurvförskjutning relativt `offset_normal`, rumsmål när rumsgivaren påverkar kurvan och varmvattenstopp med hysteres).

## 1.2.262 (2026-12-10)
- **Inställningar är indelade i fyra grupper (#774).** Utrustning, Elpris och batteri, Styrning och Appen ligger under en rad som stannar kvar när man scrollar. Bilarnas rubrik är Dina bilar. Planernas ögonblicksbilder, varmvatten och smarta kontakter ligger under System.

## 1.2.261 (2026-12-10)
- **Batteriplanen börjar ladda tidigare och har marginal.** Planen räknar nu med 80 % av batteriets laddeffekt (säkringen, bilen och batteriets avtrappning gör att full effekt sällan håller), så den behöver fler timmar och blir klar i god tid. När priserna är nästan lika väljer den dessutom de tidigare timmarna, så laddningen startar så snart priset gått ner i stället för att vänta på de allra billigaste kvartarna. Ett stort prisfall väntar den fortfarande in. Beställningen till batteriet är oförändrad, full effekt. Justera med `battery_plan_charge_margin` (0,5–1,0, standard 0,8) och `battery_plan_early_bias` (kr per kWh och timme, 0–0,2, standard 0,005; 0 stänger av).
- **Lugnare HA-omstarter vid Supervisor 400 (#119).** HTTP 400 från Supervisor-proxyn medan Home Assistant Core startar om räknas nu som omstartsvarning de första fem minuterna och inkluderar HA:s svarskropp om felet kvarstår.
- **Flödesnoderna följer språket (#774).** Sol, nät, hemmet, batteri, värmepump, varmvatten och spabad visas på engelska eller tjeckiska i Just nu och på Hemmet-kortet. Bilens eget namn lämnas. Svenska är som förut.
- **Korten talar tjeckiska (#774).** När Home Assistant är på tjeckiska, eller språket är satt till cs, visas kortens texter och redigerarens etiketter på tjeckiska. Svenska och engelska är som förut.

## 1.2.260 (2026-12-10)
- **Knapparna på korten har rubrik och frågar innan Borta (#774).** Varje rad med knappar har en rubrik, knapparna är minst 40 pixlar höga, och Borta frågar först. Knappen visar Väntar och sedan Skickat, och fastnar inte grå om svaret uteblir.

## 1.2.259 (2026-12-10)
- **Överbelastad säkring: batteriet minskar laddningen i stället för att ladda ur.** Laddade batteriet från nätet när huvudsäkringen blev överbelastad (bil, värmepump och batteri tillsammans) började motorn ladda ur batteriet, flera gånger per natt. Nu minskas laddningen med överskottet (A på värsta fasen omräknat till effekt, 20 % marginal), så den inte fladdrar mellan full effekt och noll. Laddningen stoppas bara vid trip (över 1,2 x), okänt överskott eller när det som blir kvar är under 0,5 kW. Urladdning för att avlasta sker först när batteriet inte laddar och strömmen ändå är över gränsen.
- **Batteriets nätladdning lämnar 1,5 A luft mot säkringen.** Taket för batteriladdningen räknade med noll marginal (`fuse_safety_margin_a` finns inte som inställning), så batteriet laddade ända upp till säkringsgränsen och varje lastsprång gav överbelastning och flackande laddning. Taket håller nu minst 1,5 A (ca 1 kW på tre faser) i reserv.
- **Säkringsbegränsad batteriladdning hålls vid liv.** När säkringen tog en del av batteriets laddeffekt (regeln `fuse_cap`) förnyades inte kommandot, så Solis RC gick ut efter sin timeout och växelriktaren föll tillbaka till eget läge. Batteriet laddade då ur mot husets last, och laddning och urladdning pendlade med instabil näteffekt. Förnyelsen gäller nu även säkringsreglerna när det senast skrivna också var en säkringsregel med laddning eller håll.

## 1.2.258 (2026-12-10)
- **Siffror visas på samma sätt (#774).** Priset är alltid kronor per kWh med två decimaler, inte öre på ett ställe och kronor på ett annat. Effekt under 1 kW visas i watt, så en bil som laddar 80 W inte står som 0,0 kW. Svenska använder komma, engelska punkt, och procent skrivs 50 % på svenska.

## 1.2.257 (2026-12-10)
- **Mindre risk för huvudloopsstopp vid DB-last (#812, #814, #815).** Månadens effekttoppar uppdateras i bakgrunden när cache finns, inställningspoolen har en 10 s standard-timeout med fallback till senast lästa värden vid pool-timeout, och schemaläsningen undviker `pandas.read_sql`.

## 1.2.256 (2026-12-10)
- **Översikt börjar med beslutet, flödet och planen (#774).** Elpris, inne, ute, nät, sol, varmvatten och elbil som redan syns där uppe ligger infällda under Detaljer, och ett kort utan mätvärde visas inte. Varningar för skugga, enheter som inte lyder och en ny version har en egen plats, så sidan inte hoppar och beslutsrubriken inte begravs.

## 1.2.255 (2026-12-10)
- **Bil och Hus scrollar i stället för att gömma knappar (#774).** På en liten skärm syns Resplan, Auto, Lås, priskortet och tillsatsvarningen, med knapptexten hel. Sidan scrollar, som Hem redan gör. En ensam bil lämnar inte Bil-fliken tom. Plan och Historik krymper som förut.

## 1.2.254 (2026-12-10)
- **Navigeringen i Android-appen är nu native.** Fem destinationer (Hem, Bil, Hus, Plan, Historik) i en riktig Android-navigeringslist längst ner, Nyheter i menyn uppe till höger och en varnings-badge där när något behöver ses över. Flikvalet synkas åt båda hållen mellan appen och EnergyWizard, och ewapps egen flikrad visas inte längre i appen. I webbläsaren är allt som förut.

## 1.2.253 (2026-12-10)
- **Hem scrollar i stället för att krympa.** "Just nu"-flödet visas i full bredd med läsbar höjd och beslutstexten radbryts hel i stället för att klippas. Versionstexten är borta från Hem (versionen står längst ner i Inställningar) och i Android-appen visas ingen nyhetsbrevsbanner på Hem, ewapps kugghjul döljs (menyn i appens topplist är enda ingången till hus- och appinställningar) och safe-area-insets läggs bara av appen, inte dubbelt.

## 1.2.252 (2026-12-10)
- **Temat följer Android-appen.** I appen väljs system/ljust/mörkt native (Appinställningar → Utseende, eller temaposten i topplistens meny) och ewapp visar alltid samma tema; ewapps egen tema-knapp på Hem visas inte längre i appen. I webbläsaren är tema-knappen kvar som förut.

## 1.2.251 (2026-12-09)
- **Misslyckad läsning räknas inte längre som 0 (#800).** Svarar elmätaren, solgivaren eller batteriet inte - eller med ett implausibelt värde, t.ex. fel enhet eller en sentinel som 999999 - markeras värdet som saknat i stället för 0 W: det loggas som tomt i historiken, husets förbrukning blir okänd i stället för 0, solgrenarna startar inte på ett påhittat överskott och batteriet lämnar styrningen till växelriktaren. Implausibla värden (t.ex. 85 °C från en temperaturgivare eller 255 % laddnivå) ignoreras med en loggrad. Enheter som inte finns i installationen (ingen sol, inget batteri) är fortfarande verkligen 0.

## 1.2.250 (2026-12-09)
- **Gemensam effektbudget för elbil, spabad och varmvatten (#782).** Spabadets och varmvattenboostens planerade kvartar publiceras nu i en gemensam 15-minuters prognos som elbilsplanen, batteriplanen, tidslinjen och Predbat-sensorn läser. Varmvatten och spabad prioriteras före elbilen: deras kvartar reserveras i effektbudgeten och elbilen sprids över de billiga kvartar som blir kvar i stället för att alla laster krockar i samma billigaste timme. Värmepumpens förvärmning ingår inte i det här steget.

## 1.2.249 (2026-12-09)
- **Mobilappen via Home Assistant (#784).** Öppna EnergyWizard-panelen i HA:s sidomeny och tryck 📱 Mobilappen, så nås mobilappen även via Nabu Casa utan extra portöppning. Portarna 8502/8503 finns kvar för direkt åtkomst.

## 1.2.248 (2026-12-09)
- **Mobilappens genvägar och tider följer installationen (#779).** Långtrycksgenvägarna på appikonen byggs nu ur dina egna bilar och valda lampor i stället för fasta namn, och alla tider i mobilappen (priser, laddblock, ETA, gästladdning) visas i installationens tidszon i stället för alltid svensk tid.
- **Varför laddar bilen inte? (#802).** Bilkortet (appen och webben) visar nu senaste laddstoppets skäl med tid: laddboxens eget skäl när den rapporterar ett (Easee), bilens läge, eller EnergyWizards eget beslut - och "okänt skäl" rakt ut när laddaren inte rapporterar något, i stället för tystnad. Journalens avvikelse får samma förklaring i stället för "Laddade inte". Laddboxdata som inte rapporterats på över en halvtimme markeras som gammal, och Easee-diagnostik (status, skäl, erbjuden ström och gränser) visas under notisen när laddboxen rapporterar den.

## 1.2.247 (2026-12-09)
- **Rekommenderat värmeskydd med ett klick (#780).** Har du rumsgivare men rumsåterkopplingen av visas nu en rekommendation i givarkortet och på Värmepump-sidan: starta i skuggläge först (loggen visar så här hade det styrt), aktivera sedan med ett klick. Ramp (1 °C per 15 min) och tillsatsvakt (-600 gradminuter) fylls i som standard när pumpen rapporterar gradminuter eller framledning, och en statusrad visar vilka skydd som är aktiva. Redan sparade inställningar ändras aldrig.

## 1.2.246 (2026-12-09)
- **FTW-drivrutiner städade (#560).** `control: false` för HeishaMon är mergad uppströms i srcfl/device-drivers, så den lokala ändringsnotisen tas bort. De lokala `easee.lua`/`zaptec.lua` tas bort – uppströms har tagit bort dem som påhittade registerkartor; Easee/Zaptec via molndrivrutinerna och Home Assistant påverkas inte.

## 1.2.245 (2026-12-09)
- **Tryckbar parningslänk på telefonen (#785).** Öppnar du webdashboarden på själva Android-telefonen går QR-koden inte att skanna, så parningskortet visar nu knappen "Öppna i Android-appen" på Android-enheter. Den öppnar appen direkt med samma `ewpair://v1`-länk som QR-koden innehåller, med samma engångsvarning. På dator visas som förut bara QR-kod och kopiera-knapp.

## 1.2.244 (2026-12-09)
- **Batterislitage och effekttariff i planeringen (#801, #781).** Under Inställningar → Batteriets planering kan du sätta en slitagekostnad i öre per kWh som passerar batteriet (laddning + urladdning), så dygnsplanen undviker cykler som inte lönar sig; tomt behåller standardvärdet per urladdad kWh och 0 stänger av. När effekttariffen är påslagen räknar nu även batteri- och billaddningsplanerna med månadens toppgräns och nattviktningen: batteriet sparar laddning inför förväntade höglasttoppar i stället för att tömma sig på arbitrage före dem, och nattimmar (22–06) får högre tillgänglig effekt i laddplanen när natten räknas lägre.

## 1.2.243 (2026-12-09)
- **HGW i driftläget (#587).** Tidslinjen ("Dygnet timme för timme") och driftlägesremsan kan nu visa HGW (varmvatten via hetgasen) bredvid tillsats steg 1/2. Markeringen visas bara för pumpar vars drivrutin rapporterar HGW-status; för Thermia/Husdata är registret ännu inte kartlagt på riktig hårdvara, så inget visas eller gissas tills det är verifierat.
- Hus utan solceller får åter ingen påhittad solprognos i batteri-, elbil- och spaplanen (#734 återställd efter oavsiktlig revert).
- **Elförbrukning visar husets totala effekt (#765).** Första rutan heter nu "Hus totalt just nu" och visar hela husets effekt (nät + sol − batteri, som översiktens flöde) i stället för värmepumpens el under rubriken "Just nu" — en vilande pump såg förut ut som ett hus som drog 0,00 kW. Värmepumpen har fått en egen ruta, "Värmepump nu", och den missvisande "Hus (bas)"-rutan (som i själva verket visade totalen) är borttagen.
- **Para Android-appen med QR-kod (#785).** Under Inställningar finns nu kortet "📱 Para Android-app": skapa en QR-kod, skanna den med EnergyWizard-appen på telefonen, och telefonen får en egen enhetstoken med vald roll (ägare, familj eller gäst) som kan återkallas när som helst. Servern får samtidigt ett mobil-API med Bearer-tokens och en widget-sammanfattning (`/api/widget/summary`) för hemskärmswidgets. Bara hash av varje token sparas, QR-koden genereras lokalt på servern, och bilens lås och luckor kräver fortfarande lösenord som förut.
- **Batteriets försäljning räknas inte längre som solöverskott (#787).** När husbatteriet laddade ur och sålde el tolkades exporten som gratis sol: värmepumpen tvingades lagra värme och varmvatten, spa och billaddning kunde starta på batteriets el, även mitt i vintern. Nu dras batteriets urladdning bort ur exporten innan solreglerna ser den, så bara solens verkliga överskott startar sollaster. Exportregleringen vid minuspris arbetar fortfarande mot det verkliga nätnettot. Tack till larsfrisk för rapporten och förslaget.
- **Låskonkurrens i databasen ger inte längre felärenden (#788, #789).** Minutloggningen körde schemaändringar (ALTER TABLE) i het väg, vilket krockade med webbens läsningar och kunde falla med LockNotAvailable. Nu kontrolleras först om kolumnen/tabellen redan finns (utan att ta lås), och om databasen ändå är upptagen hoppas minuten över med en varning i loggen i stället för ett fel – nästa minut försöker igen.
- Återställt allt som oavsiktligt försvann i 1e5a188 (drivrutiner v0.2.5, LoopStall-, lås- och solnet-fixar, batteriprov, HGW, sommarstrategi, kontaktshistorik m.m.); kontraktens API-version 1.2.0 behållen.

## 1.2.242 (2026-12-09)
- **Smarta kontakter: sparhistorik per dygn (#217).** Statuskortet under Inställningar visar nu uppskattad besparing för idag, denna vecka, denna månad och totalt, fördelat på kontakt och orsak (högt pris, standby, frånvaro), med senaste 14 dagarna. Historiken börjar samlas när den här versionen körs; äldre besparing var aldrig sparad. Vyn är fortfarande bara läsning och styr ingen kontakt.
- **Sommarstrategi på Värme-kortet (#557).** Med MQTT påslaget och en påslagen värmepump får Home Assistant väljaren `select.energywizard_summer_strategy` (Endast varmvatten, Sänkt värmestopp, Av), och Värme-kortet visar den som knappar. Kommandot sätter samma inställning som motorn läser och journalförs i Historik, även när det avvisas.

## 1.2.241 (2026-12-09)
- **Smarta kontakter: sparhistorik per dygn (#217).** Statuskortet under Inställningar visar nu uppskattad besparing för idag, denna vecka, denna månad och totalt, fördelat på kontakt och orsak (högt pris, standby, frånvaro), med senaste 14 dagarna. Historiken börjar samlas när den här versionen körs; äldre besparing var aldrig sparad. Vyn är fortfarande bara läsning och styr ingen kontakt.

## 1.2.240 (2026-12-09)
- **Batteriet flip-floppar inte längre mot effekttaket (#491).** När timbudgeten var nådd laddade batteriet ur med full effekt, vilket släckte peak-regeln så fort lasten sjönk (t.ex. när värmepumpen stannade) och planen laddade tillbaka direkt - upp till 39 riktningsvändningar i timmen. Nu dimensioneras urladdningen mot husets behov med lite import kvar, och planerad nätladdning pausas under peak-timmen i stället för att pendla mot den. Laddning från solöverskott påverkas inte.

## 1.2.239 (2026-12-09)
- **Batteriets effekttest.** Under Inställningar finns en ny ruta "Batteriets effekt" med knappen "Starta batteriprov nu". Provet beställer största tillåtna effekt i fem minuter åt vardera håll (ladda och ladda ur mot nätet), pausar billaddningen och håller sig inom huvudsäkringen (import vid laddning, export vid urladdning, räknat på fasströmmarna). Det kan också köras automatiskt varje natt kl 23:00 (av som standard - slå på det i samma ruta, där tiden också ställs) när batteriet är styrt, men hoppas över när den uppmätta effekten redan når taket (`max_power_w`). Batteriplanen räknar med 90 % av den uppmätta effekten i sju dygn, och hela värdet visas som tillgänglig effekt. Batteriet lämnas alltid tillbaka till auto, även efter en omstart mitt i.

## 1.2.238 (2026-12-08)
- **Thermia-skrivfel klassas rätt (#660).** När Husdata-gatewayen inte gick att nå kunde felet dyka upp som programfel i loggen. Nu är anslutningsfel, uteblivet svar och upptagen pump driftvarningar, medan pumpens egen avvisning av ett värde fortfarande visas som fel med felkod - utan onödiga omförsök.

## 1.2.237 (2026-12-08)
- **Databasfrågor kan inte längre hänga motorn (#723, #730-#733, #737, #738).** En fråga som väntade på ett lås eller själv gick i minuter blockerade huvudloopen utan tidsgräns. Nu ger låsväntan fel efter 5 sekunder och varje fråga har ett tak på 5 minuter, och schemaläsningarna säkrar tabellerna en gång i stället för vid varje läsning.
- **Färre falska stilleståndslarm (#723, #728, #730-#733, #737-#740, #742, #743).** Efter att datorn sovit, containern pausats eller klockan hoppat rapporterades motorn som stillastående på en slumpmässig rad fast den bara höll på att avsluta ett långt varv. Vakttråden mäter nu stilleståndet med den monotona klockan, så ett riktigt stillestånd fortfarande syns men uppvaknanden inte längre larmar.

## 1.2.236 (2026-12-08)
- **Husbatteriets laddnivå visar när den lästes (#469).** Skiljer sig nivån från Home Assistant syns nu om värdet är gammalt, med en hint om att en annan sensor kan vara vald i installationen.
- **Sol utan solceller (#734).** Ett hus utan paneler fick en påhittad solprognos och texten "Sol väntas (19 kWh)". Nu räknas ingen solel utan solceller (prognos, logg och batteriplan), och värmetexten säger vad som menas: soligt väder värmer huset genom fönstren. Varmvattenkortet förklarar också varför laddnivån saknas i stället för att visa "Laddas till –°C".
- **HA-korten och Marknadsplatsen (#736).** Dokumentationen anvisade Marknadsplatsen (HA 2026.11+) för korten, men den vägrar det här arkivet eftersom det också innehåller EnergyWizard-appen. Nu står det rakt ut, med manuell installation som väg tills korten får ett eget arkiv.

## 1.2.235 (2026-12-08)
- **Smarta kontakter syns i webben (#217).** Inställningar visar nu ett kort med status och uppskattad besparing för inskrivna smarta kontakter: vilka EnergyWizard håller avstängda och varför (pris, standby eller frånvaro), trösklarna och undviken energi sedan motorstart. Kortet är bara läsning och styr ingenting; inskrivning sker fortfarande i `house_config.yaml`.
- **HA-kommandon journalförs (#557).** Varje kommando från Home Assistant via MQTT (bilens laddläge, Hemma/Borta, värme och brytarna) skrivs nu i Historik med källa, enhet och läge, även avvisade kommandon med orsaken.
- **Visuell redigerare för HA-korten (#558).** Alla sex korten kan nu ställas in i Home Assistants gränssnitt (sensor, titel, språk och kortets egna val) i stället för bara YAML.
- **Tillsatsen syns i "Dygnet timme för timme" (#587).** För pumpar som rapporterar elpatronen (Thermia via Husdata) markeras timmarna i värmepumpsbanan med steg 1, 2 eller 1+2, och tooltipen visar hur många minuter varje steg gick. Då syns direkt när det dyra hände. HGW visas inte, eftersom den inte läses.
- **Batteriets laddnivå i "Dygnet timme för timme" (#750).** En grön linje på egen %-axel visar uppmätt laddnivå bakåt och batteriplanens nivå framåt (streckad), så det syns direkt om planen hinner ladda klart före en prishöjning. Hus utan batteri eller laddnivå ser ingen kurva.
- **SAJ: batteriet syns även när BMS-blocket bara svarar nollor.** På vissa SAJ-växelriktare (sett på H2 och HS3)
  svarar batteriets BMS-register bara med nollor, så drivrutinen trodde att det inte fanns något batteri. Nu läses
  batterinivå, spänning och ström från växelriktarens egen batterimätning i stället. Anläggningar utan batteri
  påverkas inte. SAJ HS3 finns nu med bland de testade modellerna (läsning verifierad, styrning fortfarande av).

## 1.2.234 (2026-12-08)
- **Värmepumpen visas aldrig dra mer än huset (#751).** Översikten kunde stundtals visa pumpen dra mer el än elnätet levererade, eftersom nätet är ett minutsnitt medan pumpens effekt är momentan eller uppskattad. Nu begränsas pumpens visade effekt till husets totala förbrukning och märks som uppskattad när den begränsas.
- **Driftläget visar inte längre mer än 24 timmar (#752).** Förklaringstexten under driftlägesremsan kunde visa till exempel "Värme 24 h 10 min" för senaste dygnet, eftersom fönstret gav 145 tiominutersrutor. Nu behålls bara de senaste 144 rutorna, så tiderna ryms inom dygnet.

## 1.2.233 (2026-12-08)
- **Batteriplanen laddar i billigaste kvartarna igen (#749).** Planeraren värderade energin avrundad till närmaste nivåsteg, så laddning kunde hamna där avrundningen råkade ge gratis energi i stället för där elen var billigast. Nu värderas den exakta energin mellan stegen, och den beräknade besparingen räknar med samma energi. Säkringsskydd och kommandon är oförändrade.

## 1.2.232 (2026-12-08)
- **Utan värmepump visas inga värmebeslut.** Har installationen ingen värmepump visar översikten inte längre
  "Värmepump: Anti-Short-Cycle …" eller ett Varmvatten-block, och Planen framåt och planklockan visar inte
  "Värmen sänks" eller "Värmen sänkt". Inget av det skickades till någon pump, men texterna såg ut som om det
  hände. En tom plan när morgondagens priser redan finns säger nu "Inget planerat."

## 1.2.231 (2026-12-08)
- **SAJ: batteriet syns även när BMS-blocket bara svarar nollor.** På vissa SAJ-växelriktare (sett på H2 och HS3)
  svarar batteriets BMS-register bara med nollor, så drivrutinen trodde att det inte fanns något batteri. Nu läses
  batterinivå, spänning och ström från växelriktarens egen batterimätning i stället. Anläggningar utan batteri
  påverkas inte. SAJ HS3 finns nu med bland de testade modellerna (läsning verifierad, styrning fortfarande av).

## 1.2.230 (2026-12-08)
- **HA-kommandon journalförs (#557).** Varje kommando från Home Assistant via MQTT (bilens laddläge, Hemma/Borta, värme och brytarna) skrivs nu i Historik med källa, enhet och läge, även avvisade kommandon med orsaken.
- **Visuell redigerare för HA-korten (#558).** Alla sex korten kan nu ställas in i Home Assistants gränssnitt (sensor, titel, språk och kortets egna val) i stället för bara YAML.

## 1.2.229 (2026-12-08)
- **Smarta kontakter syns i webben (#217).** Inställningar visar nu ett kort med status och uppskattad besparing för inskrivna smarta kontakter: vilka EnergyWizard håller avstängda och varför (pris, standby eller frånvaro), trösklarna och undviken energi sedan motorstart. Kortet är bara läsning och styr ingenting; inskrivning sker fortfarande i `house_config.yaml`.

## 1.2.228 (2026-12-08)
- **Delade lästjänster och installationens egen tidszon.** Besparingen, energiflödet och planklockan räknas nu på ett ställe som webben, mobilappen och Core-API:t delar, och Core-API:t publicerar även besparing och flöde. Tider räknas i elprisområdets tidszon i stället för alltid svensk tid, vilket rättar klockslag för installationer utanför Sverige. Huvudloopen är uppdelad i mindre funktioner, utan ändrat beteende.

## 1.2.227 (2026-12-08)
- **"Just nu" visar watt i varje ruta.** Värmepump, varmvatten, spabad och bilar visar alltid vad de drar som stor siffra. Temperatur och laddnivå står i hörnet och tillsatsen på statusraden. Text som inte ryms blir mindre i stället för att klämmas ihop med grannen (förut stod "ingen tillsats" och "vilar" ihop i pumprutan, utan effekt). Varmvattnet visar pumpens el när den gör varmvatten, annars 0 W.
- **Webben, appen och tillägget svarar igen efter en ny bild.** opentelemetry-api 1.46.0 (släppt 2026-12-04) gick inte ihop med fastapi 0.165.1, så varje sida gav fel 500. Versionen är låst under 1.46 tills fastapi är uppdaterad.

## 1.2.226 (2026-12-08)
- **Varmvatten och spabad räknar på det du faktiskt betalar.** AI Dusch, varmvatten-ML och spabadets schema jämför nu spotpris plus tidstariff, som värmepumpen och elbilen redan gör. Spabadet undviker effekttariffens höglasttid när effektvakten är på.
- **Varmvatten-ML ser över midnatt.** När morgondagens priser är publicerade väntar den på nattens billigaste kvartar inför morgonduschen i stället för att fylla tanken på kvällen.
- **Spabadet räknar med prognosens utetemperatur.** Uppvärmningstiden beräknas med den prognostiserade temperaturen för varje kvart, så badet hinner bli varmt även en kall natt efter en varm dag.
- **Sparat genom tajmning räknar med tidstariffen.** Besparingen och Pris och komfort-kortet jämför nu spotpris plus tidstariff, samma pris som styrningen använder, så att flyttad förbrukning från dyra tariffimmar syns.
- **Prisgränserna skalas efter valuta.** Gränsen för billig dag, hysteresen, kylningstillägget och elbilens poängvikter var kalibrerade i kronor. I euro, tjeckiska kronor och andra valutor räknas de nu om, så att en vanlig dag i euro inte längre klassas som billig. I SEK är allt som förut.

## 1.2.225 (2026-12-08)
- **Kompressorlåset kör inte längre över bortaläge, sommarstopp, överhettningsskydd och kallhus-räddning.** Låset hindrar fortfarande att läget växlar fram och tillbaka, men börvärdet som reglerna valt står kvar, och ett överordnat läge får igenom sitt läge direkt i stället för efter 45–60 minuter.
- **Kallhus-räddningen rampar i stället för att hoppa.** När huset är kallt höjs börvärdet med snabbrampen (dubbla steget) och inte över pumpens inlärda kapacitetstak när elen kostar, så att elpatronen inte drar igång i onödan. Aldrig under komfortgolvet.

## 1.2.224 (2026-12-08)
- **Pris och komfort i Ekonomivyn.** Ett nytt kort visar betalt snittpris mot dygnsmedel och ett vanligt hushåll, sida vid sida med tid i komfortbandet, tid under golvet och över taket, varmvatten under 40 °C och elpatron i dyr el. För de senaste 7 och 30 dygnen och de 30 dygnen före dem, så att en ändring i styrningen syns som före och efter.

## 1.2.223 (2026-12-07)
- **Svaret på en loggbegäran visar bara fasta felmeddelanden (kodskanning #39).** När ägaren svarar på en begäran om den fullständiga loggen får webbläsaren aldrig undantagets egen text, bara "Ingen begäran väntar", "Ogiltigt svar" eller ett allmänt fel.
- **NIBE visar varmvatten som varmvatten (#724).** Den lokala drivrutinen läser driftprioriteten. När pumpen laddar varmvatten visas den uppmätta eleffekten på varmvattenkortet, och driftläge och värmemodell får samma uppmätta status.

## 1.2.222 (2026-12-04)
- **NIBE: värme, varmvatten och aktuell effekt (#644).** En NIBE i Home Assistant som har driftprioritering och momentan effekt visar på värmepumpssidan vilket läge som går, effekten just nu och hur många kWh som gått till värme, varmvatten och övrigt idag. Under 100 W räknas som övrigt. Nästa skanning kopplar givarna. En pump som redan är sparad får samma uppdelning när `duty` och `power_w` står under värmepumpens entiteter.

## 1.2.221 (2026-12-04)
- **Ferroamp och NIBE.** Valbart delat Ferroamp-kommandoläge med verifierad återlämning och uppföljning av levererad effekt. NIBE får valbar styrning av rumsuppvärmning via gradminuter och bättre återhämtning för schemalagt varmvatten.
- **Batteriplan och översikt.** Beräknat elstöd kan väljas i batteriplaneringen. Planen visar kommande varmvattenkörningar och Nuläget visar batteriets schema.

## 1.2.220 (2026-12-04)
- **Årets förbrukning kan fyllas i från fakturorna (#603).** Läs in månader för tiden innan EnergyWizard mätte. Ett ifyllt fält går före mätningen, en tom cell lämnas tom, och sidan skiljer på uppmätt, inskrivet och uppskattat.

## 1.2.219 (2026-12-04)
- **Fullständig logg på begäran frågar om du vill (#559).** En administratör kan be om de senaste 14 dygnens sanerade logg. Den skickas då, om du inte kryssar i *Kräv mitt godkännande* under Inställningar. Då väntar appen och webben på att du skickar eller avvisar. Avvisa skickar ingenting. Loggen raderas efter 7 dagar.

## 1.2.218 (2026-12-04)
- **Solcellernas återbetalning visar elstödet som en egen rad (#606).** I en månad där stödet kan gälla dras egenanvänd el som ryms under taket på 5 000 kWh av från nyttan, eftersom stödet bara betalas för köpt el. Raden är en uppskattning. Timpriserna för styrningen är desamma.
- **Sparat räknar in elstödet (#606).** I en månad där stödet kan gälla läggs den uppskattade ersättningen för köpt el till på Sparat, som en egen del. Jämförelsen mot ett vanligt hushåll är densamma. Saknas spotpris räknas den månaden inte som noll. Timpriserna för styrningen ändras inte.

## 1.2.217 (2026-12-04)
- **Zendure Solarflow loggar ett skuggrecept utan att skriva (#395).** När Home Assistant kan läsa batteriet men inte har lägen kan samarbetsläget säga vilka värden den lokala API:n skulle fått: självförbrukning, håll, eller laddning och urladdning bara på hela effekten. En delad effekt tigs. Ingenting skrivs.

## 1.2.216 (2026-12-04)
- **Knappar i Värme-kortet i Home Assistant (#557): Auto, Varm och Sänkt.** Med MQTT påslaget och en påslagen värmepump får huset väljaren `select.energywizard_heat_mode`, och kortet visar den som knappar. De sätter samma läge som appens knappar. Utan väljaren, eller med `controls: false`, läser kortet bara. Står pumpen i manuellt driftläge, eller är skuggläge på, står det varför börvärdet inte skickas. Kommandot skrivs i Historik som Home Assistant.

## 1.2.215 (2026-12-04)
- **Ledtid för värmen: börvärdet byts före prisskiftet (#689).** Värmepumpen styr på gradminuter och kompressorn svarar först en halvtimme till flera timmar efter ett börvärdesbyte. Under Värmepump kan börvärdet sänkas ett antal minuter före dyr el och höjas före billig el. Båda är av tills de fylls i. Golvvakten, rampen och tillsatsvakten gäller som vanligt.

## 1.2.214 (2026-12-04)
- **Deye och Sunsynk: skuggrecept för batteriläget (#395).** En Deye eller Sunsynk som Home Assistant kan läsa men inte styra loggar vilket registerläge EnergyWizard skulle valt: självförbrukning, håll utan urladdning, eller laddning från nätet. Inga register skrivs, och ampere gissas inte ur watt. Styrningen lämnas i samarbete tills en installation verifierat den.

## 1.2.213 (2026-12-04)
- **Nattladdning för en box som bara kan på eller av (#645).** En GARO GLB kan stå på, av eller enligt sitt eget schema. I husets konfiguration (`night_charge`) väljs hur många av nattens timmar som ska vara på, de billigaste. Övrig tid är boxen av. Inget skrivs förrän styrningen slås på, och inte om ett pris i nattfönstret saknas. Under en vald timme krävs minst 6 A ledigt på säkringen.

## 1.2.212 (2026-12-04)
- **Kostnad per del och varmvatten på årets förbrukning (#603).** Elbil, värmepump, spabad, varmvatten och övrigt visar köpt el och vad den kostade de minuterna. Saknas priset är kostnaden tom. Varmvatten kommer från sin egen mätare och tas ur övrigt.
- **Värmepumpens driftläge syns igen.** Sidan frågade motorn, men frågan hade tappat bort sig när årsförbrukningen lades till.
- **Värmen och spabadet räknar elstödet som ett lägre pris (#606).** I en månad där stödet kan gälla är en sparad kilowattimme värd stödet mindre, så börvärdet sänks inte lika långt när elen redan är dyr. Vilka timmar som är billiga och dyra är desamma.

## 1.2.211 (2026-12-04)
- **Laddboxen kopplas till bilen som entiteten namnger (#597).** En valfri entitet per laddbox, `vehicle_entity`, har bilens id eller namn som tillstånd. Den kopplingen gäller, och en tom entitet betyder att ingen bil är känd. EnergyWizard räknar om laddplanen när värdet ändras. Laddboxar kan ligga i en egen lista, `chargers`, i stället för under en bil. Utan entiteten är kopplingen som förut.

## 1.2.210 (2026-12-04)
- **FoxESS H3 loggar ett skuggrecept utan att skriva register (#395).** När Home Assistant kan läsa batteriet men inte har lägen kan samarbetsläget tala om självförbrukning (44000 = 0 och 41000 = 0) och håll utan urladdning (41008 = 0 i 30 sekunder). Laddning, urladdning och vila tigs, eftersom receptet inte kan uttrycka dem. Installationens egna soc-gränser och urladdningsström namnges inte. Inga register skrivs. En FoxESS som redan har lägen styrs som förut.
- **Hemma och Borta i appen, på webben och i Home Assistant-korten (#557).** Hus-sidan och värmepumpssidan har Hemma och Borta. Med MQTT påslaget får huset väljaren `select.energywizard_away_mode`, och Hemmet-kortet och Värme-kortet visar den som knappar. Borta frostskyddar huset till 15 °C, stänger varmvatten och låter spabadet svalna. Utan väljaren, eller med `controls: false`, läser kortet bara. Står pumpen i manuellt driftläge, eller är skuggläge på, står det varför börvärdet inte skickas. Kommandot skrivs i Historik.
- **Batteriet köper till spotpris minus elstöd och säljer till spotpris (#606).** I en månad där stödet kan gälla räknar batteriets plan köpet lägre med stödet per kWh, medan försäljningen är oförändrad. Det gör att batteriet laddar mer på billiga timmar och säljer mer när priset är högt. Vilka timmar som är billiga och dyra för värme, spabad och elbil ändras inte.

## 1.2.209 (2026-12-04)
- **Smarta pluggar räknar undviken el (#217).** En plugg som EnergyWizard själv har stängt av, och som har en effektgivare, räknar uppskattad kWh och kostnad ur senaste effekten medan den var på. Saknas effekt eller pris, eller är glappet längre än tre minuter, räknas det glappet inte. Styrningen ändras inte. Räkningen nollställs vid omstart.

## 1.2.208 (2026-12-04)
- **Inga falsklarm om att huvudloopen står still (#643, #716-#720).** Frös containern, sov datorn eller hoppade klockan
  (NTP) rapporterades det som ett stillestånd på en slumpmässig rad. Vakttråden mäter nu sitt eget varv med den monotona
  klockan och hoppar över kontrollen efter en paus eller ett klockhopp. Databasanslutningen får också en tidsgräns på
  10 s i stället för operativsystemets flera minuter.
- **Home Assistant: 502/503 vid omstart är inte längre ett programfel (#629).** Ett 4xx-svar visar nu HA:s eget
  felmeddelande, så att det syns vilken entitet eller vilket värde HA avvisade.
- **Elbil: kostnad även utan effektgivare (#578).** Har laddboxen bara en sessionsmätare räknas energin och kostnaden ur
  den, i stället för 0 kWh och 0 kr.
- **Konfiguration → Bilar: den sparade skanningen ser inte längre ut som gällande inställning (#604).** Bilarna från
  en gammal skanning fälls ihop; det som gäller står under Bilar i house_config.yaml.
- **Batteri i samarbete: förklarar hur man låter EnergyWizard styra (#714).** Beslutstexten säger nu att man sätter
  `control: styr` under `battery` i house_config.yaml.

## 1.2.207 (2026-12-02)
- **Tidslinjens "nu"-linje hamnar rätt timme.** Linjen och skuggningen av kommande timmar placerades på samma klockslag ett eller två dygn fram, eftersom klockslagen upprepas över dygnen. Nu används timmens plats i stället.

## 1.2.206 (2026-12-01)
- **Rampen gäller nu även när huset är under golvet.** Efter ett glid höjs börvärdet där högst 2 °C per 15 minuter i stället för
  direkt till målet, så att gradminuterna inte rasar och elpatronen inte går in (30 nov gick den 2,5 timmar efter ett sådant hopp).
  Är de kallaste rummen nere vid din minimitemperatur + 0,5 °C gäller ingen ramp: där går komforten före. Steget kan ändras med
  `heat_ramp_step_cold`.

## 1.2.205 (2026-12-01)
- **Besparing per installation i Installationer.** Dygnsrapporten i telemetrin tar med vad prisstyrningen sparat denna
  månad och sedan start, avrundat till hela tiotal i husets valuta (samma siffra som besparingskortet). Installationer
  visar den per hus och summerat överst. README:s lista över vad telemetrin skickar är uppdaterad.

## 1.2.204 (2026-12-01)
- **Inloggning med å, ä eller ö i fel lösenord gav ett serverfel.** En felaktig gissning med svenska tecken blev "500" i stället för "Fel användarnamn eller lösenord". Rättat i webben, mobilappen och telemetrin.

## 1.2.203 (2026-12-01)
- **Batteriplanen räknar med huvudsäkringen och elbilens kvartar.** Planen planerar inte längre nätladdning som säkringen inte ger plats för, och batteriet får ladda med det som blir över medan elbilen laddar (förut höll det alltid). Utan färsk säkringsdata är allt som förut. Förslag av Lars Frisk.
- **Tidslinjens tooltip visade fel timme över banorna.** Håller du muspekaren över ett färgat fält i banorna visas nu rätt klockslag. Rättning av Lars Frisk.

## 1.2.202 (2026-12-01)
- **Release-kanaler: `:dev` och `:stable`.** Bilderna får taggen `:dev` (samma som `:latest`, ett tydligare namn) och en ny manuell promovering flyttar en vald version till `:stable` när den provats. `:latest` är oförändrad.

## 1.2.201 (2026-12-01)
- **Release-kanaler: grunden.** Versionskontrollen känner nu till kanalerna `dev` (standard, som förut) och `stable` (`EW_CHANNEL=stable`). Stable följer en pekare på webbplatsen och påstår ingenting om pekaren saknas. Ingen ändring för dig om du inte väljer stable.

## 1.2.200 (2026-12-01)
- **Core får ett eget API (av som standard).** Första delen av steg 6: ett skrivskyddat API som motorn publicerar sitt senaste beslut i. Det är av om du inte slår på det (`EW_CORE_API=1`) och startar inte utan token (`EW_CORE_API_TOKEN`). Ingenting ändras i hur huset styrs.

## 1.2.199 (2026-11-30)
- **Saknas en rumsgivare får huset inte glida djupt.** Om en vald rumsgivare inte svarar är ett rum okänt, och motorn kunde låta huset glida mot 15 °C på de varma givarnas värden. När givarna kom tillbaka visade de kalla rum, och återhämtningen gav elpatron i timmar. Nu begränsas glidet till 18 °C medan någon givare saknas (`heat_missing_min_sp`), och loggen säger hur många som saknas.

## 1.2.198 (2026-11-30)
- **Värmen höjs stegvis efter ett glid, så att elpatronen inte går in.** Efter timmar på lågt börvärde (15–18 °C) hoppade rumsåterkopplingen direkt till 21 °C, och gradminuterna rasade så att tillsatsen (9 kW) startade. Nu höjs börvärdet högst 1 °C per 15 minuter (`heat_ramp_minutes`, `heat_ramp_step`; av tills det sätts). Nedåt gäller direkt, och när de kallaste rummen är under golvet höjs det direkt: komforten går först.

## 1.2.197 (2026-11-30)
- **"Temp ute" på startsidan följer nu pumpens utegivare.** Siffran kommer från pumpens egen givare (senaste värdet från de senaste 15 minuterna) i stället för väderentitetens prognossiffra. Saknas ett färskt värde används väderentiteten som förut.

## 1.2.196 (2026-11-30)
- **Temperaturen visas inte längre som "-0°".** Hälsningsraden i appen visade "-0° (-0–2°)" när det var strax under noll ute. Nu står det "0° (0–2°)", och samma sak gäller bilens utetemperatur och mätvärdena på webben.

## 1.2.195 (2026-11-27)
- **Kort för varmvatten och spabad i Home Assistant (#558).** Ett nytt kort visar tankens temperatur, badets temperatur, nästa badtid och om uppvärmningen är planerad. Under en badtid står det att badet hålls varmt och när den slutar. Inom 36 timmar planerar EnergyWizard uppvärmningen inför badtiden. Längre bort planeras den inte än, och en tid som saknas visas inte som noll. Kortet läser bara.

## 1.2.194 (2026-11-27)
- **Kort för ekonomi i Home Assistant (#558).** Ett nytt kort visar köpt och såld el för idag, de senaste 7 dagarna och den här månaden, med snittpris, plus sparat genom tajmning och vad styrningen gett utöver ett batteri i självförbrukningsläge. Samma formler som Ekonomisidan och appen. Dagar utan pris eller effekt räknas inte som noll, och en period utan sådana dagar visas som tom, inte som 0 kr. Saknas jämförelsen mot självförbrukning (inget batteri, avstängd styrning eller för lite mätdata) visas den raden inte. Sedan start är kvar på startsidan och ingår inte i kortet.

## 1.2.193 (2026-11-27)
- **Ekonomi månad för månad och år för år (#599).** Vid sidan av Idag, 7 dagar och Månad finns Månader och År. Korten och diagrammen visar köpt el, såld el, netto och sparat genom tajmning för den valda perioden, från första dagen med data till och med idag. En månad eller ett år utan mätvärden är tom, inte noll. Diagrammen för de senaste 31 dagarna är kvar när Idag, 7 dagar eller Månad är valt.

## 1.2.192 (2026-11-27)
- **Välj själv vilken sensor som är bilens laddnivå (#596).** Entitetsväljaren visar bilens batterisensorer, med värdet de har just nu. Traktionsbatteriet är förvalt. Under Inställningar kan du byta sensor direkt när installationen sparar från webben, till exempel om en Kia eller Hyundai fått 12 V-batteriet. Bytet skriver bara den raden i `house_config.yaml`.

## 1.2.191 (2026-11-27)
- **Drivrutinerna når resten av EnergyWizard genom en enda modul (inget ändras för dig).** Förarbete inför att drivrutinerna flyttas till ett eget repo: de importerar inte längre motorns moduler direkt, utan hämtar dem från `drivers/host.py`. Beteendet är exakt detsamma. Tester håller sömmen tät. Se `docs/uppdelning/PLAN.md`.

## 1.2.190 (2026-11-27)
- **Planeringen kan köras som en egen process i skuggläge (för utvecklare, av som standard).** Med miljövariabeln `EW_PLANNER_MODE=shadow` startar motorn en andra, tyst planerarprocess och jämför dess beslut med det vanliga, i bakgrunden. Det vanliga beslutet styr fortfarande, inget skickas dubbelt och motorn väntar aldrig på den nya processen. Skillnader loggas. Utan inställningen (`local`) är allt som förut. Detta är ett första steg i uppdelningen av EnergyWizard i delar, och kostar ungefär lika mycket minne som motorn en gång till när det är på. Se `docs/uppdelning/PLAN.md`.

## 1.2.189 (2026-11-27)
- **Easee-konto och laddboxens egen historik, under Elbil (#605).** Skriv in Easee-kontot en gång. EnergyWizard hämtar laddboxens månadssummor (kWh, och kostnad när Easee har en) och visar dem per år, med jämförelse mot samma månader förra året. Siffrorna är laddboxens mätare och gäller före den uppskattade elbilslasten. Lösenordet sparas på samma ställe som nyckeln till Home Assistant och visas aldrig igen. Historiken hämtas högst en gång per dygn, eftersom Easee bara tar emot några sådana frågor i timmen. Senaste timmen kan saknas.

## 1.2.188 (2026-11-27)
- **Årets elförbrukning (#603).** Elförbrukning visar använd och köpt el per månad, fördelningen på elbil, värmepump, spabad och övrigt, och vintrarna november–mars. En månad utan mätning är tom, inte noll. Prognosen för hela året är lägsta och högsta utifrån tidigare år, skalad efter hur årets färdiga månader avvikit.

- **Kort för sol och batteri i Home Assistant (#558).** Ett nytt kort visar solproduktionen just nu, prognosen för resten av idag och för imorgon, batteriets laddnivå och effekt, och om planen laddar, sparar, laddar ur eller säljer. Prognosen är samma solprognos som planen redan använder. Saknas en uppmätt laddnivå används planens nivå. Hus utan sol och batteri får en tom rad. Hemmet, Värme och Bil är oförändrade.

## 1.2.187 (2026-11-27)
- **Ekonomisidan har perioden Totalt (#599).** Vid sidan av Idag, 7 dagar och Månad summeras köpt el, såld el, netto och sparat genom tajmning sedan EnergyWizard började mäta. Samma formel som de andra perioderna. Dagar utan pris eller effekt räknas inte som noll, och raden säger hur många dagar som ingick och från vilket datum. Diagrammen är kvar som senaste 31 dagarna. Månad för månad och år för år är kvar.

## 1.2.186 (2026-11-27)
- **Kupétemperaturen syns under Bil (#610).** Bilfliken i appen och Elbil på webben visar hur varmt det är i bilen, även när kupévärmen är av. Temperaturen tas från bilens egen temperaturgivare om den finns, annars från climate-entitetens current_temperature. Saknas båda visas ingen temperatur.

## 1.2.185 (2026-11-27)
- **Solis RC håller kvar reservnivån (#615).** När batteriet låg på reservnivån skrev EnergyWizard håll en gång och förnyade det inte. Solis släpper fjärrstyrningen efter RC Timeout (5–7 minuter) och batteriet laddade då ur under reservnivån. Håll på reservnivån skrivs nu om lika ofta som övriga håll. En laddning eller urladdning som ännu inte hunnit bytas till håll förlängs inte. Övriga säkerhetsregler (gammal data, säkring, effekttak och laddtak) förnyas fortfarande inte.

## 1.2.184 (2026-11-27)
- **Dubbletter i telemetrins husöversikt (#614).** Två orsaker rättade i insamlaren: (1) en ominstallation där användaren ändrat huvudsäkringen (25 A till 20 A) räknades som ett nytt hus, eftersom säkringen ingick i husets utrustningsavtryck. Säkringen är en inställning och ingår inte längre. (2) En testkopia av ett hus utan versionsnummer som körde samtidigt med det riktiga räknades som ett eget hus. Den slås nu ihop med det riktiga huset om utrustningen är exakt densamma. Två riktiga installationer slås aldrig ihop bara för att de är samtida.
- **Vakt mot nya dubbletter i husöversikten.** Insamlaren markerar nu två aktiva hus som ändå har exakt samma utrustning (minst sju delar) som "Misstänkt dubblett" på Installationer, så att en ny orsak syns direkt i stället för att räknas som flera hus. Korta testkörningar (hörda under högst 30 minuter och tysta i över sex timmar) räknas inte längre som hus.

## 1.2.183 (2026-11-27)
- **Total nytta sedan start, post för post, på startsidan.** Förut visade startsidan bara prisstyrningen. Nu finns en komplett uppställning: prisstyrning av köpt el, solel som huset använt (värderad till vad den hade kostat att köpa, med moms, nätavgift och skatt), såld solel, och därav sol som gick till elbil och spabad (visas men räknas inte dubbelt). Summan lägger ihop posterna. Prisstyrningen är det EnergyWizard styr, solposterna är vad solcellerna ger med eller utan styrning. Posterna för sol visas bara om huset har solceller. I appen: tryck "Se alla poster". Gäller alla installationer. Hela historiken läses i en bakgrundstråd (flera sekunder), så sidan blir inte långsammare: summan dyker upp när den är klar och uppdateras var 30:e minut.

## 1.2.182 (2026-11-27)
- **Mindre elpatron (tillsats) i värmen utan att huset blir kallare.** Analys av veckan: varje gång tillsatsen gick hade rumsåterkopplingen satt börvärdet till 23-25 °C, vilket ger en beräknad framledning på 50-55 °C medan kompressorn bara levererar 43-47 °C. Gradminuterna rasar mot -1190 och elpatronen kopplas in. Mätt över 30 dygn gav börvärde 21 4 % tillsats, 22 10 % och 23 82 %, medan framledningen var densamma. Nu (1) lär sig EnergyWizard varje dygn ur loggen högsta börvärdet pumpen klarar utan tillsats vid aktuell utetemperatur (lärt kapacitetstak, bara med rumsåterkoppling på), och (2) gradminutvakten gäller i alla lägen: vid gradminuter under -600 sänks börvärdet så att pumpen hämtar sig, om de kallaste rummen har marginal till golvet. Gränsen kan ändras med `heat_aux_guard_dm`.
- **Tillsatsen senaste 7 dagarna syns överst på Värmepump-fliken** (tid, uppskattad energi och kostnad), och i appen under Värme inne.
- **Startsidan visar vad som sparats sedan EnergyWizard startade.** En ny period "Totalt" vid sidan av Idag, 7 dagar och Månad, och en rad "Sparat sedan start" under siffran, i appen och webben, för alla installationer (samma formel som övrigt).
- **Publika sidans besparingssiffror uppdateras igen (#616).** Den nattliga publiceringen pushade från driftkatalogen (en annan gren) och avvisades varje natt sedan 13 november. Den går nu via en egen ren klon.

## 1.2.181 (2026-11-27)
- **Veckobrevet kommer från "EnergyWizards skapare".** Avsändarnamnet i veckobrevet och i bekräftelsemejlet är nu "EnergyWizards skapare", i stället för en funktionsadress. Texten längst ner säger redan att det är skaparen som är personuppgiftsansvarig.

## 1.2.180 (2026-11-24)
- **Återbetalning av solcellerna, under Solceller (#599, #602).** Se hur mycket solcellerna sparat och tjänat månad för månad, år för år och totalt, hur många procent av anläggningen som är betald och hur lång tid som återstår. Nyttan är besparingen på egenanvänd el (elpris, påslag, överföring och energiskatt) plus intäkten för såld el (med nätnytta) plus skattereduktionen, som räknas till och med ett slutdatum du anger (2025-12-31 i Sverige). Fasta avgifter och effektavgift räknas inte. Du anger vad anläggningen kostade och när den startade. EnergyWizard räknar med sina egna mätvärden, minut för minut, med dina elpris- och avgiftsinställningar. För tiden innan kan du läsa in månadsuppgifter från en CSV-mall (knappen **Ladda ner mall**), och en månad du skrivit in går alltid före de egna mätvärdena. Färdiga månader sparas och ändras inte när du senare ändrar avgifterna. Solens och nätets mätare avviker några procent från växelriktaren och nätägaren, och egenanvänd el är skillnaden mellan dem, så EnergyWizard kalibrerar mot de månader du skrivit in (minst tre) och säger det på sidan. Tid kvar räknas på nyttan de senaste 12 månaderna.

## 1.2.179 (2026-11-24)
- **Veckobrev med nyheter, om du vill (valfritt).** En liten rad längst ner på appens första sida (och Inställningar › Appen, installationsguiden och System på webben) där du kan skriva in din e-postadress för att få en kort sammanfattning av nyheterna i EnergyWizard varje torsdag kl 11. Du bekräftar via ett mejl och kan avsluta med länken i varje brev eller i appen. Adressen används bara till veckobrevet, lämnas inte vidare, raderas när du avslutar och kopplas inte till telemetrin. Raden går att klicka bort. Veckobreven ligger också som en egen flik, **Nyheter**, i appen och webben för alla (även familj och gäst), så att du kan läsa dem utan att anmäla dig. Mejlet kommer på svenska, engelska eller tjeckiska efter appens språk. Se `newsletter/README.md`.

## 1.2.178 (2026-11-24)
- **Kupévärme med två tider per dag och olika tider varje veckodag**, som laddschemat. Till exempel morgon kl 06:45 och hemresa från jobbet kl 16:30, och en annan tid på onsdagar. I webben under Elbil och i appen under Planen finns sju rader med två tider vardera (på/av och klockslag), en knapp "Samma som måndag alla dagar", och temperatur och "Håll varm" som gäller bilen. Hålltiden räknas från varje tid. Befintliga inställningar flyttas över automatiskt: den gamla tiden gäller som första tid alla dagar (#598).

## 1.2.177 (2026-11-24)
- **Håll varm fungerar även utan laddkabel.** En urdragen kabel avslutar inte längre hålltiden, så värmen kan hållas medan du hämtar bilen. Hålltiden avslutas bara när bilen flyttas från huset.
- **Kupévärmen räknar ut när den ska starta så att bilen är varm vid din tid.** Förut en fast tid ur utetemperaturen. Nu lär sig EnergyWizard hur många minuter per grad varje bil behöver (ur bilens egna värmepass i loggen) och räknar på hur kall bilen är just då, så en kall bil startar tidigare än en ljummen. Bilens kupétemperatur kan vara gammal, så den kapas till högst 5 grader över utetemperaturen. Har bilen för få mätbara värmepass används den gamla grundmodellen. Loggen visar hur lång tid som behövs och varför (#598).

## 1.2.176 (2026-11-24)
- **Håll bilen varm en vald tid efter sluttiden (kupévärme).** Ny inställning per bil, "Håll varm efter tiden" (0 minuter till 6 timmar, av som standard), i webben under Elbil och i appen under Planen. Är bilen varm kl 06:45 men du kommer kl 07:10 värmer EnergyWizard igen när kupén svalnat mer än en grad under måltemperaturen, och stänger av den när den är varm. Hålltiden avslutas när du hämtat bilen: när laddkabeln dras ur efter att den varit inkopplad, eller när bilen flyttas från huset. Bilar som aldrig kopplas in avslutas inte av en signal utan håller på hela tiden. En sovande bil kan visa gammal kupétemperatur, då startar inte värmen igen (#598).

## 1.2.175 (2026-11-24)
- **Bilens laddnivå: 12 V-batteriet väljs inte längre före traktionsbatteriet.** Kia och Hyundai har både "Car battery level" (12 V) och "EV battery level" (laddnivån), och guiden kunde ta fel. Namn som 12 V, auxiliary och car battery går sist, och namn som EV battery eller state of charge går först (#596).
- **Nätverksfel mot Home Assistant i styrfunktionerna är varningar, inte fel.** När HA var nere, startade om eller hade en ogiltig adress skrevs ❌ för spabadets plugg, Gecko-temperatur, SolarEdge-gräns m.fl., och varje sådant blev ett automatiskt GitHub-ärende (#588-#595). Nu är det ⚠️. HTTP-fel som 401 och 500 är fortfarande fel.

## 1.2.174 (2026-11-23)
- **Emaldo-förinställning (ny, ej provad på riktigt batteri).** Installationsguiden känner igen Emaldo-batterier via `wertigpar/ha-emaldo` och föreslår styrning med integrationens 15-minuterspass (`emaldo.set_slot_range`, ladda mot 100 % eller ladda ur), omskrivet var femte minut. Slutar EnergyWizard skriva tar batteriets eget schema över efter högst 30 minuter. Batterieffektens tecken (plus = urladdning) och nätmätaren (`power_store_grid_power`, inte husets last) väljs rätt. Börja i skuggläge. Tack till testaren i #580.

## 1.2.173 (2026-11-23)
- **Tillsatsen syns i mobilappen.** På Hus-sidan, under Värme inne, visas en röd rad när värmepumpen går på tillsats (steg, procent och hur länge den gått idag), och annars hur många minuter den gått idag. Bara för pumpar som rapporterar tillsatsen (Thermia Diplomat via Husdata).
- **Värmepumpsrutan i flödesbilden (Just nu) visar tillsats eller ingen tillsats**, till exempel "Går · inne 21,6 °C · ingen tillsats" eller "tillsats 1 34 %". Samma ruta finns på webben, i appen och i Home Assistant-kortet.

## 1.2.172 (2026-11-23)
- **Tillsatsen (elpatronen) syns i realtid.** Thermia Diplomat via Husdata visar tillsats steg 1 och steg 2 samt hur mycket tillsatsen går (register 26, 27 och 31). Motorn läste redan värdena men sparade dem inte. Nu loggas de, och fliken Värmepump har en färgremsa för senaste 24 timmarna: vilar, värme, varmvatten, tillsats 1 och tillsats 2 (röd).
- **Notisen om tillsats kommer nu när den slår på**, inte först när pumpens timräknare stiger. En notis per tillsatsperiod, ny först när tillsatsen varit av i tio minuter. Pumpar utan de registren använder som förut räknarna.

## 1.2.171 (2026-11-23)
- **Notis när värmepumpen kör på tillsats (elpatron).** Pumpen har egna räknare för tillsatsdrift. Stiger någon av dem skickas en notis med gradminuter och elpris (kategorin Värmepump, kan stängas av under Notiser). Räknaren tickar i hela enheter, så notisen kommer när räknaren stiger och inte i samma sekund tillsatsen kopplas in.

## 1.2.170 (2026-11-23)
- **Tillsatsvakt i rumsåterkopplingen.** När elen är dyr och värmepumpen redan ligger på −700 gradminuter eller lägre (pumpen kopplar in elpatronen nära −1200) höjer EnergyWizard inte längre börvärdet över golvet. Höjningen kräver mer än kompressorn orkar och bara tillsatsvärmen kan leverera, och den kostade en Thermia-ägare ca 150 kr på nio dygn. Gränsen kan ändras med inställningen `heat_aux_guard_dm` (standard −700). Under golvet gäller den hårda stoppen som förut.

## 1.2.169 (2026-11-23)
- **Systemtestets laddboxtest använder 8 A i stället för 6 A.** Mot en riktig Easee med en Tesla startade bilen på ungefär tio sekunder med 8 A (och 16 A), men inte alls med 6 A, trots att kommandona gick fram. Testet kan då inte skilja ett startproblem från ett fel i boxen.

## 1.2.168 (2026-11-23)
- **Systemtestets laddboxtest väntar fyra minuter i stället för 90 sekunder** på att strömmen ska synas. Easee styrs via molnet, och strömmen syntes vid ett skarpt test först efter ett par minuter. Förklaringen när ingen ström kommer visar nu också laddboxens status och väntetiden.

## 1.2.167 (2026-11-23)
- **Systemtestets laddboxtest slår på laddboxen som motorn gör.** En Easee som står på `awaiting_start` fick förut bara en strömgräns och började aldrig ladda, så testet hade felaktigt rapporterat att ingen ström kom. Nu får den ett på-kommando precis som motorn ger.
- **Systemtestet hittar varmvattentemperaturen även för Thermia** (värdet heter `water_temp_top` där). Förut varnade det felaktigt att varmvattnet saknades, fast det syns i grafen.

## 1.2.166 (2026-11-23)
- **Systemtestet ändrar Thermia-pumpens börvärde 1 °C i stället för 0,5 °C.** Pumpen sparar bara hela grader, så 15,5 läses tillbaka som 15 och testet såg aldrig sin ändring (hittat vid ett skarpt test: skrivningen gick igenom men värdet ändrades inte). Drivrutiner kan ange sitt eget steg (`room_target_step`).

## 1.2.165 (2026-11-23)
- **Systemtestet pausar motorns egen skrivning till värmepump, spabad och laddboxar medan det provar dem** (som det redan gjorde för batteriet). Förut skrev motorn tillbaka sitt eget värde inom en minut, så testet av värmepumpens börvärde kunde aldrig se sin ändring. Hittat vid ett skarpt test på en Thermia via Husdata. Börvärdet läses nu som ett enda register (`pump.read_room_setpoint`) i stället för hela registerkartan, eftersom H66-gatewayen bara tål en klient åt gången.

## 1.2.164 (2026-11-23)
- **Testa ditt system kan nu prova styrningen av Thermia-värmepumpar (Husdata).** Rumsbörvärdet läses ur pumpens register (`room_temp_setpoint`), så testet kan ändra det 0,5 °C, läsa tillbaka och sätta tillbaka det. Förut hoppades testet över eftersom drivrutinen inte kunde läsa tillbaka börvärdet. Spabadstestet är körd på en riktig Gecko (Spabad: 38,5 till 39 och tillbaka, bekräftat).

## 1.2.163 (2026-11-23)
- Testa ditt system: luft mellan etikett och värde i resultatlistan, och texten om att något "satts tillbaka" visas bara när ett styrtest faktiskt ändrat något. Sammanfattningen säger inte längre "läsningar" två gånger.

## 1.2.162 (2026-11-23)
- **Testa ditt system: färre falsklarm i läsningarna.** Skyddssensorer (på/av) flaggades som "inte ett tal", och sensorer som står still med rätta (bil som sover, laddbox som inte laddar, målvärden, inställningar) flaggades som gamla. Nu varnas för gammal data först efter 12 timmar och aldrig för börvärden, inställningar eller 0 W, och okända värden på sådant som bara har värde under körning räknas inte som problem.

## 1.2.161 (2026-11-23)
- **Testa ditt system testar nu allt du valt, inte bara batteriet.** Del A läser av alla valda entiteter och drivrutiner (värmepump, spabad, solceller, batteri, elmätare, bilar, laddboxar, maskiner, väder) och säger vad som saknas, inte svarar, är text där tal väntas, orimligt eller gammalt, utan att skicka något. Det fångar bland annat en laddbox utan effektsensor (0 kr i kostnadskortet) och valda givare som aldrig används. Del B är valfria styrtester du kryssar i: batteri (håll, ladda, ladda ur), värmepump (rumsbörvärdet ändras 0,5 °C), spabad (målvärdet ändras 0,5 °C) och laddbox (6 A i högst 90 s, bara om bilen är inkopplad och inte laddar). Varje test läser tillbaka och sätter alltid tillbaka det som ändrats, även efter en omstart mitt i. Värmepumpen provas bara om börvärdet går att läsa tillbaka. Se `docs/system-test.md`. **Styrtesterna är inte provade mot riktig hårdvara**, bara med tester.

## 1.2.160 (2026-11-23)
- **Varmvattenraden i Översikten säger det verkliga läget (#583).** Den stod "14 dagar passerade – Tvingande körning till 60°C" varje varv, med gränsen i stället för det verkliga antalet dagar, och även i skuggläge där inget skickas. Nu står antal dagar sedan varmvattnet senast mättes på legionellatemperaturen (eller att det aldrig mätts), och i skuggläge att ingen tvingande körning skickas.
- **Inställningarna kraschar inte efter en uppgradering (#585).** När en ny version lägger till en kolumn i inställningstabellen kunde motorns långlivade databasanslutningar fortsätta felas med "cached plan must not change result type" tills motorn startades om. Anslutningspoolerna förbereder nu aldrig frågor på servern.

## 1.2.159 (2026-11-22)
- **Färre falska "batteriet följer inte"-notiser.** Säger batteriets drivrutin att batteriet just nu inte kan ge eller ta emot effekt (FTW-drivrutinernas `available_charge_W` / `available_discharge_W`, t.ex. kall cell eller BMS-tak) och batteriet står still, räknas det som begränsat av batteriet och ingen varning skickas. Fel riktning varnar som förut, och står batteriet still fast drivrutinen säger att det kan ge effekt varnar det också som förut. Ändrar bara varningen, aldrig styrningen. Idén kommer från FTW 0.167.0-beta.1.

## 1.2.158 (2026-11-22)
- **Står motorn still får du veta var.** En vakttråd ser efter motorns livstecken var 30:e sekund. Har huvudloopen inte gett livstecken på 15 minuter (och ingen uppgift är med flit upptagen, som veckans backtest) skriver den **en gång** i loggen och skickar som felfall **var huvudtråden står** (fil, rad och funktion, aldrig värden eller sökvägar) tillsammans med anropskedjan, och skriver när det löst sig. Så går det att se vad som hänger sig, till exempel ett nätverksanrop utan tidsgräns, i stället för att gissa. Vakten **startar inte om** något: en omstart kan ge loopar om orsaken är Home Assistant eller databasen, och först när vi sett hur ofta det händer på riktigt går det att avgöra om och hur en omstart ska ske. Containerns hälsa (`unhealthy` efter 10 minuter, 1.2.149) är oförändrad.

## 1.2.157 (2026-11-22)
- **Testa ditt system**: en knapp som kontrollerar att batteriet gör som EnergyWizard ber om (håll, ladda, ladda ur, högst 1 kW, högst två minuter per steg) och sedan sätter tillbaka allt. Den erbjuds som **sista steget i installationsguiden**, efter att installationen och alla val sparats, och finns kvar under *System*. Kräver att batteriet står på `styr`, skickar riktiga kommandon även i skuggläge (bara från testet) efter en bekräftelse, och återställer batteriet även efter en omstart mitt i. Resultatet kan skickas till utvecklaren med en referens, så att vi får veta om en förinställning inte fungerar på riktig hårdvara. Se `docs/system-test.md`. **Ej provat mot ett riktigt batteri**, bara med tester.

## 1.2.156 (2026-11-22)
- **Automatiskt laddschema skriver inte längre över din laddnivå med 100 % (#576).** När en bil kopplas in utan något aktivt framtida schema skapas ett nytt för nästa avfärd. Det fick alltid 100 % och skrev över dagens sparade rad, så den som satt 50 % fick tillbaka 100 % varje gång. Nu behålls din nivå: dagens sparade nivå om den är lägre än 100, annars den vanligaste lägre nivån bland bilens övriga dagar, annars 100.
- **`generic_climate` läser nu ute-, framlednings-, retur- och varmvattengivare samt effekt (`power_w`) om de står under `heat_pump.entities` (#577).** Förut lästes bara climate-entiteten och resten ignorerades tyst. Effekt i W eller kW summeras.

## 1.2.155 (2026-11-22)
- **EnergyWizard lär sig när ni badar och föreslår badtider.** Varje bad registreras (spabadets "i bruk"-sensor `spa.entities.in_use`, eller ett snabbt temperaturfall, samma tolkning som notisen om öppet lock). Under *Badtider* i appen står ett förslag ("Ni har badat 4 gånger sedan 1 nov. Förslag: söndagar 17:00–22:30 …") med knappen *Använd förslaget*, som bara fyller i formuläret: inget ändras förrän du trycker Spara. Det behövs minst 3 bad, annars står det rakt ut att underlaget är för litet. Webbens API har samma förslag (`spa.bath_suggestion`).
- Upptäckten hittar "i bruk"-sensorn för Gecko.

## 1.2.154 (2026-11-22)
- **Notis när spabadet rapporterar ett nytt fel** (Gecko: felkodssensorn, `spa.entities.error`, hittas nu av upptäckten). Första avläsningen sparas utan notis, och sedan meddelas bara när felet ändras till ett annat. Ett fel som står kvar i dagar (Geckos "OverTemp" nollställs inte av sig själv) larmar alltså inte om och om igen. Otillgänglig sensor räknas inte som ändring. Kategori: Spabad.

## 1.2.153 (2026-11-22)
- **Gecko-badets övriga entiteter hittas även om någon döpt om dem (#570).** Upptäckten letade syskon bara via namnstammen (`climate.<bad>_heater` → `sensor.<bad>_current_temperature`). Har du döpt om en entitet, så att climate heter `climate.spabad_heater` men sensorerna `sensor.spa_xxx_current_temperature`, hittades de inte. Nu räknas allt i samma Home Assistant-enhet som badets climate-entitet som syskon, och namnstammen används som komplement. Det du valt själv ändras fortfarande aldrig.

## 1.2.152 (2026-11-22)
- **Versionsnumret syns under System** i webben (stort överst på uppdateringskortet): tilläggets version eller Docker-bildens nummer.

## 1.2.151 (2026-11-22)
- **Gecko-spabadet visar temperatur och går att styra, även om det upptäcktes automatiskt (#570).** Upptäckten kopplade bara badets climate-entitet som "temperatur" (dess tillstånd är text som "heat", inte en siffra) och hittade aldrig badets temperatursensorer, `water_heater` eller ekonomiläge. Då fick motorn ingen temperatur, räknade badet som offline varje minut och kunde inte sätta måltemperatur eller ekonomiläge. Nu hittar upptäckten hela badet via dess namnstam (till exempel `climate.<bad>_heater`, `sensor.<bad>_current_temperature`, `sensor.<bad>_target_temperature`, `water_heater.<bad>_heater` och `switch.<bad>_economy_mode`), och motorn **kompletterar en redan sparad konfiguration på samma sätt**, så ett bad som redan är inlagt börjar fungera utan att du skriver om något. Det du valt själv ändras aldrig. Dessutom läses temperaturen ur climate-entitetens attribut när ingen sensor finns.
- **EnergyWizards egna sensorer väljs aldrig som källa.** Spabadets effektsensor valdes automatiskt som `sensor.smartbox_effekt_spa`, alltså vår egen publicerade utdata, som då matades tillbaka in. Upptäckten hoppar nu över allt som heter `smartbox_*` eller `energywizard_*`, i alla kategorier, och en redan sparad konfiguration släpper dem också. Vill du ange badets effektsensor själv, se avsnittet om spabad i tilläggets dokumentation.
- **Översättning av Sigenergy-noten i guiden** på engelska och tjeckiska (saknades i 1.2.150 och fällde översättningstestet).

## 1.2.150 (2026-11-22)
- **Sigenergy föreslås nu i guiden** (via TypQxQ/Sigenergy-Local-Modbus): Remote EMS-brytaren blir `enable_switch` och "Remote EMS control mode" lägesväljare, med lägena Maximum Self Consumption (auto), Command Charging (Grid First) och Command Discharging (ESS First), bara de som väljaren erbjuder. Det finns inget "håll"-läge. **Ej verifierat mot en riktig Sigenergy:** slå på skuggläget först. Kan Remote EMS inte slås på loggas ❌ och telemetrin rapporterar felet automatiskt (`battery_generic._ensure_enabled`), så att vi får veta om det inte fungerar för någon.

## 1.2.149 (2026-11-22)
- **En motor som hänger sig syns nu.** Huvudloopen skriver ett livstecken varje varv, och motorns container har en `HEALTHCHECK` som blir röd (**unhealthy** i `docker ps` och Portainer) om livstecknet är över tio minuter gammalt. En krasch hanterades redan (omstartspolicyn, `run.sh` i tillägget), men en motor som lever och står still, till exempel ett nätverksanrop utan tidsgräns, upptäcktes inte. Veckans MPC-backtest, som tar lång tid med flit, markerar sig som upptagen så att den inte ger falsklarm. Det här är bara en markering: ingenting startas om av den.
- **COP och värmeeffekt räknas inte längre på en påhittad köldbärartemperatur.** När värmepumpens framledning eller köldbärare saknas (givaren ur) räknades den som 0 °C och gav ett påhittat COP. Nu är COP och värmeeffekt okända tills givaren är tillbaka.
- **Sparat-texten säger vad jämförelsen är.** Måttet jämför sedan 5 november med ett vanligt hushåll utan styrning (en typisk förbrukningsprofil), men webbens ruta sa fortfarande "billigare än dygnets snitt". Webben säger nu "billigare än ett vanligt hushåll", och sparkortet i appen heter "Sparat mot ett vanligt hushåll".
- **Citattecken i fält kan inte längre bryta sidan.** Alla fältvärden i webben och appen går nu genom `esc()` (26 ställen i webben och 4 i appen, mest siffror, klockslag och val från vår egen server). Ett test vaktar att inget nytt oescapat `value="${…}"` smyger sig in. Idén kommer från FTW 0.165.3, som rättade samma sak i sin inställningssida.

## 1.2.148 (2026-11-21)
- **Supportutdraget visar veckan, inte bara de senaste två timmarna** (idé från FTW:s supportfil). Till en felrapport följer nu en rad per dygn de senaste sju: nät köpt och sålt, sol, bil, batteriets lägsta och högsta laddning (dag och natt) och hur ofta batteriplanen byttes, värmepumpens gångtid, hål i minutdatan (omstarter och avbrott) samt antal fel och varningar, plus de vanligaste felen. Bara siffror och sanerade felrader, inga namn eller adresser, och det följer samma val som förut: den som stängt av felsökningsutdrag skickar inget. Det gör det lättare att se om ett fel är nytt eller har pågått länge.
- **Effektavgift: natten kan räknas som en del av effekten.** Vissa nätägare räknar nattens timmar (22–06) som en del, till exempel hälften, när månadens högsta timmar tas ut. Under Elförbrukning → Effektavgift finns nu **Natt (22–06) räknas som … %**. Standard är 100, alltså ingen viktning, så ingenting ändras om du inte väljer det. Med viktning räknas varje nattimmes snitt om innan topplistan tas fram, och gränsen för en pågående nattimme blir högre eftersom bara en del av den räknas. Gränsen räknas också på installationens tid i stället för en fast svensk tid, så den blir rätt även i andra tidszoner och vid sommartidsbytet.

## 1.2.149 (2026-11-22)
- **Batterier där fjärrstyrningen först måste slås på (Sigenergy Remote EMS):** nytt `battery.entities.enable_switch`. EnergyWizard slår på brytaren en gång, väntar tills Home Assistant visar att den står på (högst `enable_wait_s`, standard 30 s, ingen omskrivning) och väljer först då läge. Står den inte på i tid ändras inget läge. Exempel i `battery_generic.py` och `docs/batterier-och-vaxelriktare.md`. Ej provat mot en riktig Sigenergy.
- HA-korten: rad om Marknadsplatsen i HA 2026.11 i `ha-cards/README.md`.

## 1.2.148 (2026-11-22)
- **Färre falska "ReadTimeout" mot Home Assistant (#568).** Skrivningar till number/select (Tesla via Fleet, myUplink) tog ibland över 10 sekunder eftersom integrationen ringer ett moln. Tidsgränsen är nu 20 sekunder, och om båda försöken ändå får timeout läser EnergyWizard entiteten: står den redan på värdet var det ingen tappad styrsignal, och felet rapporteras inte. Går värdet inte igenom är det kvar som ett fel.

## 1.2.147 (2026-11-21)
- **Kontrolljournalen visar vad bilen själv begär** när laddningen ligger under beställningen ("Bilen tar bara 11 A, vi beställde 16 A. Bilen begär 11 A."). Så syns om det är bilen eller laddaren (begär 11 A) eller boxen (begär 16 A) som håller emot. Ange `charging_amps: number.<bil>_charging_amps` under bilens `entities` i husfilen (Tesla via HA:s Tesla-integration).

## 1.2.146 (2026-11-21)
- **NIBE S735 via pumpens lokala REST-API** (`driver: nibe_local`), från pearldrums fork. Frånluftspumpen S735/S735C läses som S1155/S1255 (ute, framledning, retur, varmvatten, rum, kompressorstatus, frekvens, el och uppmätt COP), och varje värde kontrolleras mot pumpens metadata. Utan rumsgivare (vanligt på S735) styrs innetemperaturen via värmekurvans förskjutning: bind `heating_offset` till register 30 (`offset_normal`, `offset_base_c`, `offset_steps_per_c`, `offset_min`/`offset_max`). Färdigt exempel i docs/nibe-local-rest.md. HA-entiteterna får `offset_normal`.
- **Generisk laddare: strömgräns via integrationens tjänst** (till exempel Charge Amps), också från pearldrums fork.

## 1.2.145 (2026-11-20)
- Värmepumpens uppmätta effekt till flödet (`latest_pump_w`) rullar tillbaka transaktionen om tabellen `load_breakdown` saknas, så att en äldre installation inte får följdfel i nästa fråga.

## 1.2.144 (2026-11-20)
- **"Just nu"-grafen i appen växer till kortets hela bredd och använder lediga utrymmet under**: sidans krympsteg var för grova och lämnade tomt bredvid och längst ner på högre skärmar. Grafen får nu växa så länge sidan ryms.
- **Mobilvy i webben**: större avstånd mellan huset och rutorna till höger (linjer och punkter täckte texten), högre rutor.

## 1.2.143 (2026-11-20)
- **Lugnare och luftigare mobilvy**: "Just nu"-grafen har mindre text och mer luft mellan rutorna (ingen text klipps längre), och beslutsrubriken i webbens översikt är mindre på telefon med lite mer avstånd mellan korten.

## 1.2.142 (2026-11-20)
- **Påminnelsen om sponsring säger först vad EnergyWizard sparat dig den senaste veckan** och föreslår en konkret summa (runt 10 USD i månaden). Den visas bara när besparingen är minst 50 och minst tre dygn med data finns; annars väntar den. En andra knapp ("Ge utan GitHub-konto") visas så fort en alternativ betalsida är inlagd.

## 1.2.141 (2026-11-20)
- **Större "Just nu"-graf i mobilappen**: flödet fyller nu kortets hela bredd (smalare rityta, större rutor och text) och använder mer av höjden på Hem.
- **Installationer på mobil**: raderna i husens detaljer flödar inte längre ut över kortets kant, och felgruppens namn bryts på ord i stället för ett tecken per rad (raden får radbrytning, Logg-knappen hamnar under vid smal skärm).

## 1.2.140 (2026-11-20)
- **Rökprov av webbens API i testerna** (`tests/smoke_api.py`): varje GET-väg anropas med inloggning mot en riktig databas, och ett 500 stoppar releasen. Ekonomi-felet (#562) hade fångats här. Provet hittade tre fel till:
  - Obehöriga anrop till Loggutdragen i Installationer (`/api/installs/support`) gav 500 i stället för 403 (`HTTPException` saknades i importen).
  - Elbil-sidan gav 500 på en ny installation tills motorn sparat sin första laddplan: tabellen `ev_plan_slots` skapas nu när motorn startar.
  - Ett webbanrop till Plan kunde hänga för alltid på en ny installation, eftersom det väntade på sitt eget `ALTER TABLE system_settings`: kolumnerna för solprofilen skapas nu vid start.

## 1.2.139 (2026-11-20)
- **Ekonomisidan gav "Internal server error" (#562).** Från 1.2.118 till och med 1.2.137 kraschade `/api/economy` för alla: raden som tar fram dagens datum anropade
  `local_sql.installation_timezone()`, men `local_sql` är en funktion, inte modulen. Rättat, med ett test som bygger hela svaret så att en sådan miss syns. Övriga 56 GET-vägar i webben svarar.

## 1.2.138 (2026-11-20)
- **Webbens Översikt visar också "ladda nu".** Appen fick etiketten i 1.2.134, men webbens flöde skrev fortfarande "laddar" på en bil som laddar på kommandot "Ladda nu". Märkningen kommer nu från servern (en bil med fast ampere
  som faktiskt laddar), så appen och webben visar samma sak.

## 1.2.137 (2026-11-20)
- **Skicka felsökningsinfo (#559).** Under Logg i webben och appen finns en knapp som skickar den sanerade loggen (2 dygn) till utvecklarna och ger en referens, t.ex. `EW-7K3F2`, att skriva i
  ärendet. Loggen läggs aldrig publikt: den saneras i huset och igen i samlaren, sparas i 7 dagar och kan bara läsas av administratörerna med deras nyckel (`/admin/logs?ref=EW-…`, med granskningslogg).
  Felmallen har ett nytt fält *Felsökningsreferens*. Det är samtycke genom att man trycker på knappen; fullständig logg på begäran (med inställningen Kräv mitt godkännande) är inte byggd än.

## 1.2.136 (2026-11-20)
- **Knappar i Bil-kortet i Home Assistant (#557): Auto, Ladda nu, Pausa.** Med MQTT påslaget (Inställningar → Home Assistant via MQTT) får varje bil en väljare, `select.energywizard_ev_<bil>_mode`,
  och kortet visar den som knappar. De sätter samma överstyrningar som appens knappar. Ladda nu laddar tills bilen är full eller kabeln dras ur, och Auto ger tillbaka AI-schemat. Utan MQTT finns
  inga knappar och kortet läser bara som förut. `controls: false` döljer knapparna.

## 1.2.135 (2026-11-20)
- **Webben på telefon:** genomgång av alla 14 sidor på 390 px. Fält med flera värden på samma rad (`Billigt … Dyrt … Spara`, `Börvärde lägst … högst`) klipptes i högerkanten och bryts nu till ny rad.
  Flödesbilden "Just nu" på Översikten blev så liten att texten inte gick att läsa; den använder nu det kompakta läget på smala skärmar (som mobilappen).

## 1.2.134 (2026-11-20)
- **Appens "Just nu" visar "ladda nu" när du själv startat laddningen.** En bil som laddade på kommandot "Ladda nu" visade bara "laddar", medan sidhuvudet sa "Dyrt just nu" och planen ville pausa. Det såg ut som att
  systemet laddade dyrt av misstag. Nu står det "ladda nu" på bilens ruta så länge laddningen är manuell.

## 1.2.133 (2026-11-20)
- **Appens Hem-flik: inget stort tomrum längst ner vid stor text.** När texten är stor eller skärmen liten döljer appen detaljer steg för steg tills allt får plats. Sista steget dolde hela rutan "vad görs nu", som sedan
  rumsåterkopplingen har långa beslutstexter och blivit hög, och det lämnade 150-270 px tomt under knapparna. Nu krymper rutan till en beslutsrad på högst två rader i stället för att försvinna. Mätt i en emulerad
  telefon mot den riktiga appen: tomrummet vid 115 % text gick från 274 px till 126 px (och planrutan syns).
## 1.2.132 (2026-11-20)
- **HeishaMon: samma drivrutin som upstream (0.8.1) plus `control: false`.** Upstream (srcfl/device-drivers#235) rättade samma fel som vi (vakthunden nollställde kurvförskjutningen) två dygn före oss. Vi har bytt
  vår egen rättning mot deras fil och behåller bara ett tillägg: `control: false` gör drivrutinen helt läsande (#491). `NOTICE.md` är rättad.

## 1.2.131 (2026-11-20)
- **Husdata/Thermia: värmepumpens elförbrukning från H66 när du angett watt (#466).** H66 räknar själv ut en summa av de watt du anger per statusvariabel (Compressor, Add heat step 1/2, pumparna) och visar den som
  "Power consumption". Är den större än 0 använder motorn den som pumpens elförbrukning i lastnedbrytningen och COP, i stället för uppskattningen ur framledningstemperaturen. Utan inställda watt är allt som förut.
  Så här ställer du in dem: öppna H66:ans startsida, klicka på t.ex. `0W` vid **Compressor** och skriv ett watt-tal (ange minst kompressorn; tillsatsvärmen får du bara med om den också har ett värde).
  H66 räknar om ungefär en gång per minut. Mätt mot en riktig H66: 60 W på en radiatorpump som gick gav "Power consumption" 60 efter en minut.

## 1.2.130 (2026-11-20)
- **Husdata/Thermia: lärdomar av Husdatas eget Modbus-bibliotek (#466), alla mätta mot en riktig H66.**
  - **Saknad givare är inte längre en temperatur.** En ej inkopplad givare ger ett fast skenvärde (−40,0 °C på en Thermia Diplomat, −48,3 °C på Rego 600). Det läses nu som "saknas", så loggar och styrning räknar inte med det. Det
    hade bland annat kunnat se ut som en frusen köldbärare för nödspärren vid −7 °C. Utetemperaturen får fortfarande vara −40,0.
  - **En Modbus-klient åt gången.** H66 svarar bara en klient i taget; en andra får anslutning men aldrig något svar. Trådarna i motorn pratar nu med pumpen en i taget, och ett nätverksfel (t.ex. när Home Assistant läser
    samtidigt) ger ett enda nytt försök. Mätt mot en riktig H66: två samtidiga läsare lyckades 5 av 10 gånger förut, 10 av 10 nu.
  - **Registerkartan kontrolleras mot gatewayen.** Efter första läsningen läser motorn H66:ans startsida och jämför styrenhet och registerlista med det den förutsätter. Har du en annan styrenhet än Thermia Diplomat
    (t.ex. IVT/Bosch Rego 600, som har en annan karta) står det i loggen att värdena kan vara fel, i stället för att de tyst blir fel.
  - **Skrivvärden kontrolleras innan de når pumpen.** Gränserna läses ur pumpens egna "Setting between"-intervall på startsidan (reservtabell när sidan inte går att läsa). Ett orimligt värde nekas med en tydlig logg och
    pumpen rörs inte.

## 1.2.129 (2026-11-20)
- **"Ladda nu" laddar tills bilen är full eller kabeln dras ur, även "Tills jag stoppar".** Utan mål låg tvånget kvar när kabeln drogs ur och slog till igen nästa gång bilen kopplades in,
  vid vilket pris som helst. Nu avslutas Ladda nu när bilen slutat ladda själv (full eller vid sin egen gräns) eller kabeln dras ur, och planen tar över. Med mål (X %) gäller dessutom målet och 24 timmar.
  Urdragen kabel räknas först några minuter efter att motorn startat, så en omstart rensar inte en pågående Ladda nu.

## 1.2.128 (2026-11-20)
- **Värmepumpens effekt i appens och webbens "Just nu" är elförbrukningen.** Flödet visade kompressorns värmeeffekt (11,5 kW) i stället för det pumpen drar ur nätet (2,7 kW), så värmepumpen
  såg ungefär fyra gånger för stor ut och det syntes inte vad som drog resten av huset. Nu går den uppmätta elförbrukningen före när den är färsk; utan mätvärde är det som förut.

## 1.2.127 (2026-11-20)
- **Korten visar värmepumpens elförbrukning, inte kompressorns värmeeffekt.** Flödet läste `compressor_power_kw`, som för en värmepump är flera gånger elförbrukningen
  (11,5 kW värme mot 2,7 kW el vid COP 4,8). Kortsensorn tar nu den uppmätta elförbrukningen (`load_breakdown.pump_w`) när den är färsk. Appens och webbens flöde rättades i 1.2.128.

## 1.2.126 (2026-11-20)
- **Fler kort för Home Assistant:** `energywizard-heat-card` (termostatratt med inomhustemperatur och band mellan golv och tak, varmvatten, billiga och dyra pass) och
  `energywizard-car-card` (laddnivå, status och planerade laddpass över elpriset, per bil). Kortsensorn har fått värmedata och bilarnas laddnivå och pass.
- **Korten installeras via HACS** (Anpassade arkiv → `https://github.com/murre87/energywizard`, kategori Dashboard). HACS hämtar `dist/energywizard-cards.js` via `hacs.json`.

## 1.2.125 (2026-11-20)
- **Kort för Home Assistant (förhandsversion).** Motorn publicerar nu `sensor.energywizard_kort` (flöde, pris och plan) varje minut, och mappen `ha-cards/` har ett första kort,
  `energywizard-house-card`, som ritar det i appens stil: energiflöde, planklocka eller skyline, och bilar. Samma kort fungerar för tillägget och Docker.
  Se `ha-cards/README.md`.

## 1.2.124 (2026-11-20)
- **Ekonomi: snittpris på såld el (#549).** Rutan Såld el visar nu även vad man i snitt fick betalat per såld kWh, som Köpt el gör. Förslag och kod av larsfrisk.

## 1.2.123 (2026-11-20)
- **Prisstyrning av elvärme per zon (#431, #528).** Element, golvvärme och Adax med egen termostat kan listas som `zones` under
  `electric_heat`: dyrt sätter lägsta börvärde, billigt och kraftigt solöverskott sätter högsta, ett schema går före priset och bortaläge sätter
  lägsta. `control: false` (standard) skriver inget utan loggar börvärdet som skuggåtgärd; sätt `control: true` när det ser rätt ut.
  Startguiden har en lista att kryssa i. Den avstängda `heaters`-listan med beslutsrader från 1.2.119 finns kvar, men guiden skriver
  nu zonblocket.

## 1.2.122 (2026-11-20)
- **Dyr el höjer inte börvärdet när rummen redan är över golvet (#517).** Rumsåterkopplingens prognos
  kunde beställa 23 °C medan de kallaste rummen låg på 21 °C och sparläget var 20,5 °C. Pumpen värmde
  och huset köpte el, trots att översikten sa sparläge. Ligger rummen över golvet stannar börvärdet på
  sparläget eller lägre. När rummen närmar sig golvet höjs det som förut.

- **Elvärmens effekt förklaras (#431).** När `electric_heat` är på kan varje element ha `power_w`, en sensor eller en lista.
  Den uppmätta effekten syns i beslutet och räknas i lastnedbrytningen, så elementet inte blir oförklarad last.
  En givare som redan ligger under `loads` räknas bara en gång. Ingenting skrivs till elementen.

- **Growatt hybrid loggar ett skuggrecept utan att skriva register (#395).** När Home Assistant kan läsa
  batteriet men inte har lägen (ingen Time 1 Mode) kan samarbetsläget tala om vilket registerpar receptet använder:
  självförbrukning är 1102 = 0 och 1092 = 0, håll är 1102 = 1 och 1092 = 0, och full konfigurerad nätladdning är
  1102 = 1 och 1092 = 1. En delad effekt, urladdning och vila tigs, eftersom receptet inte kan uttrycka dem.
  Inga register skrivs, och den engångsinställning receptet kräver görs inte. Styrläge använder inte receptet.
  Growatt som redan har Time 1 Mode styrs som förut.

- **SAJ H2 loggar ett skuggrecept utan att skriva register (#395).** När Home Assistant kan läsa
  batteriet men inte har lägen kan samarbetsläget tala om vilket registerläge receptet använder:
  självförbrukning är 13895 = 2 och 13905 = lägsta nivå, håll är 13895 = 2 och 13905 = högsta nivå,
  och laddning på hela märkeffekten är läge 1 med tidsfönster hela dygnet och 100 %. En delad effekt,
  urladdning och vila tigs, eftersom receptet inte kan uttrycka dem. Inga register skrivs. Styrläge
  använder inte receptet.

- **Närvaro kan stänga av en plugg när det är valt (#217).** `presence_off: true` slår av en påslagen
  plugg när rummet varit tomt, huset borta eller semestern på, efter väntetiden och minsta på-tid.
  Utan flaggan är det fortfarande bara en rad i loggen. Saknat pris och skuggläge skriver inte.
  Pluggen slås inte på igen när någon kommer tillbaka eller elen blir billig.

- **Närvaro slår på en plugg igen när någon är tillbaka (#217).** En plugg som `presence_off`
  stängde av slås på efter minsta av-tid när rummet, huset eller semestern inte längre vill ha den av,
  så länge elpriset inte fortfarande ligger över av-gränsen. Är elen dyrare än så väntar den tills
  priset sjunkit till gränsen, inte tills den billiga återgången. Saknat pris och skuggläge skriver inte.
  En plugg som redan var av slås inte på.

  plugg när rummet varit tomt, huset borta eller semestern på, efter väntetiden och minsta på-tid.
  Utan flaggan är det fortfarande bara en rad i loggen. Saknat pris och skuggläge skriver inte.
  Pluggen slås inte på igen när någon kommer tillbaka eller elen blir billig.

- **Översikten visar börvärdet som beställdes (#517).** Vid dyr el sa beslutsraden "styrs ner till sparläge"
  eller att kompressorlåset höll läget, medan rumsåterkopplingen hade beställt ett annat börvärde (till exempel
  17,5 °C). Beslutet är nu det börvärdet. När låset själv byter börvärde står temperaturen i låsraden.
  Måltemperaturen bredvid innetemperaturen är samma beställda värde, inte bara inställningen för dyr el.

## 1.2.121 (2026-11-20)
- Installationer: det första loggutdraget är uppfällt direkt, så att texten syns (och går att markera och kopiera) utan extra klick.

## 1.2.120 (2026-11-20)
- **Installationer: Logg-knapp per felgrupp** (för den som har en administratörsnyckel till telemetrisamlaren). Visar de sanerade
  loggutdragen direkt i webben. Hämtningen sker med installationens egen nyckel, så samlarens granskningslogg visar vem som tittade.
  De automatiska felärendena på GitHub har ingen loggtext längre, bara en länk till samlarens loggsida (ärendena är publika).

## 1.2.119 (2026-11-20)
- **Elvärme räknas i skugga (#431, #221).** Adax, golvvärme och andra element med egen termostat kan listas under
  `electric_heat`. När värmepumpen är i billigt läge visas elementets tak, och i dyrt läge dess golv, i besluten.
  Ingenting skrivs till elementen. Startguiden lägger listan avstängd i den nedladdade konfigurationen.
- **HeishaMon nollställer inte kurvförskjutningen i onödan (#491).** FTW-drivrutinen skrev 0 °C till
  `Z1_Heat_Request_Temp` vid varje vakthund och omstart, även när Home Assistant styrde förskjutningen.
  Nu skrivs det neutrala värdet bara efter att drivrutinen själv har ändrat förskjutningen. `control: false`
  gör den helt läsande: mätvärdena kommer in, men inget offset kommenderas.

## 1.2.118 (2026-11-20)
- **Ekonomisidans högsta pris går att jämföra med det man betalat (#510).** Snittet under Köpt el räknas
  inklusive moms, nätavgift och skatt, medan Högst idag bara var spotpriset. Snittet kunde därför ligga över
  dagens högsta. Lägst, snitt och högst visar nu vad elen kostar att köpa, och spotpriset står under när det
  skiljer sig. Dygnet är installationens tidszon, samma som för köpt el.
- **Märkesnamn med å, ä, ö, š m.fl. blev fel i telemetrin** ("Škoda" blev "Åkoda"). HA:s svar lästes som latin-1 i stället för
  UTF-8. Rättat, och telemetrisidan visar redan inkomna "Åkoda" som Škoda. Kia, Volvo, Volkswagen, Mercedes och Huawei med
  olika stavningar samlas också under ett märke.
- **Webbsidan:** ny sektion "Utrustning som stöds och som körs" (stöd i tre nivåer och märken ur telemetrin), och "Nytt" visar de
  senaste veckornas funktioner. Listan över märken uppdateras av `scripts/export_public_equipment.py`.
- Telemetrisidan döljer poster som inte är utrustning av kategorin (t.ex. rökvarnare, gräsklippare och surfplattor som valts som elbil i
  startguiden) och visar hur många som dolts.

## 1.2.117 (2026-11-20)
- **Beslutsraden visar det som faktiskt beställdes.** "Prio 5b" (rumsåterkopplingen) kändes inte igen av sammanfattningen,
  så den gamla grundlägesraden "Dyr el, styrs ner till sparläge" visades medan börvärdet i själva verket höjts till
  golv + 1. Skuggläget räknas inte längre som ett beslut.
- **Spabadets plan jämför inte längre med ett påhittat pris.** Tider efter sista kända elpris (morgondagens publiceras
  först vid ca 13) fylldes med det sista priset; de får nu genomsnittet av de kända priserna. Tidstillägget på
  0,05 kr/h före badtiden är borttaget, så valet av uppvärmningstimmar går på pris och sol.
- **Telemetrisidan grupperar utrustning per märke.** Alla NIBE-varianter (NIBE Energy Systems, Nibe, F750, S1256, VVM ...)
  blir en rad med modellerna bakom en klickbar rad, och samma sak gäller Easee, Tesla och övriga märken.

## 1.2.116 (2026-11-16)
- **Startfel vid saknat värmestopp (#449, #464, #470).** Saknade värden för pumpens värmestopp eller
  utetemperaturens femdygnsmedel får inte längre huvudloopen att krascha med ett `NoneType`-fel.
  Databastabellerna för elpriser och lastfördelning skapas också före första styrvarvet, så att
  Home Assistant-publiceringen fungerar även på en ny installation. Befintliga inställningar och historik bevaras.

## 1.2.115 (2026-11-15)
- **ML-styrt varmvatten** (Av / Skugga / På under Varmvatten på webbens värmepumpssida). Startvärdet väljs efter de
  inlärda varmvattenvanorna och elpriset. Pumpen väntar på dyra timmar när ingen tappning väntas (start 30 °C) och
  fyller tanken på de billigaste kvartarna före nästa troliga tappning (start 50 °C). Stoppvärdet (toppvärmningen) rörs
  inte, och legionella, felskydd, minuspris och solöverskott går före. Utredningen i #446 visade att Thermia jämför
  startvärdet med en viktad tanktemperatur, där givaren längre ned väger 65 %, och inte med topptemperaturen.

## 1.2.114 (2026-11-15)
- Badtider: veckodagarna tisdag–fredag visades på svenska i engelsk och tjeckisk vy. Rader som går över midnatt visar
  nu "→ nästa dag", och en förklaring visar att varje rad räknas från sin egen dag (torsdag 22:00–15:00 = torsdag kväll
  till fredag 15:00).

## 1.2.113 (2026-11-15)
- **Rumsåterkopplingen: golvvakten går på de två kallaste rummen.** Snittet av de två kallaste rumsgivarna avgör när
  börvärdet höjs nära golvet, inte medianen. Medianen låg på 21,0 °C när två rum var nere på 20,4–20,7 °C.
- **ML väljer börvärdet.** En modell lärd på husets egen logg (45 dygn) förutsäger hur innetemperaturen ändras med
  börvärde, eftersläpning och utetemperatur. Dyrt: lägsta börvärde som håller de två kallaste rummen 0,2 °C över
  golvet fram till nästa billiga period (högst 8 h fram). Billigt: högsta börvärde som håller huset 0,3 °C under
  maxgränsen. Modellen rättar sin nivå mot hur det faktiskt gick de senaste två timmarna och lärs om varje dygn.
  Inställningen för lägsta och högsta börvärde är kvar som yttre gränser. Med för lite data gäller den tidigare
  regeln.

## 1.2.112 (2026-11-15)
- **Innetemperaturen läste sitt eget värde.** EnergyWizards egen publicerade sensor `sensor.smartbox_inomhustemp`
  föreslogs som rumsgivare (namnet innehåller "inomhus") och kunde väljas. Medianen läste då sitt eget gamla värde och
  fastnade, hos oss på 21,1 °C i tre timmar medan rummen svalnade. EnergyWizards egna entiteter räknas nu aldrig in i
  inne- eller fukttemperaturen och föreslås inte längre i givarvalet.

## 1.2.111 (2026-11-15)
- **Ordning för solöverskott (#430)**, på webbens Solceller-sida (förslag från Emlben, #420): husbatteri, elbil,
  spabad, varmvatten och huset i den ordning man vill. En last längre ned startar bara när ingen last ovanför vill ha
  överskottet och kan starta på det. En last som redan går tar sin del, och det som blir över får nästa. Står en last
  före husbatteriet vilar batteriet medan lasten vill ha överskottet, så att det inte balanserar mot lasten. Utan egen
  ordning gäller det inbyggda beteendet som förut.

## 1.2.110 (2026-11-15)
- **Spabad: tider vi inte badar.** Badtiderna kan nu anges omvänt, som tider då man inte badar, t.ex. 22:00–16:00
  på vardagar (tiden får gå över midnatt). Då får badet svalna, och planeraren värmer det på de billigaste timmarna så
  att det är varmt när tiden tar slut. Hur långt det sjunker räknas fram ur de inlärda modellerna för hur fort badet
  svalnar och värms. Övrig tid hålls badet varmt. Val mellan "Tider vi inte badar" och "Tider vi badar" i webben
  (Spabad) och appen (Badtider).

## 1.2.109 (2026-11-15)
Genomlysning av hela systemet mot en veckas data:
- **Resplan i appen:** knappen "Resplan" på bilkortet har funnits sedan första versionen men anropade en funktion som
  aldrig byggdes, så den gjorde ingenting. Nu öppnar den ett engångsmål: klar idag eller imorgon vid ett klockslag
  med en laddnivå. Laddplanen räknar med det som "klar senast", och veckoschemat ändras inte.
- **Varmvattenvanorna lästes om varje minut** (60 dygns logg, cirka 86 000 rader). Nu en gång per dygn.
- **Prisformen** för prognoser bortom Nord Pools horisont frågade databasen för varje kvart när den saknade data. Ett
  tomt resultat gäller nu en timme.

## 1.2.108 (2026-11-15)
- **Elbil: solladdning per bil (#428)** under "Laddregler" (förslag från Emlben, #420):
  - **Solmål:** solladdningen slutar vid målet, t.ex. 80 %. Tomt = bilens egen laddgräns som förut.
  - **Start vid överskott:** solladdningen startar först när överskottet ut på nätet är så stort, t.ex. 4 kW (lägst
    1,4 kW som förut).
  - **Balanspunkt:** 0 = noll export som förut, plus tillåter lite köp, minus behåller lite export.

## 1.2.107 (2026-11-15)
- **Elbil: mål utan klar-tid (#426)**, per bil under "Laddregler" på webbens Elbil-sida (förslag från Emlben, #420):
  - Ett laddmål i % utan klockslag gäller när laddschemat inte har något påslaget mål. Laddningen läggs på de
    billigaste kvartarna bland alla kända priser, även morgondagens när de har publicerats (runt kl 13). Planen räknas
    om var 15:e minut, så den väntar in morgondagens priser om de är lägre. "Vänta högst" (standard 36 timmar) sätter
    en gräns.
  - **Morgongolvet går att ställa per bil** (standard 50 % kl 06, 0 = av). Med ett mål på 50 % och golvet på 50 %
    laddar bilen alltid före 06, så för att vänta på morgondagens priser behöver golvet sänkas eller stängas av.
    Golvlarmen och notisen om missad laddning följer bilens golv.

## 1.2.106 (2026-11-15)
- **Elbil: bara sol (#427) och maxpris (#429)**, per bil på webbens Elbil-sida under "Laddning från nätet" (förslag från
  Emlben, #420):
  - **Bara sol:** ingen planerad laddning från nätet, inte heller morgongolvet. Solladdning och Ladda nu fungerar som
    vanligt.
  - **Ladda aldrig över X kr/kWh:** planerade kvartar dyrare än så tas bort. Jämförs med spotpriset i prisgrafen.
    Morgongolvet (50 % kl 06) undantas, eftersom det är en säkerhet.
  - Underhållsladdningen inför en förutsedd avresa (AI-vanor) följer också reglerna.

## 1.2.105 (2026-11-15)
- **Sol- och baslastprofilerna tränades om flera gånger i minuten** när det fanns för lite data (ny installation,
  eller nästan inget nätköp), med en fråga över ett års logg varje gång (#434). Ett tomt resultat gäller nu en timme
  innan nästa försök.
- **Startpåminnelsen för nya installationer:** när Home Assistant startar om samtidigt som EnergyWizard (502 eller
  inget svar) görs nu tre nya försök, och det loggas som en varning i stället för ett fel (#434).

## 1.2.104 (2026-11-15)
- **Solis RC-batteri (#443, rättning av Lars Frisk):**
  - Läget "håll" finns nu: tvångsladdning med 0 W. Utan det föll håll tillbaka till auto och husbatteriet laddade ur i
    elbilen.
  - Läget skrivs före effekten. Integrationen solis_modbus skriver om effekten ur sin registercache direkt efter
    lägesvalet, så den nya effekten skrevs över (300 W i stället för 2,8 kW).
  - Håll vid liv körs i 10-sekundersloopen, så tvångsladdning och håll inte släpper efter växelriktarens RC Timeout
    (5 minuter). Gäller bara drivrutiner med keepalive_s, aldrig under säkerhetsregler.

## 1.2.103 (2026-11-15)
- Legionella på webben: raden med intervall, temperatur och Spara bryts nu på smala skärmar (knappen hamnade utanför
  kortet med stor text på mobil), och "dygn" översätts i engelsk och tjeckisk vy.

## 1.2.102 (2026-11-15)
- **Innetemperaturen när rumsgivarna glappar:** saknas alla valda rumsgivare en kort stund behålls deras senaste värde
  i upp till 15 minuter, i stället för att värmepumpens egen innegivare tas. På en Thermia via Husdata är den ett fast
  värde (20,0 °C), så rumsåterkopplingen höjde börvärdet i onödan.
- **Legionella på webben:** under Varmvatten på värmepumpssidan kan intervallet (3-60 dygn) och temperaturen (55-65 °C)
  ställas, och det syns när varmvattnet senast nådde temperaturen.
- **Backtester för värmepumpen** i `scripts/backtest_heat/`: export (kvartsaggregerad, med tidsgräns), gemensam
  husmodell, pausvarianter och rumsåterkopplingens regel som i motorn.
- Namn från Home Assistant och användaren (enheter, radiatorer, områden, hus) översätts inte längre på webben, och
  enhetsnamnen escapas.

## 1.2.101 (2026-11-15)
- **Laddplanen hoppade över billiga kvartar på dagen** (#438). Alla kvartar 07-20 fick ett påslag på 1,50 kr/kWh i planens
  rangordning, även på helger och med effektvakten avstängd. En söndag valdes därför natten för ca 1,00 kr före 13:30
  för 0,90 kr. Påslaget gäller nu bara effekttariffens höglasttid (inställd eller standard) när effektvakten är på.
  Kvartarna jämförs också med tidstariffen inräknad, när en sådan är inställd.
- **Solladdning med okänt fasläge gav nätköp** (#439). Easee-laddboxens fasläge går inte att läsa, och efter en omstart var
  det okänt. Solladdningen räknade då ström för 1 fas medan laddboxen körde 3 faser, och bilen drog tre gånger mer än
  solen gav. Okänt fasläge räknas nu som 3 faser, så att motorn växlar till 1 fas innan den ger 1-fasström.
- **Hemmets position var hårdkodad** (#440) till en ort i Småland för alla installationer. Den styr väderprognosen (moln och
  därmed solprognos) och bilarnas avstånd hem. Positionen hämtas nu från Home Assistants `zone.home`, eller från
  `HOME_LATITUDE`/`HOME_LONGITUDE` om de är satta.
- **GPS-hemkomsten** räknade första avläsningen efter en omstart som "på väg hem", och släppte aldrig flaggan för en bil
  som stod still. Nu krävs ett verkligt närmande, och flaggan släpper efter 10 minuter utan närmande.
- **Kontaktorskyddet** (30 minuters laddning efter start) gäller bara bilar som sitter i laddaren, inte en som är på
  väg hem. Loggraden använder bilens namn.

## 1.2.100 (2026-11-15)
- Kompressorlåsets klockslag i loggen visas nu i husets tid (prisområdets tidszon). I 1.2.99 stod det fortfarande i
  UTC eftersom motorns container kör UTC.

## 1.2.99 (2026-11-15)
- **Rumsåterkopplingen slog inte igenom efter ett lägesbyte.** Kompressorskyddet (Prio 8) låser pumpen i dyrt eller
  billigt läge i 45-60 minuter efter ett byte, och skrev då tillbaka lägets vanliga börvärde över återkopplingens.
  Med återkopplingen på behålls nu dess börvärde när låset gäller samma läge som den räknade för.

## 1.2.98 (2026-11-15)
- **Värmepump via Home Assistant-entiteter: egna effektgivare** (#404). `heat_pump.entities.power_w` kan peka på en
  eller flera effektgivare (t.ex. en för värme och en för varmvatten), som summeras. W och kW känns igen. Då används
  uppmätt eleffekt i lastnedbrytningen och COP i stället för en uppskattning ur framledningen.

## 1.2.97 (2026-11-14)
- **Svenska kvar i engelsk och tjeckisk vy:** genomgång av appen, webben och motorns meddelanden. Cirka 65 texter
  saknade översättning, bland annat "Gråzon", "Laddat", "Veckan", "imorgon", "Alla delar" och "Elpris dygnet".
  Alla finns nu på engelska och tjeckiska.
- Översättningen behåller nu en avslutande parentes som hör till texten ("Gråzon (1,39 kr).") i både appen och
  motorn. Förut föll sådana texter tillbaka till svenska.
- **Nytt test:** varje synlig svensk text i appen och webben måste finnas på engelska och tjeckiska, annars stoppas
  ändringen.

## 1.2.96 (2026-11-14)
- **Rumsåterkopplingen: börvärdets intervall är en inställning** (Värmepump → Måltemperatur, "Börvärde lägst" och
  "högst", 15–25 °C). Tomt ger standard: en grad under dyrt-temperaturen och en grad över billigt-temperaturen.
  Golvvakten och maxgränsen gäller som förut, så innetemperaturen hålls mellan dem.

## 1.2.95 (2026-11-14)
- **Värmepumpen kan följa rumsgivarna** (valfritt, Värmepump → Måltemperatur → "Följ rumsgivarna": Av / Skugga /
  På). För pumpar utan egen innegivare, som Thermia via Husdata, avgör värmekurvan temperaturen. Med börvärdet 20 °C
  blev det cirka 21,6–21,9 °C inne, och kompressorn värmde under dyra timmar fast huset hade värme att ge av. Med
  återkopplingen väljs börvärdet efter hur varmt det faktiskt är: dyrt och varmt hus ger en grad under
  dyrt-temperaturen, nära golvet höjs det alltid, och billigt lagrar värme med en grad över billigt-temperaturen tills
  huset är 0,5 °C under maxgränsen. Över maxgränsen tar det befintliga stoppet över. Backtest mars–november: cirka
  270 kr för ett hus, med golvet hållet (lägst 19,8 °C, kort) och mycket mindre tid över 22 °C. Av som standard.

## 1.2.94 (2026-11-14)
- **Rättat: bilarnas laddnivå visades som "–" i appen sedan 1.2.84**, fast Home Assistant hade värdet. En
  kommentar hamnade mitt på raden som skickar bilens läge till appen, så laddnivå, status, kabel, hemma/borta och
  laddning föll bort. Ett nytt test kontrollerar att alla fälten skickas.

## 1.2.93 (2026-11-14)
- Översättningar: när två textmallar passar väljs nu den mest specifika (mest fast text) i stället för den som
  råkar stå först i katalogen. Det gav t.ex. "objednáno paus" i felsökningsvyn i stället för "objednáno pauza".

## 1.2.92 (2026-11-14)
- **Planens indata får ett kvalitetsbetyg** (#389): varje sparad batteriplan anger hur stor del av priserna som var
  riktiga (inte framfyllda) och från vilken källa, om solprognosen kom från Home Assistant eller den egna
  vädermodellen, om förbrukningen kom från den inlärda profilen, och om batteriets laddnivå var känd. Det rapporteras
  bara och styr ingenting. Äldre sparade planer kan fortfarande spelas upp.
- **Aviseringshistoriken tappar inte rader när databasen är överbelastad** (#387): raden väntar (högst 200, med
  händelsens ursprungliga tid) och sparas vid nästa tillfälle eller inom en minut. Inga dubbletter, och själva
  aviseringen skickas aldrig om.

## 1.2.91 (2026-11-14)
- **Felsökning per kvart på webben** (#386): under "Höll vi planen?" i Historik finns "Per kvart (felsökning)" med
  pris, vad varje enhet beställdes och vad den gjorde, hur många av kvartens minuter som loggades och mättes, och
  uppmätt energi för elbil och batteri. Avvikande kvartar markeras. Bara läsning, och saknade minuter räknas aldrig
  som att planen följdes.

## 1.2.90 (2026-11-14)
- **Besparing jämfört med batteriet i självförbrukningsläge** (#398): för den som har husbatteri visar
  besparingsrutan i appen vad styrningen gav utöver ett batteri i växelriktarens vanliga självförbrukningsläge, t.ex.
  "+12 kr mot självförbrukning". Det räknas på samma uppmätta kvartar, med samma batterigränser och verkningsgrad som
  planeraren. Kräver `battery.capacity_kwh` i installationen.

## 1.2.89 (2026-11-14)
- **Varning innan bilen missar sitt mål** (#390): när bilen inte hinner till målet (schemat, "klar senast" eller
  morgongolvet) ens med full effekt kommer en avisering direkt, och bilkortet visar t.ex. "Hinner inte 100 % till
  07:00: behöver 50 kWh, hinner ladda ungefär 20 kWh med 3,7 kW. Väntat: cirka 66 %." Effekten räknas med
  laddboxens egna gränser (lastbalansering, kretsens märkström). Förut kom bara en varning för morgongolvet kl 04:30
  och en notis i efterhand.
- Notisen om missad laddning tar med laddboxens begränsning när den förklarar varför.

## 1.2.88 (2026-11-14)
- Översatt: hälsningen överst i appen ("God morgon, Emil") och "Data 16 h gammal" på bilkortet stod på svenska i
  tjeckisk vy (och delvis i engelsk).

## 1.2.87 (2026-11-14)
- **"Toppa husbatteriet nu till X %"** (#396): tryck på batteriet i flödet. När EnergyWizard styr batteriet finns
  knapparna 60, 80 och 100 %. Batteriet laddar direkt, alltid inom säkringens utrymme, tills målet nås eller efter
  6 timmar. Sedan tar planen över, med en avisering. Säkerhetsreglerna (gammal data, överlastad säkring,
  effekttak) går före. Utan styrning visar rutan laddnivån och var styrningen slås på.

## 1.2.86 (2026-11-14)
- **Varmvatten "Till" med tid** (#397): appen frågar hur länge (30 min, 1, 2, 4 eller 6 h, eller "Tills jag
  ändrar"), och varmvattnet går tillbaka till Auto av sig själv när tiden gått ut. Rutan visar "Auto om 1 h 20 min".
  Förut gällde "Till" tills man själv valde Auto igen.

## 1.2.85 (2026-11-14)
- **Appen: "Just nu"-raderna försvann och flödet krympte** i den nya stilen. Hemskärmen krymper innehållet steg
  för steg när det inte får plats, men det sista steget togs aldrig bort igen. Hade sidan en gång varit för full
  (till exempel medan data laddades) doldes raderna om vad som görs nu, och flödesdiagrammet blev en liten ruta med
  tomma sidor tills appen laddades om.
- Översatt: "Huvudbil: …" för alla bilnamn (förut bara "Nissan" och "Tesla").

## 1.2.84 (2026-11-14)
- **Appen förklarar när laddboxen ger bilen mindre ström än EnergyWizard bad om** (#385), t.ex. "Laddboxen
  begränsar till 12 A: lastbalansering. EnergyWizard bad om 16 A." Förklaringen bygger bara på laddboxens egna
  värden: erbjuden ström, lastbalanseringens kretsgräns (Easee Equalizer) eller kretsens märkström. Annars står det
  att orsaken är okänd. Styrningen och säkringsgränserna ändras inte. Guiden hittar nu Easees "dynamisk
  kretsbegränsning".

## 1.2.83 (2026-11-13)
- **"Ladda nu till X %"** (#394): "Ladda nu" frågar efter mål (40, 60, 80, 100 % eller "Tills jag stoppar").
  Med ett mål slutar laddningen av sig själv när bilen når målet, när kabeln dras ur eller efter 24 timmar, och
  sedan tar planen över, med en avisering när målet nåtts. Förut laddade bilen tills man själv valde Auto, även på
  dyra timmar. Bilkortet visar "Laddar till 80 %". Säkringsskyddet gäller hela tiden.

## 1.2.82 (2026-11-13)
- **Husbatteriets laddning från nätet håller sig inom säkringen** (#399). Förut laddade batteriet med full effekt
  (vid minuspris och planerad laddning) oavsett vad huset drog, och säkringsskyddet grep in först när säkringen
  redan var överbelastad. Nu får batteriet bara säkringens lediga utrymme. Ryms det inte håller det i stället.
- **Elbilen och husbatteriet får inte samma utrymme samtidigt**: en ökning som just beviljats räknas mot den andra
  lasten tills den syns i mätningen (högst 90 sekunder). Minskningar och strypningar fördröjs aldrig.
- Ny inställning `battery.phases` (1 eller 3, standard 3): växelriktarens faser, för en enfasig räknas taket på den
  värsta fasen.

## 1.2.81 (2026-11-13)
- **Prissensorn väljs automatiskt** där Nord Pool inte täcker landet (t.ex. Australien och Tjeckien) och ingen
  sensor är vald: EnergyWizard letar upp prissensorn i Home Assistant själv. Landets egen källa går före (Amber i
  Australien, OTE i Tjeckien), och momsen följer integrationens vanliga format om man inte angett något. Webben
  visar att sensorn är vald automatiskt, och man kan välja en annan.

## 1.2.80 (2026-11-13)
- **Webben, Elpris: rättade texter.** "Publicerade priser" och "Sensor för aktuellt pris" stod på engelska i
  svensk vy, och exempelraden ("spotpris 1,00 € exkl. moms blir …") stod delvis på svenska i tjeckisk vy.
- Inställningarna som bara gäller en prissensor i Home Assistant (moms i sensorn, publicerade priser, sensor för
  aktuellt pris) visas bara när en sensor är vald.
- En vald prissensor som inte längre finns i Home Assistant visas som vald med "hittas inte i Home Assistant", i
  stället för att väljaren tyst visar standardkällan.

## 1.2.79 (2026-11-13)
- **Elpriset utanför Sverige hämtas direkt från Nord Pool** (#392): Norden, Baltikum, Nederländerna, Belgien,
  Frankrike, Tyskland, Österrike, Polen och Storbritannien, i rätt valuta och utan nyckel eller prissensor i Home
  Assistant. Har man valt en prissensor (t.ex. elleverantörens pris) används den som förut, och Nord Pool tar över
  när den slutar fungera. Det var orsaken till de flesta prisfelen utanför Sverige (#210, #211). Tjeckien och
  Australien använder prissensorn i Home Assistant som förut.
- **Guiden föreslår inte längre fel enheter som elbil eller husbatteri** (#393): mobiltelefoner, surfplattor,
  robotgräsklippare, UPS, brandvarnare och andra sensorer valdes ibland, eftersom korta bilmärken som "mini" och
  "smart" matchade mitt i modellnamn och en positionsspårare räckte för att räknas som bil.

## 1.2.78 (2026-11-13)
- **myUplink: inloggningen håller** (#384). myUplink byter refresh-token vid varje förnyelse, men EnergyWizard
  fortsatte använda den gamla, så efter en tid nekades varje inloggning (400 Bad Request) och värmepumpen styrdes
  inte. Nu används den nya direkt och sparas i datamappen. En egen ny `MYUPLINK_REFRESH_TOKEN` går alltid före.
  Nekas inloggningen ändå kommer en tydlig varning och en avisering om att logga in igen, nya försök görs var
  30:e minut, och det räknas inte längre som programfel.
- Översatt: brödtexten i aviseringen om onormal baslast ("Huset drar 4,5 kW") (#202).

## 1.2.77 (2026-11-13)
- **Thermia: varmvattnets startvärde hålls inom pumpens intervall** (30–55 °C enligt installatörsmenyn
  SERVICE → HOT WATER). Bortaläge och effekttak bad om start 5 °C, vilket pumpen inte tar emot.
- **Kontrollen av start/stopp görs nästa kvart** i stället för direkt efter skrivningen. Husdata-gatewayen visar
  ett nyskrivet värde först efter ungefär en halv minut, så den direkta kontrollen kunde varna i onödan.
- Thermias stoppregister är nu belagt i manualen som legionellakörningens stopptemperatur (TOPH. STOP, 60 °C från
  fabrik, 50–65 °C). EnergyWizard rör det inte (sedan 1.2.76).

## 1.2.76 (2026-11-13)
- **Thermia via Husdata: bara varmvattnets startvärde styrs.** Kompressorns varmvattenladdning stoppar vid
  pressostaten, inte vid stoppregistret (Thermias manual). Stoppregistret styr troligen elpatronens toppvärmning,
  så det lämnas nu som installatören satt det. Det enda som avgör när en ren varmvattenladdning startar är
  startvärdet, och det sänks som förut när elen är dyr.
- **Övriga pumpar som före 1.2.74**: för HeishaMon, ThermIQ, NIBE och myUplink är stoppvärdet laddningens mål
  (för HeishaMon den enda spärren), så dyrt ger åter stopp 40 °C och start 35 °C. 1.2.74 höll stoppet på
  normalnivån för alla pumpar, vilket tog bort spärren för HeishaMon.
- Thermias växelventil (varmvatten eller husvärme) loggas varje minut, så att varmvattenladdningar kan mätas
  exakt.

## 1.2.75 (2026-11-13)
- **Ruta om det nya utseendet**: den som uppdaterat och får den nya stilen ser en gång en ruta i appen som
  berättar vad som ändrats och hur man byter tillbaka (Inställningar → Appen → Stil → Klassisk), med knapparna
  "Behåll det nya" och "Byt till klassisk". Nya användare och den som redan valt stil ser den inte. På svenska,
  engelska och tjeckiska.
- Varmvattnets tillbakaläsning (1.2.74) läser start och stopp i en läsning och försöker en gång till om
  Husdata-gatewayen släpper anslutningen.

## 1.2.74 (2026-11-13)
- **Varmvattenspärren vid dyrt elpris fäster nu** (Thermia via Husdata): när elen är dyr sänks bara
  varmvattnets startvärde (så ingen dyr laddning startar förrän tanken är kall). Stoppvärdet ligger kvar på
  normalnivån. Förut sänktes även stoppet till 40 °C, vilket pumpen inte tog emot (den visade 60 °C), så en
  laddning som ändå startade under en dyr timme gick ända upp till 60 °C.
- Efter varje ändring läses start- och stoppvärdet tillbaka från pumpen. Fäster de inte görs nya försök (högst
  tre per värde) med en varning i loggen, i stället för att motorn tyst tror att det gick.

## 1.2.73 (2026-11-13)
- **Ny stil i appen (standard)**: lugnare ytor utan gradienter, glas och färgad glöd, en accentfärg bara på det som
  betyder något, inga emoji i flödet och planen, inga versaler med spärrning, lättare vikter och en enda knappstil.
  Överst står priset just nu ("Billigt just nu · 0,83 kr/kWh") i stället för en slumpad rad. Flödet "Just nu",
  laddringen och skylinen behåller sina färger.
- **Klassisk stil** finns kvar under Inställningar → Appen → Stil, för den som vill ha det gamla utseendet (med
  glas och dygnsfärger som förut). I den nya stilen är glas och dygnsfärger av som standard men går att slå på.

## 1.2.72 (2026-11-13)
- **Större graf i appens Historik** (#371): tryck på effektgrafen så öppnas en stor, lättläst version med axlar,
  tider och teckenförklaring, samma periodval (24 h, 7 d, 30 d, 1 år) och värdena där man trycker eller drar med
  fingret.
- Översatt: "30 dagar" och raden under varje enhet i "Höll vi planen?".

## 1.2.71 (2026-11-13)
- **Laddplanen räknar med kyla** (av natanoj, valfritt och avstängt som standard): när det blir kallare drar värmen
  mer, så säkringen räcker till mindre ström åt bilen och laddningen sprids över fler timmar. Hur mycket mer huset
  drar per grad lärs ur historiken (eller anges). Slås på med `ev_planning.heating_adjustment.enabled: true`, se
  `config/house_config.example.yaml`. I projektets hus lär den sig ungefär 0,13-0,16 kW per grad under 10 °C.

## 1.2.70 (2026-11-13)
- **Säger till när en nyare version finns**: appens sidhuvud visar "✓ senaste" bara när det är bekräftat, annars en
  knapp "Ny version X" med hur man uppdaterar. Webben visar en banderoll överst på Översikt, och motorn skickar en
  avisering per ny version. HA-tillägget frågar Supervisor (nytt: `hassio_api: true`), Docker jämför med senaste
  bildbygget. Fel som redan är rättade försvinner först när man uppdaterat; de flesta hus körde en äldre version.

## 1.2.69 (2026-11-13)
- **"Databasen svarar inte" blir ett samlat fel** när disken inte är full: `PoolTimeout` och liknande rapporteras som
  ett enda fel (`database: DatabaseUnavailable`) i stället för ett per modul, så att en riktig bugg (som poolfelet i
  PR #363) inte försvinner ur sikte. Full disk rapporteras fortfarande inte; användaren får en avisering som förut.

## 1.2.68 (2026-11-13)
- **Kompressorn via myUplink** (#184): den direkta myUplink-drivrutinen tolkar NIBE:s kompressorstatus (koderna
  20/40/60/100 och text som "Kör") som HA-vägen. Förut räknades varje kod över 0, även "stoppad", som att pumpen gick.
- **Appens aviseringar på installationens språk** (#202): "fulladdad", "kabeln lossnade", "lampa offline" och
  "sensor saknas" översätts nu som motorns aviseringar.

## 1.2.67 (2026-11-13)
- **Full disk och databasen nere räknas inte längre som fel i EnergyWizard**: de beror på datorn den körs på. De
  rapporteras inte, syns inte som fel på Installationer och blir inga ärenden, och husets logg visar dem som
  varningar. I stället får användaren en avisering (högst var sjätte timme): "Disken är full" eller "Databasen svarar
  inte", med vad man kan göra.

## 1.2.66 (2026-11-13)
- **Felrapporterna får loggen med** (#227): när ett fel rapporteras följer husets logg de senaste två timmarna med
  (högst 400 rader), utöver felraderna och de senaste besluten, så att felet går att förstå utan att fråga.
- **Inget känsligt följer med**: allt saneras rad för rad i huset (`log_scrub.py`) och igen i samlaren innan det kan
  hamna i ett offentligt ärende. Bort tas husets egna namn ur Home Assistant och inställningarna (platsen, personer,
  zoner, telefoner, användare, bilnamn som blir `<bil 1>`, `<bil 2>`), adresser och värdnamn, IP- och MAC-adresser,
  e-post, token och nycklar, lösenord, koordinater och serienummer. Entiteter visas bara med sin domän
  (`sensor.<…>`). En rad där något ändå ser känsligt ut tas bort helt. Felsökningsutdraget går som förut att stänga
  av i Inställningar.

## 1.2.65 (2026-11-10)
- **Licenser och ursprung förtydligade** (#231): FTW-drivrutinerna från srcfl/device-drivers används enligt deras
  licens (AGPL-3.0). Upstreams LICENSE, NOTICE, LICENSING och tredjepartsnotiser följer nu med, och ändringen i
  `deye-svk.lua` (#215) står i `smartbox/ftw_drivers/NOTICE.md`. Påståendet att Sourceful gett ett särskilt OK är
  struket. Licenstexten följer med i alla bilder.
- **Telemetrin**: fortfarande alltid på i EnergyWizards byggen och utan avstängning, men den beskrivs inte längre
  som ett villkor för att använda programmet. AGPL ger alla rätt att ändra koden, även ta bort telemetrin.

## 1.2.64 (2026-11-08)
- **Språket följer Home Assistant**: har installationen inget eget valt språk används Home Assistants språk, i appen,
  på webben och i tilläggets logg. Valt språk i EnergyWizard går som förut före. (Idé från Energy Pilot.)
- **Tilläggets logg på installationens språk**: motorns utskrifter och startmeddelandena översätts med samma ordlista
  som gränssnitten. De vanligaste raderna (planer, beslut, laddning, spabad, modeller) är översatta till engelska.
  Husets egen logg (Inställningar → Logg) sparas som förut och översätts när den visas.

## 1.2.63 (2026-11-08)
- **Engelska överallt** (#202): drygt 250 texter som fortfarande var på svenska är översatta (Inställningar,
  Elbil, Historik, Aviseringar, Installationer). Översättaren hittade inte texter som stod med emoji eller
  skiljetecken först i ordlistan; de matchar nu. Meningar med namn ("… har varit onåbar", "<bil> laddar") översätts
  med regler, och datum följer valt språk.
- **NIBE "Status kompressor" (43427)** (#184): statuskoderna 20/40/60/100 (stoppad/startar/går/stoppar) och texter som
  "Running"/"Stopped" tolkas rätt. Förut räknades varje kod över 0 som att kompressorn gick.

## 1.2.62 (2026-11-08)
- **Bil utan batterinivå laddas efter schemat** (#204): saknar bilen batterinivå i Home Assistant (t.ex. Zeekr) men
  har ett påslaget schema eller "klar senast" planeras laddningen som om bilen stod på 20 %. Bilen slutar själv när
  den är full. Förut planerades ingenting och laddboxen pausades efter några procent.
- **Värmepump utan utegivare** (#204): en climate-pump som svarar räknas som levande även utan utetemperatur. Förut
  trodde vakthunden att kontakten var bruten, tvingade 21 °C och visade "Tappat kontakt > 45 min" som status.
- **Ser mätaren elbilen?** En gång per dygn jämförs husets förbrukning under laddtimmar med samma timmar utan laddning.
  Sitter laddboxen bakom en egen mätare drar EnergyWizard inte längre av bilen från husets förbrukning och visar
  varför. (Idé från Energy Pilot.)

## 1.2.61 (2026-11-08)
- **Lampknapparna klarar reläer** (t.ex. Shelly som `switch.*`): tänd och släck går via `homeassistant.turn_on/off`,
  så lampor och reläer kan blandas. Fönstergruppen kan vara en lista med grupper och enskilda lampor, grupper i
  grupper följs hela vägen (nattregeln för en lampa i en undergrupp gällde förut inte) och `skip` utesluter
  ersatta lampor.

## 1.2.60 (2026-11-08)
- **Laddat och vad det kostade** (Bil i appen, Elbil på webben): elbilsladdningens kWh och kronor idag, den här
  veckan och den här månaden, med hur mycket som kom från solen. Från nätet räknas full köpkostnad, från solen vad
  elen annars hade sålts för. Energin räknas från uppmätt effekt (inte laddboxens sessionsmätare), och har loggen
  luckor står det "delvis" i stället för en för låg siffra. (Idé från FTW 0.162.)
- Batteriplaneraren kan simulera att husbatteriet täcker husets egen förbrukning medan elbilen laddar
  (`battery_ev_offload_backtest.py`); beteendet i drift är oförändrat.

## 1.2.59 (2026-11-08)
- **Startar på äldre x86-processorer igen** (#202): NumPy 2.4 kräver x86-64-v2 och tillägget kraschade direkt vid
  start på äldre datorer. Alla images låser nu NumPy till 2.3.
- **Engelska som standard för den som inte har svensk webbläsare**: har installationen inget valt språk följer appen
  och webben webbläsarens språk (svenska om den är svensk, annars engelska). Ett valt språk går som förut före.

## 1.2.58 (2026-11-08)
- **Varför laddar bilen långsammare än planen?** Drar bilen tydligt mindre ström än EnergyWizard beställt i fem
  minuter visas en förklaring överst i appen och på webben: laddboxens lastbalansering eller kretsgräns (Easee),
  laddboxens maxgräns, laddboxens egen anledning eller att det är bilen som begränsar. Går laddboxens gränser inte att
  läsa (Easee: sensorerna är avstängda som standard i Home Assistant) säger texten det och hur man slår på dem.
- **Höll vi planen?** (Historik i appen och på webben): per enhet hur stor del av minuterna elbilen, värmepumpen och
  husbatteriet gjorde det EnergyWizard beställde, idag eller igår, och när de avvek. Inget sparas i skuggläge.
- **Skickade aviseringar** (Notiser i appen, Aviseringar på webben): de senaste 7 dygnens aviseringar med hur det
  gick: skickad, misslyckad (med orsak), avstängd kategori eller ingen mottagare.
- Appens laddschema kunde ge ett JS-fel om det ritades innan bilarna hunnit läsas in.

## 1.2.57 (2026-11-08)
- **Felrapporter säger var felet sitter**: ett programfel i motorn skickar nu kodplatsen (fil, rad och funktion), aldrig
  feltexten, så att det går att rätta utan att fråga användaren.
- **Omstarter av Home Assistant räknas inte som fel**: svar 502/503/504 och avbrott kortare än cirka fem minuter
  loggas som väntan. En token som inte godkänns (401) får ett tydligt eget meddelande.
- **Badtider och eco-golv under appens inställningar** (Effekt), utöver spabadsrutan.
- **Installationer** (utvecklarens sida): nyckeltal, fel grupperade över alla hus, en kompakt rad per hus med filter.

## 1.2.56 (2026-11-08)
- **Badtider för spabadet**: välj vilka dagar och tider ni brukar bada (appens spabadsruta eller Spabad på webben).
  Utanför badtiderna får badet svalna till eco-golvet och värms upp i tid före nästa badtid, på de billigaste
  timmarna. Inga badtider = badet hålls varmt som förut. Kört mot 60 dygns historik i ett hus med välisolerat bad:
  helgbad 10-18 sparar ungefär 25 % med eco-golv 30 °C och 34 % med 25 °C, utan att badet någonsin var kallt vid
  badtidens början (`spa_bath_backtest.py` räknar på det egna huset).
- **Appens framsida** visar inte längre planklockan; den finns under Plan.

## 1.2.55 (2026-11-08)
- **"Klar senast" från Home Assistant** (#200): en valfri `ready_by`-entitet per bil (och `ready_soc`) går före
  veckoschemat, och en ändring räknar om laddplanen direkt. Se README.
- **NIBE via kurvförskjutningen** (#200): utan rumsbörvärde styr EnergyWizard pumpen med värmekurvans förskjutning
  (t.ex. 47011 via nibegw och Nibe Heat Pump), och guiden kopplar den.

## 1.2.54 (2026-11-08)
- **Skonar flashminnet i växelriktare och batterier** (#194): värden i Home Assistant (lägesval och effektbörvärden)
  skrivs inte om de redan stämmer, och inom samma batteriläge skrivs ingen ny effekt förrän ändringen är minst 200 W
  eller 10 %. Håll-vid-liv-skrivningar som vissa batterier kräver (t.ex. Solis tvångsladdning) skrivs som förut.
  Exportgränsen och värmepumpen var redan skyddade.
- **Skonar minneskortet** i tillägget: databasen samlar sina skrivningar i stället för att tvinga ut varje rad till
  kortet (Raspberry Pi med SD-kort, HA Green). Vid strömavbrott kan de sista sekundernas loggrader gå förlorade.

## 1.2.53 (2026-11-07)
- **Värmepumpen står inte som "Vilar" när läget är okänt** (#184): utan kompressorgivare visas bara innetemperaturen.
  Guiden kopplar nu NIBE:s kompressorfrekvens eller kompressorstatus (myUplink, nibe_heatpump), så att flödet visar
  när pumpen går. Statustexter som "on"/"off" läses också.

## 1.2.52 (2026-11-07)
- **Aviseringar till den som är hemma** (valfritt, Inställningar → Aviseringar): aviseringar om huset går till
  telefonerna vars person är hemma enligt Home Assistant (`person.*`). Är ingen hemma går de till alla personers
  telefoner; vet Home Assistant inte var någon är går de till den valda telefonen som förut. Samma regel i motorn och
  i mobilappen.

## 1.2.51 (2026-11-07)
- **Egna laster** (#192): prylar med effektsensor (t.ex. smartpluggar) kan läggas in under `loads:` i installationen.
  De syns som egna rader i "Vad drar strömmen" och räknas bort från det oförklarade (se README).
- **"Vad drar strömmen"** (#191) visar bara elbil, värmepump och spabad om huset har dem.
- **Historiken visas även med ogiltiga givarvärden** (#186): "inf"/"nan" i loggen gjorde att sidan blev tom. Sådana
  värden sparas inte längre, och felrutor på webben visar felkoden även via Home Assistants Ingress.

## 1.2.50 (2026-11-07)
- **Bilvärmen hålls på riktigt**: en sovande Tesla uppdaterar inte sin klimat-entitet, så "på" kunde stå kvar fast bilen
  slutat värma, och då värmdes den aldrig igen. Under timmen värmen hålls begärs nu en färsk avläsning från bilen var
  femte minut (bilens uppdateringsknapp om den finns, annars `homeassistant.update_entity`).
- **Inget falskt fel när bilen vaknar långsamt** (#190): värmekommandot väntar upp till 60 s, och svarar Home Assistant
  ändå inte räknas det som lyckat om bilen står på önskat läge.
- **"Just nu" är samma komponent i appen och på webben**: samma siffror, statusord och riktningar på båda ställena.
- **Aviseringar**: längre tidsgräns mot Home Assistant (#188). **Gallringen** hoppar över loggtabeller som huset inte har (#189).

## 1.2.49 (2026-11-07)
- **Appens framsida visar vad som händer just nu**: ett flöde med sol, nät och batteri till vänster, huset i mitten och
  det som drar el till höger. Varje del har en siffra och ett statusord, och prickarna rör sig åt det håll elen går.
  Rutorna för nät, sol, varmvatten och billigaste timmen, som nu syns i flödet och planen, är borttagna.
- **Planklockans remsa visar hela planen** och går att dra i hela vägen. Förut räckte den bara 12 timmar.
- **"Nu"-knappen i planklockan** ligger inte längre ovanpå Skyline/Klocka-valet.
- **Besparingssensorn i Home Assistant** (`sensor.smartbox_besparing_idag`) finns från dygnets första timme. Förut
  saknades den före lunch, och kortet visade "Enheten hittades inte".
- **Den gamla Streamlit-dashboarden är borttagen** (webben och appen har ersatt den).

## 1.2.48 (2026-11-07)
- **Easee kopplas helt av guiden**: laddboxens serienummer, påslagsbrytaren och alla entiteter (effekt, ström, session,
  livstid, online) hittas oavsett språk och vad boxen heter. Förut kopplades bara status, och utvecklarens boxnamn
  skrevs in åt alla.
- **Easees fasströmmar läses igen** (nyare integration döper dem `state_inCurrentT3` osv.), så bilarnas faser och
  maxström kan läras in.
- **Inga inbyggda laddboxar**: utvecklarens två Easee-boxar (serienummer, entiteter, påslagsbrytare) låg som standard i
  koden. Fasminnet gäller nu per laddbox; förut delade alla boxar samma minne.

## 1.2.47 (2026-11-07)
- **Varning när växelriktaren inte svarar via en FTW-drivrutin** (#184–#186): Översikt visar felet, adressen och vad
  man kan kontrollera, i stället för tomma flikar för sol, batteri och historik.
- **Elbil-knapparna** (#182): förklaring på varje knapp, och "Max"/"Ladda nu" använder bilens maxström
  (`charger.max_a`, annars det inlärda, annars 16 A) i stället för fasta 16 A.
- **Guiden väljer inte elmätarens produktion som solceller**: Tibber Pulses och P1-mätarnas "production" är exporten
  till nätet, inte solen.

## 1.2.46 (2026-11-07)
- **Överstyrningar sparas igen**: långa värden (t.ex. gästladdning) fick inte plats i databasen och föll med ett fel.

## 1.2.45 (2026-11-07)
- **Telemetrin är obligatorisk**: den är ett villkor för att använda EnergyWizard och går inte längre att stänga av.
  Vill du inte dela den ska du inte använda EnergyWizard. Vad som skickas står i README under "Telemetri"
  (utrustning, ungefärliga storlekar, inställningar och feltyper, aldrig namn, adress eller mätvärdeshistorik).
  Valen `telemetry_opt_in` och `anonymous_ping` i tillägget läses inte längre, och det anonyma livstecknet är borttaget.

## 1.2.44 (2026-11-07)
- **Guiden summerar MPPT-modulerna** (#139): hittar den en effektgivare per MPPT-modul (t.ex. Fronius GEN24) föreslår
  den alla moduler summerade i stället för bara den första.

## 1.2.43 (2026-11-07)
- **Flera växelriktare**: den generiska soldrivrutinen kan summera solproduktionen från flera växelriktare
  (`sum_inverters: true`, se README).
- **Elbil-sidan visar laddningens faser och maxström** per bil, och om de kommer från installationen, är inlärda av
  laddningarna eller är standard.

## 1.2.42 (2026-11-07)
- **Ingen falsk sol när batteriet säljer** (#175): korrigeringen för en fastfrusen solgivare räknade all export som
  sol. Nu räknas batteriets urladdning bort först.
- **Flödesbilden** (#177): prickarna till värmepump, varmvatten, elbil och spabad går nu ut från huset.
- **Uppmätt värmepumpseffekt** (#178): "Vad drar strömmen" och COP använder pumpens egen mätning (NIBE lokal,
  HeishaMon) i stället för en uppskattning ur framledningen.
- **Värmepumpen räknar med tidstariffen** (#179): billiga och dyra kvartar rangordnas och jämförs på spotpris plus
  tidstariff, så att kvarten före 22 inte räknas lika billig som kvarten efter.
- **Effekttariffens höglasttid går att ställa in** (#180): den var hårdkodad till ett nätbolags tider. Välj egna tider,
  tidstariffens tider eller ingen höglasttid under Inställningar → Elpris och avgifter. Raden "Aktuell effekttariff"
  visas bara för den som har en tariff inställd.

## 1.2.41 (2026-11-06)
- **Tomt batterifält blir inte längre 0**: ett tömt maxnivå-, effekt-, storleks- eller verkningsgradsfält som sparats
  som 0 eller tomt används som standardvärde. Annars kunde maxnivå 0 stoppa all laddning. (Samma fel som FTW
  rättade i 0.158.3, hittat genom att bevaka deras ärenden.)

## 1.2.40 (2026-11-06)
- **Samma hus räknades två gånger**: motorn, webben och appen skriver i samma inställningsfil, och utan lås kunde
  en av dem skriva tillbaka en gammal bild så att installations-ID:t försvann. Då dök huset upp som ett nytt på
  Installationer. Skrivningarna är nu låsta och läses färskt från disk, och ID:t har en egen reservfil.
  Insamlaren slår ihop befintliga dubbletter (samma utrustning, det gamla tystnade innan det nya dök upp).

## 1.2.39 (2026-11-06)
- **Anonymt livstecken**: med telemetrin avstängd skickas en gång per dygn bara det hashade installations-ID:t och
  versionen, så att alla installationer syns i räkningen. Inget om utrustning, hus eller mätvärden. Stängs av helt
  med det nya reglaget `anonymous_ping` (README och DOCS beskriver exakt vad som skickas).

## 1.2.38 (2026-11-06)
- **Hemskärmen putsad**: lugnare rutor utan tunga ramar, enheten direkt efter siffran, bilarna som brickor med
  laddstapel, beslutsraderna på två rader i stället för att klippas, och Skyline/Klocka-knapparna i kortets hörn.
  Med stor text i telefonen finns ett extra kompakt steg, så att allt ryms utan scroll på en vanlig telefon.

## 1.2.37 (2026-11-06)
- **Fler batterier kan styras** (ej provade på riktig hårdvara – börja i skuggläge):
  - **Sonnen** via integrationen sonnenbatterie: manuellt läge och laddning/urladdning med vald effekt.
  - **Victron ESS** via hass-victron: nätets börvärde (+ laddar från nätet, − laddar ur).
  - **Kostal Plenticore**: "håll" – lägsta laddnivå sätts till nuvarande så att batteriet sparas till dyra timmar.
  - **Pixii, Deye och Sigenergy** direkt via Sourcefuls drivrutiner: nytt val i installationsguiden, "Låt EnergyWizard
    styra batteriet".
- SMA och Alpha ESS läses fortfarande (styrning kräver SMA:s Modbus-register respektive Alpha ESS molnschema).

## 1.2.36 (2026-11-06)
- **Batteriet hölls tillbaka av en elbil som inte var inkopplad** (#174): batteriet räknar nu elbilen som laddande först
  när laddboxen faktiskt drar ström. Manuell tvångsladdning väntar tills kabeln sitter i, och kontaktorskyddet släpper
  när bilen inte är inkopplad. Laddboxstatusen `not_connected` (Garo m.fl.) känns igen överallt i motorn.
- **Batteriets effekt med två givare** (#139): batterier med en givare för laddning och en för urladdning (t.ex. Fronius
  GEN24 "Storage charging/discharging power") väljs av installationsguiden i stället för en ensam, ibland fel, effektgivare.

## 1.2.35 (2026-11-06)
- **Ny hemskärm i appen**: planklockan är större och texten i den skalar med klockan (krympte förut med stor text tills
  texten trängdes ut över ringen). Under beslutsraderna finns sex kompakta rutor i stället för två stora: **Inne**
  (temperatur, mål, värmepumpens läge), **Nät** (köper/säljer, pris), **Sol** på dagen eller **Varmvatten** på natten,
  **Batteri** (om du har ett) eller **Billigast** härnäst, **Sparat** (tryck för idag/7 d/månad) och **Idag** (förbrukat).
  Bilarnas laddnivå visas på en rad. Allt ryms utan scroll på en vanlig telefon.

## 1.2.34 (2026-11-06)
- **Guiden kommer ihåg alla val** (#173): även elmätarvalen (hela huset, säljeffekt, annan byggnad), kryssrutorna för
  generisk styrning och direkt anslutning till växelriktare (drivrutin, IP-adress, port, roll) fylls i som du lämnade dem.

## 1.2.33 (2026-11-06)
- **Guiden kommer ihåg dina val** (#173): vilka bilar och enheter du kryssat i, bilarnas namn och batteristorlek sparas
  när du sparar (eller laddar ner filen) och fylls i igen nästa gång, även efter en ny skanning. Förut stod guidens
  förval där igen (alla ikryssade, gissade namn).

## 1.2.32 (2026-11-06)
- **Elmätaren hittas** (#171): en Tibber Pulse med bara köp- och säljeffekt (utan spänning och ström per fas) känns igen
  av installationsguiden. I guiden kan man också välja en egen sensor för **säljeffekt**, så att export syns även när
  mätarens effektsensor bara visar köp.
- **Skuggläget** (#172) visar inte längre skrivningar till en Thermia/Husdata-pump som inte har någon adress.

## 1.2.31 (2026-11-06)
- **Försäljning visades som köp** (#171): Tibber Pulse med nyare entitetsnamn (efter hemmets namn) hittades bara via
  spänning × ström, som saknar tecken. Nu hittas Pulsens köp- och säljeffekt oavsett namn, och loggen säger vilka
  givare elmätaren använder.
- **Effektgivarnas tecken i webben**: Inställningar har reglage för att vända tecknet på nätets och batteriets effekt.
- Laddnivå "inf %" visas inte längre; ogiltiga tal (inf/nan) från Home Assistant räknas som saknade.

## 1.2.30 (2026-11-06)
- **Orimlig batterieffekt** (#139): visar batteriets effektgivare mer än ett husbatteri kan (t.ex. 18,2 kW) räknas den
  inte in i husets förbrukning, och Översikt säger att troligen fel givare valts (t.ex. energi i kWh) och var man
  väljer rätt.

## 1.2.29 (2026-11-06)
- **Aviseringar till eget skript** (#170): mottagaren av aviseringarna kan vara ett skript i Home Assistant (får
  variablerna `title` och `message`) eller vilken notify-tjänst som helst, inte bara en telefon.
- **Nya formulär på webben**: listor, fält och kryssrutor har fått samma formspråk som korten (rundade, egen pil, tydlig
  fokusring), i ljust och mörkt tema.
- **Lugnare logg när Home Assistant är nere**: motorn pausar 30 s efter ett misslyckat försök i stället för att varje
  avläsning försöker igen, felraden skrivs vid tredje försöket och sedan var tionde, och nätverksfel skrivs utan
  felspår.
- Bilens uppdateringsknapp (t.ex. Leaf) trycks i bakgrunden; att tillverkarens moln svarar långsamt är ingen varning.
- Appens felrapporter tar med var felet uppstod.

## 1.2.28 (2026-11-06)
- **Senaste skanningen visas alltid** (#168): resultatet av "Skanna mitt Home Assistant" sparas i installationen och
  visas med datum och tid när man kommer tillbaka till Inställningar, även efter att man sparat och även när Home
  Assistant-appen startat om.
- README: tydligare om solcellsexporten (#169). Vid minuspris regleras bara exporten ner till noll; över 0 kr exporteras
  överskottet som vanligt.

## 1.2.27 (2026-11-06)
- **Webben hämtar alltid senaste versionen** (#167): app.js och style.css länkas med versionsnummer. Home Assistant-appen
  på iOS kunde visa en gammal, sparad stilmall (t.ex. den grå mobilmenyn) trots att en ny version var installerad.
- **Husets förbrukning negativ** (#139): Översikt visar alltid delarna (sol + nät − batteri) när huset räknas negativt,
  så att man ser vilken givare som visar fel. Knappen för att vända batteriets tecken visas när den hjälper.

## 1.2.26 (2026-11-06)
- **Appen hoppade upp till toppen** när man scrollade (stor text): uppdateringen var 5:e sekund ritade om sidan med
  scrollen överst. Scrollpositionen behålls nu.
- **Klockan vreds av misstag** när man scrollade med fingret på den: ett lodrätt drag scrollar nu sidan, och tiden väljs
  först när man vrider eller trycker.

## 1.2.25 (2026-11-06)
- **Inga inbyggda pumpadresser** (#165): Thermia/Husdata läses bara när pumpens adress är angiven (PUMP_IP eller
  `heat_pump.connection.modbus_host`). Förut försökte motorn mot två fasta adresser och skrev ett fel varje minut hos
  den som inte har Husdata.
- **Batteriets tecken** (#166, #139): räknas husets förbrukning negativ men går ihop med omvänt tecken på batteriets
  effekt, föreslår Översikt "Vänd tecknet på batteriets effekt". Ändringen gäller direkt, utan omstart.
- **Mobilmenyn** (#164): den utfällda menyn på webben har tät bakgrund och full textfärg - var grå och svårläst i ljust tema.

## 1.2.24 (2026-11-06)
- **NIBE via myUplink hittas** (#162): entiteter med bara myUplinks parameternummer i namnet (t.ex. "Utomhustemperatur
  (40004)") känns igen, även när enheten inte heter något med värmepump. Installationsguiden sa felaktigt "Husdata
  redan ansluten" när innetemperaturen kom från rumsgivare. Det kräver nu att Husdata faktiskt är vald och att pumpen
  loggar framledning.
- **Skanningen finns kvar** (#163): resultatet av "Skanna mitt Home Assistant" ligger kvar i en timme när man byter flik
  eller när Home Assistant-appen laddar om sidan, tills man sparar.
- Priskällekortet kunde ge ett skriptfel om man bytte flik medan det laddade.

## 1.2.23 (2026-11-06)
- **Dolda flikar** (#161): webben döljer flikarna Spabad, Elbil, Värmepump och Solceller när installationen saknar den
  utrustningen (Solceller ligger kvar om det finns ett husbatteri). Egna flikar kan döljas med `ui: hidden_tabs:
  [prognos, temperaturer]` i house_config.yaml. En dold flik öppnar Översikt.
- **Batteriets effekt i flödesbilden** (#160): batterirutan på Översikt visar effekten, t.ex. "Batteri · 850 W".

## 1.2.22 (2026-11-06)
- Sponsringspåminnelsen berättar vad utvecklingen kostar (runt 1 000 € de senaste veckorna) och visas en gång till
  den här månaden, på installationens språk. Den kan som förut stängas av i inställningarna.
- Appen: sponsringsrutan visas som en ruta mitt på skärmen (låg tidigare längst ner på sidan) och går att scrolla
  med stor text.

## 1.2.21 (2026-11-06)
- **NIBE via Home Assistants myUplink-integration** (#158): ny drivrutin som läser värmepumpen via integrationens
  entiteter. Installationsguiden kopplar dem själv via NIBE:s givarkoder (BT1 ute, BT2 framledning, BT3 retur,
  BT7/BT6 varmvatten, BT50 rum) och gradminuter. För att styra väljer man rumsbörvärdet själv.
- Installationsguiden tog en nätverksskanners post för pumpens nätverkskort (t.ex. NetAlertX, "Nibe") för
  värmepumpen. Nu krävs temperaturgivare eller en climate-entitet.
- **Värmepump-flikens mätvärden** (#159): kortet "Just nu" på webben med kompressor, frekvens, el in, framledning,
  retur och COP. NIBE S1155/S1255 lokalt ger frekvens, el och uppmätt COP ur pumpens energilogg.

## 1.2.20 (2026-11-06)
- Appen med mycket stor text: när en flik måste scrolla fick planlistan på Plan-fliken bara 18 px höjd. Alla delar
  får nu sin naturliga höjd när sidan scrollar.

## 1.2.19 (2026-11-06)
- **Appens hemskärm med stor text**: med förstorad text i telefonen klipptes planklockans staplar av och sol- och
  nätrutorna kläms ihop bakom besparingsraden. Nu krymper planen stegvis, rutorna har en minsta höjd, och får det
  ändå inte plats går hemskärmen att scrolla i stället för att något göms. Provat i 411×914, 411×800 och 360×640 med
  normal och förstorad text, både klocka och Skyline.

## 1.2.18 (2026-11-06)
- **Kallt inne räknas först efter 30 minuter**: notisen "Kallt inomhus!" och värmetvånget oavsett elpris kommer
  först när det varit kallt i 30 minuter i följd. En vädring eller öppen dörr nära givarna (t.ex. 21,8 → 14,6 °C
  under några minuter) ger ingen notis och ingen dyr värme.

## 1.2.17 (2026-11-06)
- **Färdigbyggd bild**: Home Assistant hämtar tillägget som en färdig bild (amd64 och aarch64) i stället för att
  bygga det på din maskin. Uppdateringar går på någon minut och misslyckas inte längre på maskiner med lite minne.
  Den här uppdateringen är den sista som byggs på din maskin, och den kan ta en stund.

## 1.2.16 (2026-11-06)
- **Innetemperaturen räknade in utegivaren** (#149): en utegivare som var förkryssad bland innegivarna gav t.ex.
  (18,2 + 2,4) / 2 = 10,3 °C och larm om kallt hus. Utegivare räknas aldrig in i innetemperaturen. I givarlistan visas
  de som utegivare utan kryssruta, och de går inte att spara som innegivare.
- **Rumsbörvärdet till NIBE, myUplink och HA-climate** (#151): skickades i tiondelar (200 i stället för 20,0 °C) och
  avvisades. Skickas nu i °C. Thermia får exakt samma registervärde som förut.
- **NIBE lokalt** (#152): en lyckad skrivning rapporterades som misslyckad när pumpen (S1255) svarar med hela punkten.
  Ett avvisat anrop loggar nu statuskoden (t.ex. HTTP 403 när ändringar inte är tillåtna i pumpens meny 7.5.15).
- **Utan spabad** (#156): inga spabadsrader i loggen och inga anrop till spadrivrutinen.
- **Loggen live** (#154): Logg-fliken på webben uppdateras var 10:e sekund (kan stängas av).
- Pumpar som sparar börvärdet i hela grader (Thermia) fick samma börvärde omskrivet varje minut när det var en halv
  grad. Avrundningen godtas nu.

## 1.2.15 (2026-11-06)
- **Bilvärmen håller temperaturen**: när du startat värmen från appen och bilen själv stängt av klimatet kollar
  EnergyWizard 10 minuter senare. Har kupén svalnat mer än 1 °C under önskad temperatur startas värmen igen
  (högst 3 gånger, i en timme från knapptrycket, och inte om bilen kört iväg).
- **Thermia via ThermIQ** (#153): ny drivrutin för ThermIQ-MQTT/ThermIQ-ROOM via ThermIQ:s HA-integration. Den läser
  inne-, ute-, framlednings-, retur- och varmvattentemperatur samt gradminuter, kompressor och larm, och styr
  rumsbörvärdet och varmvattnets start/stopp. Installationsguiden känner igen den själv. Den är inte provad mot en
  riktig pump än, så kör i skuggläge först.

## 1.2.14 (2026-11-06)
- **Minutloggen tappades** hos hus vars drivrutin rapporterar på/av som sant/falskt: databasen vägrade raden
  (DatatypeMismatch). Sådana värden sparas nu som 1/0.
- Installationer visar bara fel som **fortfarande uppstår**: ett kvarstående fel rapporteras varje timme, och det som
  inte setts på 75 minuter eller hör till en äldre version försvinner.

## 1.2.13 (2026-11-06)
- **Färre falsklarm**: tillfälliga nätverksfel (Home Assistant eller väderprognosen svarade inte en stund) är
  varningar, och på Installationer visas de grått för sig – bara riktiga fel visas i rött.
- FTW-drivrutinerna provas automatiskt mot Sourcefuls enhetssimulator vid varje ändring (Sungrow: läsning och
  styrning fungerar; sju av åtta läser rätt).

## 1.2.12 (2026-11-06)
- **NIBE lokalt REST fungerar mot riktiga pumpar** (#145, felanalys av larsfrisk): läsningen kraschade med "Bad file
  descriptor" när pumpen stängde anslutningen efter svaret. Tomt produktnamn (S1255) godtas och modellens register
  väljs, felets typ syns i loggen, och varmvattentemperaturen läses för alla värmepumpar (inte bara Thermia).
- **Bilens faser och maxström lärs in** av laddningarna när installationen inte anger dem.
- **Installationsguiden**: batteri eller växelriktare utan Home Assistant-integration kan väljas via en FTW-drivrutin.
- **Skyline**: avläsningen ligger ovanför staden, höjden anpassas efter huset, billigaste och dyraste timmen märks,
  och soluppgången syns på natten.

## 1.2.11 (2026-11-06)
- **Gästbil** (#131): ladda en bil som inte är din på valfri laddbox – ange kWh och ev. klar-tid i appen (Bil → Gästbil),
  så laddas de billigaste timmarna fram till dess, alltid under säkringen. Avslutas när kabeln dras ur.
- **Effektavgift efter månadens högsta timmar** (#141): för Norges effektledd och nätbolag som tar betalt efter snittet
  av de högsta timmarna i trappsteg (Elförbrukning → Effektavgift efter högsta timmar).
- **Fler batterier kan styras**: färdiga förinställningar för GoodWe, SolarEdge med batteri, Sungrow (mkaiser),
  Huawei LUNA2000, Tesla Powerwall och Enphase – installationsguiden fyller i dem själv. Kör i skuggläge först.
- **Sourcefuls FTW-drivrutiner** (`driver: ftw`): 93 drivrutiner för växelriktare, batterier och mätare som läser
  direkt från enheten utan Home Assistant-integration (t.ex. Pixii). Läsande; styrning slås på per verifierad enhet.
- **Batteriet säljer aldrig när export är avstängd**: urladdningen begränsas till det huset köper.
- Huawei-batterier hittas av installationsguiden (räknades förut som en telefon), och en Powerwall tas inte för en bil.

## 1.2.10 (2026-11-05)
- **Planvyn Skyline** överst på förstasidan i appen och på webben (förvald), med planklockan som val. Dygnet som en
  stad: högt hus = dyr el, tända fönster = huset använder el, solen över staden, bilarna på vägen, batteriet i vattnet.
- **Besparingen räknas mot ett vanligt hushåll** (toppar morgon och kväll) och inklusive moms, i appen, på webben och
  i HA-sensorn. Rättvisare än det tidigare jämna dygnssnittet.
- **Färre falska fel**: en enstaka timeout mot Home Assistant är en varning (fel först efter tre i rad), och loggen
  visar rätt källa och felförloppet en gång.
- Appen: "alla rum" fungerar, raderna i "vad görs nu" ligger i linje, rätt moms i appens priser.
- Webben: landet syns på varje installation, dygnsgrafen är läsbar i mobilen.

## 1.2.9 (2026-11-05)
- **Laddschemat för hela veckan på webben** (#142): Elbil-fliken har en rad per veckodag (som appen), en knapp för
  samma schema alla dagar, och visar vilket mål planen räknar med just nu ("fredag 07:00 · 100 %"). Översikten
  skriver veckodagen.
- **Planklockan på förstasidan** i appen och på webben: en kvart per streck, färg när batteri eller bil gör något,
  solprognosen som krans, dra visaren för att se pris och plan vid valfri tid, och de närmaste 12 timmarna under.
- **Graferna i appens Historik** har tunna linjer och en skala (förut breda band utan värden).
- **Sourcefuls FTW-drivrutiner kan köras** (lua_host.py): alla 54 host-funktioner finns, 91 av 93 drivrutiner startar
  (de två sista kräver inloggning/nyckel). Verifierad mot en riktig Shelly 3EM. Inte inkopplad i motorn än.

## 1.2.8 (2026-11-05)
- **Logg för hela installationen**: allt EnergyWizard läser in, bestämmer (med orsak), skickar till enheterna,
  aviserar och får för fel - från motorn, appen och webben. Webben: sidan Logg (filter, sök, ladda ner 2 dygn som
  supportfil att bifoga i en issue). Appen: Inställningar → Logg. Sparas i ditt hus i 14 dygn, bara ägaren ser den.
- **Bilens värme visas inte som "på" när man kör**: klimatet räknas som förvärmning bara när bilen står hemma och
  inte är i körläge (`shift_state` om bilen har det).

## 1.2.7 (2026-11-05)
- **Inga bilnamn, rum eller personer från ett annat hus**: laddschemat och klimatschemat byggs av dina egna bilar
  (förut fasta "nissan"/"tesla" - andra bilars scheman kunde ignoreras), rummen är dina valda innegivare,
  hälsningen använder bara namn och fraser du själv lagt in, och "Visa som familj" i stället för ett namn.
- **Hushållsmaskiner** (t.ex. tvättmaskin) väljs i installationen (`appliances`), inget fast märke.
- Attributen i Home Assistant (elbil solel) heter efter dina bilar.

## 1.2.6 (2026-11-05)
- **Varning när husbatteriet inte gör som det blir tillsagt**: avviker batteriet från kommandot i mer än 5 minuter
  (t.ex. laddar fast det ska ladda ur) syns en röd ruta i appen och på webben, och en notis skickas.
- **Alla notiser går att stänga av** per kategori (elbil, batteri, sol, värmepump, spabad, elpris, effekt, lampor,
  system, övrigt) under Inställningar → Notiser, på webben och i appen.
- **Egen färg när batteriet laddar ur och säljer** till nätet, skilt från urladdning för eget bruk.
- Upptäckten föreslår inte batteri för en växelriktare som saknar batteri (0 % och 0 W).

## 1.2.5 (2026-11-05)
- **Inga främmande lampnotiser** (#134): appen bevakade och styrde lampor som inte hör till ditt hus. Nu bara lampor du
  själv valt; utan val syns inga lampknappar. "Exportgräns offline" larmar bara om växelriktaren går att begränsa.
- **Husets förbrukning** (#139): batteriets och elmätarens effekt räknas om från kW till W enligt sensorns enhet. Blir
  huset ändå kraftigt negativt visas 0 och loggen säger vilken givare som ser fel ut.
- **Tidslinjen visar bara dina bilar** (#136), med rätt namn, och Spabad/Värmepump bara om de finns.
- **Generisk laddbox (t.ex. Garo) ger laddeffekt** (#140): `power_kw` eller `power` används i översikt, tidslinje och
  basförbrukning.
- **NIBE lokalt REST i tillägget** (#138): användarnamn, lösenord och certifikat-pin går att fylla i under Konfiguration.
- **Spabad (Gecko), SolarEdge och väder** läses ur installationen - inga entitetsnamn från ett annat hus i koden.

## 1.2.4 (2026-11-05)
- **Tillägget hämtar alltid senaste koden**: förut kunde Home Assistant återanvända en gammal byggd kopia trots ny version
  (därför syntes vissa rättningar, t.ex. #125, inte förrän man byggde om själv).
- **Installationsguiden sparar även när en vald enhet saknar givare** (#127) - förut "'NoneType' object has no attribute 'get'".
- **Inne-/utetemperatur utan värmepump** (#128): de valda givarna används även när ingen värmepump styrs, utetemperaturen
  tas från den valda utegivaren om pumpen inte har någon, och Temperaturer-sidan visar dina valda rumsgivare.
- **Huvudsäkringen från installationen** (#129): `fuse.main_fuse_a` används i stället för standardvärdet 25 A.
- **Fasströmmar i ampere** (#130) på Elförbrukning, skalade mot huvudsäkringen - gul från 80 %, röd över säkringen.

## 1.2.3 (2026-11-04)
- **Utan spabad syns inget spabad** (#122, #123): ingen spa-bevakning, inga "spabad frånkopplat"-meddelanden och inga
  spabeslut när inget spa är valt. Översiktens bild visar bara installationens bilar och spa.
- **Välj vilken telefon som får aviseringarna** under Inställningar (#123) - förut den första telefonen i HA.
- **Husets förbrukning räknar med batteriet** (#125): sol + nät - batteri, i översikten och historiken.
- **System-fliken**: inget fel när Watchtower saknas (#121) - visar hur man uppdaterar i stället.
- Motorn: bilar och laddboxar läses helt ur installationen (inga inbyggda bilar kvar).

## 1.2.2 (2026-11-04)
- **NIBE S1155/S1255 via pumpens lokala REST-API** (tack lazgeo, #115): läser temperaturer och kompressorstatus,
  certifikatet kontrolleras innan lösenordet skickas. Styrning är avstängd tills man slår på den. Se docs/nibe-local-rest.md.
- En felaktig inställning för en enhet stoppar inte längre hela motorn: felet loggas och motorn kör vidare utan just den enheten.

## 1.2.1 (2026-11-04)
- **Nätet visades fel med Tibber Pulse när man säljer solel** (#114): pulsens fasström saknar tecken, så export syntes
  som köp. Har pulsen köp- och säljeffekt används de nu; installationen hittar dem själv.
- **Loggningen föll varje minut** med en generisk värmepump (`invalid input syntax for type smallint: "auto"`, #112).
- **Elbil-sidan visade Tesla och Nissan** för alla (#113): bilarna kommer nu från installationen, i webben och appen.
- Mobilappen startade inte efter 1.2.0 i vissa fall (pymodbus) - rättat. Lås/luckor i webben fungerar igen.

## 1.2.0 (2026-11-04)
- **Öppna webbgränssnittet fungerar inuti Home Assistant** (Ingress, issue #118): även via Nabu Casa, https och HA-appen,
  och HA:s inloggning gäller. EnergyWizard får en egen panel i sidomenyn.
- Nya installationer kraschade på loggningen varje minut (`temp_garage`) och skickade aviseringar till fel telefon - rättat.
- Givare inne/ute, bilar, laddboxar och telefoner väljs i installationen; inget är inbyggt för ett visst hus.
- Två växelriktare/batteribankar räknas som ett batteri; fritt val av elmätare.
- Tidstariff, Solax Gen2, HeishaMon-paus via kurvan, telemetri med fel som blir GitHub-ärenden.
- Robotgräsklipparen är borttagen.

## 1.1.0
- Startskriptet med samma mapplayout som bilden.
