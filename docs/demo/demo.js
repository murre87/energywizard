/* EnergyWizard demo (steg 5 av 6): kör produktionsplanerarens riktiga modul
   smartbox/battery_plan.py (ordagrant kopierad till planner/) i webbläsaren
   via Pyodide, på fejkdata. Inget hus, inget konto, inga hemligheter —
   allt räknas lokalt i fliken och ingenting skickas någonstans. */
"use strict";
const LANGS = ["sv","en","de","fr","it","pt","cs","ro","is","ar","he","id","vi","ja","zh"];
const T = {
sv:{badge:"DEMO · fejkdata · inget hus kopplat",title:"Prova planeraren – på riktigt, i din webbläsare",
lead:"Det här är EnergyWizards riktiga batteriplanerare (samma kod som styr verkliga hus) som körs här i fliken på ett påhittat hus: elpris, sol, last och elbil är fejk. Dra i reglagen så räknar planeraren om dygnet direkt.",
honest:"Ärligt om demon: priser och förbrukning är påhittade exempel, så kronorna nedan är ingen besparingsgaranti för ditt hus. I verkligheten planerar EnergyWizard hela huset (värme, varmvatten, elbil, spa, batteri) mot riktiga priser och din utrustning — och börjar alltid i skuggläge, alltså planering utan styrning, tills du själv slår på skarp styrning.",
loading:"Laddar planeraren (Python i webbläsaren)…",ready:"Planeraren körs lokalt i din flik. Ändra ett reglage så planeras dygnet om.",
fail:"Demon kunde inte laddas (Python-motorn från CDN nåddes inte). Inget är trasigt i EnergyWizard — prova igen med uppkoppling, eller läs om planeraren på sajten.",
battery:"Husbatteri",solar:"Solceller",spread:"Prisskillnad över dygnet",ev:"Elbil att ladda i natt",soc:"Batteri vid dygnets start",
spreadVals:["platt","liten","normal","stor"],controls:"Elbilen läggs på dygnets billigaste kvartar. Batteriet får aldrig tömmas i bilen och aldrig gå under reservnivån (20 %).",
costPlan:"Kostnad med plan (fejkdygn)",costBase:"Utan planering (batteriet står still)",saving:"Skillnad detta fejkdygn",
planTitle:"Planerarens dygn, block för block",thTime:"Tid",thAction:"Batteriet",thSoc:"Laddning efter blocket",
price:"Elpris (kr/kWh)",socLine:"Batteriets laddning",back:"Till startsidan",
explain:"Så läser du planen: batteriet laddar när priset är lågt eller solen ger överskott, håller igen när det snart blir dyrt och laddar ur på de dyra timmarna i stället för att köpa från nätet. Platt pris ger med flit nästan ingen cykling — förlusterna skulle äta vinsten.",
act:{charge:"Laddar",discharge:"Laddar ur",auto:"Självförbrukning",hold:"Håller (tar bara sol)",idle:"Vilar"}},
en:{badge:"DEMO · fake data · no house connected",title:"Try the planner – for real, in your browser",
lead:"This is EnergyWizard's real battery planner (the same code that steers real houses) running here in the tab on an invented house: price, solar, load and EV are fake. Drag the sliders and the planner re-plans the day instantly.",
honest:"Honest about the demo: prices and consumption are invented examples, so the amounts below are no savings promise for your house. In reality EnergyWizard plans the whole house (heat, hot water, EV, spa, battery) against real prices and your equipment — and always starts in shadow mode, planning without steering, until you switch on active steering yourself.",
loading:"Loading the planner (Python in the browser)…",ready:"The planner runs locally in your tab. Move a slider to re-plan the day.",
fail:"The demo could not load (the Python engine from the CDN was unreachable). Nothing is broken in EnergyWizard — retry with a connection, or read about the planner on the site.",
battery:"Home battery",solar:"Solar panels",spread:"Price spread over the day",ev:"EV to charge tonight",soc:"Battery at start of day",
spreadVals:["flat","small","normal","large"],controls:"The EV is placed on the day's cheapest quarters. The battery is never drained into the car and never goes below its reserve (20 %).",
costPlan:"Cost with plan (fake day)",costBase:"Without planning (battery idle)",saving:"Difference this fake day",
planTitle:"The planner's day, block by block",thTime:"Time",thAction:"Battery",thSoc:"Charge after block",
price:"Electricity price (SEK/kWh)",socLine:"Battery charge",back:"To the home page",
explain:"How to read the plan: the battery charges when the price is low or solar surplus exists, holds back before expensive hours and discharges during them instead of buying from the grid. A flat price deliberately gives almost no cycling — losses would eat the gain.",
act:{charge:"Charging",discharge:"Discharging",auto:"Self-consumption",hold:"Holding (solar only)",idle:"Idle"}},
de:{badge:"DEMO · Fake-Daten · kein Haus verbunden",title:"Planer ausprobieren – echt, in Ihrem Browser",
lead:"Das ist der echte Batterieplaner von EnergyWizard (derselbe Code, der echte Häuser steuert), hier im Tab auf einem erfundenen Haus: Preis, Solar, Last und E-Auto sind Fake. Schieben Sie die Regler, der Planer plant den Tag sofort neu.",
honest:"Ehrlich zur Demo: Preise und Verbrauch sind erfundene Beispiele, die Beträge unten sind kein Sparversprechen für Ihr Haus. In Wirklichkeit plant EnergyWizard das ganze Haus (Heizung, Warmwasser, E-Auto, Spa, Batterie) gegen echte Preise und Ihre Geräte — und startet immer im Schattenmodus, Planung ohne Steuerung, bis Sie selbst scharf schalten.",
loading:"Planer wird geladen (Python im Browser)…",ready:"Der Planer läuft lokal in Ihrem Tab. Regler bewegen, um den Tag neu zu planen.",
fail:"Die Demo konnte nicht laden (Python-Engine vom CDN nicht erreichbar). Bei EnergyWizard ist nichts kaputt — mit Verbindung erneut versuchen.",
battery:"Hausbatterie",solar:"Solaranlage",spread:"Preisspanne über den Tag",ev:"E-Auto heute Nacht laden",soc:"Batterie zu Tagesbeginn",
spreadVals:["flach","klein","normal","groß"],controls:"Das E-Auto liegt auf den billigsten Viertelstunden. Die Batterie wird nie ins Auto entleert und nie unter die Reserve (20 %).",
costPlan:"Kosten mit Plan (Fake-Tag)",costBase:"Ohne Planung (Batterie still)",saving:"Differenz an diesem Fake-Tag",
planTitle:"Der Tag des Planers, Block für Block",thTime:"Zeit",thAction:"Batterie",thSoc:"Ladung nach dem Block",
price:"Strompreis (SEK/kWh)",socLine:"Batterieladung",back:"Zur Startseite",
explain:"So lesen Sie den Plan: Die Batterie lädt bei niedrigem Preis oder Solarüberschuss, hält vor teuren Stunden zurück und entlädt dann statt Netzstrom zu kaufen. Flacher Preis ergibt absichtlich fast kein Zyklen — Verluste würden den Gewinn fressen.",
act:{charge:"Lädt",discharge:"Entlädt",auto:"Eigenverbrauch",hold:"Hält (nur Solar)",idle:"Ruht"}},
fr:{badge:"DÉMO · données fictives · aucune maison connectée",title:"Essayez le planificateur – pour de vrai, dans votre navigateur",
lead:"Ceci est le vrai planificateur de batterie d'EnergyWizard (le même code qui pilote de vraies maisons), exécuté ici sur une maison inventée : prix, solaire, charge et VE sont fictifs. Bougez les curseurs, le planificateur replanifie la journée aussitôt.",
honest:"Honnête sur la démo : prix et consommation sont des exemples inventés, les montants ci-dessous ne promettent aucune économie pour votre maison. En réalité, EnergyWizard planifie toute la maison (chauffage, eau chaude, VE, spa, batterie) avec les vrais prix et vos équipements — et démarre toujours en mode ombre, planification sans pilotage, jusqu'à ce que vous activiez vous-même le pilotage réel.",
loading:"Chargement du planificateur (Python dans le navigateur)…",ready:"Le planificateur tourne localement dans votre onglet. Bougez un curseur pour replanifier.",
fail:"La démo n'a pas pu se charger (moteur Python du CDN injoignable). Rien n'est cassé chez EnergyWizard — réessayez avec une connexion.",
battery:"Batterie domestique",solar:"Panneaux solaires",spread:"Écart de prix sur la journée",ev:"VE à charger cette nuit",soc:"Batterie en début de journée",
spreadVals:["plat","petit","normal","grand"],controls:"Le VE est placé sur les quarts d'heure les moins chers. La batterie n'est jamais vidée dans la voiture ni sous sa réserve (20 %).",
costPlan:"Coût avec plan (jour fictif)",costBase:"Sans planification (batterie immobile)",saving:"Différence ce jour fictif",
planTitle:"La journée du planificateur, bloc par bloc",thTime:"Heure",thAction:"Batterie",thSoc:"Charge après le bloc",
price:"Prix de l'électricité (SEK/kWh)",socLine:"Charge de la batterie",back:"Vers l'accueil",
explain:"Lire le plan : la batterie charge quand le prix est bas ou en surplus solaire, se retient avant les heures chères et décharge pendant celles-ci au lieu d'acheter au réseau. Un prix plat donne volontairement presque aucun cycle — les pertes mangeraient le gain.",
act:{charge:"Charge",discharge:"Décharge",auto:"Autoconsommation",hold:"Retient (solaire seul)",idle:"Repos"}},
it:{badge:"DEMO · dati finti · nessuna casa collegata",title:"Prova il pianificatore – davvero, nel tuo browser",
lead:"Questo è il vero pianificatore batteria di EnergyWizard (lo stesso codice che gestisce case vere), eseguito qui su una casa inventata: prezzo, solare, carico e auto elettrica sono finti. Muovi i cursori e il pianificatore ripianifica subito la giornata.",
honest:"Onesti sulla demo: prezzi e consumi sono esempi inventati, gli importi sotto non promettono risparmi per casa tua. Nella realtà EnergyWizard pianifica tutta la casa (riscaldamento, acqua calda, auto, spa, batteria) con prezzi veri e le tue apparecchiature — e parte sempre in modalità ombra, pianificazione senza controllo, finché non attivi tu il controllo reale.",
loading:"Caricamento del pianificatore (Python nel browser)…",ready:"Il pianificatore gira localmente nella tua scheda. Muovi un cursore per ripianificare.",
fail:"La demo non si è caricata (motore Python dal CDN irraggiungibile). Niente è rotto in EnergyWizard — riprova con connessione.",
battery:"Batteria domestica",solar:"Pannelli solari",spread:"Differenza di prezzo nella giornata",ev:"Auto da caricare stanotte",soc:"Batteria a inizio giornata",
spreadVals:["piatto","piccolo","normale","grande"],controls:"L'auto va sui quarti d'ora più economici. La batteria non si svuota mai nell'auto né sotto la riserva (20 %).",
costPlan:"Costo con piano (giorno finto)",costBase:"Senza pianificazione (batteria ferma)",saving:"Differenza in questo giorno finto",
planTitle:"La giornata del pianificatore, blocco per blocco",thTime:"Ora",thAction:"Batteria",thSoc:"Carica dopo il blocco",
price:"Prezzo elettricità (SEK/kWh)",socLine:"Carica batteria",back:"Alla home",
explain:"Come leggere il piano: la batteria carica a prezzo basso o con surplus solare, si trattiene prima delle ore care e scarica durante quelle invece di comprare dalla rete. Prezzo piatto = quasi nessun ciclo, di proposito: le perdite mangerebbero il guadagno.",
act:{charge:"Carica",discharge:"Scarica",auto:"Autoconsumo",hold:"Trattiene (solo solare)",idle:"Ferma"}},
pt:{badge:"DEMO · dados falsos · nenhuma casa ligada",title:"Experimente o planeador – a sério, no seu navegador",
lead:"Este é o verdadeiro planeador de bateria do EnergyWizard (o mesmo código que controla casas reais), a correr aqui numa casa inventada: preço, solar, carga e VE são falsos. Mexa nos controlos e o planeador replana o dia de imediato.",
honest:"Honestos sobre a demo: preços e consumo são exemplos inventados, os valores abaixo não prometem poupança para a sua casa. Na realidade o EnergyWizard planeia a casa toda (aquecimento, água quente, VE, spa, bateria) com preços reais e o seu equipamento — e começa sempre em modo sombra, planeamento sem controlo, até ativar o controlo real.",
loading:"A carregar o planeador (Python no navegador)…",ready:"O planeador corre localmente no seu separador. Mexa num controlo para replanear.",
fail:"A demo não carregou (motor Python do CDN inacessível). Nada está avariado no EnergyWizard — tente com ligação.",
battery:"Bateria doméstica",solar:"Painéis solares",spread:"Diferença de preço no dia",ev:"VE para carregar esta noite",soc:"Bateria no início do dia",
spreadVals:["plano","pequeno","normal","grande"],controls:"O VE fica nos quartos de hora mais baratos. A bateria nunca se esvazia para o carro nem abaixo da reserva (20 %).",
costPlan:"Custo com plano (dia falso)",costBase:"Sem planeamento (bateria parada)",saving:"Diferença neste dia falso",
planTitle:"O dia do planeador, bloco a bloco",thTime:"Hora",thAction:"Bateria",thSoc:"Carga após o bloco",
price:"Preço da eletricidade (SEK/kWh)",socLine:"Carga da bateria",back:"Para a página inicial",
explain:"Como ler o plano: a bateria carrega com preço baixo ou excedente solar, aguarda antes das horas caras e descarrega nelas em vez de comprar à rede. Preço plano dá quase nenhum ciclo, de propósito — as perdas comeriam o ganho.",
act:{charge:"A carregar",discharge:"A descarregar",auto:"Autoconsumo",hold:"A aguardar (só solar)",idle:"Parada"}},
cs:{badge:"DEMO · falešná data · žádný dům není připojen",title:"Vyzkoušejte plánovač – doopravdy, ve vašem prohlížeči",
lead:"Tohle je skutečný plánovač baterie EnergyWizard (stejný kód, který řídí skutečné domy), spuštěný zde na vymyšleném domě: cena, solár, zátěž i elektromobil jsou falešné. Pohybujte posuvníky a plánovač den okamžitě přeplánuje.",
honest:"Upřímně o demu: ceny a spotřeba jsou vymyšlené příklady, částky níže nejsou příslibem úspory pro váš dům. Ve skutečnosti EnergyWizard plánuje celý dům (topení, teplou vodu, elektromobil, vířivku, baterii) podle skutečných cen a vašeho vybavení — a vždy začíná v stínovém režimu, plánování bez řízení, dokud sami nezapnete ostré řízení.",
loading:"Načítám plánovač (Python v prohlížeči)…",ready:"Plánovač běží lokálně ve vaší záložce. Pohybujte posuvníkem pro přeplánování.",
fail:"Demo se nenačetlo (Python engine z CDN nedostupný). V EnergyWizard není nic rozbité — zkuste to s připojením.",
battery:"Domácí baterie",solar:"Solární panely",spread:"Rozdíl cen během dne",ev:"Elektromobil na dnešní noc",soc:"Baterie na začátku dne",
spreadVals:["plochý","malý","normální","velký"],controls:"Elektromobil je na nejlevnějších čtvrtodinách. Baterie se nikdy nevybíjí do auta ani pod rezervu (20 %).",
costPlan:"Náklad s plánem (falešný den)",costBase:"Bez plánování (baterie stojí)",saving:"Rozdíl tento falešný den",
planTitle:"Den plánovače, blok po bloku",thTime:"Čas",thAction:"Baterie",thSoc:"Nabití po bloku",
price:"Cena elektřiny (SEK/kWh)",socLine:"Nabití baterie",back:"Na úvodní stránku",
explain:"Jak číst plán: baterie nabíjí při nízké ceně nebo přebytku soláru, před drahými hodinami se drží zpět a v nich vybíjí místo nákupu ze sítě. Plochá cena záměrně dává skoro žádné cykly — ztráty by snědly zisk.",
act:{charge:"Nabíjí",discharge:"Vybíjí",auto:"Vlastní spotřeba",hold:"Drží (jen solár)",idle:"Odpočívá"}},
ro:{badge:"DEMO · date false · nicio casă conectată",title:"Încercați planificatorul – pe bune, în browser",
lead:"Acesta este planificatorul real de baterie EnergyWizard (același cod care controlează case reale), rulat aici pe o casă inventată: prețul, solarul, consumul și EV-ul sunt false. Mișcați glisoarele și planificatorul replanifică ziua imediat.",
honest:"Sincer despre demo: prețurile și consumul sunt exemple inventate, sumele de mai jos nu promit economii pentru casa dvs. În realitate EnergyWizard planifică toată casa (încălzire, apă caldă, EV, spa, baterie) cu prețuri reale și echipamentele dvs. — și pornește mereu în mod umbră, planificare fără control, până activați dvs. controlul real.",
loading:"Se încarcă planificatorul (Python în browser)…",ready:"Planificatorul rulează local în fila dvs. Mișcați un glisor pentru replanificare.",
fail:"Demo-ul nu s-a încărcat (motorul Python din CDN inaccesibil). Nimic nu e stricat în EnergyWizard — reîncercați cu conexiune.",
battery:"Baterie de casă",solar:"Panouri solare",spread:"Diferența de preț în zi",ev:"EV de încărcat la noapte",soc:"Baterie la început de zi",
spreadVals:["plat","mic","normal","mare"],controls:"EV-ul stă pe cele mai ieftine sferturi de oră. Bateria nu se golește niciodată în mașină și nici sub rezervă (20 %).",
costPlan:"Cost cu plan (zi falsă)",costBase:"Fără planificare (baterie oprită)",saving:"Diferența în această zi falsă",
planTitle:"Ziua planificatorului, bloc cu bloc",thTime:"Ora",thAction:"Baterie",thSoc:"Încărcare după bloc",
price:"Prețul electricității (SEK/kWh)",socLine:"Încărcarea bateriei",back:"La pagina principală",
explain:"Cum citiți planul: bateria încarcă la preț mic sau surplus solar, se abține înainte de orele scumpe și descarcă în ele în loc să cumpere din rețea. Preț plat = aproape niciun ciclu, intenționat — pierderile ar mânca câștigul.",
act:{charge:"Încarcă",discharge:"Descarcă",auto:"Autoconsum",hold:"Așteaptă (doar solar)",idle:"Repaus"}},
is:{badge:"DEMO · gervigögn · ekkert hús tengt",title:"Prófaðu skipuleggjandann – í alvöru, í vafranum þínum",
lead:"Þetta er alvöru rafhlöðuskipuleggjandi EnergyWizard (sami kóði og stýrir alvöru húsum), keyrður hér á uppflognu húsi: verð, sól, álag og rafbíll eru gervi. Dragðu sleðana og skipuleggjandinn endurskipuleggur daginn strax.",
honest:"Heiðarleiki um demóið: verð og notkun eru uppflogin dæmi, upphæðirnar hér að neðan eru engin sparnaðarloforð fyrir húsið þitt. Í raun skipuleggur EnergyWizard allt húsið (hita, heitt vatn, rafbíl, spa, rafhlöðu) gegn alvöru verðum og búnaðinum þínum — og byrjar alltaf í skuggaham, skipulag án stýringar, þar til þú kveikir sjálf/ur á skarprakstýringu.",
loading:"Hleð skipuleggjandanum (Python í vafranum)…",ready:"Skipuleggjandinn keyrir staðbundið í flipanum þínum. Færðu sleða til að endurskipuleggja.",
fail:"Demóið hlaðst ekki (Python-vélin frá CDN náðist ekki). Ekkert er bilað í EnergyWizard — reyndu aftur með tengingu.",
battery:"Húsrafhlaða",solar:"Sólarrafhlöður",spread:"Verðmunur yfir daginn",ev:"Rafbíll að hlaða í nótt",soc:"Rafhlaða í upphafi dags",
spreadVals:["flatt","lítið","venjulegt","stórt"],controls:"Rafbíllinn er á ódýrustu stundarfjórðungunum. Rafhlaðan tæmist aldrei í bílinn né undir varann (20 %).",
costPlan:"Kostnaður með áætlun (gervidagur)",costBase:"Án skipulags (rafhlaða kyrr)",saving:"Mismunur þennan gervidag",
planTitle:"Dagur skipuleggjandans, blokk fyrir blokk",thTime:"Tími",thAction:"Rafhlaða",thSoc:"Hleðsla eftir blokk",
price:"Raforkuverð (SEK/kWh)",socLine:"Hleðsla rafhlöðu",back:"Á forsíðu",
explain:"Svona lestu áætlunina: rafhlaðan hleður á lágu verði eða sólarafgangi, heldur aftur fyrir dýru tímana og afhleður í þeim í stað þess að kaupa frá netinu. Flatt verð gefur viljandi næstum engar lotur — töpin myndu éta ávinninginn.",
act:{charge:"Hleður",discharge:"Afhleður",auto:"Sjálfsnotkun",hold:"Heldur (aðeins sól)",idle:"Hvílir"}},
ar:{badge:"عرض تجريبي · بيانات وهمية · لا منزل متصل",title:"جرّب المخطّط – فعليًا، في متصفحك",
lead:"هذا هو مخطّط البطارية الحقيقي في EnergyWizard (نفس الكود الذي يتحكم بمنازل حقيقية) يعمل هنا على منزل مخترع: السعر والشمس والحمل والسيارة الكهربائية كلها وهمية. حرّك المنزلقات فيعيد المخطّط تخطيط اليوم فورًا.",
honest:"بصراحة عن العرض: الأسعار والاستهلاك أمثلة مخترعة، والمبالغ أدناه ليست وعدًا بالتوفير لمنزلك. في الواقع يخطط EnergyWizard للمنزل كله (التدفئة والماء الساخن والسيارة والسبا والبطارية) بأسعار حقيقية ومعداتك — ويبدأ دائمًا في وضع الظل، تخطيط دون تحكم، حتى تفعّل التحكم الفعلي بنفسك.",
loading:"جارٍ تحميل المخطّط (Python في المتصفح)…",ready:"المخطّط يعمل محليًا في علامة تبويبك. حرّك منزلقًا لإعادة التخطيط.",
fail:"تعذّر تحميل العرض (محرك Python من CDN غير متاح). لا شيء معطّل في EnergyWizard — حاول مجددًا مع اتصال.",
battery:"بطارية المنزل",solar:"الألواح الشمسية",spread:"فرق السعر خلال اليوم",ev:"سيارة كهربائية لشحنها الليلة",soc:"البطارية في بداية اليوم",
spreadVals:["مسطّح","صغير","عادي","كبير"],controls:"السيارة على أرخص أرباع الساعة. البطارية لا تُفرغ أبدًا في السيارة ولا تحت الاحتياطي (20٪).",
costPlan:"التكلفة مع الخطة (يوم وهمي)",costBase:"دون تخطيط (البطارية ساكنة)",saving:"الفرق في هذا اليوم الوهمي",
planTitle:"يوم المخطّط، كتلة كتلة",thTime:"الوقت",thAction:"البطارية",thSoc:"الشحن بعد الكتلة",
price:"سعر الكهرباء (SEK/kWh)",socLine:"شحن البطارية",back:"إلى الصفحة الرئيسية",
explain:"كيف تقرأ الخطة: البطارية تشحن عند انخفاض السعر أو فائض الشمس، وتمتنع قبل الساعات الغالية وتفرّغ خلالها بدل الشراء من الشبكة. السعر المسطّح يعطي عمدًا دورات شبه معدومة — الخسائر ستلتهم المكسب.",
act:{charge:"تشحن",discharge:"تفرّغ",auto:"استهلاك ذاتي",hold:"تنتظر (شمس فقط)",idle:"ساكنة"}},
he:{badge:"הדגמה · נתונים מזויפים · אין בית מחובר",title:"נסו את המתכנן – באמת, בדפדפן שלכם",
lead:"זה מתכנן הסוללה האמיתי של EnergyWizard (אותו קוד ששולט בבתים אמיתיים) רץ כאן על בית מומצא: המחיר, השמש, העומס והרכב החשמלי מזויפים. הזיזו את המחוונים והמתכנן מתכנן את היום מחדש מיד.",
honest:"בכנות על ההדגמה: המחירים והצריכה דוגמאות מומצאות, הסכומים למטה אינם הבטחת חיסכון לבית שלכם. במציאות EnergyWizard מתכנן את כל הבית (חימום, מים חמים, רכב, ספא, סוללה) מול מחירים אמיתיים והציוד שלכם — ומתחיל תמיד במצב צל, תכנון בלי שליטה, עד שאתם מפעילים שליטה אמיתית בעצמכם.",
loading:"טוען את המתכנן (Python בדפדפן)…",ready:"המתכנן רץ מקומית בלשונית שלכם. הזיזו מחוון לתכנון מחדש.",
fail:"ההדגמה לא נטענה (מנוע Python מה-CDN לא נגיש). שום דבר לא שבור ב-EnergyWizard — נסו שוב עם חיבור.",
battery:"סוללת בית",solar:"פאנלים סולאריים",spread:"פער מחירים במהלך היום",ev:"רכב חשמלי לטעינה הלילה",soc:"סוללה בתחילת היום",
spreadVals:["שטוח","קטן","רגיל","גדול"],controls:"הרכב על רבעי השעה הזולים ביותר. הסוללה אף פעם לא מתרוקנת לרכב ולא מתחת לרזרבה (20%).",
costPlan:"עלות עם תוכנית (יום מזויף)",costBase:"בלי תכנון (סוללה עומדת)",saving:"ההפרש ביום המזויף הזה",
planTitle:"היום של המתכנן, בלוק אחר בלוק",thTime:"שעה",thAction:"סוללה",thSoc:"טעינה אחרי הבלוק",
price:"מחיר חשמל (SEK/kWh)",socLine:"טעינת סוללה",back:"לדף הבית",
explain:"כך קוראים את התוכנית: הסוללה נטענת במחיר נמוך או בעודף שמש, עוצרת לפני השעות היקרות ופורקת בהן במקום לקנות מהרשת. מחיר שטוח נותן בכוונה כמעט אפס מחזורים — ההפסדים יאכלו את הרווח.",
act:{charge:"נטענת",discharge:"פורקת",auto:"צריכה עצמית",hold:"מחכה (שמש בלבד)",idle:"נחה"}},
id:{badge:"DEMO · data palsu · tidak ada rumah terhubung",title:"Coba perencananya – sungguhan, di browser Anda",
lead:"Ini perencana baterai asli EnergyWizard (kode yang sama yang mengendalikan rumah sungguhan) berjalan di sini pada rumah rekaan: harga, surya, beban, dan mobil listrik semuanya palsu. Geser penggeser dan perencana merencanakan ulang hari itu seketika.",
honest:"Jujur soal demo: harga dan konsumsi adalah contoh rekaan, jumlah di bawah bukan janji hemat untuk rumah Anda. Sebenarnya EnergyWizard merencanakan seluruh rumah (pemanasan, air panas, mobil listrik, spa, baterai) terhadap harga asli dan peralatan Anda — dan selalu mulai dalam mode bayangan, perencanaan tanpa kendali, sampai Anda menyalakan kendali aktif sendiri.",
loading:"Memuat perencana (Python di browser)…",ready:"Perencana berjalan lokal di tab Anda. Geser penggeser untuk merencanakan ulang.",
fail:"Demo tidak bisa dimuat (mesin Python dari CDN tidak terjangkau). Tidak ada yang rusak di EnergyWizard — coba lagi dengan koneksi.",
battery:"Baterai rumah",solar:"Panel surya",spread:"Selisih harga sepanjang hari",ev:"Mobil listrik untuk diisi malam ini",soc:"Baterai di awal hari",
spreadVals:["datar","kecil","normal","besar"],controls:"Mobil listrik di perempat jam termurah. Baterai tidak pernah dikuras ke mobil dan tidak di bawah cadangan (20%).",
costPlan:"Biaya dengan rencana (hari palsu)",costBase:"Tanpa perencanaan (baterai diam)",saving:"Selisih hari palsu ini",
planTitle:"Hari perencana, blok demi blok",thTime:"Waktu",thAction:"Baterai",thSoc:"Isi setelah blok",
price:"Harga listrik (SEK/kWh)",socLine:"Isi baterai",back:"Ke halaman utama",
explain:"Cara membaca rencana: baterai mengisi saat harga rendah atau surplus surya, menahan sebelum jam mahal, dan mengosongkan pada jam itu alih-alih membeli dari jaringan. Harga datar sengaja hampir tanpa siklus — kerugian akan memakan keuntungan.",
act:{charge:"Mengisi",discharge:"Mengosongkan",auto:"Konsumsi sendiri",hold:"Menahan (surya saja)",idle:"Diam"}},
vi:{badge:"DEMO · dữ liệu giả · không nhà nào được kết nối",title:"Thử bộ lập kế hoạch – thật, trong trình duyệt của bạn",
lead:"Đây là bộ lập kế hoạch pin thật của EnergyWizard (cùng mã điều khiển nhà thật) chạy tại đây trên một ngôi nhà bịa: giá, mặt trời, tải và xe điện đều giả. Kéo thanh trượt và bộ lập kế hoạch lập lại ngày ngay lập tức.",
honest:"Thẳng thắn về demo: giá và mức tiêu thụ là ví dụ bịa, số tiền dưới đây không hứa tiết kiệm cho nhà bạn. Thực tế EnergyWizard lập kế hoạch cho cả nhà (sưởi, nước nóng, xe điện, spa, pin) theo giá thật và thiết bị của bạn — và luôn bắt đầu ở chế độ bóng, lập kế hoạch không điều khiển, đến khi bạn tự bật điều khiển thật.",
loading:"Đang tải bộ lập kế hoạch (Python trong trình duyệt)…",ready:"Bộ lập kế hoạch chạy cục bộ trong tab của bạn. Kéo thanh trượt để lập lại.",
fail:"Demo không tải được (máy Python từ CDN không tới được). Không có gì hỏng ở EnergyWizard — thử lại khi có kết nối.",
battery:"Pin nhà",solar:"Tấm pin mặt trời",spread:"Chênh lệch giá trong ngày",ev:"Xe điện sạc đêm nay",soc:"Pin đầu ngày",
spreadVals:["phẳng","nhỏ","thường","lớn"],controls:"Xe điện ở các khắc rẻ nhất. Pin không bao giờ xả vào xe và không dưới mức dự trữ (20%).",
costPlan:"Chi phí có kế hoạch (ngày giả)",costBase:"Không lập kế hoạch (pin đứng yên)",saving:"Chênh lệch ngày giả này",
planTitle:"Ngày của bộ lập kế hoạch, từng khối",thTime:"Giờ",thAction:"Pin",thSoc:"Mức pin sau khối",
price:"Giá điện (SEK/kWh)",socLine:"Mức pin",back:"Về trang chủ",
explain:"Cách đọc kế hoạch: pin sạc khi giá thấp hoặc thừa điện mặt trời, giữ lại trước giờ đắt và xả trong giờ đó thay vì mua từ lưới. Giá phẳng cố ý gần như không có chu kỳ — tổn thất sẽ ăn hết lợi ích.",
act:{charge:"Đang sạc",discharge:"Đang xả",auto:"Tự tiêu thụ",hold:"Giữ (chỉ mặt trời)",idle:"Nghỉ"}},
ja:{badge:"デモ · 偽データ · 家は接続されていません",title:"プランナーを試す – 本物を、ブラウザで",
lead:"これは EnergyWizard の本物のバッテリープランナー（実際の家を制御するのと同じコード）が、架空の家でここで動いています。価格・太陽光・負荷・EV はすべて偽です。スライダーを動かすと、その日の計画を即座に立て直します。",
honest:"デモについて正直に：価格と消費は作り物の例で、下の金額はあなたの家の節約の約束ではありません。実際には EnergyWizard は家全体（暖房・給湯・EV・スパ・バッテリー）を実際の価格とあなたの設備で計画し、常にシャドーモード（制御なしの計画）で始まり、あなた自身が実制御を入れるまでそのままです。",
loading:"プランナーを読み込み中（ブラウザ内 Python）…",ready:"プランナーはあなたのタブ内でローカルに動いています。スライダーを動かして再計画してください。",
fail:"デモを読み込めませんでした（CDN の Python エンジンに届きません）。EnergyWizard が壊れているわけではありません — 接続して再試行してください。",
battery:"家庭用バッテリー",solar:"ソーラーパネル",spread:"1日の価格差",ev:"今夜充電するEV",soc:"1日の開始時のバッテリー",
spreadVals:["平坦","小さい","通常","大きい"],controls:"EV は最安の15分枠に置かれます。バッテリーが車に空にされることはなく、予備（20%）を下回ることもありません。",
costPlan:"計画ありの費用（偽の日）",costBase:"計画なし（バッテリー停止）",saving:"この偽の日の差",
planTitle:"プランナーの1日、ブロックごと",thTime:"時刻",thAction:"バッテリー",thSoc:"ブロック後の充電",
price:"電気価格 (SEK/kWh)",socLine:"バッテリー充電",back:"ホームへ",
explain:"計画の読み方：バッテリーは価格が安いときや太陽光の余剰で充電し、高い時間の前に控え、その時間に放電して系統から買わずに済ませます。平坦な価格では意図的にほぼサイクルしません — 損失が利益を食うからです。",
act:{charge:"充電中",discharge:"放電中",auto:"自家消費",hold:"保持（太陽光のみ）",idle:"休止"}},
zh:{badge:"演示 · 假数据 · 未连接任何房屋",title:"试用规划器 – 真的，就在你的浏览器里",
lead:"这是 EnergyWizard 真正的电池规划器（与控制真实房屋相同的代码），在此运行于一栋虚构的房子：电价、太阳能、负荷和电动车都是假的。拖动滑块，规划器会立即重新规划这一天。",
honest:"坦白说演示：电价和用电都是虚构示例，下面的金额不是对你家省钱的承诺。实际上 EnergyWizard 会按真实电价和你的设备规划整栋房子（供暖、热水、电动车、水疗、电池）——并且总是从影子模式开始，只规划不控制，直到你自己开启真实控制。",
loading:"正在加载规划器（浏览器内 Python）…",ready:"规划器在你的标签页本地运行。移动滑块重新规划。",
fail:"演示无法加载（CDN 上的 Python 引擎不可达）。EnergyWizard 本身没有故障 — 请在有连接时重试。",
battery:"家用电池",solar:"太阳能板",spread:"全天电价差",ev:"今晚要充的电动车",soc:"一天开始时的电池",
spreadVals:["平坦","小","正常","大"],controls:"电动车放在最便宜的刻钟。电池从不倒给汽车，也从不低于储备（20%）。",
costPlan:"有计划的费用（假的一天）",costBase:"无规划（电池静止）",saving:"这假的一天的差额",
planTitle:"规划器的一天，逐块",thTime:"时间",thAction:"电池",thSoc:"块后电量",
price:"电价 (SEK/kWh)",socLine:"电池电量",back:"回首页",
explain:"如何读计划：电池在电价低或太阳能有余时充电，在贵时段前忍住，并在贵时段放电而不是从电网买电。电价平坦时故意几乎不循环 — 损耗会吃掉收益。",
act:{charge:"充电",discharge:"放电",auto:"自发自用",hold:"保持（仅太阳能）",idle:"静止"}}
};
const ACT_COLOR = {charge:"#2e9e6b",discharge:"#e07b2a",auto:"#1d6fb8",hold:"#7fc4f0",idle:"#c9d6e2"};
let lang = new URLSearchParams(location.search).get("lang");
if (!LANGS.includes(lang)) lang = (navigator.language || "en").slice(0,2);
if (!LANGS.includes(lang)) lang = "en";
let pyodide = null, timer = null;
const $ = id => document.getElementById(id);
function t(){ return T[lang]; }
function applyTexts(){
  document.documentElement.lang = lang;
  document.documentElement.dir = (lang === "ar" || lang === "he") ? "rtl" : "ltr";
  const x = t();
  $("t-badge").textContent = x.badge; $("t-title").textContent = x.title;
  $("t-lead").textContent = x.lead; $("t-honest").textContent = x.honest;
  $("t-battery").textContent = x.battery; $("t-solar").textContent = x.solar;
  $("t-spread").textContent = x.spread; $("t-ev").textContent = x.ev; $("t-soc").textContent = x.soc;
  $("t-controls-note").textContent = x.controls;
  $("t-cost-plan").textContent = x.costPlan; $("t-cost-base").textContent = x.costBase;
  $("t-saving").textContent = x.saving; $("t-plan-title").textContent = x.planTitle;
  $("t-th-time").textContent = x.thTime; $("t-th-action").textContent = x.thAction;
  $("t-th-soc").textContent = x.thSoc; $("t-explain").textContent = x.explain;
  $("t-back").textContent = x.back;
  $("legend").innerHTML =
    `<span><i style="background:#0b2239"></i>${x.price}</span>` +
    `<span><i style="background:#1d6fb8"></i>${x.socLine}</span>` +
    Object.keys(ACT_COLOR).map(a => `<span><i style="background:${ACT_COLOR[a]}"></i>${x.act[a]}</span>`).join("");
  const bar = $("langbar"); bar.innerHTML = "";
  for (const l of LANGS){
    const b = document.createElement("button");
    b.textContent = l.toUpperCase(); b.setAttribute("aria-pressed", l === lang);
    b.onclick = () => { lang = l; applyTexts(); schedule(); };
    bar.appendChild(b);
  }
  updateVals();
}
function vals(){
  return {battery:+$("battery").value, solar:+$("solar").value,
          spread:+$("spread").value, ev:+$("ev").value, soc:+$("soc").value};
}
function updateVals(){
  const v = vals();
  $("v-battery").textContent = v.battery + " kWh";
  $("v-solar").textContent = v.solar + " kWp";
  $("v-spread").textContent = t().spreadVals[v.spread];
  $("v-ev").textContent = v.ev + " kWh";
  $("v-soc").textContent = v.soc + " %";
}
/* Fejkdygn: 96 kvartar. Pris = bas + morgon/kvällstoppar × spridning,
   sol = klockkurva, last = bas + morgon/kväll. Elbilen på billigaste
   kvartarna (enkel rangordning i demon; batteriplaneringen är den riktiga). */
function fakeSlots(v){
  const amp = [0, .35, .8, 1.5][v.spread], slots = [];
  for (let q = 0; q < 96; q++){
    const h = q / 4;
    const peak = Math.exp(-((h-8)**2)/4) + 1.25*Math.exp(-((h-18.5)**2)/5);
    const spot = Math.max(.02, .45 + amp*peak - .18*Math.exp(-((h-3)**2)/6));
    const solar = v.solar * .82 * Math.max(0, Math.sin(Math.PI*(h-6)/13))**1.6 * (h>6 && h<19 ? 1 : 0);
    const load = .55 + .7*Math.exp(-((h-7.5)**2)/3) + 1.15*Math.exp(-((h-19)**2)/6);
    slots.push({t:String(Math.floor(h)).padStart(2,"0")+":"+String((q%4)*15).padStart(2,"0"),
      buy:+(spot*1.25+.62).toFixed(4), sell:+spot.toFixed(4),
      load_kw:+load.toFixed(3), solar_kw:+solar.toFixed(3), ev_kw:0});
  }
  let need = v.ev;
  const order = slots.map((s,i)=>i).sort((a,b)=>slots[a].buy-slots[b].buy);
  for (const i of order){
    if (need <= 0) break;
    const kw = Math.min(11, need*4); slots[i].ev_kw = kw; need -= kw/4;
  }
  return slots;
}
async function boot(){
  applyTexts();
  $("status").textContent = t().loading;
  try {
    pyodide = await loadPyodide({indexURL:"https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"});
    for (const f of ["battery_plan.py","battery_efficiency.py","battery_learning.py","local_sql.py"]){
      const r = await fetch("planner/" + f);
      if (!r.ok) throw new Error(f);
      pyodide.FS.writeFile(f, await r.text());
    }
    pyodide.runPython("import sys; sys.path.insert(0, '.'); import battery_plan");
    $("status").textContent = t().ready;
    run();
  } catch (e) {
    $("status").textContent = t().fail;
  }
}
function schedule(){ updateVals(); clearTimeout(timer); timer = setTimeout(run, 180); }
function run(){
  if (!pyodide) return;
  const v = vals(), slots = fakeSlots(v);
  pyodide.globals.set("slots_json", JSON.stringify(slots));
  pyodide.globals.set("cap", v.battery);
  pyodide.globals.set("soc0", v.battery * v.soc / 100);
  const out = pyodide.runPython(`
import json, battery_plan
slots = json.loads(slots_json)
r = battery_plan.optimize(slots, soc0_kwh=soc0, capacity_kwh=cap,
    reserve_kwh=cap*0.2, max_kwh=cap, charge_kw=min(10.0, cap*0.5),
    discharge_kw=min(10.0, cap*0.5), eff=0.9)
json.dumps({"cost": r["cost"], "baseline": r["baseline_cost"],
            "saving": r["saving_kr"], "rows": r["rows"],
            "blocks": battery_plan.blocks(r["rows"])})`);
  render(JSON.parse(out), slots, v);
}
function fmt(n){ return n.toLocaleString(lang === "sv" ? "sv-SE" : lang,
  {minimumFractionDigits:2, maximumFractionDigits:2}) + " kr"; }
function render(r, slots, v){
  $("s-plan").textContent = fmt(r.cost);
  $("s-base").textContent = fmt(r.baseline);
  $("s-save").textContent = fmt(r.saving);
  const W = 720, H = 260, P = 34, maxP = Math.max(...slots.map(s=>s.buy)) * 1.1;
  const X = i => P + i*(W-2*P)/95, Yp = p => H-28-(p/maxP)*(H-56),
        Ys = s => H-28-(s/v.battery)*(H-56);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  for (let h = 0; h <= 24; h += 4)
    svg += `<text x="${X(h*4)}" y="${H-8}" font-size="11" text-anchor="middle" fill="currentColor">${String(h).padStart(2,"0")}</text>`;
  r.rows.forEach((row,i)=>{
    svg += `<rect x="${X(i)}" y="${H-24}" width="${(W-2*P)/96}" height="8" fill="${ACT_COLOR[row.action]||"#ccc"}"/>`;
  });
  svg += `<polyline fill="none" stroke="#0b2239" stroke-width="2" points="` +
    slots.map((s,i)=>`${X(i)},${Yp(s.buy)}`).join(" ") + `"/>`;
  svg += `<polyline fill="none" stroke="#1d6fb8" stroke-width="2.5" points="` +
    r.rows.map((row,i)=>`${X(i)},${Ys(row.soc_kwh)}`).join(" ") + `"/>`;
  svg += "</svg>";
  $("chart").innerHTML = svg;
  $("blocks").innerHTML = r.blocks.map(b =>
    `<tr><td>${b.start}–${b.end}</td><td><i style="display:inline-block;width:11px;height:11px;border-radius:3px;background:${ACT_COLOR[b.action]}"></i> ${t().act[b.action]||b.action}</td><td>${(100*(b.soc_end ?? 0)/v.battery).toFixed(0)} %</td></tr>`).join("");
}
for (const id of ["battery","solar","spread","ev","soc"])
  $(id).addEventListener("input", schedule);
boot();
