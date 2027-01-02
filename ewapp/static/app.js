// Klockslag (24h TT:MM), localStorage och HTML-escapning delas med webdashboard via ew_common.js (reserv här för fristående testkörningar).
function normTid(v) {
  if (typeof window !== "undefined" && window.EWCommon && window.EWCommon.normTid) return window.EWCommon.normTid(v);
  const d = String(v == null ? "" : v).replace(/\D/g, "");
  if (!d) return "";
  let h, m;
  if (d.length <= 2) { h = +d; m = 0; } else if (d.length === 3) { h = +d[0]; m = +d.slice(1); } else { h = +d.slice(0, 2); m = +d.slice(2, 4); }
  if (h > 23 || m > 59) return null;
  return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0");
}
if (typeof window !== "undefined" && window.EWCommon && window.EWCommon.bindHhmmInputs) {
  window.EWCommon.bindHhmmInputs(document);
} else {
  document.addEventListener("focusin", (e) => { const t = e.target; if (t.classList && t.classList.contains("hhmm")) t.dataset.prev = t.value; });
  document.addEventListener("input", (e) => {
    const t = e.target; if (!t.classList || !t.classList.contains("hhmm")) return;
    const d = t.value.replace(/\D/g, "").slice(0, 4);
    t.value = d.length > 2 ? d.slice(0, 2) + ":" + d.slice(2) : d;
  });
  document.addEventListener("change", (e) => {
    const t = e.target; if (!t.classList || !t.classList.contains("hhmm")) return;
    const n = normTid(t.value);
    if (n === null) { t.value = t.dataset.prev || ""; return; }                    // ogiltig tid: förra värdet behålls
    if (n !== t.value) { t.value = n; }
  }, true);
}

// EnergyWizard Mobil – fem flikar (Hem, Bil, Hus, Plan, Historik). Hem, Bil och Hus scrollar
// när innehållet inte får plats (#774): kontroller göms inte. Plan och Historik krymper fortfarande. Poll medan sidan syns.
const $ = (s) => document.querySelector(s), app = $("#app");
const LS = {
  get: (k, d) => (typeof window !== "undefined" && window.EWCommon && window.EWCommon.storageGet ? window.EWCommon.storageGet(k, d) : (() => { try { return localStorage.getItem(k) ?? d; } catch { return d; } })()),
  set: (k, v) => { if (typeof window !== "undefined" && window.EWCommon && window.EWCommon.storageSet) window.EWCommon.storageSet(k, v); else { try { localStorage.setItem(k, v); } catch {} } },
};
let FL = null;                     // "Just nu"-flödet på Hem (api/flow, samma som webbens Översikt)
let PC = null, PCAt = 0, PCNEW = false, PCEL = null, PCH = null;   // planklockan (planclock.js) - samma DOM-nod mellan omritningar så att visaren inte hoppar
let LJ = null, VIEWAS = LS.get("ew_viewas", ""), GR = null, ME = "", ROLE = "owner", EN = null, S = null, H = null, page = LS.get("ew_page", "bil"), busy = false, timer = null, installEvt = null, SCH = null, CLIM = null, schCar = "", HIST = null, SET = null, PL = null, SV = null, HX = null, JR = null, jBack = 1, EC = null, ecAt = 0, TL = null, TLAt = 0, HL = null;
let GRD = null, SHD = null;   // Tibber Grid Rewards + skuggläge i Inställningar (#930/#953)
let mrMonth = "", MR = null;     // #957: månadsrapporten notisen pekar på
let svPeriod = LS.get("ew_sv_period", "week"), hxPeriod = LS.get("ew_hx_period", "today"), hxRange = LS.get("ew_hx_range", "24h");
// gamla flikar (före fem-flik-layouten) pekas om så ingen hamnar på en tom sida
page = ({ ljus: "hem", energi: "hem", schema: "plan", grafer: "historik" })[page] || page;
function monthFromLink(link) {                                   // #957: #/historik/manadsrapport/2026-11
  const m = /manadsrapport\/(\d{4}-\d{2})/.exec(String(link || ""));
  return m ? m[1] : "";
}
function applyReportLink(link) {
  const month = monthFromLink(link);
  if (!month) return false;
  mrMonth = month; MR = null; page = "historik";
  LS.set("ew_page", page);
  return true;
}
function reportOpenedHtml() {
  if (!mrMonth) return "";
  if (!MR) return `<section class="card" id="mrcard"><h3>Månadsrapport</h3><div class="note">Laddar ${esc(mrMonth)}…</div></section>`;
  if (MR.error) return `<section class="card" id="mrcard"><h3>Månadsrapport ${esc(mrMonth)}</h3><div class="note">${esc(MR.error)}</div><button class="mini" data-a="sendlog" style="margin-top:8px">📨 Skicka felrapport</button></section>`;
  const u = MR.unit || moneyUnit();
  const kr = (v) => (v == null ? "okänt" : `${Math.round(v)} ${u}`);
  const gr = MR.grid_rewards_unknown ? "Grid Rewards okänd" : `Grid Rewards ${kr(MR.grid_rewards_kr)}`;
  return `<section class="card" id="mrcard"><h3>Månadsrapport ${esc(MR.label || mrMonth)}</h3>
    <div class="v" style="font-size:1.6rem;font-weight:800">${kr(MR.total_kr)} <small>total nytta</small></div>
    <div class="note"><span>Styrning</span> ${MR.steering_suspect ? `${kr(MR.steering_suspect.low_kr)}–${kr(MR.steering_suspect.high_kr)}` : kr(MR.steering_kr)} · <span>solel</span> ${kr(MR.solar_kr)} · ${gr}</div>
    ${MR.steering_suspect ? `<div class="note">Styrningsnyttan är över 0,75 kr per köpt kWh, så köpta kWh kan vara undermätta. Därför visas styrningen som intervall tills mätaren verifierats, inte som en exakt siffra.</div>` : ""}</section>`;
}
function pushTestRow() {                                        // #957: riktig knapp, borta när notisen gått igenom
  if (LS.get("ew_push_tested", "") === "1") return "";
  return `<div class="setrow"><span>Testnotis<div class="note">Skickar en notis till Android-telefoner som anmält push (UnifiedPush-distributör, t.ex. ntfy, krävs på telefonen). Knappen försvinner när notisen gått igenom.</div></span><button class="mini" data-s="pushtest">Skicka testnotis</button></div>`;
}
applyReportLink(typeof location !== "undefined" ? location.hash : "");
const esc = (x) => (typeof window !== "undefined" && window.EWCommon && window.EWCommon.esc ? window.EWCommon.esc(x) : String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])));
const buzz = (n = 15) => { try { navigator.vibrate && navigator.vibrate(n); } catch {} };
// haptik: en liten vibration direkt när fingret nuddar en knapp (Android; iPhone saknar vibrations-API i webbläsaren, där ger tryckeffekten i CSS återkopplingen)
document.addEventListener("pointerdown", (e) => { if (e.pointerType !== "mouse" && e.target.closest("button, [data-a], [data-v], .tab, .sw")) buzz(8); }, { passive: true });
const moneyUnit = () => (S && S.currency_symbol) || "kr";
const f1 = (x, d = 1) => (x == null ? "–" : Number(x).toFixed(d).replace(".", window.I18N && I18N.lang === "en" ? "." : ","));
// #774: under 1 kW i watt. 80 W blir "80 W", aldrig "0,0 kW". Komma på svenska, punkt på engelska.
function effekt(w) { if (w == null || Number.isNaN(+w)) return "–"; const lang = (window.I18N && I18N.lang) || "sv", sign = +w < 0 ? "-" : "", a = Math.abs(+w); if (a < 1000) { let n = Math.round(a); if (n === 0 && a > 0) n = 1; return `${sign}${n} W`; } const s = (a / 1000).toFixed(1); return `${sign}${lang === "en" ? s : s.replace(".", ",")} kW`; }
function effektHtml(w) { return effekt(w).replace(/ (W|kW)$/, "<small> $1</small>"); }
function toast(t, ms = 2600) { const e = $("#toast"); e.setAttribute("role", "status"); e.setAttribute("aria-live", "polite"); e.textContent = window.I18N ? I18N.tr(t) : t; e.classList.add("show"); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove("show"), ms); }
["gesturestart", "gesturechange", "gestureend"].forEach((n) => document.addEventListener(n, (e) => e.preventDefault()));   // iOS: ingen pinch-zoom
if (String((typeof navigator !== "undefined" && navigator.userAgent) || "").includes("EnergyWizardAndroid/")) {   // bara i Android-appen: ingen nyp-zoom (Emil 2026-12-13). I webbläsaren får man zooma (#774).
  const vp = document.querySelector && document.querySelector('meta[name="viewport"]');
  if (vp) vp.content = "width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover";
  document.addEventListener("touchmove", (e) => { if (e.touches.length > 1) e.preventDefault(); }, { passive: false });
}
// Android-appens WebView markerar sig i user-agent (" EnergyWizardAndroid/<version>"): då är appen redan
// installerad och installationsprompt/-rader ska aldrig visas. Vanlig webbläsare påverkas inte.
const isNativeApp = () => (navigator.userAgent || "").includes("EnergyWizardAndroid/");
// Native-läge: Android-appen äger safe-area-insets (status-/navigeringslist) och det enda kugghjulet
// (menyn i native-topplisten: Inställningar för huset + Appinställningar). ewapp lägger därför inga
// egna insets och visar inget eget kugghjul. data-native sätts även i index.html före CSS:en.
if (isNativeApp()) document.documentElement.dataset.native = "1";
const isStandalone = () => isNativeApp() || window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const needInstall = () => !isStandalone() && LS.get("ew_installed", "") !== "1";
// Offline/serverfel är inte utloggning: 401 (och 403 vid första hämtningen i load) = login, 5xx/nätverksfel =
// ärligt offline-läge. Senast kända data cachas så appen kan visa den (markerad som gammal) i stället för login.
let OFFLINE = false, lastOkAt = 0, CACHED = false;   // CACHED: senast kända data visas medan färsk hämtas (kallstart), markerad i offline-raden
const isOfflineErr = (e) => !!(e && (e.offline || e.status >= 500));
function cacheState() {
  if (!S) return;
  lastOkAt = S._t || Date.now();   // cachens tid är statens tid, aldrig "nu" för gammal data
  try { LS.set("ew_last_state", JSON.stringify({ t: lastOkAt, S, EN, GR, ROLE, ME })); } catch {}
}
function restoreCachedState() {
  if (S) return true;
  try {
    const c = JSON.parse(LS.get("ew_last_state", "") || "null");
    if (!c || !c.S || !Array.isArray(c.S.cars)) return false;
    S = c.S; S._t = c.t || 0; EN = EN || c.EN || null; GR = GR || c.GR || null;
    ROLE = c.ROLE || ROLE; ME = c.ME || ME; lastOkAt = c.t || 0;
    document.body.classList.toggle("guest", ROLE === "guest");
    return true;
  } catch { return false; }
}
function showOffline() {
  // Ingen cachad data att visa: tydlig offline-vy med försök-igen, aldrig inloggningsformulär.
  // Pollingen i start() fortsätter, så vyn byts automatiskt när servern svarar igen.
  if (document.getElementById("offline")) return;
  const tb = $("#tabs"); if (tb) tb.remove();
  app.innerHTML = `<div class="login card" id="offline"><div class="brand" style="justify-content:center"><span class="dot off"></span>EnergyWizard</div><h2 style="margin:0">Ingen kontakt med servern</h2><div class="note" style="line-height:1.5">Servern svarar inte just nu. Det är inte ett inloggningsfel – kontrollera att EnergyWizard kör och att du är på rätt nätverk, och försök igen.</div><button class="big" id="offretry" type="button">Försök igen</button></div>`;
  $("#offretry").onclick = () => load();
}
async function api(path, body) {
  let r;
  try {
    r = await fetch("api/" + path, body !== undefined ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  } catch {
    const e = new Error("Ingen kontakt med servern"); e.offline = true; e.status = 0; throw e;
  }
  if (r.status === 401 && path !== "login" && path !== "secure") { showLogin(); const e = new Error("Inte inloggad"); e.status = 401; e.auth = true; throw e; }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.detail || j.error || "Fel " + r.status); e.status = r.status; e.offline = r.status >= 500; throw e; }
  return j;
}
const ICON = {
  bil: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 16l1.5-6A2 2 0 0 1 7.4 8.5h9.2A2 2 0 0 1 18.5 10L20 16M4 16h16M4 16v3M20 16v3"/><circle cx="7.5" cy="16.5" r="1.4"/><circle cx="16.5" cy="16.5" r="1.4"/></svg>',
  hus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="3.2"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/></svg>',
  schema: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M8 3v4M16 3v4M3 10h18"/></svg>',
  ljus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.2 1 2V18h6v-1.3c0-.8.4-1.5 1-2A7 7 0 0 0 12 2z"/></svg>',
  energi: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>',
  hem: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8M5 9.5V21h14V9.5"/></svg>',
  plan: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>',
  historik: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5M12 8v4l3 2"/></svg>',
  grafer: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V4M4 20h16M8 16l4-5 3 3 5-7"/></svg>',
  nyheter: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5"/></svg>',
  gear: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
};
function showLogin(msg) {
  clearInterval(timer); CACHED = false;
  try { localStorage.removeItem("ew_last_state"); } catch {}   // utloggad/utgången session: visa aldrig cachad data efteråt
  app.innerHTML = `<form class="login card" id="lf"><div class="brand" style="justify-content:center"><span class="dot"></span>EnergyWizard</div><div class="note">Logga in för att styra hemmet.</div><input id="un" placeholder="Användarnamn" autocomplete="username" autocapitalize="none"><div class="note">Tomt eller admin = ägare</div><input type="password" id="pw" placeholder="Lösenord" autocomplete="current-password" required><button class="big" type="submit">Logga in</button><div class="note" style="color:var(--bad)">${esc(msg || "")}</div></form>`;
  $("#lf").onsubmit = async (e) => { e.preventDefault(); try { await api("login", { user: $("#un").value, password: $("#pw").value }); start(); } catch (er) { if (isOfflineErr(er)) showOffline(); else showLogin(er.message); } };
}
const ER = () => (ROLE === "owner" && VIEWAS) ? VIEWAS : ROLE;                    // effektiv roll: ägaren kan förhandsgranska Elins vy och gästläget
const CAN = { family: ["cards", "cardedit", "cardmv", "cardtg", "cardreset", "appupddismiss", "battery", "theme", "ser", "refreshsoc", "installapp", "tab", "swap", "power", "start", "stop", "auto", "heat_on", "heat_off", "access", "cardata", "lights", "trip", "sch", "schcar", "schtime", "schclock", "clim", "climclock", "climall", "rooms", "greet", "log", "health", "settings", "hp", "hr", "bigchart", "bigrange", "planall", "planview", "histview", "solarsheet", "insights", "peaks", "closesheet", "nowsheet"],
              guest: ["appupddismiss", "theme", "ser", "tab", "health", "settings", "swap", "schcar", "cardata", "rooms", "greet", "log", "report", "hp", "hr", "bigchart", "bigrange", "planall", "planview", "histview", "solarsheet", "insights", "peaks", "closesheet", "nowsheet"] };
const can = (a) => ER() === "owner" || (ROLE === "owner" && a === "viewas") || (CAN[ER()] || []).includes(a);   // ägaren kan alltid byta tillbaka från förhandsvisningen
const TABS = { owner: ["hem", "bil", "hus", "plan", "historik", "nyheter"], family: ["hem", "bil", "plan", "nyheter"], guest: ["hem", "bil", "hus", "plan", "historik", "nyheter"] };
const TABNAME = { hem: "Hem", bil: "Bil", hus: "Hus", plan: "Plan", historik: "Historik", nyheter: "Nyheter" };
// Batch 3 (2A): native NavigationBar i Android-appen (Hem, Bil, Hus, Plan,
// Historik; Nyheter i overflow-menyn). Synk båda vägarna via JS-bryggan:
// - native -> ewapp: window.__ewSetTab('<flik>') byter flik här.
// - ewapp -> native: EnergyWizardNative.onNativeTab(flik, varningar,
//   "hem,bil,...") speglar aktuell flik, varningsantal (S.health, badge
//   native) och rollens flikar (familj saknar Hus/Historik native också).
// Bara när appen faktiskt har bryggan (ny appversion): äldre appversioner
// saknar onNativeTab och behåller ewapps egen flikrad; webbläsare/PWA
// påverkas inte alls.
const nativeNav = () => isNativeApp() && !!(window.EnergyWizardNative && window.EnergyWizardNative.onNativeTab);
let _nativeReported = "";
function reportNativeTab() {
  if (!nativeNav()) return;
  document.documentElement.dataset.nativeNav = "1";
  const warnings = (S && S.health && S.health.length) || 0;
  const key = page + "|" + warnings + "|" + TABS[ER()].join(",");
  if (key === _nativeReported) return;   // render() körs var 5:e sekund: rapportera bara ändringar
  _nativeReported = key;
  try { window.EnergyWizardNative.onNativeTab(page, warnings, TABS[ER()].join(",")); } catch {}
}
function switchTab(v) {
  cardEditMode = false;
  if (!TABS[ER()].includes(v)) { _nativeReported = ""; reportNativeTab(); return; }   // rollen saknar fliken: native markering snäpper tillbaka
  if (!$("#sheet").hidden) $("#sheet").hidden = true;
  const _byte = v !== page;
  if (_byte) { try { history.pushState({ page: v }, ""); } catch (e) {} }
  page = v; LS.set("ew_page", v); render();
  if (_byte) { const _pg = document.querySelector(".page"); if (_pg) _pg.scrollTop = 0; }
  return load();
}
window.__ewSetTab = (v) => { if (isNativeApp()) switchTab(v); };
const primary = () => LS.get("ew_primary", "");
function chooseCar() {
  app.innerHTML = `<div class="card" style="text-align:center;display:grid;gap:14px;margin-top:10dvh"><h2 style="margin:0">Vilken bil kör du mest?</h2><div class="note">Den visas stor överst. Du kan byta senare.</div>${((S && S.cars) || []).map((c, i) => `<button class="big" data-p="${esc(c.key)}">${esc(c.name)}</button>`).join("")}</div>`;
  app.querySelectorAll("[data-p]").forEach((b) => b.onclick = () => { LS.set("ew_primary", b.dataset.p); start(); });
}
// ---- Bil -------------------------------------------------------------------------------------------------------------------------
function planText(c) {
  const sm = c.plan_all && c.plan_all.summary;      // hela planen: första start → sista slut och batteriet efter planen
  if (sm) return `${sm.day === "idag" ? "" : sm.day + " "}${sm.start} → ${sm.end}${sm.soc0 != null ? ` · ${sm.soc0} → ${sm.soc1} %` : ""}`;
  const g = (c.plan || [])[0]; if (!g) return null;
  return `${g.day === "idag" ? "" : g.day + " "}${g.start} → ${g.end}${g.soc0 != null ? ` · ${g.soc0} → ${g.soc1} %` : ""} · ${f1(g.kw)} kW`;
}
function solarText(c) {
  const s = c.solar || {}, today = new Date().toISOString().slice(0, 10);
  if (s.active) return `Solladdar sedan ${(s.last_start || "").slice(11)} · ${s.amps} A ${s.phases}-fas`;
  if (s.last_start && s.last_start.startsWith(today)) return `Sol idag: ${s.last_start.slice(11)}–${(s.last_end || "").slice(11) || "pågår"}`;
  return "Laddar automatiskt när solen ger överskott";
}
function statusInfo(c) {
  if (c.charging) return { t: `Laddar ${f1(c.power_kw)} kW` + (c.eta ? ` · klar kl ${c.eta}` : ""), sun: c.solar && c.solar.active };
  if (!c.home && !c.plugged) {
    if (!c.away) return { t: "Inte hemma" }; const a = c.away;
    return { t: (a.dest_home === true ? "På väg hem · " : "") + (a.arrival ? `ankommer ${a.arrival}` : a.arrived ? "framme (parkerad)" : "borta") };         // vi kan inte se adressen bilen navigerar till – bara ankomsttid och kvarvarande km
  }
  if (!c.plugged) return { t: "Kabeln är inte ansluten" };
  if (c.charging) return { t: `Laddar ${f1(c.power_kw)} kW` + (c.eta ? ` · klar kl ${c.eta}` : ""), sun: c.solar && c.solar.active };
  if (c.status === "completed") return { t: "Fulladdad" };
  if (c.mode === "hold") return { t: "Stoppad av dig" + (c.mode_until ? ` · Auto om ${hwLeft(c.mode_until)}` : "") };   // #877
  const p = planText(c);
  const sw = c.soc != null && c.soc >= 98 ? null : sunWindow(S && S.price);
  return { t: c.mode === "manual" ? "Väntar på start" : (p ? "Planerad: " + p : sw ? `☀ Solladdning väntas ca ${sw.txt}` : "Ingen laddning planerad"), plan: true };
}
function ring(pct, color) { const r = 84, C = 2 * Math.PI * r, v = pct == null ? 0 : pct; return `<svg viewBox="0 0 190 190"><circle cx="95" cy="95" r="${r}" fill="none" stroke="var(--line)" stroke-width="8"/><circle cx="95" cy="95" r="${r}" fill="none" stroke="${color}" stroke-width="8" stroke-linecap="round" stroke-dasharray="${(C * v) / 100} ${C}"/></svg>`; }
function actions(c, big) {
  const can = c.home && c.plugged;
  if (c.charging || c.mode === "manual") return `<button class="${big ? "big stop" : "mini"}" data-a="stop" data-c="${c.key}">${big ? "Stoppa laddning" : "Stoppa"}</button>`;
  if (!can) return `<button class="${big ? "big nocable" : "mini nocable"}" disabled aria-disabled="true">${c.home ? "Sätt i kabeln för att ladda" : "Bilen är inte hemma"}</button>`;
  return `<button class="${big ? "big" : "mini"}" data-a="start" data-c="${c.key}">${big ? "Ladda nu" : "Ladda"}</button>`;
}
const awayFuture = (v) => { try { return v && new Date(v) > new Date() ? v : ""; } catch { return ""; } };
const nowLocalMin = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const ageTxt = (h) => (h < 1 ? Math.round(h * 60) + " min" : h < 48 ? Math.round(h) + " h" : Math.round(h / 24) + " dygn");
const staleChip = (c) => (c.age_h != null && c.age_h > 2 ? `<button class="chip warn" data-a="cardata" data-c="${c.key}" title="Bilen har inte skickat nya värden. Öppna för att väcka den och uppdatera.">Data ${ageTxt(c.age_h)} gammal · tryck för att väcka bilen</button>` : "");
const chargerStaleChip = (c) => (c.charger_age_h != null && c.charger_age_h > 0.5 ? `<span class="chip warn" title="Laddboxen har inte rapporterat ny status. Det som visas om laddboxen kan vara inaktuellt.">Laddboxdata ${ageTxt(c.charger_age_h)} gammal</span>` : "");
const stopNote = (c) => {           // #802: senaste laddstoppets skäl / varför bilen väntar, med tid och ev. Easee-diagnostik
  const n = c.stop_note; if (!n || !n.text) return "";
  const when = n.at ? new Date(n.at) : null;
  const day = when && when.toDateString() !== new Date().toDateString() ? when.toLocaleDateString([], { day: "numeric", month: "short" }) + " " : "";
  const label = n.kind === "stop" ? "Senaste laddstopp" : "Laddar inte";
  return `<div class="note limnote">${label}${when ? " " + day + when.toTimeString().slice(0, 5) : ""}: ${esc(n.text)}${n.diag ? `<div class="note">Laddboxen rapporterar: ${esc(n.diag)}</div>` : ""}</div>`;
};
const climateKind = (c) => c.climate_mode || (c.climate_on ? "climate" : null);
const CLIM_WAIT = {};   // bil -> "heat_on"|"heat_off" medan knapptrycket skickas (klientläge, släpps vid fel/timeout)
const climWait = (c) => CLIM_WAIT[c.key] || (c.climate_pending === "on" ? "heat_on" : c.climate_pending === "off" ? "heat_off" : null);
const climWaves = (c) => climateKind(c) === "heat" || climateKind(c) === "cool"
  ? `<div class="climwaves ${climateKind(c)}" aria-hidden="true"><i></i><i></i></div>` : "";   // bara bevisat på, aldrig i vänteläge
const heatChip = (c) => {
  const temp = c.inside != null ? f1(c.inside, 0) + " °" : "";
  const k = climateKind(c);
  if (c.climate_pending === "on" && !k) return `<span class="chip warn">⏳ Bilen väcks…${temp ? " · " + temp : ""}</span>`;
  if (c.climate_pending === "off" && k) return `<span class="chip warn">⏳ Stänger av…${temp ? " · " + temp : ""}</span>`;
  if (k === "heat") return `<span class="chip heat">🔥 Värmen är på${temp ? " · " + temp : ""}</span>`;
  if (k === "cool") return `<span class="chip cool">❄️ Kylningen är på${temp ? " · " + temp : ""}</span>`;
  if (k) return `<span class="chip climate">🌡️ Klimatet är på${temp ? " · " + temp : ""}</span>`;
  return temp ? `<span class="chip">Kupé ${temp}</span>` : "";
};
const planPill = (c) => { const sm = c.plan_all && c.plan_all.summary; if (!sm) return null;
  return `<a class="plink pill" data-a="planlist" data-c="${c.key}" role="button" tabindex="0" title="Visa alla laddblock"><span class="pi">⚡</span><b>${sm.day === "idag" ? "" : esc(sm.day) + " "}${sm.start} → ${sm.end}</b>${sm.soc0 != null ? `<em>${sm.soc0} → ${sm.soc1} %</em>` : ""}<span class="pc">›</span></a>`; };
const planLink = (c, t) => (c.home && t.startsWith("Planerad") && planPill(c) ? planPill(c) : c.home && c.plugged && (t.startsWith("☀") || t.startsWith("Ingen laddning") || (c.plan_all && c.plan_all.blocks && c.plan_all.blocks.length)) ? `<a class="plink" data-a="planlist" data-c="${c.key}" role="button" tabindex="0">${esc(t)} ›</a>` : esc(t));
function planSheet(key) {
  const c = S.cars.find((x) => x.key === key); if (!c) return;
  sheet(`<h3>Laddplan – ${esc(c.name)}</h3>${planChart(S.price, [c])}${planList(c)}<button class="big" data-v="ok">Stäng</button>`);
  $("#sheet").onclick = (e) => { if (e.target.id === "sheet" || e.target.closest("[data-v]")) closeSheet(); };
}
function planList(c) {
  const pa = c.plan_all; if (!c.home || !pa || !pa.blocks || !pa.blocks.length) return "";
  const mx = Math.max(...pa.blocks.map((b) => b.kwh), 0.1);
  let prevDay = null; const rows = pa.blocks.map((b) => { const showDay = b.day !== prevDay; prevDay = b.day; return `<div class="pb${b.before_morning ? " early" : ""}"><div class="pbt"><b>${b.start}–${b.end}</b><span class="pbd">${showDay ? esc(b.day) : "&nbsp;"}</span></div><div class="pbbar"><i style="width:${Math.max(6, Math.round((b.kwh / mx) * 100))}%"></i></div><div class="pbn">${b.soc0 != null ? `${b.soc0} → ${b.soc1} %` : f1(b.kwh) + " kWh"}<small>${f1(b.kw)} kW</small></div></div>`; }).join("");
  const fl = pa.floor ? `<div class="pfloor ${pa.floor.ok ? "ok" : "warn"}">${pa.floor.ok ? "✓" : "⚠"} ${pa.floor.soc} % kl ${pa.floor.time}${pa.floor.ok ? " (golv 50 %)" : " – under golvet 50 %"}</div>` : "";
  return `<div class="plist"><div class="phead"><b>Laddplan</b><span>${pa.blocks.length} block · ${f1(pa.kwh)} kWh</span></div>${rows}${fl}</div>`;
}
function hero(c) {
  const si = statusInfo(c), color = c.soc == null ? "var(--mut)" : c.soc < 20 ? "var(--bad)" : c.soc < 40 ? "var(--warn)" : typeof CL === "function" && CL() ? "var(--acc)" : "var(--accent)";
  const chips = [`<span class="chip ${c.home ? "ok" : ""}">${c.home ? "Hemma" : "Borta" + (c.away && c.away.car_km_from_home != null ? ` · ${c.away.car_km_from_home} km hemifrån` : "")}</span>`, c.home ? `<span class="chip ${c.plugged ? "ok" : "warn"}">${c.plugged ? "Kabel i" : "Ingen kabel"}</span>` : "", staleChip(c), chargerStaleChip(c), c.soc_stale ? `<span class="chip warn" title="Bilen svarar inte just nu – visar senast kända värden">Senast kända värde</span>` : "", heatChip(c), c.mode === "manual" ? `<span class="chip warn">${c.charge_now_target ? `Laddar till ${c.charge_now_target} % · ` : "Manuellt "}${c.amps} A${c.phases ? " · " + c.phases + "-fas" : ""}</span>` : "", ...(c.facts || []).slice(0, 2).map((f) => `<span class="chip">${esc(f)}</span>`)].join("");
  return `<section class="card hero${climateKind(c) === "heat" ? " heating" : climateKind(c) === "cool" ? " cooling" : climateKind(c) ? " climateon" : ""}">${climWaves(c)}<div class="carname">${esc(c.name)} ${ER() === "family" ? "" : `<button class="link" data-a="cardata" data-c="${c.key}">Alla data</button>`}</div><div class="ring">${ring(c.soc, color)}<div class="pct" role="button" tabindex="0" data-a="refreshsoc" data-c="${c.key}" title="Tryck för att uppdatera"><b>${c.soc == null ? "–" : c.soc}<small style="font-size:.45em">%</small></b><span>batteri</span></div></div>
  <div class="chips">${chips}</div>${typeof CL === "function" && CL() || !(c.plan_all && c.plan_all.summary) ? "" : `<div class="kv"><div class="cell"><span class="small mut">Mål</span><b>${c.plan_all && c.plan_all.summary && c.plan_all.summary.soc1 != null ? c.plan_all.summary.soc1 + " %" : "–"}</b></div><div class="cell"><span class="small mut">Plan</span><b>${c.plan_all && c.plan_all.summary ? c.plan_all.summary.start + "–" + c.plan_all.summary.end : "–"}</b></div></div><div class="sliderrow"><div class="slider" aria-hidden="true"><i style="width:${c.soc ?? 0}%"></i><em style="left:${c.soc ?? 0}%"></em></div><b>${c.soc ?? "–"} %</b></div>`}${c.limit_note ? `<div class="note limnote">${esc(c.limit_note)}</div>` : ""}${c.goal_risk ? `<div class="note limnote">${esc(c.goal_risk)}</div>` : ""}${stopNote(c)}<div class="stat">${planLink(c, si.t)}${c.away && c.away.km ? ` <span class="note">· ${c.away.km} km kvar</span>` : ""}</div>${c.home && c.plugged ? `<div class="note sunline${c.solar && c.solar.active ? " on" : ""}">${esc(solarText(c))}</div>` : ""}${c.home ? actions(c, true) : ""}
  ${c.guest ? `<div class="chips"><button class="chip ok" data-a="guest" data-c="${c.key}">Gästbil: ${c.guest.kwh} kWh${c.guest.until ? " · klar " + hhmm(c.guest.until) : " · laddar direkt"}</button></div>` : ""}
  <div class="chips crowline">${ER() !== "guest" ? `<button class="mini" data-a="guest" data-c="${c.key}" title="Ladda en bil som inte är din på den här laddboxen">Gästbil</button>` : ""}${c.has_climate && !c.driving ? climWait(c) ? `<button class="mini waiting" data-c="${c.key}" disabled aria-busy="true">⏳ Skickar…</button>` : `<button class="mini${c.climate_on ? " on " + climateKind(c) : ""}" data-a="${c.climate_on ? "heat_off" : "heat_on"}" data-c="${c.key}" title="${climateKind(c) === "heat" ? "Stoppa värme" : climateKind(c) === "cool" ? "Stoppa kylning" : c.climate_on ? "Stoppa klimatet" : "Starta värme"}" aria-label="${climateKind(c) === "heat" ? "Stoppa värme" : climateKind(c) === "cool" ? "Stoppa kylning" : c.climate_on ? "Stoppa klimatet" : "Starta värme"}">${climateKind(c) === "heat" ? "🔥 Värme" : climateKind(c) === "cool" ? "❄️ Kyla" : c.climate_on ? "🌡️ Klimat" : "Värme"}</button>` : ""}${c.home && c.plugged ? `<button class="mini" data-a="power" data-c="${c.key}" title="Välj laddeffekt" aria-label="Välj effekt">Effekt</button>` : ""}${c.home && c.plugged ? `<button class="mini" data-a="trip" data-c="${c.key}">Resplan</button>` : ""}${c.mode !== "auto" ? `<button class="mini" data-a="auto" data-c="${c.key}">Auto</button>` : ""}${c.access ? `<button class="mini${c.access.locked ? "" : " warnb"}" data-a="access" title="Lås och luckor" aria-label="Lås och luckor">${c.access.locked ? "Lås" : "Olåst"}</button>` : ""}</div></section>`;
}
function compact(c) {
  const si = statusInfo(c);
  return `<section class="card${climateKind(c) === "heat" ? " heating" : climateKind(c) === "cool" ? " cooling" : climateKind(c) ? " climateon" : ""}">${climWaves(c)}<div class="chead"><div class="cname">${esc(c.name)} ${ER() === "family" ? "" : `<button class="link" data-a="cardata" data-c="${c.key}">Alla data</button>`}</div><div class="csoc" role="button" tabindex="0" data-a="refreshsoc" data-c="${c.key}" title="Tryck för att uppdatera">${c.soc ?? "–"}<small>%</small>${c.age_h != null && c.age_h > 2 ? `<small style="color:var(--warn);display:block;font-size:.62rem;font-weight:500">${ageTxt(c.age_h)} gammal</small>` : ""}</div></div><div class="bar"><i style="width:${c.soc ?? 0}%"></i></div>
  <div class="note compact-note" style="margin-bottom:8px">${esc(si.t)}${c.climate_pending === "on" && !climateKind(c) ? " · ⏳ Bilen väcks…" : c.climate_pending === "off" && climateKind(c) ? " · ⏳ Stänger av…" : climateKind(c) === "heat" ? " · 🔥 värmen är på" : climateKind(c) === "cool" ? " · ❄️ kylningen är på" : c.climate_on ? " · 🌡️ klimatet är på" : ""}${c.inside != null ? " · Kupé " + f1(c.inside, 0) + " °" : ""}</div>${c.limit_note ? `<div class="note limnote" style="margin-bottom:8px">${esc(c.limit_note)}</div>` : ""}${c.goal_risk ? `<div class="note limnote" style="margin-bottom:8px">${esc(c.goal_risk)}</div>` : ""}${stopNote(c)}<div class="crow">${c.home ? actions(c, false) : ""}${c.has_climate && !c.driving ? climWait(c) ? `<button class="mini waiting" data-c="${c.key}" disabled aria-busy="true">⏳ Skickar…</button>` : `<button class="mini" data-a="${c.climate_on ? "heat_off" : "heat_on"}" data-c="${c.key}">${climateKind(c) === "heat" ? "Stoppa värme" : climateKind(c) === "cool" ? "Stoppa kylning" : c.climate_on ? "Stoppa klimatet" : "Starta värme"}</button>` : ""}${c.mode !== "auto" ? `<button class="mini" data-a="auto" data-c="${c.key}">Auto</button>` : ""}${c.access ? `<button class="mini" data-a="access">Lås</button>` : ""}</div></section>`;
}
const SUN_MIN_W = 2500;                                   // ca 2,5 kW sol = över 1,4 kW överskott efter husets last (solladdningens startgräns)
function sunWindow(p) {                                   // första sammanhängande soltimmarna från nu: {a, b} index i p.hours, eller null
  const hs = (p && p.hours) || [], nowI = Math.max(0, hs.findIndex((h) => h.now)); let a = -1, b = -1;
  for (let k = nowI; k < hs.length; k++) { if ((hs[k].sun || 0) >= SUN_MIN_W) { if (a < 0) a = k; b = k; } else if (a >= 0) break; }
  return a < 0 ? null : { a, b, txt: `${hs[a].t}–${String((+hs[b].t + 1) % 24).padStart(2, "0")}` };
}
// Laddplan + elpris: prisstaplar över dygnet med en rad per bil som visar när den laddar (samma tidsaxel).
function planChart(p, cars) {
  if (!p || p.now == null) return "";
  const hs = p.hours || [], H = 3600000, t0 = hs.length ? hs[0].ts : 0, span = Math.max(hs.length, 1) * H;
  const mx = Math.max(...hs.map((h) => h.p), 0.1), srt = hs.map((h) => h.p).sort((a, b) => a - b), lowT = srt[Math.floor(srt.length / 3)] ?? 0;
  const segs = (c) => { const out = []; (c.plan_slots || []).forEach((q) => { const l = out[out.length - 1]; if (l && q.t - l.e <= 60000) { l.e = q.t + 900000; l.kw += q.kw; l.n++; } else out.push({ s: q.t, e: q.t + 900000, kw: q.kw, n: 1 }); }); return out; };
  const sunH = hs.map((h) => h.sun || 0), sunMax = Math.max(...sunH, 1), hasSun = sunH.some((v) => v > 0), sw = sunWindow(p);
  const sunTxt = sw ? `☀ sol ca ${sw.txt}` : null;
  const lanes = cars.map((c) => { const g = segs(c).filter((x) => x.e > t0 && x.s < t0 + span), col = cars.indexOf(c) % 2 === 0 ? "var(--acc)" : "var(--acc2)";
    const bars = g.map((x) => `<i style="left:${(Math.max(x.s, t0) - t0) / span * 100}%;width:${(Math.min(x.e, t0 + span) - Math.max(x.s, t0)) / span * 100}%;background:${col}" title="${f1(x.kw / x.n)} kW"></i>`).join("");
    const pa = c.plan_all && c.plan_all.blocks && c.plan_all.blocks.length ? c.plan_all : null;
    const full = c.soc != null && c.soc >= 98;
    const sunBar = (!pa && !full && sw && hs[sw.a] && hs[sw.b]) ? `<i class="predicted" style="left:${(hs[sw.a].ts - t0) / span * 100}%;width:${((hs[sw.b].ts + H - hs[sw.a].ts)) / span * 100}%;background:${col}" title="Väntad solladdning, ej bekräftad ännu"></i>` : "";
    const txt = !c.home ? "inte hemma" : !c.plugged ? "kabeln ej i" : pa ? `${pa.blocks[0].start}–${pa.blocks[pa.blocks.length - 1].end}${pa.summary && pa.summary.soc0 != null ? ` · ${pa.summary.soc0}→${pa.summary.soc1} %` : ""}` : full ? "fulladdad" : sunTxt ? `inget prisschema · solladdning väntas automatiskt ${sunTxt}` : "ingen laddning planerad";
    return `<div class="pc-lane"><span class="pc-name" style="color:${col}">${esc(c.name.split(" ")[0])}</span><div class="pc-track">${bars}${sunBar}</div><button class="pc-txt" data-a="cardata" data-c="${c.key}" title="Tryck för alla data">${esc(txt)}</button></div>`; }).join("");
  const nowAt = hs.length ? (Date.now() - t0) / span * 100 : 0;
  return `<section class="card price pchart"><div class="head"><div><span class="note">Laddplan · elpris nu </span><span class="now">${f1(p.now, 2)} <small>${moneyUnit()}/kWh</small></span></div><span class="chip ${p.level === "billigt" ? "ok" : p.level === "dyrt" ? "bad" : ""}">${esc(p.level || "")}</span></div>
  <div class="pc-plot">${hasSun ? `<div class="pc-bars pc-sun" aria-hidden="true">${hs.map((h, k) => `<span><i style="height:${Math.round(sunH[k] / sunMax * 100)}%"></i></span>`).join("")}</div>` : ""}<div class="pc-bars">${hs.map((h) => `<span class="${h.now ? "now" : h.p <= lowT ? "low" : ""}"><i style="height:${Math.max(10, (h.p / mx) * 100)}%"></i></span>`).join("")}</div>${nowAt >= 0 && nowAt <= 100 ? `<b class="pc-now" style="left:${nowAt}%"></b>` : ""}</div>
  <div class="pc-lanes">${lanes}</div><div class="hrs pc-hrs">${hs.map((h, k) => `<span>${k % 4 === 0 ? h.t : ""}</span>`).join("")}</div>
  <div class="pc-legend"><span><i style="background:var(--line)"></i>elpris</span><span><i style="background:var(--acc)"></i>billig timme</span>${hasSun ? `<span><i style="background:rgba(251,191,36,.5)"></i>sol</span>` : ""}<span>· heldragen linje = bekräftad laddning</span><span>· randig linje = väntad solladdning, ej bekräftad</span></div></section>`;
}

// ---- Kortval (Emil 2026-12-28): vilka kort som visas var -----------------
// Varje skärms kort registreras med id, titel och byggfunktion. Användaren
// kan dölja/visa, flytta upp/ner och flytta kort till en annan skärm.
// Valet sparas per roll+användare i localStorage (samma prefs-mekanism som
// tema/stil/huvudbil), så familj/gäst aldrig kan förstöra ägarens layout.
// Gäst kan inte ändra (bara titta), ägarens förhandsvisning ändrar inget.
// Standard (inga prefs) = dagens ordning och innehåll exakt.
let CARD_DEFS = {}, CARD_SEQ = 0, cardEditMode = false, _cardDragging = false;
const canCards = () => !VIEWAS && can("cards");
const cardPrefsKey = () => "ew_cards_" + ER() + "_" + (ME || "");
function cardPrefs() { try { const v = JSON.parse(LS.get(cardPrefsKey(), "{}")); return v && typeof v === "object" ? v : {}; } catch { return {}; } }
function saveCardPrefs(p) { LS.set(cardPrefsKey(), JSON.stringify(p)); }
function registerCards(home, defs) {
  defs.forEach(([id, title, build, when, locked, half, defaultHidden]) => {
    if (when === false) return;
    CARD_DEFS[id] = { home, title, build, locked: !!locked, half: !!half, defaultHidden: !!defaultHidden, seq: CARD_SEQ++ };
  });
}
function isCardHidden(id, prefs) {
  const d = CARD_DEFS[id]; if (!d || d.locked) return false;
  const p = prefs && prefs[id];
  if (p && typeof p.hidden === "boolean") return p.hidden;
  return !!d.defaultHidden;
}
function allCardDefs() {
  CARD_DEFS = {}; CARD_SEQ = 0;
  if (STRAM()) { EWStram.cardDefs(); return CARD_DEFS; }
  [hemCardDefs, bilCardDefs, husCardDefs, planCardDefs, historikCardDefs, nyheterCardDefs]
    .forEach((f) => { try { f(); } catch {} });
  return CARD_DEFS;
}
const cardScreen = (id, prefs) => (!STRAM() && prefs[id] && prefs[id].screen) || CARD_DEFS[id].home;
function cardsOnScreen(screen, prefs) {
  return Object.keys(CARD_DEFS)
    .filter((id) => cardScreen(id, prefs) === screen && TABS[ER()].includes(screen))
    .sort((a, b) => {
      const oa = prefs[a] && prefs[a].order, ob = prefs[b] && prefs[b].order;
      if (oa != null && ob != null) return oa - ob;
      if (oa != null) return -1;
      if (ob != null) return 1;
      return CARD_DEFS[a].seq - CARD_DEFS[b].seq;
    });
}
function cardsHtml(screen) {
  allCardDefs();
  const prefs = cardPrefs();
  const allIds = cardsOnScreen(screen, prefs);
  if (cardEditMode && canCards() && !STRAM()) {
    const bar = `<div class="card cardeditbar"><span class="note">🔒 <span>Drift och varningar ligger alltid kvar. Dra i</span> <b>⋮⋮</b> <span>eller välj kort nedan.</span></span><div class="cardeditbar-b"><button class="mini" data-a="cardreset">Återställ</button><button class="mini on" data-a="cardedit">✓ <span>Klar</span></button></div></div>`;
    const list = allIds.map((id, idx) => {
      const d = CARD_DEFS[id], hid = isCardHidden(id, prefs);
      let h = ""; try { h = d.build() || ""; } catch {}
      return `<div class="card ew-editcard${hid ? " dim" : ""}" data-cid="${esc(id)}" data-scr="${esc(screen)}">
        <div class="ew-edithdr">
          <div class="ew-dragh" data-drag-cid="${esc(id)}" data-drag-scr="${esc(screen)}" title="Dra för att flytta"><span class="ew-grip" aria-hidden="true">⋮⋮</span><b>${d.title}</b></div>
          <div class="ew-editctl">
            <button class="rbtn ew-mvbtn" data-a="cardmv" data-c="${esc(id)}" data-v="-1" ${idx === 0 ? "disabled" : ""} aria-label="Flytta upp">↑</button>
            <button class="rbtn ew-mvbtn" data-a="cardmv" data-c="${esc(id)}" data-v="1" ${idx === allIds.length - 1 ? "disabled" : ""} aria-label="Flytta ner">↓</button>
            ${d.locked ? `<span class="ew-lock" title="Varningar visas alltid">🔒</span>` : `<button class="sw${hid ? "" : " on"}" data-a="cardtg" data-c="${esc(id)}" role="switch" aria-checked="${!hid}" aria-label="${hid ? "Visa" : "Dölj"}"></button>`}
          </div>
        </div>
        <div class="ew-editbody">${h || `<div class="note">Visas när det finns aktuella uppgifter.</div>`}</div>
      </div>`;
    }).join("");
    return `<div class="card-editing">${bar}${list}<div class="cardeditrow"><button class="mini cardeditbtn" data-a="cards">Ändra kort</button><button class="mini on cardeditbtn" data-a="cardedit">✓ <span>Klar</span></button></div></div>`;
  }
  const parts = allIds
    .filter((id) => !isCardHidden(id, prefs))
    .map((id) => { try { return [id, CARD_DEFS[id].build() || ""]; } catch { return [id, ""]; } })
    .filter(([, h]) => h);
  let html = "";
  for (let i = 0; i < parts.length; i++) {
    const [id, h] = parts[i], next = parts[i + 1];
    if (CARD_DEFS[id].half && next && CARD_DEFS[next[0]].half) {
      html += `<div class="grid2">${h}${next[1]}</div>`; i++;
    } else html += h;
  }
  const btn = STRAM() ? EWStram.cardsButton(screen) : canCards() ? `<div class="cardeditrow"><button class="mini cardeditbtn" data-a="cardedit">✎ <span>Anpassa</span></button><button class="mini cardeditbtn" data-a="cards">Ändra kort</button></div>` : "";
  return html + btn;
}
function moveCardInline(id, delta) {
  allCardDefs();
  if (!CARD_DEFS[id]) return;
  const prefs = cardPrefs(), scr = cardScreen(id, prefs), ids = cardsOnScreen(scr, prefs);
  const i = ids.indexOf(id), j = i + delta;
  if (i < 0 || j < 0 || j >= ids.length) return;
  [ids[i], ids[j]] = [ids[j], ids[i]];
  ids.forEach((x, n) => { prefs[x] = prefs[x] || {}; prefs[x].order = n; });
  saveCardPrefs(prefs); render();
}
function toggleCardInline(id) {
  allCardDefs();
  const d = CARD_DEFS[id]; if (!d || d.locked) return;
  const prefs = cardPrefs(), cur = isCardHidden(id, prefs);
  prefs[id] = prefs[id] || {};
  prefs[id].hidden = !cur;
  saveCardPrefs(prefs); render();
}
function wireCardEdit() {
  if (STRAM() || !canCards() || typeof document.querySelectorAll !== "function") return;
  if (!cardEditMode) {
    document.querySelectorAll(".page .card").forEach((card) => {
      let tmr = null, sx = 0, sy = 0;
      const clr = () => { if (tmr) { clearTimeout(tmr); tmr = null; } };
      card.addEventListener("pointerdown", (e) => {
        if (e.button && e.button !== 0) return;
        if (e.target.closest("button, a, input, select, textarea, .ewpc, .dial")) return;
        sx = e.clientX; sy = e.clientY;
        tmr = setTimeout(() => { tmr = null; cardEditMode = true; buzz(18); render(); }, 480);
      });
      card.addEventListener("pointermove", (e) => { if (tmr && (Math.abs(e.clientX - sx) > 10 || Math.abs(e.clientY - sy) > 10)) clr(); });
      ["pointerup", "pointercancel", "pointerleave"].forEach((ev) => card.addEventListener(ev, clr));
    });
    return;
  }
  document.querySelectorAll("[data-drag-cid]").forEach((handle) => {
    handle.style.touchAction = "none";
    handle.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      const cid = handle.dataset.dragCid, scr = handle.dataset.dragScr;
      const cardEl = handle.closest(".ew-editcard"); if (!cardEl) return;
      const allEls = [...document.querySelectorAll(`.ew-editcard[data-scr="${scr}"]`)];
      const fromIdx = allEls.indexOf(cardEl); if (fromIdx < 0) return;
      let toIdx = fromIdx;
      const startY = e.clientY;
      _cardDragging = true;
      cardEl.classList.add("dragging");
      try { handle.setPointerCapture(e.pointerId); } catch {}
      const onMove = (ev) => {
        cardEl.style.transform = `translateY(${ev.clientY - startY}px) scale(1.02)`;
        allEls.forEach((el, idx) => {
          el.classList.remove("drop-target");
          if (idx === fromIdx) return;
          const r = el.getBoundingClientRect();
          if (ev.clientY >= r.top && ev.clientY <= r.bottom) { toIdx = idx; el.classList.add("drop-target"); }
        });
      };
      const onEnd = () => {
        handle.removeEventListener("pointermove", onMove);
        handle.removeEventListener("pointerup", onEnd);
        handle.removeEventListener("pointercancel", onEnd);
        _cardDragging = false;
        if (toIdx !== fromIdx) {
          allCardDefs();
          const prefs = cardPrefs(), ids = cardsOnScreen(scr, prefs);
          const curIdx = ids.indexOf(cid);
          if (curIdx >= 0 && toIdx >= 0 && toIdx < ids.length) {
            ids.splice(curIdx, 1);
            ids.splice(toIdx, 0, cid);
            ids.forEach((x, n) => { prefs[x] = prefs[x] || {}; prefs[x].order = n; });
            saveCardPrefs(prefs);
          }
        }
        render();
      };
      handle.addEventListener("pointermove", onMove);
      handle.addEventListener("pointerup", onEnd);
      handle.addEventListener("pointercancel", onEnd);
    });
  });
}
function cardsSheet() {
  if (!canCards()) { toast(ER() === "guest" ? "Gästläge – du kan bara titta" : "Det här kan bara administratören ändra"); return; }
  allCardDefs();
  const prefs = cardPrefs();
  const screens = TABS[ER()];
  const row = (id) => {
    const d = CARD_DEFS[id], scr = cardScreen(id, prefs), hid = isCardHidden(id, prefs);
    const opts = screens.map((k) => `<option value="${esc(k)}"${k === scr ? " selected" : ""}>${TABNAME[k]}</option>`).join("");
    return `<div class="cardrow${hid ? " dim" : ""}">
      <div class="cardrow-t"><b>${d.title}</b>${hid ? ` <span class="note">Dolt</span>` : ""}</div>
      <div class="cardrow-c">
        ${d.locked ? "" : `<button class="mini" data-card="eye" data-id="${id}">${hid ? "Visa" : "Dölj"}</button>`}
        <button class="mini" data-card="up" data-id="${id}" aria-label="Flytta upp">↑</button>
        <button class="mini" data-card="down" data-id="${id}" aria-label="Flytta ner">↓</button>
        <label class="note"><span>Visas på</span> <select data-card-screen="${id}" aria-label="Visas på">${opts}</select></label>
      </div></div>`;
  };
  const body = screens.map((k) => {
    const ids = cardsOnScreen(k, prefs);
    return ids.length ? `<div class="small mut" style="margin-top:10px">${TABNAME[k]}</div>${ids.map(row).join("")}` : "";
  }).join("");
  sheet(`<h3>Ändra kort</h3><div class="note">Välj vilka kort som visas, i vilken ordning och på vilken skärm. Valet sparas på den här enheten för din användare.</div>${body}
    <div class="crow" style="margin-top:14px"><button class="mini" data-card="reset">Återställ korten</button><button class="mini" data-card="close">Stäng</button></div>`);
  $("#sheet").onclick = (e) => {
    if (e.target.id === "sheet") return closeSheet();
    const sel = e.target.closest("[data-card-screen]");
    if (sel) return;   // select hanteras i onchange nedan
    const b = e.target.closest("[data-card]"); if (!b) return;
    const act = b.dataset.card, id = b.dataset.id;
    const prefs2 = cardPrefs();
    if (act === "close") return closeSheet();
    if (act === "reset") { saveCardPrefs({}); toast("Korten är återställda"); render(); return cardsSheet(); }
    if (!CARD_DEFS[id]) return;
    prefs2[id] = prefs2[id] || {};
    if (act === "eye" && !CARD_DEFS[id].locked) prefs2[id].hidden = !isCardHidden(id, prefs2);
    if (act === "up" || act === "down") {
      const scr = cardScreen(id, prefs2), ids = cardsOnScreen(scr, prefs2);
      const i = ids.indexOf(id), j = act === "up" ? i - 1 : i + 1;
      if (j < 0 || j >= ids.length) return;
      [ids[i], ids[j]] = [ids[j], ids[i]];
      ids.forEach((x, n) => { prefs2[x] = prefs2[x] || {}; prefs2[x].order = n; });
    }
    saveCardPrefs(prefs2); render(); cardsSheet();
  };
  $("#sheet").onchange = (e) => {
    const sel = e.target.closest("[data-card-screen]"); if (!sel) return;
    const id = sel.dataset.cardScreen, prefs2 = cardPrefs();
    prefs2[id] = prefs2[id] || {};
    prefs2[id].screen = sel.value;
    const ids = cardsOnScreen(sel.value, prefs2).filter((x) => x !== id);
    prefs2[id].order = ids.length;   // sist på nya skärmen
    saveCardPrefs(prefs2); render(); cardsSheet(); load();
  };
}
async function loadMovedCards() {
  // Kort flyttade hit från en annan skärm behöver sin data även här.
  try {
    allCardDefs();
    const prefs = cardPrefs();
    const homes = new Set(Object.keys(CARD_DEFS)
      .filter((id) => cardScreen(id, prefs) === page && CARD_DEFS[id].home !== page)
      .map((id) => CARD_DEFS[id].home));
    for (const h of homes) {
      if (h === "hus" && !H) H = await api("home").catch(() => H);
      if (h === "hem") { if (!EN) EN = await api("energy").catch(() => EN); if (!FL) FL = await api("flow").catch(() => FL); loadSavings(); loadLights(); }
      if (h === "plan" && !PL) PL = await api("plan").catch(() => PL);
      if (h === "historik" && !HX) HX = await api("energyhistory?range=" + hxRange).catch(() => HX);
      if (h === "nyheter" && !NF) NF = await api("news/issues?lang=" + I18N.lang).then((d) => d.issues).catch(() => NF);
    }
  } catch {}
}
function carSegHtml() {
  if (!S || !S.cars || !S.cars.length) return "";
  const cur = (S.cars.find((x) => x.key === primary()) || S.cars[0]).key;
  return `<div class="seg carseg">${S.cars.map((c) => `<button data-a="swap" data-c="${c.key}" class="${c.key === cur ? "on" : ""}">${esc(c.name.split(" ")[0])} · ${c.soc ?? "–"} %</button>`).join("")}</div>`;
}
function pageBil() {
  if (!S) return `<div class="note" style="text-align:center;margin-top:20dvh">Laddar…</div>`;
  if (!S.cars.length) {
    if (S.ok === false) return `<div class="page"><section class="card"><div class="note">${esc(S.error || (S.health || []).join(" · ") || "Kunde inte hämta bilar.")}</div><button class="mini" data-a="retry" style="margin-top:10px">Försök igen</button><button class="mini" data-a="sendlog" style="margin-top:8px">📨 Skicka felrapport</button></section></div>`;
    return `<div class="page"><section class="card"><b>Inga bilar hittades</b><div class="note" style="margin-top:4px">Lägg till en bil i webbens inställningar (Utrustning → Entitetsväljare) om du vill styra elbilsladdning.</div><button class="mini" data-a="tab" data-v="hem" style="margin-top:10px">Gå till Hem</button></section></div>`;
  }
  // Klassisk stil behåller bilvalet sticky i sidan; mjuk/platt har det i
  // sidhuvudet bredvid "Bil" (render), så det aldrig scrollar bort.
  return `<div class="page">${CL() ? carSegHtml() : ""}${cardsHtml("bil")}</div>`;
}

function bilCardDefs() {
  if (!S || !S.cars || !S.cars.length) return;
  const main = S.cars.find((c) => c.key === primary()) || S.cars[0];
  const other = S.cars.find((c) => c !== main), simple = LS.get("ew_simple", "") === "1";
  registerCards("bil", [
    ["bil-huvud", "Huvudbil", () => hero(main)],
    ["bil-andra", "Andra bilen", () => (!simple && other ? compact(other) : ""), !!other],
    ["bil-prisgraf", "Elpris och laddning", () => planChart(S.price, S.cars)],
    ["bil-kostnad", "Laddat och vad det kostade", () => {
      const ec = EC && window.EWJournal ? EWJournal.evCostHtml(EC, { compact: true, unit: moneyUnit() }) : "";
      return ec && !simple ? `<section class="card">${ec}</section>` : "";
    }],
  ]);
}
// ---- Hus -------------------------------------------------------------------------------------------------------------------------
const MODE = { auto: "Auto", on: "Till", off: "Från" };
function seg(kind, cur, opts) { return `<div class="seg">${opts.map(([v, l]) => `<button data-a="home" data-k="${kind}" data-v="${v}" class="${cur === v ? "on" : ""}">${l}</button>`).join("")}</div>`; }
function gridChip(pw) {
  if (pw.net_w == null) return "";
  return pw.net_w < -50 ? `<span class="chip ok">Säljer ${effekt(-pw.net_w)}</span>` : `<span class="chip">Köper ${effekt(Math.max(0, pw.net_w))}</span>`;
}
function limitChip(pw) {
  if (pw.solar_limit_pct == null) return "";
  if (pw.solar_limit_pct >= 99.5) return `<span class="chip">SolarEdge: ingen begränsning</span>`;
  return `<span class="chip warn">SolarEdge begränsad till ${Math.round(pw.solar_limit_pct)} %${pw.price_now != null && pw.price_now <= 0 ? " (minuspris)" : ""}</span>`;
}
// Tillsatsen (elpatron) i värmepumpen: röd rad när den går, annars hur länge den gått idag (bara pumpar som rapporterar den)
function auxNote(a) {
  if (!a) return "";
  const t = a.today_min >= 60 ? `${Math.floor(a.today_min / 60)} h ${a.today_min % 60} min` : `${a.today_min} min`;
  if (a.on) return `<div class="note limnote">🔥⚡ Tillsats ${a.steps.join(" + ")} går${a.pct != null ? ` · ${a.pct} %` : ""} · idag ${t}${a.week_min ? ` · 7 dagar ${a.week_min >= 60 ? Math.floor(a.week_min / 60) + " h " + (a.week_min % 60) + " min" : a.week_min + " min"}` : ""}</div>`;
  const wk = a.week_min >= 60 ? `${Math.floor(a.week_min / 60)} h ${a.week_min % 60} min` : `${a.week_min || 0} min`;
  return a.today_min || a.week_min ? `<div class="note">Tillsats idag ${t} · 7 dagar ${wk}</div>` : "";
}
function awayNote(H) {
  if (H.away_why === "manual") return "Pumpen står i manuellt driftläge. Frostskyddet skickas inte till pumpen förrän det är av.";
  if (H.away_why === "shadow") return "Skuggläge är på. Läget sparas, men börvärdena skickas inte.";
  return `Borta frostskyddar huset till ${H.away_target ?? 15} °C, ${H.away_hw_block === "blocked" || H.away_hw_block === "user_block" ? "spärrar varmvattnet i pumpen" : "låter varmvattnet vila med sänkta temperaturer"}${H.has_spa === false ? "" : " och låter spabadet svalna"}. Hemma följer planen igen.${H.away_hw_block === "release_failed" ? " Varmvatten-spärren kunde inte hävas ännu. EnergyWizard försöker igen." : ""}`;
}
function dialCard(h) {
  // Mockens ratt: nedsänkt ränna med tick-märken, upphöjd inre skiva, ring-knopp.
  // Mitten visar måltemperaturen, bågen innertemperaturen; +/− är Varm/Sänkt
  // (samma riktiga lägen som chipsen under, aldrig en påhittad börvärdesskrivning).
  const frac = h.target == null ? 0 : Math.max(0, Math.min(1, (h.target - 16) / 10));
  const C = 2 * Math.PI * 79, ang = (135 + frac * 270) * Math.PI / 180;
  const kx = (Math.cos(ang) * 79).toFixed(1), ky = (Math.sin(ang) * 79).toFixed(1);
  const modeTxt = h.mode === "on" ? "Varm" : h.mode === "off" ? "Sänkt" : "Auto";
  return `<section class="card tile wide dialcard"><div class="rowh"><b>Måltemperatur</b><span class="small mut">Inne ${f1(h.inside)}° · ute ${f1(h.outside, 0)}°</span></div>
  <div class="dialwrap"><button class="rbtn" data-a="home" data-k="heat" data-v="off" aria-label="Sänkt" title="Sänkt">−</button>
  <div class="dial"><svg viewBox="0 0 204 204"><circle class="ticks" cx="102" cy="102" r="90"/><circle class="arc" cx="102" cy="102" r="79" transform="rotate(135 102 102)" stroke-dasharray="${C.toFixed(1)}" stroke-dashoffset="${(C * (1 - frac * 0.75)).toFixed(1)}"/></svg>
  <div class="knob" style="transform:translate(${kx}px,${ky}px)"></div>
  <div class="inner"><div class="small mut">Måltemperatur</div><div class="temp">${f1(h.target)}°</div><div class="sub2">${modeTxt} · pump ${h.pump_w != null ? effekt(h.pump_w) : "–"}${h.until ? ` · Auto om ${hwLeft(h.until)}` : ""}</div></div></div>
  <button class="rbtn" data-a="home" data-k="heat" data-v="on" aria-label="Varm" title="Varm">+</button></div>
  ${auxNote(h.aux)}${seg("heat", h.mode, [["auto", "Auto"], ["on", "Varm"], ["off", "Sänkt"]])}
  <div class="tilelink"><button class="link" data-a="rooms" style="padding:0;font-size:.82rem"><span>Värme inne</span> · <span>alla rum</span></button></div></section>`;
}
function husTiles() {
  if (!H) return null;
  const h = H.heat, w = H.water, sp = H.spa, pw = H.power;
  const pct = pw.limit_kw && pw.total_w != null ? Math.min(100, (pw.total_w / 1000 / pw.limit_kw) * 100) : 0;
  const spaLinks = `<div class="tilelink"><button class="link" data-a="spaready" style="padding:0;font-size:.82rem">${sp.ready_at ? `Klart ${esc(sp.ready_at)} (${f1(sp.ready_temp)}°) – ändra` : "Ställ in: klart kl…"}</button>${ROLE !== "guest" ? ` · <button class="link" data-a="spabath" style="padding:0;font-size:.82rem">Badtider${(sp.bath_windows || []).some((x) => x.on) ? ` (${(sp.bath_windows || []).filter((x) => x.on).length})` : ""}</button>` : ""}</div><div class="seg"><button data-a="spa" data-k="spa_auto" data-v="1" class="${!sp.force_heat && !sp.eco ? "on" : ""}" title="Följer sitt eget schema, som Home Assistant styr">Auto</button><button data-a="spa" data-k="spa_heat" data-v="${sp.force_heat ? 0 : 1}" class="${sp.force_heat ? "on" : ""}">Värm nu</button><button data-a="spa" data-k="spa_eco" data-v="${sp.eco ? 0 : 1}" class="${sp.eco ? "on" : ""}">Eco</button></div>`;
  const spaNote = `Mål ${f1(sp.target)}° · ${esc(sp.heater || "")}${sp.error && !/^(none|ok|null|unknown|unavailable)$/i.test(String(sp.error).trim()) ? ` · ${esc(sp.error)}` : ""}${sp.eco_actual && !sp.eco_manual ? " · Eco på (automatisk)" : ""}${sp.force_heat && sp.force_temp ? ` · Tillfällig ${f1(sp.force_temp)}°` : ""}${sp.force_heat_until ? ` · slutar ${new Date(sp.force_heat_until * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"})} · Auto om ${hwLeft(sp.force_heat_until)}` : sp.eco_until ? ` · Auto om ${hwLeft(sp.eco_until)}` : ""}`;
  const away = `<section class="card tile wide"><h4>Hemma eller borta</h4><div class="note">${awayNote(H)}</div>${seg("away", H.away ? "away" : "home", [["home", "Hemma"], ["away", "Borta"]])}
  <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px"><label class="note"><span>Hemkomst (valfritt)</span> <input type="datetime-local" id="away-return" value="${esc(awayFuture(H.away_return))}" min="${nowLocalMin()}" style="max-width:100%"></label>
  <button class="mini" data-a="awayreturn">Spara hemkomst</button>${H.away_return ? `<button class="mini" data-a="awayreturnclear">Ta bort hemkomst</button>` : ""}</div>
  <div class="note">Huset värms upp i tid före hemkomsten.</div></section>`;
  const effektKort = `<section class="card tile wide"><div style="display:flex;justify-content:space-between;align-items:baseline"><h4>Effekt nu</h4><span class="note">${pw.peak_enabled ? `Effektvakt på · gräns ${f1(pw.limit_kw)} kW${pw.peak_near_limit ? " · nära gränsen" : ""}` : "Effektvakt av"}</span></div><div class="v">${pw.total_w != null ? effektHtml(pw.total_w) : "–"}</div>${pw.total_w == null && pw.error ? `<div class="note">${esc(pw.error)}</div>` : ""}
    <div class="meter" ${pw.peak_enabled ? "" : 'style="opacity:.35"'}><i class="${pct > 85 ? "hi" : ""}" style="width:${pw.peak_enabled ? pct : 0}%"></i></div><div class="chips" style="justify-content:flex-start">${gridChip(pw)}${limitChip(pw)}<span class="chip">Elbil ${pw.ev_w != null ? effekt(pw.ev_w) : "–"}</span><span class="chip ${pw.solar_w > 100 ? "ok" : ""}">Sol ${pw.solar_w != null ? effekt(pw.solar_w) : "–"}</span><span class="chip ok">Sparat idag ${f1(pw.saving_today, 1)} ${moneyUnit()}</span></div></section>`;
  if (!CL()) return {
    ratt: () => dialCard(h),
    varmvatten: () => `<section class="card tile"><div class="tilehead"><div class="ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 3c3 4.5 6 8.2 6 11.5A6 6 0 0 1 6 14.5C6 11.2 9 7.5 12 3z"/></svg></div></div><h4>Varmvatten</h4><div class="v">${f1(w.temp, 0)}<small> °C</small></div><div class="note">COP ${f1(h.cop)}${w.until ? ` · Auto om ${hwLeft(w.until)}` : ""}</div>${seg("hotwater", w.mode, [["auto", "Auto"], ["on", "Till"], ["off", "Från"]])}</section>`,
    spabad: () => `<section class="card tile"><div class="tilehead"><div class="ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M2 9c2.5-2.5 5-2.5 7.5 0S14.5 11.5 17 9s3.5-2 5-.8M2 15c2.5-2.5 5-2.5 7.5 0s5 2.5 7.5 0 3.5-2 5-.8"/></svg></div></div><h4>Spabad</h4><div class="v">${f1(sp.temp)}<small> °C</small></div><div class="note">${spaNote}</div>${spaLinks}</section>`,
    borta: () => away, effekt: () => effektKort,
  };
  return {
    borta: () => away,
    varme: () => `<section class="card tile"><h4>Värme inne <button class="link" data-a="rooms" style="padding:0 0 0 6px;font-size:.8rem">alla rum</button></h4><div class="v">${f1(h.inside)}<small> °C</small></div><div class="note">Mål ${f1(h.target)}° · ute ${f1(h.outside, 0)}° · pump ${h.pump_w != null ? Math.round(h.pump_w) : "–"} W${h.until ? ` · Auto om ${hwLeft(h.until)}` : ""}</div>${auxNote(h.aux)}${seg("heat", h.mode, [["auto", "Auto"], ["on", "Varm"], ["off", "Sänkt"]])}</section>`,
    varmvatten: () => `<section class="card tile"><h4>Varmvatten</h4><div class="v">${f1(w.temp, 0)}<small> °C</small></div><div class="note">COP ${f1(h.cop)}${w.until ? ` · Auto om ${hwLeft(w.until)}` : ""}</div>${seg("hotwater", w.mode, [["auto", "Auto"], ["on", "Till"], ["off", "Från"]])}</section>`,
    spabad: () => `<section class="card tile wide"><h4>Spabad</h4><div class="v">${f1(sp.temp)}<small> °C</small></div><div class="note">${spaNote}</div>${spaLinks}</section>`,
    effekt: () => effektKort,
  };
}
function husCardDefs() {
  const t = husTiles(); if (!t) return;
  const defs = CL()
    ? [["hus-borta", "Hemma eller borta", t.borta], ["hus-varme", "Värme inne", t.varme, true, false, true],
       ["hus-varmvatten", "Varmvatten", t.varmvatten, true, false, true], ["hus-spabad", "Spabad", t.spabad],
       ["hus-effekt", "Effekt nu", t.effekt]]
    : [["hus-ratt", "Måltemperatur", t.ratt], ["hus-varmvatten", "Varmvatten", t.varmvatten, true, false, true],
       ["hus-spabad", "Spabad", t.spabad, true, false, true], ["hus-borta", "Hemma eller borta", t.borta],
       ["hus-effekt", "Effekt nu", t.effekt]];
  registerCards("hus", H && H.has_spa === false ? defs.filter((d) => d[0] !== "hus-spabad") : defs);
}
function pageHus() {
  if (!H) return `<div class="note" style="text-align:center;margin-top:20dvh">Laddar…</div>`;
  return `<div class="page">${cardsHtml("hus")}</div>`;
}
// ---- levande bilder i energikorten: styrka avgör storlek, glöd och fart ------------------------------------------------------------------
function sunViz(w, ref) {
  const kw = (w || 0) / 1000, p = Math.max(0, Math.min(1, kw / Math.max(3, (ref || 0) / 1000, 6))), dim = kw < 0.05;
  const dur = (26 - 20 * p).toFixed(1), rays = Array.from({ length: 12 }, (_, i) => { const a = i * 30; return `<line x1="50" y1="${(30 - 15 - 7 * p).toFixed(1)}" x2="50" y2="${(30 - 19 - 9 * p).toFixed(1)}" transform="rotate(${a} 50 30)"/>`; }).join("");
  return `<div class="viz sun${dim ? " dim" : ""}" aria-hidden="true"><svg viewBox="0 0 100 60" preserveAspectRatio="xMidYMid meet"><defs><radialGradient id="sg"><stop offset="0" stop-color="#fff3b0"/><stop offset=".6" stop-color="#fbbf24"/><stop offset="1" stop-color="#f97316"/></radialGradient></defs>
    <circle class="glow" cx="50" cy="30" r="${(13 + 17 * p).toFixed(1)}" style="animation-duration:${(3.4 - 1.6 * p).toFixed(1)}s;opacity:${(0.18 + 0.45 * p).toFixed(2)}"/><g class="rays" style="animation-duration:${dur}s;opacity:${(0.35 + 0.65 * p).toFixed(2)}">${rays}</g><circle cx="50" cy="30" r="${(7 + 6 * p).toFixed(1)}" fill="url(#sg)"/></svg></div>`;
}
function gridViz(net) {
  const kw = Math.abs(net || 0) / 1000, p = Math.max(0, Math.min(1, kw / 6)), idle = !net || Math.abs(net) < 50, sell = net < -50, dur = (2.4 - 1.8 * p).toFixed(2), col = sell ? "var(--acc, #22d3a0)" : "var(--warn, #fbbf24)";
  const chev = [0, 1, 2, 3].map((i) => `<path class="ch ${sell ? "l" : "r"}" d="M52 22 L60 30 L52 38" style="animation-duration:${dur}s;animation-delay:${(-i * Number(dur) / 4).toFixed(2)}s;stroke:${col}"/>`).join("");
  return `<div class="viz gridv${idle ? " dim" : ""}" aria-hidden="true"><svg viewBox="0 0 120 60" preserveAspectRatio="xMidYMid meet"><g class="pyl" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round"><path d="M12 8 L22 52 M32 8 L22 52 M14 20 H30 M16 32 H28 M10 14 H34"/></g>
    <g class="house" stroke="currentColor" fill="none" stroke-width="2" stroke-linejoin="round"><path d="M92 30 L106 18 L120 30 M95 28 V50 H117 V28"/></g>${idle ? '<path class="idle" d="M44 30 H84" stroke="currentColor" stroke-dasharray="3 5"/>' : chev}</svg></div>`;
}
// ---- Hem (Just nu) --------------------------------------------------------------------------------------------------------------
const SVP = [["today", "Idag"], ["week", "7 d"], ["month", "Månad"], ["all", "Totalt"]];
function svShown(p) {                                      // #881: Sparat är bara tajmningen, elstödet läggs inte på
  return {kr: p && p.saved_kr != null ? p.saved_kr : 0, support: 0};
}
let _ewOdoPrev = null;
function applyEwOdo() {
  const el = $("#ew-svnum");
  if (!el || !el.dataset) return;
  const text = el.dataset.val || "";
  const reduced = typeof window !== "undefined" && window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced || _ewOdoPrev === text || typeof requestAnimationFrame !== "function") { el.textContent = text; _ewOdoPrev = text; return; }
  const prev = _ewOdoPrev;
  _ewOdoPrev = text;
  const firstRoll = !prev;
  const seq = firstRoll ? "01234567890123456789" : "0123456789";
  const digits = seq.split("").map((n) => `<span>${n}</span>`).join("");
  let dIdx = 0;
  const html = [...text].map((ch, idx) => {
    if (ch < "0" || ch > "9") return `<span class="ew-odo-c">${ch === " " ? "&nbsp;" : ch}</span>`;
    const pCh = !firstRoll && prev[idx] >= "0" && prev[idx] <= "9" ? Number(prev[idx]) : 0;
    const to = firstRoll ? (10 + Number(ch)) : Number(ch);
    const delay = firstRoll ? (dIdx++ * 90) : (dIdx++ * 45);
    return `<span class="ew-odo-d"><span class="ew-odo-s" data-to="${to}" style="transform:translateY(-${pCh * 1.15}em);transition-delay:${delay}ms">${digits}</span></span>`;
  }).join("");
  el.innerHTML = `<span class="ew-odo">${html}</span>`;
  void el.offsetHeight;
  el.querySelectorAll(".ew-odo-s").forEach((s) => { s.style.transform = `translateY(-${Number(s.dataset.to) * 1.15}em)`; });
  clearTimeout(el._odoTimer);
  el._odoTimer = setTimeout(() => { if (el.isConnected && el.dataset.val === text) el.textContent = text; }, 1680 + dIdx * (firstRoll ? 90 : 45));
}
function savPills(b, u) {
  // Samma definition överallt: styrningens egen besparing (tajmning + spa) är huvudvärdet,
  // total nytta inkl. solel separat märkt. <30 räknade dygn samlar data, 30–59 uppskattad, 60+ fast.
  if (!b || !b.days) return "";
  const level = b.level || (b.days >= 60 ? "fixed" : b.days >= 30 ? "estimated" : "collecting");
  if (level === "collecting") return `<div class="sv-pills"><span class="sv-pill mut">samlar data, ${b.days} av 30 dygn</span></div>`;
  const est = level === "estimated";
  const stMon = est ? b.steering_monthly_estimated_kr : b.steering_monthly_kr;
  const totMon = est ? b.total_monthly_estimated_kr : b.monthly_kr;
  if (stMon == null && totMon == null) return "";
  const stYr = est ? b.steering_yearly_estimated_kr : b.steering_yearly_kr;
  const suspect = b.steering_suspect;
  const stMonTxt = suspect && suspect.monthly_low_kr != null
    ? `${f1(suspect.monthly_low_kr, 0)}–${f1(suspect.monthly_high_kr, 0)} ${u}`
    : stMon != null ? `≈ ${f1(stMon, 0)} ${u}` : "";
  return `<div class="sv-pills">
    ${stMonTxt ? `<span class="sv-pill"><span>${est ? "Uppskattad styrningsbesparing" : "Styrningsbesparing"}</span> <span><span data-noi18n>${stMonTxt}</span><span>/mån</span></span></span>` : ""}
    ${stYr != null ? `<span class="sv-pill mut"><span data-noi18n>≈ ${f1(stYr, 0)} ${u}</span><span>/år</span></span>` : ""}
    ${totMon != null && (stMon == null || Math.round(totMon) !== Math.round(stMon)) ? `<span class="sv-pill mut"><span>${est ? "total nytta inkl. solel (uppskattad)" : "total nytta inkl. solel"}</span> <span><span data-noi18n>≈ ${f1(totMon, 0)} ${u}</span><span>/mån</span></span></span>` : ""}
    ${est ? `<span class="sv-pill mut">${b.days} räknade dygn</span>` : ""}
    ${b.winter_rate ? `<span class="sv-pill mut">vintertakt — överskattar året</span>` : ""}
  </div>`;
}
function svLine() {                                       // besparingen på en rad – bara ägaren (servern svarar hidden för andra)
  if (ER() !== "owner" || !SV || !SV.ok) return "";
  const b = SV.benefit && SV.benefit.items && SV.benefit.items.length > 1 ? SV.benefit : null;
  const useHero = svPeriod === "all" && Boolean(b);
  const p = SV.periods[svPeriod] || SV.periods.week, shown = svShown(p);
  const krVal = useHero ? b.total_kr : shown.kr, pos = krVal >= 0;
  const numTxt = `${krVal > 0 ? "+" : krVal < 0 ? "−" : ""}${f1(Math.abs(krVal), 0)}`;
  const pct = !useHero && p.pct != null ? ` (${p.pct > 0 ? "+" : ""}${f1(p.pct, 0)} %)` : "";
  const extra = useHero ? "" : pct;
  const hasBenSup = Boolean(b && b.items && b.items.some((it) => it.key === "support"));
  const u = moneyUnit();
  const pillHtml = b ? savPills(b, u) : "";
  const pills = pillHtml
    ? pillHtml.replace("</div>", `<button class="link" data-a="benefit" style="margin-left:auto">Se alla poster</button></div>`)
    : (useHero && b ? `<div class="note svperiod"><button class="link" data-a="benefit">Se alla poster</button></div>` : "");
  const title = useHero ? (hasBenSup ? "Total ekonomisk nytta inkl. solel och elstöd" : "Total ekonomisk nytta inkl. solel") : "Sparat mot ett vanligt hushåll";
  // Netto-snittpris för vald period: (köpt kr inkl. avgifter − sålt kr) / köpta kWh, samma som wd.
  // Saknas köpta kWh är avg_net null och raden visas inte (aldrig 0); negativt visas ärligt.
  const avgNet = SV.money && SV.money[svPeriod] ? SV.money[svPeriod].avg_net : null;
  const avgNetHtml = avgNet == null ? "" : `<div class="note svperiod"><span>snittpris efter såld el</span> <span data-noi18n>${f1(avgNet, 2)} ${u}/kWh</span></div>`;
  // Jämförelsen med båda beloppen (Emil 2027-01-01: stapeln gick ej förstå):
  // samma köpta el, bara elpriset inkl. moms. paid_kr = ditt hus, +saved_kr = vanligt hushåll.
  const periodLbl = { today: "Idag hittills", week: "Senaste 7 dagarna", month: "Denna månad hittills", all: "Sedan start" }[svPeriod] || "";
  let compare = "";
  if (!useHero && p.paid_kr != null && p.saved_kr != null) {
    const paid = p.paid_kr, would = paid + p.saved_kr, mx = Math.max(Math.abs(paid), Math.abs(would), 1);
    const bar = (v, cls) => paid < 0 || would < 0 ? "" : `<span class="svbar ${cls}"><i style="width:${Math.max(2, Math.round(100 * v / mx))}%"></i></span>`;
    const amt = (v) => `<b data-noi18n>${v < 0 ? "−" : ""}${f1(Math.abs(v), 0)} ${u}</b>`;
    compare = `<div class="svcompare">
      <div class="svrow"><span>Vanligt hushåll utan styrning</span>${bar(would, "mut")}${amt(would)}</div>
      <div class="svrow"><span>Ditt hus betalade</span>${bar(paid, "")}${amt(paid)}</div>
      <div class="note"><span>Samma köpta el. Bara elpriset inkl. moms — nätavgift och skatt tillkommer lika för båda.</span> <span data-noi18n>(${f1(p.kwh || 0, 0)} kWh)</span></div>
    </div>`;
  }
  const hs = SV.hindsight;
  const hsHtml = hs && hs.pct != null ? `<div class="note svperiod"><span>Facit i efterhand</span>: <b data-noi18n>${f1(hs.pct, 0)} %</b> <span>av bästa möjliga tajmning senaste dygn <span data-noi18n>(${hs.days})</span></span> <button class="link" data-a="why">Varför gjorde huset så här?</button></div>` : `<div class="note svperiod"><button class="link" data-a="why">Varför gjorde huset så här?</button></div>`;
  return `<section class="card svline"><div><h4>${title}</h4><div class="v" style="color:${pos ? "var(--ok, var(--acc))" : "var(--bad)"}"><span id="ew-svnum" data-val="${numTxt}" data-noi18n>${numTxt}</span><small> ${u}${extra}</small></div></div>${avgNetHtml}
    <div class="seg">${SVP.map(([k, l]) => `<button data-a="svp" data-v="${k}" class="${k === svPeriod ? "on" : ""}">${l}</button>`).join("")}</div>${useHero ? "" : `<div class="note svperiod">${periodLbl}${p.days > 1 ? ` · ${p.days} dagar med data` : ""}</div>`}${compare}${pills}${hsHtml}${useHero ? "" : svSince()}</section>`;
}
function svSince() {                                      // sparat sedan EnergyWizard startade, alltid synligt (samma för alla)
  const a = SV && SV.periods && SV.periods.all;
  if (!a || !a.days || svPeriod === "all") return "";
  const b = SV.benefit && SV.benefit.items && SV.benefit.items.length > 1 ? SV.benefit : null;
  if (b && savPills(b, moneyUnit())) return "";  // redan visat i sv-pills ovan
  const hasSup = Boolean(b && b.items && b.items.some((it) => it.key === "support"));
  const v = b ? b.total_kr : a.saved_kr, lbl = b ? (hasSup ? "Total nytta inkl. solel och elstöd sedan start" : "Total nytta inkl. solel sedan start") : "Sedan start";
  return `<div class="note svperiod">${lbl}${a.since ? " (" + a.since + ")" : ""}: <b style="color:${v >= 0 ? "var(--ok, var(--acc))" : "var(--bad)"}">${v > 0 ? "+" : v < 0 ? "−" : ""}${f1(Math.abs(v), 0)} ${moneyUnit()}</b>${b ? ` <button class="link" data-a="benefit">Se alla poster</button>` : ""}</div>`;
}
const BEN_LBL = { timing: ["Prisstyrning av köpt el", "mot vanligt hushåll + kvällsladdning (17–21)"], solar_self: ["Solel som huset använt", "värderad till fullt köppris (nät, skatt, moms)"], solar_sold: ["Såld solel", "intäkt för el som exporterats"], spa_eco: ["Spabadets eco-styrning", "sparade kWh vid badtider (inkl. nät, skatt, moms)"], neg_export: ["Undviken minusprisexport", "strypt export när spotpriset var negativt"], support: ["Uppskattat elstöd", "ersättning för köpt el, betalas ut separat"] };
async function whySheet() {                        // bevisföring: facit + varför, på begäran
  const hs = SV && SV.hindsight;
  let d = null;
  try { d = await api("why"); } catch (e) { d = null; }
  const item = (it) => `<div class="plrow"><div class="plw">${esc(it.icon || "")}</div><div><b>${esc(it.label || "")}</b><div class="note">${esc(it.text || "")}</div></div></div>`;
  const cur = d && d.current && d.current.length ? d.current.map(item).join("") : `<div class="note">Inga beslut ännu. När motorn utvärderat huset visas besluten här.</div>`;
  const ch = d && d.changes && d.changes.length ? `<h4 style="margin-top:10px">Senaste beslutsväxlingarna</h4>` + d.changes.map((c) => `<div class="note" style="margin-top:6px"><b data-noi18n>${esc(String(c.at || "").slice(5, 16).replace("T", " "))}</b></div>` + (c.items || []).map(item).join("")).join("") : "";
  sheet(`<h3>Varför gjorde huset så här?</h3>
    ${hs && hs.pct != null ? `<div class="v" style="color:var(--acc)"><span data-noi18n>${f1(hs.pct, 0)} %</span><small> <span>av bästa möjliga tajmning senaste dygn <span data-noi18n>(${hs.days})</span></span></small></div>
    <div class="note">Samma köpta el och samma timpriser, billigaste timmarna i efterhand med timtak som dagens högsta timme. Komfort, batterislitage och solel ingår inte.</div>` : ""}
    ${d && d.shadow ? `<div class="note" style="margin-top:6px">Skuggläge: besluten simuleras, ingenting skickas skarpt.</div>` : ""}
    <div style="margin-top:8px">${cur}</div>${ch}
    <button class="mini" data-a="closesheet">Stäng</button>`);
}
function benefitSheet() {
  const b = SV && SV.benefit; if (!b) return;
  const sg = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
  const u = moneyUnit();
  const avg = savPills(b, u).replace('class="sv-pills"', 'class="sv-pills" style="margin:0 0 8px"');
  const hasSup = b.items && b.items.some((it) => it.key === "support");
  sheet(`<h3>${hasSup ? "Total nytta inkl. solel och elstöd sedan start" : "Total nytta inkl. solel sedan start"}${b.since ? " (" + b.since + ")" : ""}</h3>
    <div class="v" style="color:${b.total_kr >= 0 ? "var(--acc)" : "var(--bad)"};margin-bottom:6px">${sg(b.total_kr)}${f1(Math.abs(b.total_kr), 0)}<small> ${u}</small></div>
    ${avg}
    ${b.items.map((it) => `<div class="plrow"><div class="plw"><b>${sg(it.kr)}${f1(Math.abs(it.kr), 0)}</b></div><div><b>${BEN_LBL[it.key] ? BEN_LBL[it.key][0] : it.key}</b><div class="note">${BEN_LBL[it.key] ? BEN_LBL[it.key][1] : ""}${it.kwh ? " · " + f1(it.kwh, 0) + " kWh" : ""}</div></div></div>`).join("")}
    ${b.flexible ? `<div class="note" style="margin-top:6px">Varav sol som gick till elbil och spabad: ${f1(b.flexible.kr, 0)} ${u} (${f1(b.flexible.ev_kwh, 0)} kWh elbil, ${f1(b.flexible.spa_kwh, 0)} kWh spabad).</div>` : ""}
    ${b.steering_suspect ? `<div class="note" style="margin-top:6px;color:var(--bad)">Styrningsnyttan är över 0,75 ${u} per köpt kWh, så köpta kWh kan vara undermätta (fel mätare eller skala). Därför visas styrningen som intervall tills mätaren verifierats, inte som en exakt siffra.</div>` : ""}
    ${b.solar_suspect ? `<div class="note" style="margin-top:6px;color:var(--bad)">Solgivaren verkar visa fel (produktion på natten eller orimligt höga värden), så orimliga dygn räknas inte in i solposten. Kontrollera att effektgivaren visar watt, inte ackumulerad energi i kWh.</div>` : ""}
    <div class="note" style="margin-top:6px">Prisstyrning och eco-styrning är det EnergyWizard styr. Solposterna är vad solcellerna ger, och summan lägger ihop alla poster.</div>
    ${b.support_pending ? `<div class="note" style="margin-top:6px">Spotpriserna saknades för minst en månad med elstöd, och den är inte med i summan.</div>` : ""}
    ${supportRuleText()}
    <button class="mini" data-a="closesheet">Stäng</button>`);
}
function autoSharpCard() {                            // auto-skarpt om 7 dagar (auto_sharp.py), bara ägaren via SV
  const st = ER() === "owner" && SV && SV.auto_sharp;
  if (!st || !st.visible) return "";
  const when = st.due_at ? new Date(st.due_at * 1000).toLocaleDateString() : "";
  const reasons = (st.reason_texts || []).map((t) => `<div><span>${esc(t)}</span></div>`).join("");
  let body;
  if (st.probe_running) {
    body = `<div class="note" style="margin-top:6px"><span>Provskrivning pågår. Skarp styrning slås på först när provet är grönt.</span></div>`;
  } else if (st.state === "postponed") {
    body = `<div class="note" style="margin-top:6px"><span>Allt ser inte bra ut just nu, så skarp styrning slogs inte på. EnergyWizard försöker igen när det är löst.</span></div>
      <div class="note" style="margin-top:6px">${reasons}</div>`;
  } else {
    body = `<div class="note" style="margin-top:6px"><span>Allt ser bra ut. Skarp styrning slås på automatiskt om 7 dagar om du inte säger annat.</span> (<b data-noi18n>${esc(when)}</b>)</div>
      <div class="note" style="margin-top:6px"><span>EnergyWizard har kontrollerat utrustningen, elmätaren, huvudsäkringen och planen. Ingenting styrs skarpt förrän dess, och provskrivningen körs innan påslaget. Lås, larm och garage rörs aldrig.</span></div>
      ${reasons ? `<div class="note" style="margin-top:6px">${reasons}</div>` : ""}`;
  }
  const pumpNote = (st.shadowed_controls || []).length
    ? `<div class="note" style="margin-top:6px"><span>Overifierad värmepump förblir i skuggläge tills du bekräftar den.</span></div>` : "";
  return `<section class="card"><h4>⚡ <span>Skarp styrning slås på automatiskt</span></h4>${body}${pumpNote}
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
      <button class="mini" data-a="autosharpnow" style="font-weight:700">Slå på skarpt nu</button>
      <button class="mini" data-a="autosharpoptout" style="font-weight:700">Stanna i skuggläge</button>
    </div></section>`;
}
function shadowReportCard() {                            // beslutet efter 14 dygn + skugglägesrapport 30/60 (shadow_report.py), bara ägaren via SV
  const st = ER() === "owner" && SV && SV.shadow_report;
  if (st && !st.dismissed && st.decision) return shadowDecisionCard(st);
  const r = st && !st.dismissed && st.report;
  if (!r) return "";
  const u = moneyUnit();
  const steering = Math.round(r.steering_monthly_kr), total = Math.round(r.total_monthly_kr);
  const first = r.estimated
    ? `Vi har räknat på ${r.days} dygn i ditt hus. Styrningsbesparingen uppskattas till ca ${steering} ${u}/mån, räknat mot ett vanligt hushåll utan styrning.`
    : `Vi har räknat på ${r.days} dygn i ditt hus. Styrningsbesparingen är ca ${steering} ${u}/mån, räknat mot ett vanligt hushåll utan styrning.`;
  return `<section class="card"><h4>📊 Din rapport efter ${r.milestone} dygn i skuggläge</h4>
    <div class="note" style="margin-top:6px"><span>${first}</span> <span>Total nytta inkl. solel är ca ${total} ${u}/mån, där solel och elstöd räknas separat.</span></div>
    <div class="note" style="margin-top:6px"><span>EnergyWizard har ännu inte styrt något i skuggläget.</span> <span>Slå på skarp styrning i webdashboarden så börjar den flytta värme, laddning och varmvatten till billiga timmar automatiskt.</span> <span>Molnplaneringen är på från början, anonymt och utan e-post. Gratis under öppen beta, låg avgift på sikt.</span></div>
    <button class="mini" data-a="shadowreportx" style="margin-top:8px">Inte nu</button></section>`;
}
function shadowDecisionCard(st) {                        // variant A "Beslutet först": simulering med intervall, aldrig fakta
  const d = st.decision, u = moneyUnit();
  const row = (label, val) => `<div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:4px 0;border-top:1px solid var(--line,#d7e3ef)"><span>${label}</span><b>${val}</b></div>`;
  let body;
  if (d.insufficient_data) {
    body = `<div class="note" style="margin-top:6px"><span>EnergyWizard har räknat i 14 dygn men har för lite mätdata för en ärlig siffra än.</span> <span>Stanna i skuggläge 14 dygn till så räknar den vidare, eller granska verifieringen och slå på skarp styrning ändå.</span></div>`;
  } else {
    const comfort = d.comfort && (d.comfort.indoor_min != null || d.comfort.indoor_max != null)
      ? `<span>Komfortgränserna du satt, ${d.comfort.indoor_min ?? "–"}–${d.comfort.indoor_max ?? "–"} °C inne, hade gällt hela perioden.</span>`
      : `<span>Komfortgränser sätter du i verifieringen innan skarp styrning startar.</span>`;
    body = `<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin:4px 0">
        <span style="font-size:1.8rem;font-weight:800;color:var(--acc)">ca ${Math.round(d.steering_14d_kr)} ${u}</span>
        <span class="note"><span>hade styrningen sparat på 14 dygn</span> (${Math.round(d.steering_14d_low_kr)}–${Math.round(d.steering_14d_high_kr)} ${u} <span>med osäkerhet</span>)</span>
      </div>
      <div class="note">${d.steering_monthly_kr != null ? `<span>Det motsvarar ca ${Math.round(d.steering_monthly_low_kr)}–${Math.round(d.steering_monthly_high_kr)} ${u}/mån.</span>` : `<span>samlar data, ${d.counted_days} av 30 dygn</span>`} <span>Räknat på ${d.counted_days} räknade dygn i skuggläge mot ett vanligt hushåll utan styrning.</span> <span>EnergyWizard har ännu inte styrt något i skuggläget.</span></div>
      ${row(`<span>Styrning (simulering)</span>`, `ca ${Math.round(d.steering_14d_kr)} ${u}`)}
      ${d.solar_14d_kr != null ? row(`<span>Solel, räknas separat</span>`, `ca ${Math.round(d.solar_14d_kr)} ${u}`) : ""}
      ${d.support_14d_kr != null ? row(`<span>Elstöd, räknas separat</span>`, `ca ${Math.round(d.support_14d_kr)} ${u}`) : ""}
      ${d.total_benefit_14d_kr != null ? row(`<span>Total nytta (styrning + solel, utan elstöd)</span>`, `ca ${Math.round(d.total_benefit_14d_kr)} ${u}`) : ""}
      <div class="note" style="margin-top:6px"><span>Komforten hålls:</span> ${comfort} <span>I skuggläge har EnergyWizard inte styrt, så komforten hittills är husets egen.</span></div>`;
  }
  return `<section class="card"><div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <h4 style="margin:0">🕶️ <span>14 dygn i skuggläge – dags att bestämma</span></h4>
      <span style="font-size:.75rem;font-weight:700;letter-spacing:.04em;border:1.5px solid var(--acc);color:var(--acc);border-radius:999px;padding:2px 10px">SIMULERING</span>
    </div>${body}
    <div class="note" style="margin-top:6px"><span>Granska verifieringen i webdashboarden för att slå på skarp styrning.</span></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><button class="mini" data-a="shadowreportextend">Stanna i skuggläge 14 dygn till</button><button class="mini" data-a="shadowreportx">Inte nu</button></div></section>`;
}
function svBattery() {                                   // #398: vad styrningen gav utöver batteriet i självförbrukningsläge
  const b = SV && SV.battery_vs_selfuse && SV.battery_vs_selfuse[svPeriod];
  if (!b) return "";
  const s = b.saved;
  return `${s > 0 ? "+" : s < 0 ? "−" : ""}${f1(Math.abs(s), 0)} ${moneyUnit()} mot självförbrukning`;
}
function planNow() {                                   // vad görs nu och varför (per enhet, ur motorns beslut) + nästa steg i planen
  const now = (EN && EN.now) || [], nxt = PL ? (PL.items || []).find((i) => !i.active) : null;
  if (!now.length && !nxt) return PL ? `<section class="card plannow" role="button" tabindex="0" data-a="nowsheet"><div class="small acc">Nästa steg</div><div class="note">${(PL.headline_parts || [PL.headline]).map(part => `<span>${esc(part)}</span>`).join("")}</div></section>` : "";
  // unslop 2026-11: etikett till vänster, hela meningen till höger (ingen emoji, inget "…")
  const rows = CL()
    ? now.slice(0, 3).map((i) => `<div class="pnrow"><span class="pnl">${esc(i.icon)}</span><span><b>${esc(i.label)}</b><span class="note"> ${esc(i.text)}</span></span></div>`).join("")
    : now.slice(0, 3).map((i) => `<div class="pnrow2"><span class="pnk">${esc(i.label)}</span><span>${esc(i.text)}</span></div>`).join("");
  const later = !nxt ? "" : CL()
    ? `<div class="pnrow"><span class="pnl pnl-t">Sen</span><span><b>${esc(nxt.title.replace(/^[^\p{L}\p{N}]+/u, ""))}</b><span class="note"> ${esc(nxt.when)}</span></span></div>`
    : `<div class="pnrow2"><span class="pnk">Sen</span><span>${esc(nxt.title.replace(/^[^\p{L}\p{N}]+/u, ""))} <span class="note">${esc(nxt.when)}</span></span></div>`;
  return `<section class="card plannow" role="button" tabindex="0" data-a="nowsheet"><div class="small acc">Nästa steg</div>${rows}${later}</section>`;
}
async function roomsSheet() {                            // "alla rum": de valda innegivarna, live (api/rooms)
  sheet(`<h3>Rum</h3><div class="note">Laddar…</div>`);
  let d; try { d = await api("rooms"); } catch (e) { sheet(`<h3>Rum</h3><div class="note">${esc(e.message)}</div>`); return; }
  const rows = (d.rows || []).map((r) => `<div class="plrow"><div style="flex:1">${esc(r.name)}</div><b>${f1(r.temp)} °</b></div>`).join("");
  sheet(`<h3>Rum</h3>${rows || `<div class="note">Inga innegivare valda. Välj dem under Inställningar på webben (Givare).</div>`}
    ${d.humidity != null ? `<div class="note" style="margin-top:8px">Luftfuktighet ${d.humidity} %</div>` : ""}<div class="crow"><button class="mini" data-a="closesheet">Stäng</button></div>`);
}
// Gästbil (#131): en bil som inte finns i installationen laddas på den här laddboxen - hur mycket och ev. när klar
const hhmm = (t) => new Date(t).toTimeString().slice(0, 5);
function guestSheet(c) {
  const g = c.guest;
  sheet(`<h3>Gästbil på ${esc(c.name)}s laddbox</h3>
    <div class="note">För en bil som inte är din: ingen laddnivå behövs. Säg hur mycket den ska få, och om den ska vara klar till en viss tid laddas de billigaste timmarna fram till dess. Avslutas av sig själv när kabeln dras ur.</div>
    <div class="seg guestseg" style="margin-top:10px">${[5, 10, 20, 30, 50].map((k) => `<button data-gk="${k}" class="${(g ? g.kwh : 20) == k ? "on" : ""}">${k} kWh</button>`).join("")}</div>
    <div class="setrow"><span>Klar till (valfritt)</span><input class="hhmm" type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" id="guntil" value="${esc(g && g.until ? hhmm(g.until) : "")}"></div>
    <div class="crow"><button class="mini" id="gstart">${g ? "Ändra" : "Starta"}</button>${g ? `<button class="mini" id="gstop">Avsluta gästläget</button>` : ""}<button class="mini" data-a="closesheet">Stäng</button></div>`);
  let kwh = g ? g.kwh : 20;
  document.querySelectorAll("[data-gk]").forEach((b) => b.onclick = () => { kwh = +b.dataset.gk; document.querySelectorAll("[data-gk]").forEach((x) => x.classList.toggle("on", x === b)); });
  document.getElementById("gstart").onclick = async () => { try { const r = await api(`car/${c.key}/guest`, { kwh, until: document.getElementById("guntil").value || null }); toast(r.msg); closeSheet(); load(); } catch (e) { toast(e.message); } };
  const st = document.getElementById("gstop"); if (st) st.onclick = async () => { try { const r = await api(`car/${c.key}/guest`, { off: true }); toast(r.msg); closeSheet(); load(); } catch (e) { toast(e.message); } };
}
function nowSheet() {
  const now = (EN && EN.now) || [];
  sheet(`<h3>Vad görs nu – och varför</h3>${now.length ? now.map((i) => `<div class="plrow"><div style="flex:none;font-size:1.2rem">${esc(i.icon)}</div><div><b>${esc(i.label)}</b><div class="note">${esc(i.text)}</div></div></div>`).join("") : '<div class="note">Inget beslut loggat de senaste minuterna.</div>'}
    <div class="crow"><button class="mini" data-a="tab" data-v="plan">Hela planen</button><button class="mini" data-a="closesheet">Stäng</button></div>`);
}
function ljusRow() {
  if (!can("lights") || !LJ || !LJ.configured) return "";       // inga valda lampor -> inga lampknappar (#134)
  // Valda grupper från Lampor-fliken i wd; utan val det gamla fönster/uppe/godnatt.
  const btns = LJ.buttons || [];
  if (btns.length) {
    return `<div class="ljquick">${btns.map((b) => b.id === "windows"
      ? `<button class="mini" data-a="lights" data-v="windows_on">Tänd fönster</button><button class="mini" data-a="lights" data-v="windows_off">Släck fönster</button>`
      : b.id === "up"
        ? `<button class="mini" data-a="lights" data-v="up_on">Tänd uppe</button><button class="mini night" data-a="lights" data-v="goodnight">Godnatt</button>`
        : `<button class="mini" data-a="lights" data-v="group:${esc(b.id)}:on">Tänd ${esc(b.name)}</button><button class="mini" data-a="lights" data-v="group:${esc(b.id)}:off">Släck ${esc(b.name)}</button>`).join("")}</div>`;
  }
  return `<div class="ljquick">${LJ.has_windows ? `<button class="mini" data-a="lights" data-v="windows_on">Tänd fönster</button><button class="mini" data-a="lights" data-v="windows_off">Släck fönster</button>` : ""}${LJ.has_up ? `<button class="mini" data-a="lights" data-v="up_on">Tänd uppe</button><button class="mini night" data-a="lights" data-v="goodnight">Godnatt</button>` : ""}</div>`;
}
// ---- Hemskärmens rutor (2026-11-06): fyra kompakta rutor i stället för två stora (sol/nät), så att det man oftast
// vill veta syns direkt: inne och värmepump, nätet, sol eller varmvatten, och batteri eller nästa billiga timme. ----
const MODE_TXT = { CHEAP: "värmer", COMFORT: "normal", EXPENSIVE: "sänkt", SOLAR: "solvärme" };
function nextCheap() {                                      // billigaste hela timmen de närmaste 12 h, ur planens priser
  const sl = (PC && PC.slots) || [], now = Date.now(); let best = null;
  for (let i = 0; i + 3 < sl.length; i++) {
    const t = Date.parse(sl[i].t); if (t < now - 15 * 60e3 || t > now + 12 * 3600e3) continue;
    const ps = sl.slice(i, i + 4).map((x) => x.price); if (ps.some((x) => x == null)) continue;
    const avg = ps.reduce((a, b) => a + b, 0) / 4; if (!best || avg < best.avg) best = { avg, t };
  }
  return best;
}
const qt = (a, label, value, sub, extra = "") => `<section class="card qt" ${a}><h4>${label}</h4><div class="qv">${value}</div><div class="qs">${sub || "&nbsp;"}</div>${extra}</section>`;
function quickGrid(s, g, net, flowShown) {             // flowShown: nät och sol syns redan i "Just nu"
  const h = (EN && EN.house) || {}, b = EN && EN.battery, hh = (t) => new Date(t).toTimeString().slice(0, 5);
  const tiles = [];
  tiles.push(qt('data-a="tab" data-v="hus"', "Inne", h.inside != null ? `${f1(h.inside)}<small>°C</small>` : "–",
    [h.target != null ? `mål ${f1(h.target, 0)}°` : "", h.mode ? (MODE_TXT[h.mode] || h.mode.toLowerCase()) : ""].filter(Boolean).join(" · ")));
  if (!flowShown) tiles.push(qt('data-a="insights"', "Nät", net == null ? "–" : `${net < -50 ? "−" : ""}${f1(Math.abs(net) / 1000)}<small> kW</small>`,
    `${net == null ? "" : net < -50 ? "säljer" : "köper"}${g.price != null ? ` · ${f1(g.price, 2)} ${moneyUnit()}` : ""}`));
  const sunUp = (s.w != null && s.w > 50) || (s.forecast_w != null && s.forecast_w > 100);
  if (flowShown) { /* sol, nät, varmvatten och batteri syns redan i "Just nu" */ }
  else if (sunUp || h.water == null) tiles.push(qt('data-a="solarsheet"', "Sol", s.w != null ? `${f1(s.w / 1000)}<small> kW</small>` : "–", s.today_kwh != null ? `idag ${f1(s.today_kwh, 0)} kWh` : ""));
  else tiles.push(qt('data-a="tab" data-v="hus"', "Varmvatten", `${f1(h.water, 0)}<small>°C</small>`, h.running ? "pumpen går" : "pumpen vilar"));
  if (flowShown) { /* billigaste timmen syns i planen under */ }
  else if (b && b.soc != null) tiles.push(qt('data-a="insights"', "Batteri", `${b.soc}<small> %</small>`, b.w == null ? "" : b.w > 30 ? `laddar ${f1(b.w / 1000)} kW` : b.w < -30 ? `laddar ur ${f1(-b.w / 1000)} kW` : "vilar"));
  else { const c = nextCheap(); tiles.push(qt('data-a="tab" data-v="plan"', "Billigast", c ? `${hh(c.t)}` : "–", c ? `${f1(c.avg, 2)} ${moneyUnit()}/kWh` : "")); }
  if (ER() === "owner" && SV && SV.ok) {                  // besparingen som ruta; tryck = nästa period (idag → 7 d → månad)
    const ks = SVP.map(([k]) => k), i = Math.max(0, ks.indexOf(svPeriod)), p = SV.periods[svPeriod] || SV.periods.week, nxt = ks[(i + 1) % ks.length];
    const lbl = (SVP.find(([k]) => k === svPeriod) || [, ""])[1], shown = svShown(p);
    tiles.push(qt(`data-a="svp" data-v="${nxt}"`, `Sparat · ${lbl}`, `<span style="color:${shown.kr >= 0 ? "var(--ok, var(--acc))" : "var(--bad)"}">${shown.kr > 0 ? "+" : shown.kr < 0 ? "−" : ""}${f1(Math.abs(shown.kr), 0)}</span><small> ${moneyUnit()}</small>`,
      svBattery() || (p.pct != null ? (p.pct > 0 ? `+${f1(p.pct, 0)} % billigare` : p.pct < 0 ? `${f1(-p.pct, 0)} % dyrare` : "samma pris") : "")));
  }
  if (EN && EN.today_kwh != null) tiles.push(qt('data-a="tab" data-v="historik"', "Idag", `${f1(EN.today_kwh, 0)}<small> kWh</small>`, "förbrukat hittills"));
  return `<div class="qgrid">${tiles.join("")}</div>`;
}
function carsRow() {                                        // bilarnas laddnivå på en rad (tryck = Bil-fliken)
  const cars = (S && S.cars) || []; if (!cars.length) return "";
  // en bricka per bil: namn, laddnivå och en tunn laddstapel (grön när den laddar)
  return `<div class="carsrow" role="button" tabindex="0" data-a="tab" data-v="bil">${cars.map((c) => `<div class="card cr${c.charging ? " on" : ""}"><div class="crh"><b>${esc(c.name.split(" ")[0])}</b>
    <span class="crs">${c.soc != null ? c.soc + "<small>%</small>" : "–"}</span></div><div class="crbar"><i style="width:${Math.max(0, Math.min(100, c.soc || 0))}%"></i></div>
    <div class="crn">${c.charging ? `laddar ${f1(c.power_kw)} kW` : !c.home ? "borta" : c.plugged ? "inkopplad" : "hemma"}</div></div>`).join("")}</div>`;
}

// ---- "Just nu" (2026-11-07, Emil: framsidan ska tydligt visa vad som sker just nu, som webbens Översikt) ----
// Källorna till vänster (sol, nät, batteri), huset i mitten, det som drar el till höger. Varje ruta: stor siffra och
// ett statusord. Prickarna rör sig åt det håll elen går. Bara det huset har (live_flow.py).
const FL_TAB = { sol: ["solarsheet"], nat: ["insights"], batteri: ["battery"], varmepump: ["tab", "hus"], varmvatten: ["tab", "hus"], spabad: ["tab", "hus"] };
function flowCard() {                    // delad med webbens Översikt (smartbox/static/liveflow.js) - samma bild och regler
  if (!FL || !FL.ok || !FL.nodes || !window.EWLiveFlow) return "";
  const attrs = (n) => { const t = n.key.startsWith("ev_") ? ["tab", "bil"] : (FL_TAB[n.key] || ["tab", "hus"]); return `data-a="${t[0]}"${t[1] ? ` data-v="${t[1]}"` : ""}`; };
  // "Ladda nu" (fast ampere) går före planen: utan märkning ser en bil som laddar dyrt ut som ett misstag (Emil 2026-11-20)
  const manual = new Set(((S && S.cars) || []).filter((c) => c.mode === "manual").map((c) => "ev_" + c.key));
  FL.nodes.forEach((n) => { n.manual = manual.has(n.key); });
  return `<section class="card flowcard"><div class="flh"><b>Just nu</b><span class="small acc">Energiflöden</span></div>${EWLiveFlow.svg(FL, { compact: true, mock: !CL(), icons: CL(), attrs, hubAttrs: 'data-a="insights"' })}</section>`;
}

// ---- Veckobrevet (2026-11-24, Emil): en liten rad längst ner på Hem; anmälan görs i ett ark så att inget skrivs in i en sida som ritas om ----
function newsLine() {
  if (isNativeApp()) return "";   // ingen nyhetsbrevsbanner på Hem i Android-appen (anmälan finns kvar under Nyheter)
  if (ER() !== "owner" || !NEWS || NEWS.status !== "none" || NEWS.dismissed) return "";
  return `<section class="card newsline" role="button" tabindex="0" data-a="newsopen"><span>Vill du få de senaste nyheterna om EnergyWizard i din inkorg, varje torsdag?</span><b>Anmäl</b><button class="nlx" data-a="newsx" aria-label="Dölj">×</button></section>`;
}
function newsSheet(msg) {
  const st = NEWS || { status: "none" }, em = esc(st.email || "");
  const body = st.status === "confirmed"
    ? `<div class="note">Du får veckobrevet till <b>${em}</b> varje torsdag kl 11.</div><div class="crow"><button class="mini" data-a="newscancel">Avsluta prenumerationen</button><button class="mini" data-a="closesheet">Stäng</button></div>`
    : st.status === "pending"
      ? `<div class="note">Vi har skickat ett mejl till <b>${em}</b>. Klicka på länken i mejlet för att bekräfta. Hittar du det inte, titta i skräpposten.</div><div class="crow"><button class="mini" data-a="newscancel">Ändra adress</button><button class="mini" data-a="closesheet">Stäng</button></div>`
      : `<div class="note">En kort sammanfattning av nyheterna i EnergyWizard, varje torsdag kl 11. Du skriver bara in din e-postadress och bekräftar via ett mejl. Du kan avsluta när du vill med länken i varje brev.</div>
         <div class="setrow"><input id="newsmail" type="email" inputmode="email" autocomplete="email" placeholder="din@epost.se" style="flex:1;min-width:0"></div>
         <div class="note" style="margin-top:6px">Personuppgiftsansvarig är EnergyWizards skapare. Adressen används bara för veckobrevet, lämnas inte vidare och raderas när du avslutar. Den kopplas inte till telemetrin.</div>
         <div class="crow"><button class="mini" data-a="newssub">Anmäl</button><button class="mini" data-a="closesheet">Stäng</button></div>`;
  sheet(`<h3>Veckobrev med nyheter</h3>${msg ? `<div class="note" style="color:var(--bad)">${esc(window.I18N ? I18N.tr(msg) : msg)}</div>` : ""}${body}`);
}
// ---- Nyheter (2026-11-24, Emil): veckobreven som en egen flik för alla roller (api/news/issues, samma text som i mejlet) ----
let NF = null;
function nyheterCardDefs() {
  registerCards("nyheter", [
    ["nyh-anmalan", "Veckobrev med nyheter", () => (ER() === "owner" && NEWS && NEWS.status === "none"
      ? `<section class="card newsline" role="button" tabindex="0" data-a="newsopen"><span>Få nyheterna i din inkorg, varje torsdag kl 11.</span><b>Anmäl</b></section>` : ""), ER() === "owner"],
    ["nyh-lista", "Nyheter", () => {
      if (!NF) return "";
      if (!NF.length) return `<section class="card"><div class="note">Inga veckobrev ännu. Det första kommer på en torsdag kl 11.</div></section>`;
      return NF.map((i) => `<section class="card nyh" data-noi18n><h4>${esc(I18N.tr("Vecka"))} ${esc(String(i.id).split("-w")[1] || "")}${i.period ? ` · ${esc(i.period)}` : ""}</h4>
    ${(i.items || []).map(([t, x]) => `<div class="nyr"><b>${esc(t)}</b><div class="note">${esc(x)}</div></div>`).join("")}
    ${i.versions ? `<div class="note" style="margin-top:6px">${esc(I18N.tr("version"))} ${esc(i.versions)}</div>` : ""}</section>`).join("");
    }],
  ]);
}
function pageNyheter() {
  if (!NF) return `<div class="page"><div class="note" style="text-align:center;margin-top:20dvh">Laddar…</div></div>`;
  return `<div class="page">${cardsHtml("nyheter")}</div>`;
}
function nextStepCard() {                       // exakt nästa steg (punkt 3), bara ägaren via SV
  const step = ER() === "owner" && SV && SV.next_step;
  const rows = {
    connect_pump: ["🌡️", "Nästa steg: värmepumpen saknar adress",
      "EnergyWizard hittade Thermia-pumpen men fick aldrig adressen till Husdata-boxen, så den kan varken läsa eller styra pumpen. Sök Husdata på nätverket så sparas adressen automatiskt. Hittas den inte kan du skriva in Husdata-boxens IP-adress själv (den syns i routerns enhetslista)."],
    connect_pump_setpoint: ["🌡️", "Nästa steg: värmepumpen saknar börvärde",
      "EnergyWizard läser värmepumpen, men inget rumsbörvärde eller kurvförskjutning är vald, så värmen kan inte styras ännu. Öppna webdashboarden, sök i mitt hem igen, eller välj pumpens rumsbörvärde (number eller climate) under Inställningar → Utrustning."],
    connect_meter: ["🔌", "Nästa steg: koppla elmätaren",
      "Utan elmätare kan EnergyWizard inte skydda huvudsäkringen eller visa din verkliga besparing i kr."],
    choose_fuse: ["⚡", "Nästa steg: välj huvudsäkringens storlek",
      "Storleken är ett standardvärde som ingen valt för ert hus. Välj storleken som sitter i elcentralen — fel storlek ger fel skydd. Storlekarna finns i kortet nedan."],
    verify_sharp: ["🧪", "Nästa steg: verifiera skarp styrning",
      "Skarp styrning står på, men den har aldrig verifierats och inget kommando har bekräftats ännu. Gå igenom verifieringen — provskrivningen (skicka, läsa tillbaka, sätta tillbaka) ingår i trycket, så du ser exakt om styrningen når fram."],
    approve_equipment: ["🏠", "Nästa steg: godkänn din utrustning",
      "Ingen styrbar utrustning är godkänd ännu, så EnergyWizard kan inte styra något. Öppna webdashboarden, sök i ditt hem och godkänn det som hittas."],
    connect_planner: ["🧭", "Nästa steg: anslut molnplaneringen",
      "Huset väntar på molnplaneringen men planeraren har aldrig anropats, så ingen plan räknas ännu. Ett tryck ansluter anonymt utan e-post. Skuggläget ändras inte — ingenting styrs förrän du själv slår på skarp styrning."],
    turn_sharp: ["⚡", "Nästa steg: slå på skarp styrning",
      "Utrustningen är på plats men huset går i skuggläge, så ingenting styrs ännu. Gå igenom verifieringen i webdashboarden och slå på skarp styrning."],
    system_test: ["🧪", "Nästa steg: kör systemtestet",
      "Skarp styrning är på men inget kommando har bekräftats av Home Assistant på över ett dygn. Kör systemtestet i webdashboarden under System så ser du exakt vilken enhet som inte svarar."],
    fix_sensor: ["🛑", "Nästa steg: givaren som pausar styrningen",
      (step && (step.text || step.detail)) || "Skarp styrning är pausad för den berörda styrningen tills givaren lever igen. Husets egen grundstyrning fortsätter, och styrningen återupptas av sig själv när givaren svarar."],
  };
  const r = step && rows[step.id];
  if (!r) return "";
  const pumpAction = step.id === "connect_pump"
    ? `<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">
        <button class="mini" id="pumpsearch" style="font-weight:700">Sök Husdata på nätverket</button>
        <input id="pumpip" type="text" inputmode="decimal" autocomplete="off"
          placeholder="Husdata-boxens IP-adress" aria-label="Husdata-boxens IP-adress"
          value="${esc(window._pumpIp || "")}"
          style="flex:1 1 160px;min-width:0;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--txt)">
        <button class="mini" id="pumpsave" style="font-weight:700">Spara adressen</button>
      </div><div class="note" id="pumpresult" style="margin-top:6px"></div>`
    : "";
  const plannerAction = step.id === "connect_planner"
    ? `<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px">
        <button class="mini" id="plannerconnect" style="font-weight:700">Anslut molnplaneringen</button>
        <button class="mini" id="plannerdismiss">Inte nu</button>
      </div><div class="note" id="plannerresult" style="margin-top:6px"></div>`
    : "";
  return `<section class="card nextstep" ${CL() ? 'style="border:1.5px solid var(--warn,#f59e0b)"' : ""}><b>${r[0]} <span>${r[1]}</span></b><div class="note" style="margin-top:4px">${r[2]}</div>${pumpAction}${plannerAction}</section>`;
}
function wireNextStep() {
  const connect = $("#plannerconnect");
  if (connect) connect.onclick = async () => {
    connect.disabled = true;
    const box = $("#plannerresult");
    try {
      await api("planner/opt-in", {});
      if (box) box.innerHTML = `<span>Ansluten — första planen hämtas nu</span>`;
      setTimeout(() => load(), 1200);
    } catch (e) {
      connect.disabled = false;
      if (box) box.textContent = e.message;
    }
  };
  const dismiss = $("#plannerdismiss");
  if (dismiss) dismiss.onclick = async () => {
    dismiss.disabled = true;
    try { await api("planner/next-step-dismiss", {}); } catch (e) { /* stängs ändå */ }
    load();
  };
  const search = $("#pumpsearch");
  const save = $("#pumpsave");
  const input = $("#pumpip");
  if (input) input.oninput = () => { window._pumpIp = input.value; };
  const done = (r) => { toast((r && r.message) || "Sparat"); window._pumpIp = ""; load(); };
  if (search) search.onclick = async () => {
    const box = $("#pumpresult");
    search.disabled = true;
    if (box) box.innerHTML = `<span>Söker på nätverket... (kan ta upp till en minut)</span>`;
    try {
      const d = await api("pump-search", {});
      if (!d.ok) throw new Error(d.error || "Kunde inte söka på nätverket");
      if (!d.found.length) {
        if (box) box.innerHTML = `<span>Ingen Husdata-värmepump hittades på nätverket. Skriv in Husdata-boxens IP-adress själv i stället (den syns i routerns enhetslista).</span>`;
        search.disabled = false;
        return;
      }
      if (box) {
        box.innerHTML = d.found.map((f) =>
          `<div style="margin-top:4px"><span>Husdata-pump hittad på</span> <b data-noi18n>${esc(f.ip)}</b>.
           <button class="mini pump-use" data-ip="${esc(f.ip)}" style="font-weight:700;margin-left:6px">Använd den här pumpen</button></div>`).join("");
        box.querySelectorAll(".pump-use").forEach((use) => {
          use.onclick = async () => {
            use.disabled = true;
            try { done(await api("pump-address", { ip: use.dataset.ip })); }
            catch (e) { use.disabled = false; toast(e.message); }
          };
        });
      }
    } catch (e) {
      if (box) box.textContent = e.message;
      search.disabled = false;
    }
  };
  if (save) save.onclick = async () => {
    const ip = input ? input.value.trim() : "";
    if (!ip) { toast("Skriv in Husdata-boxens IP-adress först."); if (input) input.focus(); return; }
    save.disabled = true;
    try { done(await api("pump-address", { ip })); }
    catch (e) { save.disabled = false; toast(e.message); }
  };
}
function pageHem() {
  if (!EN) return `<div class="note" style="text-align:center;margin-top:20dvh">Laddar…</div>`;
  // Variant A (Emil 2026-12-28): Just nu-flödet överst, sedan Sparat;
  // varningar med hela texten och åtgärden kvar, nästa-steg/auto-skarpt/
  // skuggrapport, premium/plan, rutor, lampor och veckobrev — inget tappas.
  // Ordning/visning styrs av kortvalet (standard = ordningen ovan).
  if (typeof cardsHtml === "function") return `<div class="page">${ER() === "owner" ? premiumTopReminderHtml(PL && PL.planner_cloud) : ""}${cardsHtml("hem")}</div>`;
  return `<div class="page">${typeof flowCard === "function" ? flowCard() : ""}${typeof planNow === "function" ? planNow() : ""}${alertsHtml()}${typeof quickGrid === "function" && EN.solar && EN.grid ? quickGrid(EN.solar, EN.grid, EN.grid.net_w, !!(FL && FL.ok)) : ""}${typeof ljusRow === "function" ? ljusRow() : ""}${typeof newsLine === "function" ? newsLine() : ""}</div>`;
}
function alertsHtml() {
  if (!EN) return "";
  return (EN.alerts || []).map((a) => CL()
    ? `<section class="card alertcard${a.level === "info" ? " info" : ""}" style="border:1.5px solid ${a.level === "info" ? "#38bdf8" : "#ef4444"}"><b>${a.level === "info" ? "ℹ️" : "⚠️"} <span>${esc(a.device)}</span>: <span>${esc(a.title)}</span></b><div style="margin-top:4px">${esc(a.text)}</div><div class="note">${esc(a.hint)}</div>${a.level === "info" ? "" : `<button class="mini" data-a="sendlog" style="margin-top:8px">📨 Skicka felrapport</button>`}</section>`
    : `<section class="card alertcard${a.level === "info" ? " info" : ""}"><div class="ic warn"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 4L2.5 20h19L12 4z"/><path d="M12 10v4M12 17.2v.3"/></svg></div><div><b><span>${esc(a.device)}</span>: <span>${esc(a.title)}</span></b><div style="margin-top:4px">${esc(a.text)}</div><div class="note">${esc(a.hint)}</div>${a.level === "info" ? "" : `<button class="mini" data-a="sendlog" style="margin-top:8px">📨 Skicka felrapport</button>`}</div></section>`).join("");
}
function upcomingRunsCard() {
  const sl = (PC && PC.slots) || [];
  if (!sl.length) return "";
  const t0 = Date.parse(sl[0].t);
  if (!isFinite(t0)) return "";
  const hEnd = t0 + 12 * 3600e3;
  const carNames = Object.fromEntries(((S && S.cars) || []).map((c) => [c.key, c.name]));
  const tracks = {};
  const stepMs = sl.length > 1 && isFinite(Date.parse(sl[1].t)) ? (Date.parse(sl[1].t) - t0) : 900e3;
  const add = (key, icon, label, col, t, isCar = false) => {
    const w = (tracks[key] = tracks[key] || []);
    if (w.length && Math.abs(w[w.length - 1].en - t) < 60e3) w[w.length - 1].en = t + stepMs;
    else w.push({ icon, label, col, st: t, en: t + stepMs, isCar });
  };
  for (const s of sl) {
    const t = Date.parse(s.t);
    if (!isFinite(t) || t >= hEnd) continue;
    if (s.hw) add("hw", "💧", "Varmvatten", "var(--acc2, var(--accent))", t);
    if (s.bat === "charge") add("bc", "🔋", "Ladda batteri", "var(--ok, #22c55e)", t);
    if (s.ev && typeof s.ev === "object") {
      for (const [cid, kw] of Object.entries(s.ev)) {
        if (Number(kw) > 0.05) add("ev:" + cid, "🚗", carNames[cid] || cid, "var(--accent, var(--acc))", t, true);
      }
    }
    if (s.heat === "CHEAP") add("ht", "🔥", "Förvärm hus", "var(--warn, #f59e0b)", t);
    if (s.spa) add("sp", "🫧", "Spabad", "var(--acc2, var(--accent))", t);
    if (s.disk) add("dk", "🧺", "Disk och tvätt", "var(--accent, var(--acc))", t);
    if (s.bat === "discharge" || s.bat === "export") add("bu", "⚡", "Använd batteri", "var(--accent-strong, var(--acc2))", t);
  }
  const rows = [];
  for (const [key, wins] of Object.entries(tracks)) {
    for (const w of wins) {
      if (key === "ht" && w.en - w.st >= 10 * 3600e3) continue;
      rows.push(w);
    }
  }
  rows.sort((a, b) => a.st - b.st || a.en - b.en);
  if (!rows.length) return "";
  const fmtH = (ms) => new Date(ms).toTimeString().slice(0, 5);
  const ticks = [0, 3, 6, 9, 12].map((h) => `<span>${new Date(t0 + h * 3600e3).toTimeString().slice(0, 2)}</span>`).join("");
  const best = nextCheap();
  const body = rows.slice(0, 5).map((r) => {
    const left = Math.max(0, Math.min(96, ((r.st - t0) / (12 * 3600e3)) * 100)).toFixed(1);
    const width = Math.max(7, Math.min(100 - Number(left), ((r.en - r.st) / (12 * 3600e3)) * 100)).toFixed(1);
    const nm = r.isCar ? `<span data-noi18n>${esc(r.label)}</span>` : `<span>${esc(r.label)}</span>`;
    return `<div class="runrow"><div class="runlbl"><span>${r.icon}</span>${nm}</div><div class="runtrk"><i style="left:${left}%;width:${width}%;background:${r.col}"></i></div><div class="runwin" data-noi18n>${fmtH(r.st)}–${fmtH(r.en)}</div></div>`;
  }).join("");
  return `<section class="card runscard" data-a="tab" data-v="plan" role="button" tabindex="0"><div class="runshead"><b>Kommande körningar</b>${best ? `<span class="chip ok"><span>Lägst</span> ${fmtH(best.t)} · ${f1(best.avg, 2)} ${moneyUnit()}</span>` : ""}</div><div class="runhdr"><span>Planerad styrning</span><div class="runticks" data-noi18n>${ticks}</div><span></span></div><div class="runslist">${body}</div></section>`;
}
function hemPriceGraphCard() {
  const sl = (PC && PC.slots) || [];
  if (!sl.length) return "";
  const byHr = new Map();
  const nowHr = Math.floor(Date.now() / 3600e3) * 3600e3;
  for (const s of sl) {
    const t = Date.parse(s.t);
    if (!isFinite(t) || s.price == null) continue;
    const hr = Math.floor(t / 3600e3) * 3600e3;
    const b = byHr.get(hr) || [];
    b.push(Number(s.price));
    byHr.set(hr, b);
  }
  const hrs = [...byHr.entries()].slice(0, 20).map(([hr, ps]) => ({ hr, p: ps.reduce((a, b) => a + b, 0) / ps.length, now: hr === nowHr }));
  if (hrs.length < 3) return "";
  const sorted = hrs.map((x) => x.p).slice().sort((a, b) => a - b);
  const lowT = sorted[Math.floor(sorted.length / 3)], hiT = sorted[Math.floor((sorted.length * 2) / 3)];
  const mx = Math.max(...hrs.map((x) => x.p), 0.5);
  let best = null;
  for (let i = 0; i + 1 < hrs.length; i++) {
    const avg = (hrs[i].p + hrs[i + 1].p) / 2;
    if (!best || avg < best.avg) best = { st: hrs[i].hr, en: hrs[i + 1].hr + 3600e3, avg };
  }
  const fmtH = (ms) => new Date(ms).toTimeString().slice(0, 5);
  const cur = hrs.find((x) => x.now) || hrs[0];
  return `<section class="card price pgraphcard" data-a="tab" data-v="plan" role="button" tabindex="0"><div class="head"><div><span class="now">${f1(cur.p, 2)} <small>${moneyUnit()}/kWh</small></span></div>${best ? `<span class="note"><span>Billigast</span> <b data-noi18n>${fmtH(best.st)}–${fmtH(best.en)}</b> (${f1(best.avg, 2)} ${moneyUnit()})</span>` : ""}</div><div class="bars">${hrs.map((h) => `<span class="${h.now ? "now" : h.p <= lowT ? "low" : h.p >= hiT ? "hi" : ""}" style="height:${Math.max(12, Math.round((h.p / mx) * 100))}%"></span>`).join("")}</div><div class="hrs" data-noi18n>${hrs.map((h, i) => `<span>${h.now ? "Nu" : i % 4 === 0 ? new Date(h.hr).toTimeString().slice(0, 2) : ""}</span>`).join("")}</div></section>`;
}
function hemCardDefs() {
  const owner = ER() === "owner";
  registerCards("hem", [
    ["hem-pris", "Spotpris", () => priceCard()],
    ["hem-justnu", "Just nu", () => flowCard()],
    ["hem-mer", "Mer just nu", () => merJustNu()],
    ["hem-korningar", "Kommande körningar", () => upcomingRunsCard()],
    ["hem-prisgraf", "Prisgraf", () => hemPriceGraphCard(), true, false, false, true],
    ["hem-sparat", "Sparat mot ett vanligt hushåll", () => svLine(), owner],
    ["hem-nastasteg", "Nästa steg", () => nextStepCard(), owner, true],
    ["hem-autoskarpt", "Skarp styrning slås på automatiskt", () => autoSharpCard(), owner],
    ["hem-skuggrapport", "Rapport i skuggläge", () => shadowReportCard(), owner],
    ["hem-plannu", "Vad görs nu – och varför", () => planNow()],
    ["hem-varningar", "Varningar", () => alertsHtml(), true, true],
    ["hem-premium", "Premium", () => premiumCard()],
    ["hem-rutor", "Snabbrutor", () => (EN && EN.solar && EN.grid ? quickGrid(EN.solar, EN.grid, EN.grid.net_w, !!(FL && FL.ok)) : "")],
    ["hem-lampor", "Lampor", () => ljusRow(), can("lights")],
    ["hem-veckobrev", "Veckobrev med nyheter", () => newsLine(), owner],
  ]);
}
async function spaBathSheet() {                           // badtider (smartbox/spa_bath.py) - samma som webben
  if (!H || !H.spa || !H.spa.bath_windows) { try { H = await api("home"); } catch (e) { toast(e.message); return; } }
  const ws = ((H && H.spa && H.spa.bath_windows) || []).map((w) => ({ ...w }));
  const days = ["Mån", "Tis", "Ons", "Tor", "Fre", "Lör", "Sön"];
  const inp = 'style="font-size:16px;padding:4px 6px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);width:7.4em;min-width:0"';
  const mode0 = (H && H.spa && H.spa.bath_mode) || "bath";
  const sg = H && H.spa && H.spa.bath_suggestion;
  sheet(`<h3>Badtider</h3>${sg ? `<div class="note" style="margin-bottom:10px"><b>Förslag från era bad</b><br>${esc(sg.text)}${sg.windows ? ' <button class="mini" id="bathsug" style="margin-top:6px">Använd förslaget</button>' : ""}</div>` : ""}<div class="seg" id="bmode" style="margin-bottom:8px"><button data-m="nobath" class="${mode0 === "nobath" ? "on" : ""}">Tider vi inte badar</button><button data-m="bath" class="${mode0 !== "nobath" ? "on" : ""}">Tider vi badar</button></div>
    <div class="note">Tider vi inte badar: då får badet svalna, och det värms på de billigaste timmarna så att det är varmt när tiden tar slut. Hur långt det sjunker räknas fram ur hur fort just ert bad svalnar och värms. Tiden får gå över midnatt, t.ex. 22:00–16:00.</div>
    <div class="note">Tider vi badar: utanför dem får badet svalna och värms upp i tid före nästa badtid. Inga påslagna dagar = badet hålls varmt som idag.</div>
    ${ws.map((w, i) => `<div class="setrow"><label style="display:flex;gap:8px;align-items:center;min-width:4.5em"><input type="checkbox" class="bon" data-i="${i}"${w.on ? " checked" : ""}>${days[i]}</label>
      <span style="display:flex;gap:6px;align-items:center;flex-wrap:wrap"><input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="bfrom hhmm" data-i="${i}" value="${esc(w.from)}" ${inp}>–<input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="bto hhmm" data-i="${i}" value="${esc(w.to)}" ${inp}><span class="note bnext" data-i="${i}"${w.to <= w.from ? "" : " hidden"}>→ nästa dag</span></span></div>`).join("")}
    <div class="note">Varje rad räknas från sin dag. Slutar tiden före starttiden gäller den till nästa dag: torsdag 22:00–15:00 = torsdag kväll till fredag 15:00.</div>
    <button class="big" id="bathsave">Spara</button><button class="mini" data-x="no">Avbryt</button>`);
  $("#bathsave").onclick = async () => {
    const q = (c, i) => document.querySelector(`#sheet .${c}[data-i="${i}"]`);
    const windows = ws.map((_, i) => ({ on: q("bon", i).checked, from: q("bfrom", i).value, to: q("bto", i).value }));
    const mode = (document.querySelector("#bmode button.on") || {}).dataset?.m || "bath";
    try { const r = await api("spa_bath", { windows, mode }); closeSheet(); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); }
  };
  document.querySelectorAll("#sheet .bfrom, #sheet .bto").forEach((x) => x.onchange = () => { const i = x.dataset.i;
    const f = document.querySelector(`#sheet .bfrom[data-i="${i}"]`).value, t = document.querySelector(`#sheet .bto[data-i="${i}"]`).value;
    document.querySelector(`#sheet .bnext[data-i="${i}"]`).hidden = !(t <= f); });
  document.querySelectorAll("#bmode button").forEach((b) => b.onclick = () => document.querySelectorAll("#bmode button").forEach((x) => x.classList.toggle("on", x === b)));
  const no = document.querySelector('#sheet [data-x="no"]'); if (no) no.onclick = () => closeSheet();
  const sug = document.getElementById("bathsug");
  if (sug && sg && sg.windows) sug.onclick = () => {                      // fyller bara i formuläret, inget sparas förrän man trycker Spara
    document.querySelectorAll("#bmode button").forEach((x) => x.classList.toggle("on", x.dataset.m === "bath"));
    sg.windows.forEach((w, i) => {
      const q = (c) => document.querySelector(`#sheet .${c}[data-i="${i}"]`);
      q("bon").checked = !!w.on; q("bfrom").value = w.from; q("bto").value = w.to;
      const nx = document.querySelector(`#sheet .bnext[data-i="${i}"]`); if (nx) nx.hidden = !(w.to <= w.from);
    });
    toast("Förslaget är ifyllt. Kontrollera och tryck Spara.");
  };
}
function solarSheet() {                                    // exportgränsen (förut på Energi-sidan) – nu ett blad från Hem
  const s = EN.solar, canLimit = s.can_limit !== false, lim = s.limit_pct, limTxt = !canLimit ? "Inte tillgänglig för din växelriktare" : lim == null ? "offline" : lim >= 99.5 ? "ingen begränsning" : `${Math.round(lim)} %`;
  sheet(`<h3>Solceller – exportbegränsning</h3><div class="${canLimit ? "" : "sheet-disabled"}"${canLimit ? "" : ' aria-disabled="true"'}><div style="display:flex;justify-content:space-between;align-items:baseline"><div style="font-size:1.4rem;font-weight:700">${limTxt}</div><span class="chip ${s.ai_limit && canLimit ? "warn" : "ok"}">${!canLimit ? "Inte tillgänglig för din växelriktare" : s.ai_limit ? "AI begränsar nu" : "Auto"}</span></div>
    <div class="note">${!canLimit ? "Din växelriktare kan inte styras av EnergyWizard (bara läsning), så exportgränsen går inte att sätta här. Det kräver en styrbar exportgräns i Home Assistant eller Modbus till växelriktaren." : s.ai_limit ? "Spotpriset är under gränsen, så AI:n begränsar exporten själv." : "AI:n begränsar exporten själv när spotpriset går under gränsen nedan. Knapparna är bara för manuell överstyrning."}</div>
    <div class="seg">${[100, 75, 50, 25, 0].map((p) => `<button data-a="energy" data-k="limit" data-v="${p}" class="${canLimit && lim != null && Math.round(lim) === p ? "on" : ""}" ${!canLimit || s.ai_limit || lim == null ? "disabled" : ""}>${p} %</button>`).join("")}</div>
    <div class="setrow" style="border:0"><span class="note">Begränsa export när spotpriset är under</span><div class="step"><button data-a="energy" data-k="floor" data-v="${(s.export_price_floor - 0.05).toFixed(2)}" ${canLimit ? "" : "disabled"}>−</button><span>${f1(s.export_price_floor, 2)}</span><button data-a="energy" data-k="floor" data-v="${(s.export_price_floor + 0.05).toFixed(2)}" ${canLimit ? "" : "disabled"}>+</button></div></div></div>
    <div class="note">${esc(s.status || "")} · prognos ${s.forecast_w != null ? f1(s.forecast_w / 1000) : "–"} kW · elbilar på solel ${EN.solar_ev_kwh != null ? f1(EN.solar_ev_kwh, 0) : "–"} kWh</div>
    <button class="mini" data-a="closesheet">Stäng</button>`);
}
function insightsSheet() {
  sheet(`<h3>Just nu</h3><div class="insl">${(EN.insights || []).map((x) => `<div class="insr"><span>${x.i}</span><span>${esc(x.t)}</span></div>`).join("") || '<div class="note">Inget särskilt just nu.</div>'}</div>
    <div class="note">Sparat idag ${f1(EN.saving_today, 1)} ${moneyUnit()} · förbrukat ${EN.today_kwh != null ? f1(EN.today_kwh, 0) : "–"} kWh</div>
    <div class="crow"><button class="mini" data-a="report">Veckorapport</button><button class="mini" data-a="aidecisions">Alla AI-beslut</button><button class="mini" data-a="closesheet">Stäng</button></div>`);
}
// ---- Plan ------------------------------------------------------------------------------------------------------------------------
let planView = LS.get("ew_plan_view", "plan");

// Premiumplaneringen syns (#1119): samma ärliga läge som webben
// (planner_status.py). "Arbetar" bara när en färsk plan faktiskt räknats.

// Premiumkort Kombo A+B (Emil 2026-12-27): A = besparingen störst som
// bevis bredvid priset, B = nedräkning med ring + tidslinje nu ->
// notis/mejl 3 dagar innan -> köp eller paus. Kortet visas bara när
// planeraren faktiskt gett ett slutdatum för gratisperioden
// (trial_until) eller svarat payment_required - aldrig en gissad
// nedräkning, aldrig för admin/vip/beta (entitled) eller opt-out.
const PREMIUM_STRIPE_MONTH = "https://buy.stripe.com/7sY7sL2Lt7MO25jc7x5c400";
const PREMIUM_STRIPE_YEAR = "https://buy.stripe.com/6oU8wP85N2su25jb3t5c401";
// Betalningen måste bära husets id (client_reference_id = house_hash),
// annars vet planerarens Stripe-webhook inte vilket hus som ska låsas
// upp och kunden betalar utan att molnet slås på (Emil 2026-12-27).
// house_hash kommer från backendens planner-status (registrerad hash,
// aldrig gissad i frontend); saknas den blir länken generisk som förut.
function premiumStripeUrl(base, planner) {
  const h = planner && typeof planner.house_hash === "string" ? planner.house_hash : "";
  return /^[A-Za-z0-9_-]{8,64}$/.test(h)
    ? base + "?client_reference_id=" + encodeURIComponent(h)
    : base;
}

// Stripe-sessioner via planeraren (Emil 2026-12-30): köpknappen
// skapar en checkout-session kopplad till huset och portalknappen
// öppnar kundportalen direkt för huset, utan e-postkod. Misslyckas
// sessionen faller knappen tillbaka på betalningslänken respektive
// den generiska portallänken, med ärlig text -- aldrig fake-success.
const PREMIUM_PORTAL_GENERIC = "https://billing.stripe.com/p/login/7sY7sL2Lt7MO25jc7x5c400";
async function premiumBillingOpen(kind, interval, fallbackUrl, btn) {
  const win = window.open("", "_blank");
  if (btn) btn.disabled = true;
  toast("Öppnar Stripe…");
  const here = location.href;
  const post = async (path, body) => {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.json().catch(() => ({}));
  };
  try {
    let j = kind === "portal"
      ? await post("api/billing/portal", { return_url: here })
      : await post("api/billing/checkout", { interval, success_url: here, cancel_url: here });
    if ((!j.ok || !j.url) && j.error === "already_subscribed") {
      toast("Du har redan Premium. Hantera det i kundportalen i stället för att köpa igen.");
      j = await post("api/billing/portal", { return_url: here });
      kind = "portal";
    }
    if (j.ok && j.url) {
      if (win) win.location = j.url; else location.href = j.url;
      return;
    }
    throw new Error(j.error || "no_url");
  } catch (err) {
    toast(kind === "portal"
      ? "Kundportalen kunde inte öppnas direkt. Logga in med din e-post hos Stripe i stället."
      : "Kunde inte öppna köpet direkt. Betalningslänken öppnas i stället.");
    if (win) win.location = fallbackUrl; else location.href = fallbackUrl;
  } finally {
    if (btn) btn.disabled = false;
  }
}
// Betalande hus: kundportal i stället för köpknappar, så ingen
// köper dubbel prenumeration. Visas även vid opt-out (uppsägning
// ska alltid gå att nå) men aldrig utan prenumeration.
// Premium-kort A+ (Emil 2026-12-30, Antigravitys design som mål):
// husmärke + Premium + statuspill överst, husets verkliga besparing
// (märkt uppskattad/verifierad, aldrig påhittad) ovanför priserna,
// ärlig 4-stegs tidslinje, session först med ärlig fallback.
// Färger ur temats variabler så ljust/mörkt följer appen.
function premiumHeadHtml(pill, col) {
  return `<div style="display:flex;align-items:center;gap:10px;margin-bottom:10px">
    <span aria-hidden="true" style="width:36px;height:36px;border-radius:10px;background:var(--acc);color:#fff;display:flex;align-items:center;justify-content:center;flex:none"><svg viewBox="0 0 24 24" width="20" height="20" fill="none"><path d="M3 11.5 12 3l9 8.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><path d="M12.8 8.2 9.4 13h2.4l-1 3.4 3.6-4.9h-2.5l.9-3.3Z" fill="currentColor"/></svg></span>
    <span style="font-size:1.25rem;font-weight:800"><span>Premium</span></span>
    <span style="margin-left:auto;border-radius:99px;padding:4px 12px;font-size:.8rem;font-weight:800;white-space:nowrap;background:var(--soft,var(--card));color:${col};border:1px solid ${col}">${pill}</span>
  </div>`;
}
function premiumDateTxt(isoOrEpoch) {
  const d = typeof isoOrEpoch === "number" ? new Date(isoOrEpoch * 1000) : new Date(isoOrEpoch);
  return Number.isFinite(+d)
    ? new Intl.DateTimeFormat(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "numeric", month: "short", year: "numeric" }).format(d) : "";
}
function premiumManageHtml(planner, savedKr, benefit) {
  if (!planner || !planner.has_subscription) return "";
  const cancelTxt = planner.cancel_at ? premiumDateTxt(planner.cancel_at) : "";
  const cancelled = !!(cancelTxt && planner.cancel_at * 1000 > Date.now());
  const pastDue = planner.billing_status === "past_due";
  const pill = pastDue ? `<span>Betalning saknas</span>` : cancelled ? `<span>Uppsagt</span>` : `<span>Aktivt</span>`;
  const pillCol = pastDue ? "var(--warn,var(--acc))" : cancelled ? "var(--warn,var(--acc))" : "var(--ok,var(--acc))";
  const note = pastDue
    ? `<span>Betalningen gick inte igenom. Uppdatera kortet i kundportalen så fortsätter Premium.</span>`
    : cancelled
      ? `<span>Premium är uppsagt och gäller till</span> <span data-noi18n>${cancelTxt}</span>. <span>Ångra uppsägningen i kundportalen innan dess om du vill fortsätta.</span>`
      : `<span>Molnplaneringen styr huset efter elpris, sol och väder.</span>`;
  const fee = planner.billing_fee_sek;
  const period = fee === 49 ? "49 kr/mån" : fee != null && fee >= 30 && fee <= 36 ? "399 kr/år" : "";
  const nextTxt = !cancelled && planner.billing_period_end ? premiumDateTxt(planner.billing_period_end) : "";
  const row = (label, val) => val ? `<div style="display:flex;justify-content:space-between;gap:12px;padding:10px 12px"><span class="note">${label}</span><b data-noi18n style="text-align:right">${val}</b></div>` : "";
  const rows = row(`<span>Period</span>`, period) + row(`<span>Nästa betalning</span>`, nextTxt)
    + (planner.email ? row(`<span>Konto</span>`, esc(planner.email)) : "");
  return `<div data-premium-manage style="border:1.5px solid var(--line);border-radius:16px;padding:16px;margin-top:12px;background:var(--card)">
    ${premiumHeadHtml(pill, pillCol)}
    <div style="font-size:1.12rem;font-weight:800"><span>Premium är aktivt</span></div>
    <div class="note" style="margin-top:3px">${note}</div>
    ${rows ? `<div style="border:1px solid var(--line);border-radius:12px;margin:12px 0;overflow:hidden">${rows}</div>` : ""}
    <div data-premium-saved style="margin:12px 0">${premiumSavedInner(savedKr, benefit)}</div>
    <button type="button" data-premium-portal style="width:100%;min-height:52px;background:var(--acc);color:#fff;border:0;border-radius:13px;font-size:1rem;font-weight:800;padding:12px 16px;cursor:pointer"><span>Hantera prenumeration</span></button>
    <div class="note" style="text-align:center;margin-top:7px"><span>Öppnar kundportalen direkt inloggad — ingen e-postkod.</span></div>
    <div class="note" style="border-top:1px solid var(--line);margin-top:12px;padding-top:10px"><span>Byt kort eller säg upp själv i portalen. Här finns inga köpknappar, så du kan inte råka betala dubbelt.</span></div>
  </div>`;
}
function premiumSavedInner(savedKr, benefit) {
  // Emil 2026-12-27: snitt per månad störst (jämförs mot 49 kr/mån),
  // totalt sparat under. Månadstakten är samma ärliga siffra som
  // besparingskortet (savings.py): ingen månadssiffra under 30 räknade
  // dygn, uppskattad 30-59 dygn, fast 60+ dygn, vintertakt märks.
  const fmt = (v) => Math.round(+v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"));
  const b = benefit || null;
  const est = b && (b.level === "estimated" || (b.level == null && b.days >= 30 && b.days < 60));
  const monthly = b ? (est ? b.steering_monthly_estimated_kr : b.steering_monthly_kr) : null;
  const suspect = b && b.steering_suspect;
  const monthlyTxt = suspect && suspect.monthly_low_kr != null && suspect.monthly_high_kr != null
    ? `≈ ${fmt(suspect.monthly_low_kr)}–${fmt(suspect.monthly_high_kr)} kr/mån`
    : monthly != null && Number.isFinite(+monthly) && +monthly > 0 ? `≈ ${fmt(monthly)} kr/mån` : null;
  const totalOk = savedKr != null && Number.isFinite(+savedKr) && +savedKr > 0;
  if (monthlyTxt) {
    return `<div style="font-size:2rem;font-weight:800;line-height:1.05;color:var(--ok,var(--acc));font-variant-numeric:tabular-nums"><span data-noi18n>${monthlyTxt}</span></div>`
      + `<div class="note"><span>${est ? "uppskattat snitt sparat per månad med smartstyrning" : "verifierat snitt sparat per månad med smartstyrning"}</span>${b.winter_rate ? ` · <span>vintertakt — överskattar året</span>` : ""}</div>`
      + (totalOk ? `<div class="note" style="margin-top:4px"><b data-noi18n>${fmt(savedKr)} kr</b> <span>sparat hittills totalt</span></div>` : "");
  }
  if (totalOk) {
    return `<div style="font-size:2rem;font-weight:800;line-height:1.05;color:var(--ok,var(--acc));font-variant-numeric:tabular-nums"><span data-noi18n>${fmt(savedKr)} kr</span></div><div class="note"><span>sparat med smartstyrning hittills</span></div>`;
  }
  return `<div class="note"><span>Din besparing räknas ur husets egna mätvärden och visas här när den finns.</span></div>`;
}
if (typeof document !== "undefined" && document.addEventListener && typeof window !== "undefined" && !window._premiumEmailWired) {
  window._premiumEmailWired = true;
  document.addEventListener("click", async (e) => {
    const closeBtn = e.target.closest && e.target.closest("[data-premium-remind-close]");
    if (closeBtn) {
      try { localStorage.setItem("ew_premium_remind_dismissed", new Date().toISOString().slice(0, 10)); } catch (err) {}
      document.querySelectorAll("[data-premium-remind]").forEach((el) => el.remove());
      return;
    }
    const buyBtn = e.target.closest && e.target.closest("[data-premium-buy]");
    if (buyBtn) { premiumBillingOpen("checkout", buyBtn.dataset.premiumBuy, buyBtn.dataset.fallback, buyBtn); return; }
    const portalBtn = e.target.closest && e.target.closest("[data-premium-portal]");
    if (portalBtn) { premiumBillingOpen("portal", null, PREMIUM_PORTAL_GENERIC, portalBtn); return; }
    const btn = e.target.closest && e.target.closest("[data-premium-email-btn]");
    if (!btn) return;
    const card = btn.closest("[data-premium-card]");
    const input = card && card.querySelector("[data-premium-email-input]");
    const msg = card && card.querySelector("[data-premium-email-msg]");
    btn.disabled = true;
    try {
      const r = await fetch("api/portal/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: (input && input.value || "").trim() }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || j.error || ("Fel " + r.status));
      if (msg) msg.innerHTML = `<span>E-posten är sparad.</span>`;
    } catch (err) {
      if (msg) msg.textContent = err.message;
      btn.disabled = false;
    }
  });
}

// Daglig schysst påminnelse under nedräkningen/betalfönstret (Emil
// 2026-12-27): sparat belopp som bevis + vänlig ton, en gång per dag,
// går att stänga för dagen (localStorage-datum). Aldrig för
// admin/vip/beta eller opt-out, aldrig utanför trial/betalfönster.
function premiumReminderDismissedToday() {
  try {
    return typeof localStorage !== "undefined"
      && localStorage.getItem("ew_premium_remind_dismissed") === new Date().toISOString().slice(0, 10);
  } catch (e) { return false; }
}
function premiumDailyReminderHtml(planner, savedKr) {
  if (!planner || planner.entitled || planner.opt_out || planner.has_subscription) return "";
  const inWindow = planner.state === "payment_required"
    || planner.trial_state === "active" || planner.trial_state === "warn"
    || planner.trial_state === "ended";
  if (!inWindow || premiumReminderDismissedToday()) return "";
  const savedTxt = savedKr != null && Number.isFinite(+savedKr) && +savedKr > 0
    ? `<span data-premium-remind-saved><span>Du har sparat</span> <b data-noi18n>${Math.round(+savedKr).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} kr</b> <span>med smartstyrning hittills.</span></span>`
    : `<span data-premium-remind-saved><span>Din besparing räknas ur husets egna mätvärden.</span></span>`;
  const daysTxt = planner.trial_days_left != null && planner.trial_days_left > 0
    ? ` <span data-noi18n>${planner.trial_days_left}</span> <span>dagar kvar av gratisperioden.</span>` : "";
  return `<div data-premium-remind style="display:flex;gap:10px;align-items:flex-start;border:1px solid var(--line);border-left:3px solid var(--ok,var(--acc));background:var(--soft,var(--card));border-radius:10px;padding:10px 12px;margin:0 0 10px">
    <div style="flex:1;min-width:0"><b><span>Vänlig påminnelse</span></b>
      <div class="note" style="margin-top:2px">${savedTxt}${daysTxt} <span>Det är bäst att fortsätta med Premium, så molnplaneringen fortsätter styra huset efter elpris, sol och väder.</span></div>
    </div>
    <button type="button" data-premium-remind-close aria-label="Stäng för idag" style="flex:none;background:none;border:1px solid var(--line);border-radius:8px;color:inherit;padding:6px 10px;font-weight:700;min-height:36px"><span>Stäng för idag</span></button>
  </div>`;
}

// Toppbanner i betalfönstret (Emil 2026-12-29): hus utan e-post nås
// aldrig av mejlpåminnelsen, och premiumkortet på Hem ligger långt ner
// och går att gömma/flytta i kortvalet. I varningsfönstret (<=3 dagar
// kvar, slut eller payment_required) ligger därför en låst banner
// överst på Hem/Översikt med e-postfält (om e-post saknas) och
// betalknappar direkt. Stängbar för dagen som den dagliga
// påminnelsen (samma nyckel, så den aldrig dubbleras samma dag).
// Aldrig för admin/vip/beta (entitled) eller opt-out, aldrig under
// hela gratisperioden -- bara när beslutet faktiskt närmar sig.
function premiumTopReminderHtml(planner) {
  if (!planner || planner.entitled || planner.opt_out || planner.has_subscription) return "";
  const paused = planner.state === "payment_required" || planner.trial_state === "ended";
  const warn = planner.trial_state === "warn";
  if (!paused && !warn) return "";
  if (premiumReminderDismissedToday()) return "";
  const days = planner.trial_days_left;
  const title = paused ? `<span>Huset är i skuggläge</span>` : `<span>Premium upphör snart</span>`;
  const body = paused
    ? `<span>Gratisperioden är slut</span>. <span>Starta Premium igen</span>.`
    : `${days != null && days > 0 ? `<span data-noi18n>${days}</span> <span>dagar kvar av gratisperioden.</span> ` : ""}<span>Köp månad eller år för att behålla molnplaneringen.</span>`;
  const eur = (window.I18N && window.I18N.lang && window.I18N.lang !== "sv");
  const mEur = eur ? "€4.40" : "€4,40", yEur = eur ? "€35.60" : "€35,60";
  const priceBtn = (interval, href, main) => `<button type="button" data-premium-buy="${interval}" data-fallback="${href}" style="flex:1 1 130px;display:block;border:2px solid var(--acc);border-radius:12px;padding:11px;color:inherit;background:var(--card);text-align:center;font-weight:800;font:inherit;cursor:pointer;min-height:46px">${main}</button>`;
  const prices = eur
    ? priceBtn("monthly", premiumStripeUrl(PREMIUM_STRIPE_MONTH, planner), `<span>${mEur}/mån cirka</span>`)
      + priceBtn("yearly", premiumStripeUrl(PREMIUM_STRIPE_YEAR, planner), `<span>${yEur}/år cirka</span>`)
    : priceBtn("monthly", premiumStripeUrl(PREMIUM_STRIPE_MONTH, planner), `<span>49 kr/mån</span>`)
      + priceBtn("yearly", premiumStripeUrl(PREMIUM_STRIPE_YEAR, planner), `<span>399 kr/år</span>`);
  const account = planner.email ? "" : `<div style="margin-top:12px">
      <div style="font-weight:800"><span>Mejl/konto krävs för att fortsätta med molnplaneringen</span></div>
      <div class="note" style="margin-top:3px"><span>Efter gratisperioden krävs e-post för att molnplaneringen ska fortsätta. Utan e-post går huset automatiskt över i skuggläge.</span></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <input type="email" inputmode="email" autocomplete="email" data-premium-email-input placeholder="din@epost.se" aria-label="E-postadress" style="flex:1 1 180px;min-width:0;border:1.5px solid var(--line);border-radius:10px;padding:11px 12px;font-size:1rem;color:inherit;background:var(--card)">
        <button type="button" data-premium-email-btn style="background:var(--acc);color:#fff;border:0;border-radius:10px;padding:11px 18px;font-weight:800;min-height:46px"><span>Spara e-post</span></button>
      </div>
      <div class="note" data-premium-email-msg style="margin-top:6px"><span>Samma konto i appen och webbdashboarden. Betalningen kopplas till kontot.</span></div>
    </div>`;
  return `<section data-premium-remind data-premium-top data-premium-card class="card" style="border:2px solid var(--warn,var(--acc));margin:0 0 12px">
    <div style="display:flex;gap:10px;align-items:flex-start">
      <div style="flex:1;min-width:0"><b>${title}</b>
        <div class="note" style="margin-top:2px">${body}</div>
      </div>
      <button type="button" data-premium-remind-close aria-label="Stäng för idag" style="flex:none;background:none;border:1px solid var(--line);border-radius:8px;color:inherit;padding:6px 10px;font-weight:700;min-height:36px"><span>Stäng för idag</span></button>
    </div>
    ${account}
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px">${prices}</div>
  </section>`;
}

function premiumSalesHtml(planner, savedKr, benefit) {
  if (!planner || planner.entitled || planner.opt_out || planner.has_subscription) return "";
  const paused = planner.state === "payment_required" || planner.trial_state === "ended";
  const trial = planner.trial_state === "active" || planner.trial_state === "warn";
  if (!paused && !trial) return "";
  const days = planner.trial_days_left;
  const untilTxt = planner.trial_until ? premiumDateTxt(planner.trial_until) : "";
  const eur = (window.I18N && window.I18N.lang && window.I18N.lang !== "sv");
  const mEur = eur ? "€4.40" : "€4,40", yEur = eur ? "€35.60" : "€35,60";
  const priceBtn = (interval, href, main, sub, best) => `<button type="button" data-premium-buy="${interval}" data-fallback="${href}" style="position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;border:2px solid ${best ? "var(--acc)" : "var(--line)"};border-radius:13px;padding:12px 8px;color:inherit;background:${best ? "var(--soft,var(--card))" : "var(--card)"};font:inherit;cursor:pointer;min-height:74px">
      <span style="font-size:1.2rem;font-weight:800">${main}</span>
      <span class="note" style="display:block;margin-top:2px">${sub}</span>
      ${best ? `<span style="display:inline-block;margin-top:5px;background:var(--soft,var(--card));color:var(--ok,var(--acc));border:1px solid var(--ok,var(--acc));border-radius:99px;padding:2px 10px;font-size:.75rem;font-weight:800"><span>Spara 189 kr</span></span>` : ""}</button>`;
  const prices = eur
    ? priceBtn("monthly", premiumStripeUrl(PREMIUM_STRIPE_MONTH, planner), `<span>${mEur}/mån cirka</span>`, `<span>debiteras 49 kr/mån</span>`, false)
      + priceBtn("yearly", premiumStripeUrl(PREMIUM_STRIPE_YEAR, planner), `<span>${yEur}/år cirka</span>`, `<span>debiteras 399 kr/år</span>`, true)
    : priceBtn("monthly", premiumStripeUrl(PREMIUM_STRIPE_MONTH, planner), `<span>49 kr/mån</span>`, `<span>cirka ${mEur}/mån</span>`, false)
      + priceBtn("yearly", premiumStripeUrl(PREMIUM_STRIPE_YEAR, planner), `<span>399 kr/år</span>`, `<span>cirka ${yEur}/år</span>`, true);
  const pill = paused ? `<span>Stoppad</span>` : `<span>Provperiod</span>`;
  const pillCol = paused ? "var(--bad,var(--acc))" : "var(--acc)";
  const status = paused ? `<span>Premium har stoppats</span>`
    : untilTxt ? `<span>Provperiod till</span> <span data-noi18n>${untilTxt}</span>`
    : `<span>Premium är gratis just nu</span>`;
  const desc = paused
    ? `<span>Molnstyrningen är pausad till skuggläge. Grunden fungerar som vanligt, gratis.</span>`
    : `${days != null ? `<b data-noi18n>${days}</b> <span>dagar kvar.</span> ` : ""}<span>Molnplaneringen styr värme, varmvatten, bil och batteri efter elpris, sol och väder — automatiskt, dygnet runt.</span>`;
  const tl = (label, sub2, col) => `<div style="text-align:center"><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${col};margin-bottom:3px"></span><div style="font-weight:800;font-size:.8rem">${label}</div><div class="note" style="font-size:.72rem">${sub2}</div></div>`;
  const timeline = paused ? "" : `<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:12px 0 14px;padding-top:10px;border-top:1px solid var(--line)">
    ${tl(`<span>Nu</span>`, `<span>gratis pågår</span>`, "var(--acc)")}
    ${tl(`<span>Mejl/konto</span>`, planner.email ? `<span>klart</span>` : `<span>krävs efter provperioden</span>`, "var(--acc)")}
    ${tl(`<span>3 dagar kvar</span>`, `<span>notis + mejl</span>`, "var(--warn,var(--acc))")}
    ${tl(untilTxt ? `<span data-noi18n>${untilTxt}</span>` : `<span>Gratis till</span>`, `<span>skuggläge</span>`, "var(--bad,var(--acc))")}</div>`;
  const fine = paused
    ? `<span>Starta igen när du vill — planeringen är igång direkt efter betalning.</span> <span>Förnyas automatiskt tills du säger upp själv i kundportalen. Ingen bindningstid.</span>`
    : `<span>Ingen betalning under gratisperioden.</span> <span>Förnyas automatiskt tills du säger upp själv i kundportalen. Ingen bindningstid.</span> <span>Betalar du inte går huset automatiskt över i skuggläge. Grunden är alltid gratis.</span>`;
  const account = `<div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
    <div style="font-weight:800"><span>Mejl/konto krävs för att fortsätta med molnplaneringen</span></div>
    <div class="note" style="margin-top:3px"><span>Efter gratisperioden krävs e-post för att molnplaneringen ska fortsätta. Utan e-post går huset automatiskt över i skuggläge.</span></div>
    ${planner.email
      ? `<div class="note" style="margin-top:8px"><span>Konto</span>: <span data-noi18n>${esc(planner.email)}</span> · <span>Samma konto i appen och webbdashboarden. Betalningen kopplas till kontot.</span></div>`
      : `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
          <input type="email" inputmode="email" autocomplete="email" data-premium-email-input placeholder="din@epost.se" aria-label="E-postadress" style="flex:1 1 180px;min-width:0;border:1.5px solid var(--line);border-radius:10px;padding:11px 12px;font-size:1rem;color:inherit;background:var(--card)">
          <button type="button" data-premium-email-btn style="background:var(--acc);color:#fff;border:0;border-radius:10px;padding:11px 18px;font-weight:800;min-height:46px"><span>Spara e-post</span></button>
        </div>
        <div class="note" data-premium-email-msg style="margin-top:6px"><span>Samma konto i appen och webbdashboarden. Betalningen kopplas till kontot.</span></div>`}
  </div>`;
  return `<div data-premium-card style="border:1.5px solid ${paused ? "var(--bad,var(--line))" : "var(--line)"};border-radius:16px;padding:16px;margin-top:12px;background:var(--card)">
    ${premiumHeadHtml(pill, pillCol)}
    <div style="font-size:1.12rem;font-weight:800">${status}</div>
    <div class="note" style="margin-top:3px">${desc}</div>
    <div data-premium-saved style="margin:12px 0">${premiumSavedInner(savedKr, benefit)}</div>
    ${timeline}
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">${prices}</div>
    <div class="note" style="border-top:1px solid var(--line);margin-top:12px;padding-top:10px">${fine}</div>
    ${account}
  </div>`;
}
function aktivState(planner) {
  if (!planner || !planner.state) return null;
  const st = planner.entitled && !planner.opt_out && (planner.state === "inactive" || planner.state === "payment_required") ? "waiting" : planner.state;
  const cloudOn = ["working", "waiting", "starting", "failed", "stale", "payment_required"].includes(st);
  return cloudOn && st !== "payment_required" && !planner.shadow_house;
}
function greetHtml() {   // A-mocken: namnet i blå-lila gradient, klassisk stil orörd
  const hello = GR ? (CL() ? GR.hello : GR.hello.replace(/!+$/, "")) : "EnergyWizard";
  const i = CL() ? -1 : hello.indexOf(", ");
  return i < 0 ? esc(hello) : `${esc(hello.slice(0, i + 2))}<span class="gname">${esc(hello.slice(i + 2))}</span>`;
}
function aktivPill() {
  if (page !== "hem") return "";
  const aktiv = aktivState(PL && PL.planner_cloud);
  if (aktiv == null) return "";
  return aktiv
    ? `<span class="aktivpill"><span class="dot"></span><span>Aktiv styrning på</span><span class="tgl" aria-hidden="true"><i></i></span></span>`
    : `<span class="aktivpill off"><span class="dot off"></span><span>Aktiv styrning är av</span><span class="tgl off" aria-hidden="true"><i></i></span></span>`;
}
function premiumStripHtml(planner, hideAktiv, hideReminder) {
  if (!planner || !planner.state) return "";
  const st = planner.entitled && !planner.opt_out && (planner.state === "inactive" || planner.state === "payment_required") ? "waiting" : planner.state; // admin/premium/vip/beta ser aldrig sälj-/pauskortet
  const tid = planner.last_ok_at ? new Date(planner.last_ok_at) : null;
  const kl = tid && Number.isFinite(+tid) ? tid.toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE"), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) : "";
  let badge, body;
  if (st === "working") {
    badge = "✨ Premiumplaneringen arbetar";
    body = `<span>Senaste plan räknades kl ${kl}. Den planerar hela huset efter elpris, sol, väder och komfort. Säkerhetsspärrarna körs alltid lokalt hemma hos dig.</span>`;
  } else if (st === "shadow_working") {
    badge = "✨ Premiumplaneringen jämför i bakgrunden";
    body = `<span>Senaste jämförelse kl ${kl}. Den styr inte huset än — den lokala grunden styr, och jämförelsen visar vad premium hade gjort.</span>`;
  } else if (st === "waiting" || st === "shadow_waiting" || st === "starting" || st === "shadow_starting") {
    badge = "✨ Premiumplaneringen är påslagen";
    body = `<span>Ingen plan har räknats än. Den lokala grunden styr huset tills första planen är klar.</span>`;
  } else if (st === "payment_required") {
    badge = "⚠️ Premiumplaneringen är pausad";
    body = `<span>Prenumerationen är inaktiv.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span>`;
  } else if (planner.opt_out) {
    badge = "✨ Molnplaneringen är avstängd";
    body = `<span>Du har stängt av molnplaneringen. Den lokala grunden styr huset, och säkerhetsspärrarna är alltid lokala.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span>`;
  } else if (st === "inactive" && planner.auto_pending) {
    badge = "✨ Premiumplaneringen";
    body = `<span>Molnplaneringen kopplas på automatiskt, anonymt och utan e-post. Den är inte kopplad än, så ingen molnplan finns än — den lokala grunden styr huset och EnergyWizard försöker igen automatiskt.</span>`;
  } else if (st === "inactive") {
    badge = "✨ Premiumplaneringen";
    body = `<span>Det här är den fria lokala grunden — den är inte låst och fortsätter styra huset utan premium.</span> <span class="note">Premiumplaneringen planerar hela huset efter elpris, sol, väder och komfort och får alltid de senaste förbättringarna. Gratis under öppen beta, låg avgift på sikt.</span>`;
  } else {
    badge = "⚠️ Premiumplaneringen svarar inte just nu";
    body = `<span>${st.endsWith("stale") && kl ? `Senaste plan räknades kl ${kl}. ` : ""}Den lokala grunden styr huset just nu, och säkerhetsspärrarna är alltid lokala.</span>`;
  }
  const shadowHouse = planner.shadow_house ? `<div class="note" style="margin-top:4px"><span>Huset är i skuggläge: planen visas bara som simulering och inget styrs än.</span></div>` : "";
  const cloudOn = ["working", "waiting", "starting", "failed", "stale", "payment_required"].includes(st);
  const _svAll = (typeof SV !== "undefined" && SV && SV.ok && SV.periods) ? SV.periods.all : null;
  const salesHtml = premiumSalesHtml(planner, _svAll && _svAll.days > 0 ? _svAll.saved_kr : null, (typeof SV !== "undefined" && SV && SV.ok) ? SV.benefit : null);
  const manageHtml = premiumManageHtml(planner, _svAll && _svAll.days > 0 ? _svAll.saved_kr : null, (typeof SV !== "undefined" && SV && SV.ok) ? SV.benefit : null);
  const cloudNote = cloudOn && !salesHtml && !manageHtml
    ? `<div class="note" style="margin-top:4px"><span>Molnplaneringen är på från början, anonymt och utan e-post. Gratis under öppen beta, låg avgift på sikt.</span> <span>Säkerhetsspärrarna körs alltid lokalt hemma hos dig, och lås, larm och garage rörs aldrig.</span></div>` : "";
  // EN brytare (Emil 2026-12-27): aktiv styrning på kräver skarpt hus
  // OCH aktiv molnplanering, annars skuggläge.
  const aktiv = aktivState(planner);
  const aktivBadge = hideAktiv ? "" : aktiv
    ? `<span class="chip ok">⚡ <span>Aktiv styrning på</span></span>`
    : `<span class="chip">🕶️ <span>Aktiv styrning är av</span></span>`;
  const optBtn = planner.env_locked || ER() !== "owner" ? ""
    : cloudOn ? `<button class="mini" data-a="planneroptout" style="margin-top:8px"><span>Stäng av aktiv styrning</span></button>`
    : st === "inactive" ? `<button class="mini" data-a="planneroptin" style="margin-top:8px"><span>Slå på aktiv styrning</span></button>` : "";
  return `${hideReminder ? "" : premiumDailyReminderHtml(planner, _svAll && _svAll.days > 0 ? _svAll.saved_kr : null)}<div class="premstrip" ${CL() ? 'style="border:1px solid var(--line);border-left:3px solid var(--acc);background:var(--soft,var(--card));border-radius:10px;padding:10px 12px;margin:0 0 10px;overflow-wrap:anywhere"' : ""}><div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">${aktivBadge}<b>${badge}</b></div><div style="margin-top:4px">${body}</div>${shadowHouse}${salesHtml}${manageHtml}${cloudNote}${optBtn}</div>`;
}
function planList() {
  if (!PL) return `<div class="note" style="text-align:center">Laddar…</div>`;
  const kpis = EN && EN.solar && EN.grid ? quickGrid(EN.solar, EN.grid, EN.grid.net_w, false) : "";
  return `${planListCard()}${planClockCard()}${kpis}${planSunCard()}${planPremiumCard()}`;
}
function planListCard() {
  if (!PL) return "";
  const items = PL.items || [];
  let daySaid = (PL.headline || "").includes("imorgon");   // rubriken har redan sagt dagen - raderna upprepar inte "imorgon"
  const rows = items.slice(0, 5).map((i) => {
    let when = i.when || "";
    if (when.startsWith("imorgon ")) { if (daySaid) when = when.slice(8); else daySaid = true; }
    return `<div class="plrow ${i.active ? "on" : ""}"><div class="plw">${i.active ? '<span class="chip ok">Nu</span> ' : ""}${esc(when)}</div><div><b>${esc(i.title)}</b><div class="note">${esc(i.detail)}</div></div></div>`;
  }).join("");
  return `<section class="card planlist"><div class="planhead">${(PL.headline_parts || [PL.headline]).map(part => `<span>${esc(part)}</span>`).join("")}</div>${rows}${items.length > 5 ? `<button class="link" data-a="planall" style="padding:0;font-size:.82rem;text-align:left">+${items.length - 5} till</button>` : ""}<div class="note plnote">${esc(PL.note)}</div></section>`;
}
function planClockCard() { return window.EWPlanView && PC && PC.slots && PC.slots.length ? `<section class="card pccard"><div id="pcslot"></div></section>` : ""; }
function planSunCard() {
  const sd = PL && PL.solar_days, f = (v) => v >= 10 ? v.toFixed(0) : v.toFixed(1).replace(".", ",");
  const sun = sd && sd.today_kwh != null ? `<div class="note">☀️ Sol idag ${f(sd.today_kwh)} kWh${sd.today_left_kwh != null ? ` (${f(sd.today_left_kwh)} kvar)` : ""}${sd.tomorrow_kwh != null ? ` · imorgon ${f(sd.tomorrow_kwh)} kWh` : ""}</div>` : "";
  return sun ? `<section class="card">${sun}</section>` : "";
}
function planPremiumCard() { return PL && premiumStripHtml(PL.planner_cloud) ? `<section class="card premcard">${premiumStripHtml(PL.planner_cloud)}</section>` : ""; }
function planCardDefs() {
  registerCards("plan", [
    ["plan-lista", "Planen", () => planListCard()],
    ["plan-klocka", "Planklockan", () => planClockCard()],
    ["plan-rutor", "Snabbrutor", () => (EN && EN.solar && EN.grid ? quickGrid(EN.solar, EN.grid, EN.grid.net_w, false) : "")],
    ["plan-sol", "Sol", () => planSunCard()],
    ["plan-premium", "Premium", () => planPremiumCard()],
    // Laddschemat är ingen flyttbar kortdel: det har egen flik (pagePlan).
    // Som kort låg det under alla plankort, så Planen/Laddschema såg
    // identiska ut ovanför vikningen (Emil 2026-12-29).
  ]);
}
function pagePlan() {
  const seg = `<div class="seg planseg"><button type="button" data-a="planview" data-v="plan" aria-pressed="${planView === "plan"}" class="${planView === "plan" ? "on" : ""}">Planen</button><button type="button" data-a="planview" data-v="schema" aria-pressed="${planView === "schema"}" class="${planView === "schema" ? "on" : ""}">Laddschema</button></div>`;
  // Två flikar, två innehåll: Planen = plankorten, Laddschema = bara
  // schemat. Aldrig båda samtidigt (Emil 2026-12-29).
  if (planView === "schema") return `<div class="page">${seg}${SCH ? schemaInner() : `<div class="note" style="text-align:center">Laddar…</div>`}</div>`;
  if (!PL) return `<div class="page">${seg}<div class="note" style="text-align:center">Laddar…</div></div>`;
  return `<div class="page">${seg}${cardsHtml("plan")}</div>`;
}
// ---- Schema ----------------------------------------------------------------------------------------------------------------------
const DAYS = ["Mån", "Tis", "Ons", "Tor", "Fre", "Lör", "Sön"];
function schemaInner() {
  if (!SCH) return "";
  // Vald bil först, sedan bilens schema (2026-11-08: schemat lästes innan schCar fått sitt värde -> JS-fel första gången)
  const _cs = (S && S.cars) || []; if (!_cs.some((c) => c.key === schCar) && _cs.length) schCar = _cs[0].key;
  const s = SCH[schCar];
  if (!s) return `<div class="note" style="text-align:center">Inget laddschema för den här bilen.</div>`;
  const hx = CLIM && CLIM[schCar];
  const heat = hx && hx.has_climate ? `<section class="card" style="margin-top:12px"><h4>Kupévärme</h4>
    <div class="note">Varm till klockan, upp till två tider per dag och olika varje dag (till exempel morgon och hemresa). Bilen ska vara hemma eller inkopplad.</div>
    ${DAYS.map((d, i) => `<div class="card srow climrow"><b>${d}</b>${[0, 1].map((k) => { const x = hx.week[i][k]; return `<button class="sw ${x.enabled ? "on" : ""}" data-a="clim" data-f="en" data-d="${i}" data-k="${k}" aria-label="${d} tid ${k + 1} på/av"></button><button class="tm" data-a="climclock" data-d="${i}" data-k="${k}" aria-label="${d} varm kl, tid ${k + 1}"><span>${x.time}</span></button>`; }).join("")}</div>`).join("")}
    <div class="crow" style="margin-top:8px"><button class="mini" data-a="climall">Samma som måndag alla dagar</button></div>
    <div class="card srow"><b>Temperatur</b><span class="note" style="flex:1"></span><div class="step"><button data-a="clim" data-f="t-">−</button><span>${hx.temp}°</span><button data-a="clim" data-f="t+">+</button></div></div>
    <div class="card srow"><b style="white-space:nowrap">Håll varm</b><span style="flex:1"></span><div class="step"><button data-a="clim" data-f="h-">−</button><span>${hx.hold_min ? hx.hold_min + " min" : "av"}</span><button data-a="clim" data-f="h+">+</button></div></div>
    <div class="note">Värmer igen när bilen svalnat, och slutar när bilen flyttas från huset. Fungerar även utan kabel. Starttiden räknas ur hur kall bilen är.</div></section>` : "";
  return `<div class="seg">${_cs.map((c) => `<button data-a="schcar" data-v="${esc(c.key)}" class="${schCar === c.key ? "on" : ""}">${esc(c.name)}</button>`).join("")}</div>
  <div class="note" style="text-align:center">Klar till vald tid och batterinivå. Av = laddar bara enligt pris/Auto.</div>
  <div class="sched">${DAYS.map((d, i) => { const x = s[i]; return `<div class="card srow"><b>${d}</b><button class="sw ${x.enabled ? "on" : ""}" data-a="sch" data-d="${i}" data-f="enabled" aria-label="${d} på/av"></button><button class="tm" data-a="schclock" data-d="${i}" aria-label="${d} klar kl"><span>${x.time}</span></button><div class="step"><button data-a="sch" data-d="${i}" data-f="soc-">−</button><span>${x.soc}%</span><button data-a="sch" data-d="${i}" data-f="soc+">+</button></div></div>`; }).join("")}</div>${heat}`;
}
// ---- Grafer ----------------------------------------------------------------------------------------------------------------------
const hiddenSer = (key) => String(LS.get("ew_hide_" + key, "")).split(",").filter((x) => x !== "").map(Number);
function chart(title, unit, series, labels, colors, names, key) {
  const hid = hiddenSer(key || title), vis = series.map((_, k) => !hid.includes(k));
  const all = series.filter((_, k) => vis[k]).flat().filter((v) => v != null);
  const legend = names ? `<div class="legend">${names.map((nm, k) => `<button class="${vis[k] ? "" : "off"}" data-a="ser" data-v="${key || title}:${k}"><i style="background:${colors[k]}"></i>${nm}</button>`).join("")}</div>` : "";
  if (!all.length) return `<section class="card chart"><div class="ch"><b>${title}</b></div>${legend}<div class="note">${series.some((s) => s.some((v) => v != null)) ? "Alla linjer är dolda – tryck på en förklaring ovan" : "Ingen data"}</div></section>`;
  const mn = Math.min(...all), mx = Math.max(...all), rg = mx - mn || 1, W = 300, Hh = 70, n = labels.length;
  const X = (i) => (n <= 1 ? 0 : (i / (n - 1)) * W), Y = (v) => Hh - 4 - ((v - mn) / rg) * (Hh - 10);
  const paths = series.map((s, k) => { if (!vis[k]) return ""; let d = ""; s.forEach((v, i) => { if (v != null) d += (d ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1); }); return `<path d="${d}" fill="none" stroke="${colors[k]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`; }).join("");
  // Skala: tre hjälplinjer med värden (min, mitten, max) så att man ser vad kurvan betyder
  const grid = [0, 0.5, 1].map((q) => { const v = mn + q * rg, y = Y(v); return `<line x1="0" x2="${W}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="currentColor" stroke-opacity=".12" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>`; }).join("");
  const ylab = [1, 0.5, 0].map((q) => `<span style="position:absolute;right:2px;top:${(((Hh - 4 - q * (Hh - 10)) / Hh) * 100).toFixed(1)}%;transform:translateY(-50%);font-size:.66rem;opacity:.6">${f1(mn + q * rg, unit === moneyUnit() ? 2 : 1)}</span>`).join("");
  const last = series.map((s, k) => vis[k] ? [...s].reverse().find((v) => v != null) : null);
  return `<section class="card chart"><div class="ch"><b style="color:var(--txt)">${title}</b><span>${last.map((v, k) => v == null ? "" : `<span style="color:${colors[k]}">${f1(v, unit === moneyUnit() ? 2 : 1)}</span>`).filter(Boolean).join(" · ")} ${unit}</span></div>${legend}<div style="position:relative;flex:1;min-height:0"><svg viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none" style="color:var(--mut);position:absolute;inset:0;width:100%;height:100%">${grid}${paths}</svg>${ylab}</div><div class="ch"><span>${labels[0] ?? ""}:00</span><span>${labels[Math.floor((n - 1) / 2)] ?? ""}:00</span><span>${labels[n - 1] ?? ""}:00</span></div></section>`;
}
// ---- Historik (inspirerat av FTW:s History-vy, egen implementation) ------------------------------------------------------------
let histView = LS.get("ew_hist_view", "energi");
const HC = { grid: "#38bdf8", solar: "#f97316", battery: "#a78bfa", house: "var(--mut)" };
function kwhCell(l, v, c) { return `<div class="kc" style="border-color:${c}"><span>${l}</span><b>${v == null ? "–" : f1(v, v >= 100 ? 0 : 1)}<small> kWh</small></b></div>`; }
function powerSvg(sr) {                                   // nät/sol/hus/batteri runt nollan: uppåt = in i huset, nedåt = ut
  if (!sr || !sr.t.length) return `<div class="note">Ingen data</div>`;
  const ser = [[sr.grid_kw, HC.grid], [sr.solar_kw.map((v) => (v == null ? null : -v)), HC.solar], [sr.house_kw, HC.house]];
  if (sr.battery_kw.some((v) => v != null)) ser.push([sr.battery_kw, HC.battery]);
  const all = ser.flatMap(([s]) => s).filter((v) => v != null), mx = Math.max(0.5, ...all.map(Math.abs)), W = 300, Hh = 100, n = sr.t.length;
  const X = (i) => (n <= 1 ? 0 : (i / (n - 1)) * W), Y = (v) => Hh / 2 - (v / mx) * (Hh / 2 - 4);
  const paths = ser.map(([s, c]) => { let d = ""; s.forEach((v, i) => { if (v != null) d += (d ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1); }); return `<path d="${d}" fill="none" stroke="${c}" stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`; }).join("");
  const lbl = (x) => sr.range === "24h" ? x.slice(11, 16) : `${x.slice(8, 10)}/${x.slice(5, 7)}`;
  // #371: tryck på grafen -> stor, lättläst version (bigChartSheet)
  return `<div role="button" tabindex="0" data-a="bigchart" style="cursor:zoom-in"><div class="ch"><span>${f1(mx, 0)} kW in</span><span class="note" style="margin:0">Tryck för större</span></div><svg viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none"><line x1="0" x2="${W}" y1="${Hh / 2}" y2="${Hh / 2}" stroke="var(--line)" vector-effect="non-scaling-stroke"/>${paths}</svg><div class="ch"><span>${lbl(sr.t[0])}</span><span>${f1(mx, 0)} kW ut</span><span>nu</span></div></div>`;
}
// #371 (Emil 2026-11-13): grafen var svår att läsa. Stor vy med axlar, tider, teckenförklaring, periodval och
// värden där man trycker eller drar med fingret.
function bigPowerSvg(sr) {
  if (!sr || !sr.t.length) return `<div class="note">Ingen data</div>`;
  const ser = [["Nät", sr.grid_kw, HC.grid], ["Sol", sr.solar_kw.map((v) => (v == null ? null : -v)), HC.solar], ["Hus", sr.house_kw, HC.house]];
  if (sr.battery_kw.some((v) => v != null)) ser.push(["Batteri", sr.battery_kw, HC.battery]);
  const all = ser.flatMap(([, s]) => s).filter((v) => v != null), mx = Math.max(0.5, ...all.map(Math.abs));
  const W = 1000, H = 460, L = 54, R = 12, T = 14, B = 34, pw = W - L - R, ph = H - T - B, n = sr.t.length;
  const X = (i) => L + (n <= 1 ? 0 : (i / (n - 1)) * pw), Y = (v) => T + ph / 2 - (v / mx) * (ph / 2);
  const grid = [mx, mx / 2, 0, -mx / 2, -mx].map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="var(--line)" stroke-width="${v === 0 ? 1.6 : 0.8}" ${v === 0 ? "" : 'stroke-dasharray="4 6"'}/><text x="${L - 6}" y="${(Y(v) + 4).toFixed(1)}" font-size="15" fill="var(--mut)" text-anchor="end">${v > 0 ? "+" : ""}${f1(v, mx >= 5 ? 0 : 1)}</text>`).join("");
  const lbl = (x) => sr.range === "24h" ? x.slice(11, 16) : sr.range === "1y" ? `${x.slice(5, 7)}/${x.slice(2, 4)}` : `${x.slice(8, 10)}/${x.slice(5, 7)}`;
  const ticks = [0, 0.2, 0.4, 0.6, 0.8, 1].map((f) => Math.round(f * (n - 1))).map((i) => `<text x="${X(i).toFixed(1)}" y="${H - 10}" font-size="15" fill="var(--mut)" text-anchor="${i === 0 ? "start" : i === n - 1 ? "end" : "middle"}">${esc(lbl(sr.t[i]))}</text>`).join("");
  const paths = ser.map(([, s, c]) => { let d = ""; s.forEach((v, i) => { if (v != null) d += (d ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1); }); return `<path d="${d}" fill="none" stroke="${c}" stroke-width="2.2" stroke-linejoin="round"/>`; }).join("");
  const legend = ser.map(([nm, , c]) => `<span style="display:inline-flex;align-items:center;gap:6px;margin-right:14px"><span style="width:14px;height:4px;border-radius:2px;background:${c}"></span>${nm}</span>`).join("");
  return `<div class="note" style="margin:0 0 6px">${legend}</div>
    <div class="note" style="margin:0 0 4px">kW · uppåt = in i huset (köpt), nedåt = ut (sålt, solproduktion)</div>
    <div id="bigwrap" style="position:relative;touch-action:none">
      <svg id="bigsvg" viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">${grid}${ticks}${paths}<line id="bigcur" x1="0" x2="0" y1="${T}" y2="${T + ph}" stroke="var(--txt)" stroke-width="1.2" opacity="0"/></svg>
      <div id="bigtip" class="card" style="position:absolute;top:6px;left:60px;padding:8px 10px;font-size:.85rem;pointer-events:none;display:none;min-width:150px"></div>
    </div>
    <div class="note" style="margin-top:6px">Tryck eller dra över grafen för att se värdena.</div>`;
}
function bigChartSheet() {
  const draw = () => {
    sheet(`<div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><h3 style="margin:0">Effekt</h3><button class="mini" data-a="closesheet">Stäng</button></div>
      <div class="seg" style="margin:8px 0">${[["24h", "24 h"], ["7d", "7 d"], ["30d", "30 d"], ["1y", "1 år"]].map(([k, l]) => `<button data-a="bigrange" data-v="${k}" class="${hxRange === k ? "on" : ""}">${l}</button>`).join("")}</div>
      ${bigPowerSvg(HX && HX.series)}`);
    const p = $("#sheet .panel"); if (p) { p.style.maxWidth = "1100px"; p.style.width = "100%"; p.style.maxHeight = "94dvh"; }
    const sr = HX && HX.series, svg = $("#bigsvg"), tip = $("#bigtip"), cur = $("#bigcur");
    if (!sr || !svg) return;
    const n = sr.t.length, L = 54, pw = 1000 - 54 - 12;
    const kw = (v) => v == null ? "–" : effekt(Math.abs(v) * 1000);
    const show = (ev) => {
      const r = svg.getBoundingClientRect(), x = ((ev.clientX - r.left) / r.width) * 1000;
      const i = Math.max(0, Math.min(n - 1, Math.round(((x - L) / pw) * (n - 1))));
      const cx = L + (n <= 1 ? 0 : (i / (n - 1)) * pw);
      cur.setAttribute("x1", cx); cur.setAttribute("x2", cx); cur.setAttribute("opacity", ".6");
      const g = sr.grid_kw[i], when = sr.t[i].slice(0, 16).replace("T", " ");
      tip.innerHTML = `<b>${esc(when)}</b><br>Nät: ${kw(g)} ${g != null ? (g < 0 ? "säljer" : "köper") : ""}<br>Sol: ${kw(sr.solar_kw[i])}<br>Hus: ${kw(sr.house_kw[i])}${sr.battery_kw.some((v) => v != null) ? `<br>Batteri: ${kw(sr.battery_kw[i])} ${sr.battery_kw[i] != null ? (sr.battery_kw[i] < 0 ? "laddar ur" : "laddar") : ""}` : ""}`;
      tip.style.display = "block";
      const left = (cx / 1000) * r.width; tip.style.left = (left > r.width / 2 ? Math.max(0, left - 170) : left + 12) + "px";
    };
    svg.addEventListener("pointerdown", (e) => { svg.setPointerCapture(e.pointerId); show(e); });
    svg.addEventListener("pointermove", (e) => { if (e.buttons || e.pointerType === "mouse") show(e); });
  };
  draw();
  bigChartSheet.redraw = draw;
}
function dayWhen(iso) {
  if (!iso) return "";
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)} ${iso.slice(11, 16)}`;
}
function dayChart(d) {
  if (!d || !d.ok || !(d.hours || []).length) return `<section class="card dayc"><div class="note" style="text-align:center">${d ? "Ingen data" : "Laddar…"}</div></section>`;
  const hours = d.hours, n = hours.length, price = d.price || [], solar = d.solar_kw || [], fut = d.future || [], lanes = d.lanes || [];
  const firstFut = fut.findIndex(Boolean);
  const nowIdx = firstFut < 0 ? n - 1 : Math.max(0, firstFut - 1);
  const ps = price.filter((v) => v != null);
  const pMax = Math.max(0.5, ...ps, 0), pMin = Math.min(0, ...ps);
  const sMax = Math.max(0.5, ...solar.filter((v) => v != null));
  const slot = 18, top = 16, pH = 112, laneH = 26, bot = 22;
  const plotW = n * slot, H = top + pH + 8 + lanes.length * laneH + bot;
  const Yp = (v) => top + 4 + (pH - 12) * (1 - (v - pMin) / (pMax - pMin || 1));
  const y0 = Yp(0);
  let bars = "", path = "", pen = false;
  solar.forEach((v, i) => {
    if (v == null || v <= 0) return;
    const h = (v / sMax) * (pH - 18), x = i * slot + 3;
    bars += `<rect x="${x.toFixed(1)}" y="${(y0 - h).toFixed(1)}" width="${slot - 6}" height="${h.toFixed(1)}" fill="#fbbf24" opacity="${fut[i] ? ".35" : ".78"}"/>`;
  });
  price.forEach((v, i) => {
    if (v == null) { pen = false; return; }
    const y = Yp(v).toFixed(1), x0 = (i * slot).toFixed(1), x1 = ((i + 1) * slot).toFixed(1);
    path += pen ? `V${y}H${x1}` : `M${x0} ${y}H${x1}`;
    pen = true;
  });
  const nx = (firstFut < 0 ? n : firstFut) * slot;
  const scale = [pMax, (pMax + pMin) / 2, pMin].map((v) => `<span class="ps" style="top:${Yp(v).toFixed(1)}px">${f1(v, 1)}</span>`).join("");
  let laneSvg = "", laneLabs = "";
  lanes.forEach((ln, li) => {
    const y = top + pH + 10 + li * laneH;
    laneLabs += `<span class="ln" style="top:${y + 3}px">${esc(ln.label)}</span>`;
    (ln.values || []).forEach((v, i) => {
      if (v == null || v <= 0.02) return;
      const op = ((fut[i] ? 0.12 : 0.2) + v * (fut[i] ? 0.45 : 0.8)).toFixed(2);
      laneSvg += `<rect x="${i * slot + 2}" y="${y + 4}" width="${slot - 4}" height="14" rx="3" fill="${ln.color}" opacity="${op}"${fut[i] ? ` stroke="${ln.color}" stroke-dasharray="2 2" stroke-width="1"` : ""}/>`;
    });
  });
  let labels = "";
  hours.forEach((h, i) => {
    const hr = +h.slice(11, 13);
    if (hr % 6 !== 0 && i !== n - 1) return;
    labels += `<text data-h="${esc(h)}" x="${i * slot + slot / 2}" y="${H - 6}" text-anchor="middle" fill="currentColor" opacity=".6" font-size="10">${String(hr).padStart(2, "0")}</text>`;
  });
  const lastI = price.reduce((a, v, i) => (v != null ? i : a), nowIdx);
  const until = dayWhen(hours[lastI]);
  const nowPrice = price[nowIdx];
  return `<section class="card dayc" data-until="${esc(hours[lastI])}" data-lastprice="${price[lastI] == null ? "" : price[lastI]}"><div class="chead"><div><b>Dygnet</b><div class="note">Vänster om strecket är uppmätt. Höger är planerat, till sista priset från leverantören${until ? ` · ${until}` : ""}.</div></div><div class="nowp">${f1(nowPrice, 2)} <small>${moneyUnit()}</small><div class="note">nu</div></div></div><div class="dayleg"><span><i style="background:#38bdf8"></i>Elpris</span><span><i style="background:#fbbf24"></i>Sol</span><span>Starkare färg = mer</span></div><div class="dayframe"><div class="daylabs" style="height:${H}px">${scale}${laneLabs}</div><div class="dayscroll" data-nowx="${nx}"><svg viewBox="0 0 ${plotW} ${H}" width="${plotW}" height="${H}" role="img" aria-label="Elpris dygnet"><line x1="0" x2="${plotW}" y1="${y0.toFixed(1)}" y2="${y0.toFixed(1)}" stroke="currentColor" stroke-opacity=".15"/>${bars}<path d="${path}" fill="none" stroke="#38bdf8" stroke-width="2"/>${laneSvg}<line data-now x1="${nx}" x2="${nx}" y1="${top}" y2="${H - bot}" stroke="currentColor" stroke-opacity=".7" stroke-dasharray="3 3"/>${labels}</svg></div></div></section>`;
}
function historikCardDefs() {
  registerCards("historik", [
    ["hist-dygnet", "Dygnet", () => (histView === "pris" ? dayChart(TL) : "")],
    ["hist-temp", "Temperatur inne / ute", () => {
      if (histView !== "temp" || !HIST) return "";
      return `<div class="charts one">${chart("Temperatur inne / ute", "°C", [HIST.indoor, HIST.outdoor], HIST.t, ["var(--warn)", "var(--mut)"], ["Inne", "Ute"], "temp")}</div>`;
    }],
    ["hist-summor", "Energi", () => {
      if (histView !== "energi" || !HX) return "";
      const t = HX.totals[hxPeriod];
      const cells = t ? [kwhCell("Förbrukat", t.used_kwh, HC.house), t.solar_kwh != null ? kwhCell("Solel", t.solar_kwh, HC.solar) : "", kwhCell("Köpt", t.bought_kwh, HC.grid), kwhCell("Sålt", t.sold_kwh, HC.grid), t.battery_in_kwh != null ? kwhCell("Batteri in", t.battery_in_kwh, HC.battery) : "", t.battery_out_kwh != null ? kwhCell("Batteri ut", t.battery_out_kwh, HC.battery) : ""].join("") : `<div class="note">Ingen mätdata</div>`;
      return `<section class="card hxtot"><div class="seg">${[["today", "Idag"], ["yesterday", "Igår"], ["7d", "7 dagar"], ["30d", "30 dagar"]].map(([k, l]) => `<button data-a="hp" data-v="${k}" class="${hxPeriod === k ? "on" : ""}">${l}</button>`).join("")}</div><div class="kgrid">${cells}</div>${t && t.summary ? `<div class="note hxsum">${esc(t.summary)}</div>` : ""}</section>`;
    }],
    ["hist-graf", "Effektgraf", () => {
      if (histView !== "energi" || !HX) return "";
      const L = HX.latest || {};
      const w = (x) => (x == null ? "–" : Math.abs(x) >= 1000 ? `${f1(x / 1000)} kW` : `${Math.round(x)} W`);
      return `<section class="card chart hxchart"><div class="seg">${[["24h", "24 h"], ["7d", "7 d"], ["30d", "30 d"], ["1y", "1 år"]].map(([k, l]) => `<button data-a="hr" data-v="${k}" class="${hxRange === k ? "on" : ""}">${l}</button>`).join("")}</div>${powerSvg(HX.series)}
    <div class="latest"><span style="border-color:${HC.grid}">Nät <b>${L.grid_w == null ? "–" : w(Math.abs(L.grid_w))}</b> ${L.grid_w != null && L.grid_w < -50 ? "säljer" : "köper"}</span><span style="border-color:${HC.solar}">Sol <b>${w(L.solar_w)}</b></span>${L.battery_w != null ? `<span style="border-color:${HC.battery}">Batteri <b>${w(Math.abs(L.battery_w))}</b></span>` : ""}<span style="border-color:${HC.house}">Hus <b>${w(L.house_w)}</b></span></div>
    <button class="link" data-a="peaks" style="padding:0;font-size:.8rem;text-align:left">Effekttoppar denna månad</button></section>`;
    }],
    ["hist-journal", "Höll vi planen?", () => (histView === "energi" && window.EWJournal && JR && JR.ok ? `<section class="card" id="journalcard">${EWJournal.html(JR, { compact: true, back: jBack })}</section>` : "")],
    ["hist-dolda", "Dolda laster", () => hiddenLoadsHtml(HL)],
  ]);
}
// Dolda laster (#1174): samma insikt som webben, bara läsning. Ägaren kan
// namnge eller avfärda. Kortet stänger aldrig av något.
function hiddenLoadsHtml(d) {
  const tr = (text) => (window.I18N ? I18N.tr(text) : text);
  const plain = (v, digits) => (Number.isFinite(v) ? v.toFixed(digits).replace(".", ",") : "–");
  const money = (v) => (Number.isFinite(v) ? `${plain(v, 0)} ${moneyUnit()}` : null);
  const cov = (d && d.coverage) || {};
  const head = `<h3 style="margin:0 0 6px">${esc(tr("Dolda laster"))}</h3>`;
  if (!d) return `<section class="card" id="hiddenloadscard" data-noi18n>${head}<div class="note">${esc(tr("Laddar…"))}</div></section>`;
  if (d.state === "unavailable")
    return `<section class="card" id="hiddenloadscard" data-noi18n>${head}<div class="note">${esc(tr("Historiken kunde inte läsas just nu, så inga siffror visas. Försök igen om en stund."))}</div></section>`;
  if (d.state === "no_data" || (!d.step && !d.always_on))
    return `<section class="card" id="hiddenloadscard" data-noi18n>${head}<div class="note">${esc(tr("Inte tillräckligt med historik ännu för att hitta dolda laster. EnergyWizard samlar förbrukning och utetemperatur och visar insikter här när det finns tillräckligt att jämföra - det fungerar även i skuggläge."))}</div><div class="note" style="margin-top:6px">${esc(tr(`Historik hittills: ${cov.days || 0} dygn.`))}</div></section>`;
  const owner = ER() === "owner";
  const markRow = (key, insight) => {
    if (!owner) return "";
    if (insight.dismissed)
      return `<div class="note" style="margin-top:8px">${esc(tr("Avfärdad av dig."))} <button class="mini" data-a="hlshow" data-v="${key}">${esc(tr("Visa igen"))}</button></div>`;
    return `<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px"><input id="hlname-${key}" maxlength="60" value="${esc(insight.name || "")}" placeholder="${esc(tr("Vad är det? Namnge den"))}" style="flex:1;min-width:140px"><button class="mini" data-a="hlsave" data-v="${key}">${esc(tr("Spara namn"))}</button><button class="mini" data-a="hldismiss" data-v="${key}">${esc(tr("Avfärda"))}</button></div>`;
  };
  let body = "";
  const st = d.step;
  if (st) {
    const signed = (st.threshold_c < 0 ? "-" : "+") + plain(Math.abs(st.threshold_c), 1);
    const cost = money(st.est_money_per_year);
    body += `<div style="border-top:1px solid var(--line);padding-top:10px"><div><b>${esc(st.name || tr("Okänd last"))}</b></div><div style="margin-top:4px">${esc(tr(`Något börjar dra ungefär ${plain(st.step_w, 0)} W när det är under ${signed} °C ute. Vet du vad det är?`))}</div><div class="note" style="margin-top:4px">${esc(tr(`Uppskattning: ${plain(st.est_kwh_per_year, 0)} kWh per år${cost ? `, ungefär ${cost} per år` : ""}, räknat med husets verkliga elpris under timmarna under tröskeln och ${cov.span_days || 0} dygns historik. Osäkerhet ungefär ±${plain(st.uncertainty_w, 0)} W.`))}</div><div class="note" style="margin-top:4px">${esc(tr("EnergyWizard stänger aldrig av den här lasten. Är det frostskydd, till exempel en värmekabel på ett vattenrör, ska den inte pausas utan en lokal fallback som fungerar även om EnergyWizard stannar - rör kan frysa."))}</div>${markRow("step", st)}</div>`;
  }
  const ao = d.always_on;
  if (ao) {
    const cost = money(ao.money_per_year);
    body += `<div style="border-top:1px solid var(--line);padding-top:10px;margin-top:10px"><div><b>${esc(ao.name || tr("Alltid på / standby"))}</b></div><div style="margin-top:4px">${esc(tr(`Husets lägsta stadiga nattförbrukning är ungefär ${plain(ao.w, 0)} W. Det motsvarar ungefär ${plain(ao.kwh_per_year, 0)} kWh per år${cost ? `, ungefär ${cost} per år` : ""} med husets verkliga elpris.`))}</div>${ao.rising ? `<div style="margin-top:4px;color:var(--warn)"><b>${esc(tr(`Varning: nattminimum har stigit från ungefär ${plain(ao.earlier_w, 0)} W till ${plain(ao.recent_w, 0)} W. Något kan ha gått sönder eller glömts på, till exempel en kyl som går hela tiden eller en värmare.`))}</b></div>` : ""}<div class="note" style="margin-top:4px">${esc(tr(`Mätt som nattminimum under ${ao.nights} nätter, kända laster som värmepump, spa och elbil borträknade där de mäts. EnergyWizard visar bara detta - okända laster stängs aldrig av automatiskt.`))}</div>${markRow("always_on", ao)}</div>`;
  }
  return `<section class="card" id="hiddenloadscard" data-noi18n>${head}<div class="note" style="margin-bottom:6px">${esc(tr("Hittat i husets egen historik. Bara en insikt - du bestämmer om något ska ändras."))}</div>${body}<div class="note" id="hlmsg" style="margin-top:8px"></div></section>`;
}
async function saveHiddenLoadMarks(mutate) {
  if (!HL) return;
  const marks = JSON.parse(JSON.stringify(HL.marks || {}));
  mutate(marks);
  try {
    await api("hidden-loads/marks", marks);
    HL = await api("hidden-loads");
    render();
  } catch (e) {
    const msg = document.getElementById("hlmsg");
    if (msg) msg.textContent = e.message;
    else toast(e.message);
  }
}
function pageHistorik() {
  const report = reportOpenedHtml();
  const seg = `<div class="seg">${[["energi", "Energi"], ["temp", "Temperatur"], ["pris", "Elpris"]].map(([k, l]) => `<button data-a="histview" data-v="${k}" class="${histView === k ? "on" : ""}">${l}</button>`).join("")}</div>`;
  if (histView === "temp" && !HIST) return `<div class="page">${report}${seg}<div class="note" style="text-align:center">Laddar…</div></div>`;
  if (histView === "energi" && !HX) return `<div class="page">${report}${seg}<div class="note" style="text-align:center">Laddar…</div></div>`;
  return `<div class="page">${report}${seg}${cardsHtml("historik")}</div>`;
}
// ---- ram, render, laddning ----------------------------------------------------------------------------------------------------------
// Version i sidhuvudet: "✓ senaste" bara när det är bekräftat, annars en knapp om en nyare finns (update_check.py)
let UPD = null, updAt = 0;
let NEWS = null, newsAt = 0;
let AUTOUPD = null;            // autouppdatering (api/update-trial): på som standard för alla, opt-out            // veckobrevet: {status: none|pending|confirmed, email, dismissed} (api/news, bara ägaren)
function verText() {                                   // versionsrad kör/senaste (Emil 2026-12-31: ska alltid framgå)
  const u = UPD && UPD.status, v = (u && u.running) || (S && S.version);
  if (!v || ["dev", "local", "unknown"].includes(String(v).toLowerCase())) return "";
  const shown = /^[0-9a-f]{40}$/.test(v) ? v.slice(0, 7) : v;
  const latest = u && u.latest ? ` · <span>senaste</span> v${esc(u.latest)}${u.outdated ? "" : " ✓"}` : "";
  return `<span>Du kör</span> v${esc(shown)}${latest}`;
}
function verBadge() {   // diskret i headern (Emil 2027-01-01): v1.1034 ✓, eller ⬆ v1.1034 → v1.1035 tryckbar
  const u = UPD && UPD.status, v = (u && u.running) || (S && S.version);
  if (!v || ["dev", "local", "unknown"].includes(String(v).toLowerCase())) return "";
  const shown = /^[0-9a-f]{40}$/.test(v) ? v.slice(0, 7) : v;
  if (u && u.outdated && u.latest)
    return `<button class="ver" data-a="update" title="tryck för att uppdatera" style="color:var(--warn);background:none;border:0;padding:0;font:inherit;font-size:.72rem;cursor:pointer">⬆ v${esc(shown)} → v${esc(u.latest)}</button>`;
  return `<span class="ver note" style="font-size:.72rem">v${esc(shown)}${u && u.latest ? " ✓" : ""}</span>`;
}
function versionFooter() {                             // versionsrad längst ner i Inställningar; tryck uppdaterar (provkörning/rollback)
  const u = UPD && UPD.status, t = verText();
  if (!t) return "";
  if (u && u.outdated && u.latest)
    return `<button class="mini" data-a="update" style="width:100%;margin-top:10px;display:block;text-align:center;line-height:1.45;white-space:normal;padding:12px 14px">⬆️ ${t} · <span>tryck för att uppdatera</span></button>`;
  return `<div class="note" style="text-align:center;margin-top:10px">EnergyWizard · ${t}</div>`;
}
// ---- Android-appen: ny version (Emil 2026-12-28) ----------------------------------------------------------------------------------
// Appen skickar sin version i user agent ("EnergyWizardAndroid/0.3.4"); servern vet senaste GitHub-release
// (update_check.android_status via api/update-status). Även äldre appar utan egen koll får då en rad på Hem
// som man bara trycker på - länken öppnas i webbläsaren och hämtar APK:n.
const ANDROID_APK = "https://github.com/murre87/energywizard-android/releases/latest/download/energywizard-android.apk";
// Installationsrutan (ny användare, ingen appversion känd) pekar på sajtens publika spegel:
// Android-repot är privat, så direktlänken ovan svarar 404 utan inloggning. Spegeln uppdateras
// vid varje signerad release (docs/downloads/ i energywizard-repot).
const ANDROID_APK_PUBLIC = "https://murre87.github.io/energywizard/downloads/energywizard-android.apk";
function appVersion() { const m = /EnergyWizardAndroid\/([0-9][0-9A-Za-z.\-]*)/.exec(navigator.userAgent || ""); return m ? m[1] : ""; }
function verNewer(a, b) {                              // true om a > b (0.3.10 > 0.3.9; -beta och liknande ignoreras)
  const p = (v) => String(v || "").replace(/^v/i, "").split(/[-+]/)[0].split(".").map((x) => parseInt(x, 10) || 0);
  const x = p(a), y = p(b);
  for (let i = 0; i < Math.max(x.length, y.length); i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); }
  return false;
}
function androidUpdate() {                             // {latest, url} när Android-appen är äldre än senaste release, annars null
  const a = UPD && UPD.android, mine = appVersion();
  if (!isNativeApp() || !a || !a.latest || !mine || !verNewer(a.latest, mine)) return null;
  return { latest: String(a.latest).replace(/^v/i, ""), url: a.apk || ANDROID_APK };
}
function appUpdateBar() {
  if (verNewer(appVersion(), "0.3.99")) return "";       // 0.4.0+ visar sin egen native uppdateringsrad + Android-notis
  const u = androidUpdate();
  if (!u || LS.get("ew_appupd_dismissed_" + u.latest, "") === "1") return "";
  return `<div class="appupd" role="status"><a href="${esc(u.url)}" style="flex:1;min-width:0;color:inherit;text-decoration:none;display:flex;justify-content:space-between;gap:10px;align-items:center"><span><span>Ny version av appen</span> ${esc(u.latest)}</span><b>Uppdatera</b></a><button class="appupdx" data-a="appupddismiss" aria-label="Stäng">×</button></div>`;
}
function updateSheet() {
  const u = (UPD && UPD.status) || {};
  const how = u.kind === "addon" ? "Öppna Home Assistant → <b>Inställningar → Tillägg → ⋮ → Sök efter uppdateringar</b>, öppna sedan <b>EnergyWizard</b> och tryck <b>Uppdatera</b>." : u.install === "commit" ? "<span>Hämta den nya bilden och starta om containern, eller låt Watchtower göra det:</span> <code>docker pull ghcr.io/murre87/energywizard:latest</code>" : "Hämta den nya bilden (<code>docker compose pull</code> och starta om) eller låt Watchtower göra det.";
  const behind = u.versions_behind != null ? ` <span>Du ligger ${u.versions_behind} versioner efter.</span>` : "";
  sheet(`<h3><span>Ny version: ${esc(u.latest || "")}</span></h3><div class="note" style="margin-bottom:8px"><span>Du kör ${esc(u.running || "en äldre version")}.</span>${behind} <span>Nya versioner har rättningar och förbättringar, och fel som redan är rättade försvinner först när du uppdaterat.</span></div><p id="updtrialhow">${how}</p><div style="display:flex;gap:8px;flex-wrap:wrap"><button class="mini" id="updtrial" hidden style="font-weight:700">Uppdatera med provkörning</button><a class="mini" href="${esc(u.changelog || "")}" target="_blank" rel="noopener">Vad är nytt</a><button class="mini" data-a="updatedismiss">Visa inte igen för den här versionen</button></div>`);
  api("update-trial").then((tr) => {
    if (!tr || !tr.enabled) return;
    const btn = document.getElementById("updtrial");
    const howEl = document.getElementById("updtrialhow");
    if (!btn) return;
    btn.hidden = false;
    if (howEl) howEl.textContent = tr.automatic_rollback
      ? "Den nya versionen provas. Kraschar den eller bevisas den inte frisk i tid går installationen själv tillbaka till den gamla versionen."
      : "Home Assistant tar en backup först. Går något fel återställer du backupen i Home Assistant.";
    btn.onclick = async () => {
      btn.disabled = true; btn.textContent = "Provkörning pågår";
      try { await api("update-trial-start", {}); }
      catch (e) { btn.disabled = false; btn.textContent = "Uppdatera med provkörning"; toast("⚠ " + (e.message || "Uppdateringen startade inte."), 6000); }
    };
  }).catch(() => {});
}
// unslop 2026-11: överst priset just nu och hur det ligger (i stället för en slumpad rad)
function priceCard() {
  const g = EN && EN.grid; if (!g) return "";
  const perKwh = (v) => v == null ? "–" : `${f1(v, 2)} <small>${moneyUnit()}/kWh</small>`;
  const weather = GR && GR.weather ? `<div class="weather"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M7 18h10a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.2 12 3.5 3.5 0 0 0 7 18z"/></svg><span>${esc(GR.weather)}</span></div>` : "";
  return `<section class="card pricecard"><div><div class="small mut">Spotpris inkl. moms</div><div class="big spot">${perKwh(g.spot_price)}</div><div class="mut sub2">just nu</div></div><div><div class="small mut">Totalt pris</div><div class="big">${perKwh(g.total_purchase_price)}</div><div class="mut sub2">inkl. nät, skatt och moms</div></div>${weather}</section>`;
}
function merJustNu() {
  // Mockens "Mer just nu": förbrukarna som inte står i flödet (varmvatten + bilar),
  // med riktiga värden ur flödet/bilarna. Husbatteri bara om huset har ett (noden finns då).
  const nodes = (FL && FL.nodes) || [];
  const row = (icon, name, sub, val, attrs) => `<div class="mrow" ${attrs || ""}><div class="ic">${icon}</div><div><b>${name}</b><small>${sub}</small></div><div class="val">${val}</div></div>`;
  const ic = {
    drop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 3c3 4.5 6 8.2 6 11.5A6 6 0 0 1 6 14.5C6 11.2 9 7.5 12 3z"/></svg>',
    car: ICON.bil,
    batt: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="2" y="8" width="17" height="8" rx="2.5"/><path d="M22 11v2M10 10l-2 2.5h3L9 15"/></svg>',
  };
  const rows = [];
  const vv = nodes.find((n) => n.key === "varmvatten");
  if (vv) rows.push(row(ic.drop, "Varmvatten", esc(vv.detail || ""), effekt(vv.w), 'data-a="tab" data-v="hus" role="button" tabindex="0"'));
  const batt = nodes.find((n) => n.key === "batteri");
  if (batt) rows.push(row(ic.batt, "Batteri", esc(batt.detail || ""), effekt(batt.w), 'data-a="battery" role="button" tabindex="0"'));
  ((S && S.cars) || []).forEach((c) => {
    const sub = c.charging ? `laddar ${f1(c.power_kw)} kW` : !c.home ? "borta" : c.plugged ? "inkopplad" : "hemma";
    rows.push(row(ic.car, esc(c.name.split(" ")[0]), sub, `${c.soc != null ? c.soc + " %" : "–"}<small>${effekt(c.charging ? c.power_kw * 1000 : 0)}</small>`, 'data-a="tab" data-v="bil" role="button" tabindex="0"'));
  });
  if (!rows.length) return "";
  return `<section class="card mer"><div class="rowh"><b>Mer just nu</b></div>${rows.join("")}</section>`;
}
function premiumCard() {
  const strip = premiumStripHtml(PL && PL.planner_cloud, true,
    !!(PL && premiumTopReminderHtml(PL.planner_cloud)));
  return strip ? `<section class="card premcard">${strip}</section>` : "";
}
function priceLine() {
  const g = EN && EN.grid; if (!g) return "";
  const perKwh = value => value == null ? f1(value) : `${f1(value, 2)} ${moneyUnit()}/kWh`;
  return `<span class="gl gprice"><span><strong>Spotpris</strong> ${perKwh(g.spot_price)}</span>
    <span><strong>Totalt pris</strong> ${perKwh(g.total_purchase_price)}</span></span>`;
}
const CL = () => LS.get("ew_style", "new") === "classic";   // Inställningar → Appen → Stil: Mjuk (standard), Platt eller Klassisk (före unslop)
const STRAM = () => LS.get("ew_style", "new") === "stram" && typeof window !== "undefined" && !!window.EWStram;   // ny kantig stil (stram.js/stram.css), ritar egna skärmar
const FLAT = () => LS.get("ew_style", "new") === "flat";     // Platt = Nordisk blå utan mjuka skuggor (standard 2026-11-13 till 2026-12-28)
// Godkänn/spara (Emil 2026-12-24 punkt 6): samma godkänn-kort som
// Översikt, direkt i appen. Visas när ingen utrustning är sparad —
// auto-skanning (bara Home Assistant, läsande) om ingen sökning
// körts, ett tryck sparar allt och startar aktiv styrning som
// standard (skuggläge synligt val bredvid), ångra finns.
// Ingen återvändsgränd: osäkra enheter pekar till webdashboarden där
// varje enhet har en Spara ändå i skuggläge-knapp.
let APPR = null, APPRDone = false, APPRSaved = null;
const APPR_KIND = { heat_pump: "värmepump", solar: "solceller",
  battery: "husbatteri", meter: "elmätare", charger: "laddbox",
  car: "elbil", spa: "spabad", radiator: "element/luft-luft",
  device: "enhet" };
function approveCard() {
  if (page !== "hem" || ER() !== "owner") return "";
  if (APPRSaved) {
    const act = APPRSaved.activation || {};
    const head = act.state === "probing" ? "Sparat — provskrivning pågår"
      : (act.state === "sharp" || act.state === "already_sharp" || APPRSaved.shadow === false)
        ? "Sparat — aktiv styrning på" : "Sparat i skuggläge";
    const missingAct = [...(act.blocked || []), ...(act.attention || [])];
    return `<div class="card" id="approve-card" style="margin:12px"><b>✓ <span>${esc(head)}</span></b>
      <div class="note" style="margin-top:4px"><span>${esc(APPRSaved.why || "")}</span></div>
      ${missingAct.length ? `<div class="note" style="margin-top:4px">⚠️ <span>Det här saknas innan aktiv styrning kan starta:</span> ${missingAct.map((t) => esc(t)).join(", ")}</div>` : ""}
      ${act.error ? `<div class="note" style="margin-top:4px">⚠️ ${esc(act.error)}</div>` : ""}
      ${(APPRSaved.not_saved || []).map((n) => `<div class="note" style="margin-top:4px">⚠️ <b>${esc(n.name)}</b>: ${esc(n.why)}</div>`).join("")}
      ${(() => { const titles = { utrustning: "Utrustning att styra saknas", pumpadress: "Värmepumpen saknar adress", pumpborvarde: "Värmepumpen saknar börvärde", batteridrivrutin: "Batteriet har fel drivrutin", lastmatare: "Elmätare saknas", sakring: "Huvudsäkringen är inte vald", prisavtal: "Obekräftade pristillägg", innetemp: "Innetemperaturgivare saknas" };
        const left = (APPRSaved.onboarding_missing || []).filter((m) => titles[m.id]);
        return left.length ? `<div class="note" style="margin-top:8px"><b><span>Installationen är inte klar än</span></b></div>`
          + left.map((m) => `<div class="note" style="margin-top:4px">⚠️ <span>${esc(titles[m.id])}</span></div>`).join("") : ""; })()}
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
        <button class="mini" id="approveundo">Ångra</button></div>
      <div class="note" id="approvestatus"></div></div>`
      // Delvis sparat: osparat hittat visas direkt under, med knapp.
      + (() => { const plan = (APPR && APPR.approval) || {};
        const rec = (plan.recommended || []).filter((r) => !r.already_saved);
        const unc = (plan.uncertain || []).filter((r) => !r.already_saved);
        if (!rec.length && !unc.length) return "";
        return `<div class="card" style="margin:12px"><b>🏠 <span>Vi hittade: ${esc([...new Set([...rec, ...unc].map((r) => APPR_KIND[r.kind] || "enhet"))].join(", "))}</span></b>`
          + rec.map((r) => `<div class="note" style="margin-top:4px">✓ <b>${esc(r.name)}</b></div>`).join("")
          + (rec.length ? `<div style="margin-top:10px;display:flex;gap:10px;flex-wrap:wrap"><button class="mini" id="approveall">Ett tryck sparar allt och startar aktiv styrning</button><button class="mini" id="approveshadow">Spara och starta i skuggläge i stället</button></div>` : "")
          + unc.map((r) => `<div class="note" style="margin-top:8px">⚠️ <b>${esc(r.name)}</b>
              <button class="mini approve-save-anyway" data-id="${esc(r.id)}" style="margin-top:6px">Spara ändå i skuggläge</button></div>`).join("")
          + `</div>`; })();
  }
  if (!APPR) return "";
  const plan = APPR.approval || { recommended: [], uncertain: [] };
  // Redan sparat erbjuds aldrig igen (mätare-enda-huset loopade).
  const rec = (plan.recommended || []).filter((r) => !r.already_saved);
  const unc = (plan.uncertain || []).filter((r) => !r.already_saved);
  if (!rec.length && !unc.length) {
    // Tom skanning (Österåker 2026-12-28): tystnad här lämnade huset
    // utan nästa steg i appen. Samma kort som webdashboarden: ärlig
    // titel + förklaring + sök-knapp. Alla texter finns redan
    // översatta i smartbox/i18n (samma nycklar som webdashboarden).
    const already = (plan.already_saved || []).length;
    return `<div class="card" id="approve-card" style="margin:12px"><b>🏠 <span>${already ? "Det vi hittade är redan sparat" : "Vi hittade ingen utrustning än"}</span></b>
      <div class="note" style="margin-top:4px"><span>${already
        ? "Det vi hittade är redan sparat. Ingen utrustning att styra hittades än — sök i hela hemmet eller välj själv i guiden, så sparar ett tryck det som finns och startar aktiv styrning."
        : "Det betyder inte att den saknas. Sök i hela hemmet eller välj själv i guiden — samma sparflöde, ett tryck sparar och startar aktiv styrning."}</span></div>
      ${already ? "" : `<div class="note" style="margin-top:4px"><span>Ingen styrbar utrustning är godkänd ännu, så EnergyWizard kan inte styra något. Öppna webdashboarden, sök i ditt hem och godkänn det som hittas.</span></div>`}
      ${(() => { const u = UPD && UPD.status; return u && u.outdated && u.latest && u.banner_due !== false
        ? `<div class="note" style="margin-top:8px">⬆️ <span>Uppdatera först — en fix kan redan finnas. Du kör en äldre version, och sökningen kan hitta mer efter uppdateringen. Du kan fortsätta här ändå.</span></div>` : ""; })()}
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
        <button class="mini" id="approverescan">Sök i mitt hem</button></div>
      <div class="note" id="approvestatus"></div></div>`;
  }
  const kinds = [...new Set((rec.length ? rec : unc).map((r) => APPR_KIND[r.kind] || "enhet"))].join(", ");
  return `<div class="card" id="approve-card" style="margin:12px"><b>🏠 <span>Vi hittade: ${esc(kinds)}</span></b>
    <div class="note" style="margin-top:4px"><span>${esc(rec.length
      ? "Aktiv styrning är standard: ett tryck sparar allt, provar styrningen och slår på skarp styrning automatiskt när provet är grönt. Vill du hellre bara se vad EnergyWizard hade gjort väljer du skuggläge — det kan slås på och av när som helst, och lås, larm och garage rörs aldrig."
      : "Enheterna är osäkra, så vi rekommenderar dem inte utan dina ögon. Tryck Spara ändå i skuggläge på den enhet som är din — den sparas då i skuggläge, annars styrs den inte alls.")}</span></div>
    ${rec.map((r) => `<div class="note" style="margin-top:4px">✓ <b>${esc(r.name)}</b>${r.live_value != null ? ` · ${esc(r.live_value)} ${esc(r.unit || "")}` : ""}</div>`).join("")}
    ${rec.length && unc.length ? `<div class="note" style="margin-top:6px"><span>${esc("# osäkra enheter sparas inte automatiskt. Tryck Spara ändå i skuggläge på varje enhet som är din.".replace("#", unc.length))}</span></div>` : ""}
    ${unc.map((r) => `<div class="note" style="margin-top:8px">⚠️ <b>${esc(r.name)}</b>${r.live_value != null ? ` · ${esc(r.live_value)} ${esc(r.unit || "")}` : ""}
      ${(r.reasons || []).map((x) => `<div class="note"><span>${esc(x)}</span></div>`).join("")}
      <button class="mini approve-save-anyway" data-id="${esc(r.id)}" style="margin-top:6px">Spara ändå i skuggläge</button></div>`).join("")}
    ${rec.length ? `<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
      <button class="mini" id="approveall">Ett tryck sparar allt och startar aktiv styrning</button>
      <button class="mini" id="approveshadow">Spara och starta i skuggläge i stället</button></div>` : ""}
    <div class="note" id="approvestatus"></div></div>`;
}
function wireApprove() {
  (document.querySelectorAll ? document.querySelectorAll(".approve-save-anyway") : []).forEach((b) => {
    b.onclick = async () => {
      b.disabled = true;
      try {
        APPRSaved = await api("approve-owner", { device_id: b.dataset.id });
        try { APPR = await api("approve-card"); } catch (e) { APPR = null; }
        toast("Sparat i skuggläge");
        render();
      } catch (e) {
        b.disabled = false;
        const st = $("#approvestatus");
        if (st) st.textContent = e.message;
      }
    };
  });
  const approveWithMode = async (mode, btn) => {
    btn.disabled = true;
    try {
      APPRSaved = await api("approve-all", { mode });
      try { APPR = await api("approve-card"); } catch (e) { APPR = null; }
      const act = (APPRSaved && APPRSaved.activation) || {};
      toast(act.state === "probing" ? "Sparat — provskrivning pågår"
        : (act.state === "sharp" || act.state === "already_sharp" || (APPRSaved && APPRSaved.shadow === false))
          ? "Sparat — aktiv styrning på" : "Sparat i skuggläge");
      render();
    } catch (e) {
      btn.disabled = false;
      const st = $("#approvestatus");
      if (st) st.textContent = e.message;
    }
  };
  const rescan = $("#approverescan");
  if (rescan) rescan.onclick = async () => {
    rescan.disabled = true;
    const st = $("#approvestatus");
    if (st) st.textContent = window.I18N ? I18N.tr("Söker efter din utrustning i Home Assistant...") : "Söker efter din utrustning i Home Assistant...";
    try {
      const card = await api("approve-scan", {});
      if (card && card.ok) APPR = card;
      render();
    } catch (e) {
      rescan.disabled = false;
      if (st) st.textContent = e.message;
    }
  };
  const btn = $("#approveall");
  if (btn) btn.onclick = () => approveWithMode("active", btn);
  const shadowBtn = $("#approveshadow");
  if (shadowBtn) shadowBtn.onclick = () => approveWithMode("shadow", shadowBtn);
  const undo = $("#approveundo");
  if (undo) undo.onclick = async () => {
    try {
      await api("approve-undo", {});
      APPRSaved = null; APPRDone = false;
      render();
    } catch (e) {
      const st = $("#approvestatus");
      if (st) st.textContent = e.message;
    }
  };
  if (!APPRDone && ER() === "owner" && page === "hem") {
    APPRDone = true;
    (async () => {
      try {
        const st = await api("onboarding-reminder");
        // Även delvis sparat (bara elmätaren återstår) får kortet
        // igen ur senaste sökningen, utan omskanning.
        const miss = (st && st.missing) || [];
        if (!miss.includes("utrustning") && !miss.includes("lastmatare")) return;
        let card = await api("approve-card");
        if ((!card || !card.ok) && miss.includes("utrustning")) card = await api("approve-scan", {});
        if (card && card.ok) { APPR = card; render(); }
      } catch (e) {}
    })();
  }
}
let REM = null, REMDone = false;
function reminderCard() {
  if (!REM || !REM.due || page !== "hem" || ER() !== "owner") return "";
  const why = REM.reason === "utrustning"
    ? "Ingen utrustning är sparad än, så det finns ingenting att styra. Godkänn-kortet ovan sparar det vi hittat med ett tryck, i skuggläge."
    : REM.reason === "skugglage"
    ? "Allt är sparat men styrningen kör fortfarande i skuggläge. Slå på skarp styrning överst när du litar på planen."
    : "Några delar saknas innan EnergyWizard kan styra skarpt. Kortet ovan visar exakt vad och nästa tryck.";
  return `<div class="card" style="margin:12px"><b>🧭 <span>Installationen har inte kommit i mål än</span></b>
    <div class="note" style="margin-top:4px"><span>${esc(why)}</span></div>
    <div class="note" style="margin-top:8px"><span>Fastnat? Skriv vad du har för utrustning — värmepump, batteri, laddbox — så hjälper vi dig vidare.</span></div>
    <textarea id="remreply" rows="3" style="width:100%;margin-top:8px" placeholder="Min utrustning är..."></textarea>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
      <button class="mini" id="remsend">Skicka svaret</button>
      <button class="mini" id="remdismiss">Jag avstår, påminn mig inte igen</button>
    </div><div class="note" id="remstatus"></div></div>`;
}
function wireReminder() {
  const send = $("#remsend"), dis = $("#remdismiss");
  if (send) send.onclick = async () => {
    const message = $("#remreply").value.trim();
    if (!message) { $("#remstatus").textContent = "Skriv något först."; return; }
    try { const r = await api("onboarding-reminder/reply", { message });
      REM = null; toast("Tack! Svaret är skickat" + (r.ref ? " (" + r.ref + ")" : "")); render();
    } catch (e) { $("#remstatus").textContent = e.message; }
  };
  if (dis) dis.onclick = async () => {
    try { await api("onboarding-reminder/dismiss", {}); } catch (e) {}
    REM = null; render();
  };
}
function render() {
  if (_cardDragging) return;
  const stram = STRAM();
  if (!stram && page === "bil" && !primary() && S && S.cars.length) return chooseCar();
  const warn = S && S.health && S.health.length;
  if (!TABS[ER()].includes(page) && !(page === "historik" && mrMonth)) page = "bil";
  const body = { hem: pageHem, bil: pageBil, hus: pageHus, plan: pagePlan, historik: pageHistorik, nyheter: pageNyheter, ...(stram ? EWStram.pages : {}) }[page]();
  const ok = S ? S.ok : true;
  const tabs = TABS[ER()].map((k) => [k, TABNAME[k]]);
  // Scrollar sidan (stor text, tscroll) ska omritningen var 5:e sekund inte kasta en tillbaka till toppen
  const _oldPg = document.querySelector(".page"), _keepScroll = _oldPg && _oldPg.dataset.p === page ? _oldPg.scrollTop : 0;
  const _oldDay = document.querySelector(".dayscroll"), _keepDay = _oldDay ? _oldDay.scrollLeft : null;
  const topSeg = page === "bil" && !CL() ? carSegHtml() : "";
  const pageSub = { bil: topSeg ? "" : "Laddning styrs efter pris och avresa", hus: EN && EN.grid ? `Huset ${effekt((FL && FL.nodes && FL.nodes.find((n) => n.key === "hus") || {}).w)} · Spotpris ${f1(EN.grid.spot_price, 2)} ${moneyUnit()}/kWh` : "", plan: "Pris per timme och vad huset gör", historik: "Vad styrningen och solen har gett", nyheter: "" }[page] || "";
  const topLeft = CL() || page === "hem"
    ? `<b><span class="dot ${ok ? "" : "off"}"></span>${greetHtml()}</b>${aktivPill()}${CL() ? priceLine() : ""}${CL() ? (GR ? `<span class="gl">${esc([GR.weather, GR.line].filter(Boolean).join(" · "))}</span>` : "") : `${GR && GR.line ? `<span class="gl">${esc(GR.line)}</span>` : ""}`}${verBadge()}`
    : `<b class="pagetitle">${TABNAME[page] || ""}</b>${pageSub ? `<span class="gl">${pageSub}</span>` : ""}${verBadge()}`;
  app.innerHTML = `${stram ? EWStram.top() : `<div class="top"><div class="greet" role="button" tabindex="0" data-a="greet">${topLeft}</div>${topSeg}<div class="tools"><button class="icobtn" data-a="theme" aria-label="Byt tema">${themeIcon()}</button>${warn ? `<button class="icobtn warn" data-a="health">⚠ ${S.health.length}</button>` : ""}${isNativeApp() ? "" : `<button class="icobtn" data-a="settings" aria-label="Inställningar">${ICON.gear}</button>`}</div></div>`}${ROLE === "owner" && VIEWAS ? `<button class="vastrip" data-a="viewas" data-v="">Visar som ${VIEWAS === "family" ? "familj" : "gäst"} · tryck för att avsluta</button>` : ER() === "guest" ? `<div class="vastrip">Gästläge · bara titta</div>` : ""}${needInstall() && page === "bil" ? `<button class="installbar" data-a="installapp"><b>Installera som app</b><span>${installEvt ? "Ett tryck" : "Så gör du"}</span></button>` : ""}${OFFLINE || CACHED ? `<div class="offlinebar" role="alert"><span><b>${OFFLINE ? "Ingen kontakt med servern" : "Laddar…"}</b> – visar senast kända data.${lastOkAt ? ` Senast uppdaterad ${new Date(lastOkAt).toTimeString().slice(0, 5)}.` : ""} Data kan vara gammal.</span>${OFFLINE ? `<button class="mini" id="offretry" type="button">Försök igen</button>` : ""}</div>` : ""}${appUpdateBar()}${approveCard()}${reminderCard()}${body}`;
  const _off = $("#offretry"); if (_off) _off.onclick = () => load();
  wireApprove();
  wireReminder();
  wireNextStep();
  wireCardEdit();
  if (!REMDone && ER() === "owner") { REMDone = true;
    api("onboarding-reminder").then((d) => { if (d && d.due) { REM = d; render(); } }).catch(() => {}); }
  applyEwOdo();
  if (nativeNav()) {
    const tb = $("#tabs"); if (tb) tb.remove();   // native NavigationBar äger navigeringen (batch 3)
  } else {
    let tb = $("#tabs"); if (!tb) { tb = document.createElement("nav"); tb.id = "tabs"; tb.className = "tabs"; document.body.insertBefore(tb, $("#toast")); }
    tb.style.setProperty("--ntabs", stram ? tabs.filter(([k]) => k !== "nyheter").length : tabs.length);
    tb.innerHTML = stram ? EWStram.tabs() : tabs.map(([k, l]) => `<button class="tab ${page === k ? "on" : ""}" data-a="tab" data-v="${k}">${ICON[k]}<span>${l}</span></button>`).join("");
  }
  reportNativeTab();
  const pcs = $("#pcslot");
  if (pcs && PC && window.EWPlanView) {
    if (!PCEL) PCEL = document.createElement("div");
    if (PCNEW && (!PCH || PCH.index === 0)) { PCH = EWPlanView.mount(PCEL, PC, { lang: I18N.lang, unit: moneyUnit() }); PCNEW = false; }
    pcs.replaceWith(PCEL);
  }
  const _pg = document.querySelector(".page");
  if (_pg) _pg.dataset.p = page;
  fit();
  if (_pg && _keepScroll) _pg.scrollTop = _keepScroll;
  const _day = document.querySelector(".dayscroll");
  if (_day) _day.scrollLeft = _keepDay == null ? Math.max(0, (+_day.dataset.nowx || 0) - 28) : _keepDay;
}
function overflows(pg) {
  const r = pg.getBoundingClientRect(); if (pg.scrollHeight > pg.clientHeight + 1) return true;
  return [...pg.children].some((k) => k.getBoundingClientRect().bottom > r.bottom + 1 || k.scrollHeight > k.clientHeight + 1) || [...pg.querySelectorAll(".card")].some((k) => k.scrollHeight > k.clientHeight + 1);
}
function fit() {                                           // krymper innehållet steg för steg tills inget sticker ut eller överlappar (stora typsnitt, små skärmar)
  const pg = document.querySelector(".page"); if (!pg) return;
  if (STRAM()) return;                                     // stram stil scrollar, krymper aldrig
  const st = pg.scrollTop;                                 // omräkningen får inte nollställa scrollen
  pg.classList.remove("t1", "t2", "t3", "t4", "t5", "tscroll");   // t5 också: annars satt den kvar och dolde "Just nu"-raderna
  if (!CL() || page === "hem" || page === "bil" || page === "hus" || page === "plan") {
    // Hem, Bil, Hus och Plan scrollar hellre än att krympa (#774). På Bil försvann Resplan, Auto
    // och Lås, och priskortet, när t1–t5 tog bort rader eller hero klipptes. På Hus försvann
    // tillsatsvarningen och lägesknapparna. Kontroller stannar; sidan scrollar.
    pg.classList.add("tscroll");   // alltid: krympta kort klipptes utan att overflows() såg det (video 2026-12-29)
  } else {
    for (let l = 1; l <= 5 && overflows(pg); l++) pg.classList.add("t" + l);
    if (overflows(pg)) pg.classList.add("tscroll");        // sista utvägen: scrolla hellre än att kort överlappar eller göms
  }
  if (st) pg.scrollTop = st;
}
window.addEventListener("resize", () => fit());
// Körande kodens version = ?v= på app.js (index sätter den till serverns
// innehållshash). Tidigare jämfördes serverns version bara med förra
// serverversionen: startade telefonen med gammal cachad kod sattes
// baslinjen till nya versionen och ingen omladdning skedde -- gamla
// Plan-knappar (Laddschema längst ner) levde vidare fast fixen var
// deployad (Emils video 2026-12-29 18:08). Nu jämförs servern mot den
// kod som faktiskt körs, så gammal kod laddas om direkt vid start.
function ewRunningVersion() {
  try {
    const el = document.querySelector('script[src*="app.js?v="]');
    const m = el && /[?&]v=([0-9a-f]+)/.exec(el.getAttribute("src") || "");
    return m ? m[1] : null;
  } catch { return null; }
}
let APPV = ewRunningVersion();
let _verReloadFor = null;
async function checkVersion() {                           // ny version på servern -> ladda om sidan automatiskt (sparar användaren från att hänga kvar på gammal kod)
  try {
    const r = await fetch("api/version", { cache: "no-store" }); if (!r.ok) return;
    const v = (await r.json()).v;
    if (v && APPV && v !== APPV && _verReloadFor !== v) {
      _verReloadFor = v;
      try { if (sessionStorage.getItem("ew_reload_for") === v) return; sessionStorage.setItem("ew_reload_for", v); } catch {}
      toast("Ny version – laddar om…"); setTimeout(() => hardReload(v), 900);
    } else if (v && !APPV) APPV = v;
  } catch {}
}
async function hardReload(v) {
  try { if ("serviceWorker" in navigator) { (await navigator.serviceWorker.getRegistrations()).forEach((r) => r.unregister()); } if (window.caches) { (await caches.keys()).forEach((k) => caches.delete(k)); } } catch {}
  try { const u = new URL(location.href); u.searchParams.set("ewfresh", v || String(Date.now())); location.replace(u.toString()); }
  catch { location.reload(); }
}
let doneShortcut = false, grAt = 0, greetingPending = false;
// #394: "Ladda nu" frågar efter mål - laddningen avslutas av sig själv vid målet, urdragen kabel eller efter 24 h
// #396: husbatteriet - "Toppa nu till X %" när EnergyWizard styr batteriet
// "Så räknar planen": planens antaganden med källa per värde (battery_plan_view.py),
// samma rad som webben. Standardvärden märks - de är inte husets egna.
function batteryPlanHtml(p) {
  if (!p || !p.has_battery) return "";
  const tr = (s) => (window.I18N ? I18N.tr(s) : s);
  const src = (s) => s === "standard" ? ` (${tr("standard")})` : s === "learned" ? ` (${tr("inlärt")})` : s === "measured" ? ` (${tr("uppmätt")})` : "";
  const parts = [];
  if (p.energy_kwh != null) parts.push(`${tr("energi i batteriet")} ${f1(p.energy_kwh)} kWh`);
  if (p.capacity_kwh != null) parts.push(`${tr("kapacitet")} ${f1(p.capacity_kwh)} kWh${src(p.capacity_source)}`);
  else parts.push(tr("kapaciteten är okänd, så energin i kWh kan inte räknas och planen kan inte styra batteriet"));
  if (p.efficiency != null) parts.push(`${tr("verkningsgrad")} ${f1(p.efficiency * 100, 0)} %${src(p.efficiency_source)}`);
  if (p.charge_kw != null) parts.push(`${tr("max laddning")} ${f1(p.charge_kw)} kW${src(p.charge_source)}${p.charge_plan_kw != null && p.charge_plan_kw < p.charge_kw ? ` (${tr("planen schemalägger laddning med")} ${f1(p.charge_plan_kw)} kW)` : ""}`);
  if (p.discharge_kw != null) parts.push(`${tr("max urladdning")} ${f1(p.discharge_kw)} kW${src(p.discharge_source)}`);
  if (p.reserve_soc != null) parts.push(`${tr("reserv")} ${f1(p.reserve_soc, 0)} %${src(p.reserve_source)}${p.discharge_floor_soc != null && p.discharge_floor_soc > p.reserve_soc ? ` (${tr("urladdning stoppar vid")} ${f1(p.discharge_floor_soc, 0)} %)` : ""}`);
  if (p.ceiling_soc != null) parts.push(`${tr("laddtak")} ${f1(p.ceiling_soc, 0)} %${src(p.ceiling_source)}`);
  return `<div class="note" style="margin-top:6px" data-noi18n><b>${esc(tr("Så räknar planen"))}:</b> ${esc(parts.join(" · "))}</div>`;
}
function batterySheet() {
  const bt = (EN && EN.battery) || {}, soc = bt.soc, styr = bt.control === "styr" && can("battery");
  const tg = [60, 80, 100].filter((t) => soc == null || t > soc);
  const now = soc == null ? "Laddnivån är okänd just nu." : `Batteriet har ${soc} %${bt.w != null && Math.abs(bt.w) > 30 ? (bt.w > 0 ? `, laddar ${f1(bt.w / 1000)} kW` : `, laddar ur ${f1(-bt.w / 1000)} kW`) : ""}.`;
  const fc = bt.full_charge || {};
  const tr = (t) => (window.I18N ? I18N.tr(t) : t);
  const fmtDate = (ts) => ts ? new Date(ts * 1000).toLocaleDateString(((window.I18N && window.I18N.locale) || "sv-SE")) : null;
  const fullParts = [];
  if (fc.text) fullParts.push(tr(fc.text));
  fullParts.push(fc.last_full_at ? `${tr("Senaste fulla laddning")}: ${fmtDate(fc.last_full_at)}` : tr("Ingen full laddning registrerad än"));
  if (fc.interval_days && fc.next_due_at) fullParts.push(`${tr("Nästa fulla laddning")}: ${fmtDate(fc.next_due_at)}`);
  const fullHtml = ER() === "owner" ? `<div style="margin-top:12px"><label class="note"><span>Full laddning minst var</span>
    <select id="batfullcharge">
      <option value="0"${!fc.interval_days ? " selected" : ""}>Av</option>
      <option value="14"${fc.interval_days === 14 ? " selected" : ""}>Var 14:e dag</option>
      <option value="30"${fc.interval_days === 30 ? " selected" : ""}>Var 30:e dag</option>
      <option value="90"${fc.interval_days === 90 ? " selected" : ""}>Var 90:e dag</option>
    </select></label>
    <div class="note">Batteriet laddas till målnivån och hålls där i två timmar under de billigaste timmarna. En naturlig full laddning nollställer intervallet.</div>
    <div class="note">${esc(fullParts.join(" · "))}</div></div>` : "";
  sheet(`<h3>Husbatteriet</h3><div class="note">${now}</div>${batteryPlanHtml(bt.plan)}${fullHtml}
    ${bt.topup_target ? `<div class="note" style="margin-top:6px">Toppar till ${bt.topup_target} %. Sedan tar planen över.</div><button class="mini" data-x="cancel" style="width:100%;margin-top:10px">Avbryt toppning</button>`
      : styr && soc != null && tg.length ? `<div class="note" style="margin-top:6px">Toppa nu: laddar direkt, inom säkringen, tills målet. Bra före ett oväder eller en dyr kväll.</div><div class="cn-tg">${tg.map((t) => `<button class="mini" data-x="${t}">Toppa till ${t} %</button>`).join("")}</div>`
      : styr ? "" : `<div class="note" style="margin-top:6px">EnergyWizard läser batteriet men styr det inte. Det ändras under batteriet i installationen.</div>`}
    <button class="mini" data-x="no" style="width:100%;margin-top:8px">Stäng</button>`);
  const fullSel = $("#batfullcharge");
  if (fullSel) fullSel.onchange = async () => {
    buzz(); try { const r = await api("battery/full-charge", { interval_days: Number(fullSel.value) }); toast(r.msg); EN = await api("energy"); }
    catch (er) { toast(er.message); fullSel.value = String(fc.interval_days || 0); }
  };
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } closeSheet(); if (b.dataset.x === "no") return;
    buzz(); try { const r = await api("battery/topup", { target: b.dataset.x === "cancel" ? 0 : +b.dataset.x }); toast(r.msg); EN = await api("energy"); render(); } catch (er) { toast(er.message); } };
}
// #397: varmvatten "Till" med tid - går tillbaka till Auto av sig själv
function hwLeft(until) { const m = Math.max(0, Math.round((until * 1000 - Date.now()) / 60000)); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`; }
function hotwaterSheet() {
  const opts = [[30, "30 min"], [60, "1 h"], [120, "2 h"], [240, "4 h"], [360, "6 h"]];
  sheet(`<h3>Varmvatten till</h3><div class="note">Hur länge? Sedan går varmvattnet tillbaka till Auto.</div>
    <div class="cn-tg">${opts.map(([m, l]) => `<button class="mini" data-x="${m}">${l}</button>`).join("")}</div>
    <button class="mini" data-x="no" style="width:100%;margin-top:8px">Avbryt</button>`);   // #877: ingen överstyrning utan tidsgräns
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } closeSheet(); if (b.dataset.x === "no") return;
    buzz(); try { const r = await api("home/hotwater", { value: "on", minutes: +b.dataset.x || null }); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); } };
}
function awaySheet() {
  sheet(`<h3>Sätt huset i Borta-läge?</h3><div class="note">Borta frostskyddar huset till ${(H && H.away_target) ?? 15} °C, låter varmvattnet vila (spärras i pumpen där det stöds)${H && H.has_spa === false ? "" : " och låter spabadet svalna"}. Du kan alltid byta tillbaka till Hemma.</div>
    <label class="note" style="display:block;margin-top:8px"><span>Hemkomst (valfritt)</span> <input type="datetime-local" id="away-return-sheet" value="${esc(awayFuture(H && H.away_return))}" min="${nowLocalMin()}" style="max-width:100%"></label>
    <div class="note">Huset värms upp i tid före hemkomsten.</div>
    <button class="mini" data-x="yes" style="width:100%;margin-top:10px">Sätt i Borta-läge</button>
    <button class="mini" data-x="no" style="width:100%;margin-top:8px">Avbryt</button>`);
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } if (b.dataset.x === "no") return closeSheet();
    const ret = ($("#away-return-sheet") || {}).value || null;
    buzz(); try { const r = await api("home/away", { value: "away", return_at: ret }); closeSheet(); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); } };
}
function supportRuleText() {
  const r = SV && SV.electricity_support_rule; if (!r) return "";
  const err = SV.electricity_support_rule_error;
  return `<div class="note" style="margin-top:6px"><span>Aktiv elstödsregel</span>: <span data-noi18n>${esc(r.threshold_kr)} kr/kWh · ${esc(r.cap_kwh)} kWh · ${esc((r.months || []).join(", "))}</span>${err ? ` <span data-noi18n>${esc(err)}</span>` : ""}</div>
    <div class="note">Elstöd är uppskattat stöd och betalas ut separat.</div>
    <button class="mini" data-a="supportrule" style="margin-top:8px">Ändra elstödsregeln</button>`;
}
function supportRuleSheet() {
  const r = (SV && SV.electricity_support_rule) || { threshold_kr: 1.5, cap_kwh: 5000, months: ["2026-10", "2026-11", "2026-12"], se4_only_months: ["2026-10"] };
  sheet(`<h3>Ändra elstödsregeln</h3>
    <label class="note" style="display:block;margin-top:8px"><span>Tröskel (kr/kWh)</span> <input type="number" id="sr-threshold" step="0.01" min="0" max="10" value="${esc(r.threshold_kr)}" style="max-width:100%"></label>
    <label class="note" style="display:block;margin-top:8px"><span>Tak för köpt el (kWh)</span> <input type="number" id="sr-cap" step="1" min="1" max="100000" value="${esc(r.cap_kwh)}" style="max-width:100%"></label>
    <label class="note" style="display:block;margin-top:8px"><span>Månader (ÅÅÅÅ-MM, kommaseparerade)</span> <input type="text" id="sr-months" value="${esc((r.months || []).join(", "))}" style="width:100%;box-sizing:border-box"></label>
    <div class="note">Elstöd är uppskattat stöd och betalas ut separat.</div>
    <button class="mini" data-x="save" style="width:100%;margin-top:10px">Spara</button>
    <button class="mini" data-x="no" style="width:100%;margin-top:8px">Avbryt</button>`);
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } if (b.dataset.x === "no") return closeSheet();
    const months = ($("#sr-months").value || "").split(",").map((x) => x.trim()).filter(Boolean);
    const body = { threshold_kr: parseFloat($("#sr-threshold").value), cap_kwh: parseFloat($("#sr-cap").value), months,
      se4_only_months: (r.se4_only_months || []).filter((m) => months.includes(m)) };
    buzz(); try { const res = await api("electricity-support-rule", body); closeSheet(); toast(res.msg); SV = await api("savings"); render(); } catch (er) { toast(er.message); } };
}
function tripSheet(key) {                              // Resplan: engångsmål idag/imorgon (trip_plan.py)
  const c = S.cars.find((x) => x.key === key); if (!c) return;
  const t = c.trip, at = t ? new Date(t.at) : null;
  const cur = at ? `<div class="note">Nu: klar ${at.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { weekday: "short", hour: "2-digit", minute: "2-digit" })} med ${t.soc} %.</div>` : "";
  sheet(`<h3>Resplan för ${esc(c.name)}</h3><div class="note">Ett engångsmål: bilen laddas på de billigaste timmarna så att den är klar i tid. Veckoschemat ändras inte.</div>${cur}
    <div class="seg" id="tp-day" style="margin-top:8px"><button data-d="0">Idag</button><button data-d="1" class="on">Imorgon</button></div>
    <div class="numfield" style="margin-top:8px;display:flex;flex-wrap:wrap;gap:8px;align-items:center"><span>Klar</span> <input class="hhmm" type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" id="tp-t" value="07:00">
      <input type="number" id="tp-s" min="20" max="100" step="5" value="${esc(t ? t.soc : 80)}" style="width:70px"> %</div>
    <button class="big" data-x="ok" style="width:100%;margin-top:10px">Spara resplanen</button>
    ${t ? `<button class="mini" data-x="clear" style="width:100%;margin-top:8px">Ta bort resplanen</button>` : ""}<button class="mini" data-x="no" style="width:100%;margin-top:8px">Avbryt</button>`);
  $("#sheet").onclick = async (e) => {
    const d = e.target.closest("[data-d]"); if (d) { document.querySelectorAll("#tp-day button").forEach((x) => x.classList.toggle("on", x === d)); return; }
    const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; }
    if (b.dataset.x === "no") return closeSheet();
    const body = b.dataset.x === "clear" ? { clear: true } : { day: +(document.querySelector("#tp-day button.on") || {}).dataset.d || 0, time: $("#tp-t").value, soc: +$("#tp-s").value };
    try { const r = await api(`car/${key}/trip`, body); closeSheet(); toast(r.msg); S = await api("state"); render(); } catch (er) { toast(er.message); }
  };
}

function chargeNowSheet(key) {
  const c = S.cars.find((x) => x.key === key); if (!c) return;
  const soc = c.soc, tg = [40, 60, 80, 100].filter((t) => soc == null || t > soc);
  sheet(`<h3>Ladda ${esc(c.name)} nu?</h3><div class="note">${soc == null ? "Laddnivån är okänd just nu." : `Bilen har ${soc} %.`} Laddar direkt, oavsett schema. Med ett mål slutar laddningen av sig själv och planen tar över.</div>
    ${soc == null ? "" : `<div class="cn-tg">${tg.map((t) => `<button class="mini" data-x="t${t}">Till ${t} %</button>`).join("")}</div>`}
    <button class="${soc == null ? "big" : "mini"}" data-x="ok" style="width:100%;margin-top:8px">Tills jag stoppar</button><button class="mini" data-x="no" style="width:100%;margin-top:8px">Avbryt</button>`);
  $("#sheet").onclick = (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } closeSheet();
    if (b.dataset.x === "ok") act(key, "start"); else if (b.dataset.x[0] === "t") act(key, "start", { target_soc: +b.dataset.x.slice(1) }); };
}

function runShortcut() {                              // genvägar från ikonens långtryck: ./?do=goodnight, windows_on, windows_off, <bil>_start
  const q = new URLSearchParams(location.search).get("do"); if (!q) return; history.replaceState(null, "", location.pathname);
  if (["windows_on", "windows_off", "goodnight"].includes(q) && can("lights")) { api("lights", { action: q }).then((r) => toast(r.msg)).catch((e) => toast(e.message)); return; }
  const m = /^(.+)_start$/.exec(q); if (m && S && S.cars.some((c) => c.key === m[1]) && can("start")) chargeNowSheet(m[1]);
}
async function loadGreeting() {
  if (greetingPending || Date.now() - grAt < 120000) return;
  greetingPending = true;
  try {
    const greeting = await api("greeting?lang=" + I18N.lang + (ROLE === "owner" && VIEWAS ? "&as=" + VIEWAS : ""));
    grAt = greeting.weather ? Date.now() : 0;
    GR = {...greeting, weather: greeting.weather || GR?.weather || ""};
    if (S && !OFFLINE) cacheState();   // hälsningen med i offline-cachen
    if (!sheetOpen()) render();
  } catch {} finally {
    greetingPending = false;
  }
}
let pcPending = false, svPending = false, svAt = 0, ljPending = false;
async function loadClock() {           // planklockan på Hem och Plan - högst en gång i minuten, fyller sitt kort efteråt
  if (pcPending || Date.now() - PCAt < 60000) return;
  pcPending = true;
  try {
    const pc = await api("planclock").catch(() => null);
    if (pc) { PC = pc; PCAt = Date.now(); PCNEW = true; if ((page === "hem" || page === "plan") && !sheetOpen()) render(); }
  } finally { pcPending = false; }
}
function loadSavings() {               // besparingen fyller sitt kort efteråt; Hem väntar aldrig på den (2,3-2,8 s ocachat, laddtid 2026-12-22)
  if (ER() !== "owner") { SV = null; return; }   // kronor bara för ägaren, även vid förhandsvisning som familj/gäst
  if (svPending || Date.now() - svAt < 60000) return;
  svPending = true;
  api("savings").then((d) => { SV = d; svAt = Date.now(); if ((page === "hem" || page === "plan") && !sheetOpen()) render(); })
    .catch(() => { svAt = Date.now(); })         // fel: gamla kortet står kvar, inget påhittat värde
    .finally(() => { svPending = false; });
}
function loadLights() {                // lampknapparna fyller sin rad efteråt
  if (LJ || ljPending || !can("lights")) return;
  ljPending = true;
  api("lights").then((d) => { LJ = d; if (page === "hem" && !sheetOpen()) render(); })
    .catch(() => {})
    .finally(() => { ljPending = false; });
}
async function load() {
  try {
    // State hämtas EN gång per laddning (kallstarten hämtade den dubbelt förut:
    // först här, sedan igen i Hem-grenen eftersom _t saknades). Cachad data
    // (CACHED) ersätts alltid av färsk state, oavsett cachens ålder.
    let freshState = false;
    if (page === "bil" || !S || CACHED) { S = await api("state"); S._t = Date.now(); freshState = true; }
    ROLE = (S && S.role) || ROLE; ME = (S && S.user) || ME; document.body.classList.toggle("guest", ROLE === "guest");
    loadGreeting();
    if (page === "hus") H = await api("home");
    if (page === "hem") {
      if (!freshState && Date.now() - (S._t || 0) > 30000) {
        const st = await api("state").catch(() => null);
        if (st) { S = st; S._t = Date.now(); freshState = true; ROLE = S.role || ROLE; ME = S.user || ME; }
      }
      // Hem visas direkt efter state+energy+plan+flow. Savings, lampor och
      // planklockan fyller sina kort efteråt och blockerar aldrig renderingen.
      [EN, PL, FL] = await Promise.all([api("energy"), api("plan").catch(() => PL), api("flow").catch(() => FL)]);
      loadSavings(); loadLights(); loadClock();
    }
    if (ER() === "owner" && Date.now() - newsAt > 600000) { newsAt = Date.now(); api("news").then((d) => { const ch = !NEWS || NEWS.status !== d.status || NEWS.dismissed !== d.dismissed; NEWS = d; if (ch) render(); }).catch(() => {}); }
    if (Date.now() - updAt > 3600000) { updAt = Date.now(); api("update-status").then((d) => { UPD = d; render(); }).catch(() => {}); }
    if (page === "bil" && Date.now() - ecAt > 300000) { ecAt = Date.now(); api("ev-cost").then((d) => { EC = d; if (page === "bil") render(); }).catch(() => {}); }
    if (page === "plan") {
      if (planView === "plan" || STRAM()) {
        [PL, EN] = await Promise.all([api("plan").catch(() => PL), api("energy").catch(() => EN)]);
        loadSavings();
      } else {
        PL = await api("plan").catch(() => PL);
      }
      if (!SCH) SCH = await api("schedule");
      if (!CLIM) CLIM = await api("schedule/climate").catch(() => CLIM);
      loadClock();
    }
    if (page === "nyheter") { api("news/issues?lang=" + I18N.lang).then((d) => { const ch = !NF || JSON.stringify(NF) !== JSON.stringify(d.issues); NF = d.issues; if (ch && page === "nyheter") render(); }).catch(() => { if (!NF) { NF = []; if (page === "nyheter") render(); } }); }
    if (page === "nyheter" && ER() === "owner") { api("news").then((d) => { const ch = !NEWS || NEWS.status !== d.status; NEWS = d; if (ch && page === "nyheter") render(); }).catch(() => {}); }
    if (page === "historik") {
      if (mrMonth && !MR) { try { const d = await api("monthly-reports/" + mrMonth); MR = d.report || { error: "Rapporten saknas" }; } catch (e) { MR = { error: e.message || "Rapporten saknas", month: mrMonth }; } }
      if (histView === "energi") { HX = await api("energyhistory?range=" + hxRange); JR = await api("control-journal?back=" + jBack).catch(() => JR); }
      else if (histView === "pris") { if (!TL || Date.now() - TLAt > 60000) { TL = await api("timeline").catch(() => TL); if (TL) TLAt = Date.now(); } }
      else if (!HIST) HIST = await api("history?hours=24");
      if (!EN) EN = await api("energy").catch(() => null);
      HL = await api("hidden-loads").catch(() => ({ state: "unavailable", coverage: {}, step: null, always_on: null }));
    }
    if (STRAM()) await EWStram.load(page);
    await loadMovedCards();
    OFFLINE = false;
    if (freshState) CACHED = false;   // cachad vy ersatt av färsk data först när state faktiskt svarat
    cacheState();
    if (!(sheetOpen())) render();
    checkVersion(); openStream();
    if (!doneShortcut) { doneShortcut = true; runShortcut(); }
  } catch (e) {
    if (e && e.auth) return;                                   // 401: api() har redan visat login
    if (isOfflineErr(e)) {
      OFFLINE = true; CACHED = false;                          // nu är det ärligt offline, inte längre "laddar"
      if (S || restoreCachedState()) { if (!sheetOpen()) render(); }
      else showOffline();
      return;
    }
    if ((e && e.status === 403) && !S && !H) { showLogin(); return; }   // 403 vid första hämtningen = inte inloggad/behörig; 403 på en åtgärd (gäst/ägare/secure) hanteras av anroparen som förut
    if (!S && !H) showLogin();
  }
}
const sheetOpen = () => !$("#sheet").hidden;
function sheet(html) { const _t = $("#toast"); if (_t) _t.classList.remove("show"); const s = $("#sheet"); const wasOpen = !s.hidden; if (STRAM()) EWStram.onSheet(s, wasOpen); s.innerHTML = `<div class="panel">${html}</div>`; s.hidden = false; if (wasOpen) return; try { history.pushState({ s: 1, page }, ""); } catch (e) {} /* omritning av ett öppet blad behåller dess klickhanterare (annars dör knapparna efter första trycket) */ s.onclick = (e) => { if (e.target === s) closeSheet(); }; }
function hideSheet() { $("#sheet").hidden = true; if (STRAM()) EWStram.closed(); render(); }
function closeSheet() { if (history.state && history.state.s) history.back(); else hideSheet(); }           // bakåtknappen stänger bladet; stängknappen gör samma sak (ingen kvarglömd historikpost)
window.addEventListener("popstate", (e) => {                                                                // bakåt på telefonen: stäng blad eller gå till förra fliken, lämna inte appen
  if (!$("#sheet").hidden) { if (STRAM() && EWStram.onBack()) return; hideSheet(); return; }
  const st = e.state; if (st && st.page && st.page !== page && !st.s) { page = st.page; LS.set("ew_page", page); render(); load(); }
});
function powerSheet(key) {
  const c = S.cars.find((x) => x.key === key); let amps = c.amps || 16, ph = c.phases || c.default_phases;
  const draw = () => sheet(`<h3>Välj laddeffekt – ${esc(c.name)}</h3><div class="seg">${[6, 10, 16].map((a) => `<button data-v="a${a}" class="${amps === a ? "on" : ""}">${a} A</button>`).join("")}</div>${c.default_phases === 3 ? `<div class="seg">${[1, 3].map((f) => `<button data-v="p${f}" class="${ph === f ? "on" : ""}">${f}-fas</button>`).join("")}</div>` : `<div class="note">${esc(c.name)} laddar på 1-fas.</div>`}<div class="note">≈ ${f1((amps * 230 * (c.default_phases === 3 ? ph : 1)) / 1000)} kW</div><button class="big" data-v="go">Starta laddning</button>`);
  draw();
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-v]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } const v = b.dataset.v; if (v[0] === "a") { amps = +v.slice(1); draw(); } else if (v[0] === "p") { ph = +v.slice(1); draw(); } else if (v === "go") { closeSheet(); await act(key, "set", { amps, phases: c.default_phases === 3 ? ph : 1 }); } };
}
async function act(car, kind, extra) {
  if (busy) { toast("Vänta, förra kommandot skickas…"); return; } busy = true; buzz();
  const clim = kind === "heat_on" || kind === "heat_off";
  if (clim) { CLIM_WAIT[car] = kind; render(); setTimeout(() => { if (CLIM_WAIT[car] === kind) { delete CLIM_WAIT[car]; render(); } }, 90000); }
  toast("Skickar…", 8000);
  try { const r = await api(`car/${car}/action`, { kind, ...(extra || {}) }); toast((r.ok === false ? "⚠ " : "✓ ") + (r.msg || "Klart"), 5000); S = await api("state"); render(); if (["set", "start", "max", "auto", "stop"].includes(kind)) [6000, 16000].forEach((ms) => setTimeout(async () => { try { S = await api("state"); render(); } catch {} }, ms)); if (clim) [6000, 16000, 45000].forEach((ms) => setTimeout(async () => { try { S = await api("state"); render(); } catch {} }, ms)); } catch (e) { toast("⚠ " + e.message, 5000); } finally { busy = false; if (clim) { delete CLIM_WAIT[car]; render(); } }
}
let cdGroup = "", cdPage = 0;
async function carDataSheet(key, first = true) {
  if (first) { cdGroup = ""; cdPage = 0; }
  let d; try { d = await api(`car/${key}/entities`); } catch (e) { return toast(e.message); }
  const car = S.cars.find((x) => x.key === key), grp = {}; d.rows.forEach((r) => (grp[r.group] = grp[r.group] || []).push(r));
  const names = Object.keys(grp); if (!grp[cdGroup]) cdGroup = names[0];
  const BTN = { flash: "Blinka", horn: "Tuta", wake: "Väck bilen", refresh: "Uppdatera data", start_charge: "Starta laddning (bilen)" };
  const rowsAll = grp[cdGroup] || [];
  const draw = (per) => {
    const pages = Math.max(1, Math.ceil(rowsAll.length / per)); cdPage = Math.min(cdPage, pages - 1);
    const rows = rowsAll.slice(cdPage * per, cdPage * per + per);
    sheet(`<h3>${esc(car.name)} – all data</h3><div class="note">${d.valid} av ${d.total} entiteter har giltigt värde. ✓ = validerad, ⚠ = otillgänglig eller gammal.</div>
  <div class="seg" style="grid-auto-flow:row;grid-template-columns:1fr 1fr">${d.buttons.map((b) => `<button data-p="${b}">${BTN[b] || b}</button>`).join("")}</div>
  <div class="chips">${names.map((g) => `<button class="chip ${g === cdGroup ? "on" : ""}" data-g="${esc(g)}" style="padding:4px 10px;font-size:.78rem">${esc(g)}</button>`).join("")}</div>
  ${rows.map((r) => `<div class="setrow"><span>${r.valid ? "✓" : "⚠"} ${esc(r.name.replace(new RegExp("^(" + car.name.split(" ").map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")( |$)+", "i"), ""))}</span><span class="note" style="text-align:right;${r.valid ? "" : "color:var(--warn)"}">${esc(r.state)} ${esc(r.unit)}${r.why ? ` · ${esc(r.why)}` : ""}</span></div>`).join("")}
  ${pages > 1 ? `<div class="seg"><button data-pg="-1" ${cdPage === 0 ? "disabled" : ""}>‹</button><button disabled>${cdPage + 1} / ${pages}</button><button data-pg="1" ${cdPage >= pages - 1 ? "disabled" : ""}>›</button></div>` : ""}`);
  };
  fitSheet(draw, sheetRows(360, 52));
  $("#sheet").onclick = async (e) => { if (e.target.id === "sheet") return closeSheet();
    const g = e.target.closest("[data-g]"); if (g) { cdGroup = g.dataset.g; cdPage = 0; carDataSheet(key, false); return; }
    const pg = e.target.closest("[data-pg]"); if (pg) { cdPage += +pg.dataset.pg; carDataSheet(key, false); return; }
    const b = e.target.closest("[data-p]"); if (!b) return; if (ROLE === "guest") return toast("Gästläge – du kan bara titta"); buzz(); try { const r = await api(`car/${key}/press`, { button: b.dataset.p }); toast(r.msg); } catch (er) { toast(er.message); } };
}
let logPage = 0;
function fitSheet(draw, per0) {                         // ritar om med färre rader tills rutan får plats utan scroll
  let per = per0;
  for (let i = 0; i < 10; i++) { draw(per); const p = document.querySelector("#sheet .panel"); if (!p || p.scrollHeight <= p.clientHeight + 1 || per <= 1) break; per--; }
}
const sheetRows = (reserve, rowH) => Math.max(3, Math.floor((innerHeight * 0.94 - reserve) / rowH));          // hur många rader som får plats utan scroll
async function logSheet(first = true) {
  if (first) logPage = 0;
  let d; try { d = await api("log"); } catch (e) { return toast(e.message); }
  const draw = (per) => {
    const pages = Math.max(1, Math.ceil(d.rows.length / per)); logPage = Math.min(logPage, pages - 1);
    const rows = d.rows.slice(logPage * per, logPage * per + per);
    sheet(`<h3>Familjelogg</h3>${rows.map((r) => `<div class="setrow"><span><b>${esc(r.who)}</b> <span>${esc(r.txt)}</span></span><span class="note">${esc(r.t)}</span></div>`).join("") || '<div class="note">Inget loggat än.</div>'}${pages > 1 ? `<div class="seg"><button data-pg="-1" ${logPage === 0 ? "disabled" : ""}>‹</button><button disabled>${logPage + 1} / ${pages}</button><button data-pg="1" ${logPage >= pages - 1 ? "disabled" : ""}>›</button></div>` : ""}`);
  };
  fitSheet(draw, sheetRows(190, 78));
  $("#sheet").onclick = (e) => { if (e.target.id === "sheet") return closeSheet(); const b = e.target.closest("[data-pg]"); if (b) { logPage += +b.dataset.pg; logSheet(false); } };
}
async function reportSheet() {
  let d; try { d = await api("report"); } catch (e) { return toast(e.message); } const t = d.total;
  sheet(`<h3>Veckorapport (7 dygn)</h3><div class="note">Förbrukning ${f1(t.use, 0)} kWh · sol ${f1(t.sun, 0)} kWh · elbil ${f1(t.ev, 0)} kWh · spotkostnad ca ${f1(t.cost, 0)} ${moneyUnit()} · snittpris ${f1(t.price, 2)} ${moneyUnit()}/kWh</div>
  <div class="setrow note"><b style="flex:1">Dag</b><b style="width:56px;text-align:right">Förbr.</b><b style="width:48px;text-align:right">Sol</b><b style="width:48px;text-align:right">Bil</b><b style="width:48px;text-align:right">${esc(moneyUnit())}</b></div>
  ${d.days.map((x) => `<div class="setrow"><span style="flex:1">${esc(x.d)}</span><span style="width:56px;text-align:right">${f1(x.use, 0)}</span><span style="width:48px;text-align:right">${f1(x.sun, 0)}</span><span style="width:48px;text-align:right">${f1(x.ev, 0)}</span><span style="width:48px;text-align:right">${f1(x.cost, 0)}</span></div>`).join("")}<div class="note">kWh per dygn. Kostnaden är spotpris utan nätavgifter.</div>`);
}
function spaForceSheet() {
  const sp = H && H.spa || {}; let temp = sp.force_temp || sp.target || 38;
  const cap = Math.min(40, sp.max_temp || 40); temp = Math.min(cap, Math.max(20, temp));
  const dflt = new Date(Date.now() + 2 * 3600000);
  let when = new Date(dflt.getTime() - dflt.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  const draw = () => sheet(`<h3>Tvångsvärme</h3><div class="note">Värm badet nu, oavsett pris. Välj tillfällig temperatur och när tvångsvärmen ska sluta – sedan följer badet sitt schema igen.</div>
  <div class="setrow"><span>Tillfällig temperatur</span><div class="step"><button data-v="t-">−</button><span>${f1(temp)}°</span><button data-v="t+">+</button></div></div>
  <div class="note">Högst ${f1(cap)}° – badets max.</div>
  <div class="setrow"><span>Slutar</span><input id="sfw" type="datetime-local" value="${esc(when)}" style="font-size:16px;padding:6px 8px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);max-width:100%"></div>
  <div class="seg"><button data-v="go">Slå på tvångsvärme</button><button data-v="no">Avbryt</button></div>`);
  draw();
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-v]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; }
    const w = $("#sfw"); if (w && w.value) when = w.value;
    if (b.dataset.v === "t+") { temp = Math.min(cap, temp + 0.5); draw(); }
    else if (b.dataset.v === "t-") { temp = Math.max(20, temp - 0.5); draw(); }
    else if (b.dataset.v === "no") closeSheet();
    else if (b.dataset.v === "go") { const until = Math.floor(new Date(when).getTime() / 1000);
      try { const r = await api("home/spa_heat", { value: true, temp, until }); closeSheet(); toast(r.msg); H = await api("home"); render(); }
      catch (er) { toast(er.message); } } };
}
function spaReadySheet() {
  const sp = H && H.spa || {}; let temp = sp.ready_temp || 38; const dflt = new Date(Date.now() + 86400000); dflt.setHours(18, 0, 0, 0); let when = new Date(dflt.getTime() - dflt.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  const draw = () => sheet(`<h3>Spabadet klart till…</h3><div class="note">${sp.ready_at ? `Nu satt: ${esc(sp.ready_at)} – ${f1(sp.ready_temp)}°` : "Ingen tid satt just nu."}</div><div class="setrow"><span>Klart</span><input id="swd" type="date" value="${esc(when.slice(0, 10))}" style="font-size:16px;padding:6px 8px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt)"> <input id="swt" class="hhmm" type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" value="${esc(when.slice(11, 16))}" style="font-size:16px;padding:6px 8px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);width:5.6em;text-align:center"></div>
  <div class="setrow"><span>Temperatur</span><div class="step"><button data-v="t-">−</button><span>${f1(temp)}°</span><button data-v="t+">+</button></div></div><div class="seg"><button data-v="go">Spara</button><button data-v="off">Stäng av tidsstyrning</button></div>`);
  draw();
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-v]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } const v = b.dataset.v; const wd = $("#swd"), wt = $("#swt"); if (wd && wt) { const tt = normTid(wt.value); when = wd.value && tt ? `${wd.value}T${tt}` : when; }
    if (v === "t+") { temp = Math.min(40, temp + 0.5); draw(); } else if (v === "t-") { temp = Math.max(20, temp - 0.5); draw(); }
    else if (v === "go" || v === "off") { try { const r = await api("home/spa_ready", v === "off" ? { off: true } : { when, temp }); closeSheet(); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); } } };
}
let ACCESS_CAR = null;
function accessSheet(key) {
  const c = S.cars.find((x) => x.key === key) || S.cars.find((x) => x.access); if (!c || !c.access) return; const a = c.access; ACCESS_CAR = c.key;
  sheet(`<h3>${esc(c.name)} – lås & luckor</h3><div class="note">Bilen är ${a.locked ? "<b>låst</b>" : "<b style='color:var(--warn)'>upplåst</b>"}. Upplåsning och luckor kräver lösenordet (gäller i 10 min).</div><div class="seg"><button data-x="${a.locked ? "unlock" : "lock"}">${a.locked ? "Lås upp" : "Lås"}</button></div>${a.has_trunk || a.has_frunk ? `<div class="seg">${a.has_trunk ? `<button data-x="trunk">${a.trunk ? "Stäng baklucka" : "Öppna baklucka"}</button>` : ""}${a.has_frunk ? `<button data-x="frunk">${a.frunk ? "Stäng framlucka" : "Öppna framlucka"}</button>` : ""}</div>` : ""}`);
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } closeSheet(); await access(b.dataset.x); };
}
async function access(what) {
  if (busy) return; busy = true; buzz(30);
  try { let r; try { r = await api(`car/${ACCESS_CAR}/access`, { what }); } catch (e) { if (e.message !== "secure") throw e; busy = false; return askPassword(what); } toast(r.msg); setTimeout(async () => { try { S = await api("state"); if (!sheetOpen()) render(); } catch {} }, 4000); }
  catch (e) { toast(e.message); } finally { busy = false; }
}
function askPassword(what) {
  sheet(`<h3>Bekräfta med lösenord</h3><div class="note">För din säkerhet krävs lösenordet för att låsa upp bilen eller öppna luckor.</div><input id="pw2" type="password" autocomplete="current-password" placeholder="Lösenord" style="font-size:16px;padding:15px;border-radius:16px;border:1px solid var(--line);background:var(--card);color:var(--txt);text-align:center"><button class="big" data-x="ok">Bekräfta</button>`);
  $("#sheet").onclick = async (e) => { const b = e.target.closest("[data-x]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } try { await api("secure", { password: $("#pw2").value }); closeSheet(); await access(what); } catch (er) { toast(er.message); } };
}
// Batch 2 (skalet blir Android): i Android-appen äger native temat
// (system/ljust/mörkt väljs där, se Appinställningar → Utseende). Native
// skickar det upplösta temat hit via ?ew_theme=light|dark i start-URL:en
// och live via window.__ewSetTheme(...) vid byte/systemändring, så native
// och ewapp aldrig visar olika teman. ewapps egen tema-knapp döljs i
// native-läge (style.css) och localStorage-temat ignoreras där; i
// webbläsare/PWA är allt oförändrat.
let nativeTheme = null;
function applyThemeAttr(n) {
  document.documentElement.setAttribute("data-theme", n);
  const tc = document.querySelector('meta[name="theme-color"]'); if (tc) tc.content = n === "dark" ? "#0F2233" : "#F4F7FA";
}
window.__ewSetTheme = (n) => {
  if (!isNativeApp() || (n !== "light" && n !== "dark") || n === nativeTheme) return;
  nativeTheme = n;
  applyThemeAttr(n);
  if (S) { try { render(); } catch {} }   // canvas-/ikonfärger följer med, CSS-variablerna räcker annars
};
if (isNativeApp()) {
  document.documentElement.dataset.native = "1";
  try {
    const q = new URLSearchParams(location.search).get("ew_theme");
    if (q === "light" || q === "dark") { nativeTheme = q; applyThemeAttr(q); }
  } catch {}
}
function themeMode() { if (nativeTheme) return nativeTheme; try { const t = localStorage.getItem("ew_theme") || localStorage.getItem("ew_wd2_theme"); return t === "light" || t === "dark" ? t : "auto"; } catch { return "auto"; } }
function themeIcon() {
  const m = themeMode(), S = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">';
  return m === "light" ? S + '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>'
    : m === "dark" ? S + '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>'
    : S + '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/></svg>';
}
function cycleTheme() {
  if (isNativeApp()) return;   // temat väljs native i Android-appen (knappen är dold där)
  const n = { auto: "light", light: "dark", dark: "auto" }[themeMode()];
  try {
    if (n === "auto") { localStorage.removeItem("ew_theme"); localStorage.removeItem("ew_wd2_theme"); }
    else { localStorage.setItem("ew_theme", n); localStorage.setItem("ew_wd2_theme", n); }
  } catch {}
  if (n === "auto") document.documentElement.removeAttribute("data-theme"); else document.documentElement.setAttribute("data-theme", n);
  const dark = n === "dark" || (n === "auto" && !matchMedia("(prefers-color-scheme: light)").matches);
  const tc = document.querySelector('meta[name="theme-color"]'); if (tc) tc.content = dark ? "#0F2233" : "#F4F7FA";
  toast(n === "auto" ? "Tema: följer telefonen" : n === "light" ? "Tema: ljust" : "Tema: mörkt");
  render();
}
let setSec = "effekt";
let NP = null;                                 // notiskategorierna (smartbox/notify_prefs.py)
let NL = null;                                 // skickade aviseringar (smartbox/notify_log.py)
let LG = null, LGL = "";                        // loggen (smartbox/ew_journal.py)
let LOGREQ = null;                               // #559: väntande begäran om fullständig logg
// Native-menyns "Inställningar för huset" öppnar samma ark som kugghjulet gjorde i webbläsaren.
window.__ewOpenHouseSettings = () => { NL = null; return STRAM() ? EWStram.go("") : settingsSheet(); };
const settingsAgain = () => { if (!STRAM() || EWStram.isSettings()) settingsSheet(); };   // sena svar får inte rita över ett ark som öppnats ovanpå
async function settingsSheet() {
  if (!SET) { try { SET = await api("settings"); } catch (e) { return toast(e.message); } }
  if (!NP && ER() === "owner") { try { NP = (await api("notify-prefs")).categories; } catch (e) { NP = null; } }
  if (AUTOUPD === null && ER() === "owner") { try { AUTOUPD = await api("update-trial"); } catch (e) { AUTOUPD = {}; } }
  if (setSec === "notiser" && NL === null && ER() === "owner") { NL = undefined; api("notify-log?days=7").then((d) => { NL = d; settingsAgain(); }).catch(() => { NL = { rows: [] }; settingsAgain(); }); }
  if (setSec === "grid" && GRD === null && ER() === "owner") { GRD = undefined; Promise.all([api("grid-rewards"), api("shadow")]).then(([g, sh]) => { GRD = g; SHD = sh; settingsAgain(); }).catch((e) => { GRD = { devices: [], error: e.message }; settingsAgain(); }); }
  if (setSec === "logg" && LG === null && ER() === "owner") { LG = undefined; api("journal?hours=6&lvl=" + LGL).then((d) => { LG = d.rows || []; settingsAgain(); }).catch(() => { LG = []; settingsAgain(); }); }
  if (setSec === "logg" && LOGREQ === null && ER() === "owner") { LOGREQ = undefined; api("support-approval").then((d) => { LOGREQ = d; settingsAgain(); }).catch(() => { LOGREQ = { approval_required: false, pending: null }; settingsAgain(); }); }
  const v = SET.values, R = SET.rules, off = (k) => k === "power_limit_kw" && !v.peak_shaving_enabled, row = (k, label, unit) => { const r = R[k]; return `<div class="setrow${off(k) ? " dim" : ""}"${off(k) ? ' title="Gäller bara när effektvakten är på"' : ""}><span>${label}${off(k) ? ' <span class="note">(effektvakt av)</span>' : ""}</span>${r[0] === "bool" ? `<button class="sw ${v[k] ? "on" : ""}" data-set="${k}" data-bool="1" aria-label="${esc(label)}"></button>` : `<div class="step"><button data-set="${k}" data-d="-${r[3]}" ${off(k) ? "disabled" : ""}>−</button><span>${f1(v[k], r[3] < 1 ? 1 : 0)}${unit}</span><button data-set="${k}" data-d="${r[3]}" ${off(k) ? "disabled" : ""}>+</button></div>`}</div>`; };
  const standalone = isStandalone();
  const owner = ER() === "owner", secs = [...(owner ? [["effekt", "Effekt"], ...(SET.has_tibber ? [["grid", "Grid Rewards"]] : []), ["ai", "AI-assistent"], ["notiser", "Notiser"], ["logg", "Logg"]] : []), ["utrustning", "Utrustning"], ["appen", "Appen"], ["konto", "Konto"]];
  if (!STRAM() && !secs.some(([s]) => s === setSec)) setSec = secs[0][0];
  const tabs = `<div class="seg segtabs">${secs.map(([s, l]) => `<button data-s="sec:${s}" class="${setSec === s ? "on" : ""}">${l}</button>`).join("")}</div>`;
  const styr = () => `<div class="setrow" style="margin-top:10px"><span>Aktiv styrning<div class="note">På: huset styrs skarpt med molnplaneringen. Av: skuggläge — EnergyWizard räknar och visar men skickar ingenting till prylarna.</div><div class="note">${SHD && SHD.active ? (Array.isArray(SHD.scoped_controls) && SHD.scoped_controls.length ? `Övriga enheter planeras bara, men ${SHD.scoped_controls.map((s) => s === "battery" ? "batteriet (Ferroamp)" : s === "hot_water" ? "varmvattnet (Nibe)" : s).join(" och ")} styrs SKARPT även i skuggläge (separat intygat).` : "EnergyWizard planerar men skickar ingenting till prylarna. Skarp styrning startas efter verifieringen i webdashboarden.") : !(SHD && SHD.planner_cloud && SHD.planner_cloud.active) ? "Skuggläge gäller tills du slår på aktiv styrning." : (Array.isArray(SHD && SHD.shadowed_controls) && SHD.shadowed_controls.includes("heat_pump") ? "Skarp styrning är på, men värmepumpen väntar på bekräftelse i webdashboarden och styrs inte skarpt än." : "Skarp styrning är på.")}</div></span><button class="sw${SHD && !SHD.active && SHD.planner_cloud && SHD.planner_cloud.active ? " on" : ""}" data-s="gr:shadow" aria-label="Aktiv styrning"></button></div>`;
  const bodies = {
    effekt: () => `${row("peak_shaving_enabled", "Effektvakt (peak shaving)")}${row("power_limit_kw", "Effektgräns", " kW")}${row("fuse_size_a", "Huvudsäkring", " A")}${row("temp_cheap", "Värmare vid billig el", "°")}${row("temp_expensive", "Sänkt värme vid dyr el", "°")}${row("indoor_min", "Komfortband lägst", "°")}${row("indoor_max", "Komfortband högst", "°")}${H && H.has_spa === false ? "" : `${row("spa_normal_temp", "Spabad normal", "°")}${row("spa_low_temp", "Spabad eco-golv", "°")}`}` +
      (H && H.has_spa === false ? "" : `<div class="setrow"><span>Spabadets badtider<div class="note">När ni brukar bada - utanför dem får badet svalna till eco-golvet</div></span><button class="mini" data-a="spabath">Ställ in</button></div>`) +
      `<div class="setrow"><span>Elpriser inkl. moms${v.nordpool_vat_enabled == null ? ' <span class="note">(nuvarande läge okänt)</span>' : v.nordpool_vat_enabled ? ' <span class="note">(på)</span>' : ' <span class="note">(av)</span>'}</span><button class="sw${v.nordpool_vat_enabled ? " on" : ""}" data-set="nordpool_vat_enabled" data-bool="1">${v.nordpool_vat_enabled == null ? "?" : ""}</button></div>` +
      `<div class="note">Styr Home Assistants egen Nord Pool-integration direkt (radera+återskapa, ingen enkel "ändra ett fält"-knapp finns i HA) - priserna växlar om efter några sekunder. Läget ovan är det motorn räknar med (Nord Pool i HA har moms som standard).</div>`,
    grid: (bare) => {
      if (!GRD) return `<div class="note">Laddar…</div>`;
      if (GRD.error) return `<div class="note">${esc(GRD.error)}</div>`;
      const ownerName = { ew: "EnergyWizard styr", tibber: "Tibber styr (Grid Rewards)", manual: "Du har tagit tillbaka styrningen", none: "Ingen styr" };
      const dev = (d) => `<div class="setrow" style="display:block"><span><b>${esc(d.label)}</b><div class="note">${esc(ownerName[d.owner] || d.owner)}${d.handover_cap_a != null ? ` · säkringstak ${d.handover_cap_a} A satt vid överlämningen` : ""}${d.detection && d.detection.active ? " · sannolikt extern styrning" : ""}${d.ha && d.ha.active ? " · Grid Rewards aktiv (bekräftat via Home Assistant)" : ""}</div>${d.warning ? `<div class="note">${esc(d.warning)}</div>` : ""}</span>
        <div class="seg">${[["ew", "EnergyWizard"], ["tibber", "Tibber"], ["none", "Ingen"]].map(([o, l]) => `<button data-s="gr:owner:${esc(d.id)}:${o}" class="${d.owner === o ? "on" : ""}">${l}</button>`).join("")}</div>
        ${d.owner === "tibber" ? `<div class="seg"><button data-s="gr:takeover:${esc(d.id)}">Ta tillbaka styrningen i 2 timmar</button></div>` : d.owner === "manual" ? `<div class="seg"><button data-s="gr:handback:${esc(d.id)}">Lämna tillbaka till Tibber</button></div>` : ""}</div>`;
      return `<div style="font-weight:700">🔌 Tibber Grid Rewards</div>
        <div class="note" style="margin:4px 0 8px">${esc(GRD.info.who)} ${esc(GRD.info.why)}</div>
        <div class="setrow"><span>Grid Rewards påslaget<div class="note">${esc(GRD.info.until)}</div></span><button class="sw${GRD.opt_in ? " on" : ""}" data-s="gr:optin" aria-label="Grid Rewards påslaget"></button></div>
        ${(GRD.devices || []).map(dev).join("") || `<div class="note">Ingen bil eller batteri registrerad.</div>`}
        ${GRD.shift && GRD.shift.active ? `<div class="note" style="margin-top:8px">${esc(GRD.shift.reason)} inom dina komfortgränser; Tibbers enhet rörs aldrig.</div>` : ""}
        <div class="note" style="margin-top:8px">${esc(GRD.info.premium)} ${esc(GRD.info.likely_label)} ${esc(GRD.info.no_password)}</div>
        ${bare ? "" : styr()}`;
    },
    ai: () => `<div id="aicard"></div><div id="aicard-gw" style="margin-top:18px"></div>`,
    utrustning: () => `<div id="catalogcard"></div>`,
    notiser: () => pushTestRow() + (NP ? NP.map((c) => `<div class="setrow"><span>${esc(c.label)}<div class="note">${esc(c.desc)}</div></span><button class="sw${c.on ? " on" : ""}" data-s="np:${esc(c.key)}" aria-label="${esc(c.label)}"></button></div>`).join("") : `<div class="note">Laddar…</div>`)
      + `<div class="note" style="margin-top:10px">Fler val inom kategorierna:</div>${H && H.has_spa === false ? "" : row("notify_spa_ready", "Avisera: spabadet klart")}${row("notify_ev_start", "Avisera: elbil startar")}${row("notify_washer_start", "Avisera: tvätt startar")}${H && H.has_spa === false ? "" : row("notify_spa_open", "Avisera: spalocket öppet")}`
      + (NL && window.EWJournal ? `<div style="margin-top:14px">${EWJournal.notifyHtml(NL, { compact: true })}</div>` : `<div class="note" style="margin-top:14px">Hämtar skickade aviseringar…</div>`),
    logg: () => `<div class="seg">${[["", "Allt"], ["fel", "Fel"], ["varning", "Varningar"], ["notis", "Notiser"]].map(([v, t]) => `<button data-s="lg:${v}" class="${LGL === v ? "on" : ""}">${t}</button>`).join("")}</div>
      <div class="note">Allt EnergyWizard läst in, bestämt, skickat och fått för fel de senaste 6 timmarna. <a href="api/journal/download?days=2">Ladda ner 2 dygn</a> (att bifoga i en issue).</div>
      <div class="setrow"><span>Skicka felrapport<div class="note">Frivilligt meddelande och kontakt, loggen (2 dygn, sanerad) bara om du kryssar i den. Du får en EW-kod som kvitto. Raderas efter 7 dagar.</div></span><button class="mini" data-a="sendlog">Skicka felrapport</button></div><div class="note" id="lgref"></div>
      ${LOGREQ ? `<div class="setrow"><span>Kräv mitt godkännande<div class="note">När en administratör ber om den fullständiga loggen (14 dygn, sanerad) skickas den direkt. Kryssa i om appen ska fråga dig först. Loggen raderas efter 7 dagar.</div></span><button class="sw${LOGREQ.approval_required ? " on" : ""}" data-a="logapproval" aria-label="Kräv mitt godkännande"></button></div>${LOGREQ.pending ? `<div class="note">En administratör har bett om den fullständiga loggen (14 dygn, sanerad). Den raderas efter 7 dagar.</div><div class="seg"><button class="mini" data-a="logsend">Skicka loggen</button><button class="mini" data-a="logdeny">Avvisa</button></div>` : ""}` : `<div class="note">Laddar…</div>`}
      ${LG ? (LG.length ? LG.map((r) => `<div class="plrow" style="display:block;font-size:.8rem"><span class="note">${esc(new Date(r.ts).toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE")))} · ${esc(r.lvl)} · ${esc(r.src)}</span><div style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(r.msg)}</div></div>`).join("") : `<div class="note">Inget i loggen.</div>`) : `<div class="note">Laddar…</div>`}`,
    appen: () => `${canCards() ? `<div class="setrow"><span>Ändra kort<div class="note">Vilka kort som visas, i vilken ordning och på vilken skärm</div></span><button class="mini" data-a="cards">Ändra kort</button></div>` : ""}<div class="note" style="margin-top:2px">Stil</div><div class="seg"><button data-s="style:new" class="${!CL() && !FLAT() ? "on" : ""}">Mjuk (standard)</button><button data-s="style:flat" class="${FLAT() ? "on" : ""}">Platt</button><button data-s="style:classic" class="${CL() ? "on" : ""}">Klassisk</button><button data-s="style:stram">Stram (ny)</button></div><div class="seg">${((S && S.cars) || []).map((c) => `<button data-s="car:${esc(c.key)}" class="${primary() === c.key ? "on" : ""}">Huvudbil: ${esc(c.name)}</button>`).join("")}</div><div class="seg"><button data-s="glass" class="${LS.get("ew_glass", CL() ? "1" : "0") === "1" ? "on" : ""}">Glasdesign</button><button data-s="ambient" class="${LS.get("ew_ambient", CL() ? "1" : "0") === "1" ? "on" : ""}">Dygnsfärger</button></div><div class="seg"><button data-s="simple" class="${LS.get("ew_simple", "") === "1" ? "on" : ""}">Enkel vy (bara huvudbilen)</button>${standalone ? "" : `<button data-s="install">${installEvt ? "Installera appen" : "Lägg till på hemskärmen"}</button>`}</div><div class="seg"><button data-s="reload">Ladda om appen</button></div>
      <div class="note" style="margin-top:6px">Språk / Language</div><div class="seg langseg" data-noi18n>${Object.entries(I18N.languages).map(([k, v]) => `<button data-s="lang:${k}" class="${I18N.lang === k ? "on" : ""}">${esc(v)}</button>`).join("")}</div>
      <div class="note" style="margin-top:6px">Fråga andra användare, få hjälp och följ utvecklingen i EnergyWizards Discord.</div><div class="seg"><a class="mini" href="${DISCORD_URL}" target="_blank" rel="noopener">💬 Gå med i Discord</a><a class="mini" href="${I18N.TRANSLATE_URL}" target="_blank" rel="noopener">Hjälp till att översätta</a><a class="mini" href="${SPONSOR_URL}" target="_blank" rel="noopener">❤️ Sponsra EnergyWizard</a></div>
      ${ER() === "owner" && AUTOUPD ? `<div class="setrow"><span>Autouppdatering<div class="note">${AUTOUPD.kind === "addon" ? "Nya versioner installeras automatiskt på natten via Home Assistant, med backup först. Går något fel återställer du backupen i Home Assistant. Stäng av här om du hellre uppdaterar själv." : "Nya versioner installeras automatiskt på natten och provas. Går något fel går installationen själv tillbaka till den gamla versionen. Stäng av här om du hellre uppdaterar själv."}${(AUTOUPD.auto_active || AUTOUPD.auto_update === false) ? "" : " Autouppdatering är avstängd i den här installationen."}</div></span><button class="sw${AUTOUPD.auto_update !== false ? " on" : ""}" data-s="autoupd" aria-label="Autouppdatering"></button></div>` : ""}
      ${ER() === "owner" ? `<div class="setrow"><span>Veckobrev med nyheter<div class="note">${NEWS && NEWS.status === "confirmed" ? "Du får det varje torsdag kl 11" : NEWS && NEWS.status === "pending" ? "Väntar på att du bekräftar via mejlet" : "Varje torsdag kl 11, via e-post"}</div></span><button class="mini" data-a="newsopen">${NEWS && NEWS.status !== "none" ? "Visa" : "Anmäl"}</button></div>` : ""}
      ${ER() === "owner" ? `<div class="seg"><button data-s="sponsornotice" class="${SPONSOR && SPONSOR.enabled ? "on" : ""}">Påminn mig en gång i månaden</button></div>` : ""}`,
    konto: () => `${ROLE === "owner" ? `<div class="seg"><button data-a="viewas" data-v="" class="${!VIEWAS ? "on" : ""}">Jag (admin)</button><button data-a="viewas" data-v="family" class="${VIEWAS === "family" ? "on" : ""}">Visa som familj</button><button data-a="viewas" data-v="guest" class="${VIEWAS === "guest" ? "on" : ""}">Visa som gäst</button></div>` : ""}${ER() !== "owner" ? `<div class="note">${ER() === "guest" ? "Gästläge: du kan titta på allt men inte ändra." : "Dina inställningar är bara bil, schema och ljus."}</div>` : ""}<button class="mini" data-a="log">Visa familjelogg</button><div class="note" style="text-align:center">Inloggad som ${esc(ME === "owner" ? "ägare" : ME)}</div><div class="seg"><button data-s="logout">Logga ut</button></div>`,
  };
  if (STRAM()) EWStram.settings({ ...bodies, styr });
  else {
    sheet(`<h3>Inställningar</h3>${tabs}${bodies[setSec]()}${versionFooter()}`);
  }
  if (setSec === "ai" && window.EWAiCard) EWAiCard.mount(document.getElementById("aicard"), (action, b) => api("ai" + (action ? "/" + action : ""), b), toast);
  if (setSec === "ai" && window.EWAiGatewayCard) EWAiGatewayCard.mount(document.getElementById("aicard-gw"), (action, b) => api("ai/gateway" + (action ? "/" + action : ""), b), toast);
  if (setSec === "utrustning" && window.EWDriverCatalog) EWDriverCatalog.mount(document.getElementById("catalogcard"), () => api("driver-catalog"));
  $("#sheet").onclick = async (e) => {
    if (e.target.id === "sheet") return closeSheet();
    const x = e.target.closest("[data-set]");
    if (x) { const k = x.dataset.set; let val; if (x.dataset.bool) val = !SET.values[k]; else { const r = SET.rules[k]; val = Math.round((SET.values[k] + parseFloat(x.dataset.d)) / r[3]) * r[3]; val = Math.max(r[1], Math.min(r[2], val)); } try { const r = await api("settings", { key: k, value: val }); SET.values[k] = r.value; if (r.values) Object.assign(SET.values, r.values); settingsSheet(); if (r.msg) toast(r.msg); } catch (er) { toast(er.message); } return; }
    const y = e.target.closest("[data-s]"); if (!y) return; const s = y.dataset.s;
    if (s.startsWith("gr:")) { const parts = s.split(":"); try {
        if (parts[1] === "optin") GRD = await api("grid-rewards", { action: "opt_in", opt_in: !(GRD && GRD.opt_in) });
        else if (parts[1] === "owner") GRD = await api("grid-rewards", { action: "owner", device: parts[2], owner: parts[3] });
        else if (parts[1] === "takeover") GRD = await api("grid-rewards", { action: "takeover", device: parts[2], minutes: 120 });
        else if (parts[1] === "handback") GRD = await api("grid-rewards", { action: "hand_back", device: parts[2] });
        else if (parts[1] === "shadow") {
          const aktivNu = SHD && !SHD.active && SHD.planner_cloud && SHD.planner_cloud.active;
          if (aktivNu && STRAM()) { EWStram.confirmOff(); return; }   // bekräftas innan styrningen stängs av
          if (aktivNu) {
            SHD = await api("shadow", { active: true, lang: I18N.lang });
            toast("Aktiv styrning är avstängd. Huset är i skuggläge och ingenting styrs.");
          } else {
            // På: molnet först — aldrig skarpt utan moln. Går molnet
            // inte att koppla (t.ex. pausad prenumeration) stannar
            // skuggläget på och det sägs rakt ut.
            if (!(SHD && SHD.planner_cloud && SHD.planner_cloud.active)) {
              const r = await api("planner/opt-in", {});
              if (!(r && r.planner_cloud && r.planner_cloud.active)) {
                toast("Skuggläge gäller tills du slår på aktiv styrning.", 5000);
                SHD = await api("shadow").catch(() => SHD);
                settingsSheet(); return;
              }
            }
            SHD = await api("shadow", { active: false, lang: I18N.lang });
          }
        }
      } catch (er) { toast(er.message, 5000); } settingsSheet(); return; }
    if (s.startsWith("sec:")) { setSec = s.slice(4); if (setSec === "grid") GRD = null; if (setSec === "notiser") NL = null; if (setSec === "logg") { LG = null; LOGREQ = null; } settingsSheet(); return; }
    if (s.startsWith("lg:")) { LGL = s.slice(3); LG = null; settingsSheet(); return; }
    if (s.startsWith("np:")) { const k = s.slice(3), c = (NP || []).find((x) => x.key === k); if (!c) return; try { NP = (await api("notify-prefs", { on: { [k]: !c.on } })).categories; } catch (er) { toast(er.message); } settingsSheet(); return; }
    if (s === "pushtest") {
      try {
        const r = await api("mobile/push/test", {});
        if (r.ok && r.sent > 0) { LS.set("ew_push_tested", "1"); toast("Testnotisen är skickad"); }
        else toast(r.subscriptions ? "Notisen kom inte fram" : "Ingen telefon är anmäld för notiser än");
      } catch (er) { toast(er.message); }
      settingsSheet(); return;
    }
    if (s.startsWith("lang:")) { const l = s.slice(5); if (ER() === "owner") { try { await api("setup/language", { language: l }); } catch {} } I18N.set(l); return; }
    if (s === "autoupd") { try { AUTOUPD = await api("update-trial-auto", { enabled: !(AUTOUPD && AUTOUPD.auto_update !== false) }); toast(AUTOUPD.auto_update ? "Autouppdatering på" : "Autouppdatering av"); } catch (er) { toast(er.message); } settingsSheet(); return; }
    if (s === "sponsornotice") { try { const r = await api("sponsor/notice", { enabled: !(SPONSOR && SPONSOR.enabled) }); SPONSOR = { ...(SPONSOR || {}), enabled: r.enabled }; } catch (er) { toast(er.message); } settingsSheet(); return; }
    if (s.startsWith("style:")) { LS.set("ew_style", s.slice(6)); applyLook(); render(); settingsSheet(); return; }
    if (s === "glass" || s === "ambient") { LS.set("ew_" + s, LS.get("ew_" + s, CL() ? "1" : "0") === "1" ? "0" : "1"); applyLook(); }
    if (s.startsWith("car:")) LS.set("ew_primary", s.slice(4)); if (s === "simple") LS.set("ew_simple", LS.get("ew_simple", "") === "1" ? "" : "1");
    if (s === "install") { installApp(); return; }
    if (s === "reload") { hardReload(); return; }
    if (s === "logout") { try { await api("logout", {}); } catch {} hardReload(); return; } closeSheet();
  };
}
function healthSheet() { sheet(`<h3>Varningar</h3>${S.health.map((h) => `<div class="setrow"><span>${esc(h)}</span></div>`).join("")}<button class="mini" data-a="sendlog" style="margin-top:8px">📨 Skicka felrapport</button><div class="note" id="lgref"></div>`); }
const pad2 = (n) => String(n).padStart(2, "0");
function clockHTML(h, m) { return `<div class="clock"><div class="cg"><button data-v="h+">+</button><b>${pad2(h)}</b><button data-v="h-">−</button></div><b class="cc">:</b><div class="cg"><button data-v="m+">+</button><b>${pad2(m)}</b><button data-v="m-">−</button></div></div>`; }
function clockStep(v, h, m) { if (v === "h+") h = (h + 1) % 24; else if (v === "h-") h = (h + 23) % 24; else if (v === "m+") m = (m + 15) % 60; else if (v === "m-") m = (m + 45) % 60; return [h, m]; }
function schClockSheet(d) {
  let [h, m] = SCH[schCar][d].time.split(":").map(Number);
  const draw = () => sheet(`<h3>${DAYS[d]} – klar kl</h3>${clockHTML(h, m)}<button class="big" data-v="ok">Klar</button>`);
  draw();
  $("#sheet").onclick = (e) => { const b = e.target.closest("[data-v]"); if (!b) { if (e.target.id === "sheet") closeSheet(); return; } const v = b.dataset.v;
    if (v === "ok") { SCH[schCar][d].time = `${pad2(h)}:${pad2(m)}`; closeSheet(); schedSave(schCar, d); } else { [h, m] = clockStep(v, h, m); draw(); } };
}
async function schedSave(car, day) { const x = SCH[car][day]; try { await api("schedule", { car, day, enabled: x.enabled, time: x.time, soc: x.soc }); toast("Sparat"); } catch (e) { toast(e.message); } }
function climClockSheet(d, k) {
  const x = CLIM && CLIM[schCar] && CLIM[schCar].week[d][k]; if (!x) return;
  let [h, m] = String(x.time).split(":").map(Number);
  const draw = () => sheet(`<h3>Kupévärme ${DAYS[d]} – varm kl</h3>${clockHTML(h, m)}<button class="big" data-v="ok">Klar</button>`);
  draw();
  $("#sheet").onclick = (e) => { const bt = e.target.closest("[data-v]"); if (!bt) { if (e.target.id === "sheet") closeSheet(); return; } const v = bt.dataset.v;
    if (v === "ok") { x.time = `${pad2(h)}:${pad2(m)}`; x.enabled = true; closeSheet(); render(); climSave(); } else { [h, m] = clockStep(v, h, m); draw(); } };
}
async function climSave() {
  const x = CLIM && CLIM[schCar]; if (!x) return;
  try { await api("schedule/climate", { car: schCar, week: x.week, temp: x.temp, hold_min: x.hold_min || 0 }); toast("Sparat"); }
  catch (e) { toast(e.message); }
}
document.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const el = e.target && e.target.closest ? e.target.closest('[role="button"][data-a]') : null;
  if (!el || el !== e.target || el.tagName === "BUTTON" || el.tagName === "A") return;
  e.preventDefault(); el.click();
});
document.addEventListener("click", async (e) => {
  const jb = e.target.closest("[data-jback]");             // Höll vi planen? Idag/Igår (journal.js) - bara att titta, alla roller
  if (jb) { jBack = +jb.dataset.jback; JR = await api("control-journal?back=" + jBack).catch(() => JR); return render(); }
  const b = e.target.closest("[data-a]"); if (!b || b.disabled) return;
  const a = b.dataset.a, c = b.dataset.c, v = b.dataset.v;
  if (STRAM() && EWStram.click(a, b, c, v)) return;
  if (!can(a)) { toast(ER() === "guest" ? "Gästläge – du kan bara titta" : "Det här kan bara administratören ändra"); return; }
  if (a === "tab") return switchTab(v);
  if (a === "planlist") return planSheet(c);
  if (a === "power") return powerSheet(c);
  if (a === "swap") { LS.set("ew_primary", c); return render(); }
  if (a === "update") return updateSheet();
  if (a === "appupddismiss") { const u = androidUpdate(); if (u) LS.set("ew_appupd_dismissed_" + u.latest, "1"); return render(); }
  if (a === "updatedismiss") { const u = (UPD && UPD.status) || {}; if (u.latest) LS.set("ew_update_dismissed_" + u.latest, "1"); closeSheet(); return render(); }
  if (a === "settings") { NL = null; return settingsSheet(); }
  if (a === "cardedit") { if (!canCards()) return; cardEditMode = !cardEditMode; buzz(14); return render(); }
  if (a === "cardmv") { if (!canCards()) return; return moveCardInline(c, Number(v) || 0); }
  if (a === "cardtg") { if (!canCards()) return; return toggleCardInline(c); }
  if (a === "cardreset") { if (!canCards()) return; saveCardPrefs({}); toast("Korten är återställda"); return render(); }
  if (a === "cards") return cardsSheet();
  if (a === "health") return healthSheet();
  if (a === "access") return accessSheet(c);
  if (a === "cardata") return carDataSheet(c);
  if (a === "battery") return batterySheet();
  if (a === "home" && b.dataset.k === "hotwater" && v === "on") return hotwaterSheet();     // #397: välj hur länge
  if (a === "home" && b.dataset.k === "away" && v === "away" && !(H && H.away)) return awaySheet();
  if (a === "home") { buzz(); try { const r = await api("home/" + b.dataset.k, { value: v }); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); } return; }
  if (a === "spabath") { spaBathSheet(); return; }
  if (a === "sendlog") {                    // Skicka felrapport (2026-12-21): samma flöde som WD/Homey
    const host = b.closest("section, .card, .panel, div");
    let context = host ? String(host.innerText || "") : "";
    context = context.replace(/📨 Skicka felrapport/g, "").replace(/Skicka felrapport/g, "").replace(/\s+/g, " ").trim().slice(0, 1000);
    sheet(`<h3>Skicka felrapport</h3>
      <label class="note">Vad hände? (frivilligt)<textarea id="frmessage" rows="3" maxlength="2000" style="width:100%;box-sizing:border-box;margin-top:4px"></textarea></label>
      <label class="note">Kontaktuppgift om du vill bli nådd (frivilligt)<input id="frcontact" type="text" maxlength="200" style="width:100%;box-sizing:border-box;margin-top:4px"></label>
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input id="frlog" type="checkbox" checked> Ta med loggen (2 dygn, sanerad)</label>
      ${context ? `<div class="note" style="margin-top:8px"><span>Fel som följer med automatiskt:</span> <span data-noi18n>${esc(context)}</span></div>` : ""}
      <div class="note" style="margin-top:8px;line-height:1.5">Det här skickas: meddelandet och kontaktuppgiften om du fyllt i dem, felet som visas här och loggen om du kryssat i den. Inga nycklar, lösenord eller personnummer följer med. Rapporten lagras i 7 dagar, kan bara läsas av utvecklarna och du får en EW-kod som kvitto.</div>
      <div class="seg" style="margin-top:10px"><button class="mini" id="frsend">Skicka</button><button class="mini" id="frcancel">Avbryt</button></div>
      <div class="note" id="frstatus" style="margin-top:8px"></div>`);
    document.getElementById("frcancel").onclick = () => closeSheet();
    document.getElementById("frsend").onclick = async (ev) => {
      const send = ev.target, status = document.getElementById("frstatus");
      send.disabled = true; status.textContent = window.I18N ? I18N.tr("Skickar…") : "Skickar…";
      const payload = { message: document.getElementById("frmessage").value,
        contact: document.getElementById("frcontact").value,
        include_log: document.getElementById("frlog").checked, context };
      try {
        const r = await api("support/send", payload);
        if (!r || !/^EW-[A-HJ-KM-NP-Z2-9]{5}$/.test(r.ref || "")) throw new Error("invalid");
        status.innerHTML = `<span>Felrapporten är skickad. Din EW-kod:</span> <b data-noi18n>${esc(r.ref)}</b> <span>(skriv den i ärendet).</span>`;
        toast("Skickat: " + r.ref);
      } catch (er) {
        send.disabled = false;
        status.innerHTML = `<span>Felrapporten kunde inte skickas. Ingenting har lagrats. Prova igen eller kopiera loggen och skicka den själv.</span> <button class="mini" id="frcopy">Kopiera logg</button>`;
        document.getElementById("frcopy").onclick = async () => {
          try {
            const d = await api("support/log-text");
            const head = [payload.context, payload.message].filter(Boolean).join("\n");
            await navigator.clipboard.writeText((head ? head + "\n\n" : "") + (d.text || ""));
            toast("Kopierat");
          } catch (_) { toast("Kunde inte kopiera loggen"); }
        };
      }
    };
    return;
  }
  if (a === "logapproval") {
    try { LOGREQ = await api("support-approval", { approval_required: !(LOGREQ && LOGREQ.approval_required) }); toast(LOGREQ.approval_required ? "Kräv mitt godkännande är på" : "Kräv mitt godkännande är av"); }
    catch (er) { toast(er.message); }
    settingsSheet(); return;
  }
  if (a === "logsend" || a === "logdeny") {
    if (a === "logsend" && !confirm(window.I18N ? I18N.tr("Skickar den fullständiga loggen (14 dygn, sanerad) till EnergyWizards utvecklare. Den raderas efter 7 dagar och kan bara läsas av dem. Fortsätta?") : "Skickar den fullständiga loggen (14 dygn, sanerad) till EnergyWizards utvecklare. Den raderas efter 7 dagar och kan bara läsas av dem. Fortsätta?")) return;
    try {
      const r = await api("support/request", { decision: a === "logsend" ? "send" : "deny" });
      LOGREQ = { ...(LOGREQ || {}), pending: null };
      toast(r.ref ? "Skickat: " + r.ref : "Begäran är avvisad");
    } catch (er) { toast(er.message); }
    settingsSheet(); return;
  }
  if (a === "spa" && b.dataset.k === "spa_heat" && v === "1") return spaForceSheet();
  if (a === "spa") { buzz(); try { const r = await api("home/" + b.dataset.k, { value: v === "1" }); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); } return; }
  if (a === "energy" && b.dataset.k === "limit" && +v < 100 && !b.dataset.ok) {      // 0–75 % stryper solelen: kräver bekräftelse så att det inte sker av misstag
    sheet(`<h3>Begränsa solelen till ${v} %?</h3><div class="note">Exporten och solproduktionen begränsas tills du väljer 100 % igen. AI:n släpper begränsningen själv bara vid minuspris.</div><button class="big stop" data-x="ok">Ja, begränsa till ${v} %</button><button class="mini" data-x="no">Avbryt</button>`);
    $("#sheet").onclick = (e) => { const x = e.target.closest("[data-x]"); if (e.target.id === "sheet" || (x && x.dataset.x === "no")) return closeSheet(); if (x) { closeSheet(); b.dataset.ok = "1"; b.click(); delete b.dataset.ok; } };
    return;
  }
  if (a === "energy") { buzz(); try { const r = await api("energy/" + b.dataset.k, { value: b.dataset.k === "floor" ? parseFloat(v) : (b.dataset.k === "notify" ? v === "1" : v) }); toast(r.msg); EN = await api("energy"); render(); } catch (er) { toast(er.message); } return; }
  if (a === "rooms") return roomsSheet();
  if (a === "guest") { const gc = ((S && S.cars) || []).find((x) => x.key === c); if (gc) guestSheet(gc); return; }
  if (a === "refreshsoc") { buzz(20); toast("Uppdaterar bilens data…", 6000); try { await api(`car/${c}/press`, { button: "refresh" }); } catch (er) { toast("⚠ " + er.message, 5000); return; } [3000, 8000, 20000].forEach((ms) => setTimeout(async () => { try { S = await api("state"); render(); if (ms === 8000) toast("Uppdaterat", 2000); } catch {} }, ms)); return; }
  if (a === "aidecisions") { sheet(`<h3>AI-beslut just nu</h3><div class="note" style="white-space:pre-wrap;max-height:60vh;overflow:auto">${esc(EN.log || EN.decision || "–")}</div>`); return; }
  if (a === "installapp") { installApp(); return; }
  if (a === "theme") { cycleTheme(); return; }
  if (a === "ser") { const [ck, ix] = v.split(":"); const h = hiddenSer(ck), n = +ix; LS.set("ew_hide_" + ck, (h.includes(n) ? h.filter((x) => x !== n) : [...h, n]).join(",")); render(); return; }
  if (a === "schclock") { schClockSheet(+b.dataset.d); return; }
  if (a === "climclock") { climClockSheet(+b.dataset.d, +b.dataset.k); return; }
  if (a === "climall") { const x = CLIM && CLIM[schCar]; if (!x) return;
    sheet(`<h3>Kopiera måndagens schema?</h3><div class="note">Måndagens värmetider kommer att skriva över alla dagar i veckan.</div>
      <button class="mini" data-x="yes" style="width:100%;margin-top:10px">Kopiera till alla dagar</button>
      <button class="mini" data-x="no" style="width:100%;margin-top:8px">Avbryt</button>`);
    $("#sheet").onclick = (e) => { const bt = e.target.closest("[data-x]"); if (!bt) { if (e.target.id === "sheet") closeSheet(); return; } closeSheet(); if (bt.dataset.x === "no") return;
      buzz(8); x.week = x.week.map(() => JSON.parse(JSON.stringify(x.week[0]))); render(); climSave(); };
    return; }
  if (a === "clim") { const x = CLIM && CLIM[schCar]; if (!x) return; const f = b.dataset.f; buzz(8); if (f === "en") { const sl = x.week[+b.dataset.d][+b.dataset.k]; sl.enabled = !sl.enabled; } else if (f === "t+") x.temp = Math.min(28, Math.round((Number(x.temp) + 1) * 10) / 10); else if (f === "t-") x.temp = Math.max(15, Math.round((Number(x.temp) - 1) * 10) / 10); else if (f === "h+") x.hold_min = Math.min(360, (Number(x.hold_min) || 0) + 15); else if (f === "h-") x.hold_min = Math.max(0, (Number(x.hold_min) || 0) - 15); render(); return climSave(); }
  if (a === "lights") { buzz(25); try { const r = await api("lights", { action: v }); toast(r.msg); LJ = await api("lights"); render(); } catch (er) { toast(er.message); } return; }
  if (a === "viewas") { VIEWAS = v; LS.set("ew_viewas", v); grAt = 0; if (VIEWAS) SV = null; svAt = 0; closeSheet(); loadGreeting(); load(); return; }
  if (a === "trip") return tripSheet(c);
  if (a === "report") return reportSheet();
  if (a === "benefit") return benefitSheet();
  if (a === "why") return whySheet();
  if (a === "supportrule") return supportRuleSheet();
  if (a === "awayreturn" || a === "awayreturnclear") { buzz(); try { const ret = a === "awayreturnclear" ? null : (($("#away-return") || {}).value || null); const r = await api("home/away_return", { return_at: ret }); toast(r.msg); H = await api("home"); render(); } catch (er) { toast(er.message); } return; }
  if (a === "autosharpoptout") { try { const r = await api("auto-sharp/opt-out", {}); if (SV) SV.auto_sharp = r; toast("Du stannar i skuggläge. Skarp styrning slås inte på automatiskt igen — du slår på den själv när du vill."); render(); } catch (er) { toast(er.message); } return; }
  if (a === "autosharpnow") { try { const r = await api("auto-sharp/activate-now", {}); if (SV) SV.auto_sharp = r; toast("Skarp styrning slås på efter provskrivningen om allt fortfarande ser bra ut."); render(); } catch (er) { toast(er.message); } return; }
  if (a === "shadowreportx") { if (SV && SV.shadow_report) SV.shadow_report = { ...SV.shadow_report, dismissed: true, report: null }; render(); api("shadow-report/dismiss", {}).catch(() => {}); return; }
  if (a === "shadowreportextend") { if (SV && SV.shadow_report) SV.shadow_report = { ...SV.shadow_report, decision: null }; render(); api("shadow-report/extend", {}).catch(() => {}); return; }
  if (a === "closesheet") return closeSheet();
  if (a === "retry") { load(); return; }
  if (a === "nowsheet") return nowSheet();
  if (a === "newsopen") return newsSheet();
  if (a === "newsx") { NEWS = { ...(NEWS || { status: "none" }), dismissed: true }; render(); api("news/dismiss", {}).catch(() => {}); return; }
  if (a === "newssub") { const em = ($("#newsmail") || {}).value || ""; try { const r = await api("news/subscribe", { email: em, lang: I18N.lang }); NEWS = { ...r, dismissed: true }; newsSheet(); render(); } catch (er) { newsSheet(er.message); } return; }
  if (a === "newscancel") { try { await api("news/cancel", {}); NEWS = { status: "none", email: null, dismissed: true }; newsSheet(); render(); } catch (er) { toast(er.message); } return; }
  if (a === "solarsheet") { if (EN) solarSheet(); return; }
  if (a === "insights") { if (EN) insightsSheet(); return; }
  if (a === "svp") { svPeriod = v; LS.set("ew_sv_period", v); return render(); }
  if (a === "planview") { planView = v; cardEditMode = false; LS.set("ew_plan_view", v); render(); return load(); }
  if (a === "planneroptout" || a === "planneroptin") {
    buzz();
    try {
      await api("planner/" + (a === "planneroptout" ? "opt-out" : "opt-in"), {});
      toast(a === "planneroptout" ? "Aktiv styrning är avstängd. Huset är i skuggläge och ingenting styrs." : "Molnplaneringen är påslagen. Verifiera för att starta aktiv styrning.");
      PL = await api("plan").catch(() => PL);
      render();
    } catch (er) { toast(er.message); }
    return;
  }
  if (a === "planall") { sheet(`<h3>Planen framåt</h3>${(PL.items || []).map((i) => `<div class="plrow"><div class="plw">${esc(i.when)}</div><div><b>${esc(i.title)}</b><div class="note">${esc(i.detail)}</div></div></div>`).join("")}<button class="mini" data-a="closesheet">Stäng</button>`); return; }
  if (a === "histview") { histView = v; LS.set("ew_hist_view", v); render(); return load(); }
  if (a === "hlsave") {
    const key = v, name = ((document.getElementById("hlname-" + key) || {}).value || "").trim();
    return saveHiddenLoadMarks((marks) => {
      marks[key] = { ...(marks[key] || {}), name, dismissed: false };
      if (key === "step" && HL && HL.step) marks[key].threshold_c = HL.step.threshold_c;
    });
  }
  if (a === "hldismiss") {
    const key = v;
    return saveHiddenLoadMarks((marks) => {
      marks[key] = { ...(marks[key] || {}), dismissed: true };
      if (key === "step" && HL && HL.step) marks[key].threshold_c = HL.step.threshold_c;
    });
  }
  if (a === "hlshow") {
    const key = v;
    return saveHiddenLoadMarks((marks) => { if (marks[key]) marks[key].dismissed = false; });
  }
  if (a === "hp") { hxPeriod = v; LS.set("ew_hx_period", v); return render(); }
  if (a === "bigchart") return bigChartSheet();
  if (a === "bigrange") { hxRange = v; LS.set("ew_hx_range", v); try { HX = await api("energyhistory?range=" + v); } catch (er) { toast(er.message); } if (bigChartSheet.redraw) bigChartSheet.redraw(); return; }
  if (a === "hr") { hxRange = v; LS.set("ew_hx_range", v); try { HX = await api("energyhistory?range=" + v); } catch (er) { toast(er.message); } return render(); }
  if (a === "peaks") { sheet(`<h3>Effekttoppar denna månad</h3>${EN && EN.peaks.length ? EN.peaks.map((p) => `<div style="display:flex;justify-content:space-between"><b>${f1(p.kw)} kW</b><span class="note">${p.t}</span></div>`).join("") : '<div class="note">Ingen data</div>'}<button class="mini" data-a="closesheet">Stäng</button>`); return; }
  if (a === "spaready") return spaReadySheet();
  if (a === "log") return logSheet();
  if (a === "greet" && GR) return sheet(`<h3>${esc(GR.hello)}</h3><div class="note">${esc(GR.weather)}</div><div style="font-size:1.1rem;font-weight:600">${esc(GR.line)}</div>`);
  if (a === "schcar") { schCar = v; return render(); }
  if (a === "sch") { const d = +b.dataset.d, x = SCH[schCar][d], f = b.dataset.f; buzz(8); if (f === "enabled") x.enabled = !x.enabled; else if (f === "soc+") x.soc = Math.min(100, x.soc + 5); else if (f === "soc-") x.soc = Math.max(20, x.soc - 5); render(); return schedSave(schCar, d); }
  if (a === "start") return chargeNowSheet(c);
  if (["stop", "auto", "heat_on", "heat_off"].includes(a)) return act(c, a);
});
document.addEventListener("change", (e) => { const t = e.target.closest('[data-a="schtime"]'); if (t && !can("schtime")) { toast("Gästläge – du kan bara titta"); render(); return; } if (t) { const d = +t.dataset.d; SCH[schCar][d].time = t.value || "07:00"; schedSave(schCar, d); } });
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); if (isNativeApp()) return; installEvt = e; if (typeof render === "function" && S) render(); });
window.addEventListener("appinstalled", () => { LS.set("ew_installed", "1"); installEvt = null; toast("Appen är installerad"); if (S) render(); });
function installApp() {
  if (isNativeApp()) return;
  if (installEvt) { installEvt.prompt(); installEvt.userChoice.then((r) => { if (r.outcome === "accepted") { LS.set("ew_installed", "1"); } render(); }).catch(() => {}); return; }
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  sheet(`<h3>Installera som app</h3><div class="note" style="line-height:1.5">${ios ? "Tryck på Dela-knappen i Safari och välj Lägg till på hemskärmen." : "Öppna Chrome-menyn (tre prickar) och välj Installera app eller Lägg till på startskärmen."}<br>Då startar den som en riktig app, utan adressfält, med genvägar på ikonen.</div><button class="big" data-v="ok">Klart</button>`);
  $("#sheet").onclick = (e) => { if (e.target.closest("[data-v]") || e.target.id === "sheet") closeSheet(); };
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) { checkVersion(); load(); } });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js", { scope: "./" }).catch(() => {});
let ES = null, esAt = 0, esLive = false, esTimer = null;
function openStream() {                                   // servern pushar "något ändrades": appen hämtar direkt. Reservpolling (långsammare) finns om strömmen faller.
  if (!window.EventSource || ES) return;
  try {
    ES = new EventSource("api/stream");
    ES.onmessage = () => { esLive = true; if (document.hidden) return; clearTimeout(esTimer); esTimer = setTimeout(() => { if (!busy) load(); }, 150); };
    ES.onerror = () => { esLive = false; if (ES && ES.readyState === 2) ES = null; };      // stängd (t.ex. 401 före inloggning): öppnas på nytt vid nästa lyckade hämtning
  } catch { ES = null; }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) { checkVersion(); load(); } });
function start() {
  clearInterval(timer);
  checkVersion();
  if (!S && restoreCachedState()) {   // kallstart: visa senast kända data direkt (markerad), färsk hämtas av load()
    CACHED = true;
    try { render(); } catch { CACHED = false; S = null; EN = null; }   // trasig/gammal cache: hellre tomt än fel
  }
  load(); openStream();
  timer = setInterval(() => { if (!document.hidden && (!esLive || Date.now() - esAt > 30000)) { esAt = Date.now(); load(); } }, page === "hus" ? 8000 : 5000);       // med levande ström: bara en lugn kontrollhämtning var 30:e s
}
let errN = 0, errT = 0;
function reportErr(m, s) { const now = Date.now(); if (now - errT > 60000) { errT = now; errN = 0; } if (++errN > 3) return; try { fetch("api/clienterr", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ m: String(m), s: String(s || ""), ua: navigator.userAgent }) }); } catch {} }
window.addEventListener("error", (e) => reportErr(e.message, (e.filename || "").split("/").pop() + ":" + e.lineno));
// Med var felet uppstod (första raderna i förloppet) - 2026-11-06 kom "reading '0'" utan plats och gick inte att spåra
window.addEventListener("unhandledrejection", (e) => reportErr("promise: " + (e.reason && e.reason.message || e.reason),
  e.reason && e.reason.stack ? String(e.reason.stack).split("\n").slice(1, 4).join(" | ").replace(/https?:\/\/[^ )]*\//g, "") : ""));
function scaleFix() {                       // Chrome i "Datoranpassad webbplats" ger telefonen en 980 px bred vy: skala upp gränssnittet så det ser ut som på en telefon (inte som en liten kolumn)
  const de = document.documentElement, desk = matchMedia("(pointer: coarse)").matches && innerWidth >= 900;
  if (desk) { const z = innerWidth / 430; de.style.zoom = z; de.style.setProperty("--u", innerHeight / z / 100 + "px"); }
  else { de.style.zoom = ""; de.style.setProperty("--u", (window.visualViewport ? visualViewport.height : innerHeight) / 100 + "px"); }      // mäts i stället för dvh: efter väckning från bakgrunden kan dvh vara fel en stund, och då hamnar menyn utanför skärmen
}
// Utseende: glasdesign (frostat glas) och dygnsfärger (bakgrunden följer morgon/dag/kväll/natt). Båda valfria; ?look=glass,ambient,evening visar en förhandsvisning utan att spara.
const todOf = (h) => (h >= 5 && h < 10 ? "morning" : h >= 10 && h < 16 ? "day" : h >= 16 && h < 21 ? "evening" : "night");
function applyLook() {
  const de = document.documentElement, q = new URLSearchParams(location.search).get("look") || "", pv = q.split(",");
  const stram = STRAM(), wasStram = !!de.hasAttribute && de.hasAttribute("data-stram"), css = (n) => document.querySelector(`link[href^="${n}"]`);
  stram ? de.setAttribute("data-stram", "1") : de.removeAttribute("data-stram");
  if (css("stram.css")) { css("stram.css").media = stram ? "all" : "not all"; css("style.css").media = stram ? "not all" : "all"; }   // en stilmall i taget
  if (stram) { ["classic", "flat", "glass", "ambient", "tod"].forEach((k) => de.removeAttribute("data-" + k)); return; }
  if (wasStram && window.EWStram) EWStram.closed();
  const dflt = CL() ? "1" : "0";        // klassisk stil: glas och dygnsfärger på som förut; mjuk/platt stil: av tills man slår på dem
  CL() ? de.setAttribute("data-classic", "1") : de.removeAttribute("data-classic");
  (FLAT() || pv.includes("flat")) ? de.setAttribute("data-flat", "1") : de.removeAttribute("data-flat");
  const glass = pv.includes("glass") || (q === "" && LS.get("ew_glass", dflt) === "1"), amb = pv.includes("ambient") || (q === "" && LS.get("ew_ambient", dflt) === "1");      // båda på som standard; "0" = avstängd av användaren
  glass ? de.setAttribute("data-glass", "1") : de.removeAttribute("data-glass");
  if (amb) { de.setAttribute("data-ambient", "1"); de.setAttribute("data-tod", ["morning", "day", "evening", "night"].find((t) => pv.includes(t)) || todOf(new Date().getHours())); } else { de.removeAttribute("data-ambient"); de.removeAttribute("data-tod"); }
}
applyLook(); setInterval(applyLook, 600000);
const resync = () => { scaleFix(); fit(); };
scaleFix(); window.addEventListener("resize", resync);
if (window.visualViewport) visualViewport.addEventListener("resize", resync);
["pageshow", "focus", "orientationchange"].forEach((n) => window.addEventListener(n, () => { resync(); [120, 500, 1500].forEach((ms) => setTimeout(resync, ms)); }));      // webbläsaren rapporterar rätt höjd först strax efter återgången
document.addEventListener("visibilitychange", () => { if (!document.hidden) { resync(); [120, 500, 1500].forEach((ms) => setTimeout(resync, ms)); } });
try { history.replaceState({ page }, ""); } catch (e) {}

// ---- installationsruta: vid varje öppning tills appen är installerad; kryss uppe till höger hoppar över den (den här gången) ---------------------------------
let _instShown = false, _instHelp = false;
function drawInstallPrompt() {
  let o = document.getElementById("instp"); if (!o) { o = document.createElement("div"); o.id = "instp"; document.body.appendChild(o); }
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const android = /android/i.test(navigator.userAgent);
  // Android = riktig APK, iPhone = webbapp på hemskärmen (Emil 2026-12-17).
  o.innerHTML = `<div class="instbox" role="dialog" aria-modal="true" aria-label="Installera appen"><button class="instx" aria-label="Stäng">×</button><img src="icons/icon-192.png" alt="" class="insti"><h3>Installera appen</h3><p>${android ? "Ladda ner Android-appen: snabbare start och pushnotiser (kräver distributörs-app som ntfy)." : "Få EnergyWizard på hemskärmen: snabbare start och alltid senaste versionen. Pushnotiser kräver Android-appen."}</p>${_instHelp ? `<div class="note" style="line-height:1.5">${ios ? "Tryck på Dela-knappen i Safari och välj Lägg till på hemskärmen." : "Öppna Chrome-menyn (tre prickar) och välj Installera app eller Lägg till på startskärmen."}</div>` : ""}<button class="btn instgo">${android ? "Ladda ner appen (APK)" : "Installera appen"}</button></div>`;
  o.querySelector(".instx").onclick = () => { LS.set("ew_install_dismissed", String(Date.now())); o.remove(); };
  o.querySelector(".instgo").onclick = async () => {
    if (android) { LS.set("ew_install_dismissed", String(Date.now())); location.href = ANDROID_APK_PUBLIC; o.remove(); return; }
    if (installEvt) { try { installEvt.prompt(); const r = await installEvt.userChoice; if (r.outcome === "accepted") { LS.set("ew_installed", "1"); o.remove(); } } catch (e) {} installEvt = null; }
    else { _instHelp = true; drawInstallPrompt(); }
  };
}
function maybeInstallPrompt() {
  if (_instShown || !needInstall()) return;
  const dis = Number(LS.get("ew_install_dismissed", "0")) || 0;
  if (dis && Date.now() - dis < 14 * 86400000) return;   // avvisad: fråga inte igen på två veckor
  _instShown = true;
  // Not on top of the login form (or the offline view): wait until signed in.
  const later = () => { if (!needInstall()) return; if (document.getElementById("lf") || document.getElementById("offline") || document.getElementById("stylenote") || document.querySelector("[data-p]")) { setTimeout(later, 3000); return; } drawInstallPrompt(); };
  setTimeout(later, 1500);
}
window.addEventListener("beforeinstallprompt", () => { if (document.getElementById("instp")) setTimeout(drawInstallPrompt, 0); });
// ---- sponsring: länk i inställningarna + en vänlig ruta en gång i månaden till ägaren (kan stängas av) ----------------------------
const SPONSOR_URL = "https://github.com/sponsors/murre87";
const DISCORD_URL = "https://discord.gg/S5MfnN6YAB";
let SPONSOR = null;
// Engångsruta om det nya utseendet Soft Nordisk (Emil 2026-12-28): visas för alla som öppnar ewapp eller äldre
// Android-appar (< 0.4.0; i 0.4.0+ visas appens egen nyhetsruta). Finns en nyare Android-APK visas en direktknapp.
let _snWaited = false;
function maybeStyleNotice() {
  if (LS.get("ew_style_notice_soft", "") === "1") return;
  if (verNewer(appVersion(), "0.3.99")) { LS.set("ew_style_notice_soft", "1"); return; }
  if (document.getElementById("lf")) { setTimeout(maybeStyleNotice, 4000); return; }      // vänta tills man loggat in
  if (isNativeApp() && !UPD && !_snWaited) { _snWaited = true; setTimeout(maybeStyleNotice, 2500); return; }
  if (CL() || FLAT() || STRAM()) { LS.set("ew_style_notice_soft", "1"); return; }
  const u = androidUpdate();
  const o = document.createElement("div"); o.id = "stylenote";
  o.innerHTML = `<div class="instbox" role="dialog" aria-modal="true" aria-labelledby="stylenote-h">
    <div class="snprev" aria-hidden="true"><i></i><i></i><i></i></div>
    <h3 id="stylenote-h">Nytt utseende: Soft Nordisk</h3>
    <p>Mjukare kort i ljust och mörkt tema. Knappar och reglage som går att trycka på har djup, medan korten du läser är lugna och släta.</p>
    ${u ? `<p><span>En ny Android-app finns att hämta</span> (${esc(u.latest)}).</p><a class="btn instgo" href="${esc(u.url)}" data-v="upd" style="text-decoration:none;display:grid;place-items:center;margin-bottom:8px">Uppdatera Android-appen</a>` : ""}
    <p class="note">Du kan byta mellan Mjuk, Platt och Klassisk under Inställningar → Appen → Stil.</p>
    <button class="${u ? "mini" : "btn instgo"}" data-v="keep" style="width:100%">Behåll det nya</button>
    <button class="mini" data-v="flat" style="width:100%;margin-top:8px">Byt till platt stil</button></div>`;
  document.body.appendChild(o);
  o.addEventListener("click", (e) => {
    const b = e.target.closest("[data-v]"); if (!b) return;
    if (b.dataset.v === "flat") { LS.set("ew_style", "flat"); applyLook(); render(); toast("Platt stil – ändra under Inställningar → Appen → Stil"); }
    LS.set("ew_style_notice_soft", "1");
    if (b.dataset.v !== "upd") o.remove(); else setTimeout(() => o.remove(), 300);
  });
}
setTimeout(maybeStyleNotice, 1500);
window.addEventListener("hashchange", () => { if (applyReportLink(location.hash)) { render(); load(); } });
if (navigator.serviceWorker && navigator.serviceWorker.addEventListener) {
  navigator.serviceWorker.addEventListener("message", (e) => {
    const url = e.data && e.data.type === "ew-open" ? e.data.url : "";
    if (url && applyReportLink(url)) { render(); load(); }
  });
}
async function maybeSponsor() {
  if (document.getElementById("lf") || document.getElementById("instp") || document.getElementById("stylenote")) { setTimeout(maybeSponsor, 5000); return; }
  try { const r = await fetch("api/sponsor?lang=" + I18N.lang); if (!r.ok) return; SPONSOR = await r.json(); } catch (e) { return; }
  if (!SPONSOR.show) return;
  const o = document.createElement("div"); o.id = "sponsp"; document.body.appendChild(o);
  o.innerHTML = `<div class="instbox" role="dialog" aria-modal="true" data-noi18n><button class="instx" aria-label="×">×</button><div style="font-size:2rem">❤️</div><h3>${esc(SPONSOR.title)}</h3><p>${esc(SPONSOR.text)}</p><a class="instgo" href="${esc(SPONSOR.url)}" target="_blank" rel="noopener" style="display:block;text-align:center;text-decoration:none">${esc(SPONSOR.button)}</a>${SPONSOR.alt_url ? `<a class="mini" href="${esc(SPONSOR.alt_url)}" target="_blank" rel="noopener" style="display:block;text-align:center;text-decoration:none;margin-top:8px">${esc(SPONSOR.alt_button)}</a>` : ""}</div>`;
  const close = () => { o.remove(); fetch("api/sponsor/dismiss", { method: "POST" }).catch(() => {}); };
  o.querySelector(".instx").onclick = close;
  o.querySelector(".instgo").addEventListener("click", close);
}
setTimeout(maybeSponsor, 6000);
maybeInstallPrompt();
start();
