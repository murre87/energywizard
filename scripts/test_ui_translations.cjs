const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

async function runtime(lang) {
  const dict = lang === 'sv' ? {} : JSON.parse(fs.readFileSync(`smartbox/i18n/${lang}.json`, 'utf8'));
  const ctx = { window: {}, document: { readyState: 'loading', addEventListener() {} },
    localStorage: { getItem: () => lang },
    fetch: async url => ({ ok: true, json: async () => url.endsWith('config')
      ? { languages: { sv: 'Svenska', en: 'English', cs: 'Čeština' } } : dict }) };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('smartbox/i18n/i18n.js', 'utf8'), ctx);
  await ctx.window.I18N.ready;
  return ctx.window.I18N;
}

// Rendered strings from dashboard, mobile and journal, including dynamic values.
const cases = [
  ['🟢 Låglast', '🟢 Low load', '🟢 Nízké zatížení'],
  ['⚡ Tidstariff just nu: 🟢 Låglast', '⚡ Current time-of-use tariff: 🟢 Low load', '⚡ Aktuální časový tarif: 🟢 Nízké zatížení'],
  ['Ändra', 'Change', 'Změnit'],
  ['Bilar i house_config.yaml', 'Cars in house_config.yaml', 'Auta v souboru house_config.yaml'],
  ['Bilar hittade i Home Assistant', 'Cars found in Home Assistant', 'Auta nalezená v Home Assistantu'],
  ['Sparat skanningsresultat', 'Saved scan results', 'Uložené výsledky vyhledávání'],
  ['Ny skanning', 'Fresh scan', 'Nové vyhledávání'],
  ['EnergyWizard använder bilarnas givare från house_config.yaml.', 'EnergyWizard uses the car sensors configured in house_config.yaml.', 'EnergyWizard používá senzory aut nastavené v souboru house_config.yaml.'],
  ['Uppskattat elstöd denna månad', 'Estimated electricity support this month', 'Odhad podpory na elektřinu v tomto měsíci'],
  ['solvärme', 'solar heating', 'solární ohřev'],
  ['pumpen går', 'pump running', 'čerpadlo běží'],
  ['Ladda en bil som inte är din på den här laddboxen', 'Charge someone else’s car on this charger', 'Nabíjet na této nabíječce cizí auto'],
  ['🔥 Värmen är på · 21 °', '🔥 Heating is on · 21 °', '🔥 Topení je zapnuté · 21 °'],
  ['förinställning my_preset_1', 'preset my_preset_1', 'předvolba my_preset_1'],
  ['(inlärt av laddningarna)', '(learned from charging sessions)', '(naučeno z nabíjení)'],
  ['(huvudsäkring 25 A, full stapel = 150 %)', '(main fuse 25 A, full bar = 150 %)', '(hlavní jistič 25 A, plný sloupec = 150 %)'],
  ['Senast mätt: 2026-11-11 12:30', 'Last measured: 2026-11-11 12:30', 'Poslední měření: 2026-11-11 12:30'],
  ['Köpt 12.50 Kč (5.0 kWh)', 'Bought 12.50 Kč (5.0 kWh)', 'Nákup 12.50 Kč (5.0 kWh)'],
  ['Sålt 4.20 A$', 'Sold 4.20 A$', 'Prodej 4.20 A$'],
  ['Mål 21° · ute –° · pump 500 W', 'Target 21° · outside –° · pump 500 W', 'Cíl 21° · venku –° · čerpadlo 500 W'],
  ['Sparat idag 12.5 Kč · förbrukat 3 kWh', 'Saved today 12.5 Kč · consumed 3 kWh', 'Dnes ušetřeno 12.5 Kč · spotřeba 3 kWh'],
  ['Ute – · Inne 21°C (mål 22°C)', 'Outside – · Inside 21°C (target 22°C)', 'Venku – · Uvnitř 21°C (cíl 22°C)'],
  ['Auto 1 laddar på 1-fas.', 'Auto 1 charges on one phase.', 'Auto 1 se nabíjí na jedné fázi.'],
  ['SolarEdge begränsad till 50 % (minuspris)', 'SolarEdge limited to 50 % (negative price)', 'SolarEdge omezen na 50 % (záporná cena)'],
  ['Laddström: 6 A · Dynamisk gräns: 16 A · Målgräns just nu: –', 'Charging current: 6 A · Dynamic limit: 16 A · Current target limit: –', 'Nabíjecí proud: 6 A · Dynamický limit: 16 A · Aktuální cílový limit: –'],
  ['Inget att visa än idag. Journalen fylls varje minut när EnergyWizard styr (inte i skuggläge).', 'Nothing to show yet today. The journal fills every minute while EnergyWizard controls (not in shadow mode).', 'Za dnešek zatím není co zobrazit. Deník se plní každou minutu, když EnergyWizard řídí zařízení (nikoli ve stínovém režimu).'],
  ['EnergyWizard visar vad den hade gjort men styr ingenting.', 'EnergyWizard shows what it would have done but controls nothing.', 'EnergyWizard ukazuje, co by udělal, ale nic neovládá.'],
  ['🌳 Ute 8.7°C', '🌳 Outside 8.7°C', '🌳 Venku 8.7°C'],
  ["Batteriet är på reservnivån (7 % ≤ 12 %) - sparas till strömavbrott. (batteriet saknar läget 'hold' - kör 'auto')",
    "The battery is at its reserve level (7% ≤ 12%). Energy is reserved for outages. (The battery does not support 'hold' mode, so it uses 'auto'.)",
    "Baterie je na úrovni rezervy (7 % ≤ 12 %). Energie se uchovává pro výpadek sítě. (Baterie nepodporuje režim 'hold', proto používá 'auto'.)"],
  ['🌡️ Inne 20.4°C (mål 20) · 🌳 Ute 3.7°C', '🌡️ Inside 20.4°C (target 20) · 🌳 Outside 3.7°C', '🌡️ Uvnitř 20.4°C (cíl 20) · 🌳 Venku 3.7°C'],
  ['🩺 Felsökningsutdrag vid fel', '🩺 Diagnostic excerpts on errors', '🩺 Diagnostické výpisy při chybách'],
  ['Felsökningsutdrag är på', 'Diagnostic excerpts are on', 'Diagnostické výpisy jsou zapnuté'],
  ['Felsökningsutdrag är av', 'Diagnostic excerpts are off', 'Diagnostické výpisy jsou vypnuté'],
  ['Faktor vid positivt spotpris', 'Factor for positive spot prices', 'Koeficient pro kladné spotové ceny'],
  ['Faktor vid negativt spotpris', 'Factor for negative spot prices', 'Koeficient pro záporné spotové ceny'],
  ['Faktorerna gäller spotdelen. Tillägget läggs på efteråt. Fast säljpris påverkas inte.', 'The factors apply to the spot component. The offset is added afterwards. Fixed export prices are unaffected.', 'Koeficienty se vztahují na spotovou složku. Příplatek se přičítá následně. Pevné výkupní ceny zůstávají beze změny.'],
  ['Ogiltig faktor för såld el', 'Invalid export price factor', 'Neplatný koeficient výkupní ceny'],
];

const esc = s => String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const decode = s => s.replace(/&(amp|lt|gt|quot|#39);/g,(_,x)=>({amp:'&',lt:'<',gt:'>',quot:'"','#39':"'"}[x]));
// Translate each actual rendered text node, rather than a concatenated card.
const text = (html,tr) => html.replace(/<[^>]*>/g,'\0').split('\0').map(decode).map(tr).join('').replace(/\s+/g,' ').trim();
const web = fs.readFileSync('webdashboard/static/app.js','utf8');
const mobile = fs.readFileSync('ewapp/static/app.js','utf8');
function checkScreenshotCards(lang,tr) {
  const priceCtx = vm.createContext({
    EN: {grid: {spot_price: 2.82, total_purchase_price: 4.33}},
    f1: (v, d = 1) => v == null ? '–' : v.toFixed(d), moneyUnit: () => 'kr',
  });
  vm.runInContext(mobile.slice(mobile.indexOf('function priceLine('), mobile.indexOf('const CL =')), priceCtx);
  const priceLabels = {sv: ['Spotpris', 'Totalt pris'], en: ['Spot price', 'Total price'], cs: ['Spotová cena', 'Celková cena']}[lang];
  assert.equal(text(priceCtx.priceLine(), tr), `${priceLabels[0]} 2.82 kr/kWh ${priceLabels[1]} 4.33 kr/kWh`);
  priceCtx.EN.grid = {};
  assert.equal(text(priceCtx.priceLine(), tr), `${priceLabels[0]} – ${priceLabels[1]} –`);
  const meterCtx=vm.createContext({esc});
  vm.runInContext(web.slice(web.indexOf('  const useMeter ='),web.indexOf('  const phaseStatus =',web.indexOf('  const useMeter =')))+'\nthis.useMeter = useMeter;',meterCtx);
  for(const phases of [false,true]){
    const entities=phases ? Object.fromEntries(['import','export'].flatMap(d=>[1,2,3].map(ph=>[`${d}_l${ph}_w`,`sensor.${d}_${ph}`])))
      : {import_w:'sensor.import',export_w:'sensor.export'};
    entities.current_l1='sensor.current_1';
    const html=meterCtx.useMeter({driver:'power_w',entities});
    const rendered=text(html,tr);
    assert(!rendered.includes('undefined'));
    assert(rendered.includes(phases?'sensor.import_3':'sensor.import'));
    assert(rendered.includes(phases?'sensor.export_3':'sensor.export'));
    assert(rendered.includes({sv:'köp- och säljeffekt',en:'import and export power',cs:'příkon a výkon dodávky'}[lang]));
    assert(rendered.includes({sv:'ström per fas',en:'current per phase',cs:'proud po fázích'}[lang]));
  }
  assert(meterCtx.useMeter({driver:'power_w',entities:{import_w:'<img>',export_w:'sensor.export'}}).includes('&lt;img&gt;'));
  const parts=['Just nu: ','Jämn komfort hela dygnet','. Härnäst ','imorgon 00:00–imorgon 24:00',': ','Jämn komfort hela dygnet','.'];
  const plan={headline:parts.join(''),headline_parts:parts,items:[],note:''};
  const ctx=vm.createContext({window:{EWPlanView:true},esc,PL:plan,EN:{now:[]},PC:null,
    sunDaysHtml:()=>'',savingsPeriod:'week',SAVINGS_PERIODS:[],symbol:'€'});
  ctx.moneyUnit=()=>ctx.symbol;
  vm.runInContext(web.slice(web.indexOf('function decisionHeadlineHtml('),web.indexOf('async function mountPlan(')),ctx);
  vm.runInContext(web.slice(web.indexOf('// Sparat sedan EnergyWizard startade'),web.indexOf('// Kostnad per dag')),ctx);
  ctx.I18N=ctx.window.I18N={lang,tr};
  vm.runInContext(web.slice(web.indexOf('function snapshotStatusHtml('),web.indexOf('async function mountSnapshotStatus(')),ctx);
  for(const state of ['disabled','waiting','queued','saving','failed','saved','unknown']){
    const html=ctx.snapshotStatusHtml({state,fresh:state!=='unknown',failed:4,dropped:2,last_saved_at:null,raw_error:'must-not-leak'});
    const translated=text(html,tr);
    assert(!translated.includes('must-not-leak'));
    if(state!=='unknown')assert(translated.includes('4')&&translated.includes('2'));
    if(lang!=='sv')assert(!/Misslyckade sedan|Tappade sedan|Väntar på första|Sparning misslyckades|Okänd eller inaktuell/.test(translated),`${lang}: ${translated}`);
  }
  const stale=ctx.snapshotStatusHtml({state:'saved',fresh:false,failed:99,dropped:99});
  assert(!stale.includes('99'));
  const hotSource=web.slice(web.indexOf('function hotWaterStatusHtml('),web.indexOf('let hotWaterStatusTimer'));
  vm.runInContext(hotSource,ctx);
  const labels=vm.runInContext('('+hotSource.match(/const labels = (\{[\s\S]*?\n  \});/)[1]+')',ctx);
  const now=Date.now()/1000;
  for(const [state,label] of Object.entries(labels)){
    const html=ctx.hotWaterStatusHtml({state,fresh:true,reported_at:now,start:'2026-11-14T10:00:00Z',
      end:'2026-11-14T10:15:00Z',deadline:'2026-11-14T11:00:00Z',energy_kwh:.5,raw_error:'must-not-leak'});
    assert(html.includes(esc(tr(label))),`${lang}: hot water ${state}`);
    assert(!html.includes('must-not-leak'));
    if(lang!=='sv')assert.notEqual(tr(label),label,`${lang}: untranslated hot water state`);
  }
  for(const label of ['Varmvatten – rådgivande plan','Föreslagen start','Föreslaget slut','Senast klart','Beräknad elenergi',
    'Endast ett förslag. Värmepumpen styrs inte och ingen batterireservation har lagts till.']){
    if(lang!=='sv')assert.notEqual(tr(label),label,`${lang}: untranslated hot water label`);
  }
  for(const reported_at of [now-91,now+10]){
    const html=ctx.hotWaterStatusHtml({state:'proposed',fresh:true,reported_at,energy_kwh:99});
    assert(!html.includes('99')&&!html.includes(esc(tr('Föreslagen start'))));
  }
  const unsafe=ctx.hotWaterStatusHtml({state:'<img src=x>',fresh:true,reported_at:now});
  assert(!unsafe.includes('<img'));
  vm.runInContext(mobile.slice(mobile.indexOf('function planNow('),mobile.indexOf('async function roomsSheet(')),ctx);
  vm.runInContext(mobile.slice(mobile.indexOf('function planList()'),mobile.indexOf('function pagePlan()')),ctx);
  const expected={sv:plan.headline,en:'Right now: Even comfort all day. Next tomorrow 00:00–tomorrow 24:00: Even comfort all day.',
    cs:'Právě teď: Stálý komfort po celý den. Dále zítra 00:00–zítra 24:00: Stálý komfort po celý den.'}[lang];
  for(const html of [ctx.planCardHtml(plan),ctx.planNow(),ctx.planList()])assert(text(html,tr).includes(expected),`${lang}: ${text(html,tr)}`);
  Object.assign(ctx, {
    EN: {solar: {w: 1300}, grid: {net_w: 2700}, house: {inside: 20.4}, battery: {soc: 43}, today_kwh: 12},
    SV: {ok: true, periods: {week: {saved_kr: 9}}}, svPeriod: 'week', ER: () => 'owner',
    f1: (v, d = 1) => v.toFixed(d),
  });
  vm.runInContext(mobile.slice(mobile.indexOf('const SVP ='), mobile.indexOf('function planNow('))
    + mobile.slice(mobile.indexOf('const MODE_TXT ='), mobile.indexOf('function carsRow(')), ctx);
  plan.solar_days = {today_kwh: 1.6};
  plan.items = [
    {active: true, when: '22:45', title: 'Värmen sänks', detail: ''},
    {active: false, when: '22:45–24:00', title: 'Huset förvärms', detail: ''},
  ];
  ctx.PC = {slots: [{}]};
  const planHtml = ctx.planList();
  // Mockens ordning: rubrik, kommande rader, staplar (klockan), rutor, solrad
  assert.match(planHtml, /^<section class="card planlist".*class="planhead".*class="plrow on".*22:45–24:00.*<\/section><section class="card pccard"><div id="pcslot">.*class="qgrid".*Sol idag/);
  assert.equal((planHtml.match(/class="card qt"/g) || []).length, 6);
  const tiles = [...planHtml.matchAll(/<h4>(.*?)<\/h4><div class="qv">(.*?)<\/div>/g)];
  for (const [index, label, value] of [[0, 'Inne', '20.4°C'], [1, 'Nät', '2.7 kW'], [2, 'Sol', '1.3 kW'], [3, 'Batteri', '43 %']]) {
    assert.equal(text(tiles[index][1], tr), tr(label));
    assert.equal(text(tiles[index][2], tr), value);
  }
  assert.match(planHtml, /data-a="svp"/);
  ctx.ER = () => 'guest';
  assert.doesNotMatch(ctx.planList(), /data-a="svp"/);
  ctx.EN = null;
  assert.match(ctx.planList(), /class="plrow on".*22:45–24:00/);
  assert.doesNotMatch(ctx.planList(), /class="qgrid"/);
  const decision='Värmepump: Anti-Short-Cycle – Låst i läge EXPENSIVE till 14:43.';
  const status=text(ctx.decisionHeadlineHtml(decision),tr);
  assert.equal(status,{sv:decision,en:'Heat pump: Anti-short-cycle – locked in mode EXPENSIVE until 14:43.',cs:'Tepelné čerpadlo: Ochrana proti častému spínání – režim EXPENSIVE uzamčen do 14:43.'}[lang]);
  assert(!ctx.decisionHeadlineHtml('Värmepump: <img src=x>').includes('<img'));
  assert.equal(ctx.decisionHeadlineHtml('Utvärderar…'),'Utvärderar…');
  // Older servers still render their legacy headline safely.
  assert(ctx.planCardHtml({headline:'<old>',items:[]}).includes('&lt;old&gt;'));
  for(const currency of ['€','Kč','kr']){
    ctx.symbol=currency;
    const rendered=text(ctx.savingsCardHtml({periods:{week:{saved_kr:11,paid_kr:39,kwh:94,days:5}}}),tr);
    const line={sv:`94 kWh köpt för 39 ${currency}, mot 50 ${currency} utan styrning (inkl. moms)`,en:`94 kWh bought for 39 ${currency}, compared with 50 ${currency} without control (incl. VAT)`,cs:`94 kWh nakoupeno za 39 ${currency} oproti 50 ${currency} bez řízení (včetně DPH)`}[lang];
    assert(rendered.includes(line),`${lang}: ${rendered}`);
  }
  // #1121: rubriken är villkorad (globalt skuggläge eller bara pumpen).
  const shadow=web.match(/🕶️ <b>[\s\S]*?<\/div>/)[0];
  const supportStart=web.indexOf('id="supportcard"');
  const support=web.slice(supportStart,supportStart+2000);
  const description=support.match(/<div class="note"[^>]*>([\s\S]*?)<\/div>/)[1];
  for(const html of [shadow,description]){
    const rendered=text(html,tr);
    if(lang!=='sv')assert(!/visar vad|utdrag|skickas|felklass|På som standard/.test(rendered),`${lang}: ${rendered}`);
  }
}

(async () => {
  const greetings = [new Error('offline'), {hello: 'Hello', weather: ''}, {hello: 'Hello', weather: 'Rain · wind 3 m/s'}];
  const greetingCtx = vm.createContext({
    GR: null, grAt: 0, greetingPending: false, ROLE: 'owner', VIEWAS: '', I18N: {lang: 'en'},
    sheetOpen: () => false, render() {},
    api: async () => {
      const next = greetings.shift();
      if (next instanceof Error) throw next;
      return next;
    },
  });
  vm.runInContext(mobile.slice(mobile.indexOf('async function loadGreeting('), mobile.indexOf('async function loadClock(')), greetingCtx);
  await greetingCtx.loadGreeting();
  await greetingCtx.loadGreeting();
  assert.equal(greetingCtx.grAt, 0);
  await Promise.all([greetingCtx.loadGreeting(), greetingCtx.loadGreeting()]);
  assert.equal(greetingCtx.GR.weather, 'Rain · wind 3 m/s');
  assert.ok(greetingCtx.grAt > 0);

  const energy = {solar: {}, grid: {}}, savings = {ok: true}, requests = [];
  const loadCtx = vm.createContext({
    page: 'plan', planView: 'plan', busy: false, S: {role: 'owner'}, ROLE: 'owner', ME: '', PL: null, EN: null, SV: null,
    SCH: {}, CLIM: {}, updAt: Date.now(), newsAt: Date.now(), doneShortcut: true,
    I18N: {lang: 'en'}, NEWS: null, NF: null,
    ER: () => loadCtx.ROLE, document: {body: {classList: {toggle() {}}}},
    loadGreeting() {}, loadClock() {}, sheetOpen: () => false, render() {}, checkVersion() {}, openStream() {},
    OFFLINE: false, CACHED: false, H: null, LJ: null, svPending: false, svAt: 0, ljPending: false,
    can: () => true, cacheState() {}, restoreCachedState: () => false,
    STRAM: () => false,
    isOfflineErr: e => !!(e && (e.offline || e.status >= 500)), showOffline() {}, showLogin() {},
    api: async path => {
      requests.push(path);
      return {plan: {items: []}, energy, savings, 'news/issues?lang=en': {issues: []}}[path];
    },
  });
  vm.runInContext(mobile.slice(mobile.indexOf('function loadSavings('), mobile.indexOf('\n}', mobile.indexOf('async function load()')) + 2), loadCtx);
  await loadCtx.load();
  await new Promise(r => setImmediate(r));   // savings fyller sitt kort efteråt, blockerar inte load()
  assert.deepEqual(requests.splice(0), ['plan', 'energy', 'savings']);
  assert.equal(loadCtx.EN, energy);
  assert.equal(loadCtx.SV, savings);
  loadCtx.S.role = 'guest';
  await loadCtx.load();
  assert.deepEqual(requests.splice(0), ['plan', 'energy']);
  assert.equal(loadCtx.SV, null);
  loadCtx.planView = 'schema';
  await loadCtx.load();
  assert.deepEqual(requests.splice(0), ['plan']);
  loadCtx.page = 'nyheter';
  await loadCtx.load();
  assert.deepEqual(requests, ['news/issues?lang=en']);
  assert.equal(loadCtx.NF.length, 0);

  const panel = {};
  let cars = [{id: 'IONIQ & Traveller', driver: 'generic_ev', battery_kwh: 38, soc: 'sensor.ioniq'}];
  const carsContext = vm.createContext({esc, document: {getElementById: id => id === 'configuredCars' ? panel : null},
    api: async path => {
      if (path === 'api/house-config-status') return {writable: false};          // #596: väljaren för laddnivå visas bara när konfigurationen går att skriva
      assert.equal(path, 'api/house-config/cars?choices=1');
      return {cars};
    }});
  vm.runInContext(web.slice(web.indexOf('async function mountConfiguredCars('), web.indexOf('async function renderInstallningar(')), carsContext);
  await carsContext.mountConfiguredCars();
  assert.match(panel.innerHTML, /IONIQ &amp; Traveller/);
  assert.match(panel.innerHTML, /38 kWh/);
  assert.match(panel.innerHTML, /sensor\.ioniq/);
  cars = [];
  await carsContext.mountConfiguredCars();
  assert.match(panel.innerHTML, /Inga bilar är konfigurerade/);

  // querySelector returnerar ett element: mountInstallGuide ser guiden som redan monterad
  // och hoppar över DOM-monteringen, som den här mocken inte modellerar.
  const results = {innerHTML: '', querySelector: () => ({})};
  const rescan = {};
  const buttons = {discoverResults: results, rescanbtn: rescan, genbtn: {}, savebtn: {style: {}}};
  const scan = sensor => ({ok: true, cars: [{driver: 'generic_ev', device_name: 'IONIQ', plugged_in_entity: sensor}], chargers: []});
  const discoveryContext = vm.createContext({
    esc,
    document: {getElementById: id => buttons[id], querySelector: () => null, querySelectorAll: () => []},
    api: async (path, options) => {
      if (path === 'api/ftw-drivers') return {ok: false};
      assert.equal(path, 'api/discover');
      assert.equal(options.method, 'POST');
      return scan('binary_sensor.fresh');
    },
    fetch: async () => ({ok: false}),
    carSocSelect: () => '', mountPriceSource() {}, applyWizardForm() {}, paintLearnedLimits() {}, wireHeatPumpPicker() {},
  });
  // runDiscovery ritar hjälpknappar (helpBtn/EW_HELP ligger före utsnittet i app.js) - ta med den riktiga definitionen.
  vm.runInContext(web.slice(web.indexOf('const EW_HELP = {'), web.indexOf('function openHelp(')), discoveryContext);
  vm.runInContext("let _discovered;" + web.slice(web.indexOf('function meterPhaseStatus('), web.indexOf('function learnedLimitHtml(')), discoveryContext);
  await discoveryContext.runDiscovery(null, {d: scan('binary_sensor.saved')});
  assert.match(results.innerHTML, /Sparat skanningsresultat/);
  assert.match(results.innerHTML, /binary_sensor\.saved/);
  await rescan.onclick();
  assert.match(results.innerHTML, /Ny skanning/);
  assert.match(results.innerHTML, /binary_sensor\.fresh/);
  assert.doesNotMatch(results.innerHTML, /binary_sensor\.saved/);

  const supportContext = vm.createContext({});
  vm.runInContext(web.split('\n').find(line => line.startsWith('function fmt(')), supportContext);
  vm.runInContext(web.slice(web.indexOf('function electricitySupportHtml('), web.indexOf('async function renderEkonomi(')), supportContext);
  const estimate = supportContext.electricitySupportHtml({available: true, estimate_kr: 225, spot_average: 1.75, imported_kwh: 1000, coverage: 0.8});
  assert.match(estimate, /225,00 kr/);
  assert.match(estimate, /80,0 %/);
  assert.match(estimate, /Luckor i nätimporten/);
  assert.match(supportContext.electricitySupportHtml({available: true, estimate_kr: null}), /kan inte beräknas/);

  const submitted = [];
  const form = {elements: {enabled: {checked: true}, support: {checked: false}}, querySelector: () => ({})};
  const arbitragePanel = {isConnected: true, querySelector: () => form};
  const arbitrageContext = vm.createContext({esc, document: {getElementById: () => arbitragePanel},
    api: async () => ({enabled: true, mode: 'support', writable: true, credit_status: 'outside_period', pair: null}),
    postJSON: async (path, body) => submitted.push([path, body.enabled, body.mode])});
  vm.runInContext(web.split('\n').find(line => line.startsWith('function fmt(')), arbitrageContext);
  vm.runInContext(web.slice(web.indexOf('function arbitragePairHtml('), web.indexOf('async function renderEkonomi(')), arbitrageContext);
  await arbitrageContext.mountArbitragePreview();
  assert.match(arbitragePanel.innerHTML, /name="enabled" checked/);
  assert.match(arbitragePanel.innerHTML, /name="support" checked/);
  assert.match(arbitragePanel.innerHTML, /Ordinarie priser används/);
  await form.onsubmit({preventDefault() {}});
  assert.deepEqual(submitted, [['api/economy/arbitrage', true, 'standard']]);

  const catalogs = ['en', 'cs'].map(lang => JSON.parse(fs.readFileSync(`smartbox/i18n/${lang}.json`, 'utf8')));
  for (const key of Object.keys(catalogs[0])) assert.ok(key in catalogs[1], `Missing Czech key: ${key}`);
  for (const dict of catalogs) for (const [key, value] of Object.entries(dict)) {
    if (key.startsWith('_') || typeof value !== 'string' || !value) continue;
    assert.equal((key.match(/#/g) || []).length, (value.match(/#/g) || []).length, key);
    const names = s => [...new Set(s.match(/\{[a-zA-Z][a-zA-Z0-9_]*\}/g) || [])].sort();
    assert.deepEqual(names(key), names(value), key);
  }
  for (const [lang, index] of [['sv', 0], ['en', 1], ['cs', 2]]) {
    const i18n = await runtime(lang);
    for (const row of cases) assert.equal(i18n.tr(row[0]), row[index], `${lang}: ${row[0]}`);
    checkScreenshotCards(lang,i18n.tr);
  }
  console.log(`UI translations: ${cases.length * 3} checks, rendered cards and catalog parity passed`);
})().catch(error => { console.error(error); process.exitCode = 1; });
