/* wd2 – parallellt skal. Laddas EFTER klassiska app.js: alla sidor, inloggning, inställningar m.m. är samma kod
   som i /wd/. Här byts bara menyn (linjeikoner + bottenmeny på mobil), Översikt får ett kortare huvud med KPI och hus,
   och sidan Kurvlabb läggs till. /wd/ påverkas inte alls. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const E = (s) => (typeof esc === "function" ? esc(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const N = (v, d) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString("sv-SE", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }));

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
  window.renderSidebar = function () {
    const pages = allPages();
    const groups = navGroups(pages);
    const head = groups.length > 1;
    const nav = $("sidebar");
    nav.innerHTML = groups.map((g) => (head ? `<div class="navgroup">${E(g.name)}</div>` : "") + g.pages.map((p) => navItem(p, currentPage)).join("")).join("")
      + `<div class="sub"><a class="w2-sub-mobile" href="mobile/">${ico("phone")}<span>Mobilappen</span></a>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-themebtn">${ico("moon")}<span>Växla tema</span></button>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-logoutbtn">${ico("out")}<span>Logga ut</span></button>`
      + `<a href="./">${ico("back")}<span>Klassisk vy (wd)</span></a>`
      + `<a href="${typeof SPONSOR_URL !== "undefined" ? SPONSOR_URL : "https://github.com/sponsors/murre87"}" target="_blank" rel="noopener"><span>Sponsra EnergyWizard</span></a></div>`;
    nav.querySelectorAll(".navitem[data-page]").forEach((b) => (b.onclick = () => openPage(b.dataset.page)));
    const wt = $("w2-themebtn"); if (wt) wt.onclick = () => toggleTheme();
    const wl = $("w2-logoutbtn"); if (wl) wl.onclick = () => $("logoutbtn").click();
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
    $("bnav").innerHTML = items.map((b) => `<button data-b="${b.id}" class="${b.ids.includes(currentPage) ? "on" : ""}">${ico(b.icon)}<span>${b.name}</span></button>`).join("");
    $("bnav").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
      const b = BNAV.find((x) => x.id === btn.dataset.b);
      closeSheet();
      if (b.id === "oversikt") return openPage(has("oversikt") ? "oversikt" : b.ids.find(has));
      if (b.id === "mer") { $("sidebar").classList.toggle("open"); $("sidebarbackdrop").classList.toggle("open"); return; }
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

  // ---------- Tema ----------
  function applyTheme(t) {
    if (t) document.documentElement.setAttribute("data-theme", t); else document.documentElement.removeAttribute("data-theme");
    const dark = (t || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark")) === "dark";
    $("themebtn").innerHTML = ico(dark ? "sun" : "moon");
  }
  let theme = null; try { theme = localStorage.getItem("ew_wd2_theme"); } catch (e) { /* privat läge */ }
  applyTheme(theme);
  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    theme = cur === "dark" ? "light" : "dark";
    try { localStorage.setItem("ew_wd2_theme", theme); } catch (e) { /* */ }
    applyTheme(theme);
  }
  $("themebtn").onclick = toggleTheme;
  $("logoutbtn").innerHTML = ico("out") + "<span>Logga ut</span>";
  $("logoutbtn").setAttribute("aria-label", "Logga ut");
  const mobA = document.querySelector('.topbar a[href="mobile/"]');
  if (mobA) mobA.setAttribute("aria-label", "Mobilappen");
  // Header A (mobil): titel + temperaturpill + en ⋯-knapp som öppnar Mer-menyn,
  // där mobilapp/tema/logga ut bor med textetiketter (se renderSidebar).
  const moreBtn = document.createElement("button");
  moreBtn.type = "button";
  moreBtn.id = "w2-morebtn";
  moreBtn.className = "icobtn w2-morebtn";
  moreBtn.setAttribute("aria-label", "Fler åtgärder");
  moreBtn.innerHTML = ico("more");
  moreBtn.onclick = () => { $("sidebar").classList.toggle("open"); $("sidebarbackdrop").classList.toggle("open"); };
  const topbar = document.querySelector(".topbar");
  if (topbar) topbar.appendChild(moreBtn);
  const hdrTemps = document.createElement("div");
  hdrTemps.id = "w2-temps";
  hdrTemps.className = "w2-hdr-temps";
  hdrTemps.hidden = true;
  if (topbar) {
    const mobLink = topbar.querySelector('a[href="mobile/"]');
    topbar.insertBefore(hdrTemps, mobLink || $("themebtn") || null);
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
  if (typeof api === "function") {
    api("api/overview").then(updateHeaderTemps).catch(() => {});
    setInterval(() => { api("api/overview").then(updateHeaderTemps).catch(() => {}); }, 60000);
  }

  // ---------- Översikt: kort rubrik + KPI + hus, klassiska korten under ----------
  const classicOversikt = window.renderOversikt;
  window.renderOversikt = async function () {
    await classicOversikt();
    try { await enhanceOversikt(); } catch (e) { /* klassiska vyn räcker */ }
  };

  const ok = (p) => p.catch(() => null);
  async function enhanceOversikt() {
    const main = $("main");
    const dh = main.querySelector(".dhead");
    if (!dh || currentPage !== "oversikt") return;
    await loadHousePref();
    const [d, sav, jour, cons, flow] = await Promise.all([ok(api("api/overview")), ok(api("api/savings")), ok(api("api/control-journal?back=0")), ok(api("api/consumption")), ok(api("api/flow"))]);
    if (!d || !d.ok || currentPage !== "oversikt") return;
    updateHeaderTemps(d);
    const unit = typeof moneyUnit === "function" ? moneyUnit() : "kr";
    const mode = d.mode === "CHEAP" ? ["cheap", "Billig el nu – huset laddar värme och elbil"] : d.mode === "EXPENSIVE" ? ["exp", "Dyr el nu – huset drar ner och använder lagrad värme"] : ["", "Normal drift"];
    const items = Array.isArray(d.decision_items) ? d.decision_items : [];
    const head = `<div class="card w2-status"><span class="w2-dot ${mode[0]}"></span><div style="min-width:0">
      <h1>${E(mode[1])}</h1>
      <div class="sub w2-sub-chips"><span>Spotpris ${N(d.price, 2)} ${unit}/kWh</span>${d.indoor_temp != null ? `<span>Inne ${N(d.indoor_temp, 1)} °C (mål ${N(d.indoor_target, 1)})</span>` : ""}${d.outdoor_temp != null ? `<span>Ute ${N(d.outdoor_temp, 1)} °C</span>` : ""}</div>
      ${d.decision || items.length ? `<details class="w2-why"><summary>Visa motorns motivering</summary><div class="body">${d.decision ? (typeof decisionHeadlineHtml === "function" ? decisionHeadlineHtml(d.decision) : E(d.decision)) : ""}${items.length ? `<ul>${items.map((i) => `<li>${E(typeof i === "string" ? i : i.text || i.title || JSON.stringify(i))}</li>`).join("")}</ul>` : ""}</div></details>` : ""}
    </div></div>`;
    const card = dh.closest(".card");
    const wrap = document.createElement("div");
    wrap.id = "w2top";
    wrap.innerHTML = head + kpiHtml(d, sav, jour, cons, unit) + `<div class="w2-two"><div class="card"><h2>Huset just nu</h2><div id="w2house">${flow && flow.ok ? houseSvg(flow, d) : `<div class="note">Ingen flödesdata just nu.</div>`}</div></div><div class="card"><h2>Följer enheterna planen idag?</h2>${deviceHtml(jour)}</div></div>`;
    if (card) { card.replaceWith(wrap); } else main.prepend(wrap);
    const savSlot = $("savingsslot");
    const kpisEl = wrap.querySelector(".w2-kpis");
    if (savSlot && kpisEl) {
      savSlot.style.marginBottom = "16px";
      kpisEl.insertAdjacentElement("afterend", savSlot);
      const numEl = savSlot.querySelector("#savnum");
      if (numEl && typeof renderOdometer === "function") renderOdometer(numEl, numEl.dataset.val, "savingsslot", true);
      const numEl2 = savSlot.querySelector("#savnum2");
      if (numEl2 && typeof renderOdometer === "function") renderOdometer(numEl2, numEl2.dataset.val, "savingsslot_total", true);
    }
    // Promo/nudge-banners (app, moln, mätare, innegivare) efter hus/följsamhet så de
    // inte begraver status+KPI på första skärmen. Larm/skuggläge/uppdatering stannar överst.
    const twoEl = wrap.querySelector(".w2-two");
    if (twoEl) ["androidpromoslot", "plannerslot", "meterslot", "indoorslot"].forEach((id) => {
      const s = $(id); if (s) twoEl.insertAdjacentElement("afterend", s);
    });
    const slot = $("w2top");
    slot.querySelectorAll("[data-rcpt]").forEach((b) => (b.onclick = () => {
      const r = $("rc-" + b.dataset.rcpt); if (r) r.hidden = !r.hidden;
    }));
    document.querySelectorAll(".card .dhead").forEach((x) => x.closest(".card") && x.closest(".card").remove());
    bindHouse();
    clearInterval(w2HouseTimer);
    w2HouseTimer = setInterval(async () => {
      if (!$("w2house") || currentPage !== "oversikt") { clearInterval(w2HouseTimer); return; }
      const f = await ok(api("api/flow"));
      if (f && f.ok && $("w2house")) { $("w2house").innerHTML = houseSvg(f, d); bindHouse(); }
    }, 15000);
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
      const ph = [cons.avg_w_l1, cons.avg_w_l2, cons.avg_w_l3].filter((x) => x != null);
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

  // ---------- Husbild #956: fyra varianter, användarens val direkt under bilden ----------
  // A Tvärsnitt (förvald/rekommenderas) · B Flödesschema · C Snett uppifrån · D Planritning.
  // Alla visar samtidigt det huset har: sol, elnät, värmepump, varmvatten, bil(ar), spabad, batteri.
  // Prickarna går åt elens håll; farten följer effekten (kW). Pausknapp + prefers-reduced-motion stoppar dem.
  // Valet sparas per användare i config (api/ui-prefs, ew_settings) med localStorage som reserv.
  let w2HouseTimer = null;
  let houseVariant = "a", housePaused = false, housePrefLoaded = false;
  try { houseVariant = localStorage.getItem("ew_house_variant") || "a"; housePaused = localStorage.getItem("ew_house_paused") === "1"; } catch (e) { /* privat läge */ }
  if (!["a", "b", "c", "d"].includes(houseVariant)) houseVariant = "a";
  const HOUSE_VARIANTS = [["a", "A Tvärsnitt"], ["b", "B Flödesschema"], ["c", "C Snett uppifrån"], ["d", "D Planritning"]];
  function saveHousePref() {
    try { localStorage.setItem("ew_house_variant", houseVariant); localStorage.setItem("ew_house_paused", housePaused ? "1" : "0"); } catch (e) { /* */ }
    if (typeof api === "function") api("api/ui-prefs", { method: "POST", body: JSON.stringify({ house_variant: houseVariant, house_paused: housePaused }) }).catch(() => {});
  }
  async function loadHousePref() {
    if (housePrefLoaded || typeof api !== "function") return;
    housePrefLoaded = true;
    try {
      const p = await api("api/ui-prefs");
      if (p && ["a", "b", "c", "d"].includes(p.house_variant)) houseVariant = p.house_variant;
      if (p && typeof p.house_paused === "boolean") housePaused = p.house_paused;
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
    // Flödeslinje med prickar: riktning rev=true vänder prickarna (t.ex. sälj till nätet), fart efter kW.
    const flowLine = (x1, y1, x2, y2, n, rev, cls) => {
      if (!n) return "";
      const id = "hf" + (++uid), kw = Math.abs(n.w || 0) / 1000;
      const dur = Math.max(0.9, 4.2 - kw * 0.4).toFixed(2), cnt = kw > 3 ? 3 : 2;
      let dots = "";
      if (animate && n.active) for (let j = 0; j < cnt; j++)
        dots += `<circle class="flowdot ${cls || ""}" r="${(3 + Math.min(2, kw / 3)).toFixed(1)}"><animateMotion dur="${dur}s" begin="${(-j * dur / cnt).toFixed(2)}s" repeatCount="indefinite" keyPoints="${rev ? "1;0" : "0;1"}" keyTimes="0;1" calcMode="linear"><mpath href="#${id}"/></animateMotion></circle>`;
      return `<path id="${id}" class="flowline" d="M${x1} ${y1} Q${(x1 + x2) / 2} ${y1} ${x2} ${y2}" ${n.active ? 'stroke="var(--primary)"' : ""}/>${dots}`;
    };
    const pg = (n) => (n && n.page ? ` data-page="${E(n.page)}"` : "");
    const label = (n, x, y, anchor) => n ? `<g class="n"${pg(n)}><title>${E(n.detail || n.label)}</title><text class="th" x="${x}" y="${y}" text-anchor="${anchor || "middle"}">${E(short(n.label, 18))}</text><text class="ts" x="${x}" y="${y + 17}" text-anchor="${anchor || "middle"}">${fw(n.w)}${n.detail ? " · " + E(short(String(n.detail).split(" · ")[0], 16)) : ""}</text></g>` : "";
    const sell = nat && nat.w != null && nat.w < -50;
    // #901: förbrukningen under taket, och nät/sol/batteri var för sig så en urladdning
    // inte ser ut som att samma watt köps från nätet. Delarna är nodernas egna texter.
    const balanceBits = [];
    if (nat && nat.w != null && Math.abs(nat.w) > 50 && nat.detail && nat.detail !== "–") balanceBits.push(nat.detail);
    if (sol && sol.w != null && sol.w > 50 && sol.detail && sol.detail !== "–") balanceBits.push("Sol " + sol.detail);
    else if (hus && String(hus.detail || "").indexOf("sol okänd") >= 0) balanceBits.push("sol okänd");
    if (bat && bat.w != null && Math.abs(bat.w) > 30 && bat.detail) balanceBits.push(bat.detail);
    const balance = `<div class="w2-balance"><b>Hemmet ${hus && hus.w != null ? fw(hus.w) : "–"}</b>${balanceBits.length ? `<span>${E(balanceBits.join(" · "))}</span>` : ""}</div>`;
    const W = 640; const stackN = cars.length + (spa ? 1 : 0); const H = houseVariant === 'a' ? Math.max(360, 198 + Math.max(0, stackN - 1) * 64 + 38) : houseVariant === 'c' ? Math.max(360, 190 + Math.max(0, stackN - 1) * 75 + 36) : houseVariant === 'd' ? Math.max(360, 80 + Math.max(0, stackN - 1) * 80 + 42) : 360;
    let s = "";
    if (houseVariant === "b") {
      // B Flödesschema: källor vänster, Hemmet mitten, förbrukare höger.
      const left = [sol, nat, bat].filter(Boolean), right = [pump, hw, spa, ...cars].filter(Boolean);
      const pos = (arr, x) => arr.map((n, i) => ({ n, x, y: arr.length === 1 ? 170 : 60 + i * (220 / Math.max(1, arr.length - 1)) }));
      const L = pos(left, 95), R = pos(right, 545);
      L.forEach(({ n, x, y }) => { s += flowLine(x + 70, y, 285, 170, n, n === nat && sell || n === bat && (n.w || 0) > 30, n === sol ? "sun" : sell && n === nat ? "sell" : ""); });
      R.forEach(({ n, x, y }) => { s += flowLine(355, 170, x - 70, y, n, false, ""); });
      const box = ({ n, x, y }) => `<g class="n"${pg(n)}><rect class="box${n.active ? " on" : ""}" x="${x - 70}" y="${y - 27}" width="140" height="54" rx="14"/><text class="th" x="${x}" y="${y - 2}" text-anchor="middle">${E(short(n.label, 16))}</text><text class="ts" x="${x}" y="${y + 16}" text-anchor="middle">${fw(n.w)}</text></g>`;
      s += L.map(box).join("") + R.map(box).join("");
      s += `<rect class="box on" x="285" y="128" width="70" height="84" rx="14"/><path class="st" d="M300 168L320 150L340 168V196H300Z"/><text class="th" x="320" y="232" text-anchor="middle">Hemmet</text><text class="ts" x="320" y="249" text-anchor="middle">${hus ? fw(hus.w) : "–"}</text>`;
    } else if (houseVariant === "d") {
      // D Planritning: uppifrån, rum med etiketter, garage + altan.
      s += `<rect class="wall" x="150" y="50" width="330" height="230" rx="6"/>`;
      const rooms = [[pump, 150, 50, 165, 115], [hw, 315, 50, 165, 115], [bat, 150, 165, 165, 115]].filter(([n]) => n);
      rooms.forEach(([n, x, y, w, h]) => { s += `<rect class="room${n.active ? " on" : ""}" x="${x}" y="${y}" width="${w}" height="${h}"/>` + label(n, x + w / 2, y + h / 2 - 4); });
      s += `<rect class="room" x="315" y="165" width="165" height="115"/>${d && d.indoor_temp != null ? `<text class="th" x="397" y="218" text-anchor="middle">Inne ${N(d.indoor_temp, 1)} °C</text>` : ""}<text class="ts" x="397" y="237" text-anchor="middle">Hemmet ${hus ? fw(hus.w) : ""}</text>`;
      if (sol) s += `<g class="n"${pg(sol)}><rect class="room${sol.active ? " on" : ""}" x="150" y="14" width="330" height="28"/><text class="th" x="315" y="33" text-anchor="middle">☀ Solpaneler ${fw(sol.w)}</text></g>` + flowLine(315, 42, 315, 90, sol, false, "sun");
      if (nat) s += label(nat, 72, 160) + flowLine(120, 165, 150, 165, nat, sell, sell ? "sell" : "");
      cars.forEach((n, i) => { const y = 80 + i * 80; s += `<rect class="room${n.active ? " on" : ""}" x="500" y="${y - 34}" width="128" height="68" rx="8"/>` + label(n, 564, y - 2) + flowLine(480, y, 500, y, n, false, ""); });
      if (spa) { const y = 80 + cars.length * 80; s += `<rect class="room${spa.active ? " on" : ""}" x="500" y="${y - 34}" width="128" height="68" rx="20"/>` + label(spa, 564, y - 2) + flowLine(480, y, 500, y, spa, false, ""); }
      [pump, hw, bat].filter(Boolean).forEach((n, i) => { s += flowLine(397, 222, [232, 397, 232][i], [107, 107, 222][i], n, n === bat && (n.w || 0) < -30, ""); });
    } else if (houseVariant === "c") {
      // C Snett uppifrån: takyta i perspektiv, gård med bil/spa, nät i hörnet.
      s += `<polygon class="roof" points="190,150 330,80 500,150 360,220"/><polygon class="wall" points="190,150 360,220 360,300 190,230"/><polygon class="wall" points="360,220 500,150 500,230 360,300"/>`;
      if (sol) s += `<g class="n"${pg(sol)}><polygon class="room${sol.active ? " on" : ""}" points="235,140 330,95 445,140 350,185"/><text class="th" x="340" y="138" text-anchor="middle">☀ Sol ${fw(sol.w)}</text></g>` + flowLine(340, 185, 340, 240, sol, false, "sun");
      const inner = [pump, hw, bat].filter(Boolean);
      inner.forEach((n, i) => { const x = 245 + i * 95, y = 262; s += label(n, x, y) + flowLine(340, 240, x, y - 22, n, n === bat && (n.w || 0) < -30, ""); });
      s += `<text class="ts" x="340" y="322" text-anchor="middle">Hemmet ${hus ? fw(hus.w) : ""}${d && d.indoor_temp != null ? " · inne " + N(d.indoor_temp, 1) + " °C" : ""}</text>`;
      if (nat) s += label(nat, 80, 120) + flowLine(130, 128, 220, 190, nat, sell, sell ? "sell" : "");
      cars.forEach((n, i) => { const x = 545, y = 190 + i * 75; s += `<rect class="box${n.active ? " on" : ""}" x="${x - 62}" y="${y - 28}" width="124" height="56" rx="14"/>` + label(n, x, y - 2) + flowLine(470, 250, x - 62, y, n, false, ""); });
      if (spa) { const x = 545, y = 190 + cars.length * 75; s += `<rect class="box${spa.active ? " on" : ""}" x="${x - 62}" y="${y - 28}" width="124" height="56" rx="24"/>` + label(spa, x, y - 2) + flowLine(470, 270, x - 62, y, spa, false, ""); }
    } else {
      // A Tvärsnitt (förvald): huset i genomskärning, allt synligt samtidigt utan klick.
      s += `<path class="roof" d="M170 150L335 62L500 150L478 150L335 80L192 150Z"/><rect class="wall" x="195" y="150" width="280" height="150"/><path class="st" d="M335 150V300M195 225H475" opacity=".55"/>`;
      s += `<text class="th" x="335" y="128" text-anchor="middle">Hemmet ${hus && hus.w != null ? fw(hus.w) : "–"}</text>`;
      if (sol) s += `<g class="n"${pg(sol)}><path class="room${sol.active ? " on" : ""}" d="M205 132L320 70L338 82L223 144Z"/><text class="th" x="300" y="52" text-anchor="middle">☀ Sol ${fw(sol.w)}</text></g>` + flowLine(285, 120, 300, 190, sol, false, "sun");
      const rooms = [[pump, 265, 182], [hw, 405, 182], [bat, 265, 258]].filter(([n]) => n);
      rooms.forEach(([n, x, y]) => { s += label(n, x, y); });
      s += d && d.indoor_temp != null ? `<text class="th" x="405" y="266" text-anchor="middle">Inne ${N(d.indoor_temp, 1)} °C</text>` : "";
      if (nat) s += `<path class="st" d="M70 300L88 130M110 300L92 130M62 140H118M68 168H112"/><circle cx="118" cy="140" r="3" class="fillm"/>` + label(nat, 90, 322) + flowLine(118, 150, 230, 210, nat, sell, sell ? "sell" : "");
      [pump, hw, bat].filter(Boolean).forEach((n) => { const t = rooms.find(([r]) => r === n); if (t) s += flowLine(335, 225, t[1], t[2] - 8, n, n === bat && (n.w || 0) < -30, ""); });
      cars.forEach((n, i) => { const x = 560, y = 198 + i * 64; s += `<rect class="box${n.active ? " on" : ""}" x="${x - 66}" y="${y - 30}" width="132" height="60" rx="14"/>` + label(n, x, y - 4) + flowLine(475, 240, x - 66, y, n, false, ""); });
      if (spa) { const x = 560, y = 198 + cars.length * 64; s += `<rect class="box${spa.active ? " on" : ""}" x="${x - 66}" y="${y - 30}" width="132" height="60" rx="24"/>` + label(spa, x, y - 4) + flowLine(475, 270, x - 66, y, spa, false, ""); }
      s += `<line class="st" x1="30" y1="300" x2="475" y2="300" opacity=".5"/>`;
    }
    const chips = nodes.filter((n) => n.key !== "hus").map((n) => `<span class="w2-chip${n.active ? " on" : ""}"><b>${E(n.label)}</b> ${E(n.detail || "–")}</span>`).join("");
    const choice = `<div class="w2-housechoice" role="group" aria-label="Välj husbild"><span class="lbl">Husbild:</span>`
      + HOUSE_VARIANTS.map(([v, t]) => `<button type="button" data-house-variant="${v}" class="${houseVariant === v ? "on" : ""}" aria-pressed="${houseVariant === v}" aria-label="${t}" title="${t}"><span class="vlet">${v.toUpperCase()}</span><span class="vname"> ${t.slice(2)}${v === "a" ? " ★" : ""}</span></button>`).join("")
      + `<button type="button" data-house-pause aria-pressed="${housePaused}">${housePaused ? "▶ Starta" : "⏸ Pausa"}</button></div>`;
    return `<div class="w2-housewrap"><svg class="w2-house" data-house-variant="${houseVariant}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Husets energiflöde, variant ${houseVariant.toUpperCase()}">${s}</svg>${balance}${choice}<div class="w2-chips">${chips}</div></div>`;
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
    root.querySelectorAll("[data-house-variant]").forEach((b) => (b.onclick = () => { houseVariant = b.dataset.houseVariant; saveHousePref(); rerender(); }));
    root.querySelectorAll("[data-house-pause]").forEach((b) => (b.onclick = () => { housePaused = !housePaused; saveHousePref(); rerender(); }));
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
              { type: "value", name: "kr/kWh", nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { show: false } }],
      series: ser,
    });
    new ResizeObserver(() => klChart && klChart.resize()).observe(el);
  }

  function insightCard(hrs) {
    const out = [];
    const pr = hrs.filter((h) => h.price != null);
    if (pr.length) {
      const cheap = pr.reduce((a, b) => (b.price < a.price ? b : a)), dear = pr.reduce((a, b) => (b.price > a.price ? b : a));
      out.push(`<div class="kl-ins">Billigaste timmen ${E(cheap.t.slice(11, 16))} (${N(cheap.price, 2)} kr/kWh), dyraste ${E(dear.t.slice(11, 16))} (${N(dear.price, 2)} kr/kWh).</div>`);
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
    const ph = cons && cons.ok ? [["L1", cons.avg_w_l1], ["L2", cons.avg_w_l2], ["L3", cons.avg_w_l3]] : [];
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
