/* wd2 – parallellt skal. Laddas EFTER klassiska app.js: alla sidor, inloggning, inställningar m.m. är samma kod
   som i /wd/. Här byts bara menyn (linjeikoner + bottenmeny på mobil), Översikt får ett kortare huvud med KPI och hus,
   och sidan Kurvlabb läggs till. /wd/ påverkas inte alls. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const E = (s) => (typeof esc === "function" ? esc(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  // Talformat följer valt språk (engelska: punkt som decimaltecken, inte svenskt komma).
  const N = (v, d) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString(({ en: "en-GB", cs: "cs-CZ" })[(window.I18N && I18N.lang) || "sv"] || ((window.I18N && window.I18N.locale) || "sv-SE"), { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }));

  // ---------- Linjeikoner (ingen emoji i menyn) ----------
  const P = {
    home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
    coins: '<circle cx="12" cy="12" r="9"/><path d="M14.8 9.2c-.6-.8-1.6-1.2-2.8-1.2-1.7 0-3 .8-3 2s1.1 1.7 3 2 3 .8 3 2-1.3 2-3 2c-1.2 0-2.3-.4-2.9-1.3M12 6v2m0 8v2"/>',
    bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    car: '<path d="M5 17h14M3 17v-4l2-5h14l2 5v4"/><circle cx="7.5" cy="17" r="1.5"/><circle cx="16.5" cy="17" r="1.5"/><path d="M5 13h14"/>',
    heat: '<path d="M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .3 1.4 1 2 2 2-1-3-.5-5 1-8z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>',
    spa: '<path d="M3 14c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 2-2M3 19c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2M8 8c0-2 2-2 2-4M13 8c0-2 2-2 2-4"/>',
    therm: '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/>',
    cloud: '<path d="M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z"/>',
    chart: '<path d="M4 20V4M4 20h16"/><path d="M8 16l4-5 3 3 5-7"/>',
    list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    phone: '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',
    sliders: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 21a2 2 0 0 0 4 0"/>',
    news: '<path d="M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    build: '<path d="M4 21V4h10v17M14 9h6v12M8 8h2M8 12h2M8 16h2M3 21h18"/>',
    lab: '<path d="M3 17l5-6 4 4 4-8 5 6"/><path d="M3 21h18"/>',
    more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    out: '<path d="M10 17l5-5-5-5M15 12H3M14 4h5a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-5"/>',
    back: '<path d="M15 6l-6 6 6 6"/>',
    moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  };
  const ico = (k) => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[k] || P.grid}</svg>`;
  const PAGE_ICON = { oversikt: "home", ekonomi: "coins", elforbrukning: "bolt", elbil: "car", varmepump: "heat", solceller: "sun", spabad: "spa", temperaturer: "therm", prognos: "cloud", historik: "chart", logg: "list", app: "phone", installningar: "sliders", aviseringar: "bell", nyheter: "news", system: "cpu", installationer: "build", kurvlabb: "lab" };

  // ---------- Kurvlabb som extra sida (bara i wd2) ----------
  function allPages() {
    const list = (typeof PAGES !== "undefined" ? PAGES : []).slice();
    if (!list.length || list.some((p) => p.id === "kurvlabb")) return list;
    const at = list.findIndex((p) => ["prognos", "historik", "temperaturer", "ekonomi"].includes(p.id));
    const ref = at >= 0 ? list[at] : list[list.length - 1];
    list.splice(at >= 0 ? at : list.length, 0, { id: "kurvlabb", name: "Kurvlabb", group: ref.group, icon: "" });
    return list;
  }

  // ---------- Meny ----------
  function navItem(p, cur) { return `<button class="navitem${p.id === cur ? " on" : ""}" data-page="${E(p.id)}">${ico(PAGE_ICON[p.id])}<span>${E(p.name)}</span></button>`; }
  // Mobil toppbar A (Emil 2026-12-18): hus-ID:t bor i …-menyn på mobil
  // (dolt i toppbaren så titeln syns hel). Det låg förut längst ner i
  // sidomenyn, under vecket, så Emil hittade det inte — nu överst i menyn.
  // Knappen finns alltid i DOM:en och synkas från #house-id varje gång
  // menyn öppnas, så den syns även om menyn ritades innan inloggningen
  // hann fylla i ID:t. Tryck kopierar direkt (inte via den dolda
  // toppbarknappen) med fallback när clipboard-API:t saknas.
  function syncHouseId() {
    const wh = $("w2-houseid"); if (!wh) return;
    const hid = $("house-id");
    const hidText = hid && !hid.hidden ? hid.textContent.trim() : "";
    wh.querySelector("span").textContent = hidText;
    wh.classList.toggle("w2-houseid-empty", !hidText);
  }
  function copyHouseId() {
    const hid = $("house-id");
    const id = hid ? hid.textContent.trim().replace(/^hus\s+/i, "") : "";
    if (!id) return;
    const done = () => { if (typeof toast === "function") toast("Hus-ID kopierat: " + id); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(id).then(done, () => fallbackCopy(id, done));
    } else fallbackCopy(id, done);
  }
  function fallbackCopy(text, done) {
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); done(); } catch (e) { /* toast uteblir = ärligt */ }
    ta.remove();
  }
  window.renderSidebar = function () {
    const pages = allPages();
    const groups = navGroups(pages);
    const head = groups.length > 1;
    const nav = $("sidebar");
    nav.innerHTML = `<button type="button" class="w2-sub-mobile w2-sub-btn w2-houseid w2-houseid-empty" id="w2-houseid" title="Husets ID — tryck för att kopiera (används vid ärenden)"><span></span></button>`
      + groups.map((g) => (head ? `<div class="navgroup">${E(g.name)}</div>` : "") + g.pages.map((p) => navItem(p, currentPage)).join("")).join("")
      + `<div class="sub"><a class="w2-sub-mobile" href="mobile/">${ico("phone")}<span>Mobilappen</span></a>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-themebtn">${ico("moon")}<span>Växla tema</span></button>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-mobstylebtn">${ico("sliders")}<span>${isFlatStyle() ? "Stil: Platt" : "Stil: Mjuk"}</span></button>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-logoutbtn">${ico("out")}<span>Logga ut</span></button>`
      + `<a href="./">${ico("back")}<span>Klassisk vy (wd)</span></a>`
      + `<a href="${typeof SPONSOR_URL !== "undefined" ? SPONSOR_URL : "https://github.com/sponsors/murre87"}" target="_blank" rel="noopener"><span>Sponsra EnergyWizard</span></a></div>`;
    nav.querySelectorAll(".navitem[data-page]").forEach((b) => (b.onclick = () => openPage(b.dataset.page)));
    const wt = $("w2-themebtn"); if (wt) wt.onclick = () => toggleTheme();
    const ws = $("w2-mobstylebtn"); if (ws) ws.onclick = () => toggleStyle();
    const wl = $("w2-logoutbtn"); if (wl) wl.onclick = () => $("logoutbtn").click();
    const wh = $("w2-houseid"); if (wh) wh.onclick = copyHouseId;
    syncHouseId();
    renderBnav();
  };

  const BNAV = [
    { id: "oversikt", name: "Hem", icon: "home", ids: ["oversikt", "installationer"] },
    { id: "enheter", name: "Enheter", icon: "grid", ids: ["varmepump", "elbil", "solceller", "spabad", "temperaturer"] },
    { id: "analys", name: "Analys", icon: "chart", ids: ["kurvlabb", "ekonomi", "elforbrukning", "prognos", "historik"] },
    { id: "mer", name: "Mer", icon: "more", ids: [] },
  ];
  function renderBnav() {
    const pages = allPages();
    const has = (id) => pages.some((p) => p.id === id);
    const items = BNAV.filter((b) => b.id === "mer" || b.ids.some(has));
    $("bnav").style.gridTemplateColumns = `repeat(${items.length},1fr)`;
    $("bnav").innerHTML = items.map((b) => `<button data-b="${E(b.id)}" class="${b.ids.includes(currentPage) ? "on" : ""}">${ico(b.icon)}<span>${E(b.name)}</span></button>`).join("");
    $("bnav").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
      const b = BNAV.find((x) => x.id === btn.dataset.b);
      closeSheet();
      if (b.id === "oversikt") return openPage(has("oversikt") ? "oversikt" : b.ids.find(has));
      if (b.id === "mer") { syncHouseId(); $("sidebar").classList.toggle("open"); $("sidebarbackdrop").classList.toggle("open"); return; }
      const mine = pages.filter((p) => b.ids.includes(p.id));
      const sh = $("sheet");
      sh.innerHTML = `<div class="panel"><h3>${E(b.name)}</h3>${mine.map((p) => navItem(p, currentPage)).join("")}</div>`;
      sh.hidden = false;
      sh.onclick = (ev) => { if (ev.target === sh) closeSheet(); };
      sh.querySelectorAll(".navitem").forEach((n) => (n.onclick = () => { closeSheet(); openPage(n.dataset.page); }));
    }));
  }
  function closeSheet() { const s = $("sheet"); if (s) { s.hidden = true; s.innerHTML = ""; } }

  // ---------- Sidrouter: lägg till Kurvlabb, resten är klassiskt ----------
  const classicOpen = window.openPage;
  window.openPage = function (id, opts) {
    hideOversiktSkeleton();   // navigerar man bort mitt i laddningen ska skelettet inte ligga kvar över nästa sida
    if (id !== "kurvlabb") { classicOpen(id, opts); return; }
    opts = opts || {};
    pendingAnchor = "";
    currentPage = "kurvlabb";
    setPageTitle("Kurvlabb");
    if (!opts.fromHash) writePageHash("kurvlabb");
    renderSidebar();
    closeMobileMenu();
    renderKurvlabb();
  };

  // ---------- Tema & Stil (synkas med /mobile via ew_theme och ew_style) ----------
  function isFlatStyle() {
    try { return localStorage.getItem("ew_style") === "flat"; } catch (e) { return false; }
  }
  function applyStyle() {
    const flat = isFlatStyle();
    if (flat) document.documentElement.setAttribute("data-flat", "1");
    else document.documentElement.removeAttribute("data-flat");
    const sb = $("w2-stylebtn");
    if (sb) sb.innerHTML = `<span>${flat ? "Stil: Platt" : "Stil: Mjuk"}</span>`;
    const msb = $("w2-mobstylebtn");
    if (msb) msb.innerHTML = `${ico("sliders")}<span>${flat ? "Stil: Platt" : "Stil: Mjuk"}</span>`;
  }
  function toggleStyle() {
    const next = isFlatStyle() ? "new" : "flat";
    try { localStorage.setItem("ew_style", next); } catch (e) { /* */ }
    applyStyle();
  }
  function applyTheme(t) {
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
    else document.documentElement.removeAttribute("data-theme");
    const dark = (t || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark")) === "dark";
    if ($("themebtn")) $("themebtn").innerHTML = ico(dark ? "sun" : "moon");
  }
  let theme = null;
  try {
    const saved = localStorage.getItem("ew_theme") || localStorage.getItem("ew_wd2_theme");
    if (saved === "light" || saved === "dark") {
      theme = saved;
      localStorage.setItem("ew_theme", saved);
      localStorage.setItem("ew_wd2_theme", saved);
    }
  } catch (e) { /* privat läge */ }
  applyStyle();
  applyTheme(theme);
  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    theme = cur === "dark" ? "light" : "dark";
    try {
      localStorage.setItem("ew_theme", theme);
      localStorage.setItem("ew_wd2_theme", theme);
    } catch (e) { /* */ }
    applyTheme(theme);
  }
  $("themebtn").onclick = toggleTheme;
  $("logoutbtn").innerHTML = ico("out") + "<span>Logga ut</span>";
  $("logoutbtn").setAttribute("aria-label", "Logga ut");
  const mobA = document.querySelector('.topbar a[href="mobile/"]');
  if (mobA) mobA.setAttribute("aria-label", "Mobilappen");
  // Header A (mobil): titel + temperaturpill + en ⋯-knapp som öppnar Mer-menyn,
  // där mobilapp/tema/stil/logga ut bor med textetiketter (se renderSidebar).
  const moreBtn = document.createElement("button");
  moreBtn.type = "button";
  moreBtn.id = "w2-morebtn";
  moreBtn.className = "icobtn w2-morebtn";
  moreBtn.setAttribute("aria-label", "Fler åtgärder");
  moreBtn.innerHTML = ico("more");
  moreBtn.onclick = () => { syncHouseId(); $("sidebar").classList.toggle("open"); $("sidebarbackdrop").classList.toggle("open"); };
  const topbar = document.querySelector(".topbar");
  if (topbar) topbar.appendChild(moreBtn);
  const styleBtn = document.createElement("button");
  styleBtn.type = "button";
  styleBtn.id = "w2-stylebtn";
  styleBtn.className = "icobtn";
  styleBtn.title = "Växla stil (Mjuk / Platt)";
  styleBtn.setAttribute("aria-label", "Växla stil");
  styleBtn.onclick = toggleStyle;
  if (topbar) topbar.insertBefore(styleBtn, $("themebtn") || null);
  applyStyle();
  const hdrTemps = document.createElement("div");
  hdrTemps.id = "w2-temps";
  hdrTemps.className = "w2-hdr-temps";
  hdrTemps.hidden = true;
  if (topbar) {
    const mobLink = topbar.querySelector('a[href="mobile/"]');
    topbar.insertBefore(hdrTemps, mobLink || styleBtn || $("themebtn") || null);
  }
  function updateHeaderTemps(d) {
    if (!d || !d.ok) return;
    const parts = [];
    if (d.indoor_temp != null) parts.push(`<span>Inne <b>${N(d.indoor_temp, 1)}°</b></span>`);
    if (d.outdoor_temp != null) parts.push(`<span>Ute <b>${N(d.outdoor_temp, 1)}°</b></span>`);
    if (!parts.length) { hdrTemps.hidden = true; return; }
    hdrTemps.innerHTML = parts.join('<span class="sep">·</span>');
    hdrTemps.hidden = false;
  }
  // Batch 3 punkt 3: polla aldrig före inloggning. api() kastar till login
  // vid 401, och det gömde setupformuläret mitt i första installationen.
  // Bara när skalet är aktivt (inloggad) får temperaturerna hämtas.
  const pollHeaderTemps = () => {
    const shell = $("shell");
    if (!shell || !shell.classList.contains("on")) return;
    api("api/overview").then(updateHeaderTemps).catch(() => {});
  };
  if (typeof api === "function") {
    pollHeaderTemps();
    setInterval(pollHeaderTemps, 60000);
  }

  // ---------- Översikt: kort rubrik + KPI + hus, klassiska korten under ----------
  // Klassiska översikten renderar först (stort beslutskort + "Just nu") och byts sedan ut av
  // enhanceOversikt() efter fem API-anrop – på telefon syntes den gamla stora texten i sekunder
  // innan den bra vyn kom (Emil 2026-12-17). Därför: skelett över innehållet tills wd2-huvudet
  // är på plats. visibility (inte display) så diagram som monteras under tiden får rätt storlek.
  // Skelettet släpper ALDRIG på tid (Emil 2026-12-20: 6 s-timern avslöjade klassiska
  // stora beslutstexten i sekunder på telefon när API:erna var långsamma). I stället:
  // efter 8 s säger skelettet ärligt att det tar längre tid än vanligt, och varje
  // API-anrop har timeout så laddningen alltid landar – wd2-huvud, klassisk vy som
  // uttalad fallback, eller felkort med Försök igen. Generationsräknaren gör att en
  // gammal körning (hash + klick, navigering bort) aldrig kan avslöja en nyare laddning.
  let w2SkelTimer = null, w2SkelGen = 0;
  function hideOversiktSkeleton(gen) {
    if (gen != null && gen !== w2SkelGen) return;
    if (gen == null) w2SkelGen++;   // navigering bort ogiltigförklarar pågående körning
    clearTimeout(w2SkelTimer); w2SkelTimer = null;
    const skel = $("w2-skeleton"); if (skel) skel.remove();
    const main = $("main");
    if (main) { main.classList.remove("w2-loading"); main.removeAttribute("aria-busy"); }
  }
  function showOversiktSkeleton() {
    const gen = ++w2SkelGen;
    clearTimeout(w2SkelTimer);
    const old = $("w2-skeleton"); if (old) old.remove();
    const main = $("main");
    if (!main || !main.parentNode) return gen;
    main.classList.remove("w2-classic-fallback");
    const skel = document.createElement("div");
    skel.id = "w2-skeleton";
    skel.setAttribute("aria-hidden", "true");
    skel.innerHTML = `<div class="w2-skel-card w2-skel-status"><i></i><div><b></b><span></span></div></div>`
      + `<div class="w2-kpis">${"<div class=\"w2-skel-card w2-skel-kpi\"><b></b><span></span></div>".repeat(4)}</div>`
      + `<div class="w2-skel-card w2-skel-house"></div>`
      + `<div class="w2-skel-slow" hidden>Det tar längre tid än vanligt att ladda översikten…</div>`;
    main.parentNode.insertBefore(skel, main);
    main.classList.add("w2-loading");
    main.setAttribute("aria-busy", "true");
    w2SkelTimer = setTimeout(() => {
      if (gen !== w2SkelGen) return;
      const slow = document.querySelector("#w2-skeleton .w2-skel-slow");
      if (slow) slow.hidden = false;
    }, 8000);
    return gen;
  }
  const ok = (p) => p.catch(() => null);
  const withTimeout = (p, ms) => Promise.race([p, new Promise((r) => setTimeout(() => r(null), ms))]);
  const okT = (path, ms) => withTimeout(ok(api(path)), ms);
  // Enhance-datan hämtas parallellt med klassiska renderingen, inte efter den:
  // förut väntade wd2-huvudet på klassiska vyn + sju anrop i serie på telefon.
  function fetchEnhanceData() {
    return Promise.all([withTimeout(loadHousePref(), 8000),
      okT("api/overview", 20000), okT("api/savings", 8000), okT("api/control-journal?back=0", 8000),
      okT("api/consumption", 8000), okT("api/flow", 8000), okT("api/planclock", 8000), okT("api/plan", 8000)])
      .then(([, d, sav, jour, cons, flow, pc, plan]) => [d, sav, jour, cons, flow, pc, plan]);
  }
  const classicOversikt = window.renderOversikt;
  window.renderOversikt = async function () {
    const gen = showOversiktSkeleton();
    const dataP = fetchEnhanceData();
    try {
      await classicOversikt();
      const built = await enhanceOversikt(dataP).catch(() => false);
      // wd2-huvudet kunde inte byggas (t.ex. overview timeout) men klassiska vyn
      // finns: visa den som uttalad fallback i stället för att dölja beslutskortet.
      if (!built && gen === w2SkelGen && currentPage === "oversikt" && !$("w2top")) {
        const main = $("main");
        if (main && main.querySelector(".dhead")) main.classList.add("w2-classic-fallback");
      }
    } catch (e) {
      // Klassiska renderingen kastade (overview-API nere): ärligt felkort med
      // Försök igen, aldrig evig "Laddar…" under skelettet.
      if (gen === w2SkelGen && currentPage === "oversikt") {
        const main = $("main");
        if (main) {
          main.innerHTML = `<div class="card"><b>⚠️ Kunde inte nå servern just nu. Försök igen om en stund.</b>`
            + `<div class="note" style="margin-top:6px">${E(typeof userErr === "function" ? userErr(e) : (e && e.message) || "")}</div>`
            + `<button class="icobtn" id="w2-oversikt-retry" style="margin-top:10px">Försök igen</button></div>`;
          const btn = $("w2-oversikt-retry");
          if (btn) btn.onclick = () => window.renderOversikt();
        }
      }
    } finally {
      hideOversiktSkeleton(gen);
    }
  };

  const OVERSIKT_BLOCKS = [
    ["kpis", "Nyckeltal"],
    ["savings", "Sparat"],
    ["house_plan", "Huset just nu"],
    ["runs", "Kommande körningar"],
    ["devices", "Enheter"],
  ];
  const OVERSIKT_IDS = OVERSIKT_BLOCKS.map((b) => b[0]);
  let oversiktOrder = OVERSIKT_IDS.slice();
  let oversiktHidden = [];
  let w2EditMode = false;
  let lastOversiktData = null;

  function cleanBlockOrder(raw) {
    const out = [];
    (Array.isArray(raw) ? raw : []).forEach((k) => { if (OVERSIKT_IDS.includes(k) && !out.includes(k)) out.push(k); });
    OVERSIKT_IDS.forEach((k) => { if (!out.includes(k)) out.push(k); });
    return out;
  }
  function cleanBlockHidden(raw) {
    const out = [];
    (Array.isArray(raw) ? raw : []).forEach((k) => { if (OVERSIKT_IDS.includes(k) && !out.includes(k)) out.push(k); });
    return out;
  }
  try {
    const rawOv = JSON.parse(localStorage.getItem("ew_wd2_oversikt") || "null");
    if (rawOv && typeof rawOv === "object") {
      oversiktOrder = cleanBlockOrder(rawOv.order);
      oversiktHidden = cleanBlockHidden(rawOv.hidden);
    }
  } catch (e) { /* privat läge */ }

  function saveOversiktPrefs() {
    try { localStorage.setItem("ew_wd2_oversikt", JSON.stringify({ order: oversiktOrder, hidden: oversiktHidden })); } catch (e) { /* */ }
    if (typeof api === "function") {
      api("api/ui-prefs", {
        method: "POST",
        body: JSON.stringify({ oversikt_order: oversiktOrder, oversikt_hidden: oversiktHidden }),
      }).catch(() => {});
    }
  }

  function upcomingRunsHtml(pc, flow, unit) {
    const slots = (pc && pc.ok && Array.isArray(pc.slots)) ? pc.slots : [];
    const nowSec = (pc && pc.now) ? Number(pc.now) : Math.floor(Date.now() / 1000);
    const horizon = 12 * 3600;
    const endHorizon = nowSec + horizon;
    const future = slots.filter((s) => s && typeof s.t === "number" && (s.t + 900) > nowSec && s.t < endHorizon);
    const fmtHM = (sec) => {
      const dt = new Date(sec * 1000);
      return String(dt.getHours()).padStart(2, "0") + ":" + String(dt.getMinutes()).padStart(2, "0");
    };
    const fmtHH = (sec) => String(new Date(sec * 1000).getHours()).padStart(2, "0");

    // Billigaste sammanhängande 3h-fönstret (12 kvartar) i planen
    let bestPill = "";
    const pSlots = slots.filter((s) => s && typeof s.t === "number" && (s.t + 900) > nowSec && (s.p != null || s.spot != null));
    if (pSlots.length >= 12) {
      let bestSum = Infinity, bestIdx = -1;
      for (let i = 0; i <= pSlots.length - 12; i++) {
        let sum = 0;
        for (let j = 0; j < 12; j++) sum += Number(pSlots[i + j].p ?? pSlots[i + j].spot ?? 0);
        if (sum < bestSum) { bestSum = sum; bestIdx = i; }
      }
      if (bestIdx >= 0) {
        const bStart = pSlots[bestIdx].t, bEnd = pSlots[bestIdx + 11].t + 900;
        bestPill = `<span class="pill ok"><span>Billigast</span> <span data-noi18n>${fmtHM(bStart)}–${fmtHM(bEnd)}</span> (${N(bestSum / 12, 2)} ${unit})</span>`;
      }
    }

    const carNames = {};
    ((flow && flow.nodes) || []).forEach((n) => {
      if (n && String(n.key || "").startsWith("ev_")) carNames[String(n.key).slice(3)] = n.label || "Elbil";
    });
    const evIds = [];
    future.forEach((s) => { (Array.isArray(s.ev) ? s.ev : []).forEach((id) => { if (id && !evIds.includes(id)) evIds.push(id); }); });

    const mergeIntervals = (pred) => {
      const ivs = [];
      let cur = null;
      future.forEach((s) => {
        if (pred(s)) {
          const st = Math.max(nowSec, s.t), en = Math.min(endHorizon, s.t + 900);
          if (cur && st <= cur[1] + 60) cur[1] = en;
          else { if (cur) ivs.push(cur); cur = [st, en]; }
        } else if (cur) { ivs.push(cur); cur = null; }
      });
      if (cur) ivs.push(cur);
      return ivs;
    };

    const defs = [
      { icon: "💧", label: "Varmvatten", color: "#38bdf8", pred: (s) => Boolean(s.hw) },
      { icon: "🔋", label: "Ladda batteri", color: "var(--ok)", pred: (s) => Number(s.bat || 0) > 0.05 },
      ...evIds.map((id) => ({
        icon: "🚗",
        label: carNames[id] || "Elbil",
        noTr: Boolean(carNames[id]),
        color: "var(--ok)",
        pred: (s) => Array.isArray(s.ev) && s.ev.includes(id),
      })),
      { icon: "🔥", label: "Förvärm hus", color: "var(--amber)", pred: (s) => s.heat === "CHEAP" },
      { icon: "⚡", label: "Använd batteri", color: "var(--primary)", pred: (s) => Number(s.bat || 0) < -0.05 },
      { icon: "🫧", label: "Spabad", color: "var(--primary)", pred: (s) => Boolean(s.spa) },
      { icon: "🧺", label: "Disk och tvätt", color: "var(--primary)", pred: (s) => Boolean(s.disk) },
    ];

    const rows = [];
    defs.forEach((df) => {
      const ivs = mergeIntervals(df.pred);
      if (!ivs.length) return;
      const first = ivs[0];
      const leftPct = Math.max(0, Math.min(94, ((first[0] - nowSec) / horizon) * 100));
      const widthPct = Math.max(6, Math.min(100 - leftPct, ((first[1] - first[0]) / horizon) * 100));
      rows.push({
        start: first[0],
        html: `<div class="w2-runrow"><div class="w2-runlbl"><span aria-hidden="true">${df.icon}</span><span${df.noTr ? " data-noi18n" : ""}>${E(df.label)}</span></div>`
          + `<div class="w2-runtrk">${ivs.map((iv) => {
              const l = Math.max(0, Math.min(94, ((iv[0] - nowSec) / horizon) * 100));
              const w = Math.max(6, Math.min(100 - l, ((iv[1] - iv[0]) / horizon) * 100));
              return `<i style="left:${l.toFixed(1)}%;width:${w.toFixed(1)}%;background:${df.color}"></i>`;
            }).join("")}</div>`
          + `<div class="w2-runwin" data-noi18n>${fmtHM(first[0])}–${fmtHM(first[1])}</div></div>`,
        unused: leftPct + widthPct,
      });
    });
    rows.sort((a, b) => a.start - b.start);

    const ticks = [0, 3, 6, 9, 12].map((h) => (h === 0 ? `<span>Nu</span>` : `<span data-noi18n>${fmtHH(nowSec + h * 3600)}</span>`)).join("");
    const body = rows.length
      ? `<div class="w2-runhdr"><span>Enhet</span><div class="w2-runticks">${ticks}</div><span style="text-align:right">Tid</span></div><div class="w2-runslist">${rows.slice(0, 6).map((r) => r.html).join("")}</div>`
      : `<div class="note">Inga extra körningar planerade närmaste 12 h.</div>`;

    return `<div class="card w2-runscard" id="w2runs" role="button" tabindex="0"><div class="w2-runshead"><div class="w2-runshead-l"><h2>Kommande körningar</h2>${bestPill}</div><span class="note">Närmaste 12 tim</span></div>${body}</div>`;
  }

  function renderW2Top() {
    if (!lastOversiktData || currentPage !== "oversikt") return false;
    const main = $("main");
    if (!main) return false;
    const [d, sav, jour, cons, flow, pc, plan] = lastOversiktData;
    const existingWrap = $("w2top");
    const savSlot = $("savingsslot");
    if (savSlot && existingWrap && existingWrap.contains(savSlot)) {
      main.appendChild(savSlot);
    }

    const unit = typeof moneyUnit === "function" ? moneyUnit() : "kr";
    const mode = d.mode === "CHEAP" ? ["cheap", "Billig el nu – huset laddar värme och elbil"] : d.mode === "EXPENSIVE" ? ["exp", "Dyr el nu – huset drar ner och använder lagrad värme"] : ["", "Normal drift"];
    const items = Array.isArray(d.decision_items) ? d.decision_items : [];
    const editBar = w2EditMode
      ? `<div class="card w2-editbar"><div class="note"><b>Anpassa</b> · <span>Håll in och dra eller använd pilarna</span></div>`
        + `<div class="w2-editbar-b"><button type="button" class="icobtn" data-w2act="reset">Återställ</button><button type="button" class="icobtn on" data-w2act="done">Klar</button></div></div>`
      : "";
    const head = `<div class="card w2-status"><div class="w2-status-main"><span class="w2-dot ${mode[0]}"></span><div style="min-width:0">
      <h1>${E(mode[1])}</h1>
      <div class="sub w2-sub-chips"><span>Spotpris ${N(d.price, 2)} ${unit}/kWh</span>${d.indoor_temp != null ? `<span>Inne ${N(d.indoor_temp, 1)} °C (mål ${N(d.indoor_target, 1)})</span>` : ""}${d.outdoor_temp != null ? `<span>Ute ${N(d.outdoor_temp, 1)} °C</span>` : ""}</div>
      ${d.decision || items.length ? `<details class="w2-why"><summary>Visa motorns motivering</summary><div class="body">${d.decision ? (typeof decisionHeadlineHtml === "function" ? decisionHeadlineHtml(d.decision) : E(d.decision)) : ""}${items.length ? `<ul>${items.map((i) => `<li>${E(typeof i === "string" ? i : i.text || i.title || JSON.stringify(i))}</li>`).join("")}</ul>` : ""}</div></details>` : ""}
    </div></div><button type="button" class="icobtn w2-editbtn${w2EditMode ? " on" : ""}" data-w2act="toggle"><span aria-hidden="true">${w2EditMode ? "✓" : "✎"}</span> <span>${w2EditMode ? "Klar" : "Anpassa"}</span></button></div>`;

    // Bred skärm A (Emil 2026-12-18): huset till vänster (vad händer just nu),
    // planklocka + elpris till höger (vad händer härnäst). Enhetskortet flyttar
    // under raden i full bredd så inget innehåll tappas. På smal skärm/mobil
    // staplas allt och planklockan döljs (den finns på Plan-sidan; klockans
    // touch-action:none ska inte låsa scrollen på telefon).
    const clockTag = d.mode === "CHEAP" ? ["ok", "Billigt nu"] : d.mode === "EXPENSIVE" ? ["warn", "Dyrt nu"] : ["na", "Normalt nu"];
    const clockCard = `<div class="card w2-clockcard"><div class="w2-cardhead"><h2>Planklocka · i dag</h2><span class="pill ${clockTag[0]}">${clockTag[1]}</span></div>`
      + `<div id="w2clock">${pc && pc.ok && pc.slots && pc.slots.length ? "" : `<div class="note">Ingen plan att visa just nu.</div>`}</div>${planEventsHtml(plan)}</div>`;

    const blockMap = {
      kpis: kpiHtml(d, sav, jour, cons, unit),
      savings: `<div id="w2-sav-anchor"></div>`,
      house_plan: `<div class="w2-two"><div class="card"><h2>Huset just nu</h2><div id="w2house">${flow && flow.ok ? houseSvg(flow, d) : `<div class="note">Ingen flödesdata just nu.</div>`}</div></div>${clockCard}</div>`,
      runs: upcomingRunsHtml(pc, flow, unit),
      devices: `<div class="card w2-devcard"><h2>Följer enheterna planen idag?</h2>${deviceHtml(jour)}</div>`,
    };
    const titleOf = Object.fromEntries(OVERSIKT_BLOCKS);
    const ordered = cleanBlockOrder(oversiktOrder);
    const blocksHtml = ordered.map((id, idx) => {
      const hidden = oversiktHidden.includes(id);
      if (!w2EditMode && hidden) return "";
      const inner = blockMap[id] || "";
      if (!w2EditMode) return inner;
      return `<div class="card w2-editblk${hidden ? " dim" : ""}" data-w2blk="${id}">`
        + `<div class="w2-edithdr"><div class="w2-dragh" data-w2drag="${id}"><span class="w2-grip" aria-hidden="true">⋮⋮</span><b>${E(titleOf[id] || id)}</b></div>`
        + `<div class="w2-editctl">`
        + `<button type="button" class="icobtn w2-mvbtn" data-w2mv="${id}:-1" aria-label="Upp"${idx === 0 ? " disabled" : ""}>↑</button>`
        + `<button type="button" class="icobtn w2-mvbtn" data-w2mv="${id}:1" aria-label="Ner"${idx === ordered.length - 1 ? " disabled" : ""}>↓</button>`
        + `<label class="switch" aria-label="${hidden ? "Visa" : "Dölj"}"><input type="checkbox" data-w2tg="${id}"${hidden ? "" : " checked"}><span class="slider"></span></label>`
        + `</div></div><div class="w2-editbody">${inner}</div></div>`;
    }).join("");

    const wrap = existingWrap || document.createElement("div");
    wrap.id = "w2top";
    wrap.className = w2EditMode ? "w2-editing" : "";
    wrap.innerHTML = editBar + head + blocksHtml;

    if (!existingWrap) {
      const dh = main.querySelector(".dhead");
      const card = dh && dh.closest(".card");
      if (card) card.replaceWith(wrap); else main.prepend(wrap);
    }

    const savAnchor = $("w2-sav-anchor");
    if (savSlot) {
      if (savAnchor) {
        savSlot.hidden = false;
        savSlot.style.marginBottom = w2EditMode ? "0" : "16px";
        savAnchor.replaceWith(savSlot);
        const numEl = savSlot.querySelector("#savnum");
        if (numEl && typeof renderOdometer === "function") renderOdometer(numEl, numEl.dataset.val, "savingsslot", true);
        const numEl2 = savSlot.querySelector("#savnum2");
        if (numEl2 && typeof renderOdometer === "function") renderOdometer(numEl2, numEl2.dataset.val, "savingsslot_total", true);
      } else {
        savSlot.hidden = true;
      }
    }

    // Promo/nudge-banners (app, moln, mätare, innegivare) efter w2top så de
    // inte begraver status+KPI på första skärmen. Larm/skuggläge/uppdatering stannar överst.
    const twoEl = wrap.querySelector(".w2-devcard") || wrap.querySelector(".w2-two") || wrap;
    if (twoEl) ["androidpromoslot", "plannerslot", "meterslot", "historyslot", "indoorslot"].forEach((id) => {
      const s = $(id); if (s) wrap.insertAdjacentElement("afterend", s);
    });

    wrap.querySelectorAll("[data-rcpt]").forEach((b) => (b.onclick = () => {
      const r = $("rc-" + b.dataset.rcpt); if (r) r.hidden = !r.hidden;
    }));
    const runsEl = $("w2runs");
    if (runsEl && !w2EditMode) {
      const goPlan = () => { if (typeof PAGES !== "undefined" && PAGES.some((x) => x.id === "prognos")) openPage("prognos"); };
      runsEl.onclick = goPlan;
      runsEl.onkeydown = (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); goPlan(); } };
    }
    wrap.querySelectorAll("[data-w2act]").forEach((b) => (b.onclick = () => {
      const a = b.dataset.w2act;
      if (a === "toggle") w2EditMode = !w2EditMode;
      else if (a === "done") w2EditMode = false;
      else if (a === "reset") { oversiktOrder = OVERSIKT_IDS.slice(); oversiktHidden = []; saveOversiktPrefs(); }
      renderW2Top();
    }));
    wrap.querySelectorAll("[data-w2mv]").forEach((b) => (b.onclick = () => {
      const [id, dStr] = b.dataset.w2mv.split(":");
      const cur = cleanBlockOrder(oversiktOrder);
      const i = cur.indexOf(id), j = i + parseInt(dStr, 10);
      if (i < 0 || j < 0 || j >= cur.length) return;
      cur.splice(i, 1); cur.splice(j, 0, id);
      oversiktOrder = cur;
      saveOversiktPrefs();
      renderW2Top();
    }));
    wrap.querySelectorAll("[data-w2tg]").forEach((inp) => (inp.onchange = () => {
      const id = inp.dataset.w2tg;
      if (inp.checked) oversiktHidden = oversiktHidden.filter((k) => k !== id);
      else if (!oversiktHidden.includes(id)) oversiktHidden = [...oversiktHidden, id];
      saveOversiktPrefs();
      renderW2Top();
    }));

    document.querySelectorAll(".card .dhead").forEach((x) => x.closest(".card") && x.closest(".card").remove());
    bindHouse();
    // Samma dragbara planklocka som Plan-sidan (EWPlanClock, api/planclock):
    // klocka + prisstaplar + Körs/Härnäst. Ingen ny plan räknas här.
    const clockEl = $("w2clock");
    if (clockEl && pc && pc.ok && pc.slots && pc.slots.length && window.EWPlanClock) {
      try { window.EWPlanClock.mount(clockEl, pc, { lang: (window.I18N && I18N.lang) || "sv", unit }); } catch (e) { /* noten under räcker */ }
    }
    return true;
  }

  // Långtryck (~500 ms) på ett block på Översikten eller pekardrag på ⋮⋮-handtaget
  (function bindOversiktInteractions() {
    let lpTimer = null, lpStart = null, drag = null;
    document.addEventListener("pointerdown", (ev) => {
      const handle = ev.target.closest && ev.target.closest("[data-w2drag]");
      if (w2EditMode && handle) {
        const blk = handle.closest("[data-w2blk]");
        if (!blk) return;
        drag = { id: handle.dataset.w2drag, el: blk, startY: ev.clientY, targetId: null };
        blk.classList.add("dragging");
        try { handle.setPointerCapture(ev.pointerId); } catch (e) { /* */ }
        ev.preventDefault();
        return;
      }
      if (w2EditMode || currentPage !== "oversikt") return;
      if (ev.target.closest && ev.target.closest("button, a, input, select, summary, .ewpc, #w2house")) return;
      const inTop = ev.target.closest && ev.target.closest("#w2top .card, #w2top .w2-kpi");
      if (!inTop) return;
      lpStart = { x: ev.clientX, y: ev.clientY };
      clearTimeout(lpTimer);
      lpTimer = setTimeout(() => { w2EditMode = true; renderW2Top(); }, 500);
    });
    document.addEventListener("pointermove", (ev) => {
      if (lpStart && (Math.abs(ev.clientX - lpStart.x) > 10 || Math.abs(ev.clientY - lpStart.y) > 10)) {
        clearTimeout(lpTimer); lpStart = null;
      }
      if (!drag) return;
      drag.el.style.transform = `translateY(${ev.clientY - drag.startY}px)`;
      const blks = [...document.querySelectorAll("#w2top [data-w2blk]")];
      let hit = null;
      blks.forEach((b) => {
        b.classList.remove("drop-target");
        if (b === drag.el) return;
        const r = b.getBoundingClientRect();
        if (ev.clientY >= r.top && ev.clientY <= r.bottom) hit = b;
      });
      if (hit) { hit.classList.add("drop-target"); drag.targetId = hit.dataset.w2blk; }
      else drag.targetId = null;
    });
    const finish = () => {
      clearTimeout(lpTimer); lpStart = null;
      if (!drag) return;
      const { id, targetId, el } = drag;
      drag = null;
      el.style.transform = "";
      el.classList.remove("dragging");
      document.querySelectorAll("#w2top .drop-target").forEach((b) => b.classList.remove("drop-target"));
      if (targetId && targetId !== id) {
        const cur = cleanBlockOrder(oversiktOrder);
        const from = cur.indexOf(id), to = cur.indexOf(targetId);
        if (from >= 0 && to >= 0) {
          cur.splice(from, 1); cur.splice(to, 0, id);
          oversiktOrder = cur;
          saveOversiktPrefs();
          renderW2Top();
        }
      }
    };
    document.addEventListener("pointerup", finish);
    document.addEventListener("pointercancel", finish);
  })();

  async function enhanceOversikt(dataP) {
    const main = $("main");
    const dh = main.querySelector(".dhead");
    if (!dh || currentPage !== "oversikt" || $("w2top")) return false;
    const [d, sav, jour, cons, flow, pc, plan] = await (dataP || fetchEnhanceData());
    // Dubbelkörning (t.ex. hash + klick samtidigt): första körningen har redan bytt ut kortet,
    // andra ska inte bygga ett andra huvud eller flytta slotar ur dokumentet.
    if (!d || !d.ok || currentPage !== "oversikt" || !dh.isConnected || $("w2top")) return false;
    updateHeaderTemps(d);
    lastOversiktData = [d, sav, jour, cons, flow, pc, plan];
    renderW2Top();
    clearInterval(w2HouseTimer);
    w2HouseTimer = setInterval(async () => {
      if (!$("w2house") || currentPage !== "oversikt") { clearInterval(w2HouseTimer); return; }
      const f = await ok(api("api/flow"));
      if (f && f.ok && $("w2house")) {
        if (lastOversiktData) lastOversiktData[4] = f;
        if (!w2EditMode) { $("w2house").innerHTML = houseSvg(f, d); bindHouse(); }
      }
    }, 15000);
    return true;
  }

  function kpiHtml(d, sav, jour, cons, unit) {
    const per = sav && sav.ok && sav.periods ? ((sav.periods.today && sav.periods.today.kwh > 0.2 ? ["idag", sav.periods.today] : null) || (sav.periods.week && sav.periods.week.kwh > 0 ? ["7 dagar", sav.periods.week] : null)) : null;
    let k1 = `<div class="v">–</div><div class="s">Samlar förbrukning…</div>`;
    if (per) {
      const you = per[1].paid_kr / per[1].kwh, mkt = (per[1].paid_kr + per[1].saved_kr) / per[1].kwh;
      const diff = mkt - you;
      k1 = `<div class="v ${diff >= 0 ? "good" : "bad"}">${N(you, 2)} <small>${unit}/kWh</small></div><div class="s">Marknadssnitt ${N(mkt, 2)} · ${diff >= 0 ? "du ligger " + N(diff, 2) + " under" : "du ligger " + N(-diff, 2) + " över"} (${per[0]})</div>`;
    }
    const ind = d.indoor_temp, tgt = d.indoor_target;
    const dev = ind != null && tgt != null ? ind - tgt : null;
    const k2 = ind == null ? `<div class="v">–</div>` : `<div class="v ${dev != null && Math.abs(dev) > 1 ? "warn" : "good"}">${N(ind, 1)} <small>°C</small></div><div class="s">Mål ${N(tgt, 1)} °C${dev != null ? ` · ${dev >= 0 ? "+" : "−"}${N(Math.abs(dev), 1)}` : ""}</div>`;
    let k3 = `<div class="v">${d.net_power_w != null ? N(Math.abs(d.net_power_w) / 1000, 1) : "–"} <small>kW ${d.net_power_w != null && d.net_power_w < 0 ? "säljer" : "köper"}</small></div>`;
    if (cons && cons.ok && cons.fuse_size_a) {
      const ph = [cons.phase_a_l1 ?? cons.avg_w_l1, cons.phase_a_l2 ?? cons.avg_w_l2, cons.phase_a_l3 ?? cons.avg_w_l3].filter((x) => x != null); // ampere, inte watt
      const mx = ph.length ? Math.max(...ph) : null;
      if (mx != null) k3 += `<div class="s">Högsta fas ${N(mx, 0)} A av ${N(cons.fuse_size_a, 0)} A</div><div class="w2-bar"><i style="width:${Math.min(100, mx / cons.fuse_size_a * 100)}%;${mx / cons.fuse_size_a > 0.85 ? "background:var(--warn)" : ""}"></i></div>`;
    }
    const devs = (jour && jour.devices) || [];
    const withPct = devs.filter((x) => x.pct != null);
    const avg = withPct.length ? Math.round(withPct.reduce((a, x) => a + x.pct, 0) / withPct.length) : null;
    const bad = devs.filter((x) => x.pct != null && x.pct < 95).length;
    const k4 = avg == null ? `<div class="v">–</div><div class="s">Samlar dagens journal…</div>` : `<div class="v ${bad ? "warn" : "good"}">${avg} <small>%</small></div><div class="s">${bad ? bad + " enhet" + (bad > 1 ? "er" : "") + " avviker" : "Alla enheter följer planen"}</div>`;
    const t = (l, b) => `<div class="w2-kpi"><div class="l">${l}</div>${b}</div>`;
    return `<div class="w2-kpis">${t("Ditt snittpris", k1)}${t("Komfort inne", k2)}${t("Effekt nu", k3)}${t("Följsamhet idag", k4)}</div>`;
  }

  // Händelserna bredvid planklockan (variant A): nästa pass ur api/plan,
  // samma poster som Plan-sidans lista. Inga påhittade tider - saknas plan
  // visas ingenting här (klockkortets not säger det).
  function planEventsHtml(plan) {
    const items = (plan && plan.ok && Array.isArray(plan.items)) ? plan.items.slice(0, 5) : [];
    if (!items.length) return "";
    return `<div class="w2-events">${items.map((i) => `<div class="ev"><time>${i.active ? "Nu" : E(i.when || "")}</time>`
      + `<div><span>${E(i.title || "")}</span>${i.detail ? `<span class="sub">${String(i.detail).split(" · ").map((p) => `<span>${E(p)}</span>`).join(" · ")}</span>` : ""}</div></div>`).join("")}</div>`;
  }

  function deviceHtml(jour) {
    const devs = (jour && jour.devices) || [];
    if (!devs.length) return `<div class="note">Dagens journal fylls på när motorn har styrt något.</div>`;
    return `<div class="w2-dev">${devs.map((x, i) => {
      const cls = x.pct == null ? "na" : x.pct >= 95 ? "ok" : x.pct >= 80 ? "warn" : "bad";
      const label = x.pct == null ? "Ingen styrning" : x.pct >= 95 ? "Följer" : "Avviker";
      const devi = (x.deviations || []).slice(0, 5).map((v) => `<div>${E(String(v.start || "").slice(11, 16))}–${E(String(v.end || "").slice(11, 16))}: ${E(v.note || "Avvikelse")}${v.ordered ? ` (beställt ${E(v.ordered)}, blev ${E(v.actual)})` : ""}</div>`).join("");
      return `<div class="row"><div><div class="nm">${E(x.device)}</div><div class="st">${x.minutes || 0} min styrt${x.deviation_minutes ? ` · ${x.deviation_minutes} min avvikelse · <button class="w2-link" data-rcpt="${i}">Visa</button>` : ""}</div></div>
        <span class="pill ${cls}">${label}${x.pct != null ? " " + x.pct + " %" : ""}</span>
        <div class="rcpt" id="rc-${i}" hidden>${devi || "Inga detaljer sparade."}</div></div>`;
    }).join("")}</div>`;
  }

  // ---------- Husbild: användarens val direkt under bilden ----------
  // Bara E Energibalans och F Hus med raka ledningar på dator (Emil 2026-12-18).
  // På mobil visas alltid G In och ut (stapellista, ingen sidscroll) i stället för vald variant.
  // Alla visar samtidigt det huset har: sol, elnät, värmepump, varmvatten, bil(ar), spabad, batteri.
  // Prickarna går åt elens håll; farten följer effekten (kW). Pausknapp + prefers-reduced-motion stoppar dem.
  // Valet sparas per användare i config (api/ui-prefs, ew_settings) med localStorage som reserv.
  // Standard i webbläsaren är F Raka ledningar (Emil 2026-12-21); sparat eget val vinner alltid.
  // Gamla sparade A-D-val landar på F, så ingen fastnar i en borttagen variant.
  let w2HouseTimer = null;
  let houseVariant = "f", housePaused = false, housePrefLoaded = false;
  try { houseVariant = localStorage.getItem("ew_house_variant") || "f"; housePaused = localStorage.getItem("ew_house_paused") === "1"; } catch (e) { /* privat läge */ }
  if (!["e", "f"].includes(houseVariant)) houseVariant = "f";
  const HOUSE_VARIANTS = [["e", "E Energibalans"], ["f", "F Raka ledningar"]];
  function saveHousePref() {
    try { localStorage.setItem("ew_house_variant", houseVariant); localStorage.setItem("ew_house_paused", housePaused ? "1" : "0"); } catch (e) { /* */ }
    if (typeof api === "function") api("api/ui-prefs", { method: "POST", body: JSON.stringify({ house_variant: houseVariant, house_paused: housePaused }) }).catch(() => {});
  }
  async function loadHousePref() {
    if (housePrefLoaded || typeof api !== "function") return;
    housePrefLoaded = true;
    try {
      const p = await withTimeout(ok(api("api/ui-prefs")), 8000);
      if (!p) { housePrefLoaded = false; return; }   // timeout: försök igen nästa gång, localStorage gäller så länge
      if (p && ["e", "f"].includes(p.house_variant)) houseVariant = p.house_variant;
      else if (p && p.house_variant) houseVariant = "f";
      if (p && typeof p.house_paused === "boolean") housePaused = p.house_paused;
      if (p && Array.isArray(p.oversikt_order)) {
        oversiktOrder = cleanBlockOrder(p.oversikt_order);
        oversiktHidden = cleanBlockHidden(p.oversikt_hidden);
        try { localStorage.setItem("ew_wd2_oversikt", JSON.stringify({ order: oversiktOrder, hidden: oversiktHidden })); } catch (e) { /* */ }
      }
    } catch (e) { /* localStorage-värdet gäller */ }
  }
  function houseSvg(flow, d) {
    const nodes = (flow && flow.nodes) || [];
    const by = (k) => nodes.find((n) => n.key === k);
    const cars = nodes.filter((n) => String(n.key).startsWith("ev_"));
    const sol = by("sol"), nat = by("nat"), hus = by("hus"), pump = by("varmepump"), hw = by("varmvatten"),
      spa = by("spabad"), bat = by("batteri");
    const fw = (w) => (w == null ? "–" : Math.abs(w) >= 1000 ? N(Math.abs(w) / 1000, 1) + " kW" : Math.round(Math.abs(w)) + " W");
    const short = (t, n) => { t = String(t || ""); return t.length > n ? t.slice(0, n - 1) + "…" : t; };
    const reduced = (() => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } })();
    const animate = !housePaused && !reduced;
    let uid = 0;
    const pg = (n) => (n && n.page ? ` data-page="${E(n.page)}"` : "");
    // #901: förbrukningen under taket, och nät/sol/batteri var för sig så en urladdning
    // inte ser ut som att samma watt köps från nätet. Delarna är nodernas egna texter.
    const balanceBits = [];
    if (nat && nat.w != null && Math.abs(nat.w) > 50 && nat.detail && nat.detail !== "–") balanceBits.push(nat.detail);
    if (sol && sol.w != null && sol.w > 50 && sol.detail && sol.detail !== "–") balanceBits.push("Sol " + sol.detail);
    else if (hus && String(hus.detail || "").indexOf("sol okänd") >= 0) balanceBits.push("sol okänd");
    if (bat && bat.w != null && Math.abs(bat.w) > 30 && bat.detail) balanceBits.push(bat.detail);
    const balance = `<div class="w2-balance"><b>Hemmet ${hus && hus.w != null ? fw(hus.w) : "–"}</b>${balanceBits.length ? `<span>${E(balanceBits.join(" · "))}</span>` : ""}</div>`;
    // E/F/G (Emil 2026-12-18): samma flödesnoder, uppdelade i in/ut/vilar.
    // Batteri som laddar ur och sol/nätköp är in; billaddning, pump, varmvatten,
    // spa, batteriladdning och försäljning är ut. "Övrigt hus" är resten av
    // hemmets förbrukning som inte mäts separat (aldrig negativ, aldrig påhittad
    // när hemmets total är okänd).
    const isMobile = document.documentElement.classList.contains("w2m");
    const kwOf = (n) => Math.abs((n && n.w) || 0) / 1000;
    const socOf = (n) => { const m = String((n && n.detail) || "").match(/(\d+)\s*%/); return m ? m[1] + " %" : null; };
    const ins = [], outs = [], resting = [];
    if (sol && sol.w != null && sol.w > 50) ins.push({ n: sol, label: "Sol", kw: kwOf(sol), cls: "solar", sub: fw(sol.w) });
    else if (sol) resting.push("Sol (" + (sol.w == null ? "okänd" : fw(sol.w)) + ")");
    if (nat && nat.w != null && nat.w > 50) ins.push({ n: nat, label: "Elnät", kw: kwOf(nat), cls: "grid", sub: "köper " + fw(nat.w), subG: "köper" });
    else if (nat && nat.w != null && nat.w < -50) outs.push({ n: nat, label: "Elnät", kw: kwOf(nat), cls: "sell", sub: "säljer " + fw(nat.w), subG: "säljer" });
    else if (nat) resting.push(nat.w == null ? "Elnät (okänt)" : "Elnät (vilar)");
    if (bat && bat.w != null && bat.w < -30) ins.push({ n: bat, label: "Batteri", kw: kwOf(bat), cls: "bat", sub: "ger " + fw(bat.w) + (socOf(bat) ? " · " + socOf(bat) : ""), subG: socOf(bat) ? socOf(bat) + " kvar" : "ger" });
    else if (bat && bat.w != null && bat.w > 30) outs.push({ n: bat, label: "Batteri", kw: kwOf(bat), cls: "bat", sub: "laddar " + fw(bat.w) + (socOf(bat) ? " · " + socOf(bat) : ""), subG: "laddar" + (socOf(bat) ? " · " + socOf(bat) : "") });
    else if (bat) resting.push("Batteri (vilar" + (socOf(bat) ? " · " + socOf(bat) : "") + ")");
    const loadSubG = (n) => n === pump ? "värmer" : n === hw ? (short(String(n.detail || ""), 18) || "värms")
      : n === spa ? short(String(n.detail || ""), 18) : socOf(n) ? socOf(n) + " laddat" : "laddar";
    [...cars, pump, hw, spa].filter(Boolean).forEach((n) => {
      if (n.w != null && n.w > 50) outs.push({ n, label: n.label, kw: kwOf(n), cls: "load", sub: fw(n.w) + (socOf(n) ? " · " + socOf(n) : n === pump ? " · värmer" : ""), subG: loadSubG(n) });
      else resting.push(n.label + " (" + short(String(n.detail || "vilar"), 22) + ")");
    });
    const knownOutKw = outs.filter((x) => x.cls === "load").reduce((a, x) => a + x.kw, 0);
    const otherKw = hus && hus.w != null ? Math.max(0, hus.w / 1000 - knownOutKw) : 0;
    if (otherKw > 0.05) outs.push({ n: null, label: "Övrigt hus", kw: otherKw, cls: "load", sub: N(otherKw, 1) + " kW", subG: "det som inte mäts separat" });
    const totalInKw = ins.reduce((a, x) => a + x.kw, 0), totalOutKw = outs.reduce((a, x) => a + x.kw, 0);
    const totalKw = Math.max(totalInKw, totalOutKw, hus && hus.w != null ? hus.w / 1000 : 0, 0.1);
    ins.forEach((x) => { if (!x.subG) x.subG = Math.round(x.kw / totalKw * 100) + " % av allt"; });
    const restingHtml = resting.length ? "<span>Vilar:</span> " + resting.map((r) => `<span>${E(r)}</span>`).join(" · ") : "";
    // Prickar längs en godtycklig bana (E-bandens mittlinje), fart efter kW.
    const flowPath = (dpath, kw, cls) => {
      const id = "hf" + (++uid), dur = Math.max(0.9, 4.2 - kw * 0.4).toFixed(2), cnt = kw > 3 ? 3 : 2;
      let dots = "";
      if (animate) for (let j = 0; j < cnt; j++)
        dots += `<circle class="flowdot ${cls === "solar" ? "sun" : cls === "sell" ? "sell" : ""}" r="${(3 + Math.min(2, kw / 3)).toFixed(1)}"><animateMotion dur="${dur}s" begin="${(-j * dur / cnt).toFixed(2)}s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear"><mpath href="#${id}"/></animateMotion></circle>`;
      return `<path id="${id}" d="${dpath}" fill="none" stroke="none"/>${dots}`;
    };
    // Rak ledning med rörliga streck i flödesriktning (F); tjocklek efter kW,
    // oanvänd ledning ritas inte alls.
    const wire = (pts, kw, cls) => {
      const dpath = "M" + pts.map((p) => p.join(" ")).join(" L");
      const wdt = Math.min(9, 3 + kw * 1.4).toFixed(1);
      const dur = Math.max(0.7, 2.2 - kw * 0.25).toFixed(2);
      return `<path class="wirebase ${cls}" d="${dpath}" stroke-width="${wdt}"/>`
        + (animate ? `<path class="w2-mv ${cls}" d="${dpath}" style="animation-duration:${dur}s"/>` : "");
    };
    // Mobil toppbar A (Emil 2026-12-18): ingen G-knapp på mobil — G väljs
    // automatiskt, knappen gjorde ingenting. Bara en liten Pausa i huskortets hörn.
    const choice = isMobile
      ? `<button type="button" class="w2-housepause" data-house-pause aria-pressed="${housePaused}">${housePaused ? "▶ Starta" : "⏸ Pausa"}</button>`
      : `<div class="w2-housechoice" role="group" aria-label="Välj husbild"><span class="lbl">Husbild:</span>`
        + HOUSE_VARIANTS.map(([v, t]) => `<button type="button" data-house-variant="${v}" class="${houseVariant === v ? "on" : ""}" aria-pressed="${houseVariant === v}" aria-label="${t}" title="${t}"><span class="vlet">${v.toUpperCase()}</span><span class="vname"> ${t.slice(2)}</span></button>`).join("")
        + `<button type="button" data-house-pause aria-pressed="${housePaused}">${housePaused ? "▶ Starta" : "⏸ Pausa"}</button></div>`;
    const chips = nodes.filter((n) => n.key !== "hus").map((n) => `<span class="w2-chip${n.active ? " on" : ""}"><b>${E(n.label)}</b> ${E(n.detail || "–")}</span>`).join("");
    if (isMobile) {
      // G Mobil: in och ut som stapellista. Stapeln är andelen av hemmets effekt,
      // strecken rör sig in mot hemmet eller ut från det. 360 px utan sidscroll.
      const grow = (x, dir) => {
        const pct = Math.max(4, Math.min(100, x.kw / totalKw * 100));
        const dur = Math.max(0.7, 2.2 - x.kw * 0.25).toFixed(2);
        return `<div class="w2-grow"><div class="w2-ghead"><span class="w2-gname">${E(short(x.label, 22))}</span><span class="w2-gkw ${x.cls}">${N(x.kw, 1)} kW</span></div>`
          + `<div class="w2-gbarline"><div class="w2-gtrack"><svg width="${pct.toFixed(0)}%" height="12" viewBox="0 0 100 12" preserveAspectRatio="none" aria-hidden="true"><rect class="w2-gfill ${x.cls}" width="100" height="12" rx="6"/><line class="w2-mv ${x.cls} ${dir}${animate ? "" : " still"}" x1="0" y1="6" x2="100" y2="6" vector-effect="non-scaling-stroke" style="animation-duration:${dur}s"/></svg></div>`
          + `<span class="w2-gsub">${E(x.subG || "")}</span></div></div>`;
      };
      const byKw = (a, b) => b.kw - a.kw;
      const totalKnown = hus && hus.w != null ? hus.w / 1000 : (Math.max(totalInKw, totalOutKw) > 0 ? Math.max(totalInKw, totalOutKw) : null);
      const g = !nodes.length ? `<div class="w2-g" data-house-variant="g"><div class="w2-gnote">Ingen flödesdata just nu.</div></div>` : `<div class="w2-g" data-house-variant="g" role="img" aria-label="Husets energiflöde, mobilvariant G: ${E(ins.map((x) => (window.I18N ? I18N.tr(x.label) : x.label) + " " + N(x.kw, 1) + " kW " + (window.I18N ? I18N.tr("in") : "in")).join(", "))}; ${E(outs.map((x) => (window.I18N ? I18N.tr(x.label) : x.label) + " " + N(x.kw, 1) + " kW " + (window.I18N ? I18N.tr("ut") : "ut")).join(", "))}">`
        + `<div class="w2-gtotal"><b>${totalKnown == null ? "–" : N(totalKnown, 1) + " kW"}</b><span>använder hemmet${d && d.indoor_temp != null ? " · inne " + N(d.indoor_temp, 1) + " °C" : ""}</span></div>`
        + (ins.length ? `<div class="w2-gsec">Kommer in</div>` + [...ins].sort(byKw).map((x) => grow(x, "in")).join("") : "")
        + (outs.length ? `<div class="w2-gsec">Går till</div>` + [...outs].sort(byKw).map((x) => grow(x, "out")).join("") : "")
        + (restingHtml ? `<div class="w2-grest">${restingHtml}</div>` : "")
        + `<div class="w2-gnote">Stapeln är andelen av hemmets effekt. Strecken rör sig in mot hemmet eller ut från det.</div></div>`;
      return `<div class="w2-housewrap w2-gwrap">${choice}${g}</div>`;
    }
    let W = 696; const stackN = cars.length + (spa ? 1 : 0); let H = 360;
    let s = "";
    if (houseVariant === "e") {
      // E Energibalans: bandbredd = kW. In vänster, Hemmet mitten, ut höger;
      // prickarna går åt elens håll, vilande enheter listas under.
      W = 696;
      const scale = Math.min(22, 320 / totalKw);
      const pitch = (x) => Math.max(42, x.kw * scale + 14);
      const leftH = ins.reduce((a, x) => a + pitch(x), 0), rightH = outs.reduce((a, x) => a + pitch(x), 0);
      const contentH = Math.max(leftH, rightH, 140), top = 54;
      H = top + contentH + 74;
      const centerH = Math.max(24, totalKw * scale), centerY = top + (contentH - centerH) / 2;
      let segY = centerY;
      const inSeg = ins.map((x) => { const h = Math.max(4, x.kw * scale), y = segY + h / 2; segY += h; return y; });
      segY = centerY;
      const outSeg = outs.map((x) => { const h = Math.max(4, x.kw * scale), y = segY + h / 2; segY += h; return y; });
      let rowY = top + (contentH - leftH) / 2;
      ins.forEach((x, i) => {
        const p = pitch(x), cy = rowY + p / 2, bh = Math.max(8, x.kw * scale);
        const dpath = `M150 ${cy} C250 ${cy} 250 ${inSeg[i]} 330 ${inSeg[i]}`;
        s += `<path class="band ${x.cls}" d="${dpath}" stroke-width="${bh.toFixed(0)}"/>` + flowPath(dpath, x.kw, x.cls)
          + `<g class="n"${x.n ? pg(x.n) : ""}><rect class="bandnode ${x.cls}" x="142" y="${(cy - bh / 2).toFixed(0)}" width="8" height="${bh.toFixed(0)}" rx="2"/>`
          + `<text class="th" x="130" y="${(cy - 2).toFixed(0)}" text-anchor="end">${E(short(x.label, 16))}</text><text class="ts" x="130" y="${(cy + 16).toFixed(0)}" text-anchor="end">${E(x.sub)}</text></g>`;
        rowY += p;
      });
      rowY = top + (contentH - rightH) / 2;
      outs.forEach((x, i) => {
        const p = pitch(x), cy = rowY + p / 2, bh = Math.max(8, x.kw * scale);
        const dpath = `M366 ${outSeg[i]} C450 ${outSeg[i]} 450 ${cy} 546 ${cy}`;
        s += `<path class="band ${x.cls}" d="${dpath}" stroke-width="${bh.toFixed(0)}"/>` + flowPath(dpath, x.kw, x.cls)
          + `<g class="n"${x.n ? pg(x.n) : ""}><rect class="bandnode ${x.cls}" x="546" y="${(cy - bh / 2).toFixed(0)}" width="8" height="${bh.toFixed(0)}" rx="2"/>`
          + `<text class="th" x="566" y="${(cy - 2).toFixed(0)}">${E(short(x.label, 16))}</text><text class="ts" x="566" y="${(cy + 16).toFixed(0)}">${E(x.sub)}</text></g>`;
        rowY += p;
      });
      s += `<rect class="bandcenter" x="330" y="${centerY.toFixed(0)}" width="36" height="${centerH.toFixed(0)}" rx="6"/>`
        + `<text class="th" x="348" y="${(centerY - 14).toFixed(0)}" text-anchor="middle">Hemmet</text>`
        + `<text class="ts" x="348" y="${(centerY + centerH + 22).toFixed(0)}" text-anchor="middle">${hus && hus.w != null ? fw(hus.w) : N(totalKw, 1) + " kW"}</text>`;
      if (resting.length) s += `<line class="st" x1="0" y1="${H - 44}" x2="696" y2="${H - 44}" opacity=".6"/><text class="ts" x="0" y="${H - 20}"><tspan>Vilar:</tspan> ${resting.map((r) => `<tspan>${E(r)}</tspan>`).join(" · ")}</text>`;
    } else if (houseVariant === "f") {
      // F Hus med raka ledningar: allt via elcentralen, ledningar korsar aldrig
      // text, oanvända ledningar är borta, tjockleken följer effekten.
      W = 696; H = Math.max(400, 132 + Math.max(1, stackN) * 62 + 44);
      const solOn = sol && sol.w != null && sol.w > 50;
      s += `<circle cx="330" cy="28" r="11" class="${solOn ? "sunfill" : "fillm"}"/><text class="th" x="350" y="33">Sol ${sol && sol.w != null ? fw(sol.w) : "okänd"}</text>`;
      s += `<path class="roofline" d="M170 130L330 48L490 130"/><path class="${solOn ? "panelon" : "paneloff"}" d="M200 115L300 64L300 88L216 131Z"/>`
        + `<rect class="wall" x="190" y="130" width="280" height="230"/><line class="st" x1="20" y1="360" x2="676" y2="360" opacity=".6"/>`;
      if (nat) s += `<path class="st" d="M62 360L78 150M98 360L82 150M60 162H100M64 190H96"/><text class="th" x="80" y="122" text-anchor="middle">Elnät</text><text class="ts" x="80" y="140" text-anchor="middle">${nat.w != null && nat.w < -50 ? "säljer " + fw(nat.w) : nat.w != null && nat.w > 50 ? "köper " + fw(nat.w) : "vilar"}</text>`;
      // Ledningar först (under rutorna), i flödesriktning.
      if (solOn) s += wire([[258, 118], [258, 160], [330, 160], [330, 226]], kwOf(sol), "solar");
      if (nat && nat.w != null && nat.w > 50) s += wire([[100, 162], [150, 162], [150, 245], [312, 245]], kwOf(nat), "grid");
      if (nat && nat.w != null && nat.w < -50) s += wire([[312, 245], [150, 245], [150, 162], [100, 162]], kwOf(nat), "sell");
      if (bat && bat.w != null && bat.w < -30) s += wire([[292, 197], [318, 197], [318, 226]], kwOf(bat), "bat");
      if (bat && bat.w != null && bat.w > 30) s += wire([[318, 226], [318, 197], [292, 197]], kwOf(bat), "bat");
      if (pump && pump.w != null && pump.w > 50) s += wire([[318, 264], [318, 301], [292, 301]], kwOf(pump), "load");
      if (otherKw > 0.05) s += wire([[342, 264], [342, 301], [368, 301]], otherKw, "load");
      if (hw && hw.w != null && hw.w > 50) s += wire([[342, 226], [342, 185], [368, 185]], kwOf(hw), "load");
      const sideBoxes = [...cars, ...(spa ? [spa] : [])];
      sideBoxes.forEach((n, i) => {
        const y = 157 + i * 62;
        if (n.w != null && n.w > 50) s += wire([[348, 245], [510, 245], [510, y], [540, y]], kwOf(n), "load");
      });
      s += `<rect class="bandcenter" x="312" y="226" width="36" height="38" rx="6"/>`;
      const room = (n, x, y, title, sub) => n || title === "Övrigt"
        ? `<g class="n"${n ? pg(n) : ""}><rect class="box${n && n.active ? " on" : ""}" x="${x}" y="${y}" width="96" height="42" rx="8"/><text class="tm" x="${x + 48}" y="${y + 18}" text-anchor="middle">${E(short(title, 13))}</text><text class="tn" x="${x + 48}" y="${y + 34}" text-anchor="middle">${E(short(sub, 16))}</text></g>` : "";
      s += room(bat, 196, 176, "Batteri", bat && bat.w != null && bat.w < -30 ? "ger " + N(kwOf(bat), 1) + (socOf(bat) ? " · " + socOf(bat) : "") : bat && bat.w != null && bat.w > 30 ? "laddar " + N(kwOf(bat), 1) + (socOf(bat) ? " · " + socOf(bat) : "") : "vilar" + (socOf(bat) ? " · " + socOf(bat) : ""));
      s += room(hw, 368, 164, "Varmvatten", hw ? short(String(hw.detail || "klart"), 16) : "");
      s += room(pump, 196, 280, "Värmepump", pump && pump.w != null && pump.w > 50 ? fw(pump.w) : "vilar");
      s += room(null, 368, 280, "Övrigt", hus && hus.w != null ? N(otherKw, 1) + " kW" : "–");
      sideBoxes.forEach((n, i) => {
        const y = 132 + i * 62, isSpa = n === spa;
        s += `<g class="n"${pg(n)}><rect class="box${n.active ? " on" : ""}" x="540" y="${y}" width="120" height="50" rx="${isSpa ? 22 : 10}"/>`
          + `<text class="tm" x="600" y="${y + 21}" text-anchor="middle">${E(short(n.label, 16))}</text>`
          + `<text class="tn" x="600" y="${y + 39}" text-anchor="middle">${E(n.w != null && n.w > 50 ? fw(n.w) + (socOf(n) ? " · " + socOf(n) : "") : short(String(n.detail || "vilar"), 20))}</text></g>`;
      });
      s += `<text class="th" x="330" y="${H - 12}" text-anchor="middle">Hemmet ${hus && hus.w != null ? fw(hus.w) : "–"}${d && d.indoor_temp != null ? " · inne " + N(d.indoor_temp, 1) + " °C" : ""}</text>`;
    }
    return `<div class="w2-housewrap w2-ef"><svg class="w2-house" data-house-variant="${houseVariant}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Husets energiflöde, variant ${houseVariant.toUpperCase()}">${s}</svg>${balance}${choice}<div class="w2-chips">${chips}</div></div>`;
  }

  function bindHouse() {
    const root = $("w2house");
    if (!root) return;
    root.querySelectorAll(".n[data-page]").forEach((g) => (g.onclick = () => {
      const p = g.dataset.page;
      if (p && p !== "oversikt" && typeof PAGES !== "undefined" && PAGES.some((x) => x.id === p)) openPage(p);
    }));
    const rerender = async () => {
      const f = await ok(api("api/flow"));
      const ov = await ok(api("api/overview"));
      if (f && f.ok && $("w2house")) { $("w2house").innerHTML = houseSvg(f, ov || {}); bindHouse(); }
    };
    root.querySelectorAll("button[data-house-variant]").forEach((b) => (b.onclick = () => { houseVariant = b.dataset.houseVariant; saveHousePref(); rerender(); }));
    root.querySelectorAll("[data-house-pause]").forEach((b) => (b.onclick = () => { housePaused = !housePaused; saveHousePref(); rerender(); }));
    // Dator <-> mobil: G-listan på mobil, vald E/F på dator, direkt vid växling.
    if (!bindHouse._resizeBound) {
      bindHouse._resizeBound = true;
      let wasMobile = document.documentElement.classList.contains("w2m");
      window.addEventListener("resize", () => {
        const nowMobile = document.documentElement.classList.contains("w2m");
        if (nowMobile !== wasMobile) { wasMobile = nowMobile; if ($("w2house")) rerender(); }
      });
    }
  }

  // ---------- Kurvlabb ----------
  let klDay = 0;
  const KL = { price: ["Elpris", "#D97706"], indoor: ["Rumstemp", "#1E7A4C"], target: ["Börvärde", "#0F4C81"], outdoor: ["Utetemp", "#1D6FB8"] };
  let klOn = { price: true, indoor: true, target: true, outdoor: true };
  let klChart = null;

  async function renderKurvlabb() {
    const main = $("main");
    main.innerHTML = `<div class="placeholder">Laddar…</div>`;
    let c, cons, cap, jour;
    try {
      [c, cons, cap, jour] = await Promise.all([api("api/curves?day=" + klDay), ok(api("api/consumption")), ok(api("api/capacity-tariff")), ok(api("api/control-journal?back=0"))]);
    } catch (e) { main.innerHTML = `<div class="placeholder">${E(e.message)}</div>`; return; }
    if (currentPage !== "kurvlabb") return;
    const hrs = c.hours || [];
    const dayName = klDay === 0 ? "Idag" : klDay === -1 ? "Igår" : klDay === 1 ? "Imorgon" : c.date;
    main.innerHTML = `
      <div class="kl-head"><div><div style="font-size:1.25rem;font-weight:750">Kurvlabb</div><div class="note">Elpris, inomhustemperatur och styrningens börvärde i samma bild – så syns varför huset gör som det gör.</div></div>
        <div class="kl-days">${[["‹", Math.max(-7, klDay - 1)], ["Igår", -1], ["Idag", 0], ["Imorgon", 1], ["›", Math.min(1, klDay + 1)]].map(([l, v]) => `<button data-d="${v}" class="${l.length > 1 && v === klDay ? "on" : ""}">${l}</button>`).join("")}</div></div>
      <div class="card"><div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px">${Object.entries(KL).map(([k, [n, col]]) => `<button class="kl-tog ${klOn[k] ? "on" : ""}" data-k="${k}"><i style="background:${col}"></i>${n}</button>`).join("")}</div>
        <div class="note" style="margin-bottom:4px">${E(dayName)} · ${E(c.date)}</div>
        ${hrs.length ? `<div id="klchart" class="kl-chart"></div>` : `<div class="placeholder">Ingen data för den dagen.</div>`}</div>
      <div class="kl-grid" id="klgrid"></div>`;
    main.querySelectorAll(".kl-days button").forEach((b) => (b.onclick = () => { klDay = Number(b.dataset.d); renderKurvlabb(); }));
    main.querySelectorAll(".kl-tog").forEach((b) => (b.onclick = () => { klOn[b.dataset.k] = !klOn[b.dataset.k]; renderKurvlabb(); }));
    if (hrs.length && window.echarts) drawCurves(hrs);
    $("klgrid").innerHTML = insightCard(hrs) + loadCard(cons) + strategyCard(cons, cap) + deviceTable(jour);
  }

  function drawCurves(hrs) {
    const el = $("klchart");
    const cs = getComputedStyle(document.documentElement);
    const mut = cs.getPropertyValue("--mut").trim() || "#8e9bb5", line = "rgba(148,163,184,.16)";
    const xs = hrs.map((h) => h.t.slice(11, 13) + ":00");
    const ser = [];
    if (klOn.price) ser.push({ name: "Elpris", type: "line", step: "end", yAxisIndex: 1, data: hrs.map((h) => h.price), symbol: "none", lineStyle: { color: KL.price[1], width: 2 }, areaStyle: { color: "rgba(251,191,36,.10)" } });
    if (klOn.indoor) ser.push({ name: "Rumstemp", type: "line", smooth: true, data: hrs.map((h) => h.indoor), symbol: "none", lineStyle: { color: KL.indoor[1], width: 2.5 } });
    if (klOn.target) ser.push({ name: "Börvärde", type: "line", step: "end", data: hrs.map((h) => h.target), symbol: "none", lineStyle: { color: KL.target[1], width: 2, type: "dashed" } });
    if (klOn.outdoor) {
      ser.push({ name: "Utetemp", type: "line", smooth: true, data: hrs.map((h) => h.outdoor), symbol: "none", lineStyle: { color: KL.outdoor[1], width: 2 } });
      if (hrs.some((h) => h.outdoor_forecast != null && h.outdoor == null)) ser.push({ name: "Utetemp (prognos)", type: "line", smooth: true, data: hrs.map((h) => (h.outdoor == null ? h.outdoor_forecast : null)), symbol: "none", lineStyle: { color: KL.outdoor[1], width: 2, type: "dotted" } });
    }
    if (klChart) klChart.dispose();
    klChart = echarts.init(el, null, { renderer: "svg" });
    klChart.setOption({
      grid: { left: 40, right: 48, top: 14, bottom: 28 }, tooltip: { trigger: "axis" },
      xAxis: { type: "category", data: xs, axisLabel: { color: mut, interval: 2 }, axisLine: { lineStyle: { color: line } } },
      yAxis: [{ type: "value", name: "°C", scale: true, nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { lineStyle: { color: line } } },
              { type: "value", name: (typeof moneyUnit === "function" ? moneyUnit() : "kr") + "/kWh", nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { show: false } }],
      series: ser,
    });
    new ResizeObserver(() => klChart && klChart.resize()).observe(el);
  }

  function insightCard(hrs) {
    const out = [];
    const pr = hrs.filter((h) => h.price != null);
    if (pr.length) {
      const cheap = pr.reduce((a, b) => (b.price < a.price ? b : a)), dear = pr.reduce((a, b) => (b.price > a.price ? b : a));
      out.push(`<div class="kl-ins">Billigaste timmen ${E(cheap.t.slice(11, 16))} (${N(cheap.price, 2)} ${typeof moneyUnit === "function" ? moneyUnit() : "kr"}/kWh), dyraste ${E(dear.t.slice(11, 16))} (${N(dear.price, 2)} ${typeof moneyUnit === "function" ? moneyUnit() : "kr"}/kWh).</div>`);
    }
    const ep = hrs.filter((h) => h.elpatron_pct != null && h.elpatron_pct > 0).length;
    const hasPump = hrs.some((h) => h.compressor != null);
    if (hasPump) out.push(`<div class="kl-ins ${ep ? "warn" : "good"}">${ep ? "Elpatron/tillsatsvärme var på under " + ep + " timmar." : "Ingen tillsatsvärme (elpatron) användes."}</div>`);
    const ind = hrs.filter((h) => h.indoor != null), tg = hrs.filter((h) => h.indoor != null && h.target != null);
    if (tg.length) {
      const dev = Math.max(...tg.map((h) => Math.abs(h.indoor - h.target)));
      out.push(`<div class="kl-ins ${dev > 1.5 ? "warn" : "good"}">Störst avvikelse från börvärdet: ${N(dev, 1)} °C.${dev <= 1.5 ? " Komforten hölls." : ""}</div>`);
    } else if (ind.length) out.push(`<div class="kl-ins">Rumstemp ${N(Math.min(...ind.map((h) => h.indoor)), 1)}–${N(Math.max(...ind.map((h) => h.indoor)), 1)} °C.</div>`);
    const run = hrs.filter((h) => h.compressor != null);
    if (run.length) out.push(`<div class="kl-ins">Kompressorn gick ungefär ${N(run.reduce((a, h) => a + h.compressor, 0), 0)} av ${run.length} timmar.</div>`);
    return `<div class="card"><h2>Insikter</h2>${out.join("") || '<div class="note">Inget att visa för dagen än.</div>'}</div>`;
  }

  function loadCard(cons) {
    const b = cons && cons.ok && cons.breakdown;
    if (!b) return `<div class="card"><h2>Vad drar effekt just nu?</h2><div class="note">Ingen uppdelning tillgänglig.</div></div>`;
    const rows = [["Värmepump", b.pump_w], ["Elbil", b.ev_w], ["Spabad", b.spa_w], ["Övrigt i huset", b.unexplained_w]].filter((r) => r[1] != null);
    const tot = Math.max(1, b.total_w || rows.reduce((a, r) => a + Math.max(0, r[1]), 0));
    return `<div class="card"><h2>Vad drar effekt just nu?</h2>${rows.map((r) => `<div class="kl-row"><span>${r[0]}</span><b>${N(Math.max(0, r[1]) / 1000, 1)} kW <span class="note">(${N(Math.max(0, r[1]) / tot * 100, 0)} %)</span></b></div>`).join("")}<div class="kl-row"><span>Totalt</span><b>${N(tot / 1000, 1)} kW</b></div></div>`;
  }

  function strategyCard(cons, cap) {
    const fuse = cons && cons.ok ? cons.fuse_size_a : null;
    const ph = cons && cons.ok ? [["L1", cons.phase_a_l1 ?? cons.avg_w_l1], ["L2", cons.phase_a_l2 ?? cons.avg_w_l2], ["L3", cons.phase_a_l3 ?? cons.avg_w_l3]] : []; // ampere, inte watt
    const phases = fuse ? ph.filter((p) => p[1] != null).map((p) => `<div class="kl-phase"><div class="t"><span>${p[0]}</span><span>${N(p[1], 0)} A / ${N(fuse, 0)} A</span></div><div class="w2-bar"><i style="width:${Math.min(100, p[1] / fuse * 100)}%;${p[1] / fuse > 0.85 ? "background:var(--warn)" : ""}"></i></div></div>`).join("") : "";
    const guard = cons && cons.ok ? `<div class="kl-row"><span>Effektvakt</span><b>${cons.peak_shaving_active ? "Stryper just nu" : "Inte aktiv"}</b></div>` : "";
    let tariff = "";
    if (cap && cap.ok) {
      const top = (cap.status && cap.status.top_days) || [];
      tariff = `<div class="kl-row"><span>Effektavgift</span><b>${cap.enabled ? "På" : "Av"}</b></div>` +
        (cap.target_kw != null ? `<div class="kl-row"><span>Mål för effekttopp</span><b>${N(cap.target_kw, 1)} kW</b></div>` : "") +
        (top.length ? `<div class="kl-row"><span>Månadens högsta timmar</span><b>${top.map((t) => N(t[1], 1)).join(" · ")} kW</b></div>` : "");
    }
    return `<div class="card"><h2>Strategi och effekttak</h2>${guard}${tariff}${phases}<div class="note" style="margin-top:10px">Ordning vid effektbrist: spabad, elbilar och batteri stryps först; värmepumpen skyddas. Inställningar finns under Inställningar.</div></div>`;
  }

  function deviceTable(jour) {
    const devs = (jour && jour.devices) || [];
    return `<div class="card"><h2>Enheter idag</h2>${devs.length ? devs.map((x) => {
      const cls = x.pct == null ? "na" : x.pct >= 95 ? "ok" : x.pct >= 80 ? "warn" : "bad";
      return `<div class="kl-row"><span>${E(x.device)}</span><span class="pill ${cls}">${x.pct == null ? "Ingen styrning" : (x.pct >= 95 ? "Följer " : "Avviker ") + x.pct + " %"}</span></div>`;
    }).join("") : '<div class="note">Ingen styrning loggad ännu idag.</div>'}</div>`;
  }

  // klick utanför stänger sheet; hashchange fungerar via classic handler -> openPage
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });
})();
