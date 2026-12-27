const STATS_URL = new URL("data/stats.json", document.currentScript.src);
const ZONES_URL = new URL("data/price_zones.json", document.currentScript.src);
const LANG = document.documentElement.lang === "en" ? "en" : "sv";

const T = {
  sv: {
    err: "Kunde inte läsa siffrorna just nu.",
    savedSince: (since, days) => `Total nytta inkl. solel sen ${since} (${days} dagar verklig drift)`,
    total: "totalt inkl. solel",
    breakdown: (timing, solar, pct) => `Varav ${timing} kr prisoptimering${pct != null ? ` (${pct} % billigare än ett vanligt hushåll)` : ""} + ${solar} kr egenanvänd solel`,
    avg: (v) => `Total nytta inkl. solel i snitt ${v} kr/år hittills`,
    solarTitle: "☀️ Solel använd i huset",
    solarLine: (kwh, kr) => `${kwh} kWh egenanvänd solel, värd ${kr} kr till fullt köppris (moms, nätavgift, skatt)`,
    flexLine: (ev, spa, kr) => `Varav ${ev} kWh elbilsladdning + ${spa} kWh spabad specifikt under soleverskott (${kr} kr)`,
    heating: "♨️ Värmestyrning (preheat/coast)",
    heatingLine: (pct, days) => `${pct}% lägre kostnad i backtest, ${days} dagars fönster`,
    heatingNone: "Ingen mätning tillgänglig än",
    earlySeason: "Tidig säsong - väntas växa när vintern kommer",
    monthTitle: "📈 Trend månad för månad",
    monthNote: "Ingen vinterprognos - bara den riktiga trenden hittills. Prisoptimeringen ökar tydligt när elpriserna blir mer volatila på hösten.",
    monthCol: "Månad", timingCol: "Prisoptimering", solarCol: "Solel",
    locale: "sv-SE",
    zoneTitle: "📍 Elpriser per elområde (3 års snitt)",
    zoneNote: (since) => `Verkliga spotpriser sen ${since} - inte en uppskattning. Mina siffror ovan är från mitt eget hus i SE3. Ju större skillnad mellan dygnets billigaste och dyraste timme ("dygnsspridning"), desto mer finns det att vinna på att flytta förbrukningen - prisoptimeringens potential är alltså störst i SE3/SE4, inte i SE1/SE2.`,
    zoneCol: "Område", zoneAvgCol: "Snittpris", zoneRangeCol: "Dygnsspridning (snitt)",
    zoneHome: "(mitt hus)",
  },
  en: {
    err: "Couldn't load the numbers right now.",
    savedSince: (since, days) => `Total benefit incl. solar since ${since} (${days} days of real operation)`,
    total: "total incl. solar",
    breakdown: (timing, solar, pct) => `Of which ${timing} kr price timing${pct != null ? ` (${pct}% cheaper than an ordinary household)` : ""} + ${solar} kr self-consumed solar`,
    avg: (v) => `Total benefit incl. solar avg. ${v} kr/year so far`,
    solarTitle: "☀️ Solar power used in the house",
    solarLine: (kwh, kr) => `${kwh} kWh of self-consumed solar, worth ${kr} kr at the full purchase price (VAT, grid fee, tax)`,
    flexLine: (ev, spa, kr) => `Of which ${ev} kWh EV charging + ${spa} kWh spa heating specifically during solar surplus (${kr} kr)`,
    heating: "♨️ Heat control (preheat/coast)",
    heatingLine: (pct, days) => `${pct}% lower cost in backtest, ${days}-day window`,
    heatingNone: "No measurement available yet",
    earlySeason: "Early season - expected to grow once winter arrives",
    monthTitle: "📈 Month-by-month trend",
    monthNote: "No winter forecast - just the real trend so far. Price timing savings clearly rise as electricity prices get more volatile in autumn.",
    monthCol: "Month", timingCol: "Price timing", solarCol: "Solar",
    locale: "en-SE",
    zoneTitle: "📍 Electricity prices by price zone (3-year average)",
    zoneNote: (since) => `Real spot prices since ${since} - not an estimate. My numbers above are from my own house in SE3. The bigger the gap between a day's cheapest and most expensive hour ("daily spread"), the more there is to gain from shifting consumption - so price-timing potential is biggest in SE3/SE4, not SE1/SE2.`,
    zoneCol: "Zone", zoneAvgCol: "Average price", zoneRangeCol: "Daily spread (avg)",
    zoneHome: "(my house)",
  },
}[LANG];

async function loadStats() {
  try {
    const r = await fetch(STATS_URL, { cache: "no-store" });
    const d = await r.json();
    render(d);
  } catch (e) {
    document.getElementById("stats").innerHTML = `<div class="card"><div class="note">${T.err}</div></div>`;
  }
  const zonesEl = document.getElementById("zones");
  if (zonesEl) {
    try {
      const r = await fetch(ZONES_URL, { cache: "no-store" });
      renderZones(await r.json());
    } catch (e) {
      zonesEl.innerHTML = "";
    }
  }
}

function renderZones(z) {
  const el = document.getElementById("zones");
  const rows = Object.entries(z.zones).map(([name, v]) =>
    `<tr><td>${name}${name === "SE3" ? ` <span class="tag">${T.zoneHome}</span>` : ""}</td><td>${v.avg_sek_per_kwh.toFixed(2)} kr</td><td>${v.avg_daily_range_sek_per_kwh.toFixed(2)} kr</td></tr>`
  ).join("");
  el.innerHTML = `
    <div class="card" style="grid-column:1/-1">
      <h3>${T.zoneTitle}</h3>
      <div class="note">${T.zoneNote(new Date(z.since).toLocaleDateString(T.locale))}</div>
      <table class="monthtable">
        <thead><tr><th>${T.zoneCol}</th><th>${T.zoneAvgCol}</th><th>${T.zoneRangeCol}</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

const BENEFIT_LABELS = {
  sv: {
    timing: "Prisstyrning av köpt el",
    solar_self: "Solel som huset använt",
    solar_sold: "Såld solel",
    spa_eco: "Spabadets eco-styrning",
    neg_export: "Undviken minusprisexport",
    peak_shaving: "Effektkapning",
    support: "Uppskattat elstöd",
  },
  en: {
    timing: "Price timing of bought power",
    solar_self: "Self-consumed solar",
    solar_sold: "Sold solar",
    spa_eco: "Spa eco control",
    neg_export: "Avoided negative-price export",
    peak_shaving: "Peak shaving",
    support: "Estimated electricity support",
  },
}[LANG];

function render(d) {
  const since = d.since ? new Date(d.since).toLocaleDateString(T.locale) : "–";
  // Samma definition överallt: styrningens egen besparing är huvudvärdet, total nytta
  // inkl. solel separat märkt. <30 räknade dygn ingen månadssiffra, 30–59 uppskattad, 60+ fast.
  const level = d.savings_level || (d.days_covered >= 60 ? "fixed" : d.days_covered >= 30 ? "estimated" : "collecting");
  const est = level === "estimated";
  const monAvg = level === "collecting" ? null : d.saved_kr_per_month_avg;
  const steerAvg = level === "collecting" ? null : d.steering_kr_per_month_avg;
  const steerTag = steerAvg != null ? `<span class="tag">${LANG === "en" ? `${est ? "Estimated control savings" : "Control savings"} ≈ ${Math.round(steerAvg).toLocaleString(T.locale)} kr/month` : `${est ? "Uppskattad styrningsbesparing" : "Styrningsbesparing"} ≈ ${Math.round(steerAvg).toLocaleString(T.locale)} kr/mån`}</span>` : "";
  const monTag = monAvg != null ? `<span class="tag">${LANG === "en" ? `total benefit incl. solar${est ? " (estimated)" : ""} ≈ ${Math.round(monAvg).toLocaleString(T.locale)} kr/month` : `total nytta inkl. solel${est ? " (uppskattad)" : ""} ≈ ${Math.round(monAvg).toLocaleString(T.locale)} kr/mån`}</span>` : "";
  const collectTag = level === "collecting" ? `<span class="tag">${LANG === "en" ? `collecting data, ${d.days_covered} of 30 days` : `samlar data, ${d.days_covered} av 30 dygn`}</span>` : "";
  const totalTxt = `${Math.round(d.total_saved_kr).toLocaleString(T.locale)} kr`;
  const itemsHtml = Array.isArray(d.benefit_items) && d.benefit_items.length
    ? `<div style="margin-top:10px">${d.benefit_items.map((it) => {
        const kr = Math.round(it.kr || 0);
        const sgn = kr > 0 ? "+" : kr < 0 ? "−" : "";
        const kwh = it.kwh ? ` <small style="color:var(--mut)">(${Math.round(it.kwh).toLocaleString(T.locale)} kWh)</small>` : "";
        return `<div style="display:flex;justify-content:space-between;gap:10px;padding:4px 0;border-top:1px solid var(--line);font-size:.9rem"><span>${BENEFIT_LABELS[it.key] || it.key}${kwh}</span><b style="white-space:nowrap;font-variant-numeric:tabular-nums">${sgn}${Math.abs(kr).toLocaleString(T.locale)} kr</b></div>`;
      }).join("")}</div>`
    : `<div class="note">${T.breakdown(d.price_timing_saved_kr.toFixed(0), d.solar ? d.solar.value_kr.toFixed(0) : "0", d.price_timing_pct_cheaper != null ? d.price_timing_pct_cheaper.toFixed(0) : null)}</div>`;
  const el = document.getElementById("stats");
  el.innerHTML = `
    <div class="card">
      <div class="note">${T.savedSince(since, d.days_covered)}</div>
      <div class="stat"><span id="pub-odo" data-val="${totalTxt}">${totalTxt}</span> <small>${T.total}</small></div>
      ${itemsHtml}
      <div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:6px">${steerTag}${monTag}${collectTag}${level !== "collecting" && d.saved_kr_per_year_avg != null ? `<span class="tag">${T.avg(Math.round(d.saved_kr_per_year_avg).toLocaleString(T.locale))}</span>` : ""}</div>
    </div>
    ${d.solar ? `
    <div class="card">
      <h3>${T.solarTitle}</h3>
      <div class="note">${T.solarLine(d.solar.kwh.toFixed(0), d.solar.value_kr.toFixed(0))}</div>
      ${d.solar_flexible_load ? `<div class="note" style="margin-top:6px">${T.flexLine(d.solar_flexible_load.ev_kwh.toFixed(0), d.solar_flexible_load.spa_kwh.toFixed(0), d.solar_flexible_load.value_kr.toFixed(0))}</div>` : ""}
    </div>` : ""}
    <div class="card">
      <h3>${T.heating}</h3>
      <div class="note">${d.heating ? T.heatingLine(d.heating.saving_pct.toFixed(0), d.heating.days_used) : T.heatingNone}</div>
      ${d.heating && d.heating.early_season ? `<span class="tag warn">${T.earlySeason}</span>` : ""}
    </div>
    ${d.monthly && d.monthly.length ? `
    <div class="card" style="grid-column:1/-1">
      <h3>${T.monthTitle}</h3>
      <div class="note">${T.monthNote}</div>
      <table class="monthtable">
        <thead><tr><th>${T.monthCol}</th><th>${T.timingCol}</th><th>${T.solarCol}</th></tr></thead>
        <tbody>${d.monthly.map(m => `<tr><td>${m.month}</td><td>${m.timing_kr.toFixed(0)} kr</td><td>${m.solar_kr.toFixed(0)} kr</td></tr>`).join("")}</tbody>
      </table>
    </div>` : ""}`;
  const odo = document.getElementById("pub-odo");
  if (odo && !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)) {
    const digits = "0123456789".split("").map((n) => `<span>${n}</span>`).join("");
    odo.innerHTML = `<span class="ew-odo">${[...odo.dataset.val].map((ch) => (ch >= "0" && ch <= "9")
      ? `<span class="ew-odo-d"><span class="ew-odo-s" data-to="${ch}" style="transform:translateY(0)">${digits}</span></span>`
      : `<span class="ew-odo-c">${ch === " " ? "&nbsp;" : ch}</span>`).join("")}</span>`;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      odo.querySelectorAll(".ew-odo-s").forEach((s) => { s.style.transform = `translateY(-${Number(s.dataset.to) * 1.15}em)`; });
    }));
  }
}

const EQUIP_URL = new URL("data/utrustning.json", document.currentScript.src);
const EQUIP_CATS = {
  sv: [["heatpump", "🌡️ Värmepump"], ["battery", "🔋 Husbatteri"], ["solar", "☀️ Solceller"], ["meter", "⚡ Elmätare"], ["car", "🚗 Elbil"], ["charger", "🔌 Laddbox"], ["spa", "🛁 Spabad"]],
  en: [["heatpump", "🌡️ Heat pump"], ["battery", "🔋 Home battery"], ["solar", "☀️ Solar"], ["meter", "⚡ Energy meter"], ["car", "🚗 EV"], ["charger", "🔌 EV charger"], ["spa", "🛁 Hot tub"]],
}[LANG];
async function loadEquipment() {
  const el = document.getElementById("equip");
  if (!el) return;
  try {
    const d = await (await fetch(EQUIP_URL, { cache: "no-store" })).json();
    const note = document.getElementById("equipnote");
    if (note && d.installations) note.insertAdjacentText("afterbegin", LANG === "en" ? `${d.installations} active installations (updated ${d.updated}). ` : `${d.installations} aktiva installationer (uppdaterad ${d.updated}). `);
    el.innerHTML = `<div class="grid">${EQUIP_CATS.map(([k, label]) => {
      const items = (d.equipment || {})[k] || [];
      return `<div class="card"><h3>${label}</h3><div class="chips">${items.map((x) => `<span class="chip">${x.name}<em>${x.n}</em></span>`).join("") || "–"}</div></div>`;
    }).join("")}</div>`;
  } catch (e) { el.innerHTML = ""; }
}
loadStats();
loadEquipment();

(function initEquipmentFilter() {
  const search = document.getElementById("eqsearch");
  const tabs = document.querySelectorAll(".eq-tab");
  const cards = document.querySelectorAll("#eqgrid .eq-card");
  const empty = document.getElementById("eqempty");
  if (!search || !cards.length) return;
  let activeCat = "all";

  function apply() {
    const q = search.value.trim().toLowerCase();
    let visibleCards = 0;
    cards.forEach((card) => {
      const cat = card.dataset.cat;
      const catOk = activeCat === "all" || cat === activeCat;
      if (!catOk) { card.hidden = true; return; }
      const chips = card.querySelectorAll(".eq-chip");
      let shown = 0;
      chips.forEach((ch) => {
        const hit = !q || ch.textContent.toLowerCase().includes(q) || card.querySelector("h3").textContent.toLowerCase().includes(q);
        ch.hidden = !hit;
        if (hit) shown++;
      });
      card.hidden = shown === 0;
      if (shown > 0) visibleCards++;
    });
    if (empty) empty.hidden = visibleCards > 0;
  }

  search.addEventListener("input", apply);
  tabs.forEach((btn) => btn.addEventListener("click", () => {
    activeCat = btn.dataset.cat || "all";
    tabs.forEach((b) => b.classList.toggle("on", b === btn));
    apply();
  }));
  document.querySelectorAll(".works a.p[data-q]").forEach((a) => a.addEventListener("click", () => {
    search.value = a.dataset.q || "";
    activeCat = "all";
    tabs.forEach((b) => b.classList.toggle("on", b.dataset.cat === "all"));
    apply();
  }));
})();


// Betalningslänkarna måste bära husets id när det är känt: kommer
// besökaren hit med ?house=<house_hash> (från app/mejl) sätts
// client_reference_id på Stripe-knapparna, annars vet planerarens
// webhook inte vilket hus som ska låsas upp (Jacob 2026-12-27).
// Utan hus-id i URL:en lämnas länkarna generiska; webhooken kopplar
// då via e-post i stället. Aldrig ett gissat id.
(function () {
  try {
    var q = new URLSearchParams(window.location.search);
    var house = q.get("house") || q.get("client_reference_id") || "";
    if (!/^[A-Za-z0-9_-]{8,64}$/.test(house)) return;
    var email = q.get("email") || "";
    var known = {
      "https://buy.stripe.com/7sY7sL2Lt7MO25jc7x5c400": true,
      "https://buy.stripe.com/6oU8wP85N2su25jb3t5c401": true
    };
    document.querySelectorAll('a[href^="https://buy.stripe.com/"]').forEach(function (a) {
      var base = a.href.split("?")[0];
      if (!known[base]) return;
      var href = base + "?client_reference_id=" + encodeURIComponent(house);
      if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
        href += "&prefilled_email=" + encodeURIComponent(email);
      }
      a.href = href;
    });
  } catch (e) { /* generisk länk kvarstår, webhook kopplar via e-post */ }
})();
