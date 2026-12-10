/*
 * EnergyWizard-kort för Home Assistant.
 *
 * Läser EN sensor, sensor.energywizard_kort, som EnergyWizard publicerar (smartbox/ha_card_feed.py). Fungerar likadant
 * för HA-tillägget och Docker: kortet når aldrig EnergyWizards egen webb. Inga beroenden, bara webbkomponenter.
 *
 *   type: custom:energywizard-house-card
 *   entity: sensor.energywizard_kort     # valfritt, det här är standard
 *   title: Hemmet                        # valfritt
 *   tab: now                             # now | plan | cars (startflik, valfritt)
 *   language: sv                         # sv | en | cs, annars HA:s språk
 *
 * Ekonomi: type: custom:energywizard-economy-card
 *   period: today                        # today | week | month, startperiod (valfritt)
 *   Läser eco på samma sensor: köpt och såld el, sparat genom tajmning,
 *   uppskattat elstöd på månaden när det finns, och sparat mot batteriet i självförbrukning.
 * Sol och batteri: type: custom:energywizard-battery-card
 *   Läser solar (produktion och prognos) och batt (laddnivå, effekt, plan) på samma sensor.
 *
 * Tider visas alltid som 24-timmarsklocka (TT:MM), aldrig AM/PM.
 *
 * Alla sex korten har en visuell redigerare (getConfigElement, #558): sensor, titel och språk på alla,
 * startflik på Hemmet, bilens id på Bil, startperiod på Ekonomi och Visa knappar där kortet har knappar.
 * YAML fungerar som förut; redigeraren skriver samma nycklar och lämnar standardvärdena ute.
 */
const EW_VERSION = "0.1.0";

const EW_TEXT = {
  sv: { now: "Nu", plan: "Plan", cars: "Bilar", cheap: "billigt", dear: "dyrt", unknown: "okänt", noData: "Ingen data från EnergyWizard än.",
        missing: (e) => `Hittar inte ${e}. Är EnergyWizard uppdaterad och kopplad till Home Assistant?`, stale: "Gammal data", clock: "Klocka", skyline: "Skyline",
        heat: "Värme", water: "Varmvatten", outdoor: "Ute", setpoint: "Börvärde", within: "inom", cheapUntil: (h) => `Billigt till ${h}`, dearUntil: (h) => `Dyrt till ${h}`, thenCheap: "sedan billigt", thenDear: "sedan dyrt", noHeat: "Ingen värmedata än.", noPlan: "Inget planerat pass", plannedAt: "Planerad laddning", battery: "Laddnivå", notCharging: "Laddar inte", modes: { "Auto": "Auto", "Ladda nu": "Ladda nu", "Pausa": "Pausa" }, modeHint: "Auto = AI-schemat styr. Ladda nu laddar tills bilen är full eller kabeln dras ur.",
        awayModes: { "Hemma": "Hemma", "Borta": "Borta" }, awayHint: "Borta frostskyddar huset till 15 °C, stänger varmvatten och låter spabadet svalna. Hemma följer planen igen.",
        awayWhy: { manual: "Pumpen står i manuellt driftläge. Frostskyddet skickas inte till pumpen förrän det är av.", shadow: "Skuggläge är på. Läget sparas, men börvärdena skickas inte." },
        heatModes: { "Auto": "Auto", "Varm": "Varm", "Sänkt": "Sänkt" }, heatHint: "Auto följer elpriset. Varm håller börvärdet för billig el, Sänkt det för dyr el.",
        heatWhy: { manual: "Pumpen står i manuellt driftläge. Auto, Varm och Sänkt gäller inte förrän det är av.", shadow: "Skuggläge är på. Läget sparas i planen, men börvärdet skickas inte till pumpen." },
        summer: "Sommarstrategi", summerModes: { "Endast varmvatten": "Endast varmvatten", "Sänkt värmestopp": "Sänkt värmestopp", "Av": "Av" },
        summerHint: "Styr pumpen när det är sommar: endast varmvatten, sänkt värmestopp med Auto kvar, eller av (rör ingenting).",
        cmdFailed: "Kommandot gick inte att utföra.",
        perKwh: "kWh", price: "Pris nu", cheapest: "Billigast", dearest: "Dyrast", sun: "Sol", charging: "Laddar", noCars: "Inga elbilar i installationen.",
        why: "Varför", house: "Hemmet", ago: (m) => `${m} min sedan`,
        bathTitle: "Varmvatten och spabad", spa: "Spabad", nextBath: "Nästa badtid", bathingUntil: "Badar till",
        heatNow: "Håller badet varmt", heatBefore: "Uppvärmning planeras inför badtiden", heatLater: "Ingen uppvärmning planerad än",
        noBath: "Ingen varmvatten- eller spabadsdata än.",
        days: ["mån", "tis", "ons", "tor", "fre", "lör", "sön"],
        economy: "Ekonomi", today: "Idag", week: "7 dagar", month: "Månad", bought: "Köpt el", sold: "Såld el", net: "Netto",
        netHint: "köpt minus sålt", avgFees: "snittpris inklusive avgifter", avgSold: "snittpris",
        savedTiming: "Sparat genom tajmning", savedWithSupport: "Sparat", timingShort: "genom tajmning", supportEstimate: "uppskattat elstöd",
        cheaper: (p) => `${p} % billigare än ett vanligt hushåll`,
        savedBat: "Mot självförbrukning", noEco: "Ingen ekonomidata än. Uppdatera EnergyWizard.",
        ecoNote: "Samma siffror som Ekonomisidan. Dagar utan pris eller effekt räknas inte.",
        solarBattery: "Sol och batteri", sunNow: "Sol nu", forecastToday: "Prognos idag", forecastTomorrow: "Imorgon",
        batteryName: "Batteri", powerNow: "Effekt nu", noPlant: "Ingen sol eller batteri i installationen.", noBatPlan: "Ingen plan",
        forecastNote: "Prognosen är resten av dagens och morgondagens plan, inte ett helt dygn.",
        batPlan: { charge: "Laddar", discharge: "Laddar ur", hold: "Sparar", idle: "Vilar", export: "Säljer", auto: "Självförbrukning", standby: "Standby" },
        grid: "Elnät", heatPump: "Värmepump", selling: "Säljer", buying: "Köper", balanced: "i balans", producing: "producerar", resting: "vilar",
        chargingWord: "Laddar", discharging: "Laddar ur", running: "Går", heating: "värms", noAux: "ingen tillsats", aux: "tillsats", indoor: "inne", estimated: "uppskattad",
        ariaFlow: "Energiflöde", ariaPlan: "Plan", ariaPrice: "Elpris", ariaPricePlan: "Elpris och plan" },
  en: { now: "Now", plan: "Plan", cars: "Cars", cheap: "cheap", dear: "expensive", unknown: "unknown", noData: "No data from EnergyWizard yet.",
        missing: (e) => `Cannot find ${e}. Is EnergyWizard updated and connected to Home Assistant?`, stale: "Old data", clock: "Clock", skyline: "Skyline",
        heat: "Heating", water: "Hot water", outdoor: "Outdoors", setpoint: "Setpoint", within: "within", cheapUntil: (h) => `Cheap until ${h}`, dearUntil: (h) => `Expensive until ${h}`, thenCheap: "then cheap", thenDear: "then expensive", noHeat: "No heating data yet.", noPlan: "No planned session", plannedAt: "Planned charging", battery: "Charge level", notCharging: "Not charging", modes: { "Auto": "Auto", "Ladda nu": "Charge now", "Pausa": "Pause" }, modeHint: "Auto = the AI plan decides. Charge now charges until the car is full or the cable is unplugged.",
        awayModes: { "Hemma": "Home", "Borta": "Away" }, awayHint: "Away frost-protects the house at 15 °C, turns off hot water and lets the spa cool. Home follows the plan again.",
        awayWhy: { manual: "The pump is in manual mode. Frost protection is not sent to the pump until that is off.", shadow: "Shadow mode is on. The mode is saved, but the setpoints are not sent." },
        heatModes: { "Auto": "Auto", "Varm": "Warm", "Sänkt": "Lowered" }, heatHint: "Auto follows the electricity price. Warm keeps the cheap setpoint, Lowered the expensive one.",
        heatWhy: { manual: "The pump is in manual mode. Auto, Warm and Lowered do nothing until that is off.", shadow: "Shadow mode is on. The mode is saved in the plan, but the setpoint is not sent to the pump." },
        summer: "Summer strategy", summerModes: { "Endast varmvatten": "Hot water only", "Sänkt värmestopp": "Lowered heat stop", "Av": "Off" },
        summerHint: "Controls the pump in summer: hot water only, a lowered heat stop with Auto kept, or off (touches nothing).",
        cmdFailed: "The command could not be carried out.",
        perKwh: "kWh", price: "Price now", cheapest: "Cheapest", dearest: "Most expensive", sun: "Sun", charging: "Charging", noCars: "No EVs in the installation.",
        why: "Why", house: "House", ago: (m) => `${m} min ago`,
        bathTitle: "Hot water and spa", spa: "Spa", nextBath: "Next bath", bathingUntil: "Bathing until",
        heatNow: "Keeping the bath warm", heatBefore: "Heating is planned before the bath", heatLater: "No heating planned yet",
        noBath: "No hot-water or spa data yet.",
        days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        economy: "Economy", today: "Today", week: "7 days", month: "Month", bought: "Electricity bought", sold: "Electricity sold", net: "Net",
        netHint: "bought minus sold", avgFees: "average price including fees", avgSold: "average price",
        savedTiming: "Saved by timing", savedWithSupport: "Saved", timingShort: "by timing", supportEstimate: "estimated electricity support",
        cheaper: (p) => `${p}% cheaper than an ordinary household`,
        savedBat: "Versus self-consumption", noEco: "No economy data yet. Update EnergyWizard.",
        ecoNote: "The same figures as the Economy page. Days without a price or power are not counted as zero.",
        solarBattery: "Solar and battery", sunNow: "Solar now", forecastToday: "Forecast today", forecastTomorrow: "Tomorrow",
        batteryName: "Battery", powerNow: "Power now", noPlant: "No solar or battery in the installation.", noBatPlan: "No plan",
        forecastNote: "The forecast is the rest of today's and tomorrow's plan, not a full day.",
        batPlan: { charge: "Charging", discharge: "Discharging", hold: "Saving", idle: "Idle", export: "Selling", auto: "Self-consumption", standby: "Standby" },
        grid: "Grid", heatPump: "Heat pump", selling: "Selling", buying: "Buying", balanced: "balanced", producing: "producing", resting: "idle",
        chargingWord: "Charging", discharging: "Discharging", running: "Running", heating: "Heating", noAux: "no aux heat", aux: "aux", indoor: "indoors", estimated: "estimated",
        ariaFlow: "Energy flow", ariaPlan: "Plan", ariaPrice: "Electricity price", ariaPricePlan: "Electricity price and plan" },
  cs: { now: "Teď", plan: "Plán", cars: "Auta", cheap: "levné", dear: "drahé", unknown: "neznámé", noData: "Z EnergyWizard zatím nejsou žádná data.",
        missing: (e) => `Nelze najít ${e}. Je EnergyWizard aktualizovaný a připojený k Home Assistant?`, stale: "Stará data", clock: "Hodiny", skyline: "Silueta",
        heat: "Vytápění", water: "Teplá voda", outdoor: "Venku", setpoint: "Požadovaná teplota", within: "v rozmezí", cheapUntil: (h) => `Levné do ${h}`, dearUntil: (h) => `Drahé do ${h}`, thenCheap: "potom levné", thenDear: "potom drahé", noHeat: "Zatím žádná data o vytápění.", noPlan: "Žádné plánované nabíjení", plannedAt: "Plánované nabíjení", battery: "Úroveň nabití", notCharging: "Nenabíjí se", modes: { "Auto": "Auto", "Ladda nu": "Nabíjet teď", "Pausa": "Pozastavit" }, modeHint: "Auto = rozhoduje plán. Nabíjet teď nabíjí, dokud není auto plné nebo se neodpojí kabel.",
        awayModes: { "Hemma": "Domov", "Borta": "Mimo domov" }, awayHint: "Mimo domov chrání dům proti mrazu na 15 °C, vypne teplou vodu a nechá vířivku vychladnout. Domov se zase řídí plánem.",
        awayWhy: { manual: "Čerpadlo je v ručním režimu. Ochrana proti mrazu se nepošle, dokud se režim nevypne.", shadow: "Stínový režim je zapnutý. Režim se uloží, ale požadované teploty se nepošlou." },
        heatModes: { "Auto": "Auto", "Varm": "Teplo", "Sänkt": "Snížená" }, heatHint: "Auto sleduje cenu elektřiny. Teplo drží požadovanou teplotu pro levnou elektřinu, Snížená tu pro drahou.",
        heatWhy: { manual: "Čerpadlo je v ručním režimu. Auto, Teplo a Snížená neplatí, dokud se režim nevypne.", shadow: "Stínový režim je zapnutý. Režim se uloží do plánu, ale požadovaná teplota se na čerpadlo nepošle." },
        summer: "Letní strategie", summerModes: { "Endast varmvatten": "Jen teplá voda", "Sänkt värmestopp": "Snížená tepelná uzávěra", "Av": "Vypnuto" },
        summerHint: "Řídí čerpadlo v létě: jen teplá voda, snížená tepelná uzávěra s ponechaným Auto, nebo vypnuto (ničím nehýbe).",
        cmdFailed: "Příkaz se nepodařilo provést.",
        perKwh: "kWh", price: "Cena teď", cheapest: "Nejlevnější", dearest: "Nejdražší", sun: "Slunce", charging: "Nabíjení", noCars: "V instalaci nejsou žádná auta.",
        why: "Proč", house: "Dům", ago: (m) => `před ${m} min`,
        bathTitle: "Teplá voda a vířivka", spa: "Vířivka", nextBath: "Další koupání", bathingUntil: "Koupání do",
        heatNow: "Udržuje koupel teplou", heatBefore: "Ohřev je naplánovaný před koupáním", heatLater: "Ohřev zatím není naplánovaný",
        noBath: "Zatím žádná data o teplé vodě ani vířivce.",
        days: ["po", "út", "st", "čt", "pá", "so", "ne"],
        economy: "Ekonomika", today: "Dnes", week: "7 dní", month: "Měsíc", bought: "Nakoupená elektřina", sold: "Prodaná elektřina", net: "Netto",
        netHint: "nakoupeno minus prodáno", avgFees: "průměrná cena včetně poplatků", avgSold: "průměrná cena",
        savedTiming: "Ušetřeno načasováním", savedWithSupport: "Ušetřeno", timingShort: "načasováním", supportEstimate: "odhadovaná podpora elektřiny",
        cheaper: (p) => `${p} % levněji než běžná domácnost`,
        savedBat: "Oproti vlastní spotřebě", noEco: "Zatím žádná ekonomická data. Aktualizujte EnergyWizard.",
        ecoNote: "Stejná čísla jako na stránce Ekonomika. Dny bez ceny nebo výkonu se nepočítají jako nula.",
        solarBattery: "Slunce a baterie", sunNow: "Slunce teď", forecastToday: "Předpověď dnes", forecastTomorrow: "Zítra",
        batteryName: "Baterie", powerNow: "Výkon teď", noPlant: "V instalaci není slunce ani baterie.", noBatPlan: "Žádný plán",
        forecastNote: "Předpověď je zbytek dnešního a zítřejšího plánu, ne celý den.",
        batPlan: { charge: "Nabíjí", discharge: "Vybíjí", hold: "Šetří", idle: "V klidu", export: "Prodává", auto: "Vlastní spotřeba", standby: "Pohotovost" },
        grid: "Síť", heatPump: "Tepelné čerpadlo", selling: "Prodává", buying: "Odebírá", balanced: "v rovnováze", producing: "vyrábí", resting: "v klidu",
        chargingWord: "Nabíjí", discharging: "Vybíjí", running: "Běží", heating: "Ohřívá se", noAux: "bez dotopu", aux: "dotop", indoor: "uvnitř", estimated: "odhad",
        ariaFlow: "Tok energie", ariaPlan: "Plán", ariaPrice: "Cena elektřiny", ariaPricePlan: "Cena elektřiny a plán" },
};

// Färg per nod. Följer HA:s tema för text och bakgrund, men energifärgerna är desamma i ljust och mörkt.
const EW_COLOR = { sol: "#f5b301", nat: "#8e6bd8", hus: "#7b61ff", varmepump: "#ef5350", varmvatten: "#29a3f5", spabad: "#26c6da", ev: "#ff9f1a", batteri: "#2ec4a6" };
const colorOf = (k) => EW_COLOR[k] || (String(k).startsWith("ev_") ? EW_COLOR.ev : "#9aa0a6");

// #774: flödets namn följer nyckeln (sol, nat, hus …), inte den svenska etiketten från sensorn.
// Bilens namn är ett egennamn och lämnas. Förklaringen om varför motorn gör som den gör översätts inte här.
function flowName(n, t) {
  const k = String((n && n.k) || "");
  if (k.startsWith("ev_")) return (n && n.l) || "";
  const names = { sol: t.sun, nat: t.grid, hus: t.house, batteri: t.batteryName, varmepump: t.heatPump, varmvatten: t.water, spabad: t.spa };
  return names[k] || (n && n.l) || "";
}
function flowStatus(n, t) {
  const k = String((n && n.k) || "");
  const w = Number(n && n.w) || 0;
  const d = String((n && n.d) || "");
  let word = "";
  if (k === "nat") word = w < -50 ? t.selling : w > 50 ? t.buying : t.balanced;
  else if (k === "sol") word = w > 50 ? t.producing : t.resting;
  else if (k === "batteri") word = w < -30 ? t.discharging : w > 30 ? t.chargingWord : t.resting;
  else if (k.startsWith("ev_")) word = n.on ? t.chargingWord : t.notCharging;
  else if (k === "varmepump") word = /varmvatten/i.test(d) ? t.water : n.on ? t.running : /vilar/i.test(d) ? t.resting : "";
  else if (k === "varmvatten" || k === "spabad") word = n.on ? t.heating : "";
  const bits = [];
  if (word) bits.push(word);
  if (k === "varmepump") {
    if (/ingen tillsats/i.test(d)) bits.push(t.noAux);
    else { const aux = /tillsats\s+([^·]+)/i.exec(d); if (aux) bits.push(t.aux + " " + aux[1].trim()); }
    if (/uppskattad/i.test(d)) bits.push(t.estimated);
  }
  const temp = /(-?\d+(?:[.,]\d+)?)\s*°C/.exec(d);
  if (temp && (k === "varmvatten" || k === "spabad" || k === "varmepump")) bits.push((k === "varmepump" ? t.indoor + " " : "") + temp[1].replace(".", ",") + " °C");
  const soc = /(\d{1,3})\s?%/.exec(d);
  if (soc && (k === "batteri" || k.startsWith("ev_"))) bits.push(soc[1] + " %");
  return bits.join(" · ");
}
function nodeStatus(n, t) {
  let status = t === EW_TEXT.sv
    ? String(n.d || "").replace(/\d+(\.\d+)?\s?k?W\b\s*·?\s*/gi, "").replace(/^[\s·]+|[\s·]+$/g, "")
    : flowStatus(n, t);
  if (status.length > 24) status = status.slice(0, 23) + "…";
  return status;
}

const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hhmm = (epoch) => { const d = new Date(epoch * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
const kw = (w) => (Math.abs(w) >= 100 ? (w / 1000).toFixed(1) : "0.0") + " kW";
const fmtPrice = (p, unit) => (p == null ? "–" : p.toFixed(2).replace(".", ",") + " " + unit + "/kWh");
const selectKey = (hass) => {
  if (!hass || !hass.states) return "";
  return Object.keys(hass.states).filter((k) => k.indexOf("select.energywizard_") === 0).sort().map((k) => {
    const s = hass.states[k] || {}, a = s.attributes || {};
    return k + "=" + s.state + ":" + (a.blocked || "");
  }).join(";");
};
function awayCtl(hass, config, t) {
  const sel = hass && hass.states ? hass.states["select.energywizard_away_mode"] : null;
  if (!sel || !sel.attributes || !Array.isArray(sel.attributes.options) || (config && config.controls === false)) return "";
  const why = (sel.attributes.blocked && t.awayWhy && t.awayWhy[sel.attributes.blocked]) || t.awayHint;
  return `<div class="seg" style="justify-content:flex-start;padding:8px 0 2px">${sel.attributes.options.map((o) => `<button class="${o === sel.state ? "on" : ""}" data-select="select.energywizard_away_mode" data-option="${esc(o)}">${esc((t.awayModes && t.awayModes[o]) || o)}</button>`).join("")}</div>
    <div class="why" style="margin-top:2px">${esc(why)}</div>`;
}
function selectCtl(hass, config, entity, labels, hint) {
  const sel = hass && hass.states ? hass.states[entity] : null;
  if (!sel || !sel.attributes || !Array.isArray(sel.attributes.options) || (config && config.controls === false)) return "";
  return `<div class="seg" style="justify-content:flex-start;padding:8px 0 2px">${sel.attributes.options.map((o) => `<button class="${o === sel.state ? "on" : ""}" data-select="${entity}" data-option="${esc(o)}">${esc((labels && labels[o]) || o)}</button>`).join("")}</div>
    <div class="why" style="margin-top:2px">${esc(hint)}</div>`;
}
function cmdFail(root, b, err, t) {
  b.disabled = false; b.style.opacity = "";
  const text = (err && (err.message || (typeof err === "string" ? err : ""))) || (t && t.cmdFailed) || "";
  let msg = root.querySelector(".cmderr");
  if (!msg) {
    msg = document.createElement("div");
    msg.className = "why cmderr";
    msg.style.color = "#e0443f";
    b.parentElement.insertAdjacentElement("afterend", msg);
  }
  msg.textContent = text;
}
function bindSelects(root, host) {
  root.querySelectorAll("button[data-select]").forEach((b) => b.addEventListener("click", () => {
    if (!host._hass || b.classList.contains("on")) return;
    b.disabled = true; b.style.opacity = ".5";
    let done;
    try {
      done = host._hass.callService("select", "select_option", { entity_id: b.dataset.select, option: b.dataset.option });
    } catch (err) {
      cmdFail(root, b, err, host._t());
      return;
    }
    if (done && typeof done.then === "function") done.catch((err) => cmdFail(root, b, err, host._t()));
  }));
}

const STYLE = `
:host { display:block; color:var(--primary-text-color, #e1e1e1); }
ha-card { overflow:hidden; --ew-line: var(--divider-color, rgba(127,127,127,.25)); --ew-mut: var(--secondary-text-color, #8a8f98); }
.head { display:flex; align-items:center; gap:10px; padding:14px 16px 4px; }
.bolt { width:22px; height:22px; flex:none; }
.title { font-size:1.05rem; font-weight:600; color:var(--primary-text-color); }
.sub { color:var(--ew-mut); font-size:.85rem; margin-left:2px; }
.spacer { flex:1; }
.chip { font-size:.78rem; padding:3px 10px; border-radius:999px; font-weight:600; background:rgba(127,127,127,.15); color:var(--primary-text-color); white-space:nowrap; }
.chip.cheap { background:rgba(46,196,166,.18); color:#1fa88c; } .chip.dear { background:rgba(239,83,80,.16); color:#e0443f; }
.tabs { display:flex; margin-top:8px; border-bottom:1px solid var(--ew-line); }
.tab { flex:1; text-align:center; padding:10px 4px; font-size:.85rem; cursor:pointer; color:var(--ew-mut); border-bottom:2px solid transparent; user-select:none; background:none; border-top:0; border-left:0; border-right:0; font-family:inherit; }
.tab.on { color:var(--primary-color, #03a9f4); border-bottom-color:var(--primary-color, #03a9f4); font-weight:600; }
.body { padding:8px 12px 14px; }
.msg { padding:18px 16px; color:var(--ew-mut); }
svg { width:100%; height:auto; display:block; }
svg text { font-family: var(--paper-font-body1_-_font-family, system-ui, sans-serif); fill: var(--primary-text-color); }
.m { fill: var(--ew-mut) !important; }
.node-w { font-size:12px; font-weight:700; } .node-l { font-size:10.5px; } .node-d { font-size:9.5px; }
@keyframes ew-flow { to { stroke-dashoffset: -18.2; } }
.flow { stroke-dasharray: 0.1 9; stroke-linecap: round; stroke-width: 4; animation: ew-flow 1.1s linear infinite; fill:none; }
.flow.off { animation:none; stroke-dasharray:none; opacity:.18; stroke-width:2; }
@media (prefers-reduced-motion: reduce) { .flow { animation:none; } }
.why { margin:6px 4px 0; color:var(--ew-mut); font-size:.82rem; line-height:1.35; }
.row { display:flex; align-items:center; gap:10px; padding:10px 6px; border-top:1px solid var(--ew-line); }
.row:first-child { border-top:0; }
.dot { width:10px; height:10px; border-radius:50%; flex:none; background:#9aa0a6; } .dot.on { background:#2ec4a6; box-shadow:0 0 0 4px rgba(46,196,166,.18); }
.row .n { font-weight:600; color:var(--primary-text-color); } .row .d { color:var(--ew-mut); font-size:.85rem; }
.soc { height:6px; border-radius:3px; background:rgba(127,127,127,.2); margin:6px 0 2px; overflow:hidden; } .soc div { height:100%; border-radius:3px; }
.b-l { font-size:11px; font-weight:700; letter-spacing:.2px; } .b-w { font-size:17px; font-weight:700; } .b-u { font-size:10px; font-weight:500; opacity:.7; } .b-s { font-size:9.5px; }
.seg { display:flex; gap:6px; justify-content:flex-end; padding:6px 4px 2px; }
.seg button { font:inherit; font-size:.72rem; letter-spacing:.5px; padding:4px 12px; border-radius:999px; border:1px solid var(--ew-line); background:none; color:var(--ew-mut); cursor:pointer; }
.seg button.on { color:var(--primary-text-color); border-color:var(--primary-text-color); }
.legend { display:flex; gap:14px; flex-wrap:wrap; padding:2px 6px 0; color:var(--ew-mut); font-size:.78rem; }
.legend i { display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:5px; vertical-align:-1px; }
`;

// ---- Visuell kortredigerare (#558) ----
// HA visar den när man redigerar kortet i gränssnittet. I HA används ha-form med samma väljare som
// inbyggda kort; utanför HA (preview.html) faller den tillbaka på vanliga fält, så den går att prova där.
const EW_EDITOR_FIELDS = {
  house: ["entity", "title", "tab", "language", "controls"],
  heat: ["entity", "title", "language", "controls"],
  car: ["entity", "title", "car", "language", "controls"],
  economy: ["entity", "title", "period", "language"],
  battery: ["entity", "title", "language"],
  bath: ["entity", "title", "language"],
};
const EW_EDITOR_TEXT = {
  sv: { entity: "Sensor", title: "Titel (valfritt)", language: "Språk", controls: "Visa knappar", tab: "Startflik",
        car: "Bilens id (valfritt, tomt = alla bilar)", period: "Startperiod", haLang: "Home Assistants språk",
        tabNow: "Nu", tabPlan: "Plan", tabCars: "Bilar", today: "Idag", week: "7 dagar", month: "Månad" },
  en: { entity: "Sensor", title: "Title (optional)", language: "Language", controls: "Show buttons", tab: "Start tab",
        car: "Car id (optional, empty = all cars)", period: "Start period", haLang: "Home Assistant's language",
        tabNow: "Now", tabPlan: "Plan", tabCars: "Cars", today: "Today", week: "7 days", month: "Month" },
  cs: { entity: "Senzor", title: "Název (volitelné)", language: "Jazyk", controls: "Zobrazit tlačítka", tab: "Výchozí karta",
        car: "ID auta (volitelné, prázdné = všechna auta)", period: "Výchozí období", haLang: "Jazyk Home Assistanta",
        tabNow: "Teď", tabPlan: "Plán", tabCars: "Auta", today: "Dnes", week: "7 dní", month: "Měsíc" },
};
const EW_LANGS = [["sv", "Svenska"], ["en", "English"], ["cs", "Čeština"]];
const EW_EDITOR_DEFAULTS = { entity: "sensor.energywizard_kort", tab: "now", period: "today", controls: true };

// Standardvärden och tomma fält lämnas ute ur konfigurationen, så YAML:en förblir kort. type behålls alltid.
function ewCleanConfig(config) {
  const out = { ...(config || {}) };
  for (const k of Object.keys(out)) if (out[k] === "" || out[k] == null) delete out[k];
  for (const k of Object.keys(EW_EDITOR_DEFAULTS)) if (out[k] === EW_EDITOR_DEFAULTS[k]) delete out[k];
  return out;
}

function ewEditorSchema(fields, lang) {
  const t = EW_EDITOR_TEXT[lang] || EW_EDITOR_TEXT.sv;
  const sel = (options) => ({ select: { mode: "dropdown", options } });
  const byName = {
    entity: { name: "entity", selector: { entity: { domain: "sensor" } } },
    title: { name: "title", selector: { text: {} } },
    car: { name: "car", selector: { text: {} } },
    tab: { name: "tab", selector: sel([{ value: "now", label: t.tabNow }, { value: "plan", label: t.tabPlan }, { value: "cars", label: t.tabCars }]) },
    period: { name: "period", selector: sel([{ value: "today", label: t.today }, { value: "week", label: t.week }, { value: "month", label: t.month }]) },
    language: { name: "language", selector: sel([{ value: "", label: t.haLang }, ...EW_LANGS.map(([value, label]) => ({ value, label }))]) },
    controls: { name: "controls", selector: { boolean: {} } },
  };
  return fields.map((f) => byName[f]).filter(Boolean);
}

class EnergyWizardCardEditor extends HTMLElement {
  setConfig(config) { this._config = config || {}; this._render(); }
  set hass(hass) {
    this._hass = hass;
    publishCards(ewUiLang(hass, null));
    const form = this.querySelector && this.querySelector("ha-form");
    if (form) form.hass = hass;
    // HA kan sätta konfigurationen före hass: då ritades etiketterna på standardspråket och
    // måste ritas om när HA:s språk blir känt.
    if (this._config && this._lang() !== this._renderedLang) this._render();
    else if (!form && this._config) this._render();
  }
  _lang() {
    const lang = ((this._config && this._config.language) || (this._hass && (this._hass.language || (this._hass.locale && this._hass.locale.language))) || "sv").slice(0, 2);
    return EW_EDITOR_TEXT[lang] ? lang : "sv";
  }
  _data() {
    const all = { ...EW_EDITOR_DEFAULTS, language: "", title: "", car: "", ...(this._config || {}) };
    // Ogiltiga YAML-värden visas som standardvalet i väljaren i stället för tomt, och skrivs
    // rättade vid nästa ändring. sv-SE räknas som sv.
    if (!["now", "plan", "cars"].includes(all.tab)) all.tab = "now";
    if (!["today", "week", "month"].includes(all.period)) all.period = "today";
    const lang2 = String(all.language || "").slice(0, 2);
    all.language = EW_TEXT[lang2] ? lang2 : "";
    const data = {};
    for (const f of this._fields || []) data[f] = all[f];
    return data;
  }
  _changed(value) {
    const before = this._lang();
    const config = ewCleanConfig({ ...(this._config || {}), ...(value || {}) });
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
    // Språkbytet ska slå igenom på redigerarens egna etiketter direkt, inte först när
    // dialogen öppnas igen.
    if (this._lang() !== before) this._render();
  }
  _render() {
    if (!this._fields) return;
    const lang = this._lang(), t = EW_EDITOR_TEXT[lang], data = this._data();
    this._renderedLang = lang;
    if (customElements.get("ha-form")) {
      const existing = this.querySelector && this.querySelector("ha-form");
      if (existing) {
        existing.hass = this._hass;
        existing.data = data;
        existing.schema = ewEditorSchema(this._fields, lang);
        existing.computeLabel = (schema) => t[schema.name] || schema.name;
        return;
      }
      this.innerHTML = "";
      const form = document.createElement("ha-form");
      form.hass = this._hass;
      form.data = data;
      form.schema = ewEditorSchema(this._fields, lang);
      form.computeLabel = (schema) => t[schema.name] || schema.name;
      form.addEventListener("value-changed", (ev) => this._changed(ev.detail.value));
      this.appendChild(form);
      return;
    }
    // Fallback utan HA (preview.html): samma fält som vanliga inmatningar.
    const opts = { tab: [["now", t.tabNow], ["plan", t.tabPlan], ["cars", t.tabCars]],
                   period: [["today", t.today], ["week", t.week], ["month", t.month]],
                   language: [["", t.haLang], ...EW_LANGS] };
    const field = (name) => {
      if (name === "controls") return `<label class="ew-ed-row"><span>${esc(t[name])}</span><input type="checkbox" data-field="${name}" ${data[name] ? "checked" : ""}></label>`;
      if (opts[name]) return `<label class="ew-ed-row"><span>${esc(t[name])}</span><select data-field="${name}">${opts[name].map(([v, l]) => `<option value="${esc(v)}" ${v === data[name] ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
      return `<label class="ew-ed-row"><span>${esc(t[name])}</span><input type="text" data-field="${name}" value="${esc(data[name] || "")}"></label>`;
    };
    this.innerHTML = `<style>.ew-ed-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:6px 0;font-size:.9rem}
      .ew-ed-row input[type=text],.ew-ed-row select{flex:1;max-width:240px;padding:6px;font:inherit}</style>`
      + this._fields.map(field).join("");
    this.querySelectorAll("[data-field]").forEach((el) => el.addEventListener("change", () => {
      const value = {};
      this.querySelectorAll("[data-field]").forEach((x) => { value[x.dataset.field] = x.type === "checkbox" ? x.checked : x.value; });
      this._changed(value);
    }));
  }
}
if (!customElements.get("energywizard-card-editor")) customElements.define("energywizard-card-editor", EnergyWizardCardEditor);

function ewConfigElement(fields) {
  const el = document.createElement("energywizard-card-editor");
  el._fields = fields;
  return el;
}

class EnergyWizardHouseCard extends HTMLElement {
  setConfig(config) {
    this._config = { entity: "sensor.energywizard_kort", tab: "now", ...(config || {}) };
    if (!["now", "plan", "cars"].includes(this._config.tab)) this._config.tab = "now";
    this._tab = this._config.tab;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._render();
  }
  set hass(hass) {
    this._hass = hass;
    publishCards(ewUiLang(hass, null));
    const st = hass && hass.states ? hass.states[this._config.entity] : null;
    const key = (st ? st.last_updated + "|" + (st.attributes && st.attributes.ts) : "missing") + "|" + selectKey(hass);
    if (key !== this._key) { this._key = key; this._render(); }
  }
  getCardSize() { return 6; }
  static getConfigElement() { return ewConfigElement(EW_EDITOR_FIELDS.house); }
  static getStubConfig() { return { entity: "sensor.energywizard_kort" }; }

  _t() {
    const lang = (this._config.language || (this._hass && (this._hass.language || (this._hass.locale && this._hass.locale.language))) || "sv").slice(0, 2);
    return EW_TEXT[lang] || EW_TEXT.sv;
  }

  _render() {
    if (!this.shadowRoot || !this._config) return;
    const t = this._t();
    const st = this._hass && this._hass.states ? this._hass.states[this._config.entity] : null;
    let inner;
    if (!this._hass) inner = `<div class="msg">…</div>`;
    else if (!st) inner = `<div class="msg">${esc(t.missing(this._config.entity))}</div>`;
    else inner = this._card(st, t);
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${inner}</ha-card>`;
    this.shadowRoot.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => { this._tab = b.dataset.tab; this._render(); }));
    this.shadowRoot.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => { this._view = b.dataset.view; this._render(); }));
    bindSelects(this.shadowRoot, this);
  }

  _card(st, t) {
    const a = st.attributes || {};
    const unit = a.unit || "kr";
    const p = a.price || {};
    const cls = p.mode === "C" ? "cheap" : p.mode === "E" ? "dear" : "";
    const label = p.mode === "C" ? t.cheap : p.mode === "E" ? t.dear : t.unknown;
    const age = a.ts ? Math.round((Date.now() - new Date(a.ts).getTime()) / 60000) : 0;
    const stale = age > 10 ? `<div class="msg" style="padding:6px 16px 0;color:#e0443f">${esc(t.stale)}: ${esc(t.ago(age))}</div>` : "";
    const tabs = ["now", "plan", "cars"].map((k) => `<button class="tab ${this._tab === k ? "on" : ""}" data-tab="${k}">${t[k]}</button>`).join("");
    const body = this._tab === "plan" ? this._plan(a, t, unit) : this._tab === "cars" ? this._cars(a, t) : this._now(a, t);
    return `<div class="head">
        <svg class="bolt" viewBox="0 0 24 24"><path fill="#f5b301" d="M13 2 4 14h6l-1 8 9-12h-6z"/></svg>
        <span class="title">${esc(this._config.title || "EnergyWizard")}</span><span class="spacer"></span>
        <span class="chip ${cls}">${esc(fmtPrice(p.now, unit))} · ${esc(label)}</span></div>${stale}
      <div class="tabs">${tabs}</div><div class="body">${body}</div>`;
  }

  // "Nu" i appens stil (Just nu): källor till vänster, hemmet i mitten, laster som rutor till höger. Mjuka kurvor, och
  // prickarna på dem rör sig dit elen går. Rutorna har namn, värde och status.
  _now(a, t) {
    const nodes = (a.flow || []).filter((n) => n && n.k);
    const ctl = awayCtl(this._hass, this._config, t);
    if (!nodes.length) return `${ctl}<div class="msg">${esc(t.noData)}</div>`;
    const W = 360, BOXW = 136, BOXH = 66, GAP = 8, LX = 4, RX = W - BOXW - 4, cx = W / 2 - 6;
    const hub = nodes.find((n) => n.r === "hub") || { k: "hus", l: t.house, i: "🏠", w: null, on: true };
    const sun = nodes.find((n) => n.k === "sol"), grid = nodes.find((n) => n.r === "grid");
    const loads = nodes.filter((n) => n.r === "load" || (n.k !== "sol" && n.r !== "grid" && n.r !== "hub"));
    const colH = Math.max(loads.length, 2) * (BOXH + GAP) - GAP, H = colH + 8, hubY = H / 2;
    const left = [sun, grid].filter(Boolean);
    const leftPos = {}; left.forEach((n, i) => { leftPos[n.k] = (H / (left.length + 1)) * (i + 1) - BOXH / 2; });
    const boxText = (n) => {
      // Tre rader: namn, värde, status. Namnet följer nyckeln. Statusen utan watt-siffran (den står redan som värde) och kortad.
      const status = nodeStatus(n, t);
      const name = flowName(n, t), nm = name.length > 18 ? name.slice(0, 17) + "…" : name;
      return `<text class="b-l" x="10" y="18" fill="${colorOf(n.k)}">${esc(nm)}</text>
        <text class="b-w" x="10" y="42">${n.w == null ? "–" : (Math.abs(n.w) >= 1000 ? (n.w / 1000).toFixed(1) + '<tspan class="b-u"> kW</tspan>' : Math.round(n.w) + '<tspan class="b-u"> W</tspan>')}</text>
        <text class="b-s m" x="10" y="58">${esc(status)}</text>`;
    };
    const box = (n, x, y) => `<g transform="translate(${x},${y})"><rect width="${BOXW}" height="${BOXH}" rx="12" fill="${colorOf(n.k)}" fill-opacity="${n.on ? ".14" : ".05"}"
        stroke="${colorOf(n.k)}" stroke-width="${n.on ? 2 : 1}" stroke-opacity="${n.on ? 1 : .35}"/>${boxText(n)}</g>`;
    const curve = (x1, y1, x2, y2, on, color) => { const mx = (x1 + x2) / 2;
      return `<path class="flow ${on ? "" : "off"}" stroke="${color}" d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}"/>`; };
    const hubBox = 62, hx = cx - hubBox / 2 + 6;
    let lines = "", boxes = "";
    left.forEach((n) => {
      const y = leftPos[n.k], selling = n.r === "grid" && /säljer|sell|export/i.test(n.d || "");
      lines += selling ? curve(hx, hubY, LX + BOXW, y + BOXH / 2, n.on, colorOf(n.k)) : curve(LX + BOXW, y + BOXH / 2, hx, hubY, n.on, colorOf(n.k));
      boxes += box(n, LX, y);
    });
    loads.forEach((n, i) => {
      const y = i * (BOXH + GAP) + (colH - loads.length * (BOXH + GAP) + GAP) / 2;
      lines += curve(hx + hubBox, hubY, RX, y + BOXH / 2, n.on, colorOf(n.k));
      boxes += box(n, RX, y);
    });
    const hubKw = hub.w == null ? "" : (Math.abs(hub.w) >= 1000 ? (hub.w / 1000).toFixed(1) + " kW" : Math.round(hub.w) + " W");
    boxes += `<g transform="translate(${hx},${hubY - hubBox / 2})"><rect width="${hubBox}" height="${hubBox}" rx="16" fill="${colorOf("hus")}" fill-opacity=".14" stroke="${colorOf("hus")}" stroke-width="2"/>
      <path d="M${hubBox / 2 - 15},${hubBox / 2 + 1} L${hubBox / 2},${hubBox / 2 - 14} L${hubBox / 2 + 15},${hubBox / 2 + 1} M${hubBox / 2 - 10},${hubBox / 2 - 3} V${hubBox / 2 + 13} H${hubBox / 2 + 10} V${hubBox / 2 - 3}" fill="none" stroke="${colorOf("hus")}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/></g>
      <text class="b-w" x="${hx + hubBox / 2}" y="${hubY + hubBox / 2 + 18}" text-anchor="middle" font-size="13">${esc(hubKw)}</text>`;
    const reasons = Object.values(a.why || {}).filter(Boolean);
    const why = reasons.length ? `<div class="why"><b>${esc(t.why)}:</b> ${esc([...new Set(reasons)][0])}</div>` : "";
    return `${ctl}<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t.ariaFlow)}">${lines}${boxes}</svg>${why}`;
  }

  // Planlockan i appens stil: ett streck per kvart runt en urtavla, längden efter priset. Bilen som laddar får egen färg,
  // solprognosen en mjuk krans utanför. I mitten klockan nu, priset och läget.
  _clock(a, t, unit) {
    const slots = (a.slots || []).filter((s) => s && s[1] != null);
    if (!slots.length) return `<div class="msg">${esc(t.noData)}</div>`;
    const C = 200, R0 = 118, R1 = 154, now = Math.floor(Date.now() / 1000);
    const first = Math.max(slots.findIndex((s, i) => s[0] + 900 > now || i === slots.length - 1), 0);
    const rows = slots.slice(first, first + 96);
    const prices = rows.map((r) => r[1]), lo = Math.min(...prices), hi = Math.max(...prices), span = Math.max(hi - lo, 1e-6);
    const sunMax = Math.max(1, ...rows.map((r) => r[4] || 0));
    const ang = (epoch) => { const d = new Date(epoch * 1000); return ((d.getHours() + d.getMinutes() / 60) / 24) * 2 * Math.PI - Math.PI / 2; };
    const pt = (an, r) => [C + r * Math.cos(an), C + r * Math.sin(an)], f1 = (n) => n.toFixed(1);
    let svg = `<svg viewBox="0 0 400 400" role="img" aria-label="${esc(t.ariaPlan)}">`;
    const runs = []; let cur = [];
    rows.forEach((r) => { const w = r[4] || 0; if (w > sunMax * 0.04) cur.push([ang(r[0]), 3 + 15 * (w / sunMax)]); else if (cur.length) { runs.push(cur); cur = []; } });
    if (cur.length) runs.push(cur);
    runs.forEach((run) => { if (run.length < 2) return;
      const outer = run.map(([an, h]) => pt(an, R1 + 8 + h)), inner = run.slice().reverse().map(([an]) => pt(an, R1 + 7));
      svg += `<path d="M${outer.map((p) => p.map(f1).join(" ")).join(" L")} L${inner.map((p) => p.map(f1).join(" ")).join(" L")} Z" fill="#facc15" opacity=".16"/>`
        + `<path d="M${outer.map((p) => p.map(f1).join(" ")).join(" L")}" fill="none" stroke="#facc15" stroke-width="1" stroke-dasharray="1.5 3" opacity=".85"/>`; });
    svg += `<circle cx="${C}" cy="${C}" r="${R0 - 20}" fill="none" stroke="currentColor" stroke-opacity=".07"/>`;
    rows.forEach((r) => {
      const an = ang(r[0]), len = 5 + (R1 - R0 - 5) * ((r[1] - lo) / span), [x1, y1] = pt(an, R0), [x2, y2] = pt(an, R0 + len), ev = r[5] > 0.05;
      const col = ev ? "#a78bfa" : r[3] === "C" ? "#3fb68b" : r[3] === "E" ? "#e0675e" : "currentColor";
      svg += `<line x1="${f1(x1)}" y1="${f1(y1)}" x2="${f1(x2)}" y2="${f1(y2)}" stroke="${col}" stroke-width="${ev ? 2.8 : 2.1}" stroke-linecap="round" opacity="${ev ? 1 : .55}"/>`; });
    for (let h = 0; h < 24; h++) { const an = (h / 24) * 2 * Math.PI - Math.PI / 2;
      if (h % 6 === 0) { const [x, y] = pt(an, R0 - 14); svg += `<text class="m" x="${f1(x)}" y="${f1(y + 3.4)}" text-anchor="middle" font-size="10" letter-spacing="1.5">${String(h).padStart(2, "0")}</text>`; }
      else { const [x, y] = pt(an, R0 - 12); svg += `<circle cx="${f1(x)}" cy="${f1(y)}" r="1" fill="currentColor" opacity=".3"/>`; } }
    const aN = ang(rows[0][0]), [hx, hy] = pt(aN, R1 + 4), [ix, iy] = pt(aN, R0 - 24);
    svg += `<line x1="${f1(ix)}" y1="${f1(iy)}" x2="${f1(hx)}" y2="${f1(hy)}" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><circle cx="${f1(hx)}" cy="${f1(hy)}" r="4" fill="currentColor"/>`;
    const mode = a.price && a.price.mode, label = mode === "C" ? t.cheap : mode === "E" ? t.dear : t.unknown;
    const d0 = new Date(), clock = String(d0.getHours()).padStart(2, "0") + ":" + String(d0.getMinutes()).padStart(2, "0");
    svg += `<text class="m" x="${C}" y="${C - 34}" text-anchor="middle" font-size="11" letter-spacing="2">${esc(t.now.toUpperCase())}</text>
      <text x="${C}" y="${C + 14}" text-anchor="middle" font-size="46" font-weight="300">${clock}</text>
      <text class="m" x="${C}" y="${C + 38}" text-anchor="middle" font-size="12" letter-spacing="1.2">${esc((a.price && a.price.now != null ? a.price.now.toFixed(2).replace(".", ",") : "–") + " " + unit.toUpperCase() + "/KWH")}</text>
      <text x="${C}" y="${C + 58}" text-anchor="middle" font-size="12" font-weight="600" letter-spacing="1.2" fill="${mode === "C" ? "#3fb68b" : mode === "E" ? "#e0675e" : "currentColor"}">${esc(label.toUpperCase())}</text></svg>`;
    const cheap = rows.reduce((m, r) => (r[1] < m[1] ? r : m), rows[0]), dear = rows.reduce((m, r) => (r[1] > m[1] ? r : m), rows[0]);
    const legend = `<div class="legend"><span><i style="background:#3fb68b"></i>${esc(t.cheap)}</span><span><i style="background:#e0675e"></i>${esc(t.dear)}</span>`
      + `${rows.some((r) => r[5] > 0.05) ? `<span><i style="background:#a78bfa"></i>${esc(t.charging)}</span>` : ""}${sunMax > 50 ? `<span><i style="background:#facc15"></i>${esc(t.sun)}</span>` : ""}</div>`;
    return `${svg}${legend}<div class="why">${esc(t.cheapest)}: <b>${esc(hhmm(cheap[0]))}</b> ${esc(fmtPrice(cheap[1], unit))} · ${esc(t.dearest)}: <b>${esc(hhmm(dear[0]))}</b> ${esc(fmtPrice(dear[1], unit))}</div>`;
  }

  _plan(a, t, unit) {
    const v = this._view || "clock";
    const toggle = `<div class="seg"><button data-view="clock" class="${v === "clock" ? "on" : ""}">${esc(t.clock)}</button><button data-view="sky" class="${v === "sky" ? "on" : ""}">${esc(t.skyline)}</button></div>`;
    return toggle + (v === "sky" ? this._skyline(a, t, unit) : this._clock(a, t, unit));
  }

  // Priset kvart för kvart, med planen: grönt = billigt, rött = dyrt, gult = sol, orange = bilen laddar.
  _skyline(a, t, unit) {
    const slots = (a.slots || []).filter((s) => s && s[1] != null);
    if (!slots.length) return `<div class="msg">${esc(t.noData)}</div>`;
    const W = 360, H = 200, L = 30, R = 6, T = 10, B = 24, w = W - L - R, h = H - T - B;
    const now = Math.floor(Date.now() / 1000);
    const first = slots.findIndex((s, i) => s[0] + 900 > now || i === slots.length - 1);
    const rows = slots.slice(Math.max(first, 0), Math.max(first, 0) + 96);
    const max = Math.max(...rows.map((r) => r[1]), 0.5) * 1.08, bw = w / rows.length;
    const y = (v) => T + h - (Math.max(v, 0) / max) * h;
    const sunMax = Math.max(...rows.map((r) => r[4] || 0), 1);
    let bars = "", sun = "", ev = "", lab = "";
    rows.forEach((r, i) => {
      const x = L + i * bw, c = r[3] === "C" ? "#2ec4a6" : r[3] === "E" ? "#ef5350" : "#9aa0a6";
      bars += `<rect x="${x.toFixed(1)}" y="${y(r[1]).toFixed(1)}" width="${Math.max(bw - 0.6, 0.6).toFixed(1)}" height="${(T + h - y(r[1])).toFixed(1)}" fill="${c}" fill-opacity=".85"/>`;
      if (r[5] > 0) ev += `<rect x="${x.toFixed(1)}" y="${T + h + 3}" width="${Math.max(bw - 0.6, 0.6).toFixed(1)}" height="4" fill="#ff9f1a"/>`;
    });
    if (sunMax > 50) {
      const pts = rows.map((r, i) => `${(L + (i + 0.5) * bw).toFixed(1)},${(T + h - ((r[4] || 0) / sunMax) * h * 0.55).toFixed(1)}`);
      sun = `<polyline points="${pts.join(" ")}" fill="none" stroke="#f5b301" stroke-width="2" stroke-linejoin="round"/>`;
    }
    const top = max / 1.08, step = [0.25, 0.5, 1, 2, 5, 10].find((x) => top / x <= 4) || 10;
    const ticks = []; for (let v = 0; v <= top + 1e-6; v += step) ticks.push(v);
    ticks.forEach((v) => { lab += `<line x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="currentColor" stroke-opacity=".12"/><text class="m" x="${L - 4}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end" font-size="9">${Number.isInteger(v) ? v : v.toFixed(2).replace(/0$/, "")}</text>`; });
    rows.forEach((r, i) => { const m = new Date(r[0] * 1000).getMinutes(), hr = new Date(r[0] * 1000).getHours(); if (m === 0 && hr % 6 === 0) lab += `<text class="m" x="${(L + i * bw).toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="9">${String(hr).padStart(2, "0")}:00</text>`; });
    const cheap = rows.reduce((m, r) => (r[1] < m[1] ? r : m), rows[0]), dear = rows.reduce((m, r) => (r[1] > m[1] ? r : m), rows[0]);
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t.ariaPricePlan)}">${lab}${bars}${sun}${ev}
        <line x1="${L}" x2="${L}" y1="${T}" y2="${T + h}" stroke="var(--primary-text-color)" stroke-width="2"/></svg>
      <div class="legend"><span><i style="background:#2ec4a6"></i>${esc(t.cheap)}</span><span><i style="background:#ef5350"></i>${esc(t.dear)}</span>
        <span><i style="background:#f5b301"></i>${esc(t.sun)}</span><span><i style="background:#ff9f1a"></i>${esc(t.charging)}</span></div>
      <div class="why">${esc(t.cheapest)}: <b>${esc(hhmm(cheap[0]))}</b> ${esc(fmtPrice(cheap[1], unit))} · ${esc(t.dearest)}: <b>${esc(hhmm(dear[0]))}</b> ${esc(fmtPrice(dear[1], unit))}</div>`;
  }

  _cars(a, t) {
    const cars = (a.flow || []).filter((n) => n && String(n.k).startsWith("ev_"));
    if (!cars.length) return `<div class="msg">${esc(t.noCars)}</div>`;
    return cars.map((c) => { const m = /(\d{1,3})\s?%/.exec(c.d || ""), soc = m ? Math.min(100, +m[1]) : null;
      const bar = soc == null ? "" : `<div class="soc"><div style="width:${soc}%;background:${c.on ? "#2ec4a6" : "#9aa0a6"}"></div></div>`;
      const detail = t === EW_TEXT.sv ? (c.d || "") : nodeStatus(c, t);
      return `<div class="row"><span class="dot ${c.on ? "on" : ""}"></span><div style="flex:1;min-width:0">
        <div class="n">${esc(c.i || "🚗")} ${esc(flowName(c, t))}</div><div class="d">${esc(detail)}</div>${bar}
        ${a.why && a.why[c.k] ? `<div class="d" style="margin-top:2px">${esc(a.why[c.k])}</div>` : ""}</div>
        <div class="n">${c.w == null ? "" : esc(kw(c.w))}</div></div>`; }).join("");
  }
}


// Gemensam bas för korten: läser sensorn, ritar om vid ny data och visar tydliga fel i stället för ett tomt kort.
class EnergyWizardBase extends HTMLElement {
  setConfig(config) {
    this._config = { entity: "sensor.energywizard_kort", ...(config || {}) };
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._render();
  }
  set hass(hass) {
    this._hass = hass;
    publishCards(ewUiLang(hass, null));
    const st = hass && hass.states ? hass.states[this._config.entity] : null;
    const key = (st ? st.last_updated + "|" + (st.attributes && st.attributes.ts) : "missing") + "|" + selectKey(hass);
    if (key !== this._key) { this._key = key; this._render(); }
  }
  getCardSize() { return 5; }
  static getConfigElement() { return ewConfigElement(this.EDITOR_FIELDS || EW_EDITOR_FIELDS.battery); }
  _t() {
    const lang = (this._config.language || (this._hass && (this._hass.language || (this._hass.locale && this._hass.locale.language))) || "sv").slice(0, 2);
    return EW_TEXT[lang] || EW_TEXT.sv;
  }
  _render() {
    if (!this.shadowRoot || !this._config) return;
    const t = this._t(), st = this._hass && this._hass.states ? this._hass.states[this._config.entity] : null;
    let inner;
    if (!this._hass) inner = `<div class="msg">…</div>`;
    else if (!st) inner = `<div class="msg">${esc(t.missing(this._config.entity))}</div>`;
    else {
      const a = st.attributes || {}, p = a.price || {}, unit = a.unit || "kr";
      const cls = p.mode === "C" ? "cheap" : p.mode === "E" ? "dear" : "";
      const label = p.mode === "C" ? t.cheap : p.mode === "E" ? t.dear : t.unknown;
      const age = a.ts ? Math.round((Date.now() - new Date(a.ts).getTime()) / 60000) : 0;
      const stale = age > 10 ? `<div class="msg" style="padding:6px 16px 0;color:#e0443f">${esc(t.stale)}: ${esc(t.ago(age))}</div>` : "";
      inner = `<div class="head"><svg class="bolt" viewBox="0 0 24 24"><path fill="#f5b301" d="M13 2 4 14h6l-1 8 9-12h-6z"/></svg>
        <span class="title">${esc(this._config.title || this._title(t))}</span><span class="spacer"></span>
        <span class="chip ${cls}">${esc(fmtPrice(p.now, unit))} · ${esc(label)}</span></div>${stale}<div class="body">${this._body(a, t, unit)}</div>`;
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${inner}</ha-card>`;
    // Knappar som styr EnergyWizard går via en väljare (select) i HA; kortet anropar bara HA:s tjänst.
    bindSelects(this.shadowRoot, this);
    this.shadowRoot.querySelectorAll("button[data-period]").forEach((b) => b.addEventListener("click", () => {
      if (this._period === b.dataset.period) return;
      this._picked = true;
      this._period = b.dataset.period;
      this._render();
    }));
  }
}

// Ett pass-streck per kvart över kommande dygn: pris som staplar, planerade pass som fält, "nu" som linje.
function priceStrip(slots, wins, unit, t, H = 120) {
  const rows = slots.filter((s) => s && s[1] != null), now = Math.floor(Date.now() / 1000);
  if (!rows.length) return "";
  const first = Math.max(rows.findIndex((s, i) => s[0] + 900 > now || i === rows.length - 1), 0), r = rows.slice(first, first + 96);
  const W = 360, L = 26, Rr = 6, T = 8, B = 20, w = W - L - Rr, h = H - T - B, max = Math.max(...r.map((x) => x[1]), 0.5) * 1.08, bw = w / r.length;
  const y = (v) => T + h - (Math.max(v, 0) / max) * h, t0 = r[0][0], t1 = r[r.length - 1][0] + 900, xOf = (e) => L + ((e - t0) / (t1 - t0)) * w;
  let g = "";
  (wins || []).forEach(([a, b]) => { if (b > t0 && a < t1) g += `<rect x="${xOf(Math.max(a, t0)).toFixed(1)}" y="${T}" width="${(xOf(Math.min(b, t1)) - xOf(Math.max(a, t0))).toFixed(1)}" height="${h}" fill="#a78bfa" fill-opacity=".28"/>`; });
  r.forEach((x, i) => { const c = x[3] === "C" ? "#3fb68b" : x[3] === "E" ? "#e0675e" : "#9aa0a6";
    g += `<rect x="${(L + i * bw).toFixed(1)}" y="${y(x[1]).toFixed(1)}" width="${Math.max(bw - 0.6, 0.6).toFixed(1)}" height="${(T + h - y(x[1])).toFixed(1)}" fill="${c}" fill-opacity=".8"/>`; });
  const top = max / 1.08, step = [0.25, 0.5, 1, 2, 5, 10].find((q) => top / q <= 3) || 10;
  for (let v = 0; v <= top + 1e-6; v += step) g += `<line x1="${L}" x2="${W - Rr}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="currentColor" stroke-opacity=".1"/><text class="m" x="${L - 4}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end" font-size="9">${Number.isInteger(v) ? v : v.toFixed(2).replace(/0$/, "")}</text>`;
  r.forEach((x, i) => { const d = new Date(x[0] * 1000); if (d.getMinutes() === 0 && d.getHours() % 6 === 0) g += `<text class="m" x="${(L + i * bw).toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="9">${String(d.getHours()).padStart(2, "0")}:00</text>`; });
  g += `<line x1="${L}" x2="${L}" y1="${T}" y2="${T + h}" stroke="var(--primary-text-color)" stroke-width="2"/>`;
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t.ariaPrice)}">${g}</svg>`;
}

// Värme: termostatratt (inomhus, bandet mellan golv och tak) och dygnets billiga/dyra pass.
// Med MQTT visar kortet Auto, Varm och Sänkt från select.energywizard_heat_mode, sommarstrategin från
// select.energywizard_summer_strategy och Hemma och Borta från select.energywizard_away_mode (#557).
// Utan väljarna läser det bara.
class EnergyWizardHeatCard extends EnergyWizardBase {
  static getStubConfig() { return { entity: "sensor.energywizard_kort" }; }
  _title(t) { return t.heat; }
  _body(a, t, unit) {
    const ctl = awayCtl(this._hass, this._config, t);
    const h = a.heat;
    if (!h || h.indoor == null) return `${ctl}<div class="msg">${esc(t.noHeat)}</div>`;
    const lo = Math.min(15, (h.floor == null ? 15 : h.floor) - 2), hi = Math.max(25, (h.max == null ? 25 : h.max) + 2);
    const A0 = 135, SW = 270, cx = 150, cy = 140, R = 104;
    const ang = (v) => A0 + SW * ((Math.min(Math.max(v, lo), hi) - lo) / (hi - lo));
    const xy = (deg, r) => [cx + r * Math.cos((deg * Math.PI) / 180), cy + r * Math.sin((deg * Math.PI) / 180)];
    const arc = (v0, v1, r) => { const [x0, y0] = xy(ang(v0), r), [x1, y1] = xy(ang(v1), r), big = ang(v1) - ang(v0) > 180 ? 1 : 0;
      return `M${x0.toFixed(1)},${y0.toFixed(1)} A${r},${r} 0 ${big} 1 ${x1.toFixed(1)},${y1.toFixed(1)}`; };
    const f1 = (n) => (n == null ? "–" : n.toFixed(1).replace(".", ","));
    const hasBand = h.floor != null && h.max != null && h.max > h.floor;
    const [kx, ky] = xy(ang(h.indoor), R);
    const col = h.mode === "C" ? "#3fb68b" : h.mode === "E" ? "#ef5350" : "#ff9f1a";
    let g = `<path d="${arc(lo, hi, R)}" fill="none" stroke="currentColor" stroke-opacity=".12" stroke-width="16" stroke-linecap="round"/>`;
    if (hasBand) g += `<path d="${arc(h.floor, h.max, R)}" fill="none" stroke="#3fb68b" stroke-opacity=".28" stroke-width="16"/>`;
    g += `<path d="${arc(lo, Math.max(h.indoor, lo + 0.01), R)}" fill="none" stroke="${col}" stroke-width="8" stroke-linecap="round"/>`
      + `<circle cx="${kx.toFixed(1)}" cy="${ky.toFixed(1)}" r="9" fill="var(--card-background-color, #1c1c1c)" stroke="var(--primary-text-color)" stroke-width="3"/>`;
    if (h.setpoint != null) { const [sx, sy] = xy(ang(h.setpoint), R + 14); g += `<circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="3" fill="var(--primary-text-color)" opacity=".6"/>`; }
    g += `<text x="${cx}" y="${cy + 12}" text-anchor="middle" font-size="46" font-weight="300">${f1(h.indoor)}°</text>`
      + `<text class="m" x="${cx}" y="${cy + 38}" text-anchor="middle" font-size="12">${hasBand ? esc(t.within) + " " + f1(h.floor) + "–" + f1(h.max) + " °C" : ""}</text>`;
    const dial = `<svg viewBox="0 0 300 250" role="img" aria-label="${esc(t.heat)}">${g}</svg>`;
    const sel = this._hass && this._hass.states ? this._hass.states["select.energywizard_heat_mode"] : null;
    const heatCtl = selectCtl(this._hass, this._config, "select.energywizard_heat_mode", t.heatModes,
      (sel && sel.attributes && sel.attributes.blocked && t.heatWhy && t.heatWhy[sel.attributes.blocked]) || t.heatHint);
    const summerCtl = selectCtl(this._hass, this._config, "select.energywizard_summer_strategy", t.summerModes,
      `${t.summer}: ${t.summerHint}`);
    const facts = [h.outdoor != null ? `${esc(t.outdoor)} ${f1(h.outdoor)} °C` : "", h.setpoint != null ? `${esc(t.setpoint)} ${f1(h.setpoint)} °C` : "",
      h.cop ? `COP ${f1(h.cop)}` : ""].filter(Boolean).join(" · ");
    const water = h.water != null ? `<div class="row"><span class="dot ${h.water >= (h.water_set || 99) - 3 ? "on" : ""}"></span><div style="flex:1"><div class="n">💧 ${esc(t.water)}</div></div><div class="n">${h.water} °C${h.water_set ? ` <span class="d">/ ${h.water_set}</span>` : ""}</div></div>` : "";
    // Kommande pass: var läget byter
    const now = Math.floor(Date.now() / 1000), rows = (a.slots || []).filter((s) => s && s[3]);
    const cur = rows.find((s) => s[0] + 900 > now) || rows[0];
    let nextTxt = "";
    if (cur) { const sw = rows.find((s) => s[0] > cur[0] && s[3] !== cur[3]);
      if (sw) nextTxt = (cur[3] === "E" ? t.dearUntil : t.cheapUntil)(hhmm(sw[0])) + ", " + (cur[3] === "E" ? t.thenCheap : t.thenDear); }
    const strip = priceStrip(a.slots || [], [], unit, t, 110);
    return `${dial}${heatCtl}${summerCtl}${ctl}<div class="why" style="text-align:center">${facts}</div>${water}${strip}${nextTxt ? `<div class="why">${esc(nextTxt)}</div>` : ""}`;
  }
}

// Bil: per bil laddnivå, status och planerade pass över elpriset. config.car = bilens id (valfritt, annars alla bilar).
class EnergyWizardCarCard extends EnergyWizardBase {
  static getStubConfig() { return { entity: "sensor.energywizard_kort" }; }
  _title(t) { return t.cars; }
  _body(a, t, unit) {
    let cars = a.cars || [];
    if (this._config.car) cars = cars.filter((c) => c.id === this._config.car);
    if (!cars.length) return `<div class="msg">${esc(t.noCars)}</div>`;
    return cars.map((c) => {
      const soc = c.soc, status = c.on ? `${esc(t.charging)} ${c.w ? esc(kw(c.w)) : ""}` : esc(t.notCharging);
      const bar = soc == null ? "" : `<div class="soc"><div style="width:${soc}%;background:${c.on ? "#2ec4a6" : "#9aa0a6"}"></div></div>`;
      const wins = (c.win || []).map(([x, y, k]) => `${hhmm(x)}–${hhmm(y)} · ${k.toFixed(1).replace(".", ",")} kW`);
      const planned = wins.length ? `<div class="why"><b>${esc(t.plannedAt)}:</b> ${esc(wins.slice(0, 3).join("  ·  "))}${wins.length > 3 ? " …" : ""}</div>` : `<div class="why">${esc(t.noPlan)}</div>`;
      const reason = a.why && a.why["ev_" + c.id] ? `<div class="why">${esc(a.why["ev_" + c.id])}</div>` : "";
      const sel = this._hass && this._hass.states ? this._hass.states[`select.energywizard_ev_${c.id}_mode`] : null;
      const ctl = sel && sel.attributes && Array.isArray(sel.attributes.options) && this._config.controls !== false
        ? `<div class="seg" style="justify-content:flex-start;padding:8px 0 2px">${sel.attributes.options.map((o) => `<button class="${o === sel.state ? "on" : ""}" data-select="select.energywizard_ev_${esc(c.id)}_mode" data-option="${esc(o)}">${esc((t.modes && t.modes[o]) || o)}</button>`).join("")}</div>
           ${cars.indexOf(c) === 0 ? `<div class="why" style="margin-top:2px">${esc(t.modeHint)}</div>` : ""}` : "";
      return `<div style="padding:6px 4px 14px"><div class="row" style="border:0;padding:4px 0"><span class="dot ${c.on ? "on" : ""}"></span>
          <div style="flex:1;min-width:0"><div class="n">🚗 ${esc(c.name || c.id)}</div><div class="d">${status}</div></div>
          <div class="n" style="font-size:1.6rem;font-weight:300">${soc == null ? "–" : soc + " %"}</div></div>${bar}
        ${ctl}${priceStrip(a.slots || [], c.win, unit, t, 110)}${planned}${reason}</div>`;
    }).join("");
  }
}

// Ekonomi: köpt och såld el idag/7 dagar/månad, sparat genom tajmning och mot självförbrukning (#558).
class EnergyWizardEconomyCard extends EnergyWizardBase {
  setConfig(config) {
    const allowed = { today: 1, week: 1, month: 1 };
    if (!this._picked) {
      const want = config && config.period;
      this._period = allowed[want] ? want : "today";
    }
    EnergyWizardBase.prototype.setConfig.call(this, config);
  }
  static getStubConfig() { return { entity: "sensor.energywizard_kort" }; }
  _title(t) { return t.economy; }
  _body(a, t, unit) {
    const eco = a.eco;
    if (!eco) return `<div class="msg">${esc(t.noEco)}</div>`;
    const key = this._period === "week" || this._period === "month" ? this._period : "today";
    const p = eco[key] || {};
    const kr = (v, signed) => {
      if (v == null || Number.isNaN(Number(v))) return "–";
      const n = Number(v);
      const digits = Math.abs(n) >= 100 ? 0 : 2;
      const body = Math.abs(n).toFixed(digits).replace(".", ",");
      const sign = n < 0 ? "−" : signed && n > 0 ? "+" : "";
      return sign + body + " " + unit;
    };
    const kwh = (v) => (v == null ? "" : Number(v).toFixed(1).replace(".", ",") + " kWh");
    const avg = (v, label) => (v == null ? "" : esc(label) + " " + Number(v).toFixed(2).replace(".", ",") + " " + esc(unit) + "/kWh");
    const sub = (bits) => bits.filter(Boolean).join(" · ");
    const chip = (id, label) => `<button class="${id === key ? "on" : ""}" data-period="${id}">${esc(label)}</button>`;
    const row = (name, value, detail, color) => `<div class="row"><div style="flex:1;min-width:0"><div class="n">${esc(name)}</div>${detail ? `<div class="d">${detail}</div>` : ""}</div><div class="n" style="${color || ""}">${value}</div></div>`;
    const tone = (v) => (v == null ? "" : v >= 0 ? "color:#1fa88c" : "color:#e0443f");
    const bought = sub([kwh(p.buy_kwh), avg(p.buy_avg, t.avgFees)]);
    const sold = sub([kwh(p.sell_kwh), avg(p.sell_avg, t.avgSold)]);
    const pct = p.pct == null ? "" : esc(t.cheaper(Math.round(p.pct)));
    let html = `<div class="seg" style="justify-content:flex-start;padding:2px 4px 8px">${chip("today", t.today)}${chip("week", t.week)}${chip("month", t.month)}</div>`;
    html += row(t.bought, esc(kr(p.buy)), bought);
    html += row(t.sold, esc(kr(p.sell)), sold);
    html += row(t.net, esc(kr(p.net)), esc(t.netHint));
    if (p.support) {
      const sum = (p.saved || 0) + p.support;
      const parts = [];
      if (p.saved != null) parts.push(esc(kr(p.saved, true)) + " " + esc(t.timingShort));
      parts.push(esc(kr(p.support, true)) + " " + esc(t.supportEstimate));
      html += row(t.savedWithSupport, esc(kr(sum, true)), parts.join(" · "), tone(sum));
    } else html += row(t.savedTiming, esc(kr(p.saved, true)), pct, tone(p.saved));
    if (p.bat != null) html += row(t.savedBat, esc(kr(p.bat, true)), "", tone(p.bat));
    return html + `<div class="why">${esc(t.ecoNote)}</div>`;
  }
}

// Sol och batteri: produktion nu, prognos idag/imorgon, laddnivå och om planen laddar, sparar, laddar ur eller säljer (#558).
class EnergyWizardBatteryCard extends EnergyWizardBase {
  static getStubConfig() { return { entity: "sensor.energywizard_kort" }; }
  _title(t) { return t.solarBattery; }
  _body(a, t) {
    const sun = a.solar, bat = a.batt;
    if (!sun && !bat) return `<div class="msg">${esc(t.noPlant)}</div>`;
    const f1 = (n) => (n == null ? "–" : Number(n).toFixed(1).replace(".", ","));
    const planTxt = (b) => {
      if (b.plan && t.batPlan && t.batPlan[b.plan]) return t.batPlan[b.plan];
      if (b.w > 30) return t.batPlan.charge;
      if (b.w < -30) return t.batPlan.discharge;
      if (b.w == null) return t.noBatPlan;
      return t.batPlan.idle;
    };
    let html = "";
    if (sun) {
      const on = sun.w > 50;
      html += `<div class="row"><span class="dot ${on ? "on" : ""}"></span><div style="flex:1"><div class="n">☀️ ${esc(t.sunNow)}</div>
        <div class="d">${esc(t.forecastToday)} ${f1(sun.today_kwh)} kWh · ${esc(t.forecastTomorrow)} ${f1(sun.tomorrow_kwh)} kWh</div></div>
        <div class="n">${sun.w == null ? "–" : esc(kw(sun.w))}</div></div>`;
    }
    if (bat) {
      const soc = bat.soc;
      const bar = soc == null ? "" : `<div class="soc"><div style="width:${Math.max(0, Math.min(100, soc))}%;background:#2ec4a6"></div></div>`;
      const extra = bat.plan_kw == null || Math.abs(bat.plan_kw) < 0.05 ? "" : ` · ${f1(Math.abs(bat.plan_kw))} kW`;
      const moving = bat.w != null && Math.abs(bat.w) > 30;
      html += `<div class="row" style="align-items:flex-start"><span class="dot ${moving ? "on" : ""}"></span>
        <div style="flex:1;min-width:0"><div class="n">🔋 ${esc(t.batteryName)}</div><div class="d">${esc(planTxt(bat))}${extra}</div>${bar}</div>
        <div class="n" style="font-size:1.6rem;font-weight:300">${soc == null ? "–" : soc + " %"}</div></div>`;
      if (bat.w != null) html += `<div class="why">${esc(t.powerNow)} ${esc(kw(bat.w))}</div>`;
    }
    return html + `<div class="why">${esc(t.forecastNote)}</div>`;
  }
}

class EnergyWizardBathCard extends EnergyWizardBase {
  static getStubConfig() { return { entity: "sensor.energywizard_kort" }; }
  _title(t) { return t.bathTitle; }
  _when(iso, t) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const hh = String(d.getHours()).padStart(2, "0"), mm = String(d.getMinutes()).padStart(2, "0");
    const day = t.days[(d.getDay() + 6) % 7];
    return day + " " + hh + ":" + mm;
  }
  _body(a, t) {
    const b = a.bath;
    if (!b) return `<div class="msg">${esc(t.noBath)}</div>`;
    const temp = (v, set) => (v == null ? "" : v + " °C" + (set == null ? "" : " / " + set));
    const row = (name, value, detail) => value ? `<div class="row"><div style="flex:1;min-width:0"><div class="n">${esc(name)}</div>${detail ? `<div class="d">${esc(detail)}</div>` : ""}</div><div class="n">${esc(value)}</div></div>` : "";
    const heat = { now: t.heatNow, before: t.heatBefore, later: t.heatLater }[b.heat] || "";
    let html = row("💧 " + t.water, temp(b.water, b.water_set));
    html += row("🛁 " + t.spa, temp(b.spa, b.spa_set));
    html += row(t.nextBath, this._when(b.next, t));
    html += row(t.bathingUntil, this._when(b.until, t));
    return html + (heat ? `<div class="why">${esc(heat)}</div>` : "");
  }
}

EnergyWizardHeatCard.EDITOR_FIELDS = EW_EDITOR_FIELDS.heat;
EnergyWizardCarCard.EDITOR_FIELDS = EW_EDITOR_FIELDS.car;
EnergyWizardEconomyCard.EDITOR_FIELDS = EW_EDITOR_FIELDS.economy;
EnergyWizardBatteryCard.EDITOR_FIELDS = EW_EDITOR_FIELDS.battery;
EnergyWizardBathCard.EDITOR_FIELDS = EW_EDITOR_FIELDS.bath;

if (!customElements.get("energywizard-house-card")) customElements.define("energywizard-house-card", EnergyWizardHouseCard);
if (!customElements.get("energywizard-economy-card")) customElements.define("energywizard-economy-card", EnergyWizardEconomyCard);
if (!customElements.get("energywizard-bath-card")) customElements.define("energywizard-bath-card", EnergyWizardBathCard);
if (!customElements.get("energywizard-heat-card")) customElements.define("energywizard-heat-card", EnergyWizardHeatCard);
if (!customElements.get("energywizard-car-card")) customElements.define("energywizard-car-card", EnergyWizardCarCard);
if (!customElements.get("energywizard-battery-card")) customElements.define("energywizard-battery-card", EnergyWizardBatteryCard);
function ewPickLang(raw) {
  const lang = String(raw || "").slice(0, 2);
  return EW_TEXT[lang] ? lang : "";
}
function ewStoredLang() {
  try {
    const html = typeof document !== "undefined" && document.documentElement && document.documentElement.lang;
    const fromHtml = ewPickLang(html);
    if (fromHtml) return fromHtml;
  } catch (e) {}
  try {
    const saved = localStorage.getItem("selectedLanguage");
    const fromStore = ewPickLang(saved);
    if (fromStore) return fromStore;
  } catch (e) {}
  return "";
}
function ewUiLang(hass, config) {
  return ewPickLang(config && config.language) || ewPickLang(hass && (hass.language || (hass.locale && hass.locale.language))) || ewStoredLang() || "sv";
}
const EW_CARDS = {
  sv: [
    ["energywizard-house-card", "EnergyWizard: Hemmet", "Energiflöde, elpris med plan och bilar. Läser sensor.energywizard_kort."],
    ["energywizard-heat-card", "EnergyWizard: Värme", "Termostatratt med inomhustemperatur och band, varmvatten och dygnets billiga och dyra pass."],
    ["energywizard-car-card", "EnergyWizard: Bil", "Laddnivå, status och planerade laddpass över elpriset, per bil."],
    ["energywizard-economy-card", "EnergyWizard: Ekonomi", "Köpt och såld el idag, 7 dagar och månad, med snittpris, sparat genom tajmning och mot självförbrukning."],
    ["energywizard-battery-card", "EnergyWizard: Sol och batteri", "Solproduktion nu och prognos, batteriets laddnivå och om planen laddar, sparar eller laddar ur."],
    ["energywizard-bath-card", "EnergyWizard: Varmvatten och spabad", "Tank- och badtemperatur, nästa badtid och om uppvärmningen är planerad."],
  ],
  en: [
    ["energywizard-house-card", "EnergyWizard: House", "Energy flow, electricity price with the plan, and cars. Reads sensor.energywizard_kort."],
    ["energywizard-heat-card", "EnergyWizard: Heating", "Thermostat dial with indoor temperature and band, hot water, and the day's cheap and expensive periods."],
    ["energywizard-car-card", "EnergyWizard: Car", "Charge level, status and planned charging sessions over the electricity price, per car."],
    ["energywizard-economy-card", "EnergyWizard: Economy", "Electricity bought and sold today, over 7 days and this month, with average price, saved by timing and versus self-consumption."],
    ["energywizard-battery-card", "EnergyWizard: Solar and battery", "Solar production now and the forecast, the battery's charge level, and whether the plan is charging, saving or discharging."],
    ["energywizard-bath-card", "EnergyWizard: Hot water and spa", "Tank and bath temperature, the next bath, and whether heating is planned."],
  ],
  cs: [
    ["energywizard-house-card", "EnergyWizard: Dům", "Tok energie, cena elektřiny s plánem a auta. Čte sensor.energywizard_kort."],
    ["energywizard-heat-card", "EnergyWizard: Vytápění", "Termostat s vnitřní teplotou a pásmem, teplá voda a levné a drahé úseky dne."],
    ["energywizard-car-card", "EnergyWizard: Auto", "Úroveň nabití, stav a plánované nabíjení podle ceny elektřiny, pro každé auto."],
    ["energywizard-economy-card", "EnergyWizard: Ekonomika", "Nakoupená a prodaná elektřina dnes, za 7 dní a tento měsíc, s průměrnou cenou, úsporou načasováním a oproti vlastní spotřebě."],
    ["energywizard-battery-card", "EnergyWizard: Slunce a baterie", "Výroba ze slunce teď a předpověď, úroveň nabití baterie a jestli plán nabíjí, šetří nebo vybíjí."],
    ["energywizard-bath-card", "EnergyWizard: Teplá voda a vířivka", "Teplota zásobníku a koupele, další koupání a jestli je ohřev naplánovaný."],
  ],
};
function publishCards(lang) {
  const rows = EW_CARDS[lang] || EW_CARDS.sv;
  window.customCards = window.customCards || [];
  for (const [type, name, description] of rows) {
    let hit = window.customCards.find((c) => c.type === type);
    if (!hit) { hit = { type, preview: true }; window.customCards.push(hit); }
    hit.name = name;
    hit.description = description;
    hit.preview = true;
  }
}
publishCards(ewStoredLang() || "sv");
console.info(`%c EnergyWizard %c ${EW_VERSION} `, "background:#f5b301;color:#000;font-weight:700;border-radius:3px 0 0 3px", "background:#333;color:#fff;border-radius:0 3px 3px 0");
