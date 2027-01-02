// EnergyWizard Webdashboard - Fas B: Översikt-sidan med riktig data (portad från
// smartdashboard/app.py:s page_overview()). Resten av sidorna byggs i senare steg.
let moneyCurrency = "SEK", moneySymbol = "kr", houseTimezone = null;
const houseTz = () => houseTimezone || Intl.DateTimeFormat().resolvedOptions().timeZone;
const houseToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: houseTz(), year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
const moneyUnit = () => moneySymbol;
let PAGES = [];
let currentPage = null;

// #955 Nordisk blå: platt tema, ingen glass/dygnsgradient (tidigare glasläge avstängt).
(function applyFlatTheme() {
  const de = document.documentElement;
  de.removeAttribute("data-glass"); de.removeAttribute("data-ambient"); de.removeAttribute("data-tod");
})();

// #774: pris är alltid två decimaler och valutatecknet, aldrig öre. Anroparen lägger till /kWh.
// Emil 2026-12-18: Skicka logg på alla ställen ett fel visas för användaren
// när autoheal inte löst det. Emil 2026-12-21: samma knapp är nu
// "Skicka felrapport" — frivilligt meddelande + kontakt, loggen (2 dygn,
// sanerad, #559) bara med kryss, felkontext automatiskt från felstället,
// EW-kod som kvitto. Samma flöde och text i WD, appen och Homey.
function sendLogBtn() { return `<div style="margin-top:8px"><button class="icobtn" type="button" data-sendlog>📨 Skicka felrapport</button></div>`; }
// Råa JS-fel (TypeError m.m.) ska aldrig visas för användaren - bara serverns
// egna svenska feltexter. Okänt fel sägs ärligt utan teknisk text.
function userErr(e) { const m = String((e && e.message) || ""); return (!m || /^(Cannot read|Cannot destructure|.*is not a function|.*is not iterable|Failed to fetch|NetworkError|Load failed|not authed)/.test(m)) ? "Servern svarade inte som väntat just nu. Försök igen om en stund." : m; }
function felrapportContext(b) {
  const host = b.closest(".card, section, .vwarn, div");
  let t = host ? String(host.innerText || "") : "";
  t = t.replace(/📨 Skicka felrapport/g, "").replace(/Skicka felrapport/g, "").trim();
  return ((currentPage ? currentPage + ": " : "") + t.replace(/\s+/g, " ")).slice(0, 1000);
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-sendlog]"); if (!b || b.disabled) return;
  const old = b.parentElement.querySelector("[data-felrapport]");
  if (old) { old.remove(); return; }
  const context = felrapportContext(b);
  const panel = document.createElement("div");
  panel.setAttribute("data-felrapport", "1");
  panel.style.cssText = "margin-top:10px;display:grid;gap:8px;max-width:560px";
  panel.innerHTML =
    `<label class="note">Vad hände? (frivilligt)<textarea data-fr-message rows="3" maxlength="2000" style="width:100%;box-sizing:border-box;margin-top:4px"></textarea></label>` +
    `<label class="note">Kontaktuppgift om du vill bli nådd (frivilligt)<input data-fr-contact type="text" maxlength="200" style="width:100%;box-sizing:border-box;margin-top:4px"></label>` +
    `<label style="display:flex;gap:8px;align-items:center"><input data-fr-log type="checkbox" checked> Ta med loggen (2 dygn, sanerad)</label>` +
    (context ? `<div class="note"><span>Fel som följer med automatiskt:</span> <span data-noi18n>${esc(context)}</span></div>` : "") +
    `<div class="note" style="line-height:1.5">Det här skickas: meddelandet och kontaktuppgiften om du fyllt i dem, felet som visas här och loggen om du kryssat i den. Inga nycklar, lösenord eller personnummer följer med. Rapporten lagras i 7 dagar, kan bara läsas av utvecklarna och du får en EW-kod som kvitto.</div>` +
    `<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="icobtn" type="button" data-fr-send style="font-weight:700">Skicka</button>` +
    `<button class="icobtn" type="button" data-fr-cancel>Avbryt</button></div><div class="note" data-fr-status></div>`;
  b.insertAdjacentElement("afterend", panel);
  panel.querySelector("[data-fr-cancel]").onclick = () => panel.remove();
  panel.querySelector("[data-fr-send]").onclick = async (ev) => {
    const send = ev.target, status = panel.querySelector("[data-fr-status]");
    send.disabled = true; status.textContent = window.I18N ? I18N.tr("Skickar…") : "Skickar…";
    const payload = { message: panel.querySelector("[data-fr-message]").value,
      contact: panel.querySelector("[data-fr-contact]").value,
      include_log: panel.querySelector("[data-fr-log]").checked, context };
    try {
      const r = await postJSON("api/support/send", payload);
      if (!r || !/^EW-[A-HJ-KM-NP-Z2-9]{5}$/.test(r.ref || "")) throw new Error("invalid");
      panel.innerHTML = `<div><span>Felrapporten är skickad. Din EW-kod:</span> <b data-noi18n>${esc(r.ref)}</b> <span>(skriv den i ärendet).</span></div>`;
      b.textContent = "📨 " + r.ref; b.disabled = true;
    } catch (err) {
      // Ärligt fel, aldrig fake-success: erbjud Kopiera logg (samma
      // sanerade text som rapporten skulle ha skickat).
      send.disabled = false;
      status.innerHTML = `<span>Felrapporten kunde inte skickas. Ingenting har lagrats. Prova igen eller kopiera loggen och skicka den själv.</span> ` +
        `<button class="icobtn" type="button" data-fr-copy>Kopiera logg</button>`;
      status.querySelector("[data-fr-copy]").onclick = async () => {
        try {
          const d = await api("api/support/log-text");
          const head = [payload.context, payload.message].filter(Boolean).join("\n");
          await navigator.clipboard.writeText((head ? head + "\n\n" : "") + (d.text || ""));
          toast("Kopierat");
        } catch (_) { toast("Kunde inte kopiera loggen"); }
      };
    }
  };
});

// Variant A (Emil 2026-12-19): supportkort direkt under felvarningen. Ett tryck
// öppnar bekräftelsen med felbeskrivningen förifylld; skicka skapar supportkoden
// i EnergyWizard, ger 7 dygns läsåtkomst till Home Assistant och mailar ärendet
// till supporten. Ingen HA-token skapas eller skickas — den är full admin i HA
// och lämnar aldrig huset; huset läser lokalt och skickar bara ögonblicksbilden.
function haSupportCardHtml(alerts) {
  const prefill = alerts.filter((a) => a.level !== "info")
    .map((a) => `${a.device}: ${a.title}. ${a.text}`).join("\n");
  return `<div class="card" id="hasupportcard" style="margin-bottom:16px">
    <b>🛟 <span>Få hjälp med det här</span></b>
    <div class="note" style="margin-top:4px;line-height:1.5"><span>Skapa en supportkod så kan supporten se varför det strular.</span> <span>Ärendet mailas till supporten med felbeskrivningen och koden.</span></div>
    <div id="hasupportcardbody" style="margin-top:8px"><div class="note">Laddar…</div></div>
    <template id="hasupportprefill">${esc(prefill)}</template>
  </div>`;
}
async function mountHaSupportCard() {
  const body = document.getElementById("hasupportcardbody");
  const card = document.getElementById("hasupportcard");
  if (!body || !card) return;
  let d;
  try { d = await api("api/ha-support"); } catch (e) { card.remove(); return; }
  if (!d.ha_configured) { card.remove(); return; }
  const paintDone = (st, mailSent) => {
    const until = st.until ? new Date(st.until).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
    body.innerHTML =
      `<div><span>Din supportkod:</span> <b style="font-size:1.2rem">${esc(st.case_ref || st.ref || "")}</b></div>
       <div class="note" style="margin-top:4px;line-height:1.5">` +
      (mailSent === true ? `<span>Ärendet är mailat till supporten.</span> ` :
       mailSent === false ? `<span>Ärendet kunde inte mailas automatiskt. Skriv supportkoden i ditt ärende till supporten.</span> ` : ``) +
      `<span>Läsåtkomsten gäller i 7 dygn, till</span> ${esc(until)}. <span>Inget kan styras eller ändras.</span></div>
       <div style="margin-top:8px"><button class="icobtn" type="button" data-hacardrevoke>Återkalla åtkomst</button></div>`;
    body.querySelector("[data-hacardrevoke]").onclick = async (e) => {
      e.target.disabled = true;
      try { await postJSON("api/ha-support/revoke", {}); toast("Supportåtkomsten är av"); paintStart(); }
      catch (err) { e.target.disabled = false; toast(err.message); }
    };
  };
  const paintStart = () => {
    const prefill = (document.getElementById("hasupportprefill") || {}).innerHTML || "";
    body.innerHTML =
      `<button class="icobtn" type="button" data-hacaseopen style="font-weight:700">Skapa supportkod och skicka ärende</button>
       <div id="hasupportconfirm" hidden style="margin-top:10px">
         <label class="note" for="hasupportdesc">Vad strular?</label>
         <textarea id="hasupportdesc" rows="4" style="width:100%;box-sizing:border-box;margin-top:4px">${prefill}</textarea>
         <div class="note" style="margin-top:6px;line-height:1.5"><span>Det här delas: felbeskrivningen ovan, supportkoden och — när supporten begär det — en ögonblicksbild med entitetsnamn och värden från Home Assistant.</span> <span>Inget kan styras eller ändras, din nyckel till Home Assistant lämnar aldrig huset och ingen port behöver öppnas.</span> <span>Personer, plats, kameror, lås och larm följer aldrig med.</span> <span>Åtkomsten gäller i 7 dygn och kan återkallas när som helst.</span></div>
         <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
           <button class="icobtn" type="button" data-hacasesend style="font-weight:700">Skicka ärendet</button>
           <button class="icobtn" type="button" data-hacasecancel>Avbryt</button>
         </div>
       </div>`;
    const conf = body.querySelector("#hasupportconfirm");
    body.querySelector("[data-hacaseopen]").onclick = () => { conf.hidden = false; };
    body.querySelector("[data-hacasecancel]").onclick = () => { conf.hidden = true; };
    body.querySelector("[data-hacasesend]").onclick = async (e) => {
      e.target.disabled = true; toast("Skickar…");
      try {
        const r = await postJSON("api/ha-support/case",
          { description: body.querySelector("#hasupportdesc").value });
        paintDone(r, r.mail_sent);
      } catch (err) { e.target.disabled = false; toast(err.message); }
    };
  };
  if (d.active && d.case_ref) paintDone(d, null); else paintStart();
}
function fmtKrOre(v) {
  if (v == null || v !== v) return "–";
  return fmt(v, 2, " " + moneyUnit());
}
// aldrig "-0" eller "-0.0": ett litet minus blir 0. Komma på svenska och tjeckiska, punkt på engelska. Raden får inte sluta med en kommentar och måste vara en rad: testerna läser den radvis.
function fmt(v, dec, unit) { if (v == null || v !== v) return "–"; const s = v.toFixed(dec); const t = /^-0(\.0+)?$/.test(s) ? s.slice(1) : s; const lang = (typeof window !== "undefined" && window.I18N && window.I18N.lang) || "sv"; return `${lang === "en" ? t : t.replace(".", ",")}${unit}`; }
// Effekt: under 1 kW i watt. 80 W blir "80 W", aldrig "0,0 kW".
function effekt(w) { if (w == null || w !== w) return "–"; const sign = w < 0 ? "-" : "", a = Math.abs(w); if (a < 1000) { let n = Math.round(a); if (n === 0 && a > 0) n = 1; return `${sign}${n} W`; } return `${sign}${fmt(a / 1000, 1, " kW")}`; }
function pctText(v) { const n = Math.abs(Math.round(v)); return v > 0 ? `+${n} % billigare` : v < 0 ? `${n} % dyrare` : "samma pris"; }
function pct(v) { if (v == null || v !== v) return "–"; const n = fmt(v, 0, ""); const lang = (typeof window !== "undefined" && window.I18N && window.I18N.lang) || "sv"; return lang === "en" ? `${n}%` : `${n} %`; }

function metricCard(icon, label, value, sub) {
  return `<div class="card"><div class="note">${icon} ${label}</div><h2 style="margin-top:6px">${value}</h2>${sub ? `<div class="note">${sub}</div>` : ""}</div>`;
}

function heatBatteryHtml(hb, compact) {
  if (!hb) return "";
  const icon = hb.status === "Laddar" ? "🔥" : hb.status === "Vilar" ? "💤" : "🧊";
  const cls = hb.status === "Tömmer" ? " tomrer" : "";
  return `
    <div class="heatbatt${compact ? " compact" : ""}${cls}">
      <div class="tank"><div class="fill" style="height:${hb.charge_pct}%"></div></div>
      <div class="info">
        <div><b>${pct(hb.charge_pct)}</b> <span class="note">${icon} ${esc(hb.status)}</span></div>
        <div class="note">${hb.water_temp.toFixed(0)}°C (${hb.floor.toFixed(0)}–${hb.ceiling.toFixed(0)}°C)</div>
      </div>
    </div>`;
}

// #945: BT5/BT6/BT7 var för sig + start/stopp-börvärdena. BT5 (startgivare) är en
// temperaturgivare, inte startbörvärdet - laddnivån kräver börvärdenas number-entiteter.
function hotWaterSensorsHtml(hw) {
  if (!hw) return "";
  const rows = [["Varmvatten topp", hw.bt7], ["Varmvatten laddning", hw.bt6],
                ["Varmvatten startgivare", hw.bt5],
                ["Varmvatten start, börvärde", hw.start_setpoint],
                ["Varmvatten stopp, börvärde", hw.stop_setpoint]]
    .filter(([, v]) => v != null);
  if (!rows.length) return "";
  return `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:12px">` +
    rows.map(([label, v]) => `<div><div class="note"><span>${label}</span></div>` +
      `<div style="font-size:1.15rem;font-weight:700">${fmt(v, 1, "°C")}</div></div>`).join("") + `</div>`;
}

// ---------- Besparing (inspirerat av FTW:s savings-kort, egen implementation) ----------
// Vad samma el hade kostat i ett vanligt hushåll utan styrning (toppar morgon och kväll), minus vad den kostade,
// inklusive moms (smartbox/savings.py). Negativa dagar visas som de är.
const SAVINGS_PERIODS = [["today", "Idag"], ["week", "7 dagar"], ["month", "Månad"], ["all", "Totalt"]];
let savingsPeriod = "week";
try { savingsPeriod = localStorage.getItem("ew_savings_period") || "week"; } catch (e) { /* privat läge */ }


// Sparat sedan EnergyWizard startade, alltid synligt under siffran (samma för alla installationer), med alla poster
const BENEFIT_LABELS = { timing: ["Prisstyrning av köpt el", "mot vanligt hushåll + kvällsladdning (17–21)"],
  solar_self: ["Solel som huset använt", "värderad till fullt köppris (nät, skatt, moms)"],
  solar_sold: ["Såld solel", "intäkt för el som exporterats"],
  spa_eco: ["Spabadets eco-styrning", "sparade kWh vid badtider (inkl. nät, skatt, moms)"],
  neg_export: ["Undviken minusprisexport", "strypt export när spotpriset var negativt"],
  support: ["Uppskattat elstöd", "ersättning för köpt el, betalas ut separat"],
  grid_rewards: ["Grid Rewards-ersättning", "bekräftad ersättning från Tibber, betalas ut separat"] };
function benefitRowsHtml(b) {
  const sgn = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
  const col = (v) => (v >= 0 ? "var(--acc)" : "var(--bad)");
  const rows = b.items.map((it) => `<div style="display:flex;justify-content:space-between;gap:10px;padding:5px 0;border-top:1px solid var(--line)">
    <div><div>${BENEFIT_LABELS[it.key] ? BENEFIT_LABELS[it.key][0] : it.key}</div><div class="note">${BENEFIT_LABELS[it.key] ? BENEFIT_LABELS[it.key][1] : ""}${it.kwh ? " · " + it.kwh.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) + " kWh" : ""}</div></div>
    <b style="color:${col(it.kr)};white-space:nowrap;font-variant-numeric:tabular-nums">${sgn(it.kr)}${Math.abs(it.kr).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}</b></div>`).join("");
  const flex = b.flexible ? `<div class="note" style="margin-top:4px">Varav sol som gick till elbil och spabad: ${b.flexible.kr.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()} (${b.flexible.ev_kwh.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} kWh elbil, ${b.flexible.spa_kwh.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} kWh spabad).</div>` : "";
  const steeringWarn = b.steering_suspect ? `<div class="note" style="margin-top:4px;color:var(--bad)"><span>Styrningsnyttan är över 0,75 ${moneyUnit()} per köpt kWh, så köpta kWh kan vara undermätta (fel mätare eller skala). Därför visas styrningen som intervall tills mätaren verifierats, inte som en exakt siffra.</span>${sendLogBtn()}</div>` : "";
  const solarWarn = b.solar_suspect ? `<div class="note" style="margin-top:4px;color:var(--bad)">Solgivaren verkar visa fel (produktion på natten eller orimligt höga värden), så orimliga dygn räknas inte in i solposten. Kontrollera att effektgivaren visar watt, inte ackumulerad energi i kWh.${sendLogBtn()}</div>` : "";
  return `<div style="margin-top:6px">${rows}</div>${flex}${steeringWarn}${solarWarn}
    <div class="note" style="margin-top:4px">Prisstyrning och eco-styrning är det EnergyWizard styr. Solposterna är vad solcellerna ger, och summan lägger ihop alla poster.</div>
    ${b.support_pending ? `<div class="note" style="margin-top:4px">Spotpriserna saknades för minst en månad med elstöd, och den är inte med i summan.</div>` : ""}`;
}
// Ren fintech-odometer (sifferhjul). Rullar lugnt vid första inladdning (två varv med fördröjning per siffra)
// och mjukt vid periodbyte (Idag / 7 dagar / Månad / Totalt). Respekterar prefers-reduced-motion.
const _odoPrev = {};
function renderOdometer(el, text, key, forceFromZero = false) {
  if (!el || !text) return;
  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const prev = forceFromZero ? null : _odoPrev[key];
  _odoPrev[key] = text;
  if (reduced) { el.textContent = text; return; }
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

function savAvgPillsHtml(b) {
  // Samma definition överallt: styrningens egen besparing (tajmning + spa) är huvudvärdet,
  // total nytta inkl. solel visas separat märkt. Under 30 räknade dygn ingen månadssiffra
  // (samlar data), 30–59 dygn uppskattad med dygnsantal, 60+ dygn fast värde.
  if (!b || !b.days) return "";
  const u = moneyUnit();
  const fmt = (v) => Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"));
  const level = b.level || (b.days >= 60 ? "fixed" : b.days >= 30 ? "estimated" : "collecting");
  if (level === "collecting") {
    return `<div class="w2-sav-pills"><span class="w2-sav-pill mut">samlar data, ${b.days} av 30 dygn</span></div>`;
  }
  const est = level === "estimated";
  const stMon = est ? b.steering_monthly_estimated_kr : b.steering_monthly_kr;
  const totMon = est ? b.total_monthly_estimated_kr : b.monthly_kr;
  if (stMon == null && totMon == null) return "";
  const stYr = est ? b.steering_yearly_estimated_kr : b.steering_yearly_kr;
  const suspect = b.steering_suspect;
  const stMonTxt = suspect && suspect.monthly_low_kr != null
    ? `${fmt(suspect.monthly_low_kr)}–${fmt(suspect.monthly_high_kr)} ${u}/mån`
    : stMon != null ? `≈ ${fmt(stMon)} ${u}/mån` : "";
  return `<div class="w2-sav-pills">
    ${stMonTxt ? `<span class="w2-sav-pill"><span>${est ? "Uppskattad styrningsbesparing" : "Styrningsbesparing"}</span> <span data-noi18n>${stMonTxt}</span></span>` : ""}
    ${stYr != null ? `<span class="w2-sav-pill mut" data-noi18n>≈ ${fmt(stYr)} ${u}/år</span>` : ""}
    ${totMon != null && (stMon == null || Math.round(totMon) !== Math.round(stMon)) ? `<span class="w2-sav-pill mut"><span>${est ? "total nytta inkl. solel (uppskattad)" : "total nytta inkl. solel"}</span> <span data-noi18n>≈ ${(b.price_contract && !b.price_contract.confirmed && (est ? b.price_contract.total_monthly_estimated_interval_kr : b.price_contract.monthly_interval_kr)) ? fmt((est ? b.price_contract.total_monthly_estimated_interval_kr : b.price_contract.monthly_interval_kr)[0]) + "–" + fmt((est ? b.price_contract.total_monthly_estimated_interval_kr : b.price_contract.monthly_interval_kr)[1]) : fmt(totMon)} ${u}/mån</span></span>` : ""}
    ${est ? `<span class="w2-sav-pill mut">${b.days} räknade dygn</span>` : ""}
    ${b.winter_rate ? `<span class="w2-sav-pill mut">vintertakt — överskattar året</span>` : ""}
  </div>`;
}

function contractIntervalHtml(b) {
  // Obekräftade pristillägg (planner-lärdom 3): total nytta är ett
  // intervall, aldrig en exakt siffra, tills ägaren bekräftat avtalet.
  const pc = b && b.price_contract;
  if (!pc || pc.confirmed || !pc.total_interval_kr) return "";
  return `<div class="hs-warn" style="margin-top:8px"><b>Obekräftade pristillägg</b>
    <div class="note">Total nytta visas som intervall: utan pristillägg till med obekräftade tillägg. Tilläggen kan vara standard eller kopierade från ett annat hus. Bekräfta ditt eget avtal så blir siffran exakt.</div>
    <button type="button" class="icobtn" data-contract-confirm style="margin-top:8px">Detta är mitt avtal</button></div>`;
}
function contractValTxt(b) {
  const pc = b && b.price_contract;
  if (pc && !pc.confirmed && pc.total_interval_kr) {
    const f = (v) => Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"));
    return `${f(pc.total_interval_kr[0])}–${f(pc.total_interval_kr[1])} ${moneyUnit()}`;
  }
  return null;
}
function wireContractConfirm(root, redraw) {
  root.querySelectorAll("[data-contract-confirm]").forEach((btn) => btn.onclick = async () => {
    try { await postJSON("api/price-contract/confirm", {}); toast("Sparat - pristilläggen är bekräftade"); redraw(); }
    catch (e) { toast(userErr(e)); }
  });
}

function savingsSinceStart(d) {
  const b = d.benefit, a = d.periods && d.periods.all;
  const sgn = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
  const col = (v) => (v >= 0 ? "var(--acc)" : "var(--bad)");
  if (b && b.items && (b.items.length > 1 || b.solar_suspect)) {
    const valTxt = contractValTxt(b) || `${sgn(b.total_kr)}${Math.abs(Math.round(b.total_kr)).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}`;
    const hasSupport = b.items.some((it) => it.key === "support");
    return `<div style="margin-top:10px;padding-top:8px;border-top:1px solid var(--line)"><span class="note">${hasSupport ? "Total nytta inkl. solel och uppskattat elstöd sedan start" : "Total nytta inkl. solel sedan start"}${b.since ? " (" + b.since + ")" : ""}</span>
      <div style="font-size:1.5rem;font-weight:800;color:${col(b.total_kr)};font-variant-numeric:tabular-nums"><span id="savnum2" data-val="${valTxt}" data-noi18n>${valTxt}</span></div>
      ${contractIntervalHtml(b)}${savAvgPillsHtml(b)}${benefitRowsHtml(b)}</div>`;
  }
  if (!a || !a.days) return "";
  const valTxt = `${sgn(a.saved_kr)}${Math.abs(Math.round(a.saved_kr)).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}`;
  return `<div style="margin-top:10px;padding-top:8px;border-top:1px solid var(--line)"><span class="note">Sparat sedan start${a.since ? " (" + a.since + ")" : ""}</span>
    <div style="font-size:1.4rem;font-weight:800;color:${col(a.saved_kr)};font-variant-numeric:tabular-nums"><span id="savnum2" data-val="${valTxt}" data-noi18n>${valTxt}</span></div>
    <div class="note">${a.days} dagar med data${a.pct != null ? ` · ${pctText(a.pct)} än ett vanligt hushåll` : ""}</div></div>`;
}

function savingsCardHtml(d) {
  const p = (d.periods && (d.periods[savingsPeriod] || d.periods.week)) || { days: 0 };
  const b = d.benefit;
  const useBenefitHero = savingsPeriod === "all" && b && b.items && b.items.length > 1;
  // #881: Sparat är bara tajmningen. Uppskattat elstöd är inte tack vare EnergyWizard och läggs inte på siffran.
  const shown = useBenefitHero ? b.total_kr : (p.saved_kr == null ? 0 : p.saved_kr);
  const pos = shown >= 0;
  const sign = shown > 0 ? "+" : shown < 0 ? "−" : "";
  const kr = (useBenefitHero && contractValTxt(b)) || `${sign}${Math.abs(Math.round(shown)).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}`;
  const pct = !useBenefitHero && p.pct != null ? ` <span style="font-size:1rem;font-weight:700;opacity:.8">(${p.pct > 0 ? "+" : ""}${p.pct.toFixed(0)} %)</span>` : "";
  const hasBenefitSupport = Boolean(b && b.items && b.items.some((it) => it.key === "support"));
  const sub = useBenefitHero
    ? `${hasBenefitSupport ? "Total ekonomisk nytta inkl. solel och uppskattat elstöd" : "Total ekonomisk nytta inkl. solel"} sedan ${b.since || "start"} · ${b.days} dagar med data`
    : (p.days
      ? `${p.kwh.toFixed(0)} kWh köpt för ${p.paid_kr.toFixed(0)} ${moneyUnit()}, mot ${(p.paid_kr + p.saved_kr).toFixed(0)} ${moneyUnit()} utan styrning (inkl. moms)${p.days > 1 ? ` · ${p.days} dagar med data` : ""}`
      : "Ingen mätdata för perioden än.");
  const title = useBenefitHero ? (hasBenefitSupport ? "Total ekonomisk nytta inkl. solel och uppskattat elstöd" : "Total ekonomisk nytta inkl. solel") : "Sparat genom smart tajmning";
  return `
    <div class="card" id="savingscard">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <h2 style="margin:0">💰 ${title}</h2>
        <div class="seg" id="savingsseg">${SAVINGS_PERIODS.map(([k, l]) => `<button data-p="${k}" class="${k === savingsPeriod ? "on" : ""}">${l}</button>`).join("")}</div>
      </div>
      <div style="font-size:2.2rem;font-weight:800;margin-top:10px;color:${pos ? "var(--acc)" : "var(--bad)"};font-variant-numeric:tabular-nums"><span id="savnum" data-val="${kr}" data-noi18n>${kr}</span>${pct}</div>
      ${useBenefitHero ? savAvgPillsHtml(b) : ""}
      <div class="note" style="margin-top:6px">${sub}</div>
      ${useBenefitHero ? contractIntervalHtml(b) : ""}
      ${useBenefitHero ? benefitRowsHtml(b) : savingsSinceStart(d)}
      ${hindsightHtml(d)}
      <div id="savingsbars" style="height:90px;margin-top:8px"></div>
      <div id="whypanel"></div>
    </div>`;
}

function hindsightHtml(d) {                        // bevisföring: facit i efterhand + varför-knapp
  const hs = d && d.hindsight;
  const btn = `<button class="link" id="whybtn">Varför gjorde huset så här?</button>`;
  if (!hs || hs.pct == null) return `<div class="note" style="margin-top:6px">${btn}</div>`;
  return `<div class="note" style="margin-top:6px"><span>Facit i efterhand</span>: <b data-noi18n>${hs.pct.toFixed(0)} %</b> <span>av bästa möjliga tajmning senaste dygn <span data-noi18n>(${hs.days})</span></span> ${btn}</div>`;
}
async function whyPanel(slot) {
  let d = null;
  try { d = await api("api/why"); } catch (e) { d = null; }
  const item = (it) => `<div class="note" style="margin-top:4px">${esc(it.icon || "")} <b>${esc(it.label || "")}</b> – ${esc(it.text || "")}</div>`;
  const cur = d && d.current && d.current.length ? d.current.map(item).join("") : `<div class="note">Inga beslut ännu. När motorn utvärderat huset visas besluten här.</div>`;
  const ch = d && d.changes && d.changes.length ? `<h4 style="margin-top:10px">Senaste beslutsväxlingarna</h4>` + d.changes.map((c) => `<div class="note" style="margin-top:6px"><b data-noi18n>${esc(String(c.at || "").slice(5, 16).replace("T", " "))}</b></div>` + (c.items || []).map(item).join("")).join("") : "";
  slot.innerHTML = `<div style="margin-top:8px"><h4>Varför gjorde huset så här?</h4>
    <div class="note">Samma köpta el och samma timpriser, billigaste timmarna i efterhand med timtak som dagens högsta timme. Komfort, batterislitage och solel ingår inte.</div>
    ${d && d.shadow ? `<div class="note" style="margin-top:6px">Skuggläge: besluten simuleras, ingenting skickas skarpt.</div>` : ""}
    ${cur}${ch}</div>`;
}

// Kostnad per dag och besparingsgrafer (costBars, savingsBars) ligger i static/charts.js.

async function mountSavings(slotId, tries = 0) {
  const slot = document.getElementById(slotId);
  if (!slot) return;
  let d;
  try { d = await api("api/savings"); } catch (e) { slot.innerHTML = ""; return; }
  if (!d.ok) { slot.innerHTML = ""; return; }
  const _all = d.periods && d.periods.all;
  _premiumSavedKr = _all && _all.days > 0 && _all.saved_kr != null ? _all.saved_kr : null;
  _premiumBenefit = d.benefit || null;
  document.querySelectorAll("[data-premium-saved]").forEach((el) => { el.innerHTML = premiumSavedInner(_premiumSavedKr, _premiumBenefit); });
  if (_premiumSavedKr != null && _premiumSavedKr > 0) document.querySelectorAll("[data-premium-remind-saved]").forEach((el) => { el.innerHTML = `<span>Du har sparat</span> <b data-noi18n>${Math.round(_premiumSavedKr).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} kr</b> <span>med smartstyrning hittills.</span>`; });
  const draw = () => {
    slot.innerHTML = savingsCardHtml(d);
    const numEl = slot.querySelector("#savnum");
    if (numEl) renderOdometer(numEl, numEl.dataset.val, slotId);
    const numEl2 = slot.querySelector("#savnum2");
    if (numEl2) renderOdometer(numEl2, numEl2.dataset.val, slotId + "_total");
    const days = Array.isArray(d.days) ? d.days : [];
    const n = savingsPeriod === "today" ? 1 : savingsPeriod === "week" ? 7 : days.filter((r) => d.today && r.day && r.day.startsWith(d.today.slice(0, 7))).length;
    savingsBars("savingsbars", days.slice(-Math.max(n, 7)));
    wireContractConfirm(slot, () => mountSavings(slotId));
    const wb = slot.querySelector("#whybtn");
    if (wb) wb.onclick = () => whyPanel(slot.querySelector("#whypanel"));
    slot.querySelectorAll("#savingsseg button").forEach((b) => b.onclick = () => {
      savingsPeriod = b.dataset.p;
      try { localStorage.setItem("ew_savings_period", savingsPeriod); } catch (e) { /* privat läge */ }
      draw();
    });
  };
  draw();
  const warming = !d.benefit || (d.periods && d.periods.support_pending);
  if (tries < 6 && warming) setTimeout(() => { if (document.getElementById(slotId)) mountSavings(slotId, tries + 1); }, 3000);
  return d;
}

// ---------- Planen framåt i klartext (inspirerat av FTW:s plan brief) ----------
// Beskriver motorns egen plan - elbilens laddpass och värmepumpens grundläge enligt
// elpriset (smartbox/plan_brief.py). Inga nya beslut fattas här.
// Solprognos per dygn (smartbox/solar_days.py): samma timprognos som motorn planerar efter.
function sunDaysHtml(sd) {
  if (!sd || sd.today_kwh == null) return "";
  const f = (v) => v == null ? "–" : (v >= 10 ? v.toFixed(0) : fmt(v, 1, ""));
  const tile = (label, v, sub) => `<div class="stat" style="flex:1;min-width:110px;padding:10px 12px">
      <div class="note">${label}</div><div style="font-size:1.25rem;font-weight:700">${f(v)} <span class="note">kWh</span></div>
      ${sub ? `<div class="note">${sub}</div>` : ""}</div>`;
  const today = [sd.today_left_kwh != null ? `${f(sd.today_left_kwh)} kvar` : "", sd.produced_today_kwh != null ? `${f(sd.produced_today_kwh)} hittills` : ""].filter(Boolean).join(" · ");
  return `<div style="margin:0 0 10px"><div class="note" style="margin-bottom:6px">☀️ Solprognos</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">${tile("Idag", sd.today_kwh, today)}${tile("Imorgon", sd.tomorrow_kwh)}${sd.day_after_kwh != null ? tile("I övermorgon", sd.day_after_kwh) : ""}</div></div>`;
}

// ---------- Planklockan (idé från FTW, egen implementation) ----------
// De kommande 24 timmarna som en urtavla: ett streck per kvart, färgat efter priset (grönt billigt, rött dyrt),
// visaren på nu. Ringar innanför: värmepumpen laddar huset, elbilarna laddar, batteriet laddar/laddar ur.
// Under: en remsa för de närmaste 12 timmarna och bilarnas mål. Spot/totalt växlar priset (totalt = inkl.
// moms, nätavgift och skatt, samma som motorn räknar med). Bara visning - inga nya beslut fattas här.
let clockPriceMode = localStorage.getItem("ew_clock_price") || "total";
const CLOCK_COL = { cheap: "#1E7A4C", mid: "#1D6FB8", dear: "#D97706", heat: "#D97706", charge: "#1D6FB8", discharge: "#B45309",
  hold: "#52697D", idle: "#94A9BB", standby: "#94A9BB", export: "#0F4C81" };   // #955 Nordisk blå, amber varning, grönt bara status/billigt   // export = laddar ur och säljer överskottet (egen färg, Anders på Discord)
const CAR_COL = ["#1D6FB8", "#0F4C81", "#4C9BDD", "#52697D"];
const kr = (v) => fmt(v, 2, "");
// Legionella: när varmvattnet senast nådde temperaturen (värmepumpssidan)
function legLast(iso) {
  if (!iso) return "Inte uppnådd de senaste 90 dygnen.";
  const t = new Date(iso), days = Math.floor((Date.now() - t.getTime()) / 86400000);
  const when = t.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });
  return days >= 1 ? `Senast uppnådd ${when}, ${days} dygn sedan.` : `Senast uppnådd ${when}.`;
}
const hhmm = (t) => new Date(t).toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE"), { hour: "2-digit", minute: "2-digit" });

function priceColor(p, lo, hi) {
  if (hi - lo < 1e-6) return CLOCK_COL.mid;
  const x = (p - lo) / (hi - lo);
  return x < 0.33 ? CLOCK_COL.cheap : x < 0.66 ? CLOCK_COL.mid : CLOCK_COL.dear;
}

function planClockHtml(d) {
  if (!d.prices || !d.prices.length) return "";
  const C = 170, now = new Date(d.now), key = clockPriceMode === "spot" ? "spot" : "total";
  const ang = (t) => { const x = new Date(t); return ((x.getHours() + x.getMinutes() / 60) / 24) * 2 * Math.PI - Math.PI / 2; };
  const pt = (a, r) => [C + r * Math.cos(a), C + r * Math.sin(a)];
  const vals = d.prices.map((p) => p[key]), lo = Math.min(...vals), hi = Math.max(...vals);
  let ticks = "";
  d.prices.forEach((p) => {
    const a = ang(p.t), [x1, y1] = pt(a, 122), [x2, y2] = pt(a, 150);
    ticks += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="${priceColor(p[key], lo, hi)}" stroke-width="5.2" stroke-linecap="round"><title>${hhmm(p.t)} · ${kr(p[key])} ${moneyUnit()}/kWh</title></line>`;
  });
  const end24 = new Date(now.getTime() + 24 * 3600e3);
  const arc = (start, end, r, col, w, title) => {
    const s = new Date(Math.max(new Date(start), now)), e = new Date(Math.min(new Date(end), end24));
    if (e <= s) return "";
    let a0 = ang(s), a1 = ang(e);
    if (a1 <= a0) a1 += 2 * Math.PI;
    const [x0, y0] = pt(a0, r), [xe, ye] = pt(a1, r), large = a1 - a0 > Math.PI ? 1 : 0;
    return `<path d="M${x0.toFixed(1)} ${y0.toFixed(1)} A${r} ${r} 0 ${large} 1 ${xe.toFixed(1)} ${ye.toFixed(1)}" fill="none" stroke="${col}" stroke-width="${w}" stroke-linecap="round"><title>${esc(title)}</title></path>`;
  };
  const cars = [...new Set(d.items.filter((i) => i.kind === "ev").map((i) => i.car))];
  const rings = [];
  if (d.items.some((i) => i.kind === "heat")) rings.push({ kind: "heat" });
  cars.forEach((c, k) => rings.push({ kind: "ev", car: c, col: CAR_COL[k % CAR_COL.length] }));
  if (d.items.some((i) => i.kind === "battery")) rings.push({ kind: "battery" });
  let ringSvg = "";
  rings.slice(0, 4).forEach((rg, k) => {
    const r = 106 - k * 15;
    ringSvg += `<circle cx="${C}" cy="${C}" r="${r}" fill="none" stroke="var(--line)" stroke-width="8"/>`;
    d.items.filter((i) => i.kind === rg.kind && (rg.kind !== "ev" || i.car === rg.car)).forEach((i) => {
      if (rg.kind === "heat" && i.mode !== "CHEAP") return;
      const col = rg.kind === "heat" ? CLOCK_COL.heat : rg.kind === "ev" ? rg.col : (CLOCK_COL[i.action] || CLOCK_COL.hold);
      ringSvg += arc(i.start, i.end, r, col, 8, `${i.title} ${i.when}`);
    });
  });
  let labels = "";
  [0, 3, 6, 9, 12, 15, 18, 21].forEach((h) => {
    const a = (h / 24) * 2 * Math.PI - Math.PI / 2, [x, y] = pt(a, 162), big = h % 6 === 0;
    labels += `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle" font-size="${big ? 12 : 10}" font-weight="${big ? 700 : 400}" fill="var(--mut)">${String(h).padStart(2, "0")}</text>`;
  });
  const an = ang(now), [hx, hy] = pt(an, 152);
  const cur = d.prices.find((p) => new Date(p.t) <= now && now < new Date(new Date(p.t).getTime() + 15 * 60e3)) || d.prices[0];
  const hand = `<line x1="${(C + 58 * Math.cos(an)).toFixed(1)}" y1="${(C + 58 * Math.sin(an)).toFixed(1)}" x2="${hx.toFixed(1)}" y2="${hy.toFixed(1)}" stroke="var(--txt)" stroke-width="2.5" stroke-linecap="round" opacity=".85"/>
    <circle cx="${hx.toFixed(1)}" cy="${hy.toFixed(1)}" r="5" fill="var(--txt)"/>`;
  const cr = Math.max(30, 106 - Math.min(rings.length, 4) * 15 - 6);
  const center = `<circle cx="${C}" cy="${C}" r="${cr}" fill="var(--bg)"/><circle cx="${C}" cy="${C}" r="${cr}" fill="var(--card2)"/>
    <text x="${C}" y="${C - 2}" text-anchor="middle" font-size="26" font-weight="800" fill="${priceColor(cur[key], lo, hi)}">${kr(cur[key])}</text>
    <text x="${C}" y="${C + 18}" text-anchor="middle" font-size="11" fill="var(--mut)">${moneyUnit()}/kWh ${key === "spot" ? "spot" : "totalt"}</text>`;
  const legend = [["Billigt", CLOCK_COL.cheap], ["Mellan", CLOCK_COL.mid], ["Dyrt", CLOCK_COL.dear]].map(([t, c]) =>
    `<span style="display:inline-flex;align-items:center;gap:5px;margin-right:12px"><span style="width:10px;height:10px;border-radius:3px;background:${c}"></span>${t}</span>`).join("")
    + rings.slice(0, 4).map((rg) => {
      const [t, c] = rg.kind === "heat" ? ["Värmepumpen laddar huset", CLOCK_COL.heat] : rg.kind === "ev" ? [`${rg.car.charAt(0).toUpperCase() + rg.car.slice(1)} laddar`, rg.col]
        : ["Batteriet", CLOCK_COL.charge];
      return `<span style="display:inline-flex;align-items:center;gap:5px;margin-right:12px"><span style="width:14px;height:4px;border-radius:2px;background:${c}"></span>${t}</span>`;
    }).join("")
    + [["discharge", "Laddar ur (eget bruk)"], ["export", "Laddar ur och säljer"], ["standby", "Standby"]].filter(([a]) => d.items.some((i) => i.kind === "battery" && i.action === a))
      .map(([a, t]) => `<span style="display:inline-flex;align-items:center;gap:5px;margin-right:12px"><span style="width:14px;height:4px;border-radius:2px;background:${CLOCK_COL[a]}"></span>${t}</span>`).join("");
  const svg = `<svg viewBox="0 0 340 340" style="width:100%;max-width:340px;height:auto;display:block;margin:0 auto" role="img" aria-label="Planklocka: de kommande 24 timmarna">${labels}${ticks}${ringSvg}${hand}${center}</svg>`;
  return `<div class="planclock" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:16px;align-items:center;margin:4px 0 14px">
      <div>${svg}<div class="note" style="text-align:center;margin-top:6px">${legend}</div>
        <div style="display:flex;justify-content:center;gap:6px;margin-top:8px">
          <button class="icobtn" data-clockprice="total"${key === "total" ? ` style="border-color:var(--acc);color:var(--acc)"` : ""}>Totalt pris</button>
          <button class="icobtn" data-clockprice="spot"${key === "spot" ? ` style="border-color:var(--acc);color:var(--acc)"` : ""}>Spotpris</button></div></div>
      <div>${planStripHtml(d, now)}</div>
    </div>`;
}

// Remsan: de närmaste 12 timmarna, en rad per sak som planeras, med rutor "Ladda 01:00–03:45".
// Batteriraden i planklockan: "Laddar ur till 09:45 · 80→35 % · 8,6 kWh · toppris 4,31 kr" (önskemål från HannesB).
const BAT_VERB = { charge: "Laddar", discharge: "Laddar ur", export: "Laddar ur och säljer", hold: "Sparas", idle: "Vilar", standby: "Standby" };
function batteryLaneText(i, now) {
  const on = new Date(i.start) <= now;
  const verb = BAT_VERB[i.action] || "Batteri";
  const parts = on ? [`${verb} till ${hhmm(new Date(i.end))}`] : [verb, i.when];
  if (i.soc_from != null && i.soc_to != null && i.soc_from !== i.soc_to) parts.push(`${i.soc_from}→${i.soc_to} %`);
  else if (i.soc_to != null) parts.push(`${i.soc_to} %`);
  if (i.kwh) parts.push(`${String(i.kwh).replace(".", ",")} kWh`);
  if (i.price_peak != null) parts.push(`${i.action === "discharge" || i.action === "export" ? "toppris" : "lägsta pris"} ${i.price_peak.toFixed(2).replace(".", ",")} ${moneyUnit()}`);
  return parts.map((p) => `<span>${esc(p)}</span>`).join(" · ");   // en textnod per del, så att översättningen hittar dem
}

function planStripHtml(d, now) {
  const end = new Date(now.getTime() + 12 * 3600e3), span = end - now;
  const pos = (t) => Math.max(0, Math.min(100, ((new Date(t) - now) / span) * 100));
  const cars = [...new Set(d.items.filter((i) => i.kind === "ev").map((i) => i.car))];
  const lanes = [];
  if (d.items.some((i) => i.kind === "heat")) lanes.push(["🌡️", "Värmepump", (i) => i.kind === "heat" && i.mode === "CHEAP", () => CLOCK_COL.heat]);
  cars.forEach((c, k) => lanes.push(["🚗", c.charAt(0).toUpperCase() + c.slice(1), (i) => i.kind === "ev" && i.car === c, () => CAR_COL[k % CAR_COL.length]]));
  if (d.items.some((i) => i.kind === "battery")) lanes.push(["🔋", "Batteri", (i) => i.kind === "battery", (i) => CLOCK_COL[i.action] || CLOCK_COL.hold]);
  const rows = lanes.map(([ico, name, match, col]) => {
    const segs = d.items.filter(match).filter((i) => new Date(i.end) > now && new Date(i.start) < end).map((i) => {
      const l = pos(i.start), w = Math.max(1.5, pos(i.end) - l);
      return `<div title="${esc(i.title + " " + i.when)}" style="position:absolute;left:${l}%;width:${w}%;top:0;bottom:0;border-radius:6px;background:${col(i)};opacity:.85"></div>`;
    }).join("");
    const next = d.items.filter(match).find((i) => new Date(i.end) > now);
    const txt = next ? (next.kind === "battery" ? batteryLaneText(next, now) : `${esc(next.title.replace(/^\S+\s/, ""))} · ${esc(next.when)}`) : "Inget planerat";
    return `<div style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;gap:8px;font-size:.92rem">
        <span style="white-space:nowrap"><b>${ico} ${esc(name)}</b></span><span class="note" style="text-align:right;min-width:0">${txt}</span></div>
      <div style="position:relative;height:14px;margin-top:5px;border-radius:7px;background:var(--line)">${segs}</div></div>`;
  }).join("");
  const ticks = [0, 3, 6, 9, 12].map((h) => {
    const t = new Date(now.getTime() + h * 3600e3);
    return `<span style="position:absolute;left:${(h / 12) * 100}%;transform:translateX(${h === 0 ? "0" : h === 12 ? "-100%" : "-50%"})">${h === 0 ? "nu" : hhmm(t)}</span>`;
  }).join("");
  const goals = (d.car_goals || []).map((g) => {
    const day = new Date(g.at).toDateString() === now.toDateString() ? "" : goalDay(g.at) + " ";
    const off = g.plugged === false;
    return `<div class="stat" style="padding:8px 12px;flex:1;min-width:140px${off ? ";opacity:.6" : ""}"><div class="note">🚗 ${esc(g.car.charAt(0).toUpperCase() + g.car.slice(1))}${off ? " · 🔌 inte ansluten" : ""}</div>
      <div style="font-weight:700">${off ? `Mål ${g.soc != null ? g.soc + " % " : ""}${day}${hhmm(g.at)}` : `${g.soc != null ? g.soc + " % " : ""}klar ${day}${hhmm(g.at)}`}</div>
      ${off ? `<div class="note">Laddar när kabeln sätts i</div>` : ""}</div>`;
  }).join("");
  return `<div class="note" style="margin-bottom:8px">De närmaste 12 timmarna</div>${rows || `<div class="note">Inget planerat.</div>`}
    <div class="note" style="position:relative;height:16px;font-size:.75rem">${ticks}</div>
    ${goals ? `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">${goals}</div>` : ""}`;
}

function decisionHeadlineHtml(text) {
  const source = String(text || "");
  const at = source.indexOf(": ");
  if (at < 0) return esc(source);
  return `<span>${esc(source.slice(0, at + 1))}</span> <span>${esc(source.slice(at + 2))}</span>`;
}


// ---------- Premiumplaneringen syns (#1119) ----------
// Remsa överst i plankortet: premiumanvändaren ser direkt att planeringen
// arbetar, när den senast räknade och vad som planerats härnäst (raderna
// nedanför). Läget kommer ur bryggans sparade bevis (planner_status.py) -
// "arbetar" sägs bara när en färsk plan faktiskt räknats, annars ärligt
// väntar/misslyckades/pausad och att den lokala grunden styr. Gratis:
// lugnt vad premium tillför, utan att grunden känns låst.
function premiumTimeHtml(iso, label) {
  if (!iso) return "";
  const t = new Date(iso);
  if (!Number.isFinite(+t)) return "";
  const hhmm = new Intl.DateTimeFormat(((window.I18N && window.I18N.locale) || "sv-SE"), { timeZone: houseTz(), hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(t);
  const sameDay = new Intl.DateTimeFormat("en-CA", { timeZone: houseTz() }).format(t) === houseToday();
  const day = sameDay ? "" : new Intl.DateTimeFormat(((window.I18N && window.I18N.locale) || "sv-SE"), { timeZone: houseTz(), day: "numeric", month: "short" }).format(t) + " ";
  return `<span>${label.replace("{tid}", esc(day + hhmm))}</span>`;
}

// Fallback syns med orsak (planner-lärdom 6): även när planeraren hunnit
// återhämta sig visas senaste avbrottet ett dygn, annars är det osynligt
// att den lokala grunden styrde (Emil 2026-12-23, fallback kl 00:42).
function premiumFallbackCauseHtml(planner) {
  const texts = {
    timeout: "Orsak: planeraren svarade inte i tid (timeout).",
    unreachable: "Orsak: planeraren gick inte att nå.",
    http: "Orsak: planeraren svarade med ett fel (HTTP).",
    invalid: "Orsak: planerarens svar gick inte att lita på och avvisades.",
    payment: "Orsak: prenumerationen är inaktiv.",
    starting: "Orsak: planeraren höll på att starta.",
    incompatible: "Orsak: planeraren och huset talar olika kontraktversioner, så planen avvisades.",
    stale: "Orsak: planen var för gammal och avvisades i stället för att användas.",
    error: "Orsak: ett fel gjorde att planeringen inte kunde räknas.",
  };
  return `<span>${texts[planner && planner.last_fallback_why] || texts.error}</span>`;
}
function premiumFallbackNoteHtml(planner) {
  if (!planner || !planner.fallback_recent || planner.fallback_active) return "";
  return `<div class="note" style="margin-top:6px">${premiumTimeHtml(planner.last_fallback_at, "Senaste avbrott kl {tid}.")} ${premiumFallbackCauseHtml(planner)} <span>Den lokala grunden styrde då. Premiumplaneringen arbetar igen.</span></div>`;
}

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
function premiumStripHtml(planner, items, hideReminder) {
  if (!planner || !planner.state) return "";
  const st = planner.entitled && !planner.opt_out && (planner.state === "inactive" || planner.state === "payment_required") ? "waiting" : planner.state; // admin/premium/vip/beta ser aldrig sälj-/pauskortet
  const next = (items || []).find((i) => !i.active) || (items || [])[0];
  const nextHtml = next && (st === "working" || st === "shadow_working")
    ? `<div style="margin-top:6px"><span>Härnäst i planen:</span> <b>${esc(next.title)}</b> <span class="note">${esc(next.when)}${next.detail ? " · " + String(next.detail).split(" · ").map((part) => `<span>${esc(part)}</span>`).join(" · ") : ""}</span></div>` : "";
  const shadowHouse = planner.shadow_house
    ? `<div class="note" style="margin-top:6px"><span>Huset är i skuggläge: planen visas bara som simulering och inget styrs än.</span></div>` : "";
  let badge, body;
  if (st === "working") {
    badge = `<span class="badge on">✨ <span>Premiumplaneringen arbetar</span></span>`;
    body = `<div style="margin-top:6px">${premiumTimeHtml(planner.last_ok_at, "Senaste plan räknades kl {tid}.")} <span>Den planerar hela huset efter elpris, sol, väder och komfort. Säkerhetsspärrarna körs alltid lokalt hemma hos dig.</span></div>${nextHtml}
      <div class="note" style="margin-top:6px"><span>Nyttan av styrningen syns i kortet nedan, separat från sol och elstöd. Total nytta märks alltid som total nytta.</span></div>${premiumFallbackNoteHtml(planner)}`;
  } else if (st === "shadow_working") {
    badge = `<span class="badge on">✨ <span>Premiumplaneringen jämför i bakgrunden</span></span>`;
    body = `<div style="margin-top:6px">${premiumTimeHtml(planner.last_ok_at, "Senaste jämförelse kl {tid}.")} <span>Den styr inte huset än — den lokala grunden styr, och jämförelsen visar vad premium hade gjort.</span></div>${nextHtml}${premiumFallbackNoteHtml(planner)}`;
  } else if (st === "waiting" || st === "shadow_waiting") {
    badge = `<span class="badge off">✨ <span>Premiumplaneringen är påslagen</span></span>`;
    body = `<div style="margin-top:6px"><span>${st === "shadow_waiting" ? "Ingen jämförelse har gjorts än. Den lokala grunden styr huset som vanligt." : "Ingen plan har räknats än. Den lokala grunden styr huset tills första planen är klar."}</span></div>`;
  } else if (st === "starting" || st === "shadow_starting") {
    badge = `<span class="badge off">✨ <span>Premiumplaneringen startar</span></span>`;
    body = `<div style="margin-top:6px"><span>Den lokala grunden styr huset tills första planen är klar.</span></div>`;
  } else if (st === "failed" || st === "shadow_failed" || st === "stale" || st === "shadow_stale") {
    badge = `<span class="badge warn">⚠️ <span>Premiumplaneringen svarar inte just nu</span></span>`;
    body = `<div style="margin-top:6px">${st.endsWith("stale") ? premiumTimeHtml(planner.last_ok_at, "Senaste plan räknades kl {tid}.") + " " : ""}<span>Den lokala grunden styr huset just nu, och säkerhetsspärrarna är alltid lokala.</span></div><div class="note" style="margin-top:6px">${premiumTimeHtml(planner.last_fallback_at, "Föll tillbaka till den lokala grunden kl {tid}.")} ${premiumFallbackCauseHtml(planner)}</div>`;
  } else if (st === "payment_required") {
    badge = `<span class="badge warn">⚠️ <span>Premiumplaneringen är pausad</span></span>`;
    body = `<div style="margin-top:6px"><span>Prenumerationen är inaktiv.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span></div>`;
  } else if (planner.opt_out) {
    badge = `<span class="badge off">✨ <span>Molnplaneringen är avstängd</span></span>`;
    body = `<div style="margin-top:6px"><span>Du har stängt av molnplaneringen. Den lokala grunden styr huset, och säkerhetsspärrarna är alltid lokala.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span></div>`;
  } else if (st === "inactive" && planner.auto_pending) {
    badge = `<span class="badge off">✨ <span>Premiumplaneringen</span></span>`;
    body = `<div style="margin-top:6px"><span>Molnplaneringen kopplas på automatiskt, anonymt och utan e-post. Den är inte kopplad än, så ingen molnplan finns än — den lokala grunden styr huset och EnergyWizard försöker igen automatiskt.</span></div>`;
  } else {
    badge = `<span class="badge off">✨ <span>Premiumplaneringen</span></span>`;
    body = `<div style="margin-top:6px"><span>Det här är den fria lokala grunden — den är inte låst och fortsätter styra huset utan premium.</span></div>
      <div class="note" style="margin-top:6px"><span>Premiumplaneringen planerar hela huset efter elpris, sol, väder och komfort och får alltid de senaste förbättringarna. Gratis under öppen beta, låg avgift på sikt.</span></div>`;
  }
  const cloudOn = ["working", "waiting", "starting", "failed", "stale", "payment_required"].includes(st);
  const salesHtml = premiumSalesHtml(planner, _premiumSavedKr, _premiumBenefit);
  const manageHtml = premiumManageHtml(planner, _premiumSavedKr, _premiumBenefit);
  const cloudNote = cloudOn && !salesHtml && !manageHtml
    ? `<div class="note" style="margin-top:6px"><span>Molnplaneringen är på från början, anonymt och utan e-post. Gratis under öppen beta, låg avgift på sikt.</span> <span>Säkerhetsspärrarna körs alltid lokalt hemma hos dig, och lås, larm och garage rörs aldrig.</span></div>` : "";
  // EN brytare (Emil 2026-12-27): statusen är aktiv styrning på/av —
  // på kräver skarpt hus OCH aktiv molnplanering, annars skuggläge.
  const aktiv = cloudOn && st !== "payment_required" && !planner.shadow_house;
  const aktivBadge = aktiv
    ? `<span class="badge on">⚡ <span>Aktiv styrning på</span></span>`
    : `<span class="badge off">🕶️ <span>Aktiv styrning är av</span></span>`;
  const optBtn = planner.env_locked ? ""
    : cloudOn ? `<button class="icobtn" data-planner-opt="opt-out" style="margin-top:8px"><span>Stäng av aktiv styrning</span></button>`
    : st === "inactive" ? `<button class="icobtn" data-planner-opt="opt-in" style="margin-top:8px"><span>Slå på aktiv styrning</span></button>` : "";
  return `${hideReminder ? "" : premiumDailyReminderHtml(planner, _premiumSavedKr)}<div id="premiumstrip" style="border:1px solid var(--line);border-left:3px solid var(--acc);background:var(--soft);border-radius:10px;padding:10px 12px;margin:4px 0 12px;overflow-wrap:anywhere">
    <div style="display:flex;gap:6px;flex-wrap:wrap">${aktivBadge}${badge}</div>${body}${shadowHouse}${salesHtml}${manageHtml}${cloudNote}${optBtn}</div>`;
}

// Ägarens EN brytare (Emil 2026-12-27): av = moln av + skuggläge
// (servern sätter båda), på = molnet kopplas på och verifieringen
// startar aktiv styrning — opt-in ensam slår aldrig på skarpt.
async function plannerOptToggle(action, btn) {
  btn.disabled = true;
  try {
    await api("api/planner/" + action, { method: "POST", body: "{}" });
    toast(action === "opt-out" ? "Aktiv styrning är avstängd. Huset är i skuggläge och ingenting styrs." : "Molnplaneringen är påslagen. Verifiera för att starta aktiv styrning.");
    if (window.refreshSharpButton) window.refreshSharpButton();
    if (action === "opt-in" && window.openVerification) { window.openVerification(); return; }
    if (currentPage === "om") renderOm();
    else if (currentPage === "oversikt") renderOversikt();
    else location.reload();
  } catch (e) {
    toast(userErr(e));
    btn.disabled = false;
  }
}
// Guard som hjälplyssnaren längre ned: kortfunktionerna körs också i
// node-testharness utan document (test_ui_translations).
if (typeof document !== "undefined" && document.addEventListener) {
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-planner-opt]");
    if (b) plannerOptToggle(b.dataset.plannerOpt, b);
  });
}

function planCardHtml(d, planner) {
  // Tid och text sida vid sida när det får plats, annars tiden ovanför (förut bröts texten i en smal kolumn).
  const row = (i, hidden) => `
    <div class="planrow"${hidden ? " hidden" : ""} style="display:flex;flex-wrap:wrap;column-gap:14px;row-gap:2px;padding:9px 0;border-top:1px solid var(--line)${i.active ? ";font-weight:600" : ""}">
      <div style="flex:0 0 auto;min-width:150px;white-space:nowrap;font-variant-numeric:tabular-nums">${i.active ? `<span class="badge on" style="margin-right:6px">Nu</span>` : ""}${esc(i.when)}</div>
      <div style="flex:1 1 240px;min-width:0"><div>${esc(i.title)}</div><div class="note">${String(i.detail || "").split(" · ").map(part => `<span>${esc(part)}</span>`).join(" · ")}</div></div>
    </div>`;
  const SHOW = 4;
  const items = d.items || [];
  const rows = items.map((i, k) => row(i, k >= SHOW)).join("")
    + (items.length > SHOW ? `<button class="icobtn" style="margin-top:8px" onclick="this.parentElement.querySelectorAll('.planrow[hidden]').forEach(r=>r.hidden=false);this.remove()">Visa alla (${items.length})</button>` : "");
  return `
    <div class="card">
      <h2>🗓️ Planen framåt</h2>
      ${premiumStripHtml(planner, items, !!premiumTopReminderHtml(planner))}
      <div style="font-size:1.02rem;margin:4px 0 10px">${(d.headline_parts || (d.headline ? [d.headline] : [])).map(part => `<span>${esc(part)}</span>`).join("")}</div>
      ${window.EWPlanView ? `<div class="ewpcslot" style="margin:6px 0 14px"></div>` : planClockHtml(d)}
      ${sunDaysHtml(d.solar_days)}
      ${rows || ""}
      ${items.length && d.note ? `<div class="note" style="margin-top:8px">${esc(d.note)}</div>` : ""}
    </div>`;
}

async function mountPlan(slotId, planner) {
  const slot = document.getElementById(slotId);
  if (!slot) return;
  try {
    const d = await api("api/plan");
    slot.innerHTML = d.ok ? planCardHtml(d, planner) : `<div class="card"><h2>🗓️ Planen framåt</h2>${premiumStripHtml(planner, [], !!premiumTopReminderHtml(planner))}</div>`;
    const pcs = slot.querySelector(".ewpcslot");
    if (pcs) api("api/planclock").then((pc) => { if (pc && pc.ok) EWPlanView.mount(pcs, pc, { lang: (window.I18N && I18N.lang) || "sv", unit: moneyUnit(), defaultMode: "clock" }); }).catch(() => {});
    slot.querySelectorAll("[data-clockprice]").forEach((b) => b.onclick = () => {
      clockPriceMode = b.dataset.clockprice; localStorage.setItem("ew_clock_price", clockPriceMode); mountPlan(slotId, planner);
    });
  } catch (e) { slot.innerHTML = `<div class="card"><h2>🗓️ Planen framåt</h2>${premiumStripHtml(planner, [], !!premiumTopReminderHtml(planner))}<div class="note">Kunde inte läsa planen just nu (${esc(userErr(e))}).</div>${sendLogBtn()}</div>`; }
}

// ---------- Just nu: levande energiflöde (bara det huset har) ----------
// Huset i mitten, källor till vänster (sol, nät, batteri), förbrukare till höger. Prickarnas fart
// följer effekten, riktningen visar köp/sälj. Inaktivt tonas ned. Klick öppnar enhetens sida.
const FLOW_COL = { sol: "#D97706", nat: "#1D6FB8", natut: "#1E7A4C", batteri: "#0F4C81", varmepump: "#D97706", varmvatten: "#4C9BDD", spabad: "#52697D", ev: "#1D6FB8" };
const reduceMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };
let flowTimer = null;

function batteryUpcomingHtml(items) {
  return (items || []).map((item) => {
    const dates = new Intl.DateTimeFormat(({sv:((window.I18N && window.I18N.locale) || "sv-SE"), en:"en-GB", cs:"cs-CZ"})[window.I18N?.lang] || ((window.I18N && window.I18N.locale) || "sv-SE"), {
      timeZone: typeof houseTz === "function" ? houseTz() : "Europe/Stockholm", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    });
    const start = new Date(item.start), end = new Date(item.end);
    if (!Number.isFinite(+start) || !Number.isFinite(+end) || end <= start) return "";
    return `<div class="note"><span>${item.active ? "Pågår enligt planen" : "Nästa planerade pass"}</span> · <span>${esc(item.title)}</span> · <span data-noi18n>${esc(dates.formatRange(start, end))}</span></div>`;
  }).join("");
}

// "Så räknar planen": batteriets planantaganden med källa per värde
// (smartbox/battery_plan_view.py). Standardvärden märks - de är inte husets egna.
function batteryPlanViewHtml(p) {
  if (!p || !p.has_battery) return "";
  const tr = (s) => I18N.tr(s);
  const src = (s) => s === "standard" ? ` (${tr("standard")})` : s === "learned" ? ` (${tr("inlärt")})` : s === "measured" ? ` (${tr("uppmätt")})` : "";
  const parts = [];
  if (p.energy_kwh != null) parts.push(`${tr("energi i batteriet")} ${fmt(p.energy_kwh, 1, " kWh")}`);
  if (p.capacity_kwh != null) parts.push(`${tr("kapacitet")} ${fmt(p.capacity_kwh, 1, " kWh")}${src(p.capacity_source)}`);
  else parts.push(tr("kapaciteten är okänd, så energin i kWh kan inte räknas och planen kan inte styra batteriet"));
  if (p.efficiency != null) parts.push(`${tr("verkningsgrad")} ${fmt(p.efficiency * 100, 0, " %")}${src(p.efficiency_source)}`);
  if (p.charge_kw != null) parts.push(`${tr("max laddning")} ${fmt(p.charge_kw, 1, " kW")}${src(p.charge_source)}${p.charge_plan_kw != null && p.charge_plan_kw < p.charge_kw ? ` (${tr("planen schemalägger laddning med")} ${fmt(p.charge_plan_kw, 1, " kW")})` : ""}`);
  if (p.discharge_kw != null) parts.push(`${tr("max urladdning")} ${fmt(p.discharge_kw, 1, " kW")}${src(p.discharge_source)}`);
  if (p.reserve_soc != null) parts.push(`${tr("reserv")} ${fmt(p.reserve_soc, 0, " %")}${src(p.reserve_source)}${p.discharge_floor_soc != null && p.discharge_floor_soc > p.reserve_soc ? ` (${tr("urladdning stoppar vid")} ${fmt(p.discharge_floor_soc, 0, " %")})` : ""}`);
  if (p.ceiling_soc != null) parts.push(`${tr("laddtak")} ${fmt(p.ceiling_soc, 0, " %")}${src(p.ceiling_source)}`);
  return `<div class="note" style="margin-top:6px" data-noi18n><b>${esc(tr("Så räknar planen"))}:</b> ${esc(parts.join(" · "))}</div>`;
}

// #256: senaste batterikommandots utfall i klartext. Transport som
// accepterade är inte bevis för att batteriet rörde sig; obekräftat sägs
// rakt ut, och skuggläge låtsas aldrig att något skickades.
function batteryCommandHtml(cmd) {
  if (!cmd || !cmd.state) return "";
  const state = {
    physically_applied: "Batteriet följde senaste ordern (uppmätt effekt)",
    failed: "Batteriet följde inte senaste ordern",
    unconfirmed: "Senaste batteriordern är obekräftad",
    sent: "Senaste batteriordern skickades",
    reference_verified: "Senaste batteriordern återlästes från batteriet",
    protocol_acknowledged: "Batteriet bekräftade senaste ordern",
    superseded: "Senaste batteriordern ersattes av ett nyare beslut",
    queued: "Batteriorder köad",
  }[cmd.state];
  if (!state) return "";
  const reason = {
    shadow_mode_no_physical_command: "Skuggläge: inget fysiskt kommando skickades.",
    fresh_post_send_measurement_unavailable: "Ingen färsk mätning efter skickandet, så utfallet går inte att bevisa.",
    measured_wrong_direction: "Uppmätt effekt gick åt fel håll.",
    measured_insufficient_response: "Uppmätt effekt var för liten.",
    measured_excessive_response: "Uppmätt effekt var för stor.",
    measured_response_outside_tolerance: "Uppmätt effekt låg utanför toleransen.",
    transport_not_confirmed: "Skrivningen bekräftades inte.",
    settling: "Väntar på att batteriet hinner reagera.",
    autonomous_or_soc_limited: "Batteriet begränsas av laddnivån eller styr själv.",
  }[cmd.reason];
  const watts = (v) => v == null ? "" : Math.round(v) + " W";
  const ev = [cmd.requested_w != null ? I18N.tr("begärt") + " " + watts(cmd.requested_w) : "",
              cmd.actual_w != null ? I18N.tr("uppmätt") + " " + watts(cmd.actual_w) : ""].filter(Boolean).join(" · ");
  return `<div class="note"><span>${esc(I18N.tr(state))}</span>${reason ? ` <span>${esc(I18N.tr(reason))}</span>` : ""}${ev ? ` <span data-noi18n>${esc(ev)}</span>` : ""}</div>`;
}
async function mountFlow(slotId) {
  let drawing = false;
  const draw = async () => {
    if (drawing) return;
    const slot = document.getElementById(slotId);
    if (!slot) { clearInterval(flowTimer); return; }
    drawing = true;
    let d; try { d = await api("api/flow"); } catch (e) { return; } finally { drawing = false; }
    if (document.getElementById(slotId) !== slot) return;
    if (!d.ok) return;
    const batteryUpcoming = batteryUpcomingHtml(d.battery_plan) + batteryCommandHtml(d.battery_command);
    const why = d.why || {};
    const whyRows = (d.nodes || []).filter((n) => why[n.key] || (n.key === "batteri" && batteryUpcoming)).map((n) => {
      const named = window.EWLiveFlow && EWLiveFlow.name ? EWLiveFlow.name(n) : n.label;
      const own = window.EWLiveFlow && EWLiveFlow.fixed && EWLiveFlow.fixed(n);
      return `<div style="display:flex;gap:10px;align-items:baseline;padding-top:8px;border-top:1px solid var(--line)"><span>${esc(n.icon)}</span><div style="min-width:0;overflow-wrap:anywhere"><b${own ? "" : " data-noi18n"}>${esc(named)}</b> <span class="note" style="font-size:.9rem">${esc(why[n.key] || "")}</span>${n.key === "batteri" ? batteryUpcoming : ""}</div></div>`;
    }).join("");
    // #166: batterisensorn verkar ha omvänt tecken (huset räknas negativt) - föreslå att vända det
    const bs = d.battery_sign, kw = (w) => (w / 1000).toFixed(1).replace(".", ",");
    const parts = bs ? `Sol ${kw(bs.pv_w)} + nät ${kw(bs.net_w)}${bs.battery_w != null ? ` − batteri ${kw(bs.battery_w)}` : ""} = ${kw(bs.house_w)} kW.` : "";
    const signBox = !bs ? "" : `<div class="note" style="margin-top:10px;padding:10px 12px;border:1px solid var(--warn);border-radius:12px;line-height:1.45">
        ${bs.battery_implausible ? `⚠️ Batteriets effekt visar ${kw(bs.battery_w)} kW, vilket är orimligt för ett husbatteri. Troligen har fel givare valts (t.ex. energi i kWh eller växelriktarens totala effekt), så den räknas inte in i husets förbrukning. Välj batteriets <b>effekt</b> (W eller kW, + när det laddar) under Inställningar → Skanna mitt Home Assistant.`
        : `⚠️ Husets förbrukning blir ${kw(bs.house_w)} kW, vilket inte går, så den visas som 0. ${parts}`}
        ${bs.battery_implausible ? "" : bs.flip_ok ? ` Batteriets effekt verkar ha omvänt tecken: vänt blir huset ${kw(bs.house_w_flipped)} kW.
          ${bs.locked ? "Tecknet är låst i house_config.yaml (battery.power_invert) - ändra det där." : `<br><button class="icobtn" id="batinv" style="margin-top:8px">Vänd tecknet på batteriets effekt</button>`}`
        : ` Någon av givarna visar fel: kontrollera att nätets effekt är + när du köper och − när du säljer, att solcellerna visar produktionen${bs.battery_w != null ? " och att batteriet är + när det laddar" : ""}, och att enheten (W eller kW) stämmer.`}${sendLogBtn()}</div>`;
    const stamp = slot.querySelector(".flow-time");
    if (stamp.textContent !== (d.ts || "")) stamp.textContent = d.ts || "";
    if (window.EWLiveFlow) EWLiveFlow.update(slot.querySelector(".flow-graphic"), d, {
      compact: (() => { try { return matchMedia("(max-width: 560px)").matches; } catch (e) { return false; } })(),   // smal skärm: kompakta rutor, annars blir texten för liten
      attrs: (n) => `class="fnode${n.active ? " on" : ""}" data-page="${n.page}"`,
      hubAttrs: 'class="fnode on" data-page="oversikt"',
    });
    const notes = slot.querySelector(".flow-notes");
    const notesHtml = `${signBox}${whyRows ? `<div class="flow-why" style="display:grid;gap:8px;margin-top:6px">${whyRows}</div>` : ""}`;
    if (notes._flowHtml !== notesHtml) { notes.innerHTML = notesHtml; notes._flowHtml = notesHtml; }
    const bi = slot.querySelector("#batinv");
    if (bi) bi.onclick = async () => { try { await postJSON("api/battery-invert", {}); toast("Tecknet är vänt - syns i bilden inom en minut"); } catch (e) { toast(userErr(e)); } };
    slot.querySelectorAll(".fnode[data-page]").forEach((g) => { g.onclick = () => { const pg = g.dataset.page; if (pg && pg !== "oversikt" && PAGES.some((p) => p.id === pg)) openPage(pg); }; });
  };
  clearInterval(flowTimer);
  await draw();
  flowTimer = setInterval(() => { if (currentPage === "oversikt") draw(); else clearInterval(flowTimer); }, 15000);
}

// ---------- Dygnet timme för timme: uppmätt bakåt, planerat framåt ----------
function timelineChart(elId, d) {
  const el = document.getElementById(elId);
  if (!el || !d || !(d.hours || []).length) return;
  const chart = echarts.init(el, null, { renderer: "svg" });
  const css = getComputedStyle(document.documentElement), mut = "#93a0b8";
  const labels = d.hours.map((h) => h.slice(11, 13));
  const nowIdx = d.hours.indexOf(d.now);
  const lanes = d.lanes || [], n = labels.length;
  const laneData = [];
  // En cell med tillsatsmarkering (#587) ritas även om kompressorn stod still den timmen.
  lanes.forEach((ln, li) => ln.values.forEach((v, i) => {
    const mark = ln.marks && ln.marks[i];
    if ((v != null && v > 0.02) || mark) laneData.push([i, li, v || 0, d.future[i] ? 1 : 0]);
  }));
  // Markeringar på x-axeln anges som timmens plats i listan. Etiketterna är bara timmen ("07") och finns en gång per dygn,
  // och ECharts översätter en etikett till dess sista förekomst, alltså fel dygn.
  const futArea = nowIdx >= 0 ? [[{ xAxis: nowIdx, itemStyle: { color: "rgba(148,163,184,.08)" } }, { xAxis: n - 1 }]] : [];
  // Batteriets laddnivå (#750) bara när den är känd; då växer högermarginalen för %-axeln längst till höger.
  const soc = d.soc && [...(d.soc.measured || []), ...(d.soc.plan || [])].some((v) => v != null) ? d.soc : null;
  // Mobil: smalare etikettkolumn, färre klockslag och axelnamnen i förklaringen (förut överlappade allt)
  const narrow = el.clientWidth < 560, L = narrow ? 70 : 120, R = (narrow ? 30 : 52) + (soc ? (narrow ? 30 : 40) : 0);
  const short = (t) => (narrow && t.length > 9 ? t.split(" ")[0].slice(0, 9) : t);
  const step = Math.max(1, Math.ceil(n / Math.max(4, Math.floor((el.clientWidth - L - R) / 34))));
  chart.setOption({
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    // Fyra förklaringsposter på mobil radbryts; ge dem plats så de inte lägger sig över grafen.
    grid: [{ left: L, right: R, top: soc && narrow ? 52 : 30, height: "36%" }, { left: L, right: R, top: "52%", bottom: 34 }],
    legend: { data: soc ? ["Elpris", "Sol", "Batteri %", "Batteri plan %"] : ["Elpris", "Sol"], top: 0, left: narrow ? "center" : L, itemWidth: 14, itemHeight: 8, textStyle: { color: mut, fontSize: narrow ? 11 : 12 },
              formatter: (nm) => (nm === "Elpris" ? `Elpris ${moneyUnit()}/kWh` : nm === "Sol" ? "Sol kW" : nm) },
    xAxis: [
      { type: "category", data: labels, gridIndex: 0, axisLabel: { show: false }, axisTick: { show: false }, axisLine: { lineStyle: { color: mut } } },
      { type: "category", data: labels, gridIndex: 1, axisLabel: { color: mut, interval: step - 1, fontSize: narrow ? 10 : 12 }, axisTick: { interval: step - 1 }, axisLine: { lineStyle: { color: mut } } },
    ],
    yAxis: [
      { type: "value", gridIndex: 0, position: "left", axisLabel: { color: mut, fontSize: narrow ? 10 : 12 }, splitLine: { lineStyle: { color: "rgba(148,163,184,.12)" } } },
      { type: "value", gridIndex: 0, position: "right", axisLabel: { color: mut, fontSize: narrow ? 10 : 12 }, splitLine: { show: false } },
      // Laddnivå 0-100 % på egen axel utanför solaxeln; bara 0/50/100 så det inte blir trångt.
      ...(soc ? [{ type: "value", gridIndex: 0, position: "right", offset: narrow ? 26 : 38, min: 0, max: 100, interval: 50,
                   axisLabel: { color: "#22c55e", fontSize: narrow ? 10 : 12, formatter: "{value} %" }, splitLine: { show: false } }] : []),
      { type: "category", gridIndex: 1, data: lanes.map((l) => short(l.label)), inverse: true, axisLabel: { color: css.getPropertyValue("--txt").trim() || "#fff", fontWeight: 600, fontSize: narrow ? 11 : 12 }, axisLine: { show: false }, axisTick: { show: false } },
    ],
    tooltip: {
      trigger: "axis",
      formatter: (ps) => {
        // Banornas serie (custom) har bara celler med värde > 0.02, så dess dataIndex är en plats i laneData och inte
        // timmen - över banorna blev tooltipen fel timme. Där ligger timmens index i value[0].
        const p0 = ps.find((x) => x.seriesType !== "custom") || ps[0];
        const i = p0.seriesType === "custom" && Array.isArray(p0.value) ? p0.value[0] : p0.dataIndex, h = d.hours[i];
        const head = `<b>${h.slice(11, 16)}${d.future[i] ? " · planerat" : ""}</b>`;
        const pr = (d.price || [])[i] != null ? `Elpris ${fmt(d.price[i], 2, "")} ${moneyUnit()}/kWh` : "";
        const sol = (d.solar_kw || [])[i] != null ? `Sol ${fmt(d.solar_kw[i], 1, "")} kW${(d.future || [])[i] ? " (prognos)" : ""}` : "";
        const socM = soc ? (soc.measured || [])[i] : null, socP = soc ? (soc.plan || [])[i] : null;
        const socTxt = !d.future[i] && socM != null ? `Batteri ${Math.round(socM)} %`
                     : socP != null ? `Batteri ${Math.round(socP)} % (plan)` : "";
        return [head, pr, sol, socTxt, ...lanes.map((l) => `${esc(l.label)}: ${esc(l.text[i] || "–")}`)].filter(Boolean).join("<br>");
      },
    },
    series: [
      { name: "Sol", type: "bar", color: "#fbbf24", xAxisIndex: 0, yAxisIndex: 1, data: d.solar_kw.map((v, i) => ({ value: v, itemStyle: { color: "#fbbf24", opacity: d.future[i] ? 0.35 : 0.75 } })), barWidth: "70%" },
      { name: "Elpris", type: "line", color: "#1D6FB8", step: "middle", xAxisIndex: 0, yAxisIndex: 0, data: d.price, symbol: "none", lineStyle: { color: "#1D6FB8", width: 2 },
        markLine: nowIdx >= 0 ? { symbol: "none", label: { formatter: "nu", color: mut, position: "insideStartTop" }, lineStyle: { color: mut, type: "dashed" }, data: [{ xAxis: nowIdx }] } : undefined,
        markArea: { silent: true, data: futArea } },
      // Uppmätt heldraget bakåt, plan streckad framåt; de möts vid "nu" (förankringen görs i timeline.py).
      ...(soc ? [
        { name: "Batteri %", type: "line", color: "#22c55e", xAxisIndex: 0, yAxisIndex: 2, data: soc.measured, symbol: "none", lineStyle: { color: "#22c55e", width: 2 } },
        { name: "Batteri plan %", type: "line", color: "#22c55e", xAxisIndex: 0, yAxisIndex: 2, data: soc.plan, symbol: "none", lineStyle: { color: "#22c55e", width: 2, type: "dashed" } },
      ] : []),
      { type: "custom", xAxisIndex: 1, yAxisIndex: soc ? 3 : 2, data: laneData, renderItem: (params, api) => {
          const i = api.value(0), li = api.value(1), v = api.value(2), fut = api.value(3);
          const p0 = api.coord([i, li]), bw = api.size([1, 0])[0], bh = api.size([0, 1])[1] * 0.62;
          const color = lanes[li].color;
          const gap = bw > 8 ? 1 : 0.25;
          const cell = { type: "rect", shape: { x: p0[0] - bw / 2 + gap, y: p0[1] - bh / 2, width: Math.max(1, bw - 2 * gap), height: bh, r: bw > 8 ? 4 : 1 },
                   style: { fill: color, opacity: (fut ? 0.12 : 0.2) + v * (fut ? 0.45 : 0.8), stroke: fut ? color : null, lineDash: fut ? [3, 3] : null, lineWidth: fut ? 1 : 0 } };
          // Tillsats steg 1/2 (#587): mörk bricka med steget, röd när steg 2 gick (det dyra).
          // För smala celler (mobil, många timmar) får en prick i stället - texten finns i tooltipen.
          const mark = lanes[li].marks && lanes[li].marks[i];
          if (!mark) return cell;
          const badge = mark.includes("2") ? "#991b1b" : mark.includes("HGW") && !mark.includes("1") ? "#0e7490" : "#92400e";
          if (bw < 12) return { type: "group", children: [cell,
            { type: "circle", shape: { cx: p0[0], cy: p0[1], r: 2.5 }, style: { fill: badge, stroke: "#fff", lineWidth: 0.75 } }] };
          const bw2 = Math.min(bw - 2, mark.length * 7 + 7);
          return { type: "group", children: [cell,
            { type: "rect", shape: { x: p0[0] - bw2 / 2, y: p0[1] - 6, width: bw2, height: 12, r: 3 }, style: { fill: badge } },
            { type: "text", style: { x: p0[0], y: p0[1], text: mark, fill: "#fff", font: "bold 9px sans-serif", textAlign: "center", textVerticalAlign: "middle" } }] };
        } },
    ],
  });
  new ResizeObserver(() => chart.resize()).observe(el);
}

async function mountTimeline(slotId) {
  const slot = document.getElementById(slotId);
  if (!slot) return;
  let d; try { d = await api("api/timeline"); } catch (e) { slot.innerHTML = ""; return; }
  if (!d.ok) { slot.innerHTML = ""; return; }
  slot.innerHTML = `<div class="card"><h2>🕒 Dygnet timme för timme</h2><div class="note">Till vänster om strecket: det som hände (uppmätt). Till höger: det som är planerat. Starkare färg = mer.</div><div id="timelinechart" style="height:${260 + (d.lanes || []).length * 34}px;margin-top:10px"></div></div>`;
  timelineChart("timelinechart", d);
}

function rightNowCard() {
  return `<div id="flowslot" class="card" style="margin-bottom:16px">
    <div style="display:flex;justify-content:space-between;align-items:baseline"><h2 style="margin:0">⚡ Just nu</h2><span class="note flow-time"></span></div>
    <div class="flow-graphic"></div>
    <div class="flow-notes"></div>
  </div>`;
}

// Auto-hitta (Pavan 2026-12-19): systemet har självt sökt i Home Assistant
// och hittat en bil som inte är sparad. Kortet visar de verkliga värdena
// och en verifieringsknapp - användaren ska aldrig behöva skanna igen.
function autoFoundProfile(p) {
  // #1018: igenkänt märke + ärlig nivå även på auto-hitta-kortet.
  if (!p.profile) return "";
  return `<div class="note" style="margin-top:6px"><b>${esc(p.profile.maker)}</b> · ${esc(I18N.tr(p.profile.level_sv || ""))}${p.profile.pitfalls ? `<br>${esc(p.profile.pitfalls)}` : ""}</div>`;
}
function autoFoundCard(p) {
  if (p.kind === "attach_indoor_sensor" || p.kind === "attach_meter") {
    const indoor = p.kind === "attach_indoor_sensor";
    const value = indoor
      ? `${String(p.value_now).replace(".", ",")} °C`
      : (p.value_now_w != null ? `${Number(p.value_now_w).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} W` : "");
    return `<div class="card autofound-card" data-fingerprint="${esc(p.fingerprint)}"
        style="margin-bottom:16px;border:1.5px solid var(--primary,#1D6FB8)">
      <div style="font-size:1.05rem;font-weight:700">${indoor ? "🌡️" : "🔌"} <span>${indoor && p.replaces_dead ? "Din valda innegivare svarar inte" : indoor ? "Vi hittade en innegivare i Home Assistant" : "Vi hittade din elmätare i Home Assistant"}</span></div>
      <div class="note" style="margin-top:4px">${indoor && p.replaces_dead
        ? "Givaren som är vald ger inget värde i Home Assistant just nu, så huset styrs utan innetemperatur. Den här givaren svarar — byt med ett tryck. Svarar den gamla igen av sig själv försvinner det här kortet."
        : indoor
        ? "Ingen innetemperaturgivare är vald ännu. Den här rekommenderas ur skanningen — du behöver inte skanna igen."
        : "Ingen elmätare är sparad ännu. Den här pekades ut som huvudmätare i skanningen — du behöver inte skanna igen."}</div>
      <div style="margin-top:8px;line-height:1.6">
        <div><span>${indoor ? "Givare" : "Elmätare"}</span>: <b>${esc(p.found_name || p.entity)}</b></div>
        ${value ? `<div><span>${indoor ? "Visar just nu" : "Mäter just nu"}</span>: <b>${esc(value)}</b></div>` : ""}
        <div><span>Sensor</span>: <code>${esc(p.entity)}</code></div>
        ${indoor && p.alternatives ? `<div class="note">Det finns fler givare att välja bland under Inställningar om den här sitter fel.</div>` : ""}
      </div>
      <div class="note" style="margin-top:6px">Ingenting ändras förrän du trycker på knappen. Skuggläge och styrning påverkas inte av det här valet.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <button type="button" class="icobtn autofound-accept" style="font-weight:700">✓ <span>${indoor ? "Använd den här givaren" : "Använd den här elmätaren"}</span></button>
        <button type="button" class="icobtn autofound-dismiss" style="opacity:.8">Nej tack</button>
      </div>
      <div class="autofound-error"></div>
    </div>`;
  }
  if (p.kind === "replace_solar_meter") {
    const value = p.value_now_w != null ? `${Number(p.value_now_w).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} W` : "";
    return `<div class="card autofound-card" data-fingerprint="${esc(p.fingerprint)}"
        style="margin-bottom:16px;border:1.5px solid var(--primary,#1D6FB8)">
      <div style="font-size:1.05rem;font-weight:700">☀️ <span>Din valda solmätare svarar inte</span></div>
      <div class="note" style="margin-top:4px">Solmätaren som är vald ger inget värde i Home Assistant just nu, men den här solgivaren svarar. Byt mätentitet med ett tryck — drivrutin, exportgräns och styrning rörs inte. Svarar den gamla igen av sig själv försvinner det här kortet.</div>
      <div style="margin-top:8px;line-height:1.6">
        <div><span>Solgivare</span>: <b>${esc(p.found_name || p.entity)}</b></div>
        ${value ? `<div><span>Visar just nu</span>: <b>${esc(value)}</b></div>` : ""}
        <div><span>Sensor</span>: <code>${esc(p.entity)}</code></div>
        <div><span>Nu vald</span>: <code>${esc(p.dead_entity || "")}</code></div>
      </div>
      <div class="note" style="margin-top:6px">Ingenting ändras förrän du trycker på knappen. Skuggläge och styrning påverkas inte av det här valet.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <button type="button" class="icobtn autofound-accept" style="font-weight:700">✓ <span>Byt till den här solmätaren</span></button>
        <button type="button" class="icobtn autofound-dismiss" style="opacity:.8">Nej tack</button>
      </div>
      <div class="autofound-error"></div>
    </div>`;
  }
  if (p.kind === "attach_battery_sensors") {
    return `<div class="card autofound-card" data-fingerprint="${esc(p.fingerprint)}"
        style="margin-bottom:16px;border:1.5px solid var(--primary,#1D6FB8)">
      <div style="font-size:1.05rem;font-weight:700">🔋 <span>Vi hittade ditt husbatteri i Home Assistant</span></div>
      <div class="note" style="margin-top:4px">Husbatteriet är sparat i EnergyWizard men saknar sensorer, så laddnivån kan inte läsas. Home Assistant har dem.</div>
      <div style="margin-top:8px;line-height:1.6">
        <div><span>Husbatteri</span>: <b>${esc(p.found_name || p.target_name || "Husbatteri")}</b></div>
        <div><span>Laddnivå just nu</span>: <b>${esc(String(p.soc_now))} %</b></div>
        <div><span>Sensor</span>: <code>${esc(p.soc_entity)}</code></div>
        ${p.power_entity ? `<div><span>Effektsensor</span>: <code>${esc(p.power_entity)}</code></div>` : ""}
      </div>
      ${autoFoundProfile(p)}
      <div class="note" style="margin-top:6px">Ingenting ändras förrän du trycker på knappen. Skuggläge och styrning påverkas inte av det här valet.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <button type="button" class="icobtn autofound-accept" style="font-weight:700">✓ <span>Koppla sensorerna</span></button>
        <button type="button" class="icobtn autofound-dismiss" style="opacity:.8">Nej tack</button>
      </div>
      <div class="autofound-error"></div>
    </div>`;
  }
  const lead = p.kind === "upgrade_manual"
    ? "Laddnivån kan nu hämtas automatiskt i stället för värdet du skriver in själv."
    : p.kind === "attach_soc"
      ? "Bilen saknar laddnivå i EnergyWizard, men Home Assistant har den."
      : p.kind === "replace_soc"
        ? "Bilens laddnivåentitet är målladdningen, så planeraren tror att bilen alltid är full. Home Assistant har den riktiga laddnivån."
        : "Bilen finns i Home Assistant men är inte tillagd i EnergyWizard ännu.";
  const name = p.target_name || p.found_name || "Bil";
  const kwhRow = p.battery_kwh != null
    ? `<div><span>Batteri</span>: <b>${esc(String(p.battery_kwh))} kWh</b> <span>behålls</span></div>`
    : `<div style="margin-top:6px"><label><span>Batteristorlek (kWh)</span>
        <input type="number" min="1" max="300" step="0.1" class="autofound-kwh"
          style="width:110px;margin-left:6px"></label></div>`;
  const chargerRow = p.charger_id
    ? `<div><span>Laddbox</span>: <b>${esc(p.charger_id)}</b> <span>${p.kind === "add_car" ? "kopplas till bilen" : "behålls"}</span></div>` : "";
  return `<div class="card autofound-card" data-fingerprint="${esc(p.fingerprint)}"
      style="margin-bottom:16px;border:1.5px solid var(--primary,#1D6FB8)">
    <div style="font-size:1.05rem;font-weight:700">🚗 <span>Vi hittade din bil i Home Assistant</span></div>
    <div class="note" style="margin-top:4px">${lead}</div>
    <div style="margin-top:8px;line-height:1.6">
      <div><span>Bil</span>: <b>${esc(name)}</b></div>
      <div><span>Laddnivå just nu</span>: <b>${esc(String(p.soc_now))} %</b></div>
      <div><span>Sensor</span>: <code>${esc(p.soc_entity)}</code></div>
      ${kwhRow}${chargerRow}
    </div>
    ${autoFoundProfile(p)}
    <div class="note" style="margin-top:6px">Ingenting ändras förrän du trycker på knappen. Skuggläge och styrning påverkas inte av det här valet.</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
      <button type="button" class="icobtn autofound-accept" style="font-weight:700">✓ <span>${p.kind === "replace_soc" ? "Byt till riktig laddnivåentitet" : "Använd den här bilen"}</span></button>
      <button type="button" class="icobtn autofound-dismiss" style="opacity:.8">Nej tack</button>
    </div>
    <div class="autofound-error"></div>
  </div>`;
}

function mountAutoFound() {
  const slot = document.getElementById("autofoundslot");
  if (!slot) return;
  api("api/auto-found").then((r) => {
    if (!r || !r.proposals || !r.proposals.length || !slot.isConnected) return;
    slot.innerHTML = r.proposals.map(autoFoundCard).join("");
    bindAutoFoundCards(slot);
  }).catch(() => {});
}
function bindAutoFoundCards(slot) {
    slot.querySelectorAll(".autofound-card").forEach((card) => {
      const fingerprint = card.dataset.fingerprint;
      card.querySelector(".autofound-dismiss").onclick = async () => {
        try { await postJSON("api/auto-found/dismiss", { fingerprint }); } catch (e) { /* kortet tas bort ändå */ }
        card.remove();
      };
      card.querySelector(".autofound-accept").onclick = async (ev) => {
        const btn = ev.currentTarget;
        const kwhInput = card.querySelector(".autofound-kwh");
        const battery_kwh = kwhInput ? Number(kwhInput.value) : null;
        if (kwhInput && !(battery_kwh > 0)) { toast("Ange bilens batteristorlek i kWh."); kwhInput.focus(); return; }
        btn.disabled = true;
        try {
          const res = await postJSON("api/auto-found/accept", { fingerprint, battery_kwh });
          toast(res.message || "Klart.");
          card.remove();
          if (currentPage === "oversikt") setTimeout(() => renderOversikt(), 1200);
        } catch (e) {
          btn.disabled = false;
          card.querySelector(".autofound-error").innerHTML =
            `<div class="note" style="margin-top:8px">⚠️ ${esc(userErr(e))}</div>${sendLogBtn()}`;
        }
      };
    });
}


// Onboarding-kortet (fastnade installationer): en rad per saknad sak,
// exakt namngiven, med åtgärdsknappen i samma kort. Servern räknar
// listan live (onboarding_status.py), så kortet rensar sig självt.
// Exakt nästa steg (punkt 3): ett steg beroende på läge, med åtgärden i kortet.
function nextStepCardHtml(step) {
  const rows = {
    approve_equipment: { icon: "🏠", title: "Nästa steg: godkänn din utrustning",
      desc: "Ingen styrbar utrustning är godkänd ännu, så EnergyWizard kan inte styra något. Sök i ditt hem och godkänn det som hittas.",
      btn: "Sök i mitt hem", target: "homesearchcard" },
    connect_pump: { icon: "🌡️", title: "Nästa steg: värmepumpen saknar adress",
      desc: "EnergyWizard hittade Thermia-pumpen men fick aldrig adressen till Husdata-boxen, så den kan varken läsa eller styra pumpen. Sök Husdata på nätverket i kortet nedan så sparas adressen automatiskt, eller skriv in Husdata-boxens IP-adress där.",
      btn: "Sök Husdata på nätverket", target: "onboardingcard" },
    connect_pump_setpoint: { icon: "🌡️", title: "Nästa steg: värmepumpen saknar börvärde",
      desc: "EnergyWizard läser värmepumpen, men inget rumsbörvärde eller kurvförskjutning är vald, så värmen kan inte styras ännu. Sök i mitt hem igen, eller välj pumpens rumsbörvärde (number eller climate) under Inställningar → Utrustning.",
      btn: "Sök i mitt hem", target: "homesearchcard" },
    connect_meter: { icon: "🔌", title: "Nästa steg: koppla elmätaren",
      desc: "Utan elmätare kan EnergyWizard inte skydda huvudsäkringen eller visa din verkliga besparing i kr.",
      btn: "Koppla elmätare", target: "metercard" },
    choose_fuse: { icon: "⚡", title: "Nästa steg: välj huvudsäkringens storlek",
      desc: "Storleken är ett standardvärde som ingen valt för ert hus. Välj storleken som sitter i elcentralen — fel storlek ger fel skydd. Storlekarna finns i kortet nedan.",
      btn: "Välj storlek", target: "onboardingcard" },
    connect_planner: { icon: "🧭", title: "Nästa steg: anslut molnplaneringen",
      desc: "Huset väntar på molnplaneringen men planeraren har aldrig anropats, så ingen plan räknas ännu. Ett tryck ansluter anonymt utan e-post. Skuggläget ändras inte — ingenting styrs förrän du själv slår på skarp styrning.",
      btn: "Anslut molnplaneringen", target: "connectplanner" },
    turn_sharp: { icon: "⚡", title: "Nästa steg: slå på skarp styrning",
      desc: "Utrustningen är på plats men huset går i skuggläge, så ingenting styrs ännu. Gå igenom verifieringen och slå på skarp styrning.",
      btn: "Slå på skarp styrning", target: "verification" },
    verify_sharp: { icon: "🧪", title: "Nästa steg: verifiera skarp styrning",
      desc: "Skarp styrning står på, men den har aldrig verifierats och inget kommando har bekräftats ännu. Gå igenom verifieringen — provskrivningen (skicka, läsa tillbaka, sätta tillbaka) ingår i trycket, så du ser exakt om styrningen når fram.",
      btn: "Verifiera nu", target: "verification" },
    fix_sensor: { icon: "⏸️", title: "Nästa steg: givaren som pausar styrningen",
      desc: "Skarp styrning är pausad för den berörda styrningen tills givaren lever igen. Husets egen grundstyrning fortsätter, och styrningen återupptas av sig själv när givaren svarar.",
      btn: "Öppna Inställningar", target: "installningar" },
    system_test: { icon: "🧪", title: "Nästa steg: kör systemtestet",
      desc: "Skarp styrning är på men inget kommando har bekräftats på över ett dygn. Ett tryck kör systemtestet: det skickar riktiga kommandon, läser tillbaka och sätter tillbaka allt, så du ser exakt vilken enhet som inte svarar.",
      btn: "Kör systemtestet", target: "systemtest" },
  };
  const r = rows[step && step.id];
  if (!r) return "";
  // Inget styrtest finns för utrustningen (t.ex. batteri i samarbete):
  // säg det rakt med skälen, lova aldrig ett prov som inte kan köras.
  const noProbe = (step.id === "system_test" || step.id === "verify_sharp")
    && Array.isArray(step.probe_tests) && !step.probe_tests.length;
  const blocked = noProbe && (step.probe_blocked || []).length
    ? `<div class="note" style="margin-top:4px" data-noi18n>${(step.probe_blocked || []).map(esc).join(" ")}</div>` : "";
  const desc = noProbe
    ? "Ingen enhet i huset går att provstyra just nu, så EnergyWizard kan inte bevisa att ett kommando landar. Det betyder oftast att en annan tjänst styr utrustningen, eller att styrning inte är vald för den. Välj vem som styr under Inställningar."
    : (step.id === "fix_sensor" && step.text) ? step.text : r.desc;
  const btn = noProbe ? "Öppna Inställningar" : r.btn;
  const target = noProbe ? "installningar" : r.target;
  return `<div class="card" id="nextstepcard" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <div style="flex:1 1 260px"><b>${r.icon} <span>${esc(r.title)}</span></b>
        <div class="note" style="margin-top:4px">${esc(desc)}</div>${blocked}</div>
      <button type="button" class="icobtn nextstep-action" data-target="${target}" style="font-weight:700">${esc(btn)}</button>
      ${step.id === "connect_planner" ? `<button type="button" class="icobtn nextstep-dismiss" style="font-weight:400">Inte nu</button>` : ""}
    </div></div>`;
}
function mountNextStepCard() {
  document.querySelectorAll(".nextstep-dismiss").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try { await postJSON("api/planner/next-step-dismiss", {}); } catch (e) { /* kortet stängs ändå lokalt */ }
      const card = document.getElementById("nextstepcard");
      if (card) card.remove();
    };
  });
  document.querySelectorAll(".nextstep-action").forEach((btn) => {
    btn.onclick = async () => {
      const target = btn.dataset.target;
      if (target === "connectplanner") {
        btn.disabled = true;
        try {
          await postJSON("api/planner/opt-in", {});
          btn.textContent = "Ansluten — första planen hämtas nu";
          setTimeout(() => location.reload(), 1200);
        } catch (e) {
          btn.disabled = false;
          alert(userErr(e) || "Molnplaneringen kunde inte kopplas på just nu. Den lokala grunden styr, och EnergyWizard försöker igen automatiskt.");
        }
        return;
      }
      if (target === "verification") {
        if (window.openVerification) window.openVerification();
        return;
      }
      if (target === "onboardingcard") {
        const el = document.getElementById("onboardingcard");
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
      if (target === "systemtest") {
        // Ett tryck kör testet på riktigt (förr navigerade knappen
        // bara till System-sidan, där kryssrutor + start + bekräftelse
        // väntade — kortet loopade för hus som aldrig kom vidare).
        btn.disabled = true;
        try {
          const d = await api("api/system_test");
          const picked = (d.tests || []).filter((t) => t.eligible).map((t) => t.id);
          if (!picked.length) throw new Error("Inga styrtester går att köra för utrustningen just nu.");
          if (!confirm("Testet skickar riktiga kommandon till det du kryssat i, även i skuggläge, och sätter tillbaka allt efteråt. Fortsätta?")) {
            btn.disabled = false;
            return;
          }
          await postJSON("api/system_test/start", { confirm: true, tests: picked });
        } catch (e) {
          btn.disabled = false;
          alert(userErr(e) || "Kunde inte starta testet");
          return;
        }
        openPage("system");
        setTimeout(() => {
          const el = document.getElementById("systest");
          if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 600);
        return;
      }
      openPage("installningar");
      setTimeout(() => {
        const el = document.getElementById(target);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 600);
    };
  });
}

function onboardingCardHtml(missing) {
  const rows = {
    utrustning: { icon: "🏠", title: "Utrustning att styra saknas",
      desc: "Ingen värmepump, laddbox, bil, batteri eller annan styrbar utrustning är sparad, så det finns ingenting att styra skarpt.",
      btn: "Sök i mitt hem", target: "homesearchcard" },
    pumpadress: { icon: "🌡️", title: "Värmepumpen saknar adress",
      desc: "EnergyWizard hittade Thermia-pumpen men fick aldrig adressen till Husdata-boxen, så den kan varken läsa eller styra pumpen. Sök Husdata på nätverket så sparas adressen automatiskt. Hittas den inte kan du skriva in Husdata-boxens IP-adress själv (den syns i routerns enhetslista).",
      btn: "Sök Husdata på nätverket", target: "onboardingcard" },
    pumpborvarde: { icon: "🌡️", title: "Värmepumpen saknar börvärde",
      desc: "EnergyWizard läser värmepumpen, men inget rumsbörvärde eller kurvförskjutning är vald, så värmen kan inte styras ännu. Sök i mitt hem igen, eller välj pumpens rumsbörvärde (number eller climate) under Inställningar → Utrustning.",
      btn: "Sök i mitt hem", target: "homesearchcard" },
    batteridrivrutin: { icon: "🔋", title: "Batteriet har fel drivrutin",
      desc: "Drivrutinen som är vald för hembatteriet är för kommersiella SvK-anläggningar (50–125 kW), inte ett vanligt hembatteri, så batteriet svarar inte. Sök i mitt hem igen så föreslås hembatteridrivrutinen för ditt märke.",
      btn: "Sök i mitt hem", target: "homesearchcard" },
    lastmatare: { icon: "🔌", title: "Elmätare saknas",
      desc: "Utan elmätare kan EnergyWizard inte visa din verkliga besparing i kr, skydda huvudsäkringen eller kapa effekttoppar. Vanligast är Tibber Pulse och HomeWizard P1.",
      btn: "Koppla elmätare", target: "metercard" },
    sakring: { icon: "⚡", title: "Huvudsäkringen är inte vald",
      desc: "Storleken är ett standardvärde som ingen valt för ert hus. Välj storleken som sitter i elcentralen — fel storlek ger fel skydd.",
      btn: "Välj storlek", target: "verification" },
    prisavtal: { icon: "💶", title: "Obekräftade pristillägg",
      desc: "Pristilläggen är obekräftade för det här huset",
      btn: "Detta är mitt avtal", target: "pricecard" },
    innetemp: { icon: "🌡️", title: "Innetemperaturgivare saknas",
      desc: "Med en innegivare (t.ex. IKEA, Aqara, Shelly eller värmepumpens rumsgivare) kan EnergyWizard förvärma huset före dyra timmar utan att det blir för varmt eller kallt.",
      btn: "Välj givare", target: "sensorcard" },
  };
  const items = missing.filter((m) => rows[m.id]).map((m) => {
    const r = rows[m.id];
    // Säkringen väljs med ett tryck här i kortet (storlekar + uppmätt
    // topp från servern), inte bara inne i verifieringen.
    let action = `<button class="icobtn onboarding-action" data-target="${r.target}" style="font-weight:700">${esc(r.btn)}</button>`;
    let extra = "";
    if (m.id === "sakring" && m.fuse && (m.fuse.sizes || []).length) {
      const peak = m.fuse.peak_a != null
        ? `<div class="note" style="margin-top:4px"><span>Högsta uppmätta fasström senaste 30 dygnen är</span> <b data-noi18n>${esc(String(m.fuse.peak_a).replace(".", ","))} A</b>${m.fuse.floor_a ? ` <span>— säkringen är alltså minst</span> <b data-noi18n>${esc(m.fuse.floor_a)} A</b>` : ""}. <span>Står den storleken på mätarskåpet eller i elcentralen?</span></div>`
        : "";
      extra = peak + (m.fuse.cap_a ? `<div class="note" style="margin-top:4px">Planen räknar med högst 16 A tills huvudsäkringen är vald.</div>` : "");
      action = `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
        <span class="note">Storleken som sitter i elcentralen:</span>
        ${m.fuse.sizes.map((a) => `<button type="button" class="icobtn onboarding-fuse" data-amps="${a}" style="font-weight:700;min-width:64px">${a} A</button>`).join("")}
      </div>`;
    }
    if (m.id === "prisavtal" && m.price) {
      // Faktiskt värde i kortet (veckokoll 2026-12-30 punkt 1): ägaren
      // ser exakt vad som bekräftas, ett tryck bekräftar, Ändra går
      // till Elpris och avgifter där värdena kan rättas först.
      const ore = (v) => String(Math.round((v || 0) * 100000) / 1000).replace(".", ",");
      extra = `<div class="note" style="margin-top:4px"><span>Avgifter vid köp</span> <b data-noi18n>${ore(m.price.buy_extra)} öre/kWh</b> <span>och ersättning vid försäljning</span> <b data-noi18n>${ore(m.price.sell_extra_base)} öre/kWh</b> <span>kan vara standard eller kopierade från ett annat hus. Kontrollera mot din elräkning och bekräfta med ett tryck. Tills dess visas total nytta som intervall.</span></div>`;
      action = `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
        <button type="button" class="icobtn onboarding-price-confirm" style="font-weight:700">Detta är mitt avtal</button>
        <button type="button" class="icobtn onboarding-action" data-target="pricecard">Ändra</button>
      </div>`;
    }
    if (m.id === "pumpadress") {
      action = `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
        <button type="button" class="icobtn onboarding-pump-search" style="font-weight:700">Sök Husdata på nätverket</button>
        <input type="text" class="onboarding-pump-ip" inputmode="decimal" autocomplete="off"
          placeholder="Husdata-boxens IP-adress" aria-label="Husdata-boxens IP-adress"
          style="min-width:180px;padding:8px;border-radius:8px;border:1px solid var(--line,#ddd)">
        <button type="button" class="icobtn onboarding-pump-save" style="font-weight:700">Spara adressen</button>
      </div><div class="note onboarding-pump-result" style="margin-top:6px"></div>`;
    }
    return `<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;padding:10px 0;border-top:1px solid var(--line,#ddd)">
      <div style="flex:1 1 260px">
        <b>${r.icon} <span>${esc(r.title)}</span></b>
        <span class="note"> · ${m.blocking ? "Blockerar skarp styrning" : "Rekommenderas"}</span>
        <div class="note" style="margin-top:4px">${esc(r.desc)}</div>${extra}
      </div>
      ${action}
    </div>`;
  }).join("");
  if (!items) return "";
  return `<div class="card" id="onboardingcard" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
    <div style="font-size:1.1rem;font-weight:700">🧭 <span>Installationen är inte klar än</span></div>
    <div class="note" style="margin-top:4px">Det här saknas innan EnergyWizard kan styra skarpt. Kortet försvinner av sig självt när allt är på plats.</div>
    ${items}
  </div>`;
}

function mountOnboardingCard() {
  // Pumpadress: sök Husdata på nätverket (befintliga endpoints) eller
  // skriv in IP-adressen manuellt som reserv. Bara ägaren, servern
  // validerar adressen och sparar den i house_config.
  document.querySelectorAll(".onboarding-pump-search").forEach((btn) => {
    btn.onclick = async () => {
      const box = btn.closest("div").parentElement
        .querySelector(".onboarding-pump-result");
      btn.disabled = true;
      if (box) box.innerHTML = `<span>Söker på nätverket... (kan ta upp till en minut)</span>`;
      try {
        const d = await api("api/discover-modbus", { method: "POST" });
        if (!d.ok) throw new Error(d.error || "Kunde inte söka på nätverket");
        if (!d.found.length) {
          if (box) box.innerHTML = `<span>Ingen Husdata-värmepump hittades på nätverket. Skriv in Husdata-boxens IP-adress själv i stället (den syns i routerns enhetslista).</span>`;
          btn.disabled = false;
          return;
        }
        if (box) {
          box.innerHTML = d.found.map((f) =>
            `<div style="margin-top:4px"><span>Husdata-pump hittad på</span> <b data-noi18n>${esc(f.ip)}</b>.
             <button type="button" class="icobtn onboarding-pump-use" data-ip="${esc(f.ip)}" style="font-weight:700;margin-left:6px">Använd den här pumpen</button></div>`).join("");
          box.querySelectorAll(".onboarding-pump-use").forEach((use) => {
            use.onclick = async () => {
              use.disabled = true;
              try {
                const r = await postJSON("api/house-config/husdata", { ip: use.dataset.ip });
                toast(r.message || "Sparat");
                if (currentPage === "oversikt") setTimeout(() => renderOversikt(), 600);
              } catch (e) { use.disabled = false; toast(userErr(e)); }
            };
          });
        }
      } catch (e) {
        if (box) box.textContent = userErr(e);
        btn.disabled = false;
      }
    };
  });
  document.querySelectorAll(".onboarding-pump-save").forEach((btn) => {
    btn.onclick = async () => {
      const input = btn.closest("div").querySelector(".onboarding-pump-ip");
      const ip = input ? input.value.trim() : "";
      if (!ip) { toast("Skriv in Husdata-boxens IP-adress först."); if (input) input.focus(); return; }
      btn.disabled = true;
      try {
        const r = await postJSON("api/house-config/husdata", { ip });
        toast(r.message || "Sparat");
        if (currentPage === "oversikt") setTimeout(() => renderOversikt(), 600);
      } catch (e) { btn.disabled = false; toast(userErr(e)); }
    };
  });
  document.querySelectorAll(".onboarding-fuse").forEach((btn) => {
    btn.onclick = async () => {
      const amps = parseFloat(btn.dataset.amps);
      btn.disabled = true;
      try {
        // Samma ordning som verifieringen: motorns gräns först, sedan
        // valet server-side. Misslyckas motorn sparas inget val.
        await postJSON("api/settings-action", { key: "fuse_size_a", value: amps });
        await postJSON("api/verification/fuse", { a: amps });
        toast("Klart. Huvudsäkringen är vald.");
        if (currentPage === "oversikt") setTimeout(() => renderOversikt(), 600);
      } catch (e) {
        btn.disabled = false;
        toast(userErr(e) || "Kunde inte spara säkringsstorleken.");
      }
    };
  });
  document.querySelectorAll(".onboarding-price-confirm").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await postJSON("api/price-contract/confirm", {});
        toast("Sparat - pristilläggen är bekräftade");
        if (currentPage === "oversikt") setTimeout(() => renderOversikt(), 600);
      } catch (e) {
        btn.disabled = false;
        toast(userErr(e));
      }
    };
  });
  document.querySelectorAll(".onboarding-action").forEach((btn) => {
    btn.onclick = () => {
      const target = btn.dataset.target;
      if (target === "verification") {
        if (window.openVerification) window.openVerification();
        return;
      }
      openPage("installningar");
      setTimeout(() => {
        const el = document.getElementById(target);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 600);
    };
  });
}


// Påminnelse efter 1 dygn utan mål (onboarding_reminder.py): exakt var
// det fastnat, nästa tryck, och svarsruta till Emil. Visas en gång;
// svar eller avstående stänger den för alltid.
// Godkänn/spara (Emil 2026-12-24 punkterna 1+2): EN väg. Vid första
// öppning av Översikt utan sparad utrustning körs auto-skanningen
// (bara Home Assistant, läsande) och kortet "Vi hittade ..." visas
// här — inte gömt i Inställningar → Utrustning. Ett tryck sparar
// allt i house_config och startar aktiv styrning som standard
// (skuggläge synligt val bredvid); guiden under
// Inställningar är fördjupningen med samma sparflöde. Har huset
// skannat men inte sparat visas senaste sökningen igen (ingen
// omskanning, ingen engångs-flagga som låser ute fastnade hus).
const APPROVE_KIND_SV = { heat_pump: "värmepump", solar: "solceller",
  battery: "husbatteri", meter: "elmätare", charger: "laddbox",
  car: "elbil", spa: "spabad", radiator: "element/luft-luft",
  device: "enhet" };
function approveKindList(rows) {
  const kinds = [...new Set((rows || []).map((r) => r.kind))];
  return kinds.map((k) => I18N.tr(APPROVE_KIND_SV[k] || "enhet")).join(", ");
}
async function mountApproveCard(d) {
  const slot = document.getElementById("approveslot");
  if (!slot || slot.dataset.done) return;
  const missing = (d && d.onboarding_missing) || [];
  // Kortet återkommer vid öppning utan omskanning så länge något
  // skannat är osparat: ingen styrbar utrustning ELLER elmätaren
  // saknas (delvis sparat hus, Bocholtz). Förut krävdes "utrustning",
  // så bil+laddbox sparade = elmätaren osynlig för alltid.
  const needEquipment = missing.some((m) => m.id === "utrustning");
  const needMeter = missing.some((m) => m.id === "lastmatare");
  if (!needEquipment && !needMeter) return;
  slot.dataset.done = "1";
  let search = null;
  try { search = await api("api/home-search/last"); } catch (e) { search = null; }
  if (!search || !search.ok) {
    if (!needEquipment) return;   // etablerat hus: ingen auto-skanning för bara mätare
    if (window._ewAutoScanDone) return;
    window._ewAutoScanDone = true;
    slot.innerHTML = `<div class="card" style="margin-bottom:16px"><div class="placeholder">Söker efter din utrustning i Home Assistant...</div></div>`;
    try { search = await postJSON("api/home-search", { ha_only: true }); }
    catch (e) {
      // Aldrig tystnad: ett misslyckat auto-sok sag forut ut som
      // att inget fanns att gora, och huset fastnade osparat.
      slot.innerHTML = `<div class="card" id="approvecard" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
        <div style="font-size:1.1rem;font-weight:700">🏠 <span>Sökningen misslyckades. Ingenting är sparat.</span></div>
        <button class="icobtn" id="approveretry" style="font-weight:700;margin-top:10px">Försök igen</button></div>`;
      slot.querySelector("#approveretry").onclick = () => {
        window._ewAutoScanDone = false;
        delete slot.dataset.done;
        slot.innerHTML = "";
        mountApproveCard(d);
      };
      return;
    }
  }
  if (!slot.isConnected) return;
  const plan = (search && search.approval) || { recommended: [], uncertain: [] };
  // Redan sparat erbjuds aldrig igen (mätare-enda-huset loopade).
  const rec = (plan.recommended || []).filter((r) => !r.already_saved);
  const unc = (plan.uncertain || []).filter((r) => !r.already_saved);
  const gotoSettings = () => {
    openPage("installningar");
    setTimeout(() => { const el = document.getElementById("homesearchcard");
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" }); }, 600);
  };
  if (!rec.length && !unc.length) {
    if (!needEquipment && needMeter) {
      // Färjestaden/Krimpen 2026-12-27: mätaren saknas och skanningen
      // fann ingen att föreslå - säg det rakt med nästa tryck i samma
      // kort i stället för tystnad (huset såg klart ut och fastnade).
      slot.innerHTML = `<div class="card" id="approvecard" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
        <div style="font-size:1.1rem;font-weight:700">🔌 <span>Elmätare hittades inte i skanningen</span></div>
        <div class="note" style="margin-top:4px"><span>Välj den själv i mätarlistan eller koppla en Pulse/P1-mätare i Home Assistant och sök igen.</span></div>
        <button class="icobtn" id="approvemeter" style="font-weight:700;margin-top:10px">Koppla elmätare</button></div>`;
      slot.querySelector("#approvemeter").onclick = () => {
        openPage("installningar");
        setTimeout(() => {
          const el = document.getElementById("metercard");
          if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 600);
      };
      return;
    }
    if (!needEquipment) return;
    const already = (plan.already_saved || []).length;
    let upd = window._ewUpdateStatus || null;
    if (!upd) { try { upd = ((await api("api/update-status")) || {}).status || null; window._ewUpdateStatus = upd; } catch (e) { upd = null; } }
    const knuff = upd && upd.outdated && upd.latest && upd.banner_due !== false
      ? `<div class="note" style="margin-top:8px">⬆️ <span>Uppdatera först — en fix kan redan finnas. Du kör en äldre version, och sökningen kan hitta mer efter uppdateringen. Du kan fortsätta här ändå.</span></div>` : "";
    slot.innerHTML = `<div class="card" id="approvecard" style="margin-bottom:16px;border-color:var(--primary,#1D6FB8)">
      <div style="font-size:1.1rem;font-weight:700">🏠 <span>${already ? "Det vi hittade är redan sparat" : "Vi hittade ingen utrustning än"}</span></div>
      <div class="note" style="margin-top:4px">${esc(I18N.tr(already
        ? "Det vi hittade är redan sparat. Ingen utrustning att styra hittades än — sök i hela hemmet eller välj själv i guiden, så sparar ett tryck det som finns och startar aktiv styrning."
        : "Det betyder inte att den saknas. Sök i hela hemmet eller välj själv i guiden — samma sparflöde, ett tryck sparar och startar aktiv styrning."))}</div>
      ${knuff}
      <button class="icobtn" id="approvegoto" style="font-weight:700;margin-top:10px">Sök i mitt hem</button></div>`;
    slot.querySelector("#approvegoto").onclick = gotoSettings;
    return;
  }
  // Osäkra enheter har sin Spara ändå-knapp HÄR, inte bara gömd under
  // Inställningar: osäker-enda-huset (generisk elmätare utan värde)
  // hade förut ingen knapp alls på Översikt och fastnade osparat.
  const uncRows = unc.map((r) => `<div class="note" style="margin-top:8px">⚠️ <b>${esc(r.name)}</b>${r.live_value != null ? ` · ${esc(r.live_value)} ${esc(r.unit || "")}` : ""}
      ${(r.reasons || []).map((x) => `<div class="note">${esc(I18N.tr(x))}</div>`).join("")}
      <button class="icobtn approve-save-anyway" data-id="${esc(r.id)}" data-owner="${esc(r.owner || "")}"
        data-sources="${esc((r.sources || []).join(","))}" data-kind="${esc(r.kind)}" data-name="${esc(r.name)}"
        style="font-weight:700;margin-top:6px">${esc(I18N.tr("Spara ändå i skuggläge"))}</button></div>`).join("");
  slot.innerHTML = `<div class="card" id="approvecard" style="margin-bottom:16px;border-color:var(--primary,#1D6FB8)">
    <div style="font-size:1.1rem;font-weight:700">🏠 <span>${esc(I18N.tr("Vi hittade"))}: ${esc(approveKindList(rec.length ? rec : unc))}</span></div>
    <div class="note" style="margin-top:4px">${esc(rec.length
      ? I18N.tr("Aktiv styrning är standard: ett tryck sparar allt, provar styrningen och slår på skarp styrning automatiskt när provet är grönt. Vill du hellre bara se vad EnergyWizard hade gjort väljer du skuggläge — det kan slås på och av när som helst, och lås, larm och garage rörs aldrig.")
      : I18N.tr("Enheterna är osäkra, så vi rekommenderar dem inte utan dina ögon. Tryck Spara ändå i skuggläge på den enhet som är din — den sparas då i skuggläge, annars styrs den inte alls."))}</div>
    ${rec.map((r) => `<div class="note" style="margin-top:4px">✓ <b>${esc(r.name)}</b>${r.live_value != null ? ` · ${esc(r.live_value)} ${esc(r.unit || "")}` : ""}</div>`).join("")}
    ${rec.length && unc.length ? `<div class="note" style="margin-top:6px">${esc(I18N.tr("# osäkra enheter sparas inte automatiskt. Tryck Spara ändå i skuggläge på varje enhet som är din.").replace("#", unc.length))}</div>` : ""}
    ${uncRows}
    ${needMeter && ![...rec, ...unc].some((r) => r.kind === "meter") ? `<div class="note" style="margin-top:8px">🔌 <b>Elmätare hittades inte i skanningen</b>
      <div class="note" style="margin-top:4px"><span>Välj den själv i mätarlistan eller koppla en Pulse/P1-mätare i Home Assistant och sök igen.</span></div>
      <button class="icobtn" id="approvemeter" style="font-weight:700;margin-top:6px">Koppla elmätare</button></div>` : ""}
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
      ${rec.length ? `<button class="icobtn" id="approveallbtn" style="font-weight:700">Ett tryck sparar allt och startar aktiv styrning</button>
      <button class="icobtn" id="approveshadowbtn">Spara och starta i skuggläge i stället</button>` : ""}
      <button class="icobtn" id="approvegoto">${esc(I18N.tr("Visa varje enhet och välj själv"))}</button>
    </div>
    <div class="note" id="approveerr" style="margin-top:6px"></div>
  </div>`;
  slot.querySelector("#approvegoto").onclick = gotoSettings;
  const meterBtn = slot.querySelector("#approvemeter");
  if (meterBtn) meterBtn.onclick = () => {
    openPage("installningar");
    setTimeout(() => {
      const el = document.getElementById("metercard");
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 600);
  };
  const showSaved = (r) => {
    const notSaved = (r.not_saved || []).map((n) =>
      `<div class="note" style="margin-top:4px">⚠️ <b>${esc(n.name)}</b>: ${esc(I18N.tr(n.why))}</div>`).join("");
    const act = r.activation || {};
    const head = act.state === "probing" ? "Sparat — provskrivning pågår"
      : (act.state === "sharp" || act.state === "already_sharp" || r.shadow === false)
        ? "Sparat — aktiv styrning på" : "Sparat i skuggläge";
    const missingAct = [...(act.blocked || []), ...(act.attention || [])];
    slot.innerHTML = `<div class="card" id="approvecard" style="margin-bottom:16px;border-color:var(--primary,#1D6FB8)">
      <div style="font-size:1.1rem;font-weight:700">✓ <span>${esc(I18N.tr(head))}</span></div>
      <div class="note" style="margin-top:4px">${esc(I18N.tr(r.why || ""))}</div>
      ${missingAct.length ? `<div class="note" style="margin-top:4px">⚠️ <span>Det här saknas innan aktiv styrning kan starta:</span> ${missingAct.map((t) => esc(I18N.tr(t))).join(", ")}</div>` : ""}
      ${act.error ? `<div class="note" style="margin-top:4px">⚠️ ${esc(I18N.tr(act.error))}</div>` : ""}
      ${notSaved}
      <button class="icobtn" id="approveundo" style="margin-top:10px">Ångra</button></div>`;
    // Delvis sparat får aldrig se klart ut — kvarvarande delar visas
    // direkt med nästa tryck, och kortet byggs om ur senaste
    // sökningen (ingen omskanning) om osparat hittat återstår.
    const remaining = Array.isArray(r.onboarding_missing)
      ? onboardingCardHtml(r.onboarding_missing) : "";
    if (remaining) {
      slot.insertAdjacentHTML("afterend", remaining);
      mountOnboardingCard();
    } else {
      const onboarding = document.getElementById("onboardingcard");
      if (onboarding && r.equipment_saved) onboarding.remove();
    }
    slot.querySelector("#approveundo").onclick = async () => {
      try { await postJSON("api/home-search/restore", {}); renderOversikt(); }
      catch (e) { toast(userErr(e)); }
    };
    if ((r.onboarding_missing || []).some((m) => m.id === "utrustning" || m.id === "lastmatare")) {
      const again = document.createElement("div");
      again.id = "approveslot2";
      slot.insertAdjacentElement("afterend", again);
      slot.id = "approveslot-done"; again.id = "approveslot";
      mountApproveCard({ onboarding_missing: r.onboarding_missing });
    }
  };
  const approveWithMode = async (mode, btn) => {
    btn.disabled = true;
    const rows = rec.map((r) => ({ id: r.id, owner: r.owner,
      sources: r.sources, kind: r.kind, name: r.name }));
    try {
      showSaved(await postJSON("api/home-search/approve-all",
        { devices: rows, mode }));
    } catch (e) {
      btn.disabled = false;
      const err = slot.querySelector("#approveerr");
      if (err) err.textContent = userErr(e);
      toast(userErr(e));
    }
  };
  const btn = slot.querySelector("#approveallbtn");
  if (btn) btn.onclick = () => approveWithMode("active", btn);
  const shadowBtn = slot.querySelector("#approveshadowbtn");
  if (shadowBtn) shadowBtn.onclick = () => approveWithMode("shadow", shadowBtn);
  slot.querySelectorAll(".approve-save-anyway").forEach((b) => {
    b.onclick = async () => {
      b.disabled = true;
      try {
        showSaved(await postJSON("api/home-search/owner", {
          device_id: b.dataset.id, owner: b.dataset.owner,
          sources: b.dataset.sources.split(",").filter(Boolean),
          kind: b.dataset.kind, name: b.dataset.name }));
      } catch (e) {
        b.disabled = false;
        const err = slot.querySelector("#approveerr");
        if (err) err.textContent = userErr(e);
        toast(userErr(e));
      }
    };
  });
}

async function mountOnboardingReminder() {
  const slot = document.getElementById("reminderslot");
  if (!slot || slot.dataset.done) return;
  slot.dataset.done = "1";
  let st;
  try { st = await api("api/onboarding-reminder"); } catch (e) { return; }
  if (!st || !st.due) return;
  const why = st.reason === "utrustning"
    ? "Ingen utrustning är sparad än, så det finns ingenting att styra. Tryck Sök i mitt hem så letar EnergyWizard åt dig."
    : st.reason === "skugglage"
    ? "Allt är sparat men styrningen kör fortfarande i skuggläge. Slå på skarp styrning överst när du litar på planen."
    : "Några delar saknas innan EnergyWizard kan styra skarpt. Kortet ovan visar exakt vad och nästa tryck.";
  slot.innerHTML = `<div class="card" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
    <div style="font-size:1.1rem;font-weight:700">🧭 <span>Installationen har inte kommit i mål än</span></div>
    <div class="note" style="margin-top:4px"><span>${esc(why)}</span></div>
    <div class="note" style="margin-top:8px"><span>Fastnat? Skriv vad du har för utrustning — värmepump, batteri, laddbox — så hjälper vi dig vidare.</span></div>
    <textarea id="reminderreply" rows="3" style="width:100%;margin-top:8px" placeholder="Min utrustning är..."></textarea>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
      <button class="icobtn" id="remindersend" style="font-weight:700">Skicka svaret</button>
      <button class="icobtn" id="reminderdismiss">Jag avstår, påminn mig inte igen</button>
    </div>
    <div class="note" id="reminderstatus" style="margin-top:6px"></div>
  </div>`;
  const status = slot.querySelector("#reminderstatus");
  slot.querySelector("#remindersend").onclick = async () => {
    const message = slot.querySelector("#reminderreply").value.trim();
    if (!message) { status.textContent = "Skriv något först."; return; }
    try {
      const r = await postJSON("api/onboarding-reminder/reply", { message });
      slot.innerHTML = `<div class="card" style="margin-bottom:16px"><div class="note">Tack! Svaret är skickat${r.ref ? " (" + esc(r.ref) + ")" : ""}. Vi svarar skriftligt.</div></div>`;
    } catch (e) { status.textContent = userErr(e); }
  };
  slot.querySelector("#reminderdismiss").onclick = async () => {
    try { await postJSON("api/onboarding-reminder/dismiss", {}); } catch (e) {}
    slot.innerHTML = "";
  };
}

async function renderOversikt() {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  const d = await api("api/overview");
  if (d.ok && d.no_log_yet) {
    // #1020: mätare + pris räcker. Översikten visas direkt, saknade delar
    // märks ärligt och kompletteras senare - guiden körs aldrig om.
    main.innerHTML = `
      <div id="approveslot"></div>
      <div id="diskslot"></div>
      <div id="progressiveslot"></div>
      <div id="connectionslot"></div>
      <div id="historyslot"></div>
      ${premiumTopReminderHtml(d.planner_cloud)}
      ${d.planner_cloud && d.planner_cloud.state ? `<div class="card" style="margin-bottom:16px">${premiumStripHtml(d.planner_cloud, [], !!premiumTopReminderHtml(d.planner_cloud))}</div>` : ""}
      <div class="card" style="margin-bottom:16px">
        <div style="font-size:1.1rem;font-weight:700">👋 <span>Översikten är igång med det du har</span></div>
        <div class="note" style="margin-top:6px;line-height:1.5"><span>EnergyWizard har inte loggat något än, men det här räcker för att börja. Resten kan du lägga till senare under Inställningar, utan att köra guiden igen.</span></div>
        ${d.price != null ? `<div class="note" style="margin-top:8px">💸 <span><b>Spotpris</b> ${fmt(d.price, 2, " " + moneyUnit() + "/kWh")}</span></div>` : ""}
        <button class="icobtn" id="gotosettings" style="margin-top:10px"><span>Komplettera under Inställningar</span></button>
      </div>`;
    document.getElementById("gotosettings").onclick = () => openPage("installningar");
    const fill = (id, html) => { const slot = document.getElementById(id); if (!slot || slot.dataset.filled || !html) return false; slot.dataset.filled = "1"; slot.innerHTML = html; return true; };
    storageWarningCard(fill);
    progressiveCard(fill, d.progressive);
    connectionCard(fill, true);
    if (localStorage.getItem("ew_history_import_dismissed") !== "1") importedHistoryCard(fill);
    mountApproveCard(d);
    return;
  }
  if (!d.ok) {
    // "Ingen data i sensor_log än" = smartbox har inget house_config ännu, oftast en
    // helt ny installation - en bar felrad ger ingen ledtråd om vad man ska göra.
    main.innerHTML = `<div id="approveslot"></div><div id="diskslot"></div><div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">👋 Välkommen till EnergyWizard!</div>
      <div class="note" style="margin-top:6px">${esc(d.error || "Ingen data än")} - troligen en ny installation. Gå till
        <b>Inställningar</b> och kör entitetsväljaren för att hitta din värmepump, bilar, solceller m.m. i Home
        Assistant. Kryssa i det du har och tryck <b>Spara och starta</b> (eller ladda ner filen som din
        <code>house_config.yaml</code> och starta om smartbox, om du skrivit din config själv).</div>
      <button class="icobtn" id="gotosettings" style="margin-top:10px">Gå till Inställningar</button>
    </div>${Array.isArray(d.onboarding_missing) && d.onboarding_missing.length ? onboardingCardHtml(d.onboarding_missing) : ""}`;
    document.getElementById("gotosettings").onclick = () => openPage("installningar");
    mountOnboardingCard();
    // #457: är databasen nere/full disk är det här enda skärmen användaren
    // ser - disk/databas-varningen måste synas även här, inte bara på en
    // fungerande Översikt.
    const fillDisk = (id, html) => { const slot = document.getElementById(id); if (!slot || slot.dataset.filled || !html) return false; slot.dataset.filled = "1"; slot.innerHTML = html; return true; };
    storageWarningCard(fillDisk);
    mountApproveCard(d);
    return;
  }
  const emoji = d.mode === "CHEAP" ? "🟢" : d.mode === "EXPENSIVE" ? "🔴" : "⏸️";
  const netLabel = d.net_power_w != null && d.net_power_w < 0 ? "☀️ Netto (Säljer!)" : "🔌 Netto (Köper)";
  // #180: bara för den som har en effekttariff (egna tider) eller tidstariff inställd - inte standardtiderna
  const tariffRow = d.high_load_source === "egen" ? `⚡ Aktuell effekttariff: ${d.is_high_load ? "🔴 Höglast" : "🟢 Baslast"}`
    : d.high_load_source === "tidstariff" ? `⚡ Tidstariff just nu: ${d.is_high_load ? "🔴 Höglast" : "🟢 Låglast"}` : "";
  main.innerHTML = `
    <div id="shadowslot"></div>
    <div id="autosharpslot"></div>
    <div id="shadowreportslot"></div>
    <div id="autofoundslot"></div>
    <div id="deadslot"></div>
    <div id="alertslot"></div>
    <div id="diskslot"></div>
    <div id="tokenslot"></div>
    <div id="progressiveslot"></div>
    <div id="connectionslot"></div>
    <div id="updslot"></div>
    <div id="nextstepslot"></div>
    <div id="androidpromoslot"></div>
    <div id="reminderslot"></div>
    <div id="approveslot"></div>
    <div id="onboardingslot"></div>
    <div id="historyslot"></div>
    <div id="premiumtopslot">${premiumTopReminderHtml(d.planner_cloud)}</div>
        <div id="plannerslot"></div>
    ${(d.ftw_problems || []).filter((s) => s.calibrating).map((s) => `<div class="card" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
      <b>⚠️ Batteriet kalibrerar</b>
      <div class="note" style="margin-top:6px;line-height:1.5">Batteriet kalibrerar just nu och struntar i effektgränser tills det är klart. EnergyWizard skickar inga kommandon under tiden.<br>
      När kalibreringen är klar återgår styrningen av sig själv. Du behöver inte göra något.</div></div>`).join("")}
    ${(d.ftw_problems || []).filter((s) => !s.calibrating).map((s) => `<div class="card" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)">
      <b>⚠️ Växelriktaren svarar inte (FTW-drivrutinen ${esc(s.driver)}, ${esc(s.host || "")}:${esc(String(s.port || ""))})</b>
      <div class="note" style="margin-top:6px;line-height:1.5">Därför saknas sol och batteri på Översikt, Solceller och Historik. Fel: ${esc(s.error || "inget svar")}.<br>
      Kontrollera IP-adress och port i Inställningar → Skanna mitt Home Assistant (FTW-drivrutin), och att växelriktarens lokala gränssnitt är påslaget
      (Fronius: <i>Solar API</i> för port 80 eller <i>Modbus TCP</i> för port 502 i växelriktarens webbsida). Får du data i Home Assistant redan kan du i stället välja de entiteterna och ingen FTW-drivrutin.${sendLogBtn()}</div></div>`).join("")}
    <div class="card" style="margin-bottom:16px">
      <div class="dhead" style="font-size:18px;font-weight:750">${emoji} ${decisionHeadlineHtml(d.decision)}</div>
      <div class="note heat-pump-readings">
        💸 <span><b>Spotpris</b> ${fmt(d.price, 2, " " + moneyUnit() + "/kWh")}</span>
        · <span><b>Totalt pris</b> ${fmt(d.total_purchase_price, 2, " " + moneyUnit() + "/kWh")}</span>
        · <span>🌡️ <span>Inne</span> ${fmt(d.indoor_temp, 1, "°C")} (<span>mål</span> ${fmt(d.indoor_target, 1, "")})</span>
        · <span>🌳 <span>Ute</span> ${fmt(d.outdoor_temp, 1, "°C")}</span>
      </div>
    </div>
    ${rightNowCard()}
    <div id="planslot" style="margin-bottom:16px"></div>
    <div id="savingsslot" style="margin-bottom:16px"></div>
    ${tariffRow ? `<div class="card" style="margin-bottom:16px"><span class="note">${tariffRow}</span></div>` : ""}
    <details class="ov-details">
      <summary>Detaljer</summary>
      <div class="grid" style="margin-bottom:16px">
      ${d.price != null ? metricCard("⚡", "Elpris just nu", fmtKrOre(d.price) + "/kWh") : ""}
      ${d.indoor_temp != null ? metricCard("🌡️", "Inne", fmt(d.indoor_temp, 1, "°C"), `Mål ${fmt(d.indoor_target, 1, "°C")}${d.indoor_humidity != null ? " · 💧 " + pct(d.indoor_humidity) : ""}`) : ""}
      ${d.outdoor_temp != null ? metricCard("🌲", "Ute (Pump)", fmt(d.outdoor_temp, 1, "°C")) : ""}
      ${d.net_power_w != null ? metricCard(d.net_power_w < 0 ? "☀️" : "🔌", d.net_power_w < 0 ? "Netto (Säljer!)" : "Netto (Köper)", effekt(d.net_power_w)) : ""}
      ${d.pv_power_w != null ? metricCard("☀️", "PV-effekt", effekt(d.pv_power_w)) : ""}
      ${d.water_temp != null ? metricCard("🛁", "Varmvatten", fmt(d.water_temp, 1, "°C")) : ""}
      ${d.ev_power_kw != null ? metricCard("🚗", "EV Laddning", effekt(d.ev_power_kw * 1000)) : ""}
      ${d.heat_battery ? `<div class="card"><div class="note">🔋 Värmebatteri</div><div style="margin-top:8px">${heatBatteryHtml(d.heat_battery, true)}</div></div>` : ""}
      </div>
    </details>
    <div id="timelineslot"></div>
    <div class="note" style="margin-top:10px">Senast mätt: ${esc(String(d.sthlm_time || "").slice(0, 16))}</div>`;
  mountFlow("flowslot");
  mountAutoFound();
  mountSavings("savingsslot");
  mountPlan("planslot", d.planner_cloud);
  const fillBanner = (id, html) => {                     // platsen finns från början, så sidan inte hoppar och rubriken inte begravs
    const slot = document.getElementById(id);
    if (!slot || !slot.isConnected || slot.dataset.filled || !html) return false;
    slot.dataset.filled = "1";
    slot.innerHTML = html;
    return true;
  };
  // Status som faller vid en omstart/uppdatering får inte fastna som
  // okänd när servern svarar igen (Emil 2026-12-26: Moln ? /
  // Skarp ? + två felbanners kvar efter deployen). Felbannern visas ärligt
  // direkt, men läsningen försöks igen med växande paus och bannern
  // rensas/ersätts så fort ett svar kommer. 401 försöks inte igen -
  // då är det inloggningen som gäller, inte ett tillfälligt fel.
  const setBanner = (id, html) => {
    const slot = document.getElementById(id);
    if (!slot || !slot.isConnected) return false;
    slot.dataset.filled = html ? "1" : "";
    slot.innerHTML = html || "";
    return true;
  };
  const retryStatus = (id, attempt, load) => {
    if (attempt >= 8) return;
    setTimeout(() => {
      const slot = document.getElementById(id);
      if (slot && slot.isConnected) load(attempt + 1);
    }, Math.min(60000, 3000 * 2 ** attempt));
  };
  const loadControlAlerts = (attempt = 0) => api("api/control-alerts").then((r) => {                // en enhet som inte gör som den blir tillsagd syns i sin plats
    if (!r || !r.alerts || !r.alerts.length) { setBanner("alertslot", ""); return; }
    const hasFault = r.alerts.some((a) => a.level !== "info");
    if (setBanner("alertslot", `<div id="ctrlalerts">${r.alerts.map((a) => `<div class="card" style="margin-bottom:16px;border:1.5px solid ${a.level === "info" ? "#1D6FB8" : "#ef4444"}">
      <b>${a.level === "info" ? "ℹ️" : "⚠️"} <span>${esc(a.device)}</span>: <span>${esc(a.title)}</span></b><div style="margin-top:4px">${esc(a.text)}</div><div class="note">${esc(a.hint)}</div>${a.level === "info" ? "" : sendLogBtn()}</div>`).join("")}${hasFault ? haSupportCardHtml(r.alerts) : ""}</div>`) && hasFault) mountHaSupportCard();
  }).catch((e) => {
    setBanner("alertslot", `<div class="card" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)"><b>⚠️ Kontrollvarningar kunde inte läsas</b><div class="note" style="margin-top:4px">${esc(userErr(e))} - det betyder inte att allt är bra, bara att läget är okänt just nu.</div></div>`);
    if (!e || e.message !== "not authed") retryStatus("alertslot", attempt, loadControlAlerts);
  });
  loadControlAlerts();
  api("api/update-status").then((u) => {                // uppdateringstryck (punkt 2): banner först när huset ligger >2 versioner efter
    const st = u && u.status;
    window._ewUpdateStatus = st || null;                // guideknuffen i tom skanning läser samma svar
    if (!st) return;
    // Versionsraden ska alltid synas på Översikt (Emil 2026-12-31): vilken
    // version man kör och vilken som är senaste. Är en nyare ute är raden
    // tryckbar och uppdaterar med provkörning/rollback (updnow nedan);
    // avfärdad banner eller <=2 versioner efter ger en smal rad i stället
    // för ingenting.
    // Versionsraden bor diskret i headern (Emil 2027-01-01); kort på Översikt
    // bara när en nyare version faktiskt väntar och bannern är förfallen.
    if (!st.outdated || !st.latest || st.banner_due === false
      || localStorage.getItem("ew_update_dismissed_" + st.latest) === "1") return;
    const slim = false;
    const verRow = `<span>Du kör</span> v${esc(st.running || "?")}${st.latest ? ` · <span>senaste</span> v${esc(st.latest)}${st.outdated ? "" : " ✓"}` : ""}`;
    const how = st.kind === "addon" ? "Home Assistant → Inställningar → Tillägg → ⋮ → Sök efter uppdateringar, öppna sedan EnergyWizard → Uppdatera" : st.install === "commit" ? "docker pull ghcr.io/murre87/energywizard:latest och starta om containern (eller Watchtower)" : "docker compose pull (eller Watchtower)";
    const behind = st.versions_behind != null ? ` <span>Du ligger ${st.versions_behind} versioner efter.</span>` : "";
    const lead = slim ? verRow
      : (u.nudge && u.nudge.text ? esc(u.nudge.text)
      : `Ny version ${esc(st.latest)} (du kör ${esc(st.running || "en äldre")}).`);
    if (!fillBanner("updslot", `<div class="card" id="updbanner" style="margin-bottom:16px${slim ? ";padding:10px 14px" : ";border-color:var(--warn)"}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <div>${slim && !st.outdated ? "✓" : "⬆️"} <b>${lead}</b>${slim ? "" : behind}
          <div class="note" id="updhow" hidden style="margin-top:4px"><span>Uppdatera:</span> ${how}. <a href="${esc(st.changelog)}" target="_blank" rel="noopener">Vad är nytt</a></div></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${st.outdated && st.latest ? `<button type="button" class="icobtn" id="updnow" style="font-weight:700">Uppdatera nu</button>` : ""}
          ${slim ? "" : `<button type="button" class="icobtn" id="upddismiss" style="opacity:.8">Visa inte igen för den här versionen</button>`}
        </div>
      </div></div>`)) return;
    const updBtn = document.getElementById("updnow");
    if (updBtn) updBtn.onclick = async () => {
      // Provkörning med automatisk återgång (bakom flagga, ägaren): knappen
      // uppdaterar hela installationen och rullar själv tillbaka vid fel.
      // Utan flagga/vakt visas den gamla ärliga instruktionen som förut.
      const tr = await api("api/update-trial").catch(() => null);
      if (!tr || !tr.enabled) {
        const el = document.getElementById("updhow");
        if (el) el.hidden = !el.hidden;
        return;
      }
      const note = tr.automatic_rollback
        ? "Den nya versionen provas. Kraschar den eller bevisas den inte frisk i tid går installationen själv tillbaka till den gamla versionen."
        : "Home Assistant tar en backup först. Går något fel återställer du backupen i Home Assistant.";
      if (!confirm(note)) return;
      const btn = document.getElementById("updnow");
      btn.disabled = true; btn.textContent = "Provkörning pågår";
      try {
        await api("api/update-trial-start", { method: "POST", body: JSON.stringify({}) });
        btn.textContent = "Provkörning pågår";
      } catch (e) {
        btn.disabled = false; btn.textContent = "Uppdatera nu";
        alert(e.message || "Uppdateringen startade inte.");
      }
    };
    const disBtn = document.getElementById("upddismiss");
    if (disBtn) disBtn.onclick = () => {
      // Avfärda krymper bannern till den smala versionsraden - raden med
      // kör/senaste och Uppdatera-knappen ska alltid finnas kvar.
      localStorage.setItem("ew_update_dismissed_" + st.latest, "1");
      const card = document.getElementById("updbanner");
      if (card) card.remove();   // versionsraden i headern finns alltid kvar
    };
  }).catch(() => {});
  const loadShadow = (attempt = 0) => api("api/shadow").then((sh) => {                       // skuggläget syns i sin plats överst, så ingen tror att huset styrs
    // Döda givare (punkt 3): exakt vilken givare som saknas, vad det
    // betyder och vad som försökts — även i skuggläge. Motorn rensar
    // tillståndet när givaren svarar igen, så kortet försvinner då.
    const deadRows = (sh && sh.dead_sensors && sh.dead_sensors.rows) || [];
    setBanner("deadslot", deadRows.length ? `<div class="card" id="deadbanner" style="margin-bottom:16px;border-color:var(--warn)">
      <div>⚠️ <b>Givare som inte svarar</b></div>
      ${deadRows.map((r) => `<div style="margin-top:6px">${esc(I18N.tr(r.message))}</div>`).join("")}
      <div style="margin-top:8px">${sendLogBtn()}</div>
    </div>` : "");
    // #1121: även när huset styrs skarpt ska en obekräftad overifierad
    // värmepump synas här - den simuleras bara tills ägaren bekräftar.
    const pumpShadowed = sh && Array.isArray(sh.shadowed_controls) && sh.shadowed_controls.includes("heat_pump");
    // Skarp-grind (veckokoll punkt 4): pausad styrning på trasig
    // grunddata syns med orsak även när huset i övrigt är skarpt.
    const gate = sh && sh.sharp_gate;
    if (!sh.active && gate && (gate.reasons || []).length) {
      if (!setBanner("shadowslot", `<div class="card" id="gatebanner" style="margin-bottom:16px;border-color:var(--warn)">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
          <div>⏸️ <b>Skarp styrning pausad:</b> ${(gate.reasons || []).map((r) => `<span>${esc(I18N.tr(r.text))}</span>`).join(" ")}
            <a href="#" id="gatego" style="margin-left:6px">Öppna Inställningar</a></div>
        </div></div>`)) return;
      document.getElementById("gatego").onclick = (e) => { e.preventDefault(); openPage("installningar"); };
      return;
    }
    if (!sh || (!sh.active && !pumpShadowed)) { setBanner("shadowslot", ""); return; }
    const actBtn = !sh.active || sh.forced_by_env ? "" : `<button type="button" class="icobtn" id="shadowactivate" style="font-weight:700">⚡ Slå på skarp styrning</button>`;
    if (!setBanner("shadowslot", `<div class="card" id="shadowbanner" style="margin-bottom:16px;border-color:var(--warn)">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <div>🕶️ <b>${sh.active ? "Skuggläge:" : "Värmepumpen i skuggläge:"}</b> <span>${esc(I18N.tr(sh.active ? shadowScopeText(sh) : shadowedControlsText(sh)))}</span>
          ${sh.active && pumpShadowed ? `<span class="note">${esc(I18N.tr(shadowedControlsText(sh)))}</span>` : ""}
          ${sh.active && !(Array.isArray(sh.scoped_controls) && sh.scoped_controls.length) ? `<span class="note">Ingen besparing sker förrän skuggläget stängs av.</span>` : ""}
          <a href="#" id="shadowgo" style="margin-left:6px">${sh.active ? "Se vad den hade gjort" : "Bekräfta under Inställningar"}</a></div>
        ${actBtn}
      </div></div>`)) return;
    document.getElementById("shadowgo").onclick = (e) => { e.preventDefault(); openPage("installningar"); };
    const btn = document.getElementById("shadowactivate");
    // #953: skarp styrning startas via verifieringen "Stämmer detta?", aldrig direkt.
    if (btn) btn.onclick = () => { if (window.openVerification) window.openVerification(); };
  }).catch((e) => {
    // Punkt 17: skuggvarningen får inte försvinna tyst vid API-fel.
    setBanner("shadowslot", `<div class="card" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)"><b>⚠️ Skuggläget kunde inte läsas</b><div class="note" style="margin-top:4px">${esc(userErr(e))} - utgå inte från att skarp styrning är på eller av förrän servern svarar.</div></div>`);
    if (!e || e.message !== "not authed") retryStatus("shadowslot", attempt, loadShadow);
  });
  loadShadow();
  if (localStorage.getItem("ew_android_promo_dismissed") !== "1" && !/EnergyWizardAndroid\//.test(navigator.userAgent)) {
    if (fillBanner("androidpromoslot", `<div class="card" id="androidpromobanner" style="margin-bottom:16px;border-color:var(--primary,#1D6FB8)">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <div>
          <b>📱 EnergyWizard finns som Android-app</b>
          <div class="note" style="margin-top:4px"><span>Tre skalbara hemskärmswidgets (elpris och 24h-graf, kommande körningar och elbil), direktuppdatering via avisering och enkel QR-parning under fliken</span> <b>App</b>.</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="icobtn" id="androidpromoopen">Öppna fliken App</button>
          <button class="icobtn" id="androidpromodismiss" style="opacity:.8">Visa inte igen</button>
        </div>
      </div>
    </div>`)) {
      document.getElementById("androidpromoopen").onclick = () => openPage("app");
      document.getElementById("androidpromodismiss").onclick = () => {
        localStorage.setItem("ew_android_promo_dismissed", "1");
        const slot = document.getElementById("androidpromoslot");
        if (slot) slot.innerHTML = "";
      };
    }
  }
  // Fastnade installationer: exakt vad som saknas (utrustning/mätare/
  // säkring/innetemp) med åtgärden i samma kort. Räknas live på servern
  // (onboarding_status.py) och försvinner av sig självt när det är löst —
  // inget bortklickande som gömmer ett blockerande fel för alltid.
  if (d.next_step && d.next_step.id) {
    if (fillBanner("nextstepslot", nextStepCardHtml(d.next_step))) mountNextStepCard();
  }
  if (Array.isArray(d.onboarding_missing) && d.onboarding_missing.length) {
    if (fillBanner("onboardingslot", onboardingCardHtml(d.onboarding_missing))) {
      mountOnboardingCard();
    }
  }
  mountApproveCard(d);
  mountOnboardingReminder();
  if (localStorage.getItem("ew_history_import_dismissed") !== "1") importedHistoryCard(fillBanner);
  storageWarningCard(fillBanner);
  haTokenCard(fillBanner);
  progressiveCard(fillBanner, d.progressive);
  connectionCard(fillBanner, true);
  if (d.planner_cloud && d.planner_cloud.state === "inactive" && !d.planner_cloud.opt_out && !d.planner_cloud.auto_pending && localStorage.getItem("ew_planner_nudge_dismissed") !== "1") {
    if (fillBanner("plannerslot", `<div class="card" id="plannercloudbanner" style="margin-bottom:16px;border-color:var(--acc,#10b981)">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <div style="flex:1 1 260px">
          <b>✨ <span>Molnplaneringen är inte påslagen</span></b>
          <div class="note" style="margin-top:4px"><span>Den kopplas normalt på automatiskt, anonymt och utan e-post, gratis under öppen beta med låg avgift på sikt. Hos dig är den avstängd eller pausad i inställningarna.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span> <a href="#om" id="planneromlink" style="color:var(--acc)"><span>Läs mer under Om EnergyWizard</span></a>.</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="icobtn" data-planner-opt="opt-in" style="font-weight:700;background:var(--primary);color:#fff;border-color:var(--acc)"><span>Slå på aktiv styrning</span></button>
          <button class="icobtn" id="plannerdismiss"><span>Visa inte igen</span></button>
        </div>
      </div>
    </div>`)) {
      document.getElementById("planneromlink").onclick = (e) => { e.preventDefault(); openPage("om"); };
      document.getElementById("plannerdismiss").onclick = () => {
        localStorage.setItem("ew_planner_nudge_dismissed", "1");
        const slot = document.getElementById("plannerslot");
        if (slot) slot.innerHTML = "";
      };
    }
  }
  mountTimeline("timelineslot");
  portalCard(main);                                       // frivillig registrering för optimeringsmotorn (news_systest.js)
  autoSharpCard();                                        // auto-skarpt om 7 dagar: nedräkning + opt-out (news_systest.js)
  shadowReportCard();                                     // skugglägesrapport efter 30/60 räknade dygn (news_systest.js)
}

function badge(cls, text) { return `<span class="badge ${cls}">${text}</span>`; }

function statTile(label, value, sub) {
  return `<div class="stat"><div class="v">${value}</div><div class="l">${label}</div>${sub ? `<div class="l">${sub}</div>` : ""}</div>`;
}

function barRow(name, pct, valueLabel, color) {
  const p = pct == null ? 0 : Math.max(0, Math.min(100, pct));
  const bg = color ? `;background:${color}` : "";
  return `<div class="barrow"><div class="name">${name}</div><div class="track"><div class="fill" style="width:${p}%${bg}"></div></div><div class="val">${valueLabel}</div></div>`;
}

function lineChart(elId, series, opts) {
  const el = document.getElementById(elId);
  if (!el || !series.length) return;
  const unit = (opts && opts.unit) || "";
  const dec = opts && opts.decimals != null ? opts.decimals : 2;
  const yKey = (opts && opts.yKey) || "p";
  const chart = echarts.init(el, null, { renderer: "svg" });
  chart.setOption({
    grid: { left: 46, right: 16, top: unit ? 28 : 16, bottom: 36 },
    tooltip: {
      trigger: "axis",
      formatter: (ps) => {
        const pt = ps && ps[0] ? series[ps[0].dataIndex] : null;
        if (!pt) return "";
        const t = pt.t ? `${pt.t.slice(5, 10).replace("-", "/")} ${pt.t.slice(11, 16)}` : "";
        return `<b>${esc(t)}</b><br>${esc(fmt(pt[yKey], dec, unit ? " " + unit : ""))}`;
      },
    },
    xAxis: { type: "category", data: series.map(p => p.t.slice(11, 16)), axisLabel: { interval: Math.ceil(series.length / 8) }, axisLine: { lineStyle: { color: "#93a0b8" } } },
    yAxis: { type: "value", name: unit, nameTextStyle: { color: "#93a0b8" }, axisLine: { lineStyle: { color: "#93a0b8" } }, splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } }, ...(opts && opts.yAxis) || {} },
    series: [{ type: "line", data: series.map(p => p[yKey]), step: opts && opts.step, lineStyle: { color: (opts && opts.color) || "#1D6FB8", width: 2 }, areaStyle: { color: (opts && opts.areaColor) || "rgba(29,111,184,.14)" }, symbol: "none" }],
  });
  new ResizeObserver(() => chart.resize()).observe(el);
}

async function loadPage(path, build) {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  let d;
  try { d = await api(path); } catch (e) { main.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; return; }
  if (!d.ok) { main.innerHTML = `<div class="placeholder">${esc(d.error || "Kunde inte läsa data")}</div>`; return; }
  main.innerHTML = build(d);
  return d;
}

function evPlanChart(elId, d) {
  const el = document.getElementById(elId);
  if (!el) return;
  const mut = "#93a0b8";
  const times = [...new Set([...d.plan.map((p) => p.t.slice(0, 16)), ...d.plan_prices.map((p) => p.t.slice(0, 16))])].sort();
  const first = d.plan[0].t.slice(0, 16), last = d.plan[d.plan.length - 1].t.slice(0, 16);
  const ts = times.filter((t) => t >= first.slice(0, 13) && t <= last);       // planens första timme -> sista slotten
  const cars = [...new Set(d.plan.map((p) => p.car))];
  const byKey = {}; d.plan.forEach((p) => { byKey[p.car + p.t.slice(0, 16)] = p; });
  const priceAt = (t) => { let v = null; d.plan_prices.forEach((p) => { if (p.t.slice(0, 16) <= t) v = p.p; }); return v; };
  const chart = echarts.init(el, null, { renderer: "svg" });
  chart.setOption({
    grid: { left: 46, right: 56, top: 30, bottom: 30 }, legend: { top: 0, textStyle: { color: mut } },
    tooltip: { trigger: "axis", formatter: (ps) => { const t = ts[ps[0].dataIndex];
      return [`<b>${t.slice(5, 10).replace("-", "/")} ${t.slice(11, 16)}</b>`, ...cars.map((c) => { const p = byKey[c + t]; return p ? `${c[0].toUpperCase() + c.slice(1)}: ${p.kw.toFixed(1)} kW${p.soc0 != null ? ` · ${Math.round(p.soc0)} → ${Math.round(p.soc1)} %` : ""}` : null; }).filter(Boolean),
        priceAt(t) != null ? `Elpris ${priceAt(t).toFixed(2)} ${moneyUnit()}/kWh` : ""].filter(Boolean).join("<br>"); } },
    xAxis: { type: "category", data: ts.map((t) => t.slice(11, 16)), axisLabel: { color: mut, interval: (i) => ts[i].slice(14, 16) === "00" && Number(ts[i].slice(11, 13)) % 2 === 0 } },
    yAxis: [{ type: "value", name: "kW", nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { lineStyle: { color: "rgba(148,163,184,.12)" } } },
            { type: "value", name: moneyUnit() + "/kWh", nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { show: false } }],
    series: [...cars.map((c) => ({ name: c[0].toUpperCase() + c.slice(1), type: "bar", stack: "ev", color: CAR_COL[cars.indexOf(c) % CAR_COL.length], data: ts.map((t) => (byKey[c + t] ? byKey[c + t].kw : 0)), itemStyle: { color: CAR_COL[cars.indexOf(c) % CAR_COL.length], borderRadius: 2 } })),
             { name: "Elpris", type: "line", color: "#fbbf24", step: "end", yAxisIndex: 1, data: ts.map(priceAt), symbol: "none", lineStyle: { color: "#fbbf24", width: 2 } }],
  });
  new ResizeObserver(() => chart.resize()).observe(el);
}

const WD = ["Mån", "Tis", "Ons", "Tor", "Fre", "Lör", "Sön"];
const WD_LONG = ["måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag"];
// "Planen räknar nu med: fredag 07:00 · 100 %" - det mål motorn faktiskt använder (#142)
function goalDay(at) {
  const d = new Date(at), now = new Date(), tm = new Date(now.getTime() + 864e5);
  return d.toDateString() === now.toDateString() ? "idag" : d.toDateString() === tm.toDateString() ? "imorgon" : WD_LONG[(d.getDay() + 6) % 7];
}
function goalText(g) {
  if (!g) return `<span class="note">Inget påslaget schema - planen följer elpriset (och morgongolvet om det är på).</span>`;
  return `Planen räknar nu med: ${goalDay(g.at)} ${hhmm(new Date(g.at))}${g.soc != null ? " · " + g.soc + " %" : ""}`;
}

// #605: Easees egen månadshistorik. Lösenordet skickas bara vid sparning och kommer aldrig tillbaka.
const EE_KWH = (v) => v == null ? "–" : v.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { maximumFractionDigits: 0 }) + " kWh";
// #988: månaderna ur Home Assistant. Koderna översätts här, inte i svaret.
const METER_NOTE = {
  no_sensor: "Laddboxen har ingen energimätare med långtidsstatistik i Home Assistant.",
  no_stats: "Home Assistant har ingen månadshistorik för laddboxen. Det som redan syns där räcker, och EnergyWizard lägger inte till en egen gissning.",
  unreachable: "Fick ingen månadshistorik från Home Assistant just nu.",
};
function chargerMeterHtml(d) {
  if (!d || !d.show) return "";
  if (!d.adds) {
    const note = METER_NOTE[d.note] || METER_NOTE.no_stats;
    return `<div class="card"><h2>🔌 <span>Laddboxens mätare, månad för månad</span></h2>
      <div class="note"><span>${esc(note)}</span></div></div>`;
  }
  const partialLabel = {
    current: "Pågående månad",
    first: "Första månaden i statistiken, kan vara delmånad",
    current_first: "Pågående månad, första i statistiken",
  };
  const chargers = (d.chargers || []).map((ch) => {
    const months = (ch.months || []).map((m) => {
      const label = m.missing ? "Saknas i statistiken" : (partialLabel[m.partial] || "");
      return `<div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 8px;padding:4px 0;border-top:1px solid var(--line)"><span style="min-width:0"><span data-noi18n>${esc(m.month)}</span>${label ? ` <span class="note">${esc(label)}</span>` : ""}</span><b data-noi18n>${m.missing ? "–" : EE_KWH(m.kwh)}</b></div>`;
    }).join("");
    const cmp = ch.compare;
    const chNote = !months && ch.note ? `<div class="note"><span>${esc(METER_NOTE[ch.note] || METER_NOTE.no_stats)}</span></div>` : "";
    return `<div style="margin-top:12px"><div style="font-weight:700"><span data-noi18n>${esc(ch.name || ch.id)}</span></div>
      ${ch.total_12m_kwh != null ? `<div class="note"><span>Senaste 12 hela månaderna</span> <span data-noi18n>${EE_KWH(ch.total_12m_kwh)}</span></div>` : ""}
      ${cmp ? `<div class="note"><span>Hela månader i år</span> <span data-noi18n>${EE_KWH(cmp.this_kwh)}</span> <span>mot</span> <span data-noi18n>${EE_KWH(cmp.last_kwh)}</span> <span>samma månader</span> <span data-noi18n>${esc(String(cmp.last_year))}</span></div>` : ""}
      ${chNote}${months}</div>`;
  }).join("");
  return `<div class="card"><h2>🔌 <span>Laddboxens mätare, månad för månad</span></h2>
    <div class="note"><span>Ur Home Assistants långtidsstatistik. Ingen inloggning mot laddboxtillverkaren.</span></div>
    ${chargers}</div>`;
}
async function renderChargerMeter() {
  const box = document.getElementById("chargermeter");
  if (!box) return;
  let d;
  try { d = await api("api/charger-history"); }
  catch (e) { if (box.isConnected) box.innerHTML = ""; renderEaseeHistory(); return; }
  if (!box.isConnected) return;
  box.innerHTML = chargerMeterHtml(d);
  if (!d.show || d.offer_vendor) renderEaseeHistory(null, !!d.offer_vendor);
}
async function renderEaseeHistory(preset, complement) {
  const box = document.getElementById("easeehist"); if (!box) return;
  if (complement == null) complement = box.dataset.complement === "1";
  box.dataset.complement = complement ? "1" : "";
  let d = preset;
  if (!d) { try { d = await api("api/easee-history"); } catch (e) { if (box.isConnected) box.innerHTML = `<div class="card"><h2>Easee</h2><div class="note">${esc(userErr(e))}</div></div>`; return; } }
  if (!box.isConnected) return;
  const form = !d.owner ? "" : `<div style="margin-top:10px">
      <label for="eeuser"><span>E-post till Easee-kontot</span></label>
      <input id="eeuser" autocomplete="username" value="${esc(d.username || "")}" style="max-width:320px">
      <label for="eepass" style="display:block;margin-top:8px"><span>${d.configured ? "Nytt lösenord (lämna tomt för att behålla)" : "Lösenord"}</span></label>
      <input id="eepass" type="password" autocomplete="new-password" value="" style="max-width:320px">
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px">
        <button class="icobtn" id="eesave">Spara</button>
        ${d.configured ? `<button class="icobtn" id="eerefresh">Hämta igen</button><button class="icobtn" id="eeclear">Ta bort kontot</button>` : ""}
      </div>
      <div class="note" style="margin-top:6px"><span>Lösenordet sparas på samma ställe som nyckeln till Home Assistant och visas aldrig igen.</span></div></div>`;
  const chargers = (d.chargers || []).map((ch) => {
    const cmp = ch.compare;
    const years = (ch.years || []).slice().reverse().map((y) => `<div style="display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-top:1px solid var(--line)"><span data-noi18n>${esc(y.year)}</span><b data-noi18n>${EE_KWH(y.kwh)}${y.cost != null ? " · " + Math.round(y.cost).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) + " " + esc(y.currency || "kr") : ""}</b></div>`).join("");
    return `<div style="margin-top:12px"><div style="font-weight:700"><span data-noi18n>${esc(ch.name || ch.id)}</span></div>
      ${cmp ? `<div class="note"><span>Hittills i år</span> <span data-noi18n>${EE_KWH(cmp.this_kwh)}</span> <span>mot</span> <span data-noi18n>${EE_KWH(cmp.last_kwh)}</span> <span>samma månader</span> <span data-noi18n>${esc(cmp.last_year)}</span></div>` : ""}
      ${years || `<div class="note"><span>Inga månader från laddboxen än.</span></div>`}</div>`;
  }).join("");
  const lead = complement ? `<div class="note"><span>Komplement, bara för att Home Assistant saknar månadshistoriken.</span></div>` : "";
  box.innerHTML = `<div class="card"><h2>🔌 <span>Easee</span></h2>
    ${lead}
    <div class="note"><span>Laddboxens egen mätare, månad för månad. Den gäller före EnergyWizards uppskattning av elbilens förbrukning. Senaste timmen kan saknas, för boxen rapporterar en gång i timmen.</span></div>
    ${d.error ? `<div class="note" style="margin-top:8px">${esc(d.error)}</div>` : ""}
    ${d.fetched_at ? `<div class="note" style="margin-top:6px"><span>Hämtad</span> <span data-noi18n>${esc(String(d.fetched_at).slice(0, 16).replace("T", " "))}</span></div>` : ""}
    ${chargers}
    ${form}</div>`;
  if (!d.owner) return;
  const save = box.querySelector("#eesave");
  if (save) save.onclick = async () => {
    try { const r = await postJSON("api/easee-history", { username: box.querySelector("#eeuser").value, password: box.querySelector("#eepass").value });
      toast(r.error || "Sparat"); renderEaseeHistory(r); } catch (e) { toast(userErr(e)); }
  };
  const refresh = box.querySelector("#eerefresh");
  if (refresh) refresh.onclick = async () => { try { renderEaseeHistory(await api("api/easee-history?refresh=1")); } catch (e) { toast(userErr(e)); } };
  const clear = box.querySelector("#eeclear");
  if (clear) clear.onclick = async () => { if (!confirm("Ta bort Easee-kontot? Inloggningen och den hämtade historiken raderas.")) return; try { renderEaseeHistory(await postJSON("api/easee-history", { clear: true })); } catch (e) { toast(userErr(e)); } };
}

async function renderElbil() {
  const heat = await api("api/schedule/climate").catch(() => ({}));
  const heatCard = (c) => {
    const h = heat && heat[c.id];
    if (!h || !h.has_climate) return "";
    const wk = h.week || [];
    return `<div class="card" style="margin-top:12px;padding:12px">
      <div class="note">Kupévärme</div>
      <div class="note" style="margin:6px 0 8px">Varm till klockan, upp till två tider per dag och olika varje dag (till exempel morgon och hemresa). Bilen ska vara hemma eller inkopplad.</div>
      ${WD.map((d, i) => `<div class="clrow" style="display:flex;align-items:center;gap:6px 10px;padding:6px 0;border-top:1px solid var(--line);flex-wrap:wrap">
        <span style="width:34px;font-weight:600;flex:none">${d}</span>
        <div style="display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;flex:1 1 200px;min-width:0">
          ${[0, 1].map((k) => { const x = (wk[i] || [])[k] || { enabled: false, time: "07:00" }; return `<span style="display:inline-flex;align-items:center;gap:6px;flex:none"><label class="switch" style="flex:none"><input type="checkbox" class="cl-en" data-car="${esc(c.id)}" data-day="${i}" data-k="${k}" ${x.enabled ? "checked" : ""}><span class="slider"></span></label><input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="cl-t hhmm" data-car="${esc(c.id)}" data-day="${i}" data-k="${k}" value="${esc(x.time)}" style="flex:0 0 5.2em;width:5.2em;min-width:0;text-align:center"></span>`; }).join("")}
        </div>
      </div>`).join("")}
      <div style="display:flex;align-items:center;gap:8px;margin-top:8px;flex-wrap:wrap"><span>Temperatur</span>
        <input type="number" class="cl-c" data-car="${esc(c.id)}" min="15" max="28" step="0.5" value="${esc(h.temp)}" style="width:72px"> <span>°C</span></div>
      <div style="display:flex;align-items:center;gap:8px;margin-top:8px;flex-wrap:wrap"><span>Håll varm efter tiden</span>
        <input type="number" class="cl-h" data-car="${esc(c.id)}" min="0" max="360" step="5" value="${esc(h.hold_min || 0)}" style="width:72px"> <span>min</span></div>
      <div class="note" style="margin-top:4px">0 = av. Värmer igen när bilen hunnit svalna, och slutar när bilen flyttas från huset. Fungerar även utan laddkabel. Starttiden räknas ut ur hur kall bilen är och hur snabbt den brukar värmas.</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px">
        <button class="icobtn cl-save" data-car="${esc(c.id)}">Spara värmen</button>
        <button class="icobtn cl-all" data-car="${esc(c.id)}" title="Måndagens rad gäller alla dagar">Samma som måndag alla dagar</button></div>
    </div>`;
  };
  const d = await loadPage("api/car", (d) => `
    <div class="grid cargrid" style="margin-bottom:16px">
      ${d.cars.map(c => {
        const wk = (d.schedule || {})[c.id] || [];
        return `<div class="card${c.climate_state === "heat" ? " heating" : c.climate_state === "cool" ? " cooling" : ""}">${c.climate_state === "heat" || c.climate_state === "cool" ? `<div class="climwaves ${c.climate_state}" aria-hidden="true"><i></i><i></i></div>` : ""}
        <div style="font-size:1.05rem;font-weight:700">🚗 ${esc(c.name)}</div>
        <div class="v" style="margin:10px 0 2px;font-size:1.6rem">${fmt(c.soc, 0, "%")}</div>
        <div class="note">${c.stale ? badge("warn", "⚠️ gammalt värde") : badge("on", "live")} ${c.status ? "· " + esc(c.status) : ""}</div>
        ${c.charger_age_h != null && c.charger_age_h > 0.5 ? `<div class="note">${badge("warn", "⚠️ laddboxdata " + (c.charger_age_h < 1 ? Math.round(c.charger_age_h * 60) + " min" : Math.round(c.charger_age_h) + " h") + " gammal")}</div>` : ""}
        ${c.stop_note && c.stop_note.text ? `<div class="note" style="margin-top:6px">${c.stop_note.kind === "stop" ? "Senaste laddstopp" : "Laddar inte"}${c.stop_note.at ? " " + new Date(c.stop_note.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""}: ${esc(c.stop_note.text)}${c.stop_note.diag ? `<div class="note">Laddboxen rapporterar: ${esc(c.stop_note.diag)}</div>` : ""}</div>` : ""}
        <div class="note" style="margin-top:6px">⚡ ${fmt(c.power_kw, 1, " kW")} just nu${c.planned_kwh_today != null ? ` · 📅 ${fmt(c.planned_kwh_today, 1, "")} kWh planerat idag` : ""}</div>
        ${c.limits ? `<div class="note">🔌 ${c.limits.phases === "auto" ? "Faser: auto" : c.limits.phases + "-fas"}${c.limits.phases_src === "inlärt" ? " (inlärt)" : ""} · max ${c.limits.max_a} A${c.limits.max_a_src === "inlärt" ? " (inlärt av laddningarna)" : c.limits.max_a_src === "standard" ? " (standard)" : ""}</div>` : ""}
        ${c.climate_pending === "on" && (!c.climate_state || c.climate_state === "off") ? `<div class="note">⏳ Bilen väcks…</div>` : c.climate_pending === "off" && c.climate_state && c.climate_state !== "off" ? `<div class="note">⏳ Stänger av…</div>` : ""}
        ${c.climate_temp != null ? `<div class="note">🌡️ Kupé ${c.climate_temp.toFixed(0)} °C${c.climate_state === "heat" ? " · 🔥 Värmen är på" : c.climate_state === "cool" ? " · ❄️ Kylningen är på" : c.climate_state && c.climate_state !== "off" ? " · 🌡️ Klimatet är på" : ""}</div>` : (c.climate_state === "heat" ? `<div class="note">🔥 Värmen är på</div>` : c.climate_state === "cool" ? `<div class="note">❄️ Kylningen är på</div>` : c.climate_state && c.climate_state !== "off" ? `<div class="note">🌡️ Klimatet är på</div>` : "")}
        ${(() => { const ma = (c.limits || {}).max_a || 16;           // #182: förklaring på varje knapp
          const t = { start: `Laddar nu med ${ma} A, före planen och elpriset. Gäller tills du trycker Auto eller Stoppa. Säkringsskyddet gäller fortfarande.`,
            max: `Laddar med full ström (${ma} A) direkt, oavsett elpris. Gäller tills du trycker Auto eller Stoppa. Säkringsskyddet gäller fortfarande.`,
            stop: "Stoppar laddningen och låter planen vila tills du trycker Auto.",
            auto: "Tillbaka till automatiken: laddar efter planen, elpriset, solen och laddschemat.",
            heat_on: "Startar kupévärmen i bilen nu.", heat_off: "Stänger av kupévärmen." };
          const b = (k, label) => `<button data-car="${esc(c.id)}" data-kind="${k}" title="${t[k]}" aria-label="${label}: ${t[k]}">${label}</button>`;
          return `<div class="seg" style="margin-top:12px;flex-wrap:wrap">${b("start", "Ladda nu")}${b("max", `Max ${ma} A`)}${b("stop", "Stoppa")}${b("auto", "Auto")}</div>
        <div class="seg" style="margin-top:6px">${b("heat_on", "🔥 Värm")}${b("heat_off", "Stoppa värme")}</div>`; })()}
        ${c.has_charger === false ? `<div class="note" style="margin-top:8px">Ingen laddbox är registrerad för bilen, så laddschemat och laddreglerna nedan styr ingenting än. Lägg till laddboxen under Inställningar.</div>` : ""}
        <div class="card${c.has_charger === false ? " row-disabled" : ""}" style="margin-top:12px;padding:12px">
          <div class="note">📅 Laddschema - klar till klockslag och nivå, per veckodag</div>
          <div style="margin:6px 0 8px;font-weight:600">${goalText(c.next_goal)}</div>
          ${wk.map((x) => `<div class="schrow" style="display:flex;align-items:center;gap:8px;padding:4px 0;border-top:1px solid var(--line)">
            <span style="width:34px;font-weight:600">${WD[x.day]}</span>
            <label class="switch" style="flex:none"><input type="checkbox" class="sch-en" data-car="${esc(c.id)}" data-day="${x.day}" ${x.enabled ? "checked" : ""}><span class="slider"></span></label>
            <input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="sch-t hhmm" data-car="${esc(c.id)}" data-day="${x.day}" value="${esc(x.time)}" style="flex:0 0 5.6em;width:5.6em;min-width:0;text-align:center">
            <input type="number" class="sch-s" data-car="${esc(c.id)}" data-day="${x.day}" min="20" max="100" value="${esc(x.soc)}" style="width:88px"> %
          </div>`).join("")}
          <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px">
            <button class="icobtn sch-save" data-car="${esc(c.id)}">Spara veckan</button>
            <button class="icobtn sch-all" data-car="${esc(c.id)}" title="Måndagens rad gäller alla dagar">Samma som måndag alla dagar</button>
          </div>
        </div>
        <div class="card" style="margin-top:12px;padding:12px">
          <div class="note">⚡ Laddregler</div>
          <div class="seg evgrid" data-car="${esc(c.id)}" style="margin-top:6px">
            <button data-g="1">Sol och nät</button><button data-g="0">Bara sol</button></div>
          <div class="numfield" style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px">
            <span style="white-space:nowrap"><span>Ladda aldrig över</span> <input type="number" class="evmax" data-car="${esc(c.id)}" min="0" max="20" step="0.05" placeholder="–" style="width:88px"> <span data-noi18n>${moneyUnit()}/kWh</span></span></div>
          <div class="numfield" style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px">
            <span style="white-space:nowrap"><span>Mål utan klar-tid</span> <input type="number" class="evopen" data-car="${esc(c.id)}" min="20" max="100" step="5" placeholder="–" style="width:88px"> %</span>
            <span style="white-space:nowrap"><span>vänta högst</span> <input type="number" class="evwait" data-car="${esc(c.id)}" min="6" max="72" step="1" style="width:88px"> <span>timmar</span></span></div>
          <div class="numfield" style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px">
            <span style="white-space:nowrap"><span>Solmål</span> <input type="number" class="evsolsoc" data-car="${esc(c.id)}" min="20" max="100" step="5" placeholder="–" style="width:88px"> %</span>
            <span style="white-space:nowrap"><span>start vid överskott</span> <input type="number" class="evsolkw" data-car="${esc(c.id)}" min="1.4" max="11" step="0.1" placeholder="1,4" style="width:88px"> kW</span>
            <span style="white-space:nowrap"><span>balanspunkt</span> <input type="number" class="evsolbal" data-car="${esc(c.id)}" min="-2000" max="2000" step="50" style="width:96px"> W</span></div>
          <div class="numfield" style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px">
            <span style="white-space:nowrap"><span>Morgongolv kl 06</span> <input type="number" class="evfloor" data-car="${esc(c.id)}" min="0" max="100" step="5" style="width:88px"> %</span>
            <button class="icobtn evrule-save" data-car="${esc(c.id)}">Spara</button></div>
          <div class="note">Bara sol: ingen planerad laddning från nätet, inte heller morgongolvet. Maxpriset jämförs med spotpriset i prisgrafen och gäller inte morgongolvet. Ladda nu fungerar alltid.</div>
          <div class="note">Solmål: solladdningen slutar vid målet (tomt = bilens egen laddgräns, som också måste vara minst lika hög). Balanspunkt 0 = noll export, plus tillåter lite köp, minus behåller lite export.</div>
          <div class="note">Mål utan klar-tid gäller när laddschemat inte har något påslaget mål: laddningen läggs på de billigaste kvartarna bland alla kända priser, även morgondagens när de har publicerats. Morgongolvet 0 = av.</div>
          <div class="evready" data-car="${esc(c.id)}" style="margin-top:10px"></div>
        </div>
        ${heatCard(c)}
      </div>`;
      }).join("")}
    </div>
    <div class="card" style="margin-bottom:16px"><h2>🔌 Laddplanen</h2><div class="note">Planerad laddeffekt per kvart mot elpriset. Håll muspekaren över en stapel för batterinivån.</div>${d.plan && d.plan.length ? `<div id="evplanchart" style="height:260px;margin-top:10px"></div>` : `<div class="note" style="margin-top:8px">Ingen laddning planerad just nu.</div>`}</div>
    <div class="note">Laddström: ${fmt(d.current_a, 0, " A")} · Dynamisk gräns: ${fmt(d.dynamic_limit_a, 0, " A")} · Målgräns just nu: ${fmt(d.current_target_limit, 0, " A")}</div>
    <div id="chargermeter" style="margin-top:16px"></div>
    <div id="easeehist" style="margin-top:16px"></div>
    <div id="tesla-access" style="margin-top:16px"></div>`);
  if (!d) return;
  renderChargerMeter();
  if (d.plan && d.plan.length) evPlanChart("evplanchart", d);
  document.querySelectorAll("[data-kind]").forEach(b => b.onclick = () => postAction(`api/car/${b.dataset.car}/action`, { kind: b.dataset.kind }).then(renderElbil));
  loadTeslaAccess();
  const rowOf = (car, day) => ({ time: document.querySelector(`.sch-t[data-car="${car}"][data-day="${day}"]`).value,
    soc: parseInt(document.querySelector(`.sch-s[data-car="${car}"][data-day="${day}"]`).value, 10),
    enabled: document.querySelector(`.sch-en[data-car="${car}"][data-day="${day}"]`).checked });
  api("api/ev-rules").then((rules) => {                    // #427/#429: bara sol och maxpris per bil
    document.querySelectorAll(".evgrid").forEach((seg) => {
      const r = rules[seg.dataset.car] || { grid: true, max_price: null };
      seg.querySelectorAll("button").forEach((x) => x.classList.toggle("on", (x.dataset.g === "1") === r.grid));
      seg.querySelectorAll("button").forEach((x) => x.onclick = () => seg.querySelectorAll("button").forEach((y) => y.classList.toggle("on", y === x)));
      const mx = document.querySelector(`.evmax[data-car="${seg.dataset.car}"]`); if (mx && r.max_price != null) mx.value = r.max_price;
      const q = (cls) => document.querySelector(`.${cls}[data-car="${seg.dataset.car}"]`);
      if (q("evopen") && r.open_soc != null) q("evopen").value = r.open_soc;
      if (q("evwait")) q("evwait").value = r.max_wait_h ?? 36;
      if (q("evfloor")) q("evfloor").value = r.floor_soc ?? 50;
      if (q("evsolsoc") && r.solar_soc != null) q("evsolsoc").value = r.solar_soc;
      if (q("evsolkw") && r.solar_start_kw != null) q("evsolkw").value = r.solar_start_kw;
      if (q("evsolbal")) q("evsolbal").value = r.solar_balance_w ?? 0;
      const slot = document.querySelector(`.evready[data-car="${seg.dataset.car}"]`);
      if (slot) {
        const warn = (r.warnings || []).some((w) => w.code === "floor_100_charges_directly")
          ? `<div class="hs-warn" style="margin-bottom:8px"><b>Morgongolv 100 %: bilen laddar alltid direkt</b>
             <div class="note">Golvet undantas maxpriset och ska vara nått kl 06, så bilen laddar till fullt direkt oavsett pris. Maxpris och billiga timmar hinner aldrig verka.</div>
             <button type="button" class="icobtn evfloorfix" data-car="${esc(seg.dataset.car)}" style="margin-top:8px">Sänk golvet till 50 %</button></div>` : "";
        const ask = r.ask
          ? `<div class="note" style="font-weight:600">När åker bilen oftast?</div>
             <div class="note">Avgångstiden är klar-tiden laddningen planeras mot. Svara en gång, eller välj ingen fast tid så gissar EnergyWizard och märker det som gissning.</div>`
          : r.ready_source === "user"
            ? `<div class="note">Avgångstid kl ${esc(r.ready_by)} (ditt svar). Laddningen planeras klar till dess.</div>`
            : `<div class="note">Avgångstid kl ${esc(r.ready_by)} är en gissning. Morgongolvet kl 06 gäller tills du svarar.</div>`;
        slot.innerHTML = `${warn}${ask}
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">
            <input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="evreadyby hhmm" data-car="${esc(seg.dataset.car)}" value="${esc(r.ready_source === "user" ? r.ready_by : "")}" style="flex:0 0 5.6em;width:5.6em;min-width:0;text-align:center">
            <button type="button" class="icobtn evreadysave" data-car="${esc(seg.dataset.car)}">Spara avgångstid</button>
            ${r.ask ? `<button type="button" class="icobtn evreadyask" data-car="${esc(seg.dataset.car)}">Ingen fast tid</button>` : ""}
          </div>`;
        const fix = slot.querySelector(".evfloorfix");
        if (fix) fix.onclick = async () => {
          try { await postJSON("api/ev-rules", { car: fix.dataset.car, floor_soc: 50 });
                toast("Sparat - golvet är 50 %"); renderElbil(); } catch (e) { toast(userErr(e)); }
        };
        slot.querySelector(".evreadysave").onclick = async () => {
          const v = slot.querySelector(".evreadyby").value;
          try { await postJSON("api/ev-rules", { car: seg.dataset.car, ready_by: v, ready_asked: true });
                toast("Sparat - avgångstiden gäller från nästa laddplan"); renderElbil(); } catch (e) { toast(userErr(e)); }
        };
        const noFixed = slot.querySelector(".evreadyask");
        if (noFixed) noFixed.onclick = async () => {
          try { await postJSON("api/ev-rules", { car: seg.dataset.car, ready_by: null, ready_asked: true });
                toast("Sparat - avgångstiden gissas och märks som gissning"); renderElbil(); } catch (e) { toast(userErr(e)); }
        };
      }
    });
  }).catch(() => {});
  document.querySelectorAll(".evrule-save").forEach((b) => b.onclick = async () => {
    const car = b.dataset.car, on = document.querySelector(`.evgrid[data-car="${car}"] button.on`);
    const v = (cls) => document.querySelector(`.${cls}[data-car="${car}"]`).value;
    try { await postJSON("api/ev-rules", { car, grid: !on || on.dataset.g === "1", max_price: v("evmax"), open_soc: v("evopen"), max_wait_h: v("evwait"), floor_soc: v("evfloor"),
                                          solar_soc: v("evsolsoc"), solar_start_kw: v("evsolkw"), solar_balance_w: v("evsolbal") });
          toast("Sparat - gäller från nästa laddplan (inom 15 min)"); } catch (e) { toast(userErr(e)); }
  });
  document.querySelectorAll(".sch-save").forEach(b => b.onclick = async () => {        // alla sju dagarna (#142)
    const car = b.dataset.car;
    try { for (let day = 0; day < 7; day++) await postJSON("api/schedule", { car, day, ...rowOf(car, day) }); toast("Schemat sparat för hela veckan"); }
    catch (e) { toast(userErr(e)); }
    renderElbil();
  });
  document.querySelectorAll(".sch-all").forEach(b => b.onclick = () => {
    const car = b.dataset.car;
    if (!confirm(I18N.tr("Måndagens laddschema kommer att skriva över alla dagar i veckan. Fortsätta?"))) return;
    postAction("api/schedule", { car, days: [0, 1, 2, 3, 4, 5, 6], ...rowOf(car, 0) }, "Måndagens schema gäller nu alla dagar").then(renderElbil);
  });
  const climWeek = (car) => WD.map((_, day) => [0, 1].map((k) => ({
    enabled: document.querySelector(`.cl-en[data-car="${car}"][data-day="${day}"][data-k="${k}"]`).checked,
    time: document.querySelector(`.cl-t[data-car="${car}"][data-day="${day}"][data-k="${k}"]`).value })));
  document.querySelectorAll(".cl-all").forEach(b => b.onclick = () => {              // måndagens två tider gäller alla dagar
    const car = b.dataset.car;
    WD.forEach((_, day) => [0, 1].forEach((k) => {
      document.querySelector(`.cl-en[data-car="${car}"][data-day="${day}"][data-k="${k}"]`).checked = document.querySelector(`.cl-en[data-car="${car}"][data-day="0"][data-k="${k}"]`).checked;
      document.querySelector(`.cl-t[data-car="${car}"][data-day="${day}"][data-k="${k}"]`).value = document.querySelector(`.cl-t[data-car="${car}"][data-day="0"][data-k="${k}"]`).value; }));
    toast("Kopierat - tryck Spara värmen");
  });
  document.querySelectorAll(".cl-save").forEach(b => b.onclick = async () => {
    const car = b.dataset.car;
    const body = { car, week: climWeek(car),
      temp: parseFloat(document.querySelector(`.cl-c[data-car="${car}"]`).value),
      hold_min: parseInt(document.querySelector(`.cl-h[data-car="${car}"]`).value || "0", 10) };
    try { await postJSON("api/schedule/climate", body); toast("Värmeschemat sparat"); }
    catch (e) { toast(userErr(e)); }
    renderElbil();
  });
  if (d) api("api/ev-cost").then((ec) => {                // laddat idag/veckan/månaden och vad det kostade
    const g = document.querySelector("#main .grid"), html = ec && ec.ok && window.EWJournal ? EWJournal.evCostHtml(ec, { unit: moneyUnit() }) : "";
    if (g && html && currentPage === "elbil" && !document.getElementById("evcost")) g.insertAdjacentHTML("afterend", `<div class="card" id="evcost" style="margin-bottom:16px">${html}</div>`);
  }).catch(() => {});
}

// Lås/luckor - eget omverifieringssteg (samma princip som ewapp: lösenordet igen, 10 min)
// innan själva kommandot går igenom. Se webdashboard/app.py:s /api/secure + /api/tesla/access.
async function loadTeslaAccess() {
  const box = document.getElementById("tesla-access");
  if (!box) return;
  let d;
  try { d = await api("api/tesla/access-state"); } catch { return; }
  const a = d.access;
  if (!a) return;
  box.innerHTML = `<div class="card">
    <div style="font-size:1.05rem;font-weight:700">🔒 Tesla – lås &amp; luckor</div>
    <div class="note" style="margin-top:4px">Bilen är ${a.locked ? "<b>låst</b>" : "<b style='color:var(--warn,#e8973a)'>upplåst</b>"}. Upplåsning och luckor kräver lösenordet igen (gäller i 10 min).</div>
    <div class="seg" style="margin-top:10px;flex-wrap:wrap">
      <button data-access="${a.locked ? "unlock" : "lock"}">${a.locked ? "Lås upp" : "Lås"}</button>
      <button data-access="trunk">${a.trunk ? "Stäng baklucka" : "Öppna baklucka"}</button>
      <button data-access="frunk">${a.frunk ? "Stäng framlucka" : "Öppna framlucka"}</button>
    </div>
  </div>`;
  box.querySelectorAll("[data-access]").forEach(b => b.onclick = () => teslaAccess(b.dataset.access));
}

async function teslaAccess(what) {
  try {
    const d = await api("api/tesla/access", { method: "POST", body: JSON.stringify({ what }) });
    toast(d.msg || "Klart");
    loadTeslaAccess();
  } catch (e) {
    if (e.message !== "secure") { toast("⚠️ " + userErr(e)); return; }
    const pw = prompt("För din säkerhet krävs lösenordet igen för att låsa upp bilen eller öppna luckor:");
    if (!pw) return;
    try {
      await api("api/secure", { method: "POST", body: JSON.stringify({ password: pw }) });
    } catch (e2) { toast("⚠️ " + e2.message); return; }
    teslaAccess(what);
  }
}

async function renderSolceller() {
  const d = await loadPage("api/solar", (d) => {
    // #982/#984: exportgräns bara när växelriktaren kan styras; utan solceller
    // (bara batteri) inga solinställningar som aktiva val.
    const canLimit = d.can_limit_export !== false;
    const hasSolar = d.has_solar !== false;
    const exportCards = !hasSolar ? `
    <div class="card row-disabled" style="margin-bottom:16px">
      <h2>☀️ Solceller</h2>
      <div class="note">Inga solceller är registrerade i installationen, så sol- och exportinställningarna är inte tillgängliga. Lägg till solcellerna under Inställningar om det inte stämmer.</div>
    </div>` : !canLimit ? `
    <details class="card row-disabled export-fold" aria-disabled="true" style="margin-bottom:16px">
      <summary><span><span class="export-fold-title">🤖 Automatisk exportstyrning</span>
        <span class="export-fold-status">Inte tillgänglig för din växelriktare</span></span>
        <label class="switch" style="flex:0 0 auto;pointer-events:none"><input type="checkbox" id="solarauto" disabled><span class="slider"></span></label></summary>
      <div class="note" style="margin-top:10px">Din växelriktare kan inte styras av EnergyWizard (bara läsning), så exportgränsen går inte att sätta här. Det kräver en styrbar exportgräns i Home Assistant eller Modbus till växelriktaren.</div>
      <div class="note" style="margin-top:10px;line-height:1.5"><b>Vad den gör:</b> <span>När elpriset blir negativt får du betala för att sälja.</span>
        <span>Då sänker EnergyWizard växelriktarens exportgräns steg för steg så att nästan ingenting går ut på nätet, och huset använder solen själv.</span>
        <span>Vid minuspris laddas också elbilen och spabadet gärna med den gratis elen.</span> <span>När priset blir positivt igen släpps gränsen till 100 %.</span></div>
      <div class="note" style="margin-top:8px;line-height:1.5"><b>Det här kan du göra:</b> <span>Ingenting här – exporten styrs av växelriktaren själv tills en styrbar exportgräns finns.</span></div>
      <div class="togglerow" style="margin-top:10px"><span>Avisera när exporten begränsas</span><label class="switch"><input type="checkbox" id="solarnotify" disabled><span class="slider"></span></label></div>
      <h2 style="margin-top:14px">🎚️ Manuell exportgräns</h2>
      <div class="note">Kan inte ställas: växelriktaren kan bara läsas av EnergyWizard.</div>
      <div class="numfield" style="margin-top:8px"><input type="range" id="solarlimit" min="0" max="100" step="5" disabled value="${esc(d.solar_limit_pct != null ? d.solar_limit_pct : 100)}"><span id="solarlimitval" style="min-width:48px;text-align:right;font-weight:700">${d.solar_limit_pct != null ? d.solar_limit_pct.toFixed(0) : 100} %</span></div>
      <button class="icobtn" id="setsolarlimitbtn" disabled style="margin-top:10px">Sätt gräns</button>
    </details>` : `
    <div class="card" style="margin-bottom:16px">
      <div class="togglerow" style="align-items:flex-start;gap:14px"><div>
        <h2 style="margin:0">🤖 Automatisk exportstyrning</h2>
        <div style="margin-top:6px;font-weight:600">${!d.auto_export ? "Av – du styr exportgränsen själv" : d.ai_limit ? "Aktiv nu: minuspris, solelen används hemma i stället för att säljas" : "På – väntar på minuspris (exporten är fri)"}</div></div>
        <label class="switch" style="flex:0 0 auto"><input type="checkbox" id="solarauto" ${d.auto_export ? "checked" : ""}><span class="slider"></span></label></div>
      <div class="note" style="margin-top:10px;line-height:1.5"><b>Vad den gör:</b> <span>När elpriset blir negativt får du betala för att sälja.</span>
        <span>Då sänker EnergyWizard växelriktarens exportgräns steg för steg så att nästan ingenting går ut på nätet, och huset använder solen själv.</span>
        <span>Vid minuspris laddas också elbilen och spabadet gärna med den gratis elen.</span> <span>När priset blir positivt igen släpps gränsen till 100 %.</span></div>
      <div class="note" style="margin-top:8px;line-height:1.5"><b>Det här kan du göra:</b> <span>Låt automatiken sköta exporten eller stäng av den för att ställa in en egen gräns nedan.</span></div>
      <div class="togglerow" style="margin-top:10px"><span>Avisera när exporten begränsas</span><label class="switch"><input type="checkbox" id="solarnotify" ${d.notify ? "checked" : ""}><span class="slider"></span></label></div>
    </div>
    <div class="card${d.ai_limit ? " row-disabled" : ""}"${d.ai_limit ? ' aria-disabled="true"' : ""} style="margin-bottom:16px">
      <h2>🎚️ Manuell exportgräns${d.ai_limit ? " · automatiken styr just nu" : ""}</h2>
      <div class="note">${d.auto_export ? "Gäller tills nästa minuspris, då tar automatiken över." : "Ligger kvar tills du ändrar den."}</div>
      <div class="numfield" style="margin-top:8px"><input type="range" id="solarlimit" min="0" max="100" step="5" value="${esc(d.solar_limit_pct != null ? d.solar_limit_pct : 100)}"><span id="solarlimitval" style="min-width:48px;text-align:right;font-weight:700">${d.solar_limit_pct != null ? d.solar_limit_pct.toFixed(0) : 100} %</span></div>
      <button class="icobtn" id="setsolarlimitbtn" style="margin-top:10px">Sätt gräns</button>
    </div>`;
    return `
    <div class="grid" style="margin-bottom:16px">
      ${hasSolar ? statTile("☀️ PV-effekt", fmt(d.pv_power_w != null ? d.pv_power_w / 1000 : null, 2, " kW")) : ""}
      ${hasSolar ? statTile("🔆 Idag", fmt(d.solar_today_kwh, 1, " kWh")) : ""}
      ${hasSolar ? statTile("📈 Prognos nu", fmt(d.solar_forecast_w != null ? d.solar_forecast_w / 1000 : null, 2, " kW")) : ""}
      ${canLimit ? statTile("🚫 Exportgräns", d.solar_limit_pct != null ? d.solar_limit_pct.toFixed(0) + " %" : "Ingen", d.ai_limit ? "automatiken begränsar (minuspris)" : "") : ""}
    </div>
    ${hasSolar ? `<div class="card" id="solarpayback" style="margin-bottom:16px"><h2>💰 Återbetalning</h2><div class="note">Laddar…</div></div>` : ""}
    ${d.battery_soc != null && d.has_battery !== false ? `<div class="card" style="margin-bottom:16px">
      <h2>🔋 Husbatteri</h2>
      ${barRow("Laddning", d.battery_soc, d.battery_soc.toFixed(0) + "%")}
      <div class="note" style="margin-top:6px">${fmt(d.battery_power_w, 0, " W")} ${d.battery_power_w > 0 ? "(laddar)" : d.battery_power_w < 0 ? "(laddar ur)" : ""}</div>
      ${batteryPlanViewHtml(d.battery_plan_view)}
      ${d.battery_soc_at ? `<div class="note" style="margin-top:6px">${d.battery_soc_age_min != null && d.battery_soc_age_min > 10 ? "⚠️ Värdet är gammalt – senast läst" : "Senast läst"} ${esc(d.battery_soc_at)}. Stämmer det inte med Home Assistant är det troligen en annan sensor som valts i installationen.</div>` : ""}
    </div>` : ""}
    ${exportCards}
    ${hasSolar ? `<div class="card" id="solarorder" style="margin-bottom:16px"><h2>☀️ Ordning för solöverskott</h2><div class="note">Laddar…</div></div>
    <div class="card" id="solarforecastsettings" style="margin-bottom:16px"><h2>📈 Källa för solprognosen</h2><div class="note">Läser inställningarna för solprognosen…</div></div>
    <div class="card"><h2>Elpris</h2><div class="note">${canLimit ? "Styr när exportbegränsningen slår till (minuspris)" : "Spotpriset just nu och kommande timmar"}</div><div id="solarpricechart" style="height:220px;margin-top:10px"></div></div>` : ""}`;
  });
  if (d && d.price_24h && d.has_solar !== false) lineChart("solarpricechart", d.price_24h, { step: "end", unit: moneyUnit() + "/kWh", decimals: 2 });
  if (d && d.has_solar !== false) {
    renderSolarPayback();
    renderSolarForecastSettings();
    renderSolarOrder();
    const rangeEl = document.getElementById("solarlimit"), valEl = document.getElementById("solarlimitval");
    if (rangeEl && valEl) {
      rangeEl.oninput = () => valEl.textContent = rangeEl.value + " %";
      document.getElementById("setsolarlimitbtn").onclick = () => postAction("api/energy-action/limit", { value: parseInt(rangeEl.value, 10) }).then(renderSolceller);
    }
    const autoEl = document.getElementById("solarauto"), notifyEl = document.getElementById("solarnotify");
    if (autoEl && !autoEl.disabled) autoEl.onchange = (e) => toggleAction(e.target, () => postAction("api/energy-action/auto", { value: e.target.checked }).then(renderSolceller));
    if (notifyEl && !notifyEl.disabled) notifyEl.onchange = (e) => toggleAction(e.target, () => postAction("api/energy-action/notify", { value: e.target.checked }));
  }
}

// #965: datumstyrd nätnytta - förinställda gäller-från-rader (öre/kWh), delad av prisinställningarna och
// solcellernas återbetalning. Visar värdet som gäller nu och kommande ändringar.
function natnyttaScheduleHtml(prefix, baseOre, schedule) {
  const rows = Array.isArray(schedule) ? schedule : [];
  const today = houseToday();   // husets datum, inte UTC-datum
  let current = baseOre;
  const future = [];
  for (const r of rows) { if (r.from <= today) current = r.ore; else future.push(r); }
  const fmt = (v) => String(Math.round(v * 100) / 100).replace(".", ",");
  const row = (r) => `<div class="nnrow" style="display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin-top:8px">
      <label style="display:flex;flex-direction:column;gap:4px"><span class="note">Gäller från</span>
        <input type="date" class="nnfrom" value="${esc((r && r.from) || "")}"></label>
      <label style="display:flex;flex-direction:column;gap:4px"><span class="note">Öre per kWh</span>
        <input class="nnore" inputmode="decimal" style="width:110px" value="${esc(r && r.ore != null ? String(r.ore).replace(".", ",") : "")}" placeholder="2,7"></label>
      <button type="button" class="icobtn nnremove">Ta bort</button></div>`;
  return `<details id="${prefix}details" style="margin-top:12px"${rows.length ? " open" : ""}>
    <summary><b>Nätnytta från ett datum</b> <span class="note">(förinställ en aviserad ändring)</span></summary>
    <div class="note" style="margin-top:8px;line-height:1.5">Gäller nu: <b data-noi18n>${fmt(current)} öre/kWh</b>${future.length ? ` · <span>Kommande:</span> <span data-noi18n>${future.map((r) => `${esc(r.from)}: ${fmt(r.ore)} öre/kWh`).join(" · ")}</span>` : ""}</div>
    <div class="note" style="margin-top:4px;line-height:1.5">Förinställ en ändring som nätbolaget aviserat, så byter EnergyWizard värde automatiskt den dagen. Historik, månadsrapport och besparing räknar med värdet som gällde då.</div>
    <div id="${prefix}rows">${(rows.length ? rows : [null]).map(row).join("")}</div>
    <button type="button" class="icobtn" id="${prefix}add" style="margin-top:10px">Lägg till datum</button>
  </details>`;
}
function natnyttaScheduleCollect(root, prefix) {
  return [...root.querySelectorAll(`#${prefix}rows .nnrow`)].map((r) => ({
    from: r.querySelector(".nnfrom").value, ore: r.querySelector(".nnore").value,
  })).filter((r) => r.from || String(r.ore).trim());
}
function natnyttaScheduleWire(root, prefix) {
  const box = root.querySelector(`#${prefix}rows`);
  if (!box) return;
  const wireRemove = () => box.querySelectorAll(".nnremove").forEach((b) => b.onclick = () => b.closest(".nnrow").remove());
  wireRemove();
  const add = root.querySelector(`#${prefix}add`);
  if (add) add.onclick = () => {
    const tmp = document.createElement("div");
    tmp.innerHTML = natnyttaScheduleHtml(prefix, 0, [null]);
    box.appendChild(tmp.querySelector(".nnrow"));
    wireRemove();
  };
}

// #599, #602: solcellernas nytta och återbetalning, månad för månad, år för år och totalt (smartbox/solar_payback.py)
const SPB_KR = (v) => v == null ? "–" : Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) + " " + moneyUnit();
const SPB_N = (v, d) => v == null ? "–" : v.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 });
async function renderSolarPayback() {
  const box = document.getElementById("solarpayback"); if (!box) return;
  let d; try { d = await api("api/solar-payback"); } catch (e) { if (box.isConnected) box.innerHTML = `<h2>💰 Återbetalning</h2><div class="note">${esc(userErr(e))}</div>`; return; }
  if (!box.isConnected) return;
  const sm = d.summary || {}, hasData = (d.months || []).length > 0 && d.investment_kr;
  const inp = (id, label, val, attrs) => `<label for="${id}" style="display:block;margin-top:8px">${label}</label><input id="${id}" value="${esc(val == null ? "" : val)}" ${attrs || ""} style="max-width:260px">`;
  const form = !d.owner ? "" : `<details style="margin-top:14px"><summary>Uppgifter om anläggningen</summary>
      <div class="note" style="margin-top:8px">Kostnaden är det du betalade, efter eventuellt stöd. Startdatum är dagen anläggningen togs i drift. Nätnyttan hittar du på nätbolagets faktura som ersättning för såld el. Skattereduktionen för såld överskottsel gällde till och med 2025-12-31, och EnergyWizard räknar den inte efter slutdatumet.</div>
      ${inp("spbinv", `Anläggningens kostnad (${moneyUnit()})`, d.investment_kr, 'inputmode="decimal"')}
      ${inp("spbstart", "Startdatum (ÅÅÅÅ-MM-DD)", d.start_date, 'placeholder="2023-02-14"')}
      <div class="note" style="margin-top:8px">Nätnytta för såld el hämtas från Elpris och avgifter. Den ställs in på ett ställe, datumstyrd om nätbolaget ändrar den.</div>
      ${d.natnytta_legacy ? `<div class="hs-warn" style="margin-top:8px"><b>Gammal nätnytta i solkalkylen</b>
        <div class="note">Solkalkylens gamla nätnytta ${String(d.natnytta_legacy.natnytta_ore).replace(".", ",")} öre/kWh räknas inte längre. Flytta den till Elpris och avgifter med ett tryck om den är din, annars bekräfta nätbolagets värde där.</div>
        <button type="button" class="icobtn" id="spbnnmove" style="margin-top:8px">Flytta nätnyttan</button></div>` : ""}
      ${inp("spbtax", "Skattereduktion (öre per kWh)", d.tax_credit_ore, 'inputmode="decimal"')}
      ${inp("spblast", "Skattereduktion t.o.m. (ÅÅÅÅ-MM-DD)", d.tax_credit_last_date, 'placeholder="2025-12-31"')}
      <button class="icobtn" id="spbsave" style="margin-top:12px">Spara uppgifter</button></details>
    <details style="margin-top:10px"><summary>Läs in månader (innan EnergyWizard började mäta, eller för att rätta en månad)</summary>
      <div class="note" style="margin-top:8px">Ladda ner mallen, fyll i en rad per månad med uppgifterna från fakturorna och växelriktaren, och läs in filen. Månader du skriver in går före EnergyWizards egna mätvärden. Du kan också klistra in raderna direkt nedan.</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;align-items:center"><button class="icobtn" id="spbtemplate">⬇️ Ladda ner mall</button>
        <input type="file" id="spbfile" accept=".csv,.txt,text/csv,text/plain"></div>
      <textarea id="spbcsv" rows="6" style="width:100%;margin-top:8px;font-family:monospace;font-size:.8rem" placeholder="manad;producerat_kwh;salt_kwh;kopt_kwh;kopt_pris_ore;salj_pris_ore;energiskatt_ore;overforing_ore;natnytta_ore;skattereduktion_ore"></textarea>
      <div class="note" id="spbmsg" style="margin-top:6px"></div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px"><button class="icobtn" id="spbcheck">Kontrollera</button><button class="icobtn" id="spbload">Läs in</button>
        <label style="display:flex;gap:6px;align-items:center;font-size:.85rem"><input type="checkbox" id="spbreplace"> Ersätt alla tidigare inskrivna månader</label></div></details>`;
  if (!hasData) {
    box.innerHTML = `<h2>💰 Återbetalning</h2><div class="note">Här ser du hur mycket solcellerna sparat och tjänat, månad för månad, år för år och totalt, och hur lång tid som återstår tills anläggningen är betald. Fyll i vad anläggningen kostade och när den startade. EnergyWizard räknar med sina egna mätvärden från och med nu. För tiden innan kan du läsa in månadsuppgifter.</div>${form}`;
  } else {
    const cal = d.calibration && d.calibration.active ? `<div class="note" style="margin-top:6px"><span>Kalibrerad mot</span> <span data-noi18n>${d.calibration.months}</span> <span>inskrivna månader</span> <span data-noi18n>(</span><span>produktion</span> <span data-noi18n>×${SPB_N(d.calibration.produced_factor, 2)},</span> <span>såld el</span> <span data-noi18n>×${SPB_N(d.calibration.sold_factor, 2)})</span>, <span>eftersom mätarna avviker några procent från växelriktaren och nätägaren</span>.</div>` : "";
    const kv = (label, value) => `<span style="white-space:nowrap"><span>${label}</span> <span data-noi18n>${value}</span></span>`;
    const row = (title, benefit, parts) => `<div style="padding:7px 0;border-top:1px solid var(--line)"><div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 12px"><span>${title}</span><b data-noi18n>${SPB_KR(benefit)}</b></div>
      <div class="note" style="margin-top:2px;line-height:1.5">${parts.join(" · ")}</div></div>`;
    const src = (m) => `<span>${m.source === "history" ? "Inskriven" : "Uppmätt"}</span>` + (m.open ? ` <span>(pågår)</span>` : "") + (m.scaled ? ` <span>lucka uppskalad</span>` : "");
    const supportPart = (x) => x.support_kr == null ? [] : [kv("Elstöd", SPB_KR(x.support_kr))];
    const battPart = (x) => (x.battery_sold_kwh || 0) >= 0.5 ? [kv("Sålt från batteriet", SPB_N(x.battery_sold_kwh) + " kWh")] : [];
    const battNote = (d.months || []).some((m) => (m.battery_sold_kwh || 0) >= 0.5) ? `<div class="note" style="margin-top:8px">El som säljs från batteriet räknas för sig och ingår inte i solcellernas nytta.</div>` : "";
    const supportNote = (d.months || []).some((m) => Object.prototype.hasOwnProperty.call(m, "support_kr"))
      ? `<div class="note" style="margin-top:8px;line-height:1.5"><span>Elstöd är en uppskattning för månader där det kan gälla.</span> <span>Egenanvänd el som ryms under taket på 5 000 kWh köpt el får inget stöd, så den raden dras av från nyttan.</span> <span>Stödet betalas ut separat och timpriserna för styrningen ändras inte.</span>${d.support_pending ? " <span>Spotpriserna saknades för minst en sådan månad, och den är räknad utan elstöd.</span>" : ""}</div>` : "";
    box.innerHTML = `<h2>💰 Återbetalning</h2>
      <div class="grid" style="margin:10px 0 12px">
        ${statTile("💰 Nytta hittills", SPB_KR(sm.total_kr), `<span data-noi18n>${SPB_N(sm.months)}</span> <span>månader sedan</span> <span data-noi18n>${esc(d.start_date || "")}</span>`)}
        ${statTile("📊 Återbetalt", sm.paid_back_pct != null ? SPB_N(sm.paid_back_pct, 1) + " %" : "–", `<span>av kostnaden</span> <span data-noi18n>${SPB_KR(sm.investment_kr)}</span>`)}
        ${statTile("⏳ Kvar att tjäna in", SPB_KR(sm.remaining_kr), "kostnaden minus nyttan hittills")}
        ${statTile("📅 Tid kvar", sm.years_left != null ? SPB_N(sm.years_left, 1) + " år" : "–", sm.last12_kr != null ? `<span>med nyttan senaste 12 månaderna</span> <span data-noi18n>(${SPB_KR(sm.last12_kr)})</span>` : "behöver ett helt år")}
      </div>
      ${barRow("Återbetalt", sm.paid_back_pct, `<span style="white-space:nowrap" data-noi18n>${SPB_N(sm.paid_back_pct, 1)} %</span>`)}
      <div id="spbchart" style="height:240px;margin-top:12px"></div>
      <h3 style="margin:14px 0 6px;font-size:1rem">Per år</h3>
      ${sm.years.map((y) => row(`<b data-noi18n>${esc(y.year)}</b>${y.months < 12 ? ` <small><span data-noi18n>(${y.months}</span> <span>månader</span><span data-noi18n>)</span></small>` : ""}`, y.benefit_kr,
        [kv("Producerat", SPB_N(y.produced_kwh) + " kWh"), kv("Såld solel", SPB_N(y.sold_kwh) + " kWh"), ...battPart(y), kv("Egenanvänt", SPB_N(y.own_kwh) + " kWh" + (y.own_pct != null ? ` (${SPB_N(y.own_pct)} %)` : "")),
          kv("Besparing", SPB_KR(y.saving_kr)), kv("Intäkt", SPB_KR(y.income_kr)), kv("Skattereduktion", SPB_KR(y.tax_credit_kr)), ...supportPart(y)])).join("")}
      <details style="margin-top:12px"><summary>Månad för månad</summary><div style="max-height:460px;overflow-y:auto">
        ${d.months.slice().reverse().map((m) => row(`<b data-noi18n>${esc(m.month)}</b> <small>${src(m)}</small>`, m.benefit_kr,
          [kv("Producerat", SPB_N(m.produced_kwh) + " kWh"), kv("Såld solel", SPB_N(m.sold_kwh) + " kWh"), ...battPart(m), kv("Egenanvänt", SPB_N(m.own_kwh) + " kWh"),
            kv("Besparing", SPB_KR(m.saving_kr)), kv("Intäkt", SPB_KR(m.income_kr)), kv("Skattereduktion", SPB_KR(m.tax_credit_kr)), ...supportPart(m)])).join("")}</div></details>
      ${cal}
      <div class="note" style="margin-top:8px;line-height:1.5">Nytta = besparing på egenanvänd el + intäkt för såld el (med nätnytta) + skattereduktion. När elstöd visas ingår den raden också. Fasta avgifter och effektavgift räknas inte, eftersom du betalar dem med eller utan solceller. Egenanvänd el är producerat minus sålt. Egna mätvärden värderas minut för minut med dina elpris- och avgiftsinställningar, så håll dem aktuella. Färdiga månader sparas och ändras inte när du ändrar inställningarna.</div>
      ${battNote}
      ${supportNote}
      ${form}`;
    const el = document.getElementById("spbchart");
    if (el && d.months.length && window.echarts) {
      const chart = echarts.init(el, null, { renderer: "svg" });
      const css = getComputedStyle(document.documentElement), good = css.getPropertyValue("--acc").trim() || "#1D6FB8", blue = css.getPropertyValue("--acc2").trim() || "#1D6FB8";
      const closed = sm.series;
      chart.setOption({
        grid: { left: 48, right: 56, top: 28, bottom: 30 }, legend: { top: 0, textStyle: { color: "#93a0b8" }, data: ["Nytta per månad", "Hittills"] },
        tooltip: { trigger: "axis", valueFormatter: (v) => Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) + " " + moneyUnit() },
        xAxis: { type: "category", data: closed.map((r) => r.month), axisLabel: { color: "#93a0b8" } },
        yAxis: [{ type: "value", axisLabel: { color: "#93a0b8" }, splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } }, { type: "value", max: Math.ceil(sm.investment_kr * 1.05), axisLabel: { color: "#93a0b8" }, splitLine: { show: false } }],
        series: [{ name: "Nytta per månad", type: "bar", data: closed.map((r) => r.benefit_kr), itemStyle: { color: good, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 14 },
          { name: "Hittills", type: "line", yAxisIndex: 1, data: closed.map((r) => r.cumulative_kr), showSymbol: false, lineStyle: { color: blue, width: 2 },
            markLine: { silent: true, symbol: "none", lineStyle: { color: "#f5a524", type: "dashed" }, data: [{ yAxis: sm.investment_kr, name: "Kostnad" }], label: { formatter: "Kostnad", color: "#f5a524", position: "insideEndTop" } } }],
      });
      new ResizeObserver(() => chart.resize()).observe(el);
    }
  }
  if (!d.owner) return;
  const val = (id) => box.querySelector("#" + id).value;
  const nnmove = box.querySelector("#spbnnmove");
  if (nnmove) nnmove.onclick = async () => {
    try { await postJSON("api/price-contract/confirm", { legacy_natnytta: true });
          toast("Sparat - nätnyttan är flyttad"); renderSolarPayback(); }
    catch (e) { toast(userErr(e)); }
  };
  const save = box.querySelector("#spbsave");
  if (save) save.onclick = async () => {
    try { await postJSON("api/solar-payback/settings", { investment_kr: val("spbinv"), start_date: val("spbstart"), tax_credit_ore: val("spbtax"), tax_credit_last_date: val("spblast") });
      toast("Sparat"); renderSolarPayback(); } catch (e) { toast(userErr(e)); }
  };
  const msg = box.querySelector("#spbmsg");
  const send = async (preview) => {
    const csv = val("spbcsv");
    if (!csv.trim()) { msg.textContent = "Välj en fil eller klistra in raderna först."; return; }
    try {
      const r = await postJSON("api/solar-payback/history", { csv, preview, replace: box.querySelector("#spbreplace").checked });
      const errs = (r.errors || []).slice(0, 5).join(" · ");
      msg.textContent = (preview ? `${r.rows} månader kan läsas in (${r.first} till ${r.last}).` : `Läste in ${r.rows} månader.`) + (errs ? " " + errs : "");
      if (!preview) renderSolarPayback();
    } catch (e) { msg.textContent = userErr(e); }
  };
  box.querySelector("#spbcheck").onclick = () => send(true);
  box.querySelector("#spbload").onclick = () => send(false);
  box.querySelector("#spbfile").onchange = (ev) => { const f = ev.target.files[0]; if (!f) return; const rd = new FileReader(); rd.onload = () => { box.querySelector("#spbcsv").value = String(rd.result); send(true); }; rd.readAsText(f); };
  box.querySelector("#spbtemplate").onclick = () => {
    const blob = new Blob(["﻿" + d.csv_columns.join(";") + "\n2026-05;2190;1498,29;891,94;150;39,16;45;29,29;2,1;0\n"], { type: "text/csv" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "solceller_manader.csv"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
}

async function renderSolarOrder() {                      // #430: i vilken ordning överskottet går till lasterna
  const box = document.getElementById("solarorder"); if (!box) return;
  let d; try { d = await api("api/solar-order"); } catch (e) { box.querySelector(".note").textContent = userErr(e); return; }
  const ICO = { battery: "🔋", ev: "🚗", spa: "🛁", hotwater: "🚿", house: "🏠" };
  let order = (d.order || []).slice();
  const draw = () => {
    box.innerHTML = `<h2>☀️ Ordning för solöverskott</h2>
      <div class="note">Överst får överskottet först. En last längre ned startar bara när ingen last ovanför vill ha överskottet eller redan tar sin del. Standard är EnergyWizards inbyggda ordning.</div>
      <div style="display:grid;gap:6px;margin-top:10px">${order.map((k, i) => { const absent = d.present && d.present[k] === false; return `<div class="${absent ? "row-disabled" : ""}" style="display:flex;align-items:center;gap:8px;padding:6px 8px;border:1px solid var(--line);border-radius:10px">
        <span style="width:22px;text-align:right;color:var(--mut)">${i + 1}.</span><span style="flex:1;min-width:0">${ICO[k] || ""} <span>${esc((d.names || {})[k] || k)}</span>${absent ? ` <span class="note">– finns inte i huset, ordningen gäller om den läggs till</span>` : ""}</span>
        <button class="icobtn so-up" data-i="${i}" ${i === 0 || absent ? "disabled" : ""} aria-label="Upp">▲</button><button class="icobtn so-dn" data-i="${i}" ${i === order.length - 1 || absent ? "disabled" : ""} aria-label="Ned">▼</button></div>`; }).join("")}</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px"><button class="icobtn" id="so-save">Spara</button><button class="icobtn" id="so-reset">Standardordning</button></div>`;
    box.querySelectorAll(".so-up").forEach((b) => b.onclick = () => { const i = +b.dataset.i; [order[i - 1], order[i]] = [order[i], order[i - 1]]; draw(); });
    box.querySelectorAll(".so-dn").forEach((b) => b.onclick = () => { const i = +b.dataset.i; [order[i + 1], order[i]] = [order[i], order[i + 1]]; draw(); });
    box.querySelector("#so-reset").onclick = () => { order = (d.default || []).slice(); draw(); };
    box.querySelector("#so-save").onclick = async () => { try { const r = await postJSON("api/solar-order", { order }); toast(r.message || "Sparat"); } catch (e) { toast(userErr(e)); } };
  };
  draw();
}

async function renderSolarForecastSettings() {
  const root = document.getElementById("solarforecastsettings");
  if (!root) return;
  try {
    const d = await api("api/solar-forecast-settings");
    if (!root.isConnected) return;
    const statuses = {disabled: "Husets egen prognos används", ready: "Solcast-data finns tillgängliga",
      partial: "Delvis Solcast-data; husets prognos används där data saknas",
      unavailable: "Solcast-data saknas eller är för gamla; husets prognos används",
      conflict: "Överlappande prognoser stämmer inte överens; husets prognos används"};
    const entities = d.entities || [];
    const candidates = new Map((d.candidates || []).map(c => [c.entity, c.name]));
    entities.forEach(e => { if (!candidates.has(e)) candidates.set(e, e); });
    root.innerHTML = `<h2>📈 Källa för solprognosen</h2>
      <label for="solarforecastsource">Prognoskälla</label>
      <select id="solarforecastsource"><option value="internal">Husets egen prognos</option><option value="solcast_ha">Solcast via Home Assistant</option></select>
      <div class="note" style="margin-top:8px">${statuses[d.status] || statuses.unavailable}</div>
      <div class="note" style="margin-top:8px">Välj de sammanlagda dygnssensorerna för idag, imorgon och kommande dagar. Välj inte både totalsensorer och enskilda takytor.</div>
      <div id="solarforecastentities" style="margin-top:8px;display:grid;gap:8px">
        ${[...candidates].map(([entity, name]) => `<label><input type="checkbox" value="${esc(entity)}" ${entities.includes(entity) ? "checked" : ""}> <span data-noi18n>${esc(name)} <small>${esc(entity)}</small></span></label>`).join("") || `<div class="note">Inga detaljerade Solcast-sensorer hittades i Home Assistant.</div>`}
      </div>
      <button class="icobtn" id="savesolarforecast" style="margin-top:12px">Spara prognoskälla</button>
      <details style="margin-top:14px" ${!candidates.size ? "open" : ""}><summary>Så ställer du in Solcast</summary>
        <ol class="note" style="line-height:1.6">
          <li>Skapa ett Solcast-konto och konfigurera dina takytor, panelernas effekt, riktning och lutning.</li>
          <li>Installera Solcast PV Solar Forecast i Home Assistant via HACS och lägg till integrationen under Inställningar → Enheter och tjänster.</li>
          <li>Ange Solcast-nyckeln i Home Assistant. Nyckeln ska inte anges i EnergyWizard.</li>
          <li>Aktivera detaljerade prognosattribut i integrationens alternativ och kontrollera att dygnssensorerna har detailedForecast eller detailedHourly.</li>
          <li>Låt HA-integrationen sköta uppdateringar och API-gränser. EnergyWizard läser bara data som redan finns i Home Assistant.</li>
          <li>Välj Solcast via Home Assistant ovan, markera dygnssensorerna och spara.</li>
        </ol>
        <a href="https://github.com/BJReplay/ha-solcast-solar#installation" target="_blank" rel="noopener">Installationsguide för Solcast-integrationen</a>
        <span> · </span><a href="https://hacs.xyz/docs/use/" target="_blank" rel="noopener">Kom igång med HACS</a>
        <div class="note" style="margin-top:8px">Om data saknas, är äldre än 36 timmar eller inte täcker en tidsperiod används husets befintliga prognos för den perioden. Uppmätt solel påverkas inte.</div>
      </details>`;
    const source = root.querySelector("#solarforecastsource");
    source.value = d.source;
    const refresh = () => root.querySelectorAll('input[type="checkbox"]').forEach(el => { el.disabled = source.value !== "solcast_ha"; });
    source.onchange = refresh;
    refresh();
    root.querySelector("#savesolarforecast").onclick = async () => {
      const button = root.querySelector("#savesolarforecast");
      button.disabled = true;
      try {
        await postJSON("api/solar-forecast-settings", {source: source.value,
          entities: [...root.querySelectorAll('input[type="checkbox"]:checked')].map(el => el.value)});
        toast("Prognoskällan är sparad");
        await renderSolarForecastSettings();
      } catch (e) { toast(userErr(e)); button.disabled = false; }
    };
  } catch (e) {
    if (root.isConnected) root.innerHTML = `<h2>📈 Källa för solprognosen</h2><div class="note">${esc(userErr(e))}</div>${sendLogBtn()}`;
  }
}

let econPeriod = "today";
let econHistKey = "";
let econSupportRetried = false;

function econSavedTile(t, money) {
  // #881: rutan heter Sparat genom tajmning och tar inte med uppskattat elstöd.
  if (t.saved_kr == null) return statTile("🎯 Sparat genom tajmning", "–", "");
  const pct = t.pct != null ? `${pctText(t.pct)} än ett vanligt hushåll` : "";
  return statTile("🎯 Sparat genom tajmning", (t.saved_kr >= 0 ? "+" : "") + money(t.saved_kr), pct);
}

// Pris & komfort (smartbox/comfort_scorecard.py): betalt snittpris och komforten sida vid sida, 7 och 30 dygn och de 30 före.
function econComfortCard(c) {
  if (!c) return "";
  const cols = [["week", "7 dagar"], ["month", "30 dagar"], ["before", "30 dagar innan"]];
  const price = (v) => v == null ? "–" : fmtKrOre(v);
  const pct = (v) => fmt(v, 1, " %");
  const hours = (v) => fmt(v, 1, " h");
  const signedKr = (v) => v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(Math.round(v)).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}`;
  const auxCost = (v) => v == null ? "–" : (v > 0 ? `−${Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}` : `0 ${moneyUnit()}`);
  const rows = [
    ["Betalt snittpris", (p) => price(p.paid_avg)],
    ["Dygnsmedel", (p) => price(p.flat_avg)],
    ["Vanligt hushåll", (p) => price(p.profile_avg)],
    ["Lägre än dygnsmedel", (p) => pct(p.below_flat_pct)],
    ["Sparat på tajmning", (p) => signedKr(p.timing_kr)],
    ["Elpatron merkostnad", (p) => auxCost(p.aux_extra_kr)],
    ["Nettobesparing", (p) => `<b>${signedKr(p.net_saved_kr)}</b>`],
    ["Tid i komfortbandet", (p) => pct(p.in_band_pct)],
    ["Tid under golvet", (p) => hours(p.below_h)],
    ["Tid över taket", (p) => hours(p.above_h)],
    ["Varmvatten under 40 °C", (p) => hours(p.water_low_h)],
    ["Elpatron i dyr el", (p) => fmt(p.aux_expensive_h, 0, " h")],
  ];
  const head = cols.map(([, label]) => `<th>${label}</th>`).join("");
  const body = rows.map(([label, f]) => `<tr><td>${label}</td>${cols.map(([k]) => `<td data-noi18n>${c[k] ? f(c[k]) : "–"}</td>`).join("")}</tr>`).join("");
  const band = `<span data-noi18n>${fmt(c.indoor_min, 1, "")}–${fmt(c.indoor_max, 1, " °C")}</span>`;
  return `<div class="card" style="margin-bottom:16px"><h2>⚖️ Pris och komfort</h2>
    <div class="note"><span>Betalade vi mindre utan att huset blev kallare? Spotpris med tidstariff, inklusive moms.</span> <span>Komfortbandet</span> ${band}. <span>Innetemperaturen är medianen av rumsgivarna.</span> <span>Elpatron merkostnad är extra el jämfört med kompressorns COP och dras av i nettobesparingen.</span></div>
    <table class="datatable comforttable"><thead><tr><th></th>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function electricitySupportHtml(d) {
  if (!d.available) return '<div class="note">Elstödet kan inte beräknas just nu.</div>';
  const unit = typeof moneyUnit === "function" ? moneyUnit() : "kr";
  const amount = d.estimate_kr == null ? "" : `<div><b>${fmt(d.estimate_kr, 2, " " + unit)}</b></div>`;
  const partial = d.imported_kwh != null && d.coverage < 1
    ? `<div class="note"><span>Mättäckning</span> <span data-noi18n>${fmt(d.coverage * 100, 1, " %")}</span>. <span>Luckor i nätimporten har inte räknats upp.</span></div>` : "";
  return `${amount}
    <div class="note"><span>Spotmedel hittills utan moms</span> <span data-noi18n>${fmt(d.spot_average, 3, " " + unit + "/kWh")}</span></div>
    <div class="note"><span>Uppmätt nätimport</span> <span data-noi18n>${fmt(d.imported_kwh, 1, " kWh")}</span></div>
    ${partial}${d.estimate_kr == null ? '<div class="note">Elstödet kan inte beräknas just nu.</div>' : ""}`;
}

function arbitragePairHtml(pair) {
  if (!pair) return '<div class="note">Inget prispar hittades för de kommande 24 timmarna.</div>';
  const when = value => new Date(value).toLocaleString(({sv:((window.I18N && window.I18N.locale) || "sv-SE"), en:"en-GB", cs:"cs-CZ"})[window.I18N?.lang] || ((window.I18N && window.I18N.locale) || "sv-SE"), {
    timeZone: houseTz(), day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
  return `<div><span>Köp</span> <b data-noi18n>${esc(when(pair.buy_start))}</b> · <span data-noi18n>${fmt(pair.buy_spot, 2, " " + moneyUnit() + "/kWh")}</span>
    · <span>Sälj</span> <b data-noi18n>${esc(when(pair.sell_start))}</b> · <span data-noi18n>${fmt(pair.sell_spot, 2, " " + moneyUnit() + "/kWh")}</span></div>
    <div class="note">Spotpriser utan moms</div>
    <div class="note"><span>Köpkostnad inklusive avgifter</span> <span data-noi18n>${fmt(pair.buy_cost, 2, " " + moneyUnit() + "/kWh")}</span>
      · <span>Nettointäkt från export</span> <span data-noi18n>${fmt(pair.sell_income, 2, " " + moneyUnit() + "/kWh")}</span></div>
    <div class="note"><span>Slitage per köpt kWh</span> <span data-noi18n>${fmt(pair.wear_kr, 2, " " + moneyUnit())}</span></div>
    <div><span>Marginal utan stöd per köpt kWh</span> <b data-noi18n>${fmt(pair.margin, 2, " " + moneyUnit())}</b></div>
    <div class="note"><span>Nödvändig nettointäkt utan stöd</span> <span data-noi18n>${fmt(pair.break_even_sell, 2, " " + moneyUnit() + "/kWh")}</span></div>
    ${pair.margin_with_credit == null ? "" : `
      <div><span>Marginal med uppskattat stöd per köpt kWh</span> <b data-noi18n>${fmt(pair.margin_with_credit, 2, " " + moneyUnit())}</b></div>
      <div class="note"><span>Nödvändig nettointäkt med stöd</span> <span data-noi18n>${fmt(pair.break_even_sell_with_credit, 2, " " + moneyUnit() + "/kWh")}</span></div>`}`;
}

async function mountArbitragePreview() {
  const panel = document.getElementById("arbitrage-preview");
  if (!panel) return;
  try {
    const d = await api("api/economy/arbitrage");
    if (!panel.isConnected) return;
    if (d.has_battery === false) {
      panel.closest(".card")?.classList.add("row-disabled");
      const _h2 = panel.closest(".card")?.querySelector("h2");
      if (_h2) _h2.innerHTML = "Batteriarbitrage · Av";
      panel.innerHTML = `<div class="note">Inget husbatteri är registrerat, så batteriarbitrage är inte tillgängligt. Lägg till batteriet under Inställningar om det inte stämmer.</div>`;
      return;
    }
    const status = {
      outside_period: "Högkostnadsskyddet gäller inte denna månad. Ordinarie priser används.",
      missing: "Underlaget för elstöd saknas. Ordinarie priser används.",
      estimate: "Scenariot förutsätter att laddningen berättigar till elstöd och att det finns utrymme under taket.",
    }[d.credit_status];
    panel.innerHTML = `<div class="note">Rådgivande analys av publicerade priser de närmaste 24 timmarna.</div>
      ${d.writable ? `<form style="display:flex;gap:10px;flex-wrap:wrap;margin:8px 0">
        <label><input type="checkbox" role="switch" name="enabled"${d.enabled ? " checked" : ""}> Visa arbitrageanalys</label>
        <label><input type="checkbox" role="switch" name="support"${d.mode === "support" ? " checked" : ""}> Inkludera uppskattat högkostnadsskydd</label>
        <button class="icobtn" type="submit">Spara</button><span class="note" role="status"></span>
      </form>` : ""}
      ${d.enabled ? arbitragePairHtml(d.pair) : ""}
      ${status ? `<div class="note">${esc(status)}</div>` : ""}
      ${d.credit_status === "estimate" && d.coverage < 1 ? `<div class="note"><span>Mättäckning</span> <span data-noi18n>${fmt(d.coverage * 100, 1, " %")}</span></div>` : ""}`;
    const form = panel.querySelector("form");
    if (form) form.onsubmit = async event => {
      event.preventDefault();
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        await postJSON("api/economy/arbitrage", {enabled: form.elements.enabled.checked, mode: form.elements.support.checked ? "support" : "standard"});
        panel.textContent = "Laddar…";
        await mountArbitragePreview();
      } catch (_) {
        form.querySelector("[role=status]").textContent = "Kunde inte spara.";
        button.disabled = false;
      }
    };
  } catch (_) {
    panel.textContent = "Kunde inte läsa arbitrageanalysen.";
  }
}

async function renderEkonomi() {
  const d = await loadPage("api/economy", (d) => {
    const longView = econPeriod === "months" || econPeriod === "years";
    const buckets = longView ? ((d.history && d.history[econPeriod]) || []) : [];
    const picked = longView ? (buckets.find((b) => b.key === econHistKey) || buckets[buckets.length - 1] || null) : null;
    const m = longView ? (picked ? picked.money : { cost: null, income: null, net: null, bought_kwh: null, sold_kwh: null, avg_paid: null, avg_sold: null, avg_net: null }) : d.money[econPeriod];
    const t = longView ? (picked ? picked.timing : { saved_kr: null, pct: null }) : (d.timing[econPeriod] || {});
    const sym = d.symbol || "kr";
    const money = (v) => v == null ? "–" : `${fmt(v, v >= 100 || v <= -100 ? 0 : 2, "")} ${sym}`;
    const chip = (k, label) => `<button class="icobtn" data-econ="${k}"${k === econPeriod ? ` style="border-color:var(--acc);color:var(--acc)"` : ""}>${label}</button>`;
    const label = longView ? (picked ? picked.key : "") : { today: "idag", week: "senaste 7 dagarna", month: "den här månaden", all: "sedan start" }[econPeriod];
    const picker = longView ? `<div style="margin:0 0 12px"><label class="note" for="econhist">${econPeriod === "months" ? "Månad" : "År"}</label>
      <select id="econhist" style="margin-left:8px">${buckets.map((b) => {
        const empty = !b.money.days && !b.timing.days;
        return `<option value="${esc(b.key)}"${picked && b.key === picked.key ? " selected" : ""}>${esc(b.key)}${empty ? " · Ingen mätdata" : ""}</option>`;
      }).join("") || `<option value="">${d.history && d.history.pending ? "Räknar ut månader och år…" : "Ingen mätdata"}</option>`}</select>
      <div class="note">Köpt och såld el, och vad tajmningen sparat, månad för månad och år för år.</div></div>` : "";
    const costTitle = longView ? (econPeriod === "months" ? "Kostnad per månad" : "Kostnad per år") : "Kostnad per dag";
    const saveTitle = longView ? (econPeriod === "months" ? "Sparat per månad" : "Sparat per år") : "Sparat per dag";
    const costNote = longView
      ? "Köpt el inklusive moms, nätavgift och skatt, minus såld el. Tom stapel betyder att perioden saknar mätdata."
      : "Köpt el inklusive moms, nätavgift och skatt, minus såld el. Senaste 31 dagarna.";
    // #510: snittet på köpt el är inklusive avgifter. Lägst/snitt/högst måste vara samma bas,
    // annars kan snittet se högre ut än dagens högsta (det var bara spotpriset).
    const paidSub = (buy, spot) => {
      if (buy == null && spot == null) return "";
      const differs = buy != null && spot != null && Math.abs(buy - spot) >= 0.005;
      return differs ? `<span>inklusive avgifter</span> · <span>spotpris</span> <span data-noi18n>${fmtKrOre(spot)}</span>` : "spotpris";
    };
    const paidTile = (icon, name, buy, spot) => statTile(`${icon} ${name}`, fmtKrOre(buy != null ? buy : spot) + "/kWh", paidSub(buy, spot));
    const avgPaid = m.avg_paid == null ? "" : ` · <span>snittpris inklusive avgifter</span> <span data-noi18n>${fmt(m.avg_paid, 2, "")} ${sym}/kWh</span>`;
    const avgSold = m.avg_sold == null ? "" : ` · <span>snittpris</span> <span data-noi18n>${fmt(m.avg_sold, 2, "")} ${sym}/kWh</span>`;
    // Komplett pris: netto (köpt inkl. avgifter minus sålt) per köpt kWh. Saknas köpta kWh visas inget.
    const avgNet = m.avg_net == null ? "" : ` · <span>snittpris efter såld el</span> <span data-noi18n>${fmt(m.avg_net, 2, "")} ${sym}/kWh</span>`;
    return `
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">${chip("today", "Idag")}${chip("week", "7 dagar")}${chip("month", "Månad")}${chip("all", "Totalt")}${chip("months", "Månader")}${chip("years", "År")}</div>
    ${picker}
    <div class="grid" style="margin-bottom:16px">
      ${statTile("🧾 Köpt el", money(m.cost), `${fmt(m.bought_kwh, 1, " kWh")}${avgPaid}`)}
      ${statTile("☀️ Såld el", money(m.income), `${fmt(m.sold_kwh, 1, " kWh")}${avgSold}`)}
      ${statTile("💰 Netto", money(m.net), econPeriod === "all" ? `köpt minus sålt${avgNet} · ${m.days} dagar med data` : `köpt minus sålt${avgNet}`)}
      ${econSavedTile(t, money)}
    </div>
    ${econComfortCard(d.comfort)}
    ${d.electricity_support_country === "SE" ? `<div class="card" style="margin-bottom:16px">
      <h2><span>Uppskattat elstöd denna månad</span>${d.electricity_support_area ? ` · <span data-noi18n>${esc(d.electricity_support_area)}</span>` : ""}</h2>
      <div class="note"><span>En uppskattning enligt regeringens förslag. Eventuellt stöd betalas ut separat.</span>
        <span>Spotpriser från</span> <a href="https://www.elprisetjustnu.se/elpris-api" target="_blank" rel="noopener">Elpriset just nu</a>.</div>
      ${d.electricity_support_rule ? `<div class="note" style="margin-top:6px"><span>Aktiv elstödsregel</span>: <span data-noi18n>${esc(d.electricity_support_rule.threshold_kr)} kr/kWh · ${esc(d.electricity_support_rule.cap_kwh)} kWh · ${esc((d.electricity_support_rule.months || []).join(", "))}</span>${d.electricity_support_rule_error ? ` <span data-noi18n>${esc(d.electricity_support_rule_error)}</span>` : ""}</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px">
        <label class="note"><span>Tröskel (kr/kWh)</span> <input type="number" id="sr-threshold" step="0.01" min="0" max="10" value="${esc(d.electricity_support_rule.threshold_kr)}" style="max-width:110px"></label>
        <label class="note"><span>Tak för köpt el (kWh)</span> <input type="number" id="sr-cap" step="1" min="1" max="100000" value="${esc(d.electricity_support_rule.cap_kwh)}" style="max-width:110px"></label>
        <label class="note"><span>Månader (ÅÅÅÅ-MM, kommaseparerade)</span> <input type="text" id="sr-months" value="${esc((d.electricity_support_rule.months || []).join(", "))}" style="max-width:100%"></label>
        <button class="icobtn" id="sr-save">Ändra elstödsregeln</button></div>
      <div class="note">Elstöd är uppskattat stöd och betalas ut separat.</div>` : ""}
      <div id="electricity-support-result" aria-live="polite" style="margin-top:8px"></div>
      ${d.electricity_support_area ? `<button class="icobtn" id="electricity-support-calculate" style="margin-top:8px">Beräkna elstöd</button>` : ""}
    </div>` : ""}
    <span hidden data-help-key="battery"></span><div class="card" id="arbitrage-card" style="margin-bottom:16px">
      <h2>Batteriarbitrage</h2><div id="arbitrage-preview">Laddar…</div>
    </div>
    <div class="card" style="margin-bottom:16px"><h2>💸 ${costTitle}</h2>
      <div class="note">${costNote}</div>
      <div id="econcostbars" style="height:220px;margin-top:10px"></div></div>
    <div class="card" style="margin-bottom:16px"><h2>📊 ${saveTitle}</h2><div class="note">Jämfört med ett vanligt hushåll utan styrning, inkl. moms. Grönt = billigare, rött = dyrare.</div><div id="econsavingsbars" style="height:220px;margin-top:10px"></div></div>
    <div class="grid" style="margin-bottom:16px">
      ${paidTile("💸", "Elpris just nu", d.price_buy_now, d.price)}
      ${paidTile("📉", "Lägst idag", d.price_buy_min, d.price_min)}
      ${paidTile("📊", "Snitt idag", d.price_buy_avg, d.price_avg)}
      ${paidTile("📈", "Högst idag", d.price_buy_max, d.price_max)}
    </div>
    <div class="card"><h2>Elpris senaste dygnet</h2><div id="econpricechart" style="height:240px;margin-top:10px"></div></div>
    <div class="note" style="margin-top:10px">Beloppen räknas minut för minut med dina inställningar under Inställningar → Elpris och avgifter (${esc(label)}).${econPeriod === "all" && m.since ? ` <span data-noi18n>(${esc(m.since)})</span>` : ""}</div>`;
  });
  if (!d) return;
  mountArbitragePreview();
  if (d.timing && d.timing.support_pending && !econSupportRetried) {
    econSupportRetried = true;
    setTimeout(() => { if (document.getElementById("electricity-support-calculate") || document.getElementById("econcostbars")) renderEkonomi(); }, 4000);
  }
  const srSave = document.getElementById("sr-save");
  if (srSave) srSave.onclick = async () => {
    const months = (document.getElementById("sr-months").value || "").split(",").map(x => x.trim()).filter(Boolean);
    const rule = d.electricity_support_rule || {};
    try {
      await postJSON("api/electricity-support-rule", { threshold_kr: parseFloat(document.getElementById("sr-threshold").value),
        cap_kwh: parseFloat(document.getElementById("sr-cap").value), months,
        se4_only_months: (rule.se4_only_months || []).filter(m => months.includes(m)) });
      toast("Elstödsregeln är sparad"); renderEkonomi();
    } catch (e) { toast(userErr(e)); }
  };
  const supportButton = document.getElementById("electricity-support-calculate");
  if (supportButton) supportButton.onclick = async () => {
    const result = document.getElementById("electricity-support-result");
    supportButton.disabled = true;
    result.textContent = "Laddar…";
    try {
      result.innerHTML = electricitySupportHtml(await api("api/economy/electricity-support"));
    } catch (_) {
      result.textContent = "Elstödet kan inte beräknas just nu.";
    } finally {
      supportButton.disabled = false;
    }
  };
  document.querySelectorAll("[data-econ]").forEach((b) => b.onclick = () => { econPeriod = b.dataset.econ; econHistKey = ""; renderEkonomi(); });
  const histSel = document.getElementById("econhist");
  if (histSel) histSel.onchange = () => { econHistKey = histSel.value; renderEkonomi(); };
  if (d.price_24h) lineChart("econpricechart", d.price_24h, { step: "end", unit: moneyUnit() + "/kWh", decimals: 2 });
  const longView = econPeriod === "months" || econPeriod === "years";
  const pickBar = (r) => { if (!r || !r.day) return; econHistKey = r.day; renderEkonomi(); };
  if (longView) {
    const buckets = (d.history && d.history[econPeriod]) || [];
    const points = buckets.map((b) => ({
      day: b.key, label: b.key,
      net: b.money.days ? b.money.net : null, cost: b.money.cost, bought_kwh: b.money.bought_kwh, income: b.money.income,
      saved_kr: b.timing.days ? b.timing.saved_kr : null,
    }));
    costBars("econcostbars", points, d.symbol || "kr", pickBar);
    savingsBars("econsavingsbars", points, 220, pickBar);
  } else {
    costBars("econcostbars", d.money_days || [], d.symbol || "kr");
    api("api/savings").then((sv) => { if (sv.ok) savingsBars("econsavingsbars", sv.days, 220); }).catch(() => {});
  }
}

// Fasström i A mot huvudsäkringen: full stapel = 150 % av säkringen, gul från 80 %, röd över säkringen (#130)
function phaseBar(name, amps, fuse) {
  if (amps == null) return barRow(name, 0, "–");
  const color = amps > fuse ? "#e5484d" : amps > fuse * 0.8 ? "#f5a524" : null;
  return barRow(name, amps / (fuse * 1.5) * 100, fmt(amps, 1, " A"), color);
}

// ---------- Logg: allt installationen läst, beslutat, skickat och fått för fel (smartbox/ew_journal.py) ----------
let loggF = { hours: 6, lvl: "", src: "", q: "" };
let loggTimer = null;                 // #154: Live-uppdatering medan Logg-fliken är öppen
const loggLive = () => { try { return localStorage.getItem("ewLoggLive") !== "0"; } catch (e) { return true; } };
const LVL_COL = { fel: "var(--bad, #ef4444)", varning: "var(--warn, #f59e0b)", notis: "#a78bfa", info: "var(--mut)" };
async function renderLogg() {
  const main = document.getElementById("main");
  const sel = (id, opts, cur) => `<select id="${id}">${opts.map(([v, t]) => `<option value="${esc(v)}"${String(cur) === String(v) ? " selected" : ""}>${t}</option>`).join("")}</select>`;
  main.innerHTML = `<div class="card" style="margin-bottom:16px">
      <h2>📜 Logg</h2>
      <div class="note">Allt EnergyWizard läser in, bestämmer (med orsak), skickar till dina enheter, aviserar och får för fel - från motorn, appen och webben. Sparas i ditt hus i två veckor. Den lämnar huset bara när du skickar den, eller när en administratör ber om den fullständiga loggen (Inställningar kan kräva ditt godkännande först).</div>
      <div id="lgreq"></div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:center">
        ${sel("lgh", [[1, "Senaste timmen"], [6, "6 timmar"], [24, "Dygnet"], [72, "3 dygn"], [336, "14 dygn"]], loggF.hours)}
        ${sel("lgl", [["", "Alla nivåer"], ["fel", "Fel"], ["varning", "Varningar"], ["notis", "Notiser"], ["info", "Info"]], loggF.lvl)}
        ${sel("lgs", [["", "Alla delar"], ["motor", "Motorn"], ["app", "Appen"], ["webb", "Webben"]], loggF.src)}
        <input id="lgq" type="search" placeholder="Sök i loggen" value="${esc(loggF.q)}" style="flex:1 1 180px;min-width:0">
        <label style="display:flex;gap:6px;align-items:center;font-size:.85rem;white-space:nowrap"><input type="checkbox" id="lglive"${loggLive() ? " checked" : ""}> Live (10 s)</label>
        <button class="icobtn" id="lgdl">⬇️ Ladda ner (2 dygn)</button>
        <button class="icobtn" data-sendlog>📨 Skicka felrapport</button><div class="note" id="lgref" style="width:100%"></div>
      </div>
      <div class="note" id="lgts" style="margin-top:6px;font-size:.8rem"></div></div>
    <div class="card"><div id="lgrows" class="note">Laddar…</div></div>`;
  const load = async () => {
    loggF = { hours: +document.getElementById("lgh").value, lvl: document.getElementById("lgl").value, src: document.getElementById("lgs").value, q: document.getElementById("lgq").value };
    const qs = new URLSearchParams({ hours: loggF.hours, lvl: loggF.lvl, src: loggF.src, q: loggF.q, limit: 800 });
    let d; try { d = await api("api/journal?" + qs); } catch (e) { document.getElementById("lgrows").textContent = userErr(e); return; }
    const box = document.getElementById("lgrows");
    if (!box) return;                                  // fliken lämnad medan hämtningen pågick
    const ts = document.getElementById("lgts"); if (ts) ts.textContent = "Uppdaterad " + new Date().toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE"));
    if (!d.rows.length) { box.innerHTML = `<div class="note">Inget i loggen för det urvalet.</div>`; return; }
    box.classList.remove("note");
    box.innerHTML = d.rows.map((r) => `<div style="display:flex;flex-wrap:wrap;column-gap:10px;padding:6px 0;border-top:1px solid var(--line);font-size:.85rem">
        <span style="flex:0 0 auto;font-variant-numeric:tabular-nums;color:var(--mut)">${esc(new Date(r.ts).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }))}</span>
        <span style="flex:0 0 auto;color:${LVL_COL[r.lvl] || "var(--mut)"};font-weight:600">${esc(r.lvl)}</span>
        <span style="flex:0 0 auto;color:var(--mut)">${esc(r.src)} · ${esc(r.mod)}</span>
        <span style="flex:1 1 100%;min-width:0;white-space:pre-wrap;overflow-wrap:anywhere">${esc(r.msg)}</span></div>`).join("")
      + (d.rows.length >= 800 ? `<div class="note" style="margin-top:8px">Visar de 800 senaste - snäva in med sök eller nivå.</div>` : "");
  };
  ["lgh", "lgl", "lgs"].forEach((id) => document.getElementById(id).onchange = load);
  let t = null; document.getElementById("lgq").oninput = () => { clearTimeout(t); t = setTimeout(load, 350); };
  document.getElementById("lgdl").onclick = () => { location.href = "api/journal/download?days=2"; };
  // #559: skickar den sanerade loggen till utvecklarna och visar en referens att skriva i ärendet (loggen läggs aldrig publikt)
  api("api/support-approval").then((d) => paintLogRequest(document.getElementById("lgreq"), d)).catch(() => {});
  // Felrapportknappen (data-sendlog) hanteras av den delegerade hanteraren ovan.
  // Live: hämta om var 10:e sekund så länge Logg-fliken är öppen, webbläsarfliken syns och Live är ikryssat
  document.getElementById("lglive").onchange = (e) => { try { localStorage.setItem("ewLoggLive", e.target.checked ? "1" : "0"); } catch (_) {} if (e.target.checked) load(); };
  clearInterval(loggTimer);
  loggTimer = setInterval(() => {
    const live = document.getElementById("lglive");
    if (currentPage !== "logg" || !live) { clearInterval(loggTimer); return; }
    if (live.checked && !document.hidden) load();
  }, 10000);
  load();
  api("api/historylog").then((log) => {
    if (currentPage !== "logg" || !log || !log.ok) return;
    const main = document.getElementById("main");
    if (!main || document.getElementById("histlog")) return;
    const rows = (log.entries || []).map(e => `<div class="logrow"><div class="t">${new Date(e.ts).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</div><div>${e.user ? `<b>${esc(e.user)}:</b> ` : ""}${esc(e.text || "")}</div></div>`).join("");
    main.insertAdjacentHTML("beforeend", `<div class="card" id="histlog" style="margin-top:16px"><h2>📜 Händelser</h2>
      <div class="note">Det som skrivits i husets logg.</div>
      <div class="loglist">${rows || `<div class="note">Inget loggat än.</div>`}</div></div>`);
  }).catch(() => {});
}

// Effektavgift efter månadens högsta timmar (#141, Norges effektledd m.fl.)
async function mountCapacityTariff(slotId) {
  const slot = document.getElementById(slotId);
  if (!slot) return;
  let d; try { d = await api("api/capacity-tariff"); } catch (e) { return; }
  if (!d.ok) return;
  const st = d.status || {}, kw = (v) => v == null ? "–" : String(Math.round(v * 10) / 10).replace(".", ",") + " kW";
  slot.innerHTML = `<div class="card" style="margin-top:16px">
    <h2>📊 Effektavgift efter högsta timmar</h2>
    <div class="note">För nätbolag som tar betalt efter snittet av månadens högsta timmar i trappsteg (Norges effektledd, vissa svenska nätbolag). Då ersätter den här den fasta effektgränsen: varje timme får gå så högt som möjligt utan att snittet går upp ett steg.</div>
    <div class="togglerow" style="margin-top:8px"><span>Använd effektavgift efter högsta timmar <b id="ctState">${d.enabled ? "På" : "Avstängd"}</b></span><label class="switch"><input type="checkbox" id="ctOn" ${d.enabled ? "checked" : ""}><span class="slider"></span></label></div>
    ${d.enabled ? "" : `<div class="note" id="ctOffNote" style="margin-top:6px">Avstängd — fälten nedan används inte. Slå på för att ändra dem.</div>`}
    <fieldset id="ctFields" ${d.enabled ? "" : "disabled"} style="border:0;margin:0;padding:0;${d.enabled ? "" : "opacity:.45"}">
    <div class="numfield" style="margin-top:8px;flex-wrap:wrap;gap:8px">Antal timmar <input type="number" id="ctN" min="1" max="10" value="${esc(d.top_n)}" style="width:88px">
      <label style="display:flex;align-items:center;gap:6px"><input type="checkbox" id="ctDist" ${d.distinct_days ? "checked" : ""}> på olika dygn</label></div>
    <div class="numfield" style="margin-top:8px">Trappsteg (kW) <input type="text" id="ctSteps" value="${esc((d.steps || []).join(", "))}" style="flex:1;min-width:0"></div>
    <div class="numfield" style="margin-top:8px">Natt (22–06) räknas som <input type="number" id="ctNight" min="0" max="100" step="5" value="${esc(Math.round((d.night_weight ?? 1) * 100))}" style="width:88px"> % <span class="note">(100 = ingen viktning; vissa nätägare räknar natten som hälften)</span></div>
    <div class="numfield" style="margin-top:8px">Sikta på steget upp till <input type="number" id="ctTarget" step="1" value="${esc(d.target_kw ?? "")}" style="width:80px"> kW <span class="note">(tomt = det steg du redan är i)</span></div>
    </fieldset>
    <button class="icobtn" id="ctSave" style="margin-top:10px">Spara</button>
    <div class="note" style="margin-top:12px">Just nu: snitt ${kw(st.avg_kw)} (steg ${kw(st.step && st.step[0])}–${kw(st.step && st.step[1])}) · gräns för den här timmen <b>${kw(st.limit_kw)}</b>${st.free_below_kw ? ` · under ${kw(st.free_below_kw)} påverkar inte avgiften alls` : ""}</div>
    <div class="note">Månadens högsta: ${(st.top_days || []).map(([dd, k]) => `${esc(dd.slice(5))} ${kw(k)}`).join(" · ") || "–"}</div>
  </div>`;
  document.getElementById("ctOn").onchange = (e) => {
    const on = e.target.checked, fs = document.getElementById("ctFields");
    fs.disabled = !on; fs.style.opacity = on ? "" : ".45";
    document.getElementById("ctState").textContent = on ? "På" : "Avstängd";
    const note = document.getElementById("ctOffNote"); if (note) note.style.display = on ? "none" : "";
  };
  document.getElementById("ctSave").onclick = async () => {
    try {
      await postJSON("api/capacity-tariff", { enabled: document.getElementById("ctOn").checked, top_n: +document.getElementById("ctN").value,
        distinct_days: document.getElementById("ctDist").checked, steps: document.getElementById("ctSteps").value.split(/[;\s]+/).filter(Boolean).map((x) => x.replace(",", ".")),
        target_kw: document.getElementById("ctTarget").value, night_weight_pct: document.getElementById("ctNight").value });
      toast("Sparat"); mountCapacityTariff(slotId);
    } catch (e) { toast(userErr(e)); }
  };
}

const _MONTHS = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
const _YEAR_SOURCE = { measured: "Uppmätt", entered: "Inskriven", mixed: "Båda" };
function yearUseHtml(d) {
  const years = ((d.years && d.years.length ? d.years : [d.year]).filter(Boolean).length ? (d.years && d.years.length ? d.years : [d.year]).filter(Boolean) : [new Date().getFullYear()]);
  const buttons = years.map((y) => `<button type="button" data-y="${y}" class="${y === d.year ? "on" : ""}">${y}</button>`).join("");
  const forecast = d.forecast
    ? (d.forecast.low === d.forecast.high
      ? `${fmt(d.forecast.low, 0, " kWh")}<div class="l">Ett tidigare år, så det finns inget spann än.</div>`
      : `${fmt(d.forecast.low, 0, "")}–${fmt(d.forecast.high, 0, " kWh")}`)
    : "–";
  const cell = (v) => v == null ? "–" : fmt(v, 0, "");
  const money = (cost) => {
    if (!cost) return "";
    const bits = [];
    if (cost.bought_kwh != null) bits.push(fmt(cost.bought_kwh, 1, " köpt"));
    if (cost.cost_kr != null) bits.push(fmt(cost.cost_kr, 2, " " + moneyUnit()));
    return bits.length ? `<div class="note">${bits.join(" · ")}</div>` : "";
  };
  const partCell = (kwh, cost) => (kwh == null && !money(cost)) ? "–" : `${cell(kwh)}${money(cost)}`;
  const partLabel = (kwh, cost) => {
    if (kwh == null) return "–";
    return fmt(kwh, 0, " kWh") + (cost && cost.cost_kr != null ? " · " + fmt(cost.cost_kr, 2, " " + moneyUnit()) : "");
  };
  const parts = d.parts || {};
  const costs = parts.costs || {};
  const showHot = (d.months || []).some((m) => m.hot_water_kwh != null) || parts.hot_water_kwh != null;
  // Inget spabad i huset: dölj raden och kolumnen, men visa dem om det ändå finns spabadsdata (inskriven eller uppmätt).
  const showSpa = d.has_spa !== false || (parts.spa_kwh || 0) > 0 || (d.months || []).some((m) => (m.spa_kwh || 0) > 0);
  const rows = [...(d.months || [])].sort((a, b) => b.month - a.month).map((m) => {
    const c = m.costs || {};
    return `<tr>
    <td class="month">${_MONTHS[m.month - 1]}</td><td data-label="Använt">${cell(m.used_kwh)}</td><td data-label="Köpt">${cell(m.bought_kwh)}</td>
    <td data-label="Elbil">${partCell(m.ev_kwh, c.ev)}</td><td data-label="Värmepump">${partCell(m.pump_kwh, c.pump)}</td>${showHot ? `<td data-label="Varmvatten">${partCell(m.hot_water_kwh, c.hot_water)}</td>` : ""}
    ${showSpa ? `<td data-label="Spabad">${partCell(m.spa_kwh, c.spa)}</td>` : ""}<td data-label="Övrigt">${partCell(m.other_kwh, c.other)}</td><td data-label="Källa">${m.source ? _YEAR_SOURCE[m.source] || "" : "–"}</td></tr>`;
  }).join("");
  const partKeys = ["ev_kwh", "pump_kwh", "other_kwh"].concat(showSpa ? ["spa_kwh"] : []).concat(showHot ? ["hot_water_kwh"] : []);
  const partSum = partKeys.reduce((s, k) => s + (parts[k] || 0), 0) || 1;
  const winterMark = (m) => m.source === "entered" ? " inskriven" : m.source === "mixed" ? " båda" : "";
  const winter = (d.winters || []).map((w) => `<div class="note">${esc(w.label)}: ${w.months.map((m) => `${_MONTHS[m.month - 1]} ${cell(m.used_kwh)}${winterMark(m)}`).join(" · ")}</div>`).join("");
  const written = d.history_months ? ` ${d.history_months} månader är inskrivna.` : "";
  const form = d.owner ? `<details style="margin-top:12px"><summary>Läs in månader från fakturorna</summary>
      <div class="note" style="margin-top:8px">Ladda ner mallen och fyll i en rad per månad från nätbolagets och elhandlarens fakturor. Det är för tiden innan EnergyWizard mätte, eller för att rätta en månad. Ett ifyllt fält går före mätningen. En tom cell lämnar mätningen orörd och blir inte noll. Du kan också klistra in raderna direkt nedan.</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;align-items:center"><button class="icobtn" id="yuhtemplate" type="button">⬇️ Ladda ner mall</button>
        <input type="file" id="yuhfile" accept=".csv,.txt,text/csv,text/plain"></div>
      <textarea id="yuhcsv" rows="6" style="width:100%;margin-top:8px;font-family:monospace;font-size:.8rem" placeholder="manad;anvant_kwh;kopt_kwh;elbil_kwh;varmepump_kwh;varmvatten_kwh;spabad_kwh;ovrigt_kwh"></textarea>
      <div class="note" id="yuhmsg" style="margin-top:6px"></div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px"><button class="icobtn" id="yuhcheck" type="button">Kontrollera</button><button class="icobtn" id="yuhload" type="button">Läs in</button>
        <label style="display:flex;gap:6px;align-items:center;font-size:.85rem"><input type="checkbox" id="yuhreplace"> Ersätt alla tidigare inskrivna månader</label></div></details>` : "";
  return `<div class="card" style="margin-bottom:16px">
    <h2>📅 <span>Årets förbrukning</span></h2>
    <div class="seg" id="yearpick" style="margin:8px 0">${buttons}</div>
    <div class="grid">
      ${statTile("Hittills", fmt(d.used_kwh, 0, " kWh"), "använd el")}
      ${statTile("Köpt", fmt(d.bought_kwh, 0, " kWh"))}
      ${statTile("Prognos för hela året", forecast, d.forecast ? "uppskattning" : "")}
    </div>
    <div class="note" style="margin-top:8px">En månad utan uppgift är tom, inte noll. Uppmätt kommer från EnergyWizard. Inskriven kommer från fakturorna och går före mätningen i de fält som är ifyllda. Båda betyder att månaden har både mätning och inskrivna tal. Prognosen är en uppskattning: den jämför årets färdiga månader med samma månader tidigare år och visar lägsta och högsta. Köpt el och kostnad per del följer priset de minuterna EnergyWizard mätte. Saknas priset är kostnaden tom. Varmvatten med egen mätare tas ur övrigt.<span>${written}</span></div>
    <div style="margin-top:10px">
      ${barRow("🚗 Elbil", (parts.ev_kwh || 0) / partSum * 100, partLabel(parts.ev_kwh, costs.ev))}
      ${barRow("♨️ Värmepump", (parts.pump_kwh || 0) / partSum * 100, partLabel(parts.pump_kwh, costs.pump))}
      ${showHot ? barRow("🚿 Varmvatten", (parts.hot_water_kwh || 0) / partSum * 100, partLabel(parts.hot_water_kwh, costs.hot_water)) : ""}
      ${showSpa ? barRow("🛁 Spabad", (parts.spa_kwh || 0) / partSum * 100, partLabel(parts.spa_kwh, costs.spa)) : ""}
      ${barRow("❓ Övrigt", (parts.other_kwh || 0) / partSum * 100, partLabel(parts.other_kwh, costs.other))}
    </div>
    <table class="datatable yeartable">
      <thead><tr><th></th><th>Använt</th><th>Köpt</th><th>Elbil</th><th>Värmepump</th>${showHot ? "<th>Varmvatten</th>" : ""}${showSpa ? "<th>Spabad</th>" : ""}<th>Övrigt</th><th>Källa</th></tr></thead>
      <tbody>${rows}</tbody></table>
    ${form}
    <h2 style="margin-top:14px">Vinter, november till mars</h2>
    ${winter || `<div class="note">Ingen vinter är loggad än.</div>`}
  </div>`;
}
async function mountYearUse(year) {
  const slot = document.getElementById("yearuse");
  if (!slot) return;
  let d;
  try { d = await api("api/consumption-year" + (year ? "?year=" + year : "")); } catch (e) { slot.innerHTML = `<div class="note">${esc(userErr(e))}</div>`; return; }
  if (!d || !d.ok) { slot.innerHTML = `<div class="note">Kunde inte läsa årets förbrukning.</div>`; return; }
  slot.innerHTML = yearUseHtml(d);
  slot.querySelectorAll("#yearpick button").forEach((b) => { b.onclick = () => mountYearUse(b.dataset.y); });
  const csvBox = slot.querySelector("#yuhcsv");
  if (!csvBox) return;
  const msg = slot.querySelector("#yuhmsg");
  const send = async (preview) => {
    const csv = csvBox.value;
    if (!csv.trim()) { msg.textContent = "Välj en fil eller klistra in raderna först."; return; }
    try {
      const r = await postJSON("api/consumption-year/history", { csv, preview, replace: slot.querySelector("#yuhreplace").checked });
      const errs = (r.errors || []).slice(0, 5).join(" · ");
      const text = (preview ? `${r.rows} månader kan läsas in${r.first ? ` (${r.first} till ${r.last})` : ""}.` : `Läste in ${r.rows} månader.`) + (errs ? " " + errs : "");
      msg.textContent = text;
      if (!preview) { toast(text); mountYearUse(d.year); }
    } catch (e) { msg.textContent = userErr(e); }
  };
  slot.querySelector("#yuhcheck").onclick = () => send(true);
  slot.querySelector("#yuhload").onclick = () => {
    if (slot.querySelector("#yuhreplace").checked &&
        !confirm("Ersätt är valt: inskrivna månader i filen skriver över befintliga inskrivna värden för samma månader. Fortsätta?")) return;
    send(false);
  };
  slot.querySelector("#yuhfile").onchange = (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    const rd = new FileReader();
    rd.onload = () => { csvBox.value = String(rd.result); send(true); };
    rd.readAsText(f);
  };
  slot.querySelector("#yuhtemplate").onclick = () => {
    const columns = d.csv_columns || ["manad", "anvant_kwh", "kopt_kwh", "elbil_kwh", "varmepump_kwh", "varmvatten_kwh", "spabad_kwh", "ovrigt_kwh"];
    const blob = new Blob(["\ufeff" + columns.join(";") + "\n2024-01;1820,5;1640;210;980;140;0;490\n"], { type: "text/csv" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "arsforbrukning_manader.csv"; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
}
async function renderElforbrukning() {
  const d = await loadPage("api/consumption", (d) => {
    const b = d.breakdown;
    const maxW = b ? Math.max(b.total_w || 0, 1) : 1;
    const fuse = d.fuse_size_a || null;   // okänd säkring gissas aldrig till 25 A
    // #765: house_consumption_w är husets TOTALA effekt (sol + nät − batteri, som översiktens flöde),
    // avg_w_tot är värmepumpens el (uppmätt eller schablon). Förut stod pumpen under "Just nu" och
    // totalen under "Hus (bas)", så en vilande pump såg ut som ett hus som drog 0,00 kW.
    return `
    <div class="grid" style="margin-bottom:16px">
      ${statTile("⚡ Hus totalt just nu", fmt(d.house_consumption_w != null ? d.house_consumption_w / 1000 : null, 2, " kW"), "nät + sol − batteri")}
      ${d.has_heat === false ? "" : statTile("♨️ Värmepump nu", fmt((d.pump_power_w ?? d.avg_w_tot) != null ? (d.pump_power_w ?? d.avg_w_tot) / 1000 : null, 2, " kW"))}
      ${statTile("📐 Prognos baslast", fmt(d.predicted_base_load_kw, 2, " kW"))}
      ${statTile("🛡️ Effektvakt", d.peak_shaving_active ? badge("warn", "griper in") : badge("on", "normal läge"))}
    </div>
    <div class="card" style="margin-bottom:16px">
      <h2>🔌 Faser <span class="muted" style="font-weight:400;font-size:.8em">(${fuse ? `huvudsäkring ${fmt(fuse, 0, " A")}, full stapel = 150 %` : "huvudsäkringens storlek är inte vald än"})</span></h2>
      ${["l1", "l2", "l3"].map((ph) => phaseBar(ph.toUpperCase(), d["phase_a_" + ph] ?? d["avg_w_" + ph], fuse || Math.max(d["phase_a_" + ph] ?? d["avg_w_" + ph] ?? 1, 1))).join("")}
    </div>
    <div id="yearuse"></div>
    ${b ? `<div class="card">
      <h2>📦 Vad drar strömmen</h2>
      ${b.ts ? `<div class="note" style="margin-bottom:6px">Uppmätt <span data-noi18n>${esc(String(b.ts).slice(0, 16).replace("T", " "))}</span> - äldre värden är inte "just nu".</div>` : ""}
      ${d.has_ev === false ? "" : barRow("🚗 Elbil", b.ev_w / maxW * 100, fmt(b.ev_w, 0, " W"))}
      ${d.has_heat === false ? "" : barRow("♨️ Värmepump", b.pump_w / maxW * 100, fmt(b.pump_w, 0, " W"))}
      ${d.has_spa === false ? "" : barRow("🛁 Spabad", b.spa_w / maxW * 100, fmt(b.spa_w, 0, " W"))}
      ${(b.extra || []).map((x) => barRow("🔌 " + esc(x.name), x.w / maxW * 100, fmt(x.w, 0, " W"))).join("")}
      ${barRow("❓ Oförklarat", b.unexplained_w / maxW * 100, fmt(b.unexplained_w, 0, " W"))}
      ${barRow("Σ Totalt", 100, fmt(b.total_w, 0, " W"))}
    </div>` : `<div class="note">Ingen uppdelning loggad än.</div>`}
    <div class="card" style="margin-top:16px">
      <h2>🛡️ Effektvakt (peak shaving)</h2>
      <div class="togglerow"><span>Effektvakt på</span><label class="switch"><input type="checkbox" id="peakenabled" ${d.peak_shaving_enabled ? "checked" : ""}><span class="slider"></span></label></div>
      <div class="numfield${d.peak_shaving_enabled ? "" : " row-disabled"}" style="margin-top:8px" id="peaklimitrow">Gräns: <input type="number" id="peaklimit" step="0.5" min="1" value="${esc(d.power_limit_kw != null ? d.power_limit_kw : "")}"> kW <button class="icobtn" id="peaklimitbtn">Spara</button></div>
    </div>
    <div id="captariffslot"></div>`;
  });
  if (d) {
    mountYearUse();
    document.getElementById("peakenabled").onchange = (e) => toggleAction(e.target, () => postAction("api/settings-action", { key: "peak_shaving_enabled", value: e.target.checked }).then(renderElforbrukning));
    const btn = document.getElementById("peaklimitbtn");
    if (btn) btn.onclick = () => postAction("api/settings-action", { key: "power_limit_kw", value: parseFloat(document.getElementById("peaklimit").value) }).then(renderElforbrukning);
    mountCapacityTariff("captariffslot");
  }
}

async function renderSpabad() {
  const d = await loadPage("api/spa", (d) => `
    <div class="grid" style="margin-bottom:16px">
      ${statTile("🛁 Temperatur", fmt(d.temp, 1, "°C"))}
      ${statTile("🎯 Mål", fmt(d.target, 1, "°C"))}
      ${statTile("🔥 Värmare", d.heater_running == null ? badge("off", "okänt") : d.heater_running ? badge("on", "värmer") : badge("off", "av"))}
      ${statTile("⚡ Effekt", fmt(d.power_w, 0, " W"))}
    </div>
    <div class="card" style="margin-bottom:16px">
      <h2>🎛️ Styrning</h2>
      <div class="togglerow"><span>Tvångsvärme (värm nu, oavsett pris)</span><label class="switch"><input type="checkbox" id="spaforce" ${d.force_heat ? "checked" : ""}><span class="slider"></span></label></div>
      ${d.force_heat ? `<div class="note" style="margin:6px 0">Tvångsvärme på${d.force_temp ? ` · tillfällig ${fmt(d.force_temp, 1, "°C")}` : ""}${d.force_until ? ` · slutar ${new Date(d.force_until * 1000).toLocaleString([], {hour: "2-digit", minute: "2-digit", day: "numeric", month: "numeric"})}` : ""} – sedan Auto.</div>` : ""}
      <div class="numfield" style="margin:8px 0;flex-wrap:wrap;gap:10px">
        <label>Tillfällig temperatur <input type="number" id="spaforcetemp" step="0.5" min="20" max="${esc(Math.min(40, d.max_temp ?? 40))}" value="${esc(d.force_temp ?? d.target ?? 38)}"> °C</label>
        <label>Slutar <input type="datetime-local" id="spaforceuntil" value="${esc(d.force_until ? new Date(d.force_until * 1000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16) : new Date(Date.now() + 2 * 3600000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16))}"></label>
        <button class="icobtn" id="spaforcego">Slå på tvångsvärme</button>
        ${d.force_heat ? `<button class="icobtn" id="spaforceoff">Avbryt tvångsvärme</button>` : ""}
      </div>
      <div class="note">Högst ${fmt(Math.min(40, d.max_temp ?? 40), 1, "°C")} – badets max. När tiden gått ut följer badet sitt schema igen.</div>
      <div class="togglerow"><span>Eco-läge (håll nere temperaturen)</span><label class="switch"><input type="checkbox" id="spaeco" ${d.eco ? "checked" : ""}><span class="slider"></span></label></div>
      <button class="icobtn" id="spaautobtn" style="margin-top:10px">Auto (följ schemat)</button>
    </div>
    <div class="grid" style="margin-bottom:16px">
      <div class="card">
        <h2>🌡️ Temperaturer</h2>
        <div class="note">Som värmepumpens: vad motorn håller badet på i de olika lägena.</div>
        <div class="numfield" style="margin-top:10px;flex-wrap:wrap;gap:10px">
          <label>Normal <input type="number" id="spanormal" step="0.5" min="10" max="40" value="${esc(d.normal_temp ?? 34)}"> °C</label>
          <label>Max (minuspris/sol) <input type="number" id="spamax" step="0.5" min="30" max="40" value="${esc(d.max_temp ?? 40)}"> °C</label>
          <label>Eco-golv <input type="number" id="spalow" step="0.5" min="10" max="30" value="${esc(d.low_temp ?? 15)}"> °C</label>
        </div>
        <div class="note" style="margin-top:6px">Max är aldrig över 40 °C - motorns säkerhetsgräns.</div>
        <button class="icobtn" id="spatempsave" style="margin-top:10px">Spara temperaturer</button>
      </div>
      <div class="card">
        <h2>⏰ Klart till</h2>
        <div class="note">${d.ready_enabled && d.ready_at ? `Aktivt: ${d.ready_at.replace("T", " ")} · ${fmt(d.ready_temp, 1, "°C")}. Motorn värmer på de billigaste timmarna fram till dess.` : "Av - badet följer sitt vanliga läge."}</div>
        <div class="numfield" style="margin-top:10px;flex-wrap:wrap;gap:10px">
          <input type="date" id="spareadyd" value="${esc((d.ready_at || "").slice(0, 10))}">
          <input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="hhmm" id="spareadyt" value="${esc((d.ready_at || "").slice(11, 16))}" style="width:5.6em;text-align:center">
          <input type="number" id="spareadytemp" step="0.5" min="20" max="40" value="${esc(d.ready_temp ?? 38)}"> °C
        </div>
        <div style="display:flex;gap:8px;margin-top:10px"><button class="icobtn" id="spareadysave">Spara</button>${d.ready_enabled ? `<button class="icobtn" id="spareadyoff">Stäng av</button>` : ""}</div>
      </div>
    </div>
    <div class="card" style="margin-bottom:16px"><h2>🗓️ Badtider</h2>
      <div class="seg" id="bathmode" style="margin-bottom:8px"><button data-m="nobath" class="${d.bath_mode === "nobath" ? "on" : ""}">Tider vi inte badar</button><button data-m="bath" class="${d.bath_mode !== "nobath" ? "on" : ""}">Tider vi badar</button></div>
      <div class="note">Tider vi inte badar: då får badet svalna, och det värms på de billigaste timmarna så att det är varmt när tiden tar slut. Hur långt det sjunker räknas fram ur hur fort just ert bad svalnar och värms. Tiden får gå över midnatt, t.ex. 22:00–16:00.</div>
      <div class="note">Tider vi badar: utanför dem får badet svalna och värms upp i tid före nästa badtid. Inga påslagna dagar = badet hålls varmt som idag.</div>
      <div style="display:grid;gap:6px;margin-top:10px">${(d.bath_windows || []).map((w, i) => `<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <label style="display:flex;align-items:center;gap:8px;width:118px"><input type="checkbox" class="bathon" data-i="${i}"${w.on ? " checked" : ""}> ${["Måndag", "Tisdag", "Onsdag", "Torsdag", "Fredag", "Lördag", "Söndag"][i]}</label>
        <input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="bathfrom hhmm" data-i="${i}" value="${esc(w.from)}" style="width:5.6em;text-align:center"> – <input type="text" inputmode="numeric" maxlength="5" placeholder="TT:MM" autocomplete="off" class="bathto hhmm" data-i="${i}" value="${esc(w.to)}" style="width:5.6em;text-align:center">
        <span class="note bathnext" data-i="${i}"${w.to <= w.from ? "" : " hidden"}>→ nästa dag</span></div>`).join("")}</div>
      <div class="note" style="margin-top:6px">Varje rad räknas från sin dag. Slutar tiden före starttiden gäller den till nästa dag: torsdag 22:00–15:00 = torsdag kväll till fredag 15:00.</div>
      <button class="icobtn" id="bathsave" style="margin-top:10px">Spara</button></div>
    <div class="card" style="margin-bottom:16px"><h2>📈 Senaste dygnet</h2><div class="note">Temperatur mot mål. Skuggat = värmaren gick.</div><div id="spachart" style="height:240px;margin-top:10px"></div></div>
    ${d.signal_pct != null || d.rf_channel != null ? `<div class="card"><h2>📡 Trådlös anslutning</h2><div class="note">Signal: ${fmt(d.signal_pct, 0, "%")} · Kanal: ${d.rf_channel != null ? d.rf_channel : "–"}</div></div>` : ""}`);
  if (d) {
    document.querySelectorAll(".bathfrom, .bathto").forEach((x) => x.onchange = () => { const i = x.dataset.i;
      const f = document.querySelector(`.bathfrom[data-i="${i}"]`).value, t = document.querySelector(`.bathto[data-i="${i}"]`).value;
      document.querySelector(`.bathnext[data-i="${i}"]`).hidden = !(t <= f); });
    document.querySelectorAll("#bathmode button").forEach((b) => b.onclick = () => document.querySelectorAll("#bathmode button").forEach((x) => x.classList.toggle("on", x === b)));
    document.getElementById("bathsave").onclick = async () => {
      const q = (cls, i) => document.querySelector(`.${cls}[data-i="${i}"]`);
      const windows = [0, 1, 2, 3, 4, 5, 6].map((i) => ({ on: q("bathon", i).checked, from: q("bathfrom", i).value, to: q("bathto", i).value }));
      const mode = (document.querySelector("#bathmode button.on") || {}).dataset?.m || "bath";
      try { const j = await postJSON("api/spa-bath", { windows, mode }); toast(j.message || "Sparat"); } catch (e) { toast(userErr(e)); }
    };
    document.getElementById("spatempsave").onclick = async () => {
      for (const [id, key] of [["spanormal", "spa_normal_temp"], ["spamax", "spa_max_temp"], ["spalow", "spa_low_temp"]]) {
        const v = parseFloat(document.getElementById(id).value);
        if (!isNaN(v)) await postAction("api/settings-action", { key, value: v });
      }
      renderSpabad();
    };
    document.getElementById("spareadysave").onclick = () => {
      const dd = document.getElementById("spareadyd").value, tt = normTid(document.getElementById("spareadyt").value);
      if (!dd || !tt) return;
      const when = `${dd}T${tt}`;
      postAction("api/home-action/spa_ready", { when, temp: parseFloat(document.getElementById("spareadytemp").value) }).then(renderSpabad);
    };
    const off = document.getElementById("spareadyoff");
    if (off) off.onclick = () => postAction("api/home-action/spa_ready", { off: true }).then(renderSpabad);
    if (d.history && d.history.length) {
      const el = document.getElementById("spachart"), chart = echarts.init(el, null, { renderer: "svg" }), mut = "#93a0b8";
      chart.setOption({
        grid: { left: 46, right: 16, top: 24, bottom: 30 }, legend: { top: 0, textStyle: { color: mut } }, tooltip: { trigger: "axis" },
        xAxis: { type: "category", data: d.history.map((h) => h.t.slice(11, 16)), axisLabel: { color: mut, interval: 2 } },
        yAxis: { type: "value", scale: true, name: "°C", axisLabel: { color: mut }, splitLine: { lineStyle: { color: "rgba(148,163,184,.12)" } } },
        series: [
          { name: "Temperatur", type: "line", color: "#a78bfa", data: d.history.map((h) => h.temp), symbol: "none", smooth: true, lineStyle: { color: "#a78bfa", width: 2.5 },
            markArea: { silent: true, itemStyle: { color: "rgba(167,139,250,.12)" }, data: d.history.map((h, i) => h.heating > 0.2 ? [{ xAxis: i }, { xAxis: Math.min(i + 1, d.history.length - 1) }] : null).filter(Boolean) } },
          { name: "Mål", type: "line", color: "#93a0b8", step: "middle", data: d.history.map((h) => h.target), symbol: "none", lineStyle: { color: mut, type: "dashed" } },
        ],
      });
      new ResizeObserver(() => chart.resize()).observe(el);
    }
    document.getElementById("spaforce").onchange = (e) => toggleAction(e.target, () => postAction("api/home-action/spa_heat", e.target.checked
      ? { value: true, temp: parseFloat(document.getElementById("spaforcetemp").value),
          until: Math.floor(new Date(document.getElementById("spaforceuntil").value).getTime() / 1000) }
      : { value: false })).then(renderSpabad);
    document.getElementById("spaforcego").onclick = () => postAction("api/home-action/spa_heat",
      { value: true, temp: parseFloat(document.getElementById("spaforcetemp").value),
        until: Math.floor(new Date(document.getElementById("spaforceuntil").value).getTime() / 1000) }).then(renderSpabad);
    const foff = document.getElementById("spaforceoff");
    if (foff) foff.onclick = () => postAction("api/home-action/spa_heat", { value: false }).then(renderSpabad);
    document.getElementById("spaeco").onchange = (e) => toggleAction(e.target, () => postAction("api/home-action/spa_eco", { value: e.target.checked }));
    document.getElementById("spaautobtn").onclick = () => postAction("api/home-action/spa_auto", {}).then(renderSpabad);
  }
}

function temperaturesHtml(d) {
  const rooms = d.rooms && d.rooms.length
    ? d.rooms.map(r => barRow(esc(r.name), (r.temp + 10) * 3, fmt(r.temp, 1, "°C"))).join("")
    : `<div class="note">Inga rumsgivare hittade.</div>`;
  return `<div id="temps" style="margin-top:16px">
    <div class="grid" style="margin-bottom:16px">
      ${statTile("🏠 Inne", fmt(d.indoor_temp, 1, "°C"), d.indoor_humidity != null ? "💧 " + d.indoor_humidity.toFixed(0) + "%" : "")}
      ${statTile("🌳 Ute", fmt(d.outdoor_temp, 1, "°C"))}
      ${d.vent_supply_temp != null ? statTile("🌬️ Ventilation in", fmt(d.vent_supply_temp, 1, "°C")) : ""}
      ${d.vent_exhaust_temp != null ? statTile("🌬️ Ventilation ut", fmt(d.vent_exhaust_temp, 1, "°C")) : ""}
    </div>
    <div class="card"><h2>🌡️ Rum</h2>${rooms}</div>
  </div>`;
}

async function renderTemperaturer() {
  await loadPage("api/temperatures", temperaturesHtml);
}

async function mountTemperaturesOnPump() {
  const folded = PAGES.some((p) => p.id === "temperaturer" && p.fold === "varmepump");
  const main = document.getElementById("main");
  if (folded && currentPage === "varmepump" && main && !document.getElementById("temps")) {
    main.insertAdjacentHTML("beforeend", `<div id="temps"></div>`);
    let d;
    try { d = await api("api/temperatures"); } catch (e) { d = null; }
    const slot = document.getElementById("temps");
    if (!slot || currentPage !== "varmepump") return;
    if (d && d.ok) slot.outerHTML = temperaturesHtml(d);
    else slot.remove();
  }
  if (currentPage === "varmepump") scrollPending();
}

async function renderPrognos() {
  const d = await loadPage("api/forecast", (d) => `
    <div class="card" style="margin-bottom:16px"><h2>📅 Elpris kommande timmar</h2><div id="forecastpricechart" style="height:220px;margin-top:10px"></div></div>
    <div class="card"><h2>🌤️ Väderprognos</h2><div id="forecastweatherchart" style="height:220px;margin-top:10px"></div>
      <div class="note" style="margin-top:8px">Regnrisk/åskrisk anges i procent, molnighet i procent av himlen.</div></div>`);
  if (d) {
    if (d.prices.length) lineChart("forecastpricechart", d.prices, { step: "end", unit: moneyUnit() + "/kWh", decimals: 2 });
    if (d.weather.length) lineChart("forecastweatherchart", d.weather, { yKey: "temp", unit: "°C", decimals: 1, color: "#fbbf24", areaColor: "rgba(251,191,36,.15)" });
  }
}

// ---------- Historik (inspirerat av FTW:s History-vy, egen implementation) ----------
// Summor Idag/7 dagar/30 dagar + effekt över tid + senaste värden (smartbox/energy_history.py).
let histPeriod = "today", histRange = "24h";
try { histPeriod = localStorage.getItem("ew_hist_period") || "today"; histRange = localStorage.getItem("ew_hist_range") || "24h"; } catch (e) { /* privat läge */ }
const HIST_COL = { grid: "#0F4C81", solar: "#D97706", battery: "#1D6FB8", house: "#52697D" };

function kwhTile(label, v, sub, color) {
  return `<div class="stat" style="border-left-color:${color}"><div class="l" style="text-transform:none;font-size:.85rem">${label}</div><div class="v">${fmt(v, v != null && v >= 100 ? 0 : 1, "")} <span style="font-size:.9rem;font-weight:600;color:var(--mut)">kWh</span></div><div class="l" style="text-transform:none">${sub}</div></div>`;
}
function fmtW(w) { return effekt(w); }

function historyHtml(d) {
  const t = (d.totals || {})[histPeriod];
  const seg = (id, cur, opts) => `<div class="seg" id="${id}">${opts.map(([k, l]) => `<button data-v="${k}" class="${k === cur ? "on" : ""}">${l}</button>`).join("")}</div>`;
  const tiles = t ? [
    kwhTile("Förbrukat hemma", t.used_kwh, "allt huset drog", HIST_COL.house),
    t.solar_kwh != null ? kwhTile("Solel", t.solar_kwh, "vad panelerna gav", HIST_COL.solar) : "",
    kwhTile("Köpt", t.bought_kwh, "från elnätet", HIST_COL.grid),
    kwhTile("Sålt", t.sold_kwh, "ut på elnätet", HIST_COL.grid),
    t.battery_in_kwh != null ? kwhTile("Batteri", t.battery_in_kwh, `in · ${fmt(t.battery_out_kwh, 1, "")} kWh ut`, HIST_COL.battery) : "",
  ].join("") : `<div class="note">Ingen mätdata för perioden än.</div>`;
  const L = d.latest || {};
  const latest = [["Nät", HIST_COL.grid, L.grid_w == null ? "–" : fmtW(Math.abs(L.grid_w)), L.grid_w == null ? "" : L.grid_w < -50 ? "säljer" : "köper"],
    ["Sol", HIST_COL.solar, fmtW(L.solar_w), "producerar"],
    ...(L.battery_w != null ? [["Batteri", HIST_COL.battery, fmtW(Math.abs(L.battery_w)), Math.abs(L.battery_w) < 30 ? "vilar" : L.battery_w > 0 ? "laddar" : "laddar ur"]] : []),
    ["Hus", HIST_COL.house, fmtW(L.house_w), "använder"]]
    .map(([n, c, v, s]) => `<div style="border-left:3px solid ${c};padding-left:10px"><div class="note" style="text-transform:uppercase;letter-spacing:.04em;font-size:.72rem">${n}</div><div style="font-size:1.25rem;font-weight:800">${v}</div><div class="note" style="font-size:.72rem;text-transform:uppercase">${s}</div></div>`).join("");
  return `
    <div class="card" style="margin-bottom:16px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap"><h2 style="margin:0">⚡ Energi</h2>${seg("histperiod", histPeriod, [["today", "Idag"], ["yesterday", "Igår"], ["7d", "7 dagar"], ["30d", "30 dagar"]])}</div>
      <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr));margin-top:12px">${tiles}</div>
      ${t && t.summary ? `<div class="note" style="margin-top:10px">${esc(t.summary)}</div>` : ""}
    </div>
    <div class="card" style="margin-bottom:16px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap"><h2 style="margin:0">📈 Effekt över tid</h2>${seg("histrange", histRange, [["24h", "24 h"], ["7d", "7 d"], ["30d", "30 d"], ["1y", "1 år"]])}</div>
      <div id="histchart" style="height:300px;margin-top:10px"></div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:12px;margin-top:12px">${latest}</div>
      <div class="note" style="margin-top:8px">Uppåt = in i huset (köpt), nedåt = ut (sålt, solproduktion). Senast mätt ${L.ts ? new Date(L.ts).toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE"), { hour: "2-digit", minute: "2-digit" }) : "–"}.</div>
    </div>`;
}

function historyChart(sr) {
  const el = document.getElementById("histchart");
  if (!el || !sr || !(sr.t || []).length) return;
  const chart = echarts.init(el, null, { renderer: "svg" });
  const fmtT = sr.range === "24h" ? (x) => x.slice(11, 16) : sr.range === "1y" ? (x) => x.slice(5, 10) : (x) => `${x.slice(8, 10)}/${x.slice(5, 7)} ${x.slice(11, 13)}`;
  const line = (name, data, color) => ({ name, type: "line", data, symbol: "none", connectNulls: false, lineStyle: { width: 2, color }, itemStyle: { color } });
  const series = [line("Nät", sr.grid_kw, HIST_COL.grid),
    line("Sol", (sr.solar_kw || []).map((v) => (v == null ? null : -v)), HIST_COL.solar),
    line("Hus", sr.house_kw, HIST_COL.house)];
  if ((sr.battery_kw || []).some((v) => v != null)) series.push(line("Batteri", sr.battery_kw, HIST_COL.battery));
  chart.setOption({
    grid: { left: 52, right: 16, top: 30, bottom: 36 },
    legend: { top: 0, textStyle: { color: "#93a0b8" } },
    tooltip: { trigger: "axis", valueFormatter: (v) => (v == null ? "–" : fmt(v, 2, " kW")) },
    xAxis: { type: "category", data: sr.t.map(fmtT), axisLabel: { color: "#93a0b8" }, axisLine: { lineStyle: { color: "#93a0b8" } } },
    yAxis: { type: "value", name: "kW", nameTextStyle: { color: "#93a0b8" }, axisLabel: { color: "#93a0b8" }, splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } },
    series,
  });
  new ResizeObserver(() => chart.resize()).observe(el);
}

// ---------- Månadsrapporter (#954 Kvittot): fryst arkiv, en rapport per månad ----------
let mrOpenMonth = null;
function mrKr(v) { return v == null ? "okänt" : `${Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}`; }
function mrScenarioRow(s, label, maxNet) {
  if (!s) return `<div style="margin:8px 0"><b>${label}</b><div class="note">Uteblir för den här månaden (se texten nedan).</div></div>`;
  const w = maxNet > 0 ? Math.max(2, Math.min(100, 100 * s.net_kr / maxNet)) : 2;
  const unc = s.uncertainty_kr ? ` ±${Math.round(s.uncertainty_kr).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()}` : "";
  const avg = s.avg_kr_per_kwh == null ? "–" : fmt(s.avg_kr_per_kwh, 3, "");
  return `<div style="margin:8px 0">
    <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap"><span><b>${label}</b></span>
    <span><b>${mrKr(s.net_kr)}</b>${unc} · snitt ${avg} ${moneyUnit()}/kWh · besparing ${mrKr(s.saved_vs_uncontrolled_kr)}</span></div>
    <div style="height:10px;border-radius:5px;background:var(--line);margin-top:4px"><div style="height:10px;border-radius:5px;width:${w}%;background:var(--acc)"></div></div>
  </div>`;
}
function mrReportHtml(rep, email, mailConfigured) {
  const sc = rep.scenarios || {};
  const maxNet = Math.max(...["a", "b", "c"].map((k) => (sc[k] ? sc[k].net_kr : 0)), 1);
  const gr = rep.grid_rewards_unknown
    ? `<div style="display:flex;justify-content:space-between"><span>Grid Rewards-ersättning</span><b>okänd</b></div>
       <div class="note">Ingen bekräftad avläsning är bokförd för månaden. Ersättning gissas aldrig.</div>`
    : `<div style="display:flex;justify-content:space-between"><span>Grid Rewards-ersättning</span><b>${mrKr(rep.grid_rewards_kr)}</b></div>`;
  const support = rep.support_status === "na"
    ? `<div style="display:flex;justify-content:space-between"><span>Elstöd</span><span>gäller inte för månaden</span></div>`
    : rep.support_kr == null
      ? `<div style="display:flex;justify-content:space-between"><span>Elstöd</span><b>okänt ännu</b></div>`
      : `<div style="display:flex;justify-content:space-between"><span>Elstöd (uppskattat, separat)</span><b>${mrKr(rep.support_kr)}</b></div>`;
  return `
  <div style="border-top:1px solid var(--line);margin-top:12px;padding-top:12px">
    <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px">
      <h3 style="margin:0;text-transform:capitalize">${esc(rep.label)}</h3>
      <span class="note">${rep.counted_days} av ${rep.days_in_month} dygn räknade · fryst rapport</span></div>
    <div style="font-size:1.6rem;font-weight:800;margin-top:8px">${mrKr(rep.total_kr)} <span style="font-size:.95rem;font-weight:600">total nytta</span></div>
    <div style="margin-top:8px;display:grid;gap:4px">
      <div style="display:flex;justify-content:space-between"><span>EnergyWizard styrning</span><b>${rep.steering_suspect ? `${mrKr(rep.steering_suspect.low_kr)}–${mrKr(rep.steering_suspect.high_kr)}` : mrKr(rep.steering_kr)}</b></div>
      ${rep.steering_suspect ? `<div class="note">Styrningsnyttan är över 0,75 kr per köpt kWh, så köpta kWh kan vara undermätta. Därför visas styrningen som intervall tills mätaren verifierats, inte som en exakt siffra.</div>` : ""}
      <div style="display:flex;justify-content:space-between"><span>Solel</span><b>${mrKr(rep.solar_kr)}</b></div>
      ${gr}${support}
    </div>
    <div style="margin-top:14px"><b>Nettokostnad – lägre är bättre</b>
      <span class="note">snitt = netto / köpta kWh, besparing räknas mot C</span>
      ${mrScenarioRow(sc.a, "A · Faktiskt (mätt)", maxNet)}
      ${mrScenarioRow(sc.b, "B · EnergyWizard hade styrt även bilen (simulerat)", maxNet)}
      ${mrScenarioRow(sc.c, "C · Ingen smart styrning (referens)", maxNet)}
    </div>
    ${rep.verdict ? `<div style="margin-top:8px">${esc(rep.verdict.text)}</div>` : ""}
    <details style="margin-top:10px"><summary>Så räknade vi</summary>
      ${(rep.notes || []).map((n) => `<div class="note" style="margin-top:4px">${esc(n)}</div>`).join("")}
    </details>
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:14px">
      <a class="icobtn" href="api/monthly-reports/${rep.month}/pdf" download>Ladda ner PDF</a>
      <input type="email" id="mremail" placeholder="din@epost.se" value="${esc(email || "")}" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg);min-width:200px">
      <button class="icobtn" id="mrsend">Skicka till min e-post</button>
    </div>
    <div id="mrmsg" class="note" style="margin-top:6px">${mailConfigured ? "" : "Ingen mailtjänst är kopplad ännu: mailet köas och skickas när den finns. PDF:en kan laddas ner direkt."}</div>
  </div>`;
}
async function mrCardHtml() {
  let d;
  try { d = await api("api/monthly-reports"); } catch (e) { return ""; }
  const months = d.reports || [];
  const hashMonth = reportMonthFromHash(location.hash);
  if (hashMonth && !mrOpenMonth) mrOpenMonth = hashMonth;
  if (!mrOpenMonth && months.length) mrOpenMonth = months[0].month;  // Analys A: senaste kvittot utfällt överst
  const list = months.length
    ? months.map((r) => `<button class="icobtn" data-mrmonth="${r.month}" style="text-transform:capitalize;${r.month === mrOpenMonth ? "font-weight:800" : ""}">${esc(r.label)} · ${mrKr(r.total_kr)}</button>`).join(" ")
    : `<div class="note">Ingen månadsrapport ännu. Den första fryses den 2:a efter en hel månad med mätdata, och du får en notis om att den finns här.</div>`;
  const mail = d.mail || {}, delivery = d.delivery || {};
  const mailNote = mail.configured
    ? `Mailtjänst kopplad (${esc(mail.host)}${mail.source === "env" ? ", via miljövariabler" : ""}).${mail.pending ? ` ${mail.pending} köade mail skickas.` : ""}`
    : `Ingen mailtjänst kopplad: rapportmail köas ärligt och skickas när en tjänst finns.${mail.pending ? ` ${mail.pending} mail ligger i kö.` : ""} PDF kan alltid laddas ner.`;
  return `<div class="card" style="margin-bottom:16px" id="mrcard">
    <h2 style="margin-top:0">🧾 Månadsrapporter</h2>
    <div class="note" style="margin-bottom:8px">En fryst rapport per månad – total nytta uppdelad på styrning, solel, Grid Rewards och elstöd. Du kan alltid komma tillbaka till en månad här. <span>${esc(delivery.text || "")}</span></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">${list}</div>
    <div id="mrbody"></div>
    <details style="margin-top:14px"><summary>Mailtjänst för rapporten (SMTP)</summary>
      <div class="note" style="margin:6px 0">${mailNote} Använd din egen mailtjänst; lösenordet sparas lokalt och visas aldrig igen.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <input id="mrsmtphost" placeholder="smtp.exempel.se" value="${esc(mail.host || "")}" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)">
        <input id="mrsmtpport" type="number" placeholder="587" value="${esc(mail.port || 587)}" style="width:80px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)">
        <input id="mrsmtpuser" placeholder="användare" value="${esc(mail.user || "")}" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)">
        <input id="mrsmtppass" type="password" placeholder="${mail.has_password ? "lösenord sparat" : "lösenord"}" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)">
        <input id="mrsmtpfrom" placeholder="från@epost.se" value="${esc(mail.from || "")}" style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)">
        <button class="icobtn" id="mrsmtpsave">Spara mailtjänst</button>
      </div>
      <div id="mrsmtpmsg" class="note" style="margin-top:6px"></div>
    </details>
  </div>`;
}
async function mrWire() {
  const card = document.getElementById("mrcard");
  if (!card) return;
  const open = async (month) => {
    mrOpenMonth = month;
    const next = "#/historik/manadsrapport/" + month;
    if (location.hash !== next) { ignoreHash = next; location.hash = next; }
    const body = document.getElementById("mrbody");
    body.innerHTML = `<div class="note" style="margin-top:10px">Laddar…</div>`;
    try {
      const d = await api("api/monthly-reports/" + month);
      body.innerHTML = mrReportHtml(d.report, d.email, d.mail_configured);
      const btn = document.getElementById("mrsend");
      if (btn) btn.onclick = async () => {
        const msg = document.getElementById("mrmsg");
        try {
          const r = await postJSON(`api/monthly-reports/${month}/email`,
            { email: document.getElementById("mremail").value });
          msg.textContent = r.ok ? "Skickat! Rapporten är på väg till din e-post." : (r.message || "Mailet är köat.");
        } catch (e) { msg.textContent = userErr(e); }
      };
    } catch (e) { body.innerHTML = `<div class="note" style="margin-top:10px">${esc(userErr(e))}</div>`; }
  };
  const smtpBtn = document.getElementById("mrsmtpsave");
  if (smtpBtn) smtpBtn.onclick = async () => {
    const msg = document.getElementById("mrsmtpmsg");
    try {
      const r = await postJSON("api/monthly-reports/mail-settings", {
        host: document.getElementById("mrsmtphost").value,
        port: Number(document.getElementById("mrsmtpport").value || 587),
        user: document.getElementById("mrsmtpuser").value,
        password: document.getElementById("mrsmtppass").value,
        from: document.getElementById("mrsmtpfrom").value });
      msg.textContent = r.mail.configured
        ? `Mailtjänst kopplad.${r.drained && r.drained.sent ? ` ${r.drained.sent} köade mail skickade.` : ""}`
        : "Mailtjänsten är bortkopplad. Rapportmail köas tills en ny kopplas.";
    } catch (e) { msg.textContent = userErr(e); }
  };
  card.querySelectorAll("[data-mrmonth]").forEach((b) => b.onclick = () => open(b.dataset.mrmonth));
  if (mrOpenMonth) open(mrOpenMonth);
}


// ---------- Dolda laster (#1174 + säkra standby-delen av #217) ----------
// Bara läsning ur historiken (smartbox/hidden_loads.py): kliv mot utetemperatur
// och alltid-på-last med årskostnad. Styr ingenting, stänger aldrig av något -
// användaren namnger eller avfärdar, frostskydd varnas det uttryckligen för.
function hiddenLoadsHtml(d) {
  const tr = text => window.I18N ? I18N.tr(text) : text;
  const num = (v, digits) => Number.isFinite(v)
    ? v.toLocaleString((window.I18N && I18N.lang) || ((window.I18N && window.I18N.locale) || "sv-SE"), {maximumFractionDigits: digits}) : "–";
  // Siffror inne i översatta meningar utan tusentalsavgränsare: "1 100" skulle
  // bli två tal i i18n-uppslaget och missa nyckeln.
  const plain = (v, digits) => Number.isFinite(v) ? v.toFixed(digits).replace(".", ",") : "–";
  const money = v => Number.isFinite(v) ? `${plain(v, 0)} ${moneyUnit()}` : null;
  const cov = d.coverage || {};
  const head = `<h2 style="margin-top:0">🔍 ${esc(tr("Dolda laster"))}</h2>`;
  if (!d || d.state === "unavailable")
    return `<div class="card" style="margin-bottom:16px" id="hiddenloadscard">${head}
      <div class="note">${esc(tr("Historiken kunde inte läsas just nu, så inga siffror visas. Försök igen om en stund."))}</div></div>`;
  if (d.state === "no_data" || (!d.step && !d.always_on && !d.always_on_blocked))
    return `<div class="card" style="margin-bottom:16px" id="hiddenloadscard">${head}
      <div class="note">${esc(tr("Inte tillräckligt med historik ännu för att hitta dolda laster. EnergyWizard samlar förbrukning och utetemperatur och visar insikter här när det finns tillräckligt att jämföra - det fungerar även i skuggläge."))}</div>
      <div class="note" style="margin-top:6px">${esc(tr(`Historik hittills: ${cov.days || 0} dygn.`))}</div></div>`;
  const markRow = (key, insight) => insight.dismissed
    ? `<div class="note" style="margin-top:8px">${esc(tr("Avfärdad av dig."))}
        <button class="icobtn" data-hlshow="${key}">${esc(tr("Visa igen"))}</button></div>`
    : `<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">
        <input id="hlname-${key}" maxlength="60" value="${esc(insight.name || "")}"
          placeholder="${esc(tr("Vad är det? Namnge den"))}"
          style="padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg);min-width:200px">
        <button class="icobtn" data-hlsave="${key}">${esc(tr("Spara namn"))}</button>
        <button class="icobtn" data-hldismiss="${key}">${esc(tr("Avfärda"))}</button>
      </div>`;
  let body = "";
  const st = d.step;
  if (st) {
    const signed = (st.threshold_c < 0 ? "-" : "+") + plain(Math.abs(st.threshold_c), 1);
    const cost = money(st.est_money_per_year);
    body += `<div style="border-top:1px solid var(--line);padding-top:10px">
      <div style="font-size:1.05rem"><b>${esc(st.name || tr("Okänd last"))}</b></div>
      <div style="margin-top:4px">${esc(tr(`Något börjar dra ungefär ${plain(st.step_w, 0)} W när det är under ${signed} °C ute. Vet du vad det är?`))}</div>
      <div class="note" style="margin-top:4px">${esc(tr(`Uppskattning: ${plain(st.est_kwh_per_year, 0)} kWh per år${cost ? `, ungefär ${cost} per år` : ""}, räknat med husets verkliga elpris under timmarna under tröskeln och ${cov.span_days || 0} dygns historik. Osäkerhet ungefär ±${plain(st.uncertainty_w, 0)} W.`))}</div>
      <div class="note" style="margin-top:4px">${esc(tr("EnergyWizard stänger aldrig av den här lasten. Är det frostskydd, till exempel en värmekabel på ett vattenrör, ska den inte pausas utan en lokal fallback som fungerar även om EnergyWizard stannar - rör kan frysa."))}</div>
      ${markRow("step", st)}</div>`;
  }
  const ao = d.always_on;
  if (ao) {
    const cost = money(ao.money_per_year);
    body += `<div style="border-top:1px solid var(--line);padding-top:10px;margin-top:10px">
      <div style="font-size:1.05rem"><b>${esc(ao.name || tr("Alltid på / standby"))}</b></div>
      <div style="margin-top:4px">${esc(tr(`Husets lägsta stadiga nattförbrukning är ungefär ${plain(ao.w, 0)} W. Det motsvarar ungefär ${plain(ao.kwh_per_year, 0)} kWh per år${cost ? `, ungefär ${cost} per år` : ""} med husets verkliga elpris.`))}</div>
      ${ao.rising ? `<div style="margin-top:4px;color:var(--warn)"><b>${esc(tr(`Varning: nattminimum har stigit från ungefär ${plain(ao.earlier_w, 0)} W till ${plain(ao.recent_w, 0)} W. Något kan ha gått sönder eller glömts på, till exempel en kyl som går hela tiden eller en värmare.`))}</b></div>` : ""}
      <div class="note" style="margin-top:4px">${esc(tr(`Mätt som nattminimum under ${ao.nights} nätter, kända laster som värmepump, spa och elbil borträknade där de mäts. EnergyWizard visar bara detta - okända laster stängs aldrig av automatiskt.`))}</div>
      ${markRow("always_on", ao)}</div>`;
  } else if (d.always_on_blocked) {
    body += `<div style="border-top:1px solid var(--line);padding-top:10px;margin-top:10px">
      <div style="font-size:1.05rem"><b>${esc(tr("Alltid på / standby"))}</b></div>
      <div class="note" style="margin-top:4px">${esc(tr("Alltid-på går inte att skilja från värme ännu. Nattminimum innehåller uppvärmning som inte mäts separat, så ingen standby-siffra per år visas."))}</div></div>`;
  }
  return `<div class="card" style="margin-bottom:16px" id="hiddenloadscard">${head}
    <div class="note" style="margin-bottom:6px">${esc(tr("Hittat i husets egen historik. Bara en insikt - du bestämmer om något ska ändras."))}</div>
    ${body}<div class="note" id="hlmsg" style="margin-top:8px"></div></div>`;
}

let hiddenLoadsCache = null;
async function mountHiddenLoads(force) {
  const slot = document.getElementById("hlslot");
  if (!slot) return;
  let d = force ? null : hiddenLoadsCache;
  if (!d) {
    try { d = await api("api/hidden-loads"); hiddenLoadsCache = d; }
    catch (_) { slot.innerHTML = ""; return; }
  }
  if (!slot.isConnected || document.getElementById("hlslot") !== slot) return;
  slot.innerHTML = hiddenLoadsHtml(d);
  const save = async (mutate) => {
    const marks = JSON.parse(JSON.stringify(d.marks || {}));
    mutate(marks);
    try {
      await postJSON("api/hidden-loads/marks", marks);
      mountHiddenLoads(true);
    } catch (e) {
      const msg = document.getElementById("hlmsg");
      if (msg) msg.textContent = userErr(e);
    }
  };
  slot.querySelectorAll("[data-hlsave]").forEach(b => b.onclick = () => {
    const key = b.dataset.hlsave;
    const name = (document.getElementById("hlname-" + key) || {}).value || "";
    save(marks => {
      marks[key] = {...(marks[key] || {}), name: name.trim(), dismissed: false};
      if (key === "step" && d.step) marks[key].threshold_c = d.step.threshold_c;
    });
  });
  slot.querySelectorAll("[data-hldismiss]").forEach(b => b.onclick = () => {
    const key = b.dataset.hldismiss;
    save(marks => {
      marks[key] = {...(marks[key] || {}), dismissed: true};
      if (key === "step" && d.step) marks[key].threshold_c = d.step.threshold_c;
    });
  });
  slot.querySelectorAll("[data-hlshow]").forEach(b => b.onclick = () => {
    const key = b.dataset.hlshow;
    save(marks => { if (marks[key]) marks[key].dismissed = false; });
  });
}

async function renderHistorik() {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  let d;
  try { d = await api("api/energyhistory?range=" + histRange); }
  catch (e) { main.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; return; }
  let jBack = 1, jData = await api("api/control-journal?back=1").catch(() => null);
  const jHtml = () => window.EWJournal && jData && jData.ok ? `<div class="card" id="journalcard">${EWJournal.html(jData, { back: jBack })}
    <details id="sqdet" style="margin-top:10px"><summary>Per kvart (felsökning)</summary><div id="sqbody" class="note">Laddar…</div></details></div>` : "";
  // #386: per kvart - beställt mot uppmätt per enhet, pris, uppmätt energi och hur mycket som faktiskt mättes
  const sqRow = (r) => {
    const t = new Date(r.t).toTimeString().slice(0, 5);
    const devs = Object.entries(r.devices).map(([n, d]) => `<div style="margin-left:8px"><span>${esc(n)}</span>: <span>${d.ordered != null ? `beställt ${esc(d.ordered)}` : "–"}${d.actual != null ? `, uppmätt ${esc(d.actual)}` : ""}</span> · <span>följde ${d.ok_min} av ${d.logged_min} loggade min</span>${d.notes.map((x) => ` · <span>${esc(x)}</span>`).join("")}</div>`).join("");
    const meas = [r.ev_kwh > 0.01 ? `elbil ${kr(r.ev_kwh)} kWh` : "", Math.abs(r.battery_kwh) > 0.01 ? `batteri ${r.battery_kwh > 0 ? "+" : ""}${kr(r.battery_kwh)} kWh` : ""].filter(Boolean).join(", ");
    return `<div style="padding:6px 0;border-top:1px solid var(--line);${r.deviation ? "color:var(--warn)" : ""}"><b>${t}</b>${r.price != null ? ` · ${kr(r.price)} ${moneyUnit()}/kWh` : ""} · ${r.measured_min} av 15 min mätta${meas ? ` · uppmätt ${meas}` : ""}${devs}</div>`;
  };
  const sqWire = () => { const det = document.getElementById("sqdet"); if (!det) return;
    det.ontoggle = async () => { if (!det.open) return; const body = document.getElementById("sqbody");
      try { const r = await api("api/support-quarters?back=" + jBack); const rows = (r.rows || []);
        const dev = rows.filter((x) => x.deviation);
        body.innerHTML = rows.length ? `<div>${dev.length} av ${rows.length} kvartar med avvikelse.</div>${rows.map(sqRow).join("")}` : "Inga loggade kvartar det här dygnet."; }
      catch (e) { body.textContent = userErr(e); } }; };
  const jWire = () => main.querySelectorAll("#journalcard [data-jback]").forEach((b) => b.onclick = async () => {
    jBack = +b.dataset.jback; jData = await api("api/control-journal?back=" + jBack).catch(() => jData);
    const el = document.getElementById("journalcard"); if (el) { el.outerHTML = jHtml(); jWire(); sqWire(); }
  });
  const draw = () => {
    main.innerHTML = `<div id="mrslot"></div><div id="hlslot"></div>` + historyHtml(d) + jHtml();
    mountHiddenLoads();
    mrCardHtml().then((html) => { const slot = document.getElementById("mrslot"); if (slot) { slot.innerHTML = html; mrWire(); } });
    jWire(); sqWire();
    historyChart(d.series);
    main.querySelectorAll("#histperiod button").forEach((b) => b.onclick = () => { histPeriod = b.dataset.v; try { localStorage.setItem("ew_hist_period", histPeriod); } catch (e) {} draw(); });
    main.querySelectorAll("#histrange button").forEach((b) => b.onclick = async () => {
      histRange = b.dataset.v; try { localStorage.setItem("ew_hist_range", histRange); } catch (e) {}
      try { d = await api("api/energyhistory?range=" + histRange); } catch (e) { /* behåll förra */ }
      draw();
    });
  };
  if (!d.ok) {
    main.innerHTML = `<div id="mrslot"></div><div id="hlslot"></div><div class="placeholder">Ingen data än</div>`;
    mountHiddenLoads();
    mrCardHtml().then((html) => { const slot = document.getElementById("mrslot"); if (slot) { slot.innerHTML = html; mrWire(); } });
    return;
  }
  draw();
}

async function renderAviseringar() {
  const d = await loadPage("api/notifications", (d) => `
    <div class="card">
      <h2>🔔 Aviseringstyper</h2>
      <div class="note" style="margin-bottom:8px">Styr vilka händelser som skickar en avisering - samma inställning som i mobilappen.</div>
      ${d.items.map(i => `<div class="togglerow"><span>${esc(i.label)}</span><label class="switch"><input type="checkbox" class="notify-toggle" data-key="${esc(i.key)}" ${i.on ? "checked" : ""}><span class="slider"></span></label></div>`).join("")}
    </div>`);
  if (d) document.querySelectorAll(".notify-toggle").forEach(cb => {
    cb.onchange = () => api(`api/notifications/${cb.dataset.key}`, { method: "POST", body: JSON.stringify({ value: cb.checked }) }).catch(() => { cb.checked = !cb.checked; });
  });
  const nl = await api("api/notify-log?days=7").catch(() => null);      // skickade aviseringar med leveransstatus
  if (nl && nl.ok && window.EWJournal && currentPage === "aviseringar") document.getElementById("main").insertAdjacentHTML("beforeend", `<div class="card" id="notifylog">${EWJournal.notifyHtml(nl)}</div>`);
}

// Klockslag (24h TT:MM) och HTML-escapning delas med ewapp via ew_common.js (reserv här för fristående testkörningar).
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
    if (n === null) { t.value = t.dataset.prev || ""; return; }
    if (n !== t.value) { t.value = n; }
  }, true);
}

function esc(s) {
  if (typeof window !== "undefined" && window.EWCommon && window.EWCommon.esc) return window.EWCommon.esc(s);
  return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

let _toastT = null;
function labelSwitches(root) {
  (root || document).querySelectorAll(".togglerow .switch input:not([aria-label])").forEach((input) => {
    const row = input.closest(".togglerow");
    const text = row ? row.querySelector("span") : null;
    if (text && text.textContent.trim()) input.setAttribute("aria-label", text.textContent.trim());
  });
}
if (typeof document !== "undefined" && typeof MutationObserver !== "undefined")
  new MutationObserver(() => labelSwitches()).observe(document.documentElement, { childList: true, subtree: true });
function toast(msg) {
  const t = document.getElementById("toast");
  t.setAttribute("role", "status"); t.setAttribute("aria-live", "polite");
  t.textContent = window.I18N ? I18N.tr(msg) : msg;
  t.classList.add("show");
  clearTimeout(_toastT);
  _toastT = setTimeout(() => t.classList.remove("show"), 3200);
}

// Skriv-knapparna proxas vidare till ewapp (se webdashboard/app.py:s _ewapp_proxy) -
// samma kommandon som mobilappens knappar, ingen egen hårdvarulogik här.
// Punkt 17/medel: en brytare som servern avvisar återställs alltid,
// så läget på skärmen aldrig ljuger om vad som gäller.
function toggleAction(el, run) {
  const before = !el.checked;
  return Promise.resolve().then(run).catch(() => { el.checked = before; });
}
async function postAction(path, body, okMsg) {
  try {
    const d = await api(path, { method: "POST", body: JSON.stringify(body || {}) });
    toast(okMsg || d.msg || "Klart");
    return d;
  } catch (e) {
    toast("⚠️ " + userErr(e));
    throw e;
  }
}

function setupVisible() {
  const f = document.getElementById("setupform");
  return !!(f && f.style.display !== "none");
}
const _apiInFlight = new Map();
function api(path, opts) {
  // Samma GET samtidigt (Översikt hämtade api/overview tre gånger parallellt:
  // klassiska vyn, wd2-huvudet och header-temperaturerna) delar ett anrop.
  const isGet = !opts || !opts.method || opts.method === "GET";
  if (isGet && _apiInFlight.has(path)) return _apiInFlight.get(path);
  const p = _apiFetch(path, opts);
  if (isGet) { _apiInFlight.set(path, p); const done = () => { if (_apiInFlight.get(path) === p) _apiInFlight.delete(path); }; p.then(done, done); }
  return p;
}
async function _apiFetch(path, opts) {
  const r = await fetch(path, { credentials: "same-origin", headers: { "Content-Type": "application/json" }, ...opts });
  // Batch 3 punkt 3: en 401 under första installationen får aldrig kasta
  // användaren ur setupflödet till login (formuläret försvann mitt i).
  if (r.status === 401) { if (!setupVisible()) showLogin(); throw new Error("not authed"); }
  if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || e.error || r.statusText || `Servern svarade med fel ${r.status}`); }   // HTTP/2 (Ingress) har ingen statustext
  return r.json();
}

function showLogin() {
  if (setupVisible()) return;   // setupflödet överlever 401 (punkt 3)
  hideSetup();
  mountLangSelect("loginlang", false);
  document.getElementById("login").classList.remove("off");
  document.getElementById("shell").classList.remove("on");
  setPageTitle("");
}

function showShell() {
  document.getElementById("login").classList.add("off");
  document.getElementById("shell").classList.add("on");
}

// nav-774: grupper, hopslagna sidor och #/sida. Ren logik så testerna kan köra den utan webbläsare.
function pageIdFromHash(hash) {
  const m = /^#\/([a-z0-9_-]+)/.exec(String(hash || ""));
  return m ? m[1] : "";
}
function reportMonthFromHash(hash) {
  const m = /manadsrapport\/(\d{4}-\d{2})/.exec(String(hash || ""));
  return m ? m[1] : "";
}
// #957: #/historik/manadsrapport/2026-11 ska inte skrivas om till #/historik,
// annars öppnar notisen Historik utan månaden.
function pageHashToWrite(currentHash, id) {
  const cur = String(currentHash || "");
  if (!id) return cur;
  const base = "#/" + id;
  if (cur === base || cur.indexOf(base + "/") === 0) return cur;
  return base;
}
function foldTarget(id, pages) {
  const page = (pages || []).find((p) => p.id === id);
  const target = page && page.fold;
  if (!target || !(pages || []).some((p) => p.id === target)) return "";
  return target;
}
function resolveNavId(id, pages) {
  const list = pages || [];
  const has = (x) => list.some((p) => p.id === x);
  const folded = foldTarget(id, list);
  if (folded) return folded;
  if (id === "aviseringar" && has("installningar")) return "installningar";
  if (id === "temperaturer" && has("varmepump")) return "varmepump";
  if (id && list.length && !has(id)) return has("oversikt") ? "oversikt" : list[0].id;
  return id;
}
function menuPages(pages) {
  return (pages || []).filter((p) => p.menu !== false && resolveNavId(p.id, pages) === p.id);
}
function navGroups(pages) {
  const groups = [];
  for (const p of menuPages(pages)) {
    const name = p.group || "System";
    let g = groups.find((x) => x.name === name);
    if (!g) { g = { name, pages: [] }; groups.push(g); }
    g.pages.push(p);
  }
  return groups;
}
function pageTitleText(name) {
  return name ? name + " · EnergyWizard" : "EnergyWizard";
}
function sidebarHtml(pages, currentId) {
  const groups = navGroups(pages);
  const showHead = groups.length > 1;
  return groups.map((g) =>
    (showHead ? `<div class="navgroup">${esc(g.name)}</div>` : "") +
    g.pages.map((p) => `<button class="navitem${p.id === currentId ? " on" : ""}" data-page="${esc(p.id)}">${p.icon} ${esc(p.name)}</button>`).join("")
  ).join("");
}

let pendingAnchor = "";
let ignoreHash = "";

function scrollPending() {
  if (!pendingAnchor) return;
  const el = document.getElementById(pendingAnchor);
  const alt = pendingAnchor === "notifycard" ? document.getElementById("notifylogcard") : null;
  const target = el && !el.hidden ? el : alt && !alt.hidden ? alt : null;
  if (!target) return;
  target.scrollIntoView({ block: "start" });
  pendingAnchor = "";
}

function setPageTitle(name) {
  const el = document.getElementById("pagetitle");
  const short = document.documentElement.classList.contains("w2m") && name === "Om EnergyWizard" ? "Om" : name;
  if (el) el.textContent = short || "EnergyWizard";
  const full = pageTitleText(name);
  document.title = window.I18N && I18N.tr ? I18N.tr(full) : full;
}

function writePageHash(id) {
  if (!id) return;
  const next = pageHashToWrite(location.hash, id);
  if (next === location.hash) return;
  ignoreHash = next;
  location.hash = next;
}

function renderSidebar() {
  const nav = document.getElementById("sidebar");
  nav.innerHTML = sidebarHtml(PAGES, currentPage)
    + `<a class="navitem sponsor" href="${DISCORD_URL}" target="_blank" rel="noopener">💬 Gå med i Discord</a>`
    + `<a class="navitem sponsor" href="${SPONSOR_URL}" target="_blank" rel="noopener">❤️ Sponsra EnergyWizard</a>`;
  nav.querySelectorAll(".navitem[data-page]").forEach(b => b.onclick = () => openPage(b.dataset.page));
}

// ---------- Sponsring: länk överallt + en vänlig ruta en gång i månaden (kan stängas av) ----------
const SPONSOR_URL = "https://github.com/sponsors/murre87";
const DISCORD_URL = "https://discord.gg/S5MfnN6YAB";
async function showSponsorBanner() {
  const el = document.getElementById("sponsorbanner");
  let st;
  try { st = await api("api/sponsor?lang=" + (window.I18N ? I18N.lang : "sv")); } catch (e) { return; }
  if (!st || !st.show) { el.hidden = true; return; }
  el.innerHTML = `<div class="sponsorcard" data-noi18n>
      <div style="font-size:1.6rem">❤️</div>
      <div class="txt"><b>${esc(st.title)}</b><div style="margin-top:6px">${esc(st.text)}</div>
        <div class="btns"><a class="go" href="${esc(st.url)}" target="_blank" rel="noopener">${esc(st.button)}</a>${st.alt_url ? `<a class="go" href="${esc(st.alt_url)}" target="_blank" rel="noopener" style="background:transparent;color:inherit;border:1px solid currentColor">${esc(st.alt_button)}</a>` : ""}
        <button class="icobtn" id="sponsorlater">${I18N.lang === "sv" ? "Inte nu" : "Not now"}</button></div></div></div>`;
  el.hidden = false;
  const close = () => { el.hidden = true; api("api/sponsor/dismiss", { method: "POST" }).catch(() => {}); };
  document.getElementById("sponsorlater").onclick = close;
  el.querySelector("a.go").addEventListener("click", close);
}

const BAT_STYLES = {
  very_careful: ["Mycket försiktig", "Planerar för en dålig dag: mycket mindre sol och mer förbrukning än prognosen. Sparar mest i batteriet."],
  careful: ["Försiktig", "Standard. Prognoser slår fel åt båda håll, så planen räknar med lite mindre sol och lite mer förbrukning än prognosen. Färre överraskningar och ärligare besparing."],
  balanced: ["Balanserad", "Planerar på prognosen och sparar en del i batteriet till senare."],
  bold: ["Djärv", "Planerar nära prognosen och använder batteriet mer."],
  very_bold: ["Mycket djärv", "Planerar på prognosen som den är. Tjänar mest när den stämmer och kostar mer när den slår fel."],
};
// Home Assistant via MQTT (smartbox/mqtt_bridge.py): broker + status. Bara ägaren ser kortet.
function snapshotStatusHtml(status) {
  const labels = {disabled:"Avstängd",waiting:"Väntar på första ögonblicksbilden",queued:"I kö",
    saving:"Sparar",failed:"Sparning misslyckades eller tappades",saved:"Sparad",unknown:"Okänd eller inaktuell status"};
  const stamp = value => value == null ? "–" : new Date(value * 1000).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"));
  const state = status && status.fresh ? status.state : "unknown";
  return `<div><b>${state === "saved" ? "✅" : state === "failed" ? "❌" : state === "unknown" ? "⚠️" : "⏳"} ${labels[state] || labels.unknown}</b></div>
    ${status && status.fresh ? `<div class="note"><span>Senast sparad</span>: ${esc(stamp(status.last_saved_at))}<br>
    <span>Misslyckade sedan motorstart</span>: ${esc(status.failed)} · <span>Tappade sedan motorstart</span>: ${esc(status.dropped)}</div>` : ""}
    <div class="note">Status rapporteras av motorn. Inga råa inställningar eller feltexter visas.</div>`;
}

async function mountSnapshotStatus() {
  const body = document.getElementById("snapshotstatusbody");
  if (!body) return;
  let status;
  try { const data = await api("api/snapshot-status"); status = data.status; }
  catch (e) { if (body.isConnected) body.innerHTML = `<span role="alert">Status kunde inte läsas (${esc(userErr(e))}). Det betyder inte att allt är bra.</span>`; return; }
  if (body.isConnected) body.innerHTML = snapshotStatusHtml(status);
}

function hotWaterStatusHtml(status) {
  const tr = text => window.I18N ? I18N.tr(text) : text;
  const labels = {
    disabled:"Rådgivande varmvattenplanering är avstängd",requires_shadow:"Väntar på skuggläge",
    precedence_blocked:"Manuell styrning, bortaläge eller hygienkörning har företräde",
    unsupported_driver:"Värmepumpsdrivrutinen stöds inte av rådgivningen",
    sensor_role_unqualified:"Varmvattengivarens roll är inte verifierad",
    observation_unavailable:"Varmvattentemperaturen saknas eller är inaktuell",
    policy_changed:"Planeringspolicyn har ändrats och behöver granskas",clock_moved_backwards:"Motorns klocka har gått bakåt",
    target_already_observed:"Varmvattnet har redan nått måltemperaturen",deadline_missed:"Varmvattnets tidsgräns har passerats",
    interval_conflict:"Minsta tid mellan körningar ryms inte före tidsgränsen",proposed:"Föreslaget värmefönster",
    schedule_unavailable:"Inget komplett prisfönster före tidsgränsen",unavailable:"Rådgivande varmvattenstatus är inte tillgänglig",
    unknown:"Okänd eller inaktuell status"
  };
  const fresh = status && status.fresh && Number.isFinite(status.reported_at) &&
    Date.now() / 1000 - status.reported_at >= 0 && Date.now() / 1000 - status.reported_at <= 90;
  const state = fresh && Object.hasOwn(labels, status.state) ? status.state : "unknown";
  const date = value => {
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? "–" : d.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"));
  };
  return `<div><b>${esc(tr(labels[state]))}</b></div>
    ${state === "proposed" ? `<div class="note"><span>${esc(tr("Föreslagen start"))}</span>: ${esc(date(status.start))}<br>
    <span>${esc(tr("Föreslaget slut"))}</span>: ${esc(date(status.end))}<br>
    <span>${esc(tr("Senast klart"))}</span>: ${esc(date(status.deadline))}<br>
    <span>${esc(tr("Beräknad elenergi"))}</span>: ${esc(Number.isFinite(status.energy_kwh) ? status.energy_kwh.toLocaleString((window.I18N && I18N.lang) || ((window.I18N && window.I18N.locale) || "sv-SE"), {maximumFractionDigits:2}) : "–")} kWh</div>` : ""}
    <div class="note">${esc(tr("Endast ett förslag. Värmepumpen styrs inte och ingen batterireservation har lagts till."))}</div>`;
}

let hotWaterStatusTimer = null;
async function mountHotWaterStatus() {
  clearTimeout(hotWaterStatusTimer);
  const card = document.getElementById("hotwaterstatuscard"), body = document.getElementById("hotwaterstatusbody");
  if (!card || !body) return;
  if (!card.hidden) body.innerHTML = hotWaterStatusHtml(null);
  let data;
  try { data = await api("api/hot-water-shadow-status"); }
  catch (_) { if (body.isConnected) body.innerHTML = hotWaterStatusHtml(null); return; }
  if (!body.isConnected || document.getElementById("hotwaterstatusbody") !== body) return;
  card.hidden = data.enabled === false;
  if (!card.hidden) body.innerHTML = hotWaterStatusHtml(data.status);
  clearTimeout(hotWaterStatusTimer);
  hotWaterStatusTimer = setTimeout(() => {
    if (document.getElementById("hotwaterstatusbody") === body && body.isConnected) mountHotWaterStatus();
  }, 30000);
}

function hotWaterControlHtml(status) {
  const tr = text => window.I18N ? I18N.tr(text) : text;
  const labels = {
    disabled:"Avstängd", control_blocked:"Varmvattenstyrningen saknar verifierat ägarskap eller är i skuggläge",
    planned:"Varmvattenboost är schemalagd", active:"Varmvattenboost är aktiv",
    start_pending:"Väntar på bekräftelse av varmvattenstart",
    release_pending:"Väntar på bekräftelse av avslutad varmvattenboost",
    recovery_required:"Operatörsåterställning krävs efter en oavslutad varmvattenkörning",
    interrupted:"Varmvattenstyrningen har avbrutits och behöver granskas",
    storage_error:"Varmvattenstyrningen kan inte spara sitt tillstånd",
    complete:"Varmvattenkörningen är avslutad", unavailable:"Varmvattenstyrningens status är inte tillgänglig",
    guard_blocked:"Varmvattenstart väntar på elutrymme och färska mätvärden",
    precedence_blocked:"Manuell styrning, bortaläge eller hygienkörning har företräde",
    observation_unavailable:"Varmvattentemperaturen saknas eller är inaktuell",
    target_already_observed:"Varmvattnet har redan nått måltemperaturen",
    deadline_missed:"Varmvattnets tidsgräns har passerats",
    interval_conflict:"Minsta tid mellan körningar ryms inte före tidsgränsen",
    policy_changed:"Planeringspolicyn har ändrats och behöver granskas",
    clock_moved_backwards:"Motorns klocka har gått bakåt",
    comfort_due:"Väntar på ett varmvattenfönster", age_window:"Väntar på ett varmvattenfönster",
    schedule_unavailable:"Inget komplett prisfönster före tidsgränsen", unknown:"Okänd eller inaktuell status"
  };
  const age = status ? Date.now()/1000 - status.reported_at : NaN;
  const fresh = status && status.fresh === true && Number.isFinite(age) && age >= 0 && age <= 90;
  const state = fresh && Object.hasOwn(labels, status.state) ? status.state : "unknown";
  const date = value => Number.isFinite(value) ? new Date(value * 1000).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) : "–";
  const windowHtml = ["planned","active","start_pending","release_pending"].includes(state) ?
    `<div class="note">${esc(tr("Planerad start"))}: ${esc(date(status.start))}<br>${esc(tr("Senast klart"))}: ${esc(date(status.end))}</div>` : "";
  return `<div><b>${state === "unknown" || state === "unavailable" ? "⚠️" : state === "active" || state === "complete" ? "✅" : "ℹ️"} ${esc(tr(labels[state]))}</b></div>${windowHtml}
    <div class="note">${esc(tr("Booststyrningen ersätter ordinarie varmvattenplanering. Manuell styrning och hygienkörning har företräde."))}</div>`;
}

let hotWaterControlTimer = null;
async function mountHotWaterControl() {
  clearTimeout(hotWaterControlTimer);
  const card = document.getElementById("hotwatercontrolcard"), body = document.getElementById("hotwatercontrolbody");
  if (!card || !body) return;
  let data;
  try { data = await api("api/hot-water-control-status"); }
  catch (_) { data = {enabled: null, status: null}; }
  if (!body.isConnected || document.getElementById("hotwatercontrolbody") !== body) return;
  card.hidden = data.enabled === false;
  if (!card.hidden) body.innerHTML = hotWaterControlHtml(data.status);
  hotWaterControlTimer = setTimeout(() => {
    if (body.isConnected && document.getElementById("hotwatercontrolbody") === body) mountHotWaterControl();
  }, 30000);
}

// #217: read-only status/besparing för inskrivna smarta kontakter. Vyn styr
// ingenting - den visar motorns senaste rapport (smartbox/smart_plug_status.py)
// och den sparade sparhistoriken per dygn (smartbox/smart_plug_history.py).
function smartPlugStatusHtml(status, history) {
  const tr = text => window.I18N ? I18N.tr(text) : text;
  const num = (v, digits) => Number.isFinite(v)
    ? v.toLocaleString((window.I18N && I18N.lang) || ((window.I18N && window.I18N.locale) || "sv-SE"), {maximumFractionDigits: digits}) : "–";
  const amount = r => `${esc(num(r && r.avoided_kwh, 2))} kWh · ${esc(num(r && r.avoided_money, 2))} ${esc(moneyUnit())}`;
  const historyHtml = (() => {
    if (!history || history.available !== true || !history.first_day)
      return `<div style="margin-top:10px"><b>${esc(tr("Sparhistorik (uppskattning)"))}</b></div>
        <div class="note">${esc(tr("Ingen sparhistorik sparad än. Den börjar samlas automatiskt när motorn rapporterar besparing."))}</div>`;
    const period = (label, r) => `<div style="display:flex;justify-content:space-between;gap:8px;padding:3px 0">
      <span>${esc(tr(label))}</span><b>${amount(r)}</b></div>`;
    const reasonLabels = {price: "vid högt pris", standby: "i standby",
      presence: "vid frånvaro", other: "övrigt"};
    const reasonBits = (history.reasons || []).filter(r => r.avoided_kwh > 0)
      .map(r => `${esc(tr(reasonLabels[r.reason] || reasonLabels.other))}: ${amount(r)}`).join(" · ");
    const deviceRows = (history.devices || []).map(d =>
      `<div style="display:flex;justify-content:space-between;gap:8px;padding:3px 0">
        <span style="overflow-wrap:anywhere">${esc(d.entity)}</span><span>${amount(d)}${
          d.held_off_minutes > 0 ? ` · ${esc(num(d.held_off_minutes / 60, 1))} ${esc(tr("timmar"))} ${esc(tr("hållen avstängd"))}` : ""}</span></div>`).join("");
    const dayRows = (history.days || []).filter(d => d.avoided_kwh > 0).slice().reverse().map(d =>
      `<div style="display:flex;justify-content:space-between;gap:8px;padding:3px 0">
        <span>${esc(d.day)}</span><span>${amount(d)}</span></div>`).join("");
    return `<div style="margin-top:10px"><b>${esc(tr("Sparhistorik (uppskattning)"))}</b>
      <span class="note">· ${esc(tr("Historik sedan"))} ${esc(history.first_day)}</span></div>
      ${period("Idag", history.today)}${period("Denna vecka", history.week)}
      ${period("Denna månad", history.month)}${period("Totalt", history.total)}
      ${reasonBits ? `<div class="note">${esc(tr("Fördelat på orsak"))}: ${reasonBits}</div>` : ""}
      ${deviceRows}
      ${dayRows ? `<div class="note" style="margin-top:6px">${esc(tr("Senaste 14 dagarna"))}</div>${dayRows}` : ""}`;
  })();
  const age = status ? Date.now() / 1000 - status.reported_at : NaN;
  const fresh = status && status.fresh === true && Number.isFinite(age) && age >= 0 && age <= 180
    && Array.isArray(status.devices);
  if (!fresh) return `<div><b>${esc(tr("Okänd eller inaktuell status"))}</b></div>
    <div class="note">${esc(tr("Motorn rapporterar läget varje minut när smarta kontakter är inskrivna."))}</div>
    ${historyHtml}`;
  const reasons = {price: "avstängd av EnergyWizard vid högt pris",
    standby: "avstängd av EnergyWizard i standby",
    presence: "avstängd av EnergyWizard vid frånvaro"};
  const states = {on: "På", off: "Av", paused: "Pausad tills motorn startar om",
    unseen: "Inte sedd än"};
  const t = status.totals || {};
  const rows = status.devices.map(d => {
    const label = d.held_off && reasons[d.reason] ? tr(reasons[d.reason]) : tr(states[d.state] || states.unseen);
    const bits = [];
    if (Number.isFinite(d.last_w)) bits.push(`${esc(tr("Senaste effekt"))}: ${esc(num(d.last_w, 0))} W`);
    if (d.standby_since) bits.push(esc(tr("I standby")));
    if (d.presence_cut) bits.push(esc(tr("Frånvaro vill stänga av")));
    if (Number.isFinite(d.off_above) && Number.isFinite(d.restore_below))
      bits.push(`${esc(tr("Stäng av över"))} ${esc(num(d.off_above, 2))} · ${esc(tr("slå på under"))} ${esc(num(d.restore_below, 2))} ${esc(moneyUnit())}/kWh`);
    if (d.avoided_kwh > 0)
      bits.push(`${esc(tr("Undviken energi (uppskattning)"))}: ${esc(num(d.avoided_kwh, 2))} kWh · ${esc(num(d.avoided_money, 2))} ${esc(moneyUnit())}`);
    return `<div style="padding:6px 0;border-top:1px solid var(--line)">
      <b style="overflow-wrap:anywhere">${esc(d.entity)}</b> — ${esc(label)}
      ${bits.length ? `<div class="note">${bits.join(" · ")}</div>` : ""}</div>`;
  }).join("");
  return `<div><b>${esc(num(t.devices, 0))} ${esc(tr("inskrivna kontakter"))}</b>
    · ${esc(num(t.held_off, 0))} ${esc(tr("hålls avstängda av EnergyWizard"))}
    ${t.paused ? `· ${esc(num(t.paused, 0))} ${esc(tr("pausade"))}` : ""}</div>
    <div class="note" style="margin:4px 0">${esc(tr("Undviken energi sedan motorstart (uppskattning)"))}:
      ${esc(num(t.avoided_kwh, 2))} kWh · ${esc(num(t.avoided_money, 2))} ${esc(moneyUnit())}</div>
    ${status.shadow ? `<div class="note">${esc(tr("Skuggläge: EnergyWizard styr inga kontakter just nu."))}</div>` : ""}
    ${rows}
    ${historyHtml}
    <div class="note" style="margin-top:6px">${esc(tr("Bara läsning. Uppskattningen bygger på senaste effekten medan kontakten var på. Siffran sedan motorstart nollställs vid omstart, sparhistoriken sparas per dygn."))}</div>`;
}

let smartPlugStatusTimer = null;
async function mountSmartPlugStatus() {
  clearTimeout(smartPlugStatusTimer);
  const card = document.getElementById("smartplugstatuscard"), body = document.getElementById("smartplugstatusbody");
  if (!card || !body) return;
  let data;
  try { data = await api("api/smart-plug-status"); }
  catch (_) { card.hidden = true; return; }
  if (!body.isConnected || document.getElementById("smartplugstatusbody") !== body) return;
  card.hidden = data.enabled !== true;
  if (!card.hidden) body.innerHTML = smartPlugStatusHtml(data.status, data.history);
  smartPlugStatusTimer = setTimeout(() => {
    if (body.isConnected && document.getElementById("smartplugstatusbody") === body) mountSmartPlugStatus();
  }, 30000);
}

// #1013: brokern Home Assistant redan använder, som förslag med källa. Sparas först när ägaren trycker Använd.
function mqttHaBrokerHtml(b) {
  if (!b) return "";
  const where = b.source === "supervisor" ? "Home Assistants MQTT-tjänst"
    : b.source === "ha_host_probe" ? "Home Assistants värd"
    : "Home Assistants MQTT-integration";
  const addr = b.host + (b.port ? ":" + b.port : "");
  const login = b.user ? " · " + I18N.tr("användare") + " " + b.user : "";
  return `<div class="note" style="margin-top:8px">${esc(I18N.tr("Hittade en broker i") + " " + I18N.tr(where))}: <b>${esc(addr)}</b>${esc(login)}</div>
    <button class="icobtn" id="mqusehabroker" style="margin-top:6px;font-weight:700">Använd brokern från Home Assistant (${esc(b.host)})</button>`;
}

async function mountMqtt() {
  let d;
  try { d = await api("api/mqtt-settings"); } catch (e) { return; }
  const card = document.getElementById("mqttcard"), body = document.getElementById("mqttbody");
  if (!card || !d.ok) return;
  card.hidden = false;
  const st = d.status;
  const stat = !d.host ? "Av" : !st ? "Ansluter… (inom en minut)" : (st.ok ? "✅ " : "⚠️ ") + st.msg;
  const fld = (id, label, val, type, ph) => `<label style="display:flex;flex-direction:column;gap:4px;flex:1 1 150px;min-width:0"><span class="note">${label}</span>
      <input id="${id}" type="${type || "text"}" value="${esc(val ?? "")}" placeholder="${esc(ph || "")}" style="width:100%" autocomplete="off"></label>`;
  // Plug-and-play: av = en rad. Hittad broker = en knapp överst. De tomma
  // fälten bor under "Fyll i själv", aldrig som första intryck.
  body.innerHTML = `
    <div style="font-weight:600">Status: ${esc(stat)}${d.host ? " · " + esc(d.host) : ""}</div>
    ${mqttHaBrokerHtml(d.ha_broker)}
    <details id="mqdetails" style="margin-top:8px"${d.host && st && !st.ok ? " open" : ""}>
      <summary style="font-weight:700;cursor:pointer;min-height:44px">${d.host ? "Ändra" : "Fyll i själv"} ▸</summary>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
      ${fld("mqhost", "Broker (adress)", d.host, "text", d.suggested_host)}${fld("mqport", "Port", d.port, "number")}
      ${fld("mquser", "Användare", d.user)}${fld("mqpass", "Lösenord", "", "password", d.has_password ? "(sparat - lämna tomt)" : "")}</div>
      <button class="icobtn" id="mqsave" style="margin-top:8px">Spara</button>
    </details>`;
  const use = document.getElementById("mqusehabroker");
  if (use) use.onclick = async () => {
    const b = d.ha_broker;
    if (b.source !== "supervisor") {
      // Bara adressen hittades: fyll i den och öppna fälten, ägaren
      // kompletterar användare/lösenord om brokern kräver det och sparar.
      document.getElementById("mqhost").value = b.host;
      if (b.port) document.getElementById("mqport").value = b.port;
      document.getElementById("mqdetails").open = true;
      toast("Adressen är ifylld - fyll i användare och lösenord och tryck Spara");
      return;
    }
    try { await postJSON("api/mqtt-settings", { from_ha: true });
      toast("Sparat - EnergyWizard ansluter inom en minut"); setTimeout(mountMqtt, 70000); mountMqtt(); }
    catch (e) { toast(userErr(e)); }
  };
  document.getElementById("mqsave").onclick = async () => {
    const v = (id) => document.getElementById(id).value;
    try { await postJSON("api/mqtt-settings", { host: v("mqhost"), port: v("mqport"), user: v("mquser"), password: v("mqpass") });
      toast(v("mqhost") ? "Sparat - EnergyWizard ansluter inom en minut" : "MQTT avstängt"); setTimeout(mountMqtt, 70000); mountMqtt(); }
    catch (e) { toast(userErr(e)); }
  };
}

// Skuggläge (smartbox/shadow.py): brytare + vad EnergyWizard hade gjort.
function shadowScopeText(data) {
  // Separat intygade enheter (Ferroamp-batteri, Nibe-varmvatten) skriver
  // SKARPT även i skuggläge - det ska stå med namn, aldrig gömmas bakom
  // "styr ingenting". Okänt svar (null) påstås inte vara tomt.
  const scopes = data && data.scoped_controls;
  if (!Array.isArray(scopes)) return "EnergyWizard visar vad den hade gjort. Om någon separat intygad enhet ändå styrs skarpt kunde inte läsas just nu.";
  if (!scopes.length) return "EnergyWizard visar vad den hade gjort men styr ingenting.";
  // Fasta strängar per kombination så texten går att översätta (i18n-nyckel).
  const has = (x) => scopes.includes(x);
  if (has("battery") && has("hot_water"))
    return "Skuggläge gäller övriga enheter, men batteriet (Ferroamp) och varmvattnet (Nibe) styrs SKARPT även nu (separat intygat av dig).";
  if (has("battery"))
    return "Skuggläge gäller övriga enheter, men batteriet (Ferroamp) styrs SKARPT även nu (separat intygat av dig).";
  if (has("hot_water"))
    return "Skuggläge gäller övriga enheter, men varmvattnet (Nibe) styrs SKARPT även nu (separat intygat av dig).";
  return "Skuggläge gäller övriga enheter, men separat intygade enheter styrs SKARPT även nu (separat intygat av dig).";
}

function shadowedControlsText(data) {
  // #1121: motsatsen till scoped_controls - en overifierad värmepump som
  // väntar på ägarens bekräftelse simuleras bara, fast huset i övrigt
  // styrs skarpt. Det ska stå rakt ut, aldrig gömmas bakom "skarp styrning".
  const shadowed = data && data.shadowed_controls;
  if (!Array.isArray(shadowed) || !shadowed.includes("heat_pump")) return "";
  return data.active
    ? "Värmepumpen väntar dessutom på din bekräftelse under Inställningar innan den kan styras skarpt, även när skuggläget stängs av."
    : "Värmepumpen styrs inte skarpt än: den väntar på din bekräftelse under Inställningar. Övriga enheter styrs skarpt som vanligt.";
}

async function mountShadow() {
  let d, cloud = null;
  const t0 = document.getElementById("shadowtoggle"), list0 = document.getElementById("shadowlist");
  try { d = await api("api/shadow"); cloud = await api("api/planner/status").catch(() => null); } catch (e) {
    if (t0) t0.disabled = true;
    if (list0) list0.innerHTML = `<div class="note" role="alert">Skuggläget kunde inte läsas (${esc(userErr(e))}). Brytaren är avstängd tills servern svarar - läget är okänt, inte av.</div>`;
    return;
  }
  const t = t0, list = list0;
  if (!t) return;
  // EN brytare: på bara när skarpt OCH molnet aktivt; moln av/pausad
  // visas som av (skuggläge) även om skuggflaggan råkar vara av.
  const aktiv = !d.active && !!(cloud && cloud.active);
  t.checked = aktiv;
  t.disabled = d.forced_by_env;
  t.onchange = async () => {
    if (t.checked) {
      // På: koppla molnet först om det är av, sedan verifieringen som
      // startar skarpt (#953) — aldrig skarpt utan moln.
      t.checked = aktiv;
      try {
        if (!(cloud && cloud.active)) {
          const r = await api("api/planner/opt-in", { method: "POST", body: "{}" });
          if (!(r && r.planner_cloud && r.planner_cloud.active)) {
            toast("Skuggläge gäller tills du slår på aktiv styrning."); mountShadow(); return;
          }
          toast("Molnplaneringen är påslagen. Verifiera för att starta aktiv styrning.");
        }
      } catch (e) { toast(userErr(e)); mountShadow(); return; }
      if (window.openVerification) window.openVerification();
      mountShadow();
      return;
    }
    // Av: skuggläge (molnet får jämföra vidare; stäng av helt i plankortet).
    try { await postJSON("api/shadow", { active: true }); toast("Aktiv styrning är avstängd. Huset är i skuggläge och ingenting styrs."); mountShadow(); if (window.refreshSharpButton) window.refreshSharpButton(); }
    catch (e) { t.checked = !t.checked; toast(userErr(e)); }
  };
  list.innerHTML = (d.forced_by_env ? `<div class="note">Påslaget med SHADOW_MODE i miljön.</div>` : "")
    + (d.active ? `<div class="note">${esc(I18N.tr(shadowScopeText(d)))}</div>` : "")
    + (!d.active && !(cloud && cloud.active) ? `<div class="note"><span>Skuggläge gäller tills du slår på aktiv styrning.</span></div>` : "")
    + (shadowedControlsText(d) ? `<div class="note">${esc(I18N.tr(shadowedControlsText(d)))}</div>` : "")
    + ((d.actions || []).length ? `<div class="note" style="margin-bottom:6px">Hade gjort (senaste först):</div>` + (d.actions || []).slice(0, 30).map((a) =>
      `<div style="display:flex;flex-wrap:wrap;column-gap:12px;padding:6px 0;border-top:1px solid var(--line)"><span class="note" style="min-width:120px">${esc(a.ts)}</span>
        <span style="flex:1 1 220px;min-width:0;overflow-wrap:anywhere"><b>${esc(a.what)}</b> <span class="note">${esc(a.detail || "")}</span></span></div>`).join("")
      : d.active ? `<div class="note">Inget ännu - åtgärder dyker upp här när EnergyWizard hade velat ändra något.</div>` : "");
}

// Elpris och avgifter per land (smartbox/nordpool.py cost_settings): land, elområde, moms, avgifter.
// #171: vänd tecknet på nätets och batteriets effekt (ew_settings; house_config.yaml går före om den anger det)
async function mountSignSettings() {
  let d; try { d = await api("api/sign-settings"); } catch (e) { return; }
  const card = document.getElementById("signcard"), body = document.getElementById("signbody");
  if (!card || !d || !d.ok) return;
  // Känd givare (Pulse, separata köp-/säljentiteter): systemet vet tecknet
  // själv, ingen fråga. Utan batteri och med känd nätgivare finns inget
  // att fråga om alls - kortet visas inte.
  const askGrid = !d.grid_known, askBattery = !!d.has_battery;
  if (!askGrid && !askBattery) { card.hidden = true; return; }
  card.hidden = false;
  const live = d.live || {};
  const liveText = live.net_w == null ? "" :
    `<div class="note" style="margin-bottom:6px">Just nu: nätet ${effekt(live.net_w)} (${live.net_w >= 0 ? "köper" : "säljer"})` +
    `${live.pv_w != null ? ` · sol ${effekt(live.pv_w)}` : ""}` +
    `${live.battery_w != null && askBattery ? ` · batteri ${effekt(live.battery_w)} (${live.battery_w >= 0 ? "laddar" : "urladdar"})` : ""}` +
    `${live.house_w != null ? ` · huset ${effekt(live.house_w)}` : ""}. ` +
    `${live.house_w != null && live.house_w < -300
      ? "Husets förbrukning blir negativ, så ett tecken är troligen omvänt."
      : "Energibalansen går ihop, så tecknen stämmer troligen redan."}</div>`;
  const row = (key, label, on, locked) => `<div class="togglerow" style="padding:6px 0;gap:12px"><span style="flex:1 1 auto;min-width:0">${label}${locked ? `<div class="note">Låst i house_config.yaml</div>` : ""}</span>
      <label class="switch" style="flex:none"><input type="checkbox" data-sign="${key}" ${on ? "checked" : ""} ${locked ? "disabled" : ""}><span class="slider"></span></label></div>`;
  body.innerHTML = liveText +
    `<details><summary style="font-weight:700;cursor:pointer;min-height:44px">Vänd tecknet själv ▸</summary>` +
    (askGrid ? row("grid", "Vänd tecknet på nätets effekt", d.grid, d.grid_locked) : "") +
    (askBattery ? row("battery", "Vänd tecknet på batteriets effekt", d.battery, d.battery_locked) : "") +
    `</details>`;
  body.querySelectorAll("[data-sign]").forEach((cb) => cb.onchange = async () => {
    try { await postJSON("api/sign-settings", { [cb.dataset.sign]: cb.checked }); toast("Sparat - syns i Översikt inom en minut"); }
    catch (e) { cb.checked = !cb.checked; toast(userErr(e)); }
  });
}

async function mountPhoneSetting() {
  let d;
  try { d = await api("api/notify-target"); } catch (e) { return; }
  const card = document.getElementById("phonecard"), body = document.getElementById("phonebody");
  if (!card || !d) return;
  card.hidden = false;
  if (!d.ok) { body.innerHTML = `<div class="note">${esc(d.error || "")}</div>`; return; }
  if (d.env) { body.innerHTML = `<div class="note">Styrs av NOTIFY_TARGET i miljön: ${esc(d.env)}${d.stale ? " — tjänsten finns inte i Home Assistant, aviseringarna kommer inte fram" : ""}</div>`; return; }
  const opt = (v, label) => `<option value="${esc(v)}"${v === d.selected ? " selected" : ""}>${esc(label)}</option>`;
  const phones = d.phones || [];
  const grp = (label, items) => items.length ? `<optgroup label="${label}">${items.join("")}</optgroup>` : "";
  // Sparat val vars tjänst försvunnit: visa det som valt och saknat, inte som tomt val.
  const staleOpt = d.selected && !d.selected_exists
    ? `<option value="${esc(d.selected)}" selected>${esc(d.selected)} (saknas i Home Assistant)</option>` : "";
  const effNote = d.effective
    ? `<div class="note" style="margin-top:6px">Aviseringarna går till: ${esc(d.effective)}${d.stale ? " — tjänsten saknas i Home Assistant, välj en annan" : d.source === "auto" ? " (automatiskt vald, första telefonen)" : ""}</div>` : "";
  body.innerHTML = `<select id="phonesel" style="width:100%"><option value="">Första telefonen i Home Assistant${phones[0] ? " (" + esc(phones[0]) + ")" : ""}</option>${staleOpt}
      ${grp("Telefoner", phones.map((p) => opt(p, p.replace(/^mobile_app_/, ""))))}
      ${grp("Andra notify-tjänster", (d.others || []).map((p) => opt(p, "notify." + p)))}
      ${grp("Egna skript", (d.scripts || []).map((x) => opt(x.id, x.name)))}</select>${effNote}
    <div class="note" style="margin-top:6px">Ett skript anropas med variablerna <code>title</code> (rubrik) och <code>message</code> (texten), t.ex. för att skicka vidare till högtalare, Telegram eller flera telefoner.</div>
    <label style="display:flex;gap:8px;align-items:flex-start;margin-top:10px"><input type="checkbox" id="phonehome"${d.home_only ? " checked" : ""} style="margin-top:3px">
      <span>Bara till den som är hemma<br><span class="note">Aviseringar om huset går till telefonerna som är hemma enligt Home Assistant. Är ingen hemma går de till alla. Vet Home Assistant inte var någon är går de till telefonen ovan.</span></span></label>
    <button class="icobtn" id="phonesave" style="margin-top:10px">Spara</button>`;
  document.getElementById("phonesave").onclick = async () => {
    try { const j = await postJSON("api/notify-target", { target: document.getElementById("phonesel").value, home_only: document.getElementById("phonehome").checked }); toast(j.message || "Sparat"); }
    catch (e) { toast(userErr(e)); }
  };
}

function paintLogRequest(el, d) {
  if (!el) return;
  if (!d || !d.pending) { el.innerHTML = ""; return; }
  el.innerHTML = `<div class="note" style="margin-top:8px">En administratör har bett om den fullständiga loggen (14 dygn, sanerad). Den raderas efter 7 dagar.</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><button class="icobtn" type="button" data-loganswer="send">Skicka loggen</button><button class="icobtn" type="button" data-loganswer="deny">Avvisa</button></div>`;
  el.querySelectorAll("[data-loganswer]").forEach((b) => b.onclick = () => answerLogRequest(b.dataset.loganswer));
}

async function answerLogRequest(decision) {
  if (decision === "send" && !confirm("Skickar den fullständiga loggen (14 dygn, sanerad) till EnergyWizards utvecklare. Den raderas efter 7 dagar och kan bara läsas av dem. Fortsätta?")) return;
  try {
    const r = await postJSON("api/support/request", { decision });
    toast(r.ref ? "Skickat: " + r.ref : "Begäran är avvisad");
    document.querySelectorAll("#lgreq, #supportreq").forEach((el) => { el.innerHTML = ""; });
  } catch (e) { toast(userErr(e)); }
}

// #986: anonym felrapportering. Kortet visar exakt nästa rapport; först när det visats får motorn skicka.
async function mountGenomlysning() {
  const cb = document.getElementById("gltoggle"), pre = document.getElementById("glpayload"), sent = document.getElementById("glsent");
  if (!cb || !pre) return;
  const draw = (d) => {
    cb.checked = !!d.enabled;
    pre.textContent = d.payload ? JSON.stringify(d.payload, null, 2) : "{}";
    if (sent) sent.textContent = !d.enabled ? "Avstängd. Ingenting skickas." : d.last_sent ? "Senast skickad: " + String(d.last_sent).slice(0, 16).replace("T", " ") + " UTC." : d.payload ? "Inte skickad än." : "Motorn har inte räknat fram någon rapport än.";
  };
  try {
    const d = await api("api/genomlysning");
    draw(d);
    if (d.payload && !d.shown) postJSON("api/genomlysning/seen", {}).catch(() => {});
  } catch (e) { pre.textContent = "{}"; }
  cb.onchange = async () => {
    try {
      await postJSON("api/genomlysning", { enabled: cb.checked });
      toast(cb.checked ? "Felrapporteringen är på" : "Felrapporteringen är av");
      draw(await api("api/genomlysning"));
    } catch (e) { cb.checked = !cb.checked; toast(e.message); }
  };
}

async function mountHaSupport() {
  const body = document.getElementById("hasupportbody");
  if (!body) return;
  let d;
  try { d = await api("api/ha-support"); } catch (e) { body.innerHTML = `<div class="note">${esc(e.message || "")}</div>`; return; }
  const paint = (st) => {
    if (!st.ha_configured) {
      body.innerHTML = `<div class="note">Home Assistant är inte kopplat än.</div>`;
      return;
    }
    const until = st.active && st.until ? new Date(st.until).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
    const last = st.last_ref ? `<div class="note" style="margin-top:6px">Senaste ögonblicksbild: ${esc(st.last_ref)}</div>` : "";
    body.innerHTML =
      (st.active
        ? `<div class="note"><b>Åtkomsten är på</b> <span>till</span> ${esc(until)}.</div>
           <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
             <button class="icobtn" type="button" data-harevoke>Återkalla nu</button>
             <button class="icobtn" type="button" data-hasend>Skicka ögonblicksbild nu</button>
           </div>`
        : `<div style="display:flex;gap:8px;flex-wrap:wrap">
             <button class="icobtn" type="button" data-hagrant="24">Ge åtkomst i 24 timmar</button>
             <button class="icobtn" type="button" data-hagrant="168">Ge åtkomst i 7 dygn</button>
             <button class="icobtn" type="button" data-hasend>Skicka ögonblicksbild nu</button>
           </div>`) + last;
    body.querySelectorAll("[data-hagrant]").forEach((b) => b.onclick = async () => {
      if (!confirm("Supporten kan begära en ögonblicksbild med entitetsnamn och värden från Home Assistant. Inget kan styras eller ändras. Fortsätta?")) return;
      b.disabled = true;
      try { const r = await postJSON("api/ha-support/grant", { hours: Number(b.dataset.hagrant) }); toast(r.message || "Supportåtkomsten är på"); paint(r); }
      catch (e) { b.disabled = false; toast(e.message); }
    });
    body.querySelectorAll("[data-harevoke]").forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try { const r = await postJSON("api/ha-support/revoke", {}); toast(r.message || "Supportåtkomsten är av"); paint(r); }
      catch (e) { b.disabled = false; toast(e.message); }
    });
    body.querySelectorAll("[data-hasend]").forEach((b) => b.onclick = async () => {
      if (!confirm("Skickar en ögonblicksbild med entitetsnamn och värden från Home Assistant till supporten. Den sparas i 7 dagar. Fortsätta?")) return;
      b.disabled = true;
      try { const r = await postJSON("api/ha-support/send-now", {}); toast("Skickat: " + r.ref); paint(r); }
      catch (e) { b.disabled = false; toast(e.message); }
    });
  };
  paint(d);
}

async function mountSupportDiag() {
  const cb = document.getElementById("supporttoggle");
  if (!cb) return;
  mountHaSupport();
  try {
    const d = await api("api/support-diag");
    cb.checked = !!(d && d.enabled);
  } catch (e) { cb.disabled = true; cb.title = "Kunde inte läsas: " + userErr(e); }
  cb.onchange = async () => {
    try {
      await postJSON("api/support-diag", { enabled: cb.checked });
      toast(cb.checked ? "Felsökningsutdrag är på" : "Felsökningsutdrag är av");
    } catch (e) { cb.checked = !cb.checked; toast(userErr(e)); }
  };
  const ask = document.getElementById("supportapproval");
  if (!ask) return;
  try {
    const d = await api("api/support-approval");
    ask.checked = !!(d && d.approval_required);
    paintLogRequest(document.getElementById("supportreq"), d);
  } catch (e) { ask.disabled = true; ask.title = "Kunde inte läsas: " + userErr(e); }
  ask.onchange = async () => {
    try {
      const d = await postJSON("api/support-approval", { approval_required: ask.checked });
      toast(ask.checked ? "Kräv mitt godkännande är på" : "Kräv mitt godkännande är av");
      paintLogRequest(document.getElementById("supportreq"), d);
    } catch (e) { ask.checked = !ask.checked; toast(userErr(e)); }
  };
}

// Notiser: en strömbrytare per kategori (smartbox/notify_prefs.py). Sparas direkt när man slår om.
async function mountNotifyPrefs() {
  let d;
  try { d = await api("api/notify-prefs"); } catch (e) { d = null; }
  const card = document.getElementById("notifycard"), body = document.getElementById("notifybody");
  if (card && body && d && d.ok && currentPage === "installningar") {
    card.hidden = false;
    body.innerHTML = (d.categories || []).map((c) => `<div class="togglerow${c.present === false ? " row-disabled" : ""}" style="align-items:flex-start;gap:12px;padding:6px 0">
      <span style="flex:1 1 auto;min-width:0"><b>${esc(c.label)}</b><div class="note">${c.present === false ? "Finns inte i huset – notiserna är inte tillgängliga." : esc(c.desc)}</div></span>
      <label class="switch" style="flex:none"><input type="checkbox" data-notify="${esc(c.key)}" ${c.present === false ? "disabled" : ""} ${c.on && c.present !== false ? "checked" : ""}><span class="slider"></span></label></div>`).join("");
    body.querySelectorAll("[data-notify]").forEach((cb) => cb.onchange = async () => {
      try { await postJSON("api/notify-prefs", { on: { [cb.dataset.notify]: cb.checked } }); toast(cb.checked ? "Notisen är på" : "Notisen är avstängd"); }
      catch (e) { cb.checked = !cb.checked; toast(userErr(e)); }
    });
  }
  await mountLegacyNotify();
  scrollPending();
}

async function mountLegacyNotify() {
  let d;
  try { d = await api("api/notifications"); } catch (e) { return; }
  const card = document.getElementById("notifycard"), body = document.getElementById("notifybody");
  if (!card || !body || currentPage !== "installningar" || !d || !d.items || !d.items.length) return;
  card.hidden = false;
  body.insertAdjacentHTML("beforeend", d.items.map(i => `<div class="togglerow"><span>${esc(i.label)}</span><label class="switch"><input type="checkbox" class="notify-toggle" data-key="${esc(i.key)}" ${i.on ? "checked" : ""}><span class="slider"></span></label></div>`).join(""));
  body.querySelectorAll(".notify-toggle").forEach(cb => {
    cb.onchange = () => api(`api/notifications/${cb.dataset.key}`, { method: "POST", body: JSON.stringify({ value: cb.checked }) }).catch(() => { cb.checked = !cb.checked; });
  });
}

async function mountNotifyLog() {
  const slot = document.getElementById("notifylog");
  const card = document.getElementById("notifylogcard");
  if (!slot || !card || currentPage !== "installningar") return;
  const nl = await api("api/notify-log?days=7").catch(() => null);
  if (!slot.isConnected || currentPage !== "installningar" || !nl || !nl.ok || !window.EWJournal) return;
  card.hidden = false;
  slot.innerHTML = EWJournal.notifyHtml(nl);
  scrollPending();
}

// #780: rekommenderat skydd (rumsåterkoppling + ramp + tillsatsvakt). Visas i givarkortet
// (startguiden/entitetsväljaren) och på Värmepump-sidan: mjuk rekommendation när rumsgivare
// finns men återkopplingen är av, skugga först, aktivera med ett klick, och en statusrad som
// visar vilka skydd som är aktiva. Standardvärden fylls bara i för osatta nycklar (servern).
async function mountHeatFeedbackBox(el, alwaysStatus, onDone) {
  if (!el) return;
  let r;
  try { r = await api("api/heat-feedback"); } catch (e) { return; }
  const modeLabel = { av: "Av", skugga: "Skugga", "på": "På" }[r.mode] || r.mode;
  const ramp = r.ramp_active ? `${String(r.ramp_step).replace(".", ",")} °C / ${r.ramp_minutes} min` : "Av";
  const aux = r.aux_guard_active ? `${r.aux_guard_dm} <span>gradminuter</span>` : "Av";
  const status = `<div class="note" style="margin-top:8px"><span>Skydd:</span> <span>Rumsåterkoppling</span> ${modeLabel} · <span>Ramp</span> ${ramp} · <span>Tillsatsvakt</span> ${aux}</div>`;
  let box = "";
  if (r.recommend) {
    box = `<div style="margin-top:10px;padding:10px 12px;border-radius:10px;background:rgba(245,158,11,.12)">
      <b>Rekommenderat: rumsåterkoppling</b>
      <div class="note" style="margin-top:4px">Du har rumsgivare men rumsåterkopplingen är av. Den är oftast den största pris-mot-komfort-vinsten: börvärdet följer hur varmt huset faktiskt är i stället för bara värmekurvan.</div>
      <div class="note" style="margin-top:4px">Starta i skuggläge först: då loggas bara vad den hade gjort, så du ser att givaren sitter bra (inte i sol, vid kamin eller i kök) innan den styr på riktigt. Ramp och tillsatsvakt följer med som skydd när pumpen rapporterar gradminuter eller framledning.</div>
      <button class="icobtn" data-hf-rec="skugga" style="margin-top:8px">Starta rekommenderat skydd i skuggläge</button></div>`;
  } else if (r.mode === "skugga") {
    box = `<div style="margin-top:10px;padding:10px 12px;border-radius:10px;background:rgba(56,189,248,.12)">
      <b>Rumsåterkopplingen går i skuggläge</b>
      <div class="note" style="margin-top:4px">I loggen (Prio 5b) ser du så här hade det styrt, utan att pumpen påverkas. Ser det bra ut aktiverar du med ett klick.</div>
      <button class="icobtn" data-hf-rec="på" style="margin-top:8px">Aktivera rumsåterkopplingen</button></div>`;
  }
  el.innerHTML = box + (alwaysStatus || box ? status : "");
  el.querySelectorAll("[data-hf-rec]").forEach((b) => b.onclick = async () => {
    try {
      await postJSON("api/heat-feedback", { recommended: b.dataset.hfRec });
      toast("Sparat - gäller från nästa beslut (inom 15 min)");
      if (onDone) onDone(); else mountHeatFeedbackBox(el, alwaysStatus, onDone);
    } catch (e) { toast(userErr(e)); }
  });
  return r;
}

// Givare: innegivare (med korrigering och fukt), utegivare. Inget förval i koden - förslagen kommer från namnen i HA.
async function mountSensorSettings() {
  let d;
  try { d = await api("api/sensors"); } catch (e) { return; }
  const card = document.getElementById("sensorcard"), body = document.getElementById("sensorbody");
  if (!card || !d || !d.ok) { if (card && d && d.error) { card.hidden = false; body.innerHTML = `<div class="note">${esc(d.error)}</div>`; } return; }
  card.hidden = false;
  const sel = {}; ((d.selected || {}).indoor || []).forEach((x) => sel[x.entity] = x);
  const num = (v) => v == null ? "–" : `${String(v).replace(".", ",")} °C`;
  // Fuktgivaren på samma enhet hittas på namnet (…_temperature -> …_humidity)
  const humFor = (e) => { const base = e.replace(/_(temperature|temperatur|temp)(_\d+)?$/, "");
    const h = (d.humidities || []).find((x) => x.entity.startsWith(base) && /humid|fukt/.test(x.entity)); return h ? h.entity : ""; };
  const anySel = Object.keys(sel).length > 0;
  const rows = [...(d.temperatures || [])].sort((a, b) =>
    ((sel[b.entity] || b.suggest_indoor && !anySel) ? 1 : 0) - ((sel[a.entity] || a.suggest_indoor && !anySel) ? 1 : 0)
    || a.name.localeCompare(b.name, "sv")).map((t) => {
    const cur = sel[t.entity] || {};
    if (t.suggest_outdoor)            // utegivare räknas aldrig in i innetemperaturen (issue #149) - välj den nedan
      return `<div class="sensrow" data-e="${esc(t.entity)}" data-out="1" style="display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;padding:7px 0;border-top:1px solid var(--line)">
        <span style="flex:1 1 220px;min-width:0;overflow-wrap:anywhere">🌳 ${esc(t.name)} <span class="note">${num(t.value)}</span>
        <div class="note">Utegivare – räknas inte in i innetemperaturen. Välj den som utegivare nedan.</div></span></div>`;
    const on = sel[t.entity] || (!anySel && t.suggest_indoor);
    return `<div class="sensrow" data-e="${esc(t.entity)}" style="display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;padding:7px 0;border-top:1px solid var(--line)">
      <label style="display:flex;gap:8px;align-items:center;flex:1 1 220px;min-width:0"><input type="checkbox" class="senson"${on ? " checked" : ""}>
        <span style="min-width:0;overflow-wrap:anywhere">${t.suggest_indoor ? "⭐ " : ""}${esc(t.name)} <span class="note">${num(t.value)}</span></span></label>
      <label class="note" style="display:flex;gap:6px;align-items:center">Korrigering <input class="sensoff" inputmode="decimal" style="width:88px" value="${esc(cur.offset ? String(cur.offset).replace(".", ",") : "")}" placeholder="0"> °C</label>
      <input type="hidden" class="senshum" value="${esc(cur.humidity || humFor(t.entity))}"></div>`;
  }).join("");
  const temps = d.temperatures || [], selected = d.selected || {};
  const outdoor = selected.outdoor || (temps.find((t) => t.suggest_outdoor) || {}).entity || "";
  body.innerHTML = `
    <div class="note" style="margin-bottom:6px">${temps.length} temperaturgivare i Home Assistant${anySel ? "" : " - förslagen är förkryssade, kontrollera och spara"}.</div>
    <input id="sensfilter" placeholder="Sök givare…" style="width:100%;margin-bottom:6px">
    <div id="senslist" style="max-height:420px;overflow-y:auto">${rows || `<div class="note">Inga temperaturgivare hittades.</div>`}</div>
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:12px"><span class="note">Utegivare (annars används värmepumpens)</span>
      <select id="sensout"><option value="">– ingen –</option>${temps.map((t) => `<option value="${esc(t.entity)}"${t.entity === outdoor ? " selected" : ""}>${t.suggest_outdoor ? "⭐ " : ""}${esc(t.name)} (${num(t.value)})</option>`).join("")}</select></label>
    <button class="icobtn" id="senssave" style="margin-top:10px">Spara givare</button>
    <div id="senshf"></div>`;
  // Färdigt val = en rad med valda givare och deras värden.
  const inNames = (selected.indoor || []).map((x) => {
    const t = temps.find((y) => y.entity === x.entity);
    return `${(t && t.name) || x.label || x.entity} ${num(t && t.value)}`;
  });
  const outT = temps.find((t) => t.entity === selected.outdoor);
  if (typeof foldSection === "function") foldSection(body, inNames.length
    ? `Inne: ${inNames.join(", ")} · Ute: ${outT ? outT.name + " " + num(outT.value) : "–"}`
    : "Inga givare valda ännu", !inNames.length);
  // En aktiv rekommendation får inte gömmas i ihopfällningen.
  mountHeatFeedbackBox(document.getElementById("senshf")).then((r) => {
    if (r && r.recommend && body.hidden) {
      body.dataset.ppOpen = "1";
      const row = body.previousElementSibling;
      if (row && row.classList.contains("pp-fold")) paintFold(body, row);
    }
  });
  document.getElementById("sensfilter").oninput = (ev) => {
    const q = ev.target.value.toLowerCase();
    body.querySelectorAll(".sensrow").forEach((r) => r.hidden = q && !r.textContent.toLowerCase().includes(q) && !r.dataset.e.includes(q));
  };
  document.getElementById("senssave").onclick = async () => {
    const indoor = [...body.querySelectorAll(".sensrow:not([data-out])")].filter((r) => r.querySelector(".senson").checked).map((r) => {
      const t = d.temperatures.find((x) => x.entity === r.dataset.e);
      return { entity: r.dataset.e, label: (sel[r.dataset.e] || {}).label || t.name, offset: r.querySelector(".sensoff").value, humidity: r.querySelector(".senshum").value };
    });
    try {
      const j = await postJSON("api/sensors", { indoor, outdoor: document.getElementById("sensout").value });
      toast(j.message || "Sparat"); mountSensorSettings();
    } catch (e) { toast(userErr(e)); }
  };
}

async function mountPriceSettings() {
  let d, schedules = [];
  try { d = await api("api/price-settings"); } catch (e) { return; }
  const card = document.getElementById("pricecard"), body = document.getElementById("pricebody");
  if (!card || !d.ok) return;
  card.hidden = false;
  moneyCurrency = d.currency;
  moneySymbol = d.symbol;
  const field = (id, label, val, hint, mode = "decimal") => `<label style="display:flex;flex-direction:column;gap:4px;flex:1 1 170px;min-width:0">
      <span class="note">${label}</span><input id="${id}" inputmode="${mode}" value="${esc(val ?? "")}" style="width:100%">${hint ? `<span class="note" style="font-size:.78rem">${hint}</span>` : ""}</label>`;
  const ore = () => d.currency === "SEK";
  const oreVal = (v) => v == null || v === "" ? "" : String(Math.round(Number(v) * 100000) / 1000).replace(".", ",");
    // #1022: nätbolag bekräftas, inte öre/kWh. Förslag ur postnummer/ort med
    // avgifter ur bolagets publicerade prislista (källa + datum visas).
    // Inget skrivs förrän användaren trycker Bekräfta; saknas bolaget i
    // databasen sägs det rakt ut och den manuella vägen nedan finns kvar.
    const mountGridOperator = async (state = {}) => {
      const slot = document.getElementById("gridop");
      if (!slot) return;
      const q = new URLSearchParams();
      if (state.postal) q.set("postal", state.postal);
      if (state.ort) q.set("ort", state.ort);
      if (state.operator) q.set("operator", state.operator);
      q.set("fuse", state.fuse || 20);
      let g;
      try { g = await api("api/grid-operators?" + q.toString()); } catch (e) { return; }
      if (!g.ok) return;
      const tr = (s) => esc(I18N.tr(s));
      const ore = (v) => `<span data-noi18n>${esc(String(v).replace(".", ","))}</span>`;
      const prop = g.update || g.proposal;
      const confirmed = g.confirmed;
      const showForm = state.open || !confirmed || g.update;
      const propHtml = prop ? `<div style="margin-top:8px;line-height:1.6">
          <div><b data-noi18n>${esc(prop.name)}</b> · ${tr("Elområde")} <span data-noi18n>${esc(prop.area)}</span> · ${ore(prop.fuse_a)} A</div>
          <div>${tr("Överföringsavgift")} ${ore(prop.transfer_ore)} ${tr("öre/kWh")} + ${tr("Energiskatt")} ${ore(prop.tax_ore)} ${tr("öre/kWh")}</div>
          <div>${tr("Avgifter vid köp blir")} <b>${ore(prop.buy_extra_ore)} ${tr("öre/kWh")}</b> <span class="note">(${tr("Nuvarande avgifter vid köp")} ${ore(g.current_buy_extra_ore)} ${tr("öre/kWh")})</span></div>
          <div>${tr("Fast avgift")} ${ore(prop.fixed_kr_year)} ${tr("kr/år")} · ${prop.effect_kr_kw_month ? `${tr("Effektavgift")} ${ore(prop.effect_kr_kw_month)} ${tr("kr/kW och månad")}` : tr("Ingen effektavgift för villa i prislistan")}</div>
          <div class="note">${tr("Prislista gäller från")} <span data-noi18n>${esc(prop.valid_from)}</span> · <a href="${esc(prop.source_url)}" target="_blank" rel="noopener noreferrer">${tr("Källa: bolagets prislista")}</a></div>
          ${prop.next_change ? `<div class="note">${tr("Nästa ändring")} <span data-noi18n>${esc(prop.next_change.from)}</span>: ${ore(prop.next_change.buy_extra_ore)} ${tr("öre/kWh")}</div>` : ""}
          <div class="note">${tr("Elhandlarens påslag ingår inte. Det står på elavtalet och kan läggas till i fältet Avgifter vid köp nedan.")}</div>
          <button type="button" class="icobtn" id="goconfirm" style="margin-top:8px;font-weight:700">${g.update ? tr("Bekräfta nya avgifter") : tr("Bekräfta nätbolag och avgifter")}</button>
        </div>` : "";
      slot.innerHTML = `<div style="border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--card2)">
        <b>${tr("Nätbolag och nätavgift")}</b>
        ${g.update ? `<div class="hs-warn" style="margin-top:8px"><b>${tr("Avgiften har ändrats sedan du bekräftade")}</b></div>` : ""}
        ${confirmed && !g.update ? `<div class="note" style="margin-top:6px">${tr("Bekräftat nätbolag")}: <span data-noi18n>${esc(confirmed.name)}</span>, ${ore(confirmed.fuse_a)} A, ${ore(confirmed.buy_extra_ore)} ${tr("öre/kWh")} (${tr("Prislista gäller från")} <span data-noi18n>${esc(confirmed.valid_from)}</span>)</div>` : ""}
        ${showForm ? `<div class="note" style="margin-top:6px">${tr("Bekräfta ditt nätbolag, så fylls elområde och nätavgift i åt dig. Du behöver inte veta öre per kWh.")}</div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
          <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 140px;min-width:0"><span class="note">${tr("Postnummer")}</span><input id="gopostal" inputmode="numeric" value="${esc(state.postal || "")}" style="width:100%"></label>
          <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 140px;min-width:0"><span class="note">${tr("Ort")}</span><input id="goort" value="${esc(state.ort || "")}" style="width:100%"></label>
          <button type="button" class="icobtn" id="gosuggest" style="align-self:flex-end">${tr("Föreslå nätbolag")}</button>
        </div>
        ${state.searched && !g.suggested && !state.operator ? `<div class="note" style="margin-top:8px">${tr("Ditt nätbolag finns inte i databasen ännu. Fyll i avgifterna manuellt nedan, så som de står på elräkningen.")}</div>` : ""}
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
          <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 200px;min-width:0"><span class="note">${tr("Nätbolag")}</span>
            <select id="gooperator"><option value="">${tr("Välj nätbolag")}</option>${(g.operators || []).map((o) => `<option value="${esc(o.id)}"${prop && o.id === prop.operator_id ? " selected" : ""}>${esc(o.name)} (${esc(o.area)})</option>`).join("")}</select></label>
          <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 140px;min-width:0"><span class="note">${tr("Huvudsäkring")}</span>
            <select id="gofuse">${[16, 20, 25, 35, 50, 63].map((a) => `<option value="${esc(a)}"${a === (state.fuse || 20) ? " selected" : ""}>${a} A</option>`).join("")}</select></label>
        </div>
        <div class="note" style="margin-top:6px">${tr("Förslaget bygger på bolagets publicerade prislista. Kontrollera att nätbolaget stämmer med din elnätsfaktura innan du bekräftar.")}</div>
        ${propHtml}` : `<button type="button" class="icobtn" id="gochange" style="margin-top:8px">${tr("Ändra nätbolag")}</button>`}
      </div>`;
      const cur = () => ({ postal: (document.getElementById("gopostal") || {}).value || "",
        ort: (document.getElementById("goort") || {}).value || "",
        operator: (document.getElementById("gooperator") || {}).value || "",
        fuse: Number((document.getElementById("gofuse") || {}).value || 20), open: true });
      const sug = document.getElementById("gosuggest");
      if (sug) sug.onclick = () => mountGridOperator({ ...cur(), operator: "", searched: true });
      const sel = document.getElementById("gooperator");
      if (sel) sel.onchange = () => mountGridOperator(cur());
      const fus = document.getElementById("gofuse");
      if (fus) fus.onchange = () => mountGridOperator(cur());
      const chg = document.getElementById("gochange");
      if (chg) chg.onclick = () => mountGridOperator({ open: true, operator: confirmed ? confirmed.operator_id : "", fuse: confirmed ? confirmed.fuse_a : 20 });
      const conf = document.getElementById("goconfirm");
      if (conf) conf.onclick = async () => {
        try {
          await postJSON("api/grid-operators/confirm", { operator: prop.operator_id, fuse: prop.fuse_a });
          toast(I18N.tr("Sparat - nätbolag och avgifter bekräftade"));
          mountPriceSettings();
        } catch (e) { toast(userErr(e)); }
      };
    };
  const draw = () => {
    const countries = d.countries || {};
    const c = countries[d.country] || countries.SE || { areas: [] }, sym = d.symbol;
    // #1022: det ingen skrivit in är en uppskattning (landets standard) - säg det, med vad som ska rättas.
    const est = d.estimated || [];
    const estNames = { area: "elområde", buy_extra: "avgifter vid köp", vat_pct: "moms" };
    const estNote = est.length ? `<div class="hs-warn" style="margin-bottom:10px"><b>${esc(I18N.tr("Uppskattning tills du sparar"))}</b>
      <div class="note">${esc(I18N.tr("Standardvärden används för"))}: ${est.map((k) => esc(I18N.tr(estNames[k] || k))).join(", ")}. ${esc(I18N.tr("Kontrollera mot elräkningen och tryck Spara, så räknas besparingen på dina riktiga avgifter."))}</div></div>` : "";
    // #1085: vad som faktiskt används, en död prissensor och fast pris som förslag utanför Nord Pool-området.
    const num = (x) => String(x).replace(".", I18N.lang === "en" ? "." : ",");
    const usedNow = d.source === "fixed"
      ? `<div class="note" style="margin-bottom:10px"><b>${esc(I18N.tr("Elpris som används"))}:</b> ${esc(I18N.tr("fast"))} <span data-noi18n>${esc(num(d.buy_fixed))} ${esc(sym)}/kWh</span> ${esc(I18N.tr("vid köp"))} · <span data-noi18n>${esc(num(d.sell_fixed))} ${esc(sym)}/kWh</span> ${esc(I18N.tr("vid försäljning"))}</div>` : "";
    // #1085 krav 2: en fråga i klartext med tre val och exempel. Förvalet kommer
    // från servern efter land (fast i Perth, spot via sensor i Tjeckien) och är
    // markerat; inget sparas förrän användaren trycker på ett val.
    const qdef = d.price_question_default || "fixed";
    const choice = (id, key, label, example) => `<button type="button" class="icobtn" id="${id}" style="flex:1 1 180px;min-width:0;height:auto;min-height:44px;padding:10px 12px;text-align:left;justify-content:flex-start;${qdef === key ? "border-color:var(--primary);background:var(--soft);font-weight:700" : ""}"><span><span>${label}</span><br><span class="note" style="font-weight:400">${example}</span></span></button>`;
    const choices = `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
      ${choice("pfixednow", "fixed", "Fast pris", "Samma pris hela dygnet, t.ex. 0,33/kWh vid köp och 0,02 vid försäljning.")}
      ${choice("ptounow", "tou", "Tidsstyrt pris", "Olika pris olika tider, t.ex. dyrare på dagen och billigare på natten.")}
      ${choice("pspotnow", "spot", "Spotpris via sensor", "Priset följer marknaden och läses från en sensor i Home Assistant.")}
      </div>`;
    // Thailand EW-KKBMJ: vald Nord Pool-sensor i land Nord Pool inte täcker.
    // Ärlig text + fastprisfrågan, aldrig tyst prislucka.
    const sensorWarn = d.nordpool_sensor_mismatch ? `<div class="hs-warn" style="margin-bottom:10px"><b>${esc(I18N.tr("Hur betalar du för elen?"))}</b>
      <div class="note">${esc(I18N.tr("Den valda Nord Pool-sensorn täcker inte ditt land, så den kan inte ge priser här. Betalar du ett fast pris per kWh, välj det nedan."))}</div>${choices}</div>`
      : d.sensor_problem ? `<div class="hs-warn" style="margin-bottom:10px"><b>${esc(I18N.tr("Prissensorn svarar inte"))}</b>
      <div class="note"><code data-noi18n>${esc(d.sensor_problem.entity)}</code> ${esc(I18N.tr("har slutat svara i Home Assistant, så planen går inte på riktiga priser just nu. Betalar du ett fast pris kan du byta till det."))}</div>${choices}</div>`
      : d.suggest_fixed ? `<div class="hs-warn" style="margin-bottom:10px"><b>${esc(I18N.tr("Hur betalar du för elen?"))}</b>
      <div class="note">Ditt land har inget spotpris från Nord Pool och ingen prissensor hittades i Home Assistant.</div>${choices}</div>` : "";
    const pc = d.price_contract || {};
    const oreTxt = (v) => String(Math.round((v || 0) * 100000) / 1000).replace(".", ",");
    const contractNote = pc.confirmed ? "" : `<div class="hs-warn" style="margin-bottom:10px"><b>Pristilläggen är obekräftade för det här huset</b>
      <div class="note">Avgifter vid köp ${oreTxt(d.buy_extra)} öre/kWh och ersättning vid försäljning ${oreTxt(d.sell_extra_base ?? d.sell_extra)} öre/kWh kan vara standard eller kopierade från ett annat hus. Kontrollera mot din elräkning och bekräfta med ett tryck. Tills dess visas total nytta som intervall.</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
        <button type="button" class="icobtn" id="pcontract" style="font-weight:700">Detta är mitt avtal</button>
        ${(d.grid_benefit || []).map((g) => `<button type="button" class="icobtn" data-grid-benefit="${esc(g.id)}"><span data-noi18n>${esc(g.name)}</span>: nätnytta ${oreTxt(g.sell_extra_ore / 100)} öre/kWh${(g.sell_extra_schedule || []).map((r) => `, ${oreTxt(r.ore / 100)} öre/kWh från ${r.from}`).join("")}</button>`).join("")}
      </div></div>`;
    body.innerHTML = `${sensorWarn}${usedNow}${estNote}${contractNote}${d.country === "SE" ? `<div id="gridop" style="margin-bottom:12px"></div>` : ""}
      <div id="pimplausible"></div>
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 170px"><span class="note">Land</span>
          <select id="pcountry">${Object.entries(countries).map(([k, v]) => `<option value="${esc(k)}"${k === d.country ? " selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label>
        <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 170px"><span class="note">Elområde</span>
          <select id="parea">${(c.areas || []).map((a) => `<option${a === d.area ? " selected" : ""}>${esc(a)}</option>`).join("")}</select></label>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
        ${field("ptimezone", "Price timezone", d.timezone, "E.g. Australia/Sydney, Australia/Perth, Australia/Brisbane or Australia/Adelaide", "text")}
        ${field("pvat", "Moms (%)", d.vat_pct, `Standard för ${esc(c.name)}: ${String(c.vat_pct).replace(".", ",")} %`)}
        ${ore() ? field("pbuy", `<span>Avgifter vid köp</span> (<span>öre/kWh</span>, <span>inkl. moms</span>)`, oreVal(d.buy_extra), "Nätöverföring + energiskatt + elhandlarens påslag. Står det 62,7 öre på fakturan skriver du 62,7 här.")
          : field("pbuy", `<span>Avgifter vid köp</span> (${esc(sym)}/kWh, <span>inkl. moms</span>)`, d.buy_extra, "Nätöverföring + energiskatt + elhandlarens påslag")}
        ${ore() ? field("psell", `<span>Ersättning vid försäljning</span> (<span>öre/kWh</span>)`, oreVal(d.sell_extra_base ?? d.sell_extra), "Utöver spotpriset, t.ex. nätnytta. 2,1 öre betyder 2,1 här, inte 0,021.")
          : field("psell", `<span>Ersättning vid försäljning</span> (${esc(sym)}/kWh)`, d.sell_extra_base ?? d.sell_extra, "Utöver spotpriset, t.ex. nätnytta")}
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
        <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 170px;min-width:0"><span class="note">Köpavtal</span><select id="pbuymode"><option value="spot"${!["fixed", "hdo"].includes(d.buy_mode) ? " selected" : ""}>Spotpris</option><option value="fixed"${d.buy_mode === "fixed" ? " selected" : ""}>Fast pris</option>${d.country === "CZ" ? `<option value="hdo"${d.buy_mode === "hdo" ? " selected" : ""}>NT/VT enligt HDO</option>` : ""}</select></label>
        ${field("pbuyfixed", `<span>Fast inköpspris</span> (${esc(sym)}/kWh, <span>inkl. moms</span>)`, d.buy_fixed ?? "", "Är priset på räkningen komplett, med allt inräknat, skriver du det här och låter avgifterna ovan vara 0. Då läggs inget ovanpå priset.")}
        <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 170px;min-width:0"><span class="note">Säljavtal</span><select id="psellmode"><option value="spot"${d.sell_mode !== "fixed" ? " selected" : ""}>Spotpris</option><option value="fixed"${d.sell_mode === "fixed" ? " selected" : ""}>Fast pris</option></select></label>
        ${field("psellfixed", `<span>Fast försäljningspris</span> (${esc(sym)}/kWh)`, d.sell_fixed ?? "", "Slutpris enligt avtal; justeringen ovan läggs till")}
      </div>
      <div class="note">Fast pris både vid köp och försäljning behöver ingen prissensor. Annars krävs en fungerande spotprissensor för planeringen och försäljningspriset.</div>
      <details id="phdodetails" style="margin-top:12px"${d.country !== "CZ" ? " hidden" : ""}${(d.hdo_entity || d.buy_mode === "hdo") && d.country === "CZ" ? " open" : ""}><summary><b>HDO-schema och distribution</b></summary>
        <label style="display:flex;flex-direction:column;margin-top:8px"><span class="note">HDO-schema från Home Assistant</span>
          <select id="phdo"><option value="">Av</option>${schedules.map(e => `<option value="${esc(e.entity_id)}"${e.entity_id === d.hdo_entity ? " selected" : ""}>${esc(e.name)} · ${esc(e.entity_id)}</option>`).join("")}${d.hdo_entity && !schedules.some(e => e.entity_id === d.hdo_entity) ? `<option value="${esc(d.hdo_entity)}" selected>${esc(d.hdo_entity)} (otillgänglig)</option>` : ""}</select></label>
        <div id="phdostatus" class="note" role="status" hidden></div>
        <div id="phdobuy" style="margin-top:10px">
          <label style="display:flex;flex-direction:column;gap:4px"><span class="note">Priskälla för NT/VT</span><select id="phdopricesource"><option value="manual"${d.hdo_price_source !== "ha" ? " selected" : ""}>Ange priser manuellt</option><option value="ha"${d.hdo_price_source === "ha" ? " selected" : ""}>Hämta båda priserna från ČEZ HDO</option></select></label>
          <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
            ${field("pbuynt", `<span>Slutpris NT</span> (${esc(sym)}/kWh, <span>inkl. moms</span>)`, d.buy_nt ?? "", "")}
            ${field("pbuyvt", `<span>Slutpris VT</span> (${esc(sym)}/kWh, <span>inkl. moms</span>)`, d.buy_vt ?? "", "")}
          </div>
          <div class="note">Ange slutpriser inklusive moms, distribution och leverantörens avgifter. Samma gäller priser hämtade från ČEZ HDO. Inga köpavgifter, tidstariffer eller distributionspåslag läggs till i detta läge.</div>
          <div class="note">Båda priskällorna kräver HDO-schemat ovan. Saknas framtida intervall används det högre priset. Vid avbrott i Home Assistant används senast sparade NT/VT-priser.</div>
        </div>
        <details id="phdohelp" style="margin-top:8px"><summary>Hur installerar jag ČEZ HDO?</summary>
          <div class="note" style="margin-top:8px">För anslutningar hos ČEZ Distribuce. En separat Home Assistant-integration behövs; EnergyWizard installerar den inte automatiskt.</div>
          <ol class="note" style="padding-left:24px;line-height:1.6">
            <li>Öppna HACS, eller Inställningar → Marketplace i nyare Home Assistant, och sök efter ČEZ HDO. Om den saknas, lägg till Cmajda/ha_cez_distribuce som ett eget integrationsarkiv.</li>
            <li>Installera ČEZ HDO och starta om Home Assistant enligt integrationens anvisningar.</li>
            <li>Öppna Inställningar → Enheter och tjänster → Lägg till integration → ČEZ HDO. Ange anläggningens EAN och HDO-signal och slutför eventuell CAPTCHA.</li>
            <li>När HDO-schemat finns, ladda om EnergyWizard och välj anläggningens schemasensor här. Välj sedan köpavtal och fyll i motsvarande priser från din faktura.</li>
          </ol>
          <div class="note">Välj schemasensorn, inte sensorn för aktuell total elpris. För andra nätägare stöds ännu inte hämtning av HDO-schema här.</div>
          <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:8px">
            <a href="https://my.home-assistant.io/redirect/hacs_repository/?category=Integration&amp;owner=Cmajda&amp;repository=ha_cez_distribuce" target="_blank" rel="noopener noreferrer">Öppna ČEZ HDO i HACS / Marketplace</a>
            <a href="https://github.com/Cmajda/ha_cez_distribuce/wiki/User-Guide-CS" target="_blank" rel="noopener noreferrer">Installationsguide för ČEZ HDO</a>
            <a href="https://www.hacs.xyz/docs/marketplace/" target="_blank" rel="noopener noreferrer">HACS och Marketplace</a>
          </div>
        </details>
        <div id="phdodistribution" style="margin-top:8px">
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
          ${field("pnt", `<span>Distribution NT</span> (${esc(sym)}/kWh, <span>inkl. moms</span>)`, d.distribution_nt ?? "", "Endast rörlig distribution, inte elhandel")}
          ${field("pvt", `<span>Distribution VT</span> (${esc(sym)}/kWh, <span>inkl. moms</span>)`, d.distribution_vt ?? "", "Ta bort samma avgift från köpavgiften ovan")}
        </div>
        <div class="note">Använder framtida NT/VT-intervall från ČEZ HDO. Saknas schema används den högre distributionsavgiften. Fasta månadsavgifter ingår inte. HDO påverkar bara köp.</div>
        </div>
      </details>
      <label style="display:flex;gap:8px;align-items:center;margin-top:10px"><input type="checkbox" id="psellvat"${d.sell_vat ? " checked" : ""}> Moms på såld el (oftast nej för privatpersoner)</label>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
        ${field("psellfactor", "Faktor vid positivt spotpris", d.sell_factor ?? 1, "1 = oförändrat. 0,9 = du får 90 % av spotpriset.")}
        ${field("psellnegativefactor", "Faktor vid negativt spotpris", d.sell_negative_factor ?? 1, "1 = oförändrat, även när spotpriset är under noll.")}
      </div>
      <div class="note">Faktorn multiplicerar spotpriset när du säljer. De flesta ska ha 1. Tillägget ovan läggs på efteråt. Fast säljpris påverkas inte.</div>
      ${natnyttaScheduleHtml("psell", (d.sell_extra_base ?? d.sell_extra ?? 0) * 100, d.sell_extra_schedule)}
      <details id="ptoudetails" style="margin-top:12px"${d.tou_extra ? " open" : ""}><summary><b>Tidstariff</b> <span class="note">(dyrare nätavgift under höglasttid)</span></summary>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
          ${field("ptou", `Tillägg under höglast (${sym}/kWh, inkl. moms)`, d.tou_extra || "", "0 eller tomt = ingen tidstariff")}
          ${field("ptouh", "Timmar", d.tou_hours, "T.ex. 6-22 = 06:00–21:59", "text")}
          ${field("ptoum", "Månader", d.tou_months, "T.ex. 11-3 = november–mars", "text")}
        </div>
        <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="ptouwd"${d.tou_weekdays ? " checked" : ""}> Bara vardagar</label>
        <div class="note" style="margin-top:6px">Står på elräkningen eller nätbolagets sida (t.ex. Ellevio, E.ON, Vattenfall). Batteriplanen, planklockan och kostnaderna räknar med den.</div>
      </details>
      <details style="margin-top:12px"${["egen", "av"].includes((d.power_high || {}).choice) ? " open" : ""}><summary><b>Effekttariff</b> <span class="note">(höglasttid för effektvaktens gränser)</span></summary>
        <label style="display:flex;flex-direction:column;gap:4px;margin-top:8px;max-width:420px"><span class="note">Höglasttid</span>
          <select id="phchoice">
            <option value="tidstariff"${!["egen", "av"].includes((d.power_high || {}).choice) ? " selected" : ""}>Samma tider som tidstariffen (eller 07–20 vardagar nov–mars)</option>
            <option value="egen"${(d.power_high || {}).choice === "egen" ? " selected" : ""}>Egna tider</option>
            <option value="av"${(d.power_high || {}).choice === "av" ? " selected" : ""}>Ingen höglasttid</option>
          </select></label>
        <div id="phown" style="display:${(d.power_high || {}).choice === "egen" ? "block" : "none"}">
          <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px">
            ${field("phh", "Timmar", (d.power_high || {}).hours || "7-20", "T.ex. 7-20 = 07:00–19:59", "text")}
            ${field("phm", "Månader", (d.power_high || {}).months || "11-3", "T.ex. 11-3 = november–mars", "text")}
          </div>
          <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="phwd"${(d.power_high || {}).weekdays !== false ? " checked" : ""}> Bara vardagar</label>
        </div>
        <div class="note" style="margin-top:6px">Effektavgift tas efter din högsta timme under höglasttid. Står på nätbolagets sida.</div>
      </details>
      <div id="pricesrc" style="margin-top:12px"></div>
      <div id="priceexample" style="margin-top:12px;padding:10px 12px;border:1px solid var(--line);border-radius:12px;background:var(--card2);line-height:1.5">
        Exempel: spotpris <span data-noi18n>1,00 ${esc(sym)}</span> exkl. moms blir <b>${kr((d.example || {}).buy)} ${esc(sym)}/kWh</b> att köpa och <b>${kr((d.example || {}).sell)} ${esc(sym)}/kWh</b> att sälja.</div>
      <button class="icobtn" id="psave" style="margin-top:10px">Spara</button>`;
    // #1085 krav 5: ihopfällt syns priserna som faktiskt används, med Ändra-pil.
    const foldSummary = d.buy_mode === "fixed" && d.buy_fixed != null && d.buy_fixed !== ""
      ? `${I18N.tr("Elpris")}: ${I18N.tr("fast")} ${num(d.buy_fixed)} ${sym}/kWh ${I18N.tr("vid köp")} · ${
          d.sell_mode === "fixed" && d.sell_fixed != null && d.sell_fixed !== ""
            ? `${num(d.sell_fixed)} ${sym}/kWh ${I18N.tr("vid försäljning")}` : `${I18N.tr("Spotpris")} ${I18N.tr("vid försäljning")}`}`
      : `${(countries[d.country] || {}).name || d.country || ""} ${d.area || ""} · ${
          d.buy_mode === "hdo" ? "NT/VT enligt HDO" : I18N.tr("Spotpris")}`;
    if (typeof foldSection === "function") foldSection(body, foldSummary, !!(d.sensor_problem || d.suggest_fixed));
    const loadSchedules = async () => {
      if (d.country !== "CZ" || !document.getElementById("phdodetails").open) return;
      const select = document.getElementById("phdo");
      try {
        const h = await api("api/distribution-schedules");
        if (!select.isConnected || !h.ok) return;
        const selected = select.value;
        schedules = h.entities || [];
        const status = document.getElementById("phdostatus");
        status.hidden = schedules.length > 0;
        status.textContent = schedules.length ? "" : "Inget kompatibelt HDO-schema hittades. Följ installationsguiden nedan eller kontrollera din ČEZ HDO-integration.";
        if (!schedules.length) document.getElementById("phdohelp").open = true;
        select.innerHTML = `<option value="">Av</option>${schedules.map(e => `<option value="${esc(e.entity_id)}"${e.entity_id === selected ? " selected" : ""}>${esc(e.name)} · ${esc(e.entity_id)}</option>`).join("")}${selected && !schedules.some(e => e.entity_id === selected) ? `<option value="${esc(selected)}" selected>${esc(selected)} (otillgänglig)</option>` : ""}`;
        showHdoPrices();
      } catch (e) { /* keep selected entity if HA is temporarily unavailable */ }
    };
    const showHdoPrices = () => {
      const fromHa = document.getElementById("phdopricesource").value === "ha";
      const row = schedules.find(e => e.entity_id === document.getElementById("phdo").value);
      for (const [id, key] of [["pbuynt", "nt"], ["pbuyvt", "vt"]]) {
        const input = document.getElementById(id);
        input.disabled = fromHa;
        if (fromHa) input.value = row && row[key] != null && Number.isFinite(Number(row[key])) ? row[key] : "";
      }
    };
    document.getElementById("phdopricesource").onchange = showHdoPrices;
    document.getElementById("phdo").onchange = showHdoPrices;
    document.getElementById("phdodetails").ontoggle = loadSchedules;
    showHdoPrices();
    if (d.country === "CZ" && d.hdo_entity) loadSchedules();
    for (const [mode, fixed] of [["pbuymode", "pbuyfixed"], ["psellmode", "psellfixed"]]) {
      const select = document.getElementById(mode), field = document.getElementById(fixed).parentElement;
      const show = () => {
        field.style.display = select.value === "fixed" ? "flex" : "none";
        if (mode === "psellmode") d.sell_mode = select.value;
        document.getElementById("priceexample").hidden = d.buy_mode !== "spot" || d.sell_mode !== "spot" || select.value !== "spot";
        if (mode === "pbuymode") {
          d.buy_mode = select.value;
          const hdo = d.country === "CZ" && select.value === "hdo";
          document.getElementById("phdobuy").hidden = !hdo;
          document.getElementById("phdodistribution").hidden = hdo;
          document.getElementById("priceexample").hidden = d.buy_mode !== "spot" || d.sell_mode !== "spot";
          document.getElementById("ptoudetails").hidden = hdo;
          document.getElementById("pbuy").parentElement.style.display = hdo ? "none" : "flex";
          if (hdo) document.getElementById("phdodetails").open = true;
        }
      };
      select.onchange = show; show();
    }
    document.getElementById("pcountry").onchange = (e) => {
      const k = e.target.value, cc = d.countries[k];
      if (k !== d.country && (d.buy_extra || d.sell_extra || (d.sell_extra_schedule || []).length) &&
          !confirm("Byta land? Dina avgifter (köp-/säljextra och nätnytta-schema) nollställs till det nya landets standard och måste fyllas i igen. Inget sparas förrän du trycker Spara.")) {
        e.target.value = d.country; return;
      }
      Object.assign(d, { country: k, area: cc.areas[0], vat_pct: cc.vat_pct, currency: cc.currency, symbol: cc.symbol, timezone: cc.timezone,
        buy_mode: k !== "CZ" && d.buy_mode === "hdo" ? "spot" : d.buy_mode,
        buy_extra: k === "SE" ? 0.62675 : 0, sell_extra: k === "SE" ? 0.02125 : 0,
        sell_extra_base: k === "SE" ? 0.02125 : 0, sell_extra_schedule: [] });
      draw();
      mountPriceSource("pricesrc", d.country);
    };
    natnyttaScheduleWire(body, "psell");
    const pcontract = document.getElementById("pcontract");
    if (pcontract) pcontract.onclick = async () => {
      try { await postJSON("api/price-contract/confirm", {}); toast("Sparat - pristilläggen är bekräftade"); mountPriceSettings(); }
      catch (e) { toast(userErr(e)); }
    };
    body.querySelectorAll("[data-grid-benefit]").forEach((btn) => btn.onclick = async () => {
      try { await postJSON("api/price-contract/confirm", { grid_benefit: btn.dataset.gridBenefit });
            toast("Sparat - nätnyttan är bekräftad"); mountPriceSettings(); }
      catch (e) { toast(userErr(e)); }
    });
    if (d.country === "SE") mountGridOperator();
    document.getElementById("phchoice").onchange = (e) => { document.getElementById("phown").style.display = e.target.value === "egen" ? "block" : "none"; };
    const fixNow = document.getElementById("pfixednow");
    if (fixNow) fixNow.onclick = () => {
      // #1085 ett tryck: finns fasta priser redan sparade byter knappen direkt och sparar.
      // Saknas priserna kan inget gissas - då öppnas fälten så användaren skriver dem.
      const saved = d.buy_fixed != null && d.buy_fixed !== "" && d.sell_fixed != null && d.sell_fixed !== "";
      Object.assign(d, { buy_mode: "fixed", sell_mode: "fixed", sensor_problem: null, suggest_fixed: false });
      draw();
      if (saved) { document.getElementById("psave").click(); return; }
      const f = document.getElementById("pbuyfixed");
      if (f) { f.scrollIntoView({ block: "center" }); f.focus(); }
    };
    const touNow = document.getElementById("ptounow");
    if (touNow) touNow.onclick = () => {
      // Tidsstyrt = fast grundpris + tillägg under dyra timmar (tidstariffen).
      // Inget sparas förrän användaren fyllt i priserna och tryckt Spara.
      Object.assign(d, { buy_mode: "fixed", sell_mode: "fixed", sensor_problem: null, suggest_fixed: false });
      draw();
      const det = document.getElementById("ptoudetails");
      if (det) det.open = true;
      const f = document.getElementById("pbuyfixed");
      if (f) { f.scrollIntoView({ block: "center" }); f.focus(); }
    };
    const spotNow = document.getElementById("pspotnow");
    if (spotNow) spotNow.onclick = () => {
      // Spot via sensor: visa sensorvalet, ändra och spara inget i tysthet.
      const slot = document.getElementById("pricesrc");
      if (slot) slot.scrollIntoView({ block: "center" });
      const sel = document.getElementById("psrc");
      if (sel) sel.focus();
    };
    const confirmHigh = new Set();
    document.getElementById("psave").onclick = async () => {
      const v = (id) => (document.getElementById(id) || {}).value;
      const money = (id) => { const raw = String(v(id) ?? "").trim().replace(",", ".");
        return ore() && raw !== "" && Number.isFinite(Number(raw)) ? String(Number(raw) / 100) : v(id); };
      try {
        await postJSON("api/price-settings", { country: v("pcountry"), area: v("parea"), timezone: v("ptimezone"), vat_pct: v("pvat"), buy_extra: money("pbuy"),
          buy_mode: v("pbuymode"), buy_fixed: v("pbuyfixed"), sell_mode: v("psellmode"), sell_fixed: v("psellfixed"),
          hdo_entity: v("phdo"), distribution_nt: v("pnt"), distribution_vt: v("pvt"),
          buy_nt: v("pbuynt"), buy_vt: v("pbuyvt"), hdo_price_source: v("phdopricesource"),
          sell_extra: money("psell"), sell_extra_schedule: natnyttaScheduleCollect(body, "psell"),
          sell_vat: document.getElementById("psellvat").checked,
          sell_factor: v("psellfactor"), sell_negative_factor: v("psellnegativefactor"),
          tou_extra: v("ptou"), tou_hours: v("ptouh"), tou_months: v("ptoum"), tou_weekdays: document.getElementById("ptouwd").checked,
          power_high: { choice: v("phchoice"), hours: v("phh"), months: v("phm"), weekdays: document.getElementById("phwd").checked },
          confirm_high: [...confirmHigh] });
        toast("Sparat - priser och kostnader räknas om inom en minut");
        mountPriceSettings();
      } catch (e) {
        const x = e.data || {};
        const slot = document.getElementById("pimplausible");
        const implIds = { buy_fixed: "pbuyfixed", sell_fixed: "psellfixed", buy_extra: "pbuy", sell_extra: "psell",
          tou_extra: "ptou", distribution_nt: "pnt", distribution_vt: "pvt", buy_nt: "pbuynt", buy_vt: "pbuyvt" };
        if (x.suggest != null && slot && implIds[x.field]) {
          // #1085: "Menar du 0,33?" med ett tryck åt båda hållen, inget sparas förrän användaren valt.
          // Gäller även avgiftsfälten (33 i avgift är samma fel som 33 i fast pris).
          const id = implIds[x.field];
          slot.innerHTML = `<div class="hs-warn" style="margin-bottom:10px"><b>${esc(I18N.tr("Menar du"))} <span data-noi18n>${esc(num(x.suggest))}</span>?</b>
            <div class="note">${esc(I18N.tr("Priset är ovanligt högt för valutan. Skrev du cent eller öre i stället för hela valutan?"))}</div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
              <button type="button" class="icobtn" id="pimpyes" style="font-weight:700">${esc(I18N.tr("Ja, använd"))} <span data-noi18n>${esc(num(x.suggest))}</span></button>
              <button type="button" class="icobtn" id="pimpno">${esc(I18N.tr("Nej, beloppet stämmer"))}</button></div></div>`;
          document.getElementById("pimpyes").onclick = () => {
            // Köp-/säljavgift visas i öre för SEK: förslaget är i kronor, fältet ska ha öre.
            const shown = ore() && (x.field === "buy_extra" || x.field === "sell_extra") ? x.suggest * 100 : x.suggest;
            document.getElementById(id).value = num(Math.round(shown * 100000) / 100000);
            slot.innerHTML = ""; document.getElementById("psave").click(); };
          document.getElementById("pimpno").onclick = () => { confirmHigh.add(x.field); slot.innerHTML = ""; document.getElementById("psave").click(); };
          slot.scrollIntoView({ block: "center" });
          return;
        }
        toast(userErr(e));
      }
    };
  };
  draw();
  mountPriceSource("pricesrc", d.country);
}

// Priskälla: en prissensor i Home Assistant (Nord Pool, ENTSO-e, EPEX Spot, Energi Data Service, Octopus, Amber ...)
// eller standard (elprisetjustnu.se, bara Sverige). Visas både under Inställningar och i entitetsväljaren.
async function mountPriceSource(slotId, country) {
  const slot = document.getElementById(slotId);
  if (!slot) return;
  slot.innerHTML = `<div class="note">Letar efter prissensorer i Home Assistant…</div>`;
  let d;
  try { d = await api("api/price-entities"); } catch (e) { slot.innerHTML = `<div class="note">Priskällan kunde inte läsas just nu (${esc(userErr(e))}). Inget har ändrats - försök igen om en stund.</div>`; return; }
  if (!slot.isConnected) return;                           // fliken byttes medan hämtningen pågick
  // #392: Nord Pools öppna portal täcker de här länderna - där behövs ingen prissensor i HA
  const npAuto = ["NO", "DK", "FI", "EE", "LV", "LT", "DE", "NL", "BE", "AT", "FR", "PL", "GB"].includes(country);
  const opts = [`<option value="">${!country ? "Standard: hämtas från landet i Home Assistant (Sverige antas inte)" : country !== "SE" ? (npAuto ? "Standard: Nord Pool (automatiskt)" : "Ingen vald") : "Standard: elprisetjustnu.se (Sverige)"}</option>`]
    .concat((d.entities || []).map((e) => `<option value="${esc(e.entity_id)}"${e.entity_id === d.selected ? " selected" : ""}>${esc(e.name)} · ${esc(e.integration)}${e.unit ? " · " + esc(e.unit) : ""}</option>`))
    // Vald sensor som inte (längre) finns i HA: visa den som vald i stället för att väljaren tyst visar standard
    .concat(d.selected && !(d.entities || []).some((e) => e.entity_id === d.selected)
      ? [`<option value="${esc(d.selected)}" selected>${esc(d.selected)} · hittas inte i Home Assistant</option>`] : []);
  slot.innerHTML = `
    <label style="display:flex;flex-direction:column;gap:4px"><span class="note">Priskälla (spotpriset per kvart/timme)</span>
      <select id="psrc" style="max-width:100%">${opts.join("")}</select></label>
    ${d.auto ? `<div class="note" style="margin-top:4px">Prissensorn är vald automatiskt. Välj en annan om du vill och tryck Använd priskällan.</div>` : ""}
    ${npAuto ? `<div class="note" style="margin-top:4px">Spotpriset hämtas automatiskt från Nord Pool. Välj en prissensor bara om du hellre vill använda din elleverantörs pris. Slutar sensorn fungera tar Nord Pool över.</div>` : ""}
    <div class="note" style="margin-top:4px">${(d.entities || []).length ? `${d.entities.length} prissensor${d.entities.length > 1 ? "er" : ""} hittades i Home Assistant.`
      : npAuto ? `Ingen prissensor hittades i Home Assistant. Det behövs inte.` : `Ingen prissensor hittades. Installera t.ex. <a href="https://github.com/custom-components/nordpool" target="_blank" rel="noopener">Nord Pool</a>,
        <a href="https://github.com/JaccoR/hass-entso-e" target="_blank" rel="noopener">ENTSO-e</a> (hela Europa),
        Energi Data Service (Danmark) eller Octopus Energy (Storbritannien) i Home Assistant och skanna igen.`}</div>
    ${country === "CZ" ? `<div class="note">Råa OTE-spotpriser är normalt utan moms. Kontrollera om den valda sensorn redan inkluderar moms innan du sparar.</div>` : ""}
    ${country === "AU" ? `<div class="note">Australia: Amber Electric prices are read from Home Assistant (NEM states). Perth/WA is not on the NEM - most homes there are on a Synergy flat or time-of-use plan, so set country AU, timezone Australia/Perth and your fixed/ToU rates under price settings; without a price sensor EnergyWizard cannot plan against wholesale prices there yet.</div>` : ""}
    <div id="psrcsensor"${d.selected ? "" : " hidden"}>
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="psrcvat"${d.includes_vat ? " checked" : ""}>
      Priset i sensorn är redan inklusive moms (Nord Pool från HACS och Octopus brukar vara det, Home Assistants inbyggda Nord Pool, ENTSO-e och EPEX inte)</label>
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:8px">Publicerade priser
      <select id="psrcfinal">
        <option value="auto"${d.final === "auto" ? " selected" : ""}>Automatiskt (Amber uppdateras var 5:e minut)</option>
        <option value="true"${d.final === "true" ? " selected" : ""}>Slutgiltiga när de publicerats (dagen före-priser)</option>
        <option value="false"${d.final === "false" ? " selected" : ""}>Uppdatera aktuella och kommande priser var 5:e minut</option>
      </select></label>
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:8px">Sensor för aktuellt pris (valfri)
      <input id="psrccurrent" value="${esc(d.current_entity || "")}" placeholder="sensor.amber_general_price">
      <span class="note">Använd det aktuella priset, inte prognosen. Ambers motsvarande _price-sensor provas automatiskt. Välj den här om den har bytt namn.</span></label>
    </div>
    <button class="icobtn" id="psrcsave" style="margin-top:8px">Använd priskällan</button>`;
  // Moms, publicering och aktuellt pris gäller bara en vald prissensor i HA
  slot.querySelector("#psrc").onchange = (e) => { slot.querySelector("#psrcsensor").hidden = !e.target.value; };
  slot.querySelector("#psrcsave").onclick = async () => {
    try { await postJSON("api/price-source", { ha_entity: slot.querySelector("#psrc").value, includes_vat: slot.querySelector("#psrcvat").checked,
      final: slot.querySelector("#psrcfinal").value, current_entity: slot.querySelector("#psrccurrent").value });
      toast("Priskällan sparad - priserna hämtas om inom en minut"); }
    catch (e) { toast(userErr(e)); }
  };
}

async function mountBatteryPowerTest() {
  let d;
  try { d = await api("api/battery-power-test"); } catch (e) { return; }
  if (!d.has_battery) return;
  document.getElementById("batpowercard").hidden = false;
  const kw = (w) => (w == null ? "ej uppmätt" : effekt(w));
  const draw = () => {
    const r = d.result || {}, v = d.valid_w || {}, s = d.status;
    const line = (k, name) => `${name}: <b>${kw(v[k])}</b> (tak ${effekt(d.max_w[k])})` +
      (r[k] && v[k] == null ? ` <span class="note">senast ${esc(String(r[k].at).slice(0, 10))}, för gammalt</span>` : r[k] && v[k] != null ? ` <span class="note">${esc(String(r[k].at).replace("T", " ").slice(0, 16))}${r[k].limited ? ", begränsat av säkringen" : ""}</span>` : "");
    let html = `<div>${line("charge", "Laddning")}</div><div>${line("discharge", "Urladdning")}</div>`;
    if (s && s.state === "running") html += `<div class="note" style="margin-top:6px">⏳ Provet pågår${(s.steps || []).length ? ": " + esc(s.steps.map((x) => x.note || x.name).filter(Boolean).join(" ")) : ""}</div>`;
    else if (s && s.summary) html += `<div class="note" style="margin-top:6px">${esc(s.summary)} ${(s.steps || []).map((x) => esc(x.note || "")).join(" ")}</div>`;
    document.getElementById("batpowerbody").innerHTML = html;
    const busy = (s && s.state === "running") || d.requested;
    const btn = document.getElementById("batpowerrun");
    btn.disabled = busy || !d.can_run;
    document.getElementById("batpowernote").textContent = d.can_run ? "Det automatiska provet hoppas över när den uppmätta effekten redan når taket (max_power_w i house_config.yaml)."
      : "Slå på styrning av batteriet först (battery: control: styr). Provet skickar riktiga kommandon.";
  };
  const nightly = document.getElementById("batpowernight"), tm = document.getElementById("batpowertime");
  nightly.checked = d.enabled; tm.value = d.time;
  draw();
  nightly.onchange = async () => { try { await postJSON("api/battery-power-test/settings", { enabled: nightly.checked }); toast("Sparat"); } catch (e) { nightly.checked = !nightly.checked; toast(userErr(e)); } };
  tm.onchange = async () => { try { await postJSON("api/battery-power-test/settings", { time: tm.value }); toast("Sparat"); } catch (e) { tm.value = d.time; toast(userErr(e)); } };
  document.getElementById("batpowerrun").onclick = async () => {
    if (!confirm("Provet laddar och laddar ur batteriet med full effekt i ca 10 minuter och pausar billaddningen. Urladdningen säljer till nätet. Starta?")) return;
    try { await postJSON("api/battery-power-test/start", { confirm: true }); d.requested = true; draw(); toast("Provet startar inom några sekunder"); } catch (e) { toast(userErr(e)); }
  };
  const poll = async () => {
    if (!document.getElementById("batpowercard")) return;
    try { d = await api("api/battery-power-test"); draw(); } catch (_) {}
    setTimeout(poll, (d.status && d.status.state === "running") || d.requested ? 5000 : 60000);
  };
  setTimeout(poll, 5000);
}

async function mountBatteryPlanSettings() {
  let d;
  try { d = await api("api/battery-plan-settings"); } catch (e) { return; }
  if (!d.has_battery) return;
  document.getElementById("batplancard").hidden = false;
  const draw = () => {
    document.getElementById("batstyle").innerHTML = d.styles.map((k) =>
      `<button class="icobtn${k === d.style ? " on" : ""}" data-style="${k}" style="${k === d.style ? "outline:2px solid var(--acc)" : ""}">${esc(BAT_STYLES[k][0])}</button>`).join("");
    document.getElementById("batstyledesc").textContent = BAT_STYLES[d.style][1];
    document.querySelectorAll("#batstyle [data-style]").forEach((b) => b.onclick = async () => {
      try { await postJSON("api/battery-plan-settings", { style: b.dataset.style }); d.style = b.dataset.style; draw(); toast("Sparat - gäller från nästa plan (inom 15 min)"); }
      catch (e) { toast(userErr(e)); }
    });
  };
  draw();
  const cb = document.getElementById("batexport");
  cb.checked = d.allow_export;
  const support = document.getElementById("batsupportarbitrage");
  support.checked = d.support_arbitrage;
  support.disabled = !cb.checked;
  cb.onchange = async () => {
    try {
      await postJSON("api/battery-plan-settings", { allow_export: cb.checked });
      support.disabled = !cb.checked;
    } catch (_) {
      cb.checked = !cb.checked;
    }
  };
  support.onchange = async () => {
    support.disabled = true;
    try {
      await postJSON("api/battery-plan-settings", { support_arbitrage: support.checked });
      toast("Sparat - gäller från nästa plan (inom 15 min)");
    } catch (e) {
      support.checked = !support.checked;
      toast(userErr(e));
    } finally {
      support.disabled = !cb.checked;
    }
  };
  const floorNote = document.getElementById("batfloornote");
  if (floorNote) {
    const tr = (t) => (typeof window !== "undefined" && window.I18N) ? I18N.tr(t) : t;
    if (d.device_min_soc != null && d.discharge_floor_source === "device") {
      floorNote.textContent = tr("Växelriktarens egen minsta laddnivå är") + " " + d.device_min_soc + " % (" +
        tr(d.device_min_soc_source === "driver" ? "rapporterad av drivrutinen" : "angiven i konfigurationen") + "). " +
        tr("Planen räknar därför aldrig med urladdning under") + " " + d.discharge_floor_soc + " %, " +
        tr("även om reservnivån är") + " " + d.user_reserve_soc + " %.";
    } else if (d.device_min_soc != null) {
      floorNote.textContent = tr("Växelriktarens egen minsta laddnivå är") + " " + d.device_min_soc + " %. " +
        tr("Din reservnivå plus marginal") + " (" + d.discharge_floor_soc + " %) " + tr("är högre och gäller.");
    } else {
      floorNote.textContent = tr("Växelriktaren rapporterar ingen egen minsta laddnivå - reservnivån gäller. Kan den inte läsas kan den anges som device_min_soc under battery i house_config.yaml.");
    }
  }
  const fullSel = document.getElementById("batfullcharge");
  const fullStatus = document.getElementById("batfullstatus");
  const drawFull = () => {
    if (!fullSel || !fullStatus) return;
    const fc = d.full_charge || {};
    fullSel.value = String(fc.interval_days ?? 0);
    const tr = (t) => (typeof window !== "undefined" && window.I18N) ? I18N.tr(t) : t;
    const fmtDate = (ts) => ts ? new Date(ts * 1000).toLocaleDateString(((window.I18N && window.I18N.locale) || "sv-SE")) : null;
    const parts = [];
    if (fc.text) parts.push(tr(fc.text));
    parts.push(fc.last_full_at ? `${tr("Senaste fulla laddning")}: ${fmtDate(fc.last_full_at)}` : tr("Ingen full laddning registrerad än"));
    if (fc.interval_days && fc.next_due_at) parts.push(`${tr("Nästa fulla laddning")}: ${fmtDate(fc.next_due_at)}`);
    fullStatus.textContent = parts.join(" · ");
  };
  drawFull();
  if (fullSel) fullSel.onchange = async () => {
    try {
      const value = Number(fullSel.value);
      await postJSON("api/battery-plan-settings", { full_charge_interval_days: value });
      d.full_charge = { ...(d.full_charge || {}), interval_days: value };
      drawFull(); toast("Sparat - gäller från nästa plan (inom 15 min)");
    } catch (e) { drawFull(); toast(userErr(e)); }
  };
  const wear = document.getElementById("batwearore");
  wear.value = d.wear_ore_per_kwh ?? "";
  wear.placeholder = d.wear_default_ore_per_kwh ?? "";
  wear.onchange = async () => {
    try {
      const value = String(wear.value).trim();
      const result = await postJSON("api/battery-plan-settings", { wear_ore_per_kwh: value === "" ? null : Number(value) });
      d.wear_ore_per_kwh = result.battery_wear_ore_per_kwh !== undefined ? result.battery_wear_ore_per_kwh : (value === "" ? null : Number(value)); wear.value = d.wear_ore_per_kwh ?? ""; toast("Sparat - gäller från nästa plan (inom 15 min)");
    } catch (e) { wear.value = d.wear_ore_per_kwh ?? ""; toast(userErr(e)); }
  };
  for (const [id, key] of [["batnormalmax", "normal_max_soc"], ["batreservebuffer", "discharge_buffer_soc"]]) {
    const input = document.getElementById(id);
    input.value = d[key];
    input.onchange = async () => {
      try {
        const value = String(input.value).trim();
        if (!value || !Number.isFinite(Number(value))) throw new Error("Ogiltiga batterigränser");
        const result = await postJSON("api/battery-plan-settings", { [key]: Number(value) });
        d[key] = result[key]; input.value = d[key]; toast("Sparat");
      } catch (e) { input.value = d[key]; toast(userErr(e)); }
    };
  }
}

function mountLangSelect(slotId, saveForInstall) {
  const slot = document.getElementById(slotId);
  if (!slot || !window.I18N) return;
  I18N.ready.then(() => {
    slot.innerHTML = I18N.selectHtml(slotId + "_sel");
    document.getElementById(slotId + "_sel").onchange = async (e) => {
      const lang = e.target.value;
      if (saveForInstall) { try { await postJSON("api/setup/language", { language: lang }); } catch (err) { /* bara den här enheten */ } }
      I18N.set(lang);
    };
  });
}

// Värmepumpens mätvärden (frekvens, el, framledning/retur och COP). Visas bara de som pumpen faktiskt ger.
function pumpCardHtml(p) {
  if (!p) return "";
  const tiles = [];
  const tile = (label, value) => tiles.push(`<div><div class="note">${label}</div><div style="font-size:1.25rem;font-weight:700">${value}</div></div>`);
  const dutyName = { heat: "Värme", hot_water: "Varmvatten", other: "Övrigt" };
  if (p.compressor_running != null) tile("Kompressor", Number(p.compressor_running) ? "Går" : "Vilar");
  if (Number(p.hgw_running)) tile("Drift", p.hgw_estimated ? "HGW (beräknad)" : "HGW");
  else if (p.duty && dutyName[p.duty]) tile("Drift", dutyName[p.duty]);
  if (p.hgw_running != null) tile(p.hgw_estimated ? "HGW (beräknad)" : "HGW", Number(p.hgw_running) ? "Körs" : "Ej sedd");
  if (p.compressor_frequency_hz != null) tile("Frekvens", `${fmt(p.compressor_frequency_hz, 0, "")} Hz`);
  if (p.compressor_power_w != null) tile("El in", `${fmt(p.compressor_power_w, 0, "")} W${p.compressor_power_source ? ` <span class="note">(${esc(p.compressor_power_source)})</span>` : ""}`);
  if (p.forward_temp != null) tile("Framledning", fmt(p.forward_temp, 1, "°C"));
  if (p.return_temp != null) tile("Retur", fmt(p.return_temp, 1, "°C"));
  if (p.cop_1h != null) tile("COP, senaste timmen", fmt(p.cop_1h, 1, ""));
  else if (p.cop_est != null) tile("COP (skattad)", fmt(p.cop_est, 1, ""));
  if (!tiles.length && !p.today) return "";
  const hour = p.heat_produced_kwh_1h != null && p.electric_used_kwh_1h != null
    ? `<div class="note" style="margin-top:10px">Senaste timmen: ${fmt(p.heat_produced_kwh_1h, 2, "")} kWh värme för ${fmt(p.electric_used_kwh_1h, 2, "")} kWh el (pumpens egen energilogg).</div>` : "";
  const today = p.today;
  const todayLine = today
    ? `<div class="note" style="margin-top:10px">Idag: ${fmt(today.heat_kwh, 1, "")} kWh värme, ${fmt(today.hot_water_kwh, 1, "")} kWh varmvatten, ${fmt(today.other_kwh, 1, "")} kWh övrigt.</div>` : "";
  return `<div class="card" style="margin-bottom:16px"><h2>📈 Just nu</h2>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:14px;margin-top:8px">${tiles.join("")}</div>${hour}${todayLine}</div>`;
}

// Driftläge som färgremsa: en ruta per tio minuter. Tillsatsen (elpatron) är röd så att den syns direkt.
const PUMP_MODES = { aux2: ["Tillsats 2", "#b91c1c"], aux1: ["Tillsats 1", "#f97316"], hgw: ["HGW (hetgas)", "#0e7490"], hotwater: ["Varmvatten", "#2563eb"],
                     heat: ["Värme", "#16a34a"], other: ["Övrigt", "#64748b"], idle: ["Vilar", "#9ca3af"] };
async function loadPumpModes() {
  const el = document.getElementById("pumpmodes");
  if (!el) return;
  try {
    const d = await api("api/pump-modes?hours=24");
    if (!d.ok || !d.slots.length) { el.querySelector(".note").textContent = "Ingen data än."; return; }
    const step = Number(d.step_s), t0 = Number(d.slots[0].t), t1 = Number(d.slots[d.slots.length - 1].t);
    if (!(step > 0) || !isFinite(t0) || !isFinite(t1) || t1 < t0 || (t1 - t0) / step > 5000) { el.querySelector(".note").textContent = "Driftläget kunde inte visas (ogiltig tidsdata)."; return; }
    const byT = {}; d.slots.forEach((s) => { byT[s.t] = s; });
    let cells = "";
    const secs = {};
    for (let t = t0; t <= t1; t += step) {
      const s = byT[t], m = s ? s.m : null, def = m ? PUMP_MODES[m] : null;
      if (m) secs[m] = (secs[m] || 0) + step;
      const hh = new Date(t * 1000).toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE"), { hour: "2-digit", minute: "2-digit" });
      cells += `<span title="${hh} ${def ? def[0] + (s.pct != null ? " " + Math.round(s.pct) + " %" : "") : "ingen data"}" style="flex:1 1 0;min-width:1px;background:${def ? def[1] : "transparent"}"></span>`;
    }
    const lab = (t) => new Date(t * 1000).toLocaleTimeString(((window.I18N && window.I18N.locale) || "sv-SE"), { hour: "2-digit", minute: "2-digit" });
    const dur = (s) => (s >= 3600 ? Math.floor(s / 3600) + " h " : "") + Math.round((s % 3600) / 60) + " min";
    const legend = Object.keys(PUMP_MODES).filter((k) => (k !== "aux2" || d.has_aux) && (k !== "hgw" || d.has_hgw) && (k !== "other" || secs[k])).map((k) =>
      `<span style="white-space:nowrap;margin-right:12px"><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${PUMP_MODES[k][1]};margin-right:4px"></span><span>${PUMP_MODES[k][0]}</span>${secs[k] ? " " + dur(secs[k]) : ""}</span>`).join("");
    const aw = d.aux_week, awh = aw ? (aw.minutes >= 60 ? Math.floor(aw.minutes / 60) + " h " : "") + (aw.minutes % 60) + " min" : "";
    const auxLine = aw ? `<div style="margin:6px 0 2px;padding:8px 10px;border-radius:10px;background:${aw.minutes ? "rgba(239,68,68,.12)" : "rgba(34,197,94,.12)"}">
      <b>Tillsats senaste 7 dagarna: ${aw.minutes ? awh : "ingen"}</b>${aw.minutes ? ` <span class="note">· ca ${aw.kwh.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} kWh · ca ${aw.cost.toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${moneyUnit()} (uppskattat)</span>` : ""}
      <div class="note">Mätt sedan ${aw.since.slice(0, 10)}.</div></div>` : "";
    el.innerHTML = `<h2>🔥 Driftläge, senaste 24 timmarna</h2>${auxLine}
      <div style="display:flex;height:34px;border-radius:6px;overflow:hidden;background:var(--card-2,#eee);margin-top:8px">${cells}</div>
      <div style="display:flex;justify-content:space-between" class="note"><span>${lab(t0)}</span><span>${lab(t1)}</span></div>
      <div class="note" style="margin-top:6px">${legend}</div>
      ${d.has_aux ? "" : `<div class="note" style="margin-top:6px">Tillsats visas bara för pumpar som rapporterar den (Thermia Diplomat via Husdata). Historiken börjar när funktionen kom.</div>`}`;
  } catch (e) { el.querySelector(".note").textContent = "Kunde inte läsa driftläget."; }
}

async function renderVarmepump() {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  const d = await api("api/overview");
  if (!d.ok) { main.innerHTML = `<div class="placeholder">${esc(d.error || "Kunde inte läsa data")}</div>`; return; }
  main.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">♨️ Värmepump</div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:12px;margin-top:10px">
        <div><div class="note">Ute</div><div style="font-size:1.4rem;font-weight:700">${fmt(d.outdoor_temp, 1, "°C")}</div></div>
        <div><div class="note">Inne (mål ${fmt(d.indoor_target, 1, "°C")})</div><div style="font-size:1.4rem;font-weight:700">${fmt(d.indoor_temp, 1, "°C")}</div></div>
        ${(d.rooms || []).map(r => `<div><div class="note">${esc(r.name)}</div><div style="font-size:1.4rem;font-weight:700">${fmt(r.temp, 1, "°C")}</div></div>`).join("")}
      </div>
    </div>
    ${pumpCardHtml(d.pump)}
    <div class="card" style="margin-bottom:16px" id="pumpmodes"><h2>🔥 Driftläge, senaste 24 timmarna</h2><div class="note">Laddar…</div></div>
    <div class="card" style="margin-bottom:16px">
      <h2>🔋 Varmvattenberedaren som värmebatteri</h2>
      <div class="note">${d.heat_battery ? `Laddas till ${d.heat_battery.ceiling.toFixed(0)}°C när elen är billig eller solen räcker - töms (kompressorn vilar) när elen är dyr.` : "Varmvattnets start- och stopptemperatur syns inte än, så laddnivån kan inte visas. Kontrollera att värmepumpens varmvattenentiteter är valda i installationen."}</div>
      ${hotWaterSensorsHtml(d.hot_water)}
      ${d.heat_battery ? "" : `<div class="note" style="margin-top:8px"><span>Varmvattengivarna (topp, laddning och startgivare) väljs var för sig i installationen. Laddnivån räknas mot start- och stoppbörvärdena, som är egna number-entiteter i Home Assistant - utan dem visas givarna men ingen laddnivå.</span> <a href="${hotWaterHelpUrl()}" target="_blank" rel="noopener"><span>Hjälp: varmvatten och givare</span></a></div>`}
      <div style="margin-top:18px">${heatBatteryHtml(d.heat_battery, false)}</div>
    </div>
    <div class="grid" style="margin-bottom:16px">
      <div class="card">
        <h2>🌡️ Rumsvärme</h2>
        <div class="note" style="margin-bottom:8px">Auto = EnergyWizard styr efter elpriset (normalläget). Tvinga PÅ/AV gäller i högst 6 timmar, sedan går det tillbaka till Auto av sig självt.</div>
        <div class="seg" id="heatseg">${["auto", "on", "off"].map(m => `<button data-m="${m}" class="${d.heat_mode === m ? "on" : ""}">${{ auto: "Auto", on: "Tvinga PÅ", off: "Tvinga AV" }[m]}</button>`).join("")}</div>
        <h3 style="margin:14px 0 4px;font-size:15px">Hemma eller borta</h3>
        <div class="note" style="margin-bottom:8px">${d.away_why === "manual" ? "Pumpen står i manuellt driftläge. Frostskyddet skickas inte till pumpen förrän det är av." : d.away_why === "shadow" ? "Skuggläge är på. Läget sparas, men börvärdena skickas inte." : `Borta frostskyddar huset till ${d.away_target ?? 15} °C, ${d.away_hw_block === "blocked" || d.away_hw_block === "user_block" ? "spärrar varmvattnet i pumpen" : "låter varmvattnet vila med sänkta temperaturer"}${d.has_spa === false ? "" : " och låter spabadet svalna"}. Hemma följer planen igen.${d.away_hw_block === "release_failed" ? " Varmvatten-spärren kunde inte hävas ännu. EnergyWizard försöker igen." : ""}`}</div>
        <div class="seg" id="awayseg">${[["home", "Hemma"], ["away", "Borta"]].map(([m, l]) => `<button data-m="${m}" class="${(d.away ? "away" : "home") === m ? "on" : ""}">${l}</button>`).join("")}</div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px"><label class="note"><span>Hemkomst (valfritt)</span> <input type="datetime-local" id="away-return" value="${esc(d.away_return || "")}" style="max-width:100%"></label>
        <button class="icobtn" id="away-return-save">Spara hemkomst</button>${d.away_return ? `<button class="icobtn" id="away-return-clear">Ta bort hemkomst</button>` : ""}</div>
        <div class="note">Huset värms upp i tid före hemkomsten.</div>
      </div>
      <div class="card">
        <h2>🚿 Varmvatten</h2>
        <div class="note" style="margin-bottom:8px">Samma princip som rumsvärmen, egen överstyrning.</div>
        <div class="seg" id="hotwaterseg">${["auto", "on", "off"].map(m => `<button data-m="${m}" class="${d.hotwater_mode === m ? "on" : ""}">${{ auto: "Auto", on: "Tvinga PÅ", off: "Tvinga AV" }[m]}</button>`).join("")}</div>
        <h3 style="margin:14px 0 4px;font-size:15px">ML-styrt varmvatten</h3>
        <div class="note">Startvärdet väljs efter era inlärda varmvattenvanor och elpriset: pumpen väntar på dyra timmar när ingen tappning väntas och fyller tanken på de billigaste timmarna före nästa troliga tappning. Skugga loggar bara vad som skulle ha gjorts.</div>
        <div class="seg" id="hwmlseg" style="margin-top:6px">${[["av", "Av"], ["skugga", "Skugga"], ["på", "På"]].map(([k, l]) => `<button data-hw="${k}">${l}</button>`).join("")}</div>
        <h3 style="margin:14px 0 4px;font-size:15px">Legionella</h3>
        <div class="note">Värmer varmvattnet till legionellatemperaturen om det har gått för länge sedan sist.</div>
        <div class="note">${legLast(d.legionella_last)}</div>
        <div class="numfield" style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px">
          <span style="white-space:nowrap"><span>Intervall</span> <input type="number" id="legdays" step="1" min="3" max="60" value="${esc(d.legionella_days ?? 14)}"> <span>dygn</span></span>
          <span style="white-space:nowrap"><span>Temperatur</span> <input type="number" id="legtemp" step="1" min="55" max="65" value="${esc(d.legionella_temp ?? 60)}"> °C</span>
          <button class="icobtn" id="legsave">Spara</button></div>
        <div class="note">Värmepumpens eget legionellaprogram, om den har ett, ställs på pumpen.</div>
      </div>
    </div>
    <div class="card">
      <h2>🎯 Måltemperatur (Auto-läget)</h2>
      <h3 style="margin:14px 0 4px;font-size:15px">Innetemperatur vid billig och dyr el</h3>
      <div class="note">Så varmt huset hålls när elen är billig respektive dyr. Nu: billig el ${fmt(d.temp_cheap, 1, "°C")} · dyr el ${fmt(d.temp_expensive, 1, "°C")}.</div>
      <div class="numfield" style="margin-top:8px">
        <span style="white-space:nowrap">Billig el: <input type="number" id="tempcheap" step="0.5" min="16" max="26" value="${esc(d.temp_cheap != null ? d.temp_cheap : "")}"> °C</span>
        <span style="white-space:nowrap">Dyr el: <input type="number" id="tempexpensive" step="0.5" min="14" max="24" value="${esc(d.temp_expensive != null ? d.temp_expensive : "")}"> °C</span>
        <button class="icobtn" id="savetempbtn">Spara</button></div>
      <h3 style="margin:16px 0 4px;font-size:15px">Komfortgränser för innetemperaturen</h3>
      <div class="note">Under lägsta värms huset oavsett elpris, över högsta slår överhettningsskyddet till. Högsta ligger alltid minst 1 °C över billig-el-temperaturen.</div>
      <div class="numfield" style="margin-top:8px">
        <span style="white-space:nowrap">Lägst: <input type="number" id="indoormin" step="0.5" min="15" max="23" value="${esc(d.indoor_min != null ? d.indoor_min : 19)}"> °C</span>
        <span style="white-space:nowrap">Högst: <input type="number" id="indoormax" step="0.5" min="19" max="27" value="${esc(d.indoor_max != null ? d.indoor_max : 22.5)}"> °C</span>
        <button class="icobtn" id="savebandbtn">Spara</button></div>
      <h3 style="margin:16px 0 4px;font-size:15px">Följ rumsgivarna (justera börvärdet efter inneklimatet)</h3>
      <div class="note">När det är dyrt och huset har värme att ge av sänks börvärdet en grad under dyr-el-temperaturen, och när det är billigt lagras värme med en grad över billig-el-temperaturen tills huset är 0,5 °C under maxgränsen. Nära golvet höjs börvärdet alltid. Skugga loggar bara vad som skulle ha gjorts.</div>
      <div class="seg" id="hfseg" style="margin-top:6px">${[["av", "Av"], ["skugga", "Skugga"], ["på", "På"]].map(([k, l]) => `<button data-hf="${k}">${l}</button>`).join("")}</div>
      <div id="hfbox"></div>
      <h3 style="margin:16px 0 4px;font-size:15px">Börvärdets gränser till värmepumpen</h3>
      <div class="note">Lägsta och högsta börvärde som får skickas till pumpen. Tomt = standard (en grad under dyr-el-temperaturen och en över billig-el-temperaturen). Tillåtet 15–25 °C. Innetemperaturen hålls ändå mellan komfortgränserna.</div>
      <div class="numfield" style="margin-top:8px">
        <span style="white-space:nowrap">Lägst: <input type="number" id="hfmin" step="0.5" min="15" max="25" placeholder="${d.temp_expensive != null ? d.temp_expensive - 1 : 19}"> °C</span>
        <span style="white-space:nowrap">Högst: <input type="number" id="hfmax" step="0.5" min="15" max="25" placeholder="${d.temp_cheap != null ? d.temp_cheap + 1 : 23}"> °C</span>
        <button class="icobtn" id="hfsave">Spara</button></div>
      <h3 style="margin:16px 0 4px;font-size:15px">Ledtid före prisskifte</h3>
      <div class="note">Värmepumpen styr på gradminuter och svarar först 30 minuter till flera timmar efter ett börvärdesbyte. Med ledtid byts börvärdet före prisskiftet. Tomt eller 0 = av. Golvvakten gäller som vanligt.</div>
      <div class="numfield" style="margin-top:8px">
        <span style="white-space:nowrap">Sänk <input type="number" id="hfleaddn" step="5" min="0" max="240" placeholder="0"> min före dyr el</span>
        <span style="white-space:nowrap">Höj <input type="number" id="hfleadup" step="5" min="0" max="240" placeholder="0"> min före billig el</span>
        <button class="icobtn" id="hfleadsave">Spara</button></div>
    </div>`;
  document.querySelectorAll("#heatseg button").forEach(b => b.onclick = () => postAction("api/home-action/heat", { value: b.dataset.m }).then(renderVarmepump));
  document.querySelectorAll("#awayseg button").forEach(b => b.onclick = () => postAction("api/home-action/away", b.dataset.m === "away" ? { value: "away", return_at: (document.getElementById("away-return") || {}).value || null } : { value: b.dataset.m }).then(renderVarmepump).catch(e => toast(userErr(e))));
  const awaySave = document.getElementById("away-return-save");
  if (awaySave) awaySave.onclick = () => postAction("api/home-action/away_return", { return_at: (document.getElementById("away-return") || {}).value || null }).then(renderVarmepump).catch(e => toast(userErr(e)));
  const awayClear = document.getElementById("away-return-clear");
  if (awayClear) awayClear.onclick = () => postAction("api/home-action/away_return", { return_at: null }).then(renderVarmepump).catch(e => toast(userErr(e)));
  document.querySelectorAll("#hotwaterseg button").forEach(b => b.onclick = () => postAction("api/home-action/hotwater", { value: b.dataset.m }).then(renderVarmepump));
  api("api/hw-ml").then((r) => document.querySelectorAll("#hwmlseg button").forEach((b) => b.classList.toggle("on", b.dataset.hw === r.mode))).catch(() => {});
  document.querySelectorAll("#hwmlseg button").forEach((b) => b.onclick = async () => {
    try { await postJSON("api/hw-ml", { mode: b.dataset.hw }); document.querySelectorAll("#hwmlseg button").forEach((x) => x.classList.toggle("on", x === b)); toast("Sparat - gäller från nästa beslut (inom 15 min)"); }
    catch (e) { toast(userErr(e)); } });
  document.getElementById("legsave").onclick = async () => {
    await postAction("api/settings-action", { key: "legionella_days", value: parseInt(document.getElementById("legdays").value, 10) });
    await postAction("api/settings-action", { key: "legionella_temp", value: parseFloat(document.getElementById("legtemp").value) });
    renderVarmepump();
  };
  api("api/heat-feedback").then((r) => { document.querySelectorAll("#hfseg button").forEach((b) => b.classList.toggle("on", b.dataset.hf === r.mode));
    if (r.min_sp != null) document.getElementById("hfmin").value = r.min_sp; if (r.max_sp != null) document.getElementById("hfmax").value = r.max_sp;
    if (r.lead_min != null) document.getElementById("hfleaddn").value = r.lead_min; if (r.lead_up_min != null) document.getElementById("hfleadup").value = r.lead_up_min; }).catch(() => {});
  mountHeatFeedbackBox(document.getElementById("hfbox"), true, renderVarmepump);
  loadPumpModes();
  document.getElementById("hfsave").onclick = async () => {
    try { await postJSON("api/heat-feedback", { min_sp: document.getElementById("hfmin").value, max_sp: document.getElementById("hfmax").value }); toast("Sparat - gäller från nästa beslut (inom 15 min)"); }
    catch (e) { toast(userErr(e)); } };
  document.getElementById("hfleadsave").onclick = async () => {
    try { await postJSON("api/heat-feedback", { lead_min: document.getElementById("hfleaddn").value, lead_up_min: document.getElementById("hfleadup").value }); toast("Sparat - gäller från nästa beslut (inom 15 min)"); }
    catch (e) { toast(userErr(e)); } };
  document.querySelectorAll("#hfseg button").forEach((b) => b.onclick = async () => {
    try { await postJSON("api/heat-feedback", { mode: b.dataset.hf }); document.querySelectorAll("#hfseg button").forEach((x) => x.classList.toggle("on", x === b)); toast("Sparat - gäller från nästa beslut (inom 15 min)"); }
    catch (e) { toast(userErr(e)); } });
  document.getElementById("savetempbtn").onclick = async () => {
    const cheap = parseFloat(document.getElementById("tempcheap").value);
    const expensive = parseFloat(document.getElementById("tempexpensive").value);
    // Spara i ordning som aldrig vänder paret mitt i (billigt måste ligga
    // över dyrt): sänks billigt under gamla dyrt sparas dyrt först.
    const order = cheap <= (d.temp_expensive ?? expensive)
      ? [["temp_expensive", expensive], ["temp_cheap", cheap]]
      : [["temp_cheap", cheap], ["temp_expensive", expensive]];
    for (const [key, value] of order) await postAction("api/settings-action", { key, value });
    renderVarmepump();
  };
  document.getElementById("savebandbtn").onclick = async () => {
    const lo = parseFloat(document.getElementById("indoormin").value), hi = parseFloat(document.getElementById("indoormax").value);
    // Spara i den ordning som aldrig vänder bandet mitt i: höjs golvet över gamla
    // taket sparas taket först, sänks taket under gamla golvet sparas golvet först.
    const order = lo >= (d.indoor_max ?? hi) ? [["indoor_max", hi], ["indoor_min", lo]] : [["indoor_min", lo], ["indoor_max", hi]];
    try {
      for (const [key, value] of order) await postAction("api/settings-action", { key, value });
      renderVarmepump();
    } catch (e) { /* felet är redan visat, inmatningen står kvar så den går att rätta */ }
  };
  mountTemperaturesOnPump();
}

// Nyheter, veckobrev och "Testa ditt system" (renderNyheter, newsCard, sysReadsHtml, systemTestCard) ligger i static/news_systest.js.

async function renderSystem() {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  try { await loadUpdates(false); }
  catch (e) {
    if (currentPage === "system" && main.isConnected) {
      main.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>${sendLogBtn()}`;
    }
  }
  // #774: planer, varmvatten och smarta kontakter är status, inte inställningar.
  if (currentPage !== "system") return;
  const root = document.getElementById("main");
  if (!root || document.getElementById("snapshotstatuscard")) return;
  root.insertAdjacentHTML("beforeend", `<div id="connectionslot"></div>` + houseStatusCardsHtml());
  const fillConn = (id, html) => { const slot = document.getElementById(id); if (!slot || slot.dataset.filled || !html) return false; slot.dataset.filled = "1"; slot.innerHTML = html; return true; };
  connectionCard(fillConn, false);
  mountHouseStatus();
}

// Installationer: siffrorna överst, sedan ett kort per användare (anonymt, ditt hus först), totalen hopfälld längst ner.
async function renderInstalls() {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  const d = await api("api/installs").catch(() => null);
  if (!d || !d.configured) { main.innerHTML = `<div class="placeholder">Inte tillgängligt.</div>`; return; }
  if (!d.ok) { main.innerHTML = installsCard(d); return; }
  const SIZE_PRE = { battery_: "batteri ", car_: "elbil ", fuse_: "huvudsäkring " };
  const prettyDrv = (drv) => {
    if (DRIVER_NAMES[drv]) return DRIVER_NAMES[drv];
    if (drv.startsWith("preset_")) return "förinställning " + drv.slice(7);
    if (drv.startsWith("ftw-")) return "FTW-drivrutin " + drv.slice(4);
    let m;
    if ((m = drv.match(/^ha_sensors_(\d+)$/))) return `${m[1]} givare i HA`;
    if (drv === "heatpump") return "värmepumpens givare";
    if (drv === "none") return "ingen";
    if (drv === "mixed") return "flera märken";
    if ((m = drv.match(/^(inne|ute)_(-?\d+)C$/))) return `${m[1]} ${m[2]} °C`;
    const pre = Object.keys(SIZE_PRE).find((p) => drv.startsWith(p));
    return pre ? SIZE_PRE[pre] + drv.slice(pre.length).replace(/(\d)(kWh|A)$/, "$1 $2") : drv;
  };
  const labelOf = (k) => { const [drv, brandModel] = k.split("@"); const dn = prettyDrv(drv);
    const brand = brandModel ? brandModel.replace("#", " ") : brandModel;
    return brand && brand.toLowerCase() !== dn.toLowerCase() ? `<b>${esc(brand)}</b> <span class="note">${esc(dn)}</span>` : `<b>${esc(dn)}</b>`; };
  const big = (n, t) => `<div><div style="font-size:2rem;font-weight:800">${n}</div><div class="note">${t}</div></div>`;
  const summary = `<div class="card" style="margin-bottom:16px"><div style="font-size:1.1rem;font-weight:700">👥 Installationer</div>
    <div style="display:flex;gap:28px;flex-wrap:wrap;margin-top:10px">${big(d.active, `aktiva (hörda senaste ${d.active_days} dygnen)`)}${big(d.total_known, "totalt sedan start")}${big(d.new_last_7d, "nya senaste veckan")}</div>
    <div class="note" style="margin-top:10px">Ett kort per användare, anonymt numrerade i den ordning de kom. Bara drivrutin och märke, aldrig vem eller var.${d.ping_only ? ` ${d.ping_only} kör en äldre version som bara skickar version (anonymt) – de visar sin utrustning när de uppdaterat till 1.2.45, där telemetrin är obligatorisk.` : ""}</div></div>`;
  const houses = [...(d.houses || [])].sort((x, y) => (y.mine ? 1 : 0) - (x.mine ? 1 : 0));
  // Besparingens uppskattningsnivå: <30 räknade dygn samlar data (ingen månadssiffra),
  // 30–59 uppskattad styrningsbesparing/mån, 60+ fast månadsvärde.
  const savLevel = (s) => s.savings_level || (s.days != null ? (s.days >= 60 ? "fixed" : s.days >= 30 ? "estimated" : "collecting") : (s.steering_monthly != null || s.total_monthly != null ? "fixed" : "collecting"));
  const estRate = (v, tot, days) => v != null ? v : (tot != null && days >= 30 && days < 60 ? Math.round(tot * 30.4375 / days / 10) * 10 : null);
  const estSteering = (s) => estRate(s.steering_monthly_estimated, s.steering_total, s.days);
  const estTotal = (s) => estRate(s.total_monthly_estimated, s.total_benefit_ex_support, s.days);
  const cardHtml = (h) => {
    const n = Object.values(h.devices).reduce((a, l) => a + l.length, 0);
    const rows = INSTALL_CATS.map(([cat, ico, name]) => {
      const list = h.devices[cat] || [];
      if (!list.length && ["meter", "price", "country", "size", "indoor", "temp", "mode"].includes(cat)) return "";   // äldre versioner skickar inte dessa
      const counts = {}; list.forEach((x) => counts[x] = (counts[x] || 0) + 1);
      const val = list.length ? Object.entries(counts).map(([k, c]) => labelOf(k) + (c > 1 ? ` × ${c}` : "")).join(", ") : `<span class="note">–</span>`;
      return `<div style="display:flex;gap:10px;padding:6px 0;border-top:1px solid var(--line)"><span style="flex:0 0 26px">${ico}</span>
        <span class="note" style="flex:0 0 clamp(84px,30%,120px)">${name}</span><span style="flex:1 1 0;min-width:0;overflow-wrap:anywhere">${val}</span></div>`;
    }).join("");
    // Tillfälliga nätverksfel (Home Assistant eller ett moln svarade inte en stund) visas grått - bara riktiga fel rött
    const TRANSIENT = /(ReadTimeout|ConnectTimeout|Timeout|ConnectionError|HTTPError|RemoteDisconnected|ChunkedEncodingError|SSLError|TimeoutError|OSError)$/;
    const allErrs = (h.errors || []), errs = allErrs.filter((e) => !TRANSIENT.test(e)), tmp = allErrs.filter((e) => TRANSIENT.test(e));
    const tmpRow = tmp.length ? `<div style="display:flex;gap:10px;padding:6px 0;border-top:1px solid var(--line)"><span style="flex:0 0 26px">🌐</span>
        <span class="note" style="flex:0 0 clamp(84px,30%,120px)">Tillfälligt (nätet)</span><span class="note" style="flex:1 1 auto;min-width:0;overflow-wrap:anywhere">${tmp.map(esc).join("<br>")}</span></div>` : "";
    const errRow = tmpRow + `<div style="display:flex;gap:10px;padding:6px 0;border-top:1px solid var(--line)"><span style="flex:0 0 26px">${errs.length ? "⚠️" : "✅"}</span>
        <span class="note" style="flex:0 0 clamp(84px,30%,120px)">Fel senaste dygnet</span><span style="flex:1 1 auto;min-width:0;overflow-wrap:anywhere${errs.length ? ";color:#c0392b" : ""}">${errs.length ? errs.map(esc).join("<br>") : `<span class="note">inga</span>`}</span></div>`;
    const sv = h.savings;
    const savedRow = `<div style="display:flex;gap:10px;padding:6px 0;border-top:1px solid var(--line)"><span style="flex:0 0 26px">${h.savings_suspect ? "⚠️" : h.shadow ? "🕶️" : "💰"}</span>
        <span class="note" style="flex:0 0 clamp(84px,30%,120px)">Sparat (snitt/mån)</span><span style="flex:1 1 0;min-width:0;overflow-wrap:anywhere">${h.savings_suspect
          ? `<span style="color:var(--warn)">Orimligt värde (troligt sensorfel)</span>`
          : sv
            ? `${savLevel(sv) === "collecting" && sv.days != null ? `<span class="note">samlar data, ${sv.days} av 30 dygn</span> · ` : ""}${savLevel(sv) === "estimated" && estSteering(sv) != null ? `Uppskattad styrningsbesparing <b>${esc(money(estSteering(sv), sv.currency))}/mån</b> <span class="note">(${sv.days} räknade dygn)</span> · ` : ""}${savLevel(sv) === "fixed" && sv.total_monthly != null ? `Total <b>${esc(money(sv.total_monthly, sv.currency))}/mån</b> · ` : ""}${savLevel(sv) === "fixed" && sv.steering_monthly != null ? `${h.shadow ? "Befintlig styrning" : "Smartstyrning"} <b>${esc(money(sv.steering_monthly, sv.currency))}/mån</b> · ` : ""}${savLevel(sv) === "estimated" && estTotal(sv) != null ? `total nytta inkl. solel (uppskattad) <b>${esc(money(estTotal(sv), sv.currency))}/mån</b> · ` : ""}${sv.total_monthly == null && sv.month != null && savLevel(sv) !== "collecting" && savLevel(sv) !== "estimated" ? `<b>${esc(money(sv.month, sv.currency))}</b> denna månad${sv.month_days ? ` <span class="note">(${sv.month_days} dygn)</span>` : ""} · ` : ""}<b>${esc(money(sv.total_benefit != null ? sv.total_benefit : (sv.total || 0), sv.currency))}</b> totalt sedan ${esc(sv.since || "start")}`
            : `<span class="note">skickas från nästa version</span>`}</span></div>`;
    const verRow = h.version ? `<div class="note" style="padding-top:6px">Version ${esc(h.version)}</div>` : "";
    return `<div class="card" style="padding:14px${h.mine ? ";border-color:var(--acc)" : ""}${errs.length ? ";box-shadow:0 0 0 2px #e74c3c55" : ""}">
      <div style="display:flex;justify-content:space-between;gap:10px;align-items:baseline;margin-bottom:6px">
        <div style="font-size:1.05rem;font-weight:800">🏠 <span data-noi18n>${esc(h.label)}</span>${(h.devices.country || [])[0] ? ` <span class="note" style="font-weight:600">· ${FLAG[(h.devices.country || [])[0].split("@")[0].replace("country:", "")] || ""} ${labelOf((h.devices.country || [])[0])}</span>` : ""}${h.mine ? ` <span class="badge on">ditt hus</span>` : ""}</div>
        <div class="note">sedan ${esc(h.since)}</div></div>
      ${n ? rows : h.ping_only ? `<div class="note" style="padding:8px 0">Äldre version utan telemetri – utrustningen syns när installationen uppdaterat till 1.2.45.</div>` : `<div class="note" style="padding:8px 0">Har installerat men inte valt några enheter än.</div>`}${savedRow}${errRow}${verRow}</div>`;
  };
  // ---- Översikt (2026-11-08, Emil: svårt att få överblick med ett stort kort per hus) ----
  const TRANS = /(ReadTimeout|ConnectTimeout|Timeout|ConnectionError|HTTPError|RemoteDisconnected|ChunkedEncodingError|SSLError|TimeoutError|OSError)$/;
  const realErr = (h) => (h.errors || []).filter((e) => !TRANS.test(e));
  const isNew = (h) => h.since && (Date.now() - Date.parse(h.since)) < 2 * 864e5;   // "ny" = senaste två dygnen
  const ago = (t) => { if (!t) return "–"; const m = Math.round((Date.now() - Date.parse(t)) / 6e4); return m < 60 ? `${m} min` : m < 1440 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`; };
  const short = (h) => {
    const dv = h.devices || {}, txt = (k) => labelOf(k).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    const parts = [];
    if ((dv.heatpump || [])[0]) parts.push("🌡️ " + txt(dv.heatpump[0]));
    if ((dv.solar || [])[0]) parts.push("☀️");
    if ((dv.battery || [])[0]) parts.push("🔋");
    if ((dv.car || []).length) parts.push("🚗" + ((dv.car || []).length > 1 ? "×" + dv.car.length : ""));
    if ((dv.charger || [])[0]) parts.push("🔌 " + txt(dv.charger[0]).split(" ")[0]);
    if ((dv.spa || [])[0]) parts.push("🛁");
    return parts.join("  ") || (h.ping_only ? "anonym (äldre version)" : "inga enheter valda");
  };
  // Besparing per hus (total nytta + smartstyrning i snitt/mån), avrundad till tiotal i husets valuta
  const CUR = { SEK: "kr", NOK: "NOK", DKK: "DKK", EUR: "€" };
  const money = (v, cur) => `${Math.round(v).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"))} ${CUR[cur] || cur || "kr"}`;
  const savedShort = (h) => { const s = h.savings; if (!s) return "";
    if (h.savings_suspect) return `⚠️ sensorfel?`;
    if (savLevel(s) === "collecting") return s.days != null ? `💰 samlar data, ${s.days} av 30 dygn` : "";
    if (savLevel(s) === "estimated") {
      const p = [];
      if (estSteering(s) != null) p.push(`Uppskattad styrning ${money(estSteering(s), s.currency)}/mån (${s.days} dygn)`);
      if (estTotal(s) != null) p.push(`total nytta inkl. solel (uppskattad) ${money(estTotal(s), s.currency)}/mån`);
      return p.length ? `${h.shadow ? "🕶️" : "💰"} ${p.join(" · ")}` : "";
    }
    if (s.total_monthly != null || s.steering_monthly != null) {
      const p = [];
      if (s.total_monthly != null) p.push(`Total ${money(s.total_monthly, s.currency)}/mån`);
      if (s.steering_monthly != null) p.push(`${h.shadow ? "Befintlig styrning" : "Styrning"} ${money(s.steering_monthly, s.currency)}/mån`);
      return `${h.shadow ? "🕶️" : "💰"} ${p.join(" · ")}`;
    }
    return s.month != null ? `💰 ${money(s.month, s.currency)}/mån` : s.total != null ? `💰 ${money(s.total, s.currency)} totalt` : ""; };
  const withErr = houses.filter((h) => realErr(h).length);
  const tile = (n, t, col) => `<div style="flex:1 1 145px;min-width:0;overflow:hidden"><div style="font-size:clamp(1.05rem,4.2vw,1.65rem);font-weight:800;line-height:1.15;white-space:nowrap;font-variant-numeric:tabular-nums${col ? ";color:" + col : ""}">${n}</div><div class="note">${t}</div></div>`;
  const savTiles = Object.entries(d.savings || {}).map(([cur, t]) => {
    const out = [];
    const sh = (n) => n === 1 ? "1 skarpt hus" : `${n} skarpa hus`;
    if (t.total_monthly_avg != null) out.push(tile(`${money(t.total_monthly_avg, cur)}/mån`, `total nytta i snitt (${sh(t.total_monthly_houses)})`, "var(--acc)"));
    if (t.steering_monthly_avg != null) out.push(tile(`${money(t.steering_monthly_avg, cur)}/mån`, `endast smartstyrning i snitt (${sh(t.steering_monthly_houses)})`, "var(--acc2)"));
    if (t.steering_monthly_estimated_avg != null) out.push(tile(`${money(t.steering_monthly_estimated_avg, cur)}/mån`, `uppskattad smartstyrning i snitt, 30–59 dygn (${sh(t.steering_monthly_estimated_houses)})`, "var(--acc2)"));
    if (!out.length) out.push(tile(money(t.month, cur), `sparat denna månad (${t.houses} hus, ${money(t.total, cur)} sedan start)`, "var(--acc)"));
    return out.join("");
  }).join("");
  const liveCnt = houses.filter((h) => !h.ping_only && !h.shadow).length;
  const shadowCnt = houses.filter((h) => !h.ping_only && h.shadow).length;
  const modeTiles = `${tile(d.live_houses != null ? d.live_houses : liveCnt, "⚡ skarp styrning", "var(--acc)")}${tile(d.shadow_houses != null ? d.shadow_houses : shadowCnt, "🕶️ i skuggläge", "var(--warn)")}`;
  const head = `<div class="card" style="margin-bottom:16px"><div style="font-size:1.1rem;font-weight:700">👥 Installationer</div>
    <div style="display:flex;gap:18px;flex-wrap:wrap;margin-top:10px">${tile(d.active, `aktiva (${d.active_days} dygn)`)}${modeTiles}${tile(d.new_last_7d, "nya senaste veckan")}
    ${tile(withErr.length, "med fel just nu", withErr.length ? "#e74c3c" : "var(--acc)")}${tile(`${d.current_versions != null ? d.current_versions : "–"}/${d.active}`, "kör en aktuell version")}
    ${savTiles}</div>
    <div class="note" style="margin-top:8px">Anonymt numrerade i den ordning de kom. Bara drivrutin och märke, aldrig vem eller var. Tillfälliga nätverksfel (Home Assistant eller ett moln svarade inte en stund) räknas inte som fel.</div></div>`;
  const groups = (d.error_groups || []);
  const gRow = (g) => { const t = TRANS.test(g.key); return `<div style="display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;padding:7px 0;border-top:1px solid var(--line)">
      <span style="flex:0 0 22px">${t ? "🌐" : "⚠️"}</span><span style="flex:1 1 180px;min-width:0;overflow-wrap:anywhere"><span style="${t ? "color:var(--mut)" : "color:#e74c3c;font-weight:600"}">${esc(g.key)}</span>${(g.versions || []).length ? `<span class="note" style="display:block">Version: ${g.versions.map(esc).join(", ")}</span>` : ""}</span>
      <span class="note" style="flex:0 1 auto;margin-left:32px">${g.houses} hus · ${g.reports} ggr · ${ago(g.last)} sedan</span>
      <button class="icobtn" data-logkey="${esc(g.key)}" style="flex:0 0 auto">Logg</button></div><div class="loghere" data-for="${esc(g.key)}"></div>`; };
  const errCard = groups.length ? `<div class="card" style="margin-bottom:16px"><h2 style="margin:0 0 4px">Fel senaste 48 h</h2>
    <div class="note">Grupperade över alla hus. Rött = fel att undersöka, grått = tillfälliga nätverksfel.</div>
    ${groups.filter((g) => !TRANS.test(g.key)).map(gRow).join("")}
    ${groups.some((g) => TRANS.test(g.key)) ? `<details style="margin-top:6px"><summary class="note" style="cursor:pointer">${groups.filter((g) => TRANS.test(g.key)).length} tillfälliga nätverksfel</summary>${groups.filter((g) => TRANS.test(g.key)).map(gRow).join("")}</details>` : ""}</div>` : "";
  let flt = "alla";
  const draw = () => {
    const list = houses.filter((h) => flt === "alla" || (flt === "skarp" && !h.ping_only && !h.shadow) || (flt === "skugga" && !h.ping_only && h.shadow) || (flt === "fel" && realErr(h).length) || (flt === "gamla" && h.current === false) || (flt === "nya" && isNew(h)));
    const rows = list.map((h) => { const e = realErr(h); const mBadge = h.ping_only ? "" : (h.shadow ? ' <span class="badge">🕶️ skuggläge</span>' : ' <span class="badge on">⚡ skarp</span>'); return `<details class="card" style="padding:0;margin-bottom:8px${e.length ? ";box-shadow:0 0 0 2px #e74c3c55" : h.mine ? ";border-color:var(--acc)" : ""}">
      <summary style="cursor:pointer;list-style:none;display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;padding:12px 14px">
        <b style="flex:0 0 auto">${e.length ? "⚠️" : "✅"} <span data-noi18n>${esc(h.label)}</span>${mBadge}${h.mine ? ' <span class="note">(ditt)</span>' : ""}</b>
        <span style="flex:1 1 200px;min-width:0">${esc(short(h))}</span>
        ${savedShort(h) ? `<span style="flex:1 1 auto;min-width:0;overflow-wrap:anywhere;font-weight:600;color:var(--acc)">${esc(savedShort(h))}</span>` : ""}
        <span class="note" style="flex:0 0 auto;white-space:nowrap">${h.current === false ? '<span style="color:var(--warn)">äldre version</span>' : "aktuell"} · hörd ${ago(h.last_seen)} sedan${isNew(h) ? ' · <b style="color:var(--acc)">ny</b>' : ""}</span>
        ${e.length ? `<span style="flex:1 1 100%;color:#e74c3c;font-size:.9rem;overflow-wrap:anywhere">${e.map(esc).join(" · ")}</span>` : ""}
      </summary><div style="padding:0 14px 12px">${cardHtml(h)}</div></details>`; }).join("") || `<div class="note">Inga hus i det här urvalet.</div>`;
    main.innerHTML = head + errCard + `<div class="seg" id="instflt" style="margin-bottom:10px;flex-wrap:wrap">${[["alla", `Alla (${houses.length})`], ["skarp", `⚡ Skarp styrning (${liveCnt})`], ["skugga", `🕶️ Skuggläge (${shadowCnt})`], ["fel", `Med fel (${withErr.length})`], ["gamla", `Äldre version (${houses.filter((h) => h.current === false).length})`], ["nya", `Nya 2 dygn (${houses.filter(isNew).length})`]]
      .map(([k, l]) => `<button data-v="${k}" class="${k === flt ? "on" : ""}">${l}</button>`).join("")}</div>` + rows
      + `<details class="card" style="margin-top:12px"><summary style="cursor:pointer;font-weight:700">Totalt per märke</summary><div style="margin-top:10px">${installsCard(d)}</div></details>`;
    main.querySelectorAll("#instflt button").forEach((b) => b.onclick = () => { flt = b.dataset.v; draw(); });
    main.querySelectorAll("button[data-logkey]").forEach((b) => b.onclick = async () => {
      const box = [...main.querySelectorAll(".loghere")].find((x) => x.dataset.for === b.dataset.logkey);
      if (!box) return;
      if (box.innerHTML) { box.innerHTML = ""; return; }                      // andra klicket stänger
      box.innerHTML = '<div class="note">Hämtar loggen…</div>';
      const r = await api(`api/installs/support?key=${encodeURIComponent(b.dataset.logkey)}`).catch(() => null);
      if (!r || !r.ok) { box.innerHTML = `<div class="note">${esc((r && r.error) || "Kunde inte hämta loggen")}</div>`; return; }
      box.innerHTML = r.items.length ? r.items.map((i, n) => `<details${n === 0 ? " open" : ""} style="margin:6px 0"><summary class="note" style="cursor:pointer">${esc(String(i.received_at).slice(0, 16).replace("T", " "))} UTC · hus ${esc(i.house)} · ${esc(i.version)}</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere;font-size:.8rem;margin:4px 0">${esc(i.support)}</pre></details>`).join("")
        : '<div class="note">Inga loggutdrag för det här felet (användaren har stängt av felsökningsutdrag, eller äldre klient).</div>';
    });
  };
  draw();
}

// Utvecklarens egen räknare: aktiva installationer och deras utrustning (telemetrin, bara märken och drivrutiner).
const FLAG = { SE: "🇸🇪", NO: "🇳🇴", DK: "🇩🇰", FI: "🇫🇮", DE: "🇩🇪", GB: "🇬🇧", NL: "🇳🇱" };   // landet syns i husets rubrik
const INSTALL_CATS = [["heatpump", "🌡️", "Värmepump"], ["spa", "🛁", "Spabad"], ["solar", "☀️", "Solceller / växelriktare"],
  ["battery", "🔋", "Husbatteri"], ["charger", "🔌", "Laddbox"], ["car", "🚗", "Elbil"], ["meter", "📟", "Elmätare"],
  ["price", "💶", "Priskälla"], ["country", "🌍", "Land"], ["size", "📏", "Storlek"], ["indoor", "🏠", "Innegivare"], ["temp", "🌡️", "Temperatur"], ["mode", "⚙️", "Körs som"]];
const DRIVER_NAMES = { thermia_husdata: "Thermia (Husdata)", generic_climate: "climate i HA", nibe_local: "NIBE S (lokalt)",
  myuplink: "myUplink", heishamon: "Panasonic (HeishaMon)", solaredge: "SolarEdge", generic_number: "exportgräns i HA",
  huawei_solar: "Huawei", modbus_register: "Modbus-register", gecko: "Gecko", balboa: "Balboa", switch: "relä/brytare",
  shelly: "Shelly", generic: "generisk", easee: "Easee", tesla: "Tesla", nissan: "Nissan", generic_ev: "generisk elbil",
  ha: "via HA", elprisetjustnu: "elprisetjustnu.se", ha_nordpool: "prissensor i HA", nordpool_api: "Nord Pool", shadow: "skuggläge",
  tou_tariff: "tidstariff", battery_styr: "styr batteriet", battery_samarbete: "läser batteriet", battery_av: "batteri av",
  SE: "Sverige", NO: "Norge", DK: "Danmark", FI: "Finland", DE: "Tyskland", GB: "Storbritannien", NL: "Nederländerna" };
// Samma märke ska bli EN rad (NIBE, Nibe Energy Systems, F750, S1256 ... är alla NIBE) med modellerna bakom en klickbar rad.
const MAKER_ALIASES = [[/^nibe/, "NIBE"], [/^(å|š)koda/, "Škoda"], [/^kia/, "Kia"], [/^volvo/, "Volvo"], [/^(volkswagen|vw\b)/, "Volkswagen"], [/^mercedes/, "Mercedes-Benz"], [/^huawei/, "Huawei"], [/^(f|s|vvm|smo)\s?\d/, "NIBE"], [/^gecko/, "Gecko"], [/^ftw-(.+)$/, null]];
const MAKER_SUFFIX = /\s+(energy systems|energy|technologies|technology|power|alliance|ab|gmbh|inc|ltd|co)\b.*$/;
function makerFamily(maker) {
  let m = String(maker || "").trim().toLowerCase();
  for (const [re, name] of MAKER_ALIASES) { const x = re.exec(m); if (x) { if (name) return [name.toLowerCase(), name]; m = x[1]; break; } }
  m = m.replace(MAKER_SUFFIX, "").trim();
  return [m, null];
}
function groupEquipment(items) {   // [[nyckel, antal]] -> [{name, total, subs:[{model, drv, n}]}]
  const fam = new Map();
  for (let [k, n] of items) {
    k = k.replace(/Åkoda/g, "Škoda");   // äldre telemetri: Š blev Å (UTF-8 lästes som latin-1)
    const [drv, rest] = k.split("@");
    const maker = rest !== undefined ? rest.split("#")[0] : (DRIVER_NAMES[drv] || drv);
    let model = rest !== undefined && rest.includes("#") ? rest.slice(rest.indexOf("#") + 1) : "";
    const [id, fixed] = makerFamily(maker);
    if (fixed === "NIBE" && rest !== undefined && !/^nibe/i.test(maker)) model = `${maker} ${model}`.trim();   // "F750#Cu" -> modell "F750 Cu"
    let g = fam.get(id);
    if (!g) { g = { name: fixed || maker.replace(/^ftw-/i, "").replace(/^./, (c) => c.toUpperCase()), total: 0, top: 0, subs: [] }; fam.set(id, g); }
    g.total += n;
    const same = g.subs.find((x) => x.model === model && x.drv === drv);   // samma modell från flera märkesstavningar: en rad
    if (same) same.n += n; else g.subs.push({ model, drv, n, hasBrand: rest !== undefined });
    if (!fixed && n > g.top) { g.top = n; g.name = maker.replace(/^ftw-/i, "").replace(/^./, (c) => c.toUpperCase()); }
  }
  return [...fam.values()].sort((a, b) => b.total - a.total);
}
// Poster som inte är utrustning av den kategorin (fel entitet vald i startguiden, testposter, HA-beskrivningstexter).
const INSTALL_HIDE = {
  car: /@(Aqara|Mammotion|Teclast|Tractive|HMD Global|AWOW|Victron)\b/i,
  battery: /#äää$/i, solar: /#äää$/i,
  meter: /@providing curated/i,
};
function installsCard(d) {
  if (!d.ok) return `<div class="card" style="margin-bottom:16px">👥 ${esc(d.error || "")}</div>`;
  const row = (l, n) => `<div style="display:flex;justify-content:space-between;gap:10px;padding:3px 0"><span>${l}</span><b>${n}</b></div>`;
  const cats = INSTALL_CATS.map(([key, ico, name]) => {
    const all = Object.entries((d.equipment || {})[key] || {});
    const hide = INSTALL_HIDE[key];
    const shown = hide ? all.filter(([k]) => !hide.test(k)) : all;
    const hidden = all.length - shown.length;
    const groups = groupEquipment(shown);
    const body = groups.length ? groups.map((g) => {
      if (g.subs.length === 1 && !g.subs[0].model) return row(esc(g.name) + (g.subs[0].hasBrand ? ` <span class="note">(${esc(DRIVER_NAMES[g.subs[0].drv] || g.subs[0].drv)})</span>` : ""), g.total);
      const subs = g.subs.sort((a, b) => b.n - a.n).map((x) => row(`${esc(x.model || "–")} <span class="note">(${esc(DRIVER_NAMES[x.drv] || x.drv)})</span>`, x.n)).join("");
      return `<details style="padding:3px 0"><summary style="cursor:pointer;display:flex;justify-content:space-between;gap:10px;list-style:none"><span>▸ ${esc(g.name)} <span class="note">(${g.subs.length})</span></span><b>${g.total}</b></summary><div style="padding:2px 0 4px 14px">${subs}</div></details>`;
    }).join("")
      : `<div class="note">–</div>`;
    const hiddenNote = hidden ? `<div class="note" style="margin-top:6px">${hidden} post${hidden > 1 ? "er" : ""} dold${hidden > 1 ? "a" : ""} (inte ${name.toLowerCase()})</div>` : "";
    return `<div class="card" style="padding:12px"><div style="font-weight:700;margin-bottom:6px">${ico} ${name}</div>${body}${hiddenNote}</div>`;
  }).join("");
  return `<div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">👥 Installationer</div>
      <div style="display:flex;gap:28px;flex-wrap:wrap;margin-top:10px">
        <div><div style="font-size:2rem;font-weight:800">${d.active}</div><div class="note">aktiva (hörda senaste ${d.active_days} dygnen)</div></div>
        <div><div style="font-size:2rem;font-weight:800">${d.total_known}</div><div class="note">totalt sedan start</div></div>
        <div><div style="font-size:2rem;font-weight:800">${d.new_last_7d}</div><div class="note">nya senaste veckan</div></div>
      </div>
      ${d.without_devices ? `<div class="note" style="margin-top:8px">${d.without_devices} har inte valt några enheter än.</div>` : ""}
      ${d.ping_only ? `<div class="note" style="margin-top:4px">${d.ping_only} kör en äldre version utan telemetri och syns med utrustning efter uppdateringen.</div>` : ""}
      ${d.trial_runs ? `<div class="note" style="margin-top:4px">${d.trial_runs} korta testkörningar (under 30 minuter) räknas inte som hus.</div>` : ""}
      ${(d.suspected_duplicates || []).length ? `<div class="note" style="margin-top:8px;padding:8px 10px;border-radius:10px;background:rgba(239,68,68,.14)"><b>Misstänkt dubblett:</b> ${d.suspected_duplicates.map((x) => `${esc(x.a)} och ${esc(x.b)} (${x.parts} delar)`).join(", ")} har exakt samma utrustning. Rätta orsaken i insamlaren.</div>` : ""}
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:10px;margin-top:14px">${cats}</div>
      <div class="note" style="margin-top:10px">Antal enheter, från telemetrin: bara drivrutin och märke, aldrig vem eller var. En installation syns med sina enheter när den valt dem i startguiden.</div>
    </div>`;
}

async function loadUpdates(force) {
  const main = document.getElementById("main");
  main.innerHTML = '<div id="sysstatus" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:10px;margin-bottom:16px"></div><div id="autofoundslot"></div><div id="newscard"></div><div id="systest"></div><div id="imageupdates"></div><div id="watchtowerupdates"></div>';
  mountAutoFound();   // verifieringskortet även där felet visas (Pavan EW-FY37S stod på System)
  // System A Status först: fyra statusrutor överst.
  Promise.all([api("api/system_test").catch(() => null), api("api/snapshot-status").catch(() => null),
               api("api/hot-water-control-status").catch(() => null), api("api/version").catch(() => null)])
    .then(([t, snap, hw, ver]) => { const el = document.getElementById("sysstatus"); if (!el) return;
      const tile = (icon, label, value) => `<div class="card" style="padding:12px"><div class="note">${icon} ${label}</div><div style="font-weight:700;margin-top:4px">${esc(value)}</div></div>`;
      el.innerHTML = tile("🧪", "Systemtest", t && t.status ? (t.status.state === "running" ? "Pågår…" : t.status.state === "done" ? "Klart" : "Ej kört") : "Ej kört")
        + tile("📸", "Planbilder", snap && snap.status && snap.status.fresh ? "Sparade" : "Väntar")
        + tile("🚿", "Varmvatten", hw && hw.status && hw.status.fresh ? "Aktiv styrning" : "Okänd status")
        + tile("⬆️", "Version", (ver && ver.running) || "okänd");
    });
  await Promise.allSettled([newsCard(document.getElementById("newscard")), systemTestCard(document.getElementById("systest")), loadImageUpdates(false), loadWatchtowerUpdates(force)]);
}

async function loadImageUpdates(force) {
  const panel = document.getElementById("imageupdates");
  panel.innerHTML = '<div class="card">Kontrollerar uppdateringar…</div>';
  try {
    const d = await api(`api/image-updates${force ? "?force=1" : ""}`);
    const us = await api("api/update-status").catch(() => null);          // vilken version som körs (tillägget eller Docker)
    const tr = await api("api/update-trial").catch(() => null);           // autouppdatering: på som standard, opt-out
    const ver = us && ((us.status && us.status.running) || us.version);
    const labels = {checking: "Kontrollerar uppdateringar…", up_to_date: "Du kör senaste versionen", update_available: "Ny version tillgänglig",
      error: "Kunde inte kontrollera uppdateringar", not_configured: "Versionskontroll är inte konfigurerad"};
    const when = d.last_success_at ? new Date(d.last_success_at * 1000).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) : "–";
    panel.innerHTML = `<div class="card" style="margin-bottom:16px">
      <h2>EnergyWizard – uppdateringar</h2>${ver && ver !== "dev" && ver !== "local" ? `<div style="font-size:1.4rem;font-weight:800;margin:6px 0"><span>Version</span> ${esc(ver)}</div>` : ""}<b>${esc(labels[d.status] || labels.error)}</b>
      <div class="note"><span>Senast kontrollerad utan fel</span>: ${esc(when)}</div>
      ${d.image ? `<div class="note">${esc(d.image)}</div>` : ""}
      ${d.error ? `<div class="note">${esc(d.error)}</div>` : ""}
      ${d.interval_seconds ? `<div class="note">Automatisk kontroll var ${d.interval_seconds / 3600} timme. Manuella kontroller har 30 sekunders väntetid.</div>` : ""}
      ${tr ? `<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-top:10px"><span style="flex:1 1 220px;min-width:0"><b>Autouppdatering</b><div class="note">${tr.kind === "addon" ? "Nya versioner installeras automatiskt på natten via Home Assistant, med backup först. Går något fel återställer du backupen i Home Assistant. Stäng av här om du hellre uppdaterar själv." : "Nya versioner installeras automatiskt på natten och provas. Går något fel går installationen själv tillbaka till den gamla versionen. Stäng av här om du hellre uppdaterar själv."}${(tr.auto_active || tr.auto_update === false) ? "" : " Autouppdatering är avstängd i den här installationen."}</div></span><button type="button" class="icobtn" style="flex:0 1 auto;max-width:100%;white-space:normal;text-align:center" id="autoupdbtn" aria-pressed="${tr.auto_update !== false}">${tr.auto_update !== false ? "Autouppdatering på" : "Autouppdatering av"}</button></div>` : ""}
      <button class="icobtn" id="imagechecknow" style="margin-top:10px" ${d.status === "not_configured" ? "disabled" : ""}>Sök efter uppdateringar</button>
    </div>`;
    const autoBtn = panel.querySelector("#autoupdbtn");
    if (autoBtn) autoBtn.onclick = async () => { autoBtn.disabled = true; try { await api("api/update-trial-auto", { method: "POST", body: JSON.stringify({ enabled: !(tr && tr.auto_update !== false) }) }); loadImageUpdates(false); } catch (e) { autoBtn.disabled = false; alert(e.message || "Autouppdatering av"); } };
    const checkBtn = panel.querySelector("#imagechecknow");          // sidan kan ha bytts medan svaret hämtades: då finns ingen knapp att koppla
    if (checkBtn) checkBtn.onclick = () => loadImageUpdates(true);
    if (d.status === "checking") setTimeout(() => {
      if (document.getElementById("imageupdates") === panel) loadImageUpdates(false);
    }, 1000);
  } catch (_) {
    panel.innerHTML = '<div class="card">Kunde inte kontrollera uppdateringar. <button class="icobtn" id="imageretry">Försök igen</button></div>';
    const retryBtn = panel.querySelector("#imageretry");
    if (retryBtn) retryBtn.onclick = () => loadImageUpdates(true);
  }
}

async function loadWatchtowerUpdates(force) {
  const main = document.getElementById("watchtowerupdates");
  if (!main) return;
  let d;
  try { d = await api(`api/updates${force ? "?force=1" : ""}`); }
  catch (e) { main.innerHTML = `<div class="card">Systemuppdateringar kunde inte läsas just nu. <span>${esc(userErr(e))}</span></div>`; return; }
  if (!d.ok) { main.innerHTML = `<div class="placeholder">${esc(d.error)}</div>`; return; }
  if (d.configured === false) {
    main.innerHTML = `<div class="card">${d.addon
      ? "EnergyWizard uppdateras som tillägg i Home Assistant: Inställningar → Tillägg → ⋮ → Sök efter uppdateringar, öppna sedan EnergyWizard och tryck Uppdatera."
      : "EnergyWizard uppdateras genom att hämta de nya bilderna (docker compose pull && docker compose up -d), eller automatiskt med Watchtower."}</div>`;
    return;
  }
  const when = d.checked_at ? new Date(d.checked_at * 1000).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")) : "–";
  const pending = d.pending || [];
  const rows = pending.length
    ? pending.map(n => `<div class="card" style="margin-bottom:8px">🆕 <b>${esc(n)}</b> <span class="note">har en nyare version - Watchtower uppdaterar den vid nästa schemalagda körning</span></div>`).join("")
    : `<div class="card">✅ Allt uppdaterat - inga nya versioner hittade bland ${d.total ?? 0} containrar.</div>`;
  main.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">🛠️ Systemuppdateringar</div>
      <div class="note" style="margin-top:4px">Watchtower håller koll på alla ${d.total ?? 0} containrar på servern och uppdaterar dem automatiskt. Senast kollad: ${when}.</div>
      <button class="icobtn" id="checknowbtn" style="margin-top:10px">Kolla nu</button>
    </div>
    ${rows}`;
  const nowBtn = main && main.querySelector("#checknowbtn");        // main kan ha lämnat sidan medan svaret hämtades
  if (nowBtn) nowBtn.onclick = () => loadWatchtowerUpdates(true);
}

let _discovered = null;

function carSocChoices(c) {
  const list = Array.isArray(c.soc_candidates) ? c.soc_candidates : (Array.isArray(c.soc_options) ? c.soc_options : []);
  if (list.length) return list;
  const current = c.soc_entity || c.soc;
  return current ? [{ entity: current, name: current }] : [];
}
function carSocSelect(c, i, cls) {
  const options = carSocChoices(c);
  if (!options.length) return "";
  const selected = c.soc_entity || c.soc || options[0].entity;
  const opts = options.map((o) => {
    const state = o.state != null && o.state !== "" ? ` · ${o.state} %` : "";
    const label = o.name && o.name !== o.entity ? `${o.name}${state} · ${o.entity}` : `${o.entity}${state}`;
    return `<option value="${esc(o.entity)}"${o.entity === selected ? " selected" : ""}>${esc(label)}</option>`;
  }).join("");
  return `<label style="display:block;margin-top:6px"><span>Laddnivå</span>
    <select class="${cls}" data-i="${i}">${opts}</select></label>`;
}
function say(text) { return window.I18N ? I18N.tr(text) : text; }


// #1020: delvis hus märks ärligt. Saknad innegivare/pump/bil/batteri
// blockerar aldrig huset och kompletteras under Inställningar, aldrig
// genom att köra guiden igen. Kortet kan stängas; ändras det som saknas
// visas det igen.
const PROGRESSIVE_LABELS = { meter: "Huvudmätare", price: "Elpris", indoor: "Innegivare",
  heat_pump: "Värmepump", car: "Bil och laddare", battery: "Batteri", solar: "Solceller" };
function progressiveCard(fillBanner, prog) {
  if (!prog || !prog.known || prog.level !== "partial" || !(prog.missing || []).length) return;
  const sig = prog.missing.join(",");
  if (localStorage.getItem("ew_progressive_dismissed") === sig) return;
  const names = prog.missing.map((m) => esc(I18N.tr(PROGRESSIVE_LABELS[m] || m))).join(", ");
  if (!fillBanner("progressiveslot", `<div class="card" id="progressivebanner" style="margin-bottom:16px;border-color:var(--primary,#1D6FB8)">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <div style="flex:1 1 260px;min-width:0">
          <b>🧩 ${esc(I18N.tr("Delvis hus: det här saknas ännu"))}</b>
          <div class="note" style="margin-top:4px;line-height:1.5"><span data-noi18n>${names}</span>. ${esc(I18N.tr("Huset kör vidare med det som finns. Lägg till resten när det passar, under Inställningar. Guiden behöver inte köras igen."))}</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="icobtn" id="progressiveopen" style="font-weight:700">${esc(I18N.tr("Komplettera under Inställningar"))}</button>
          <button class="icobtn" id="progressivedismiss">${esc(I18N.tr("Visa inte igen"))}</button>
        </div>
      </div>
    </div>`)) return;
  document.getElementById("progressiveopen").onclick = () => openPage("installningar");
  document.getElementById("progressivedismiss").onclick = () => {
    localStorage.setItem("ew_progressive_dismissed", sig);
    const slot = document.getElementById("progressiveslot");
    if (slot) slot.innerHTML = "";
  };
}

// #1021: kvitto per koppling. Samma vakt som larmar i motorn, synlig här:
// svarar elmätare/bil/laddbox/sol just nu? Okänt läge när hela Home
// Assistant är borta - då skylls det inte på enheten.
// Emil 2026-12-21: kortet hör hemma under System. På Översikt visas det
// bara vid fel (onlyFault), aldrig som grönt ✅-kort överst.
async function connectionCard(fillBanner, onlyFault) {
  let h;
  try { h = await api("api/connection-health"); } catch (e) { return; }
  const rows = (h && h.connections) || [];
  if (!h || !h.ok || !rows.length) return;
  const bad = rows.some((r) => r.state !== "ok");
  if (onlyFault && !bad) return;
  const line = (r) => {
    const mark = r.state === "ok" ? "✅" : r.state === "silent" ? "📡" : "❔";
    const word = r.state === "ok" ? "svarar" : r.state === "silent" ? "svarar inte" : "okänt läge";
    return `<div class="note" style="margin-top:4px">${mark} <span data-noi18n>${esc(r.name)}</span> ${esc(I18N.tr(word))} <span data-noi18n>(${esc(r.alive)}/${esc(r.total)})</span></div>`;
  };
  const solarSilent = rows.some((r) => r.kind === "solar" && r.state === "silent");
  const body = rows.map(line).join("") + (solarSilent
    ? `<div class="note" style="margin-top:6px">${esc(I18N.tr("Solcellerna svarar inte i Home Assistant. Kontrollera växelriktaren och dess integration i Home Assistant — en växelriktare som är av på natten kan se ut så här. Kortet försvinner av sig självt när den svarar igen, och finns en annan levande solgivare föreslår EnergyWizard bytet här på Översikt."))}</div>`
    : "");
  const html = bad
    ? `<div class="card" id="connectionbanner" style="margin-bottom:16px;border-color:var(--warn,#f59e0b)"><b>📡 ${esc(I18N.tr("Kopplingar"))}</b>${body}</div>`
    : `<div class="card" id="connectionbanner" style="margin-bottom:16px"><details><summary><b>✅ ${esc(I18N.tr("Kopplingar"))}</b></summary>${body}</details></div>`;
  fillBanner("connectionslot", html);
}

// #1021: Home Assistant tar inte emot token. Förut syntes det bara som ❌ i loggen och huset tystnade.
async function haTokenCard(fillBanner) {
  let h;
  try { h = await api("api/ha-auth"); } catch (e) { return; }
  if (!h || !h.ok) return;
  if (!h.rejected && h.unreachable && h.managed === "ui") {
    // #1021: adressen svarar inte alls - HA kan ha bytt IP. Leta på nätet
    // och byt med ett tryck; servern provar token mot nya adressen först
    // och sparar inget om den inte tas emot där.
    if (!fillBanner("tokenslot", `<div class="card" id="tokenbanner" style="margin-bottom:16px;border-color:var(--bad,#dc2626)">
        <b>📡 ${esc(I18N.tr("Home Assistant svarar inte på den sparade adressen"))}</b>
        <div class="note" style="margin-top:4px;line-height:1.5">${esc(I18N.tr("Home Assistant kan ha bytt IP-adress. Leta efter den på nätet och byt adress med ett tryck. Din token provas mot den nya adressen innan något sparas."))}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
          <button type="button" class="icobtn" id="hafind" style="font-weight:700">${esc(I18N.tr("Leta efter Home Assistant"))}</button>
        </div>
        <div class="note" id="hafindmsg" style="margin-top:6px"></div>
      </div>`)) return;
    document.getElementById("hafind").onclick = async () => {
      const msg = document.getElementById("hafindmsg");
      msg.textContent = I18N.tr("Letar på nätet…");
      try {
        const r = await api("api/setup/ha-suggest");
        const found = r && r.found && r.found.url;
        if (!found) { msg.textContent = I18N.tr("Hittade ingen Home Assistant på nätet. Kontrollera att den är igång och på samma nätverk."); return; }
        msg.innerHTML = `${esc(I18N.tr("Hittade Home Assistant på"))} <b data-noi18n>${esc(found)}</b> `;
        const btn = document.createElement("button");
        btn.type = "button"; btn.className = "icobtn"; btn.style.fontWeight = "700";
        btn.textContent = I18N.tr("Använd den här adressen");
        btn.onclick = async () => {
          try {
            await postJSON("api/setup/ha", { url: found, keep_token: true });
            msg.textContent = I18N.tr("Adressen är bytt. EnergyWizard pratar med Home Assistant igen.");
            setTimeout(() => { const slot = document.getElementById("tokenslot"); if (slot) slot.innerHTML = ""; }, 2500);
          } catch (e) { msg.textContent = userErr(e); }
        };
        msg.appendChild(btn);
      } catch (e) { msg.textContent = userErr(e); }
    };
    return;
  }
  if (!h.rejected) return;
  const link = h.ha_ui ? `<a href="${esc(h.ha_ui)}/profile/security" target="_blank" rel="noopener noreferrer">${esc(I18N.tr("Skapa en ny token i Home Assistant"))}</a>` : "";
  const form = h.managed === "ui" ? `<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <input type="password" id="tokennew" autocomplete="off" placeholder="${esc(I18N.tr("Klistra in den nya token"))}" style="flex:1 1 220px;min-width:0">
        <button type="button" class="icobtn" id="tokensave" style="font-weight:700">${esc(I18N.tr("Spara och prova"))}</button></div>
      <div class="note" id="tokenmsg" style="margin-top:6px"></div>`
    : `<div class="note" style="margin-top:6px">${esc(I18N.tr("Token står i .env (HA_TOKEN). Byt den där och starta om EnergyWizard."))}</div>`;
  if (!fillBanner("tokenslot", `<div class="card" id="tokenbanner" style="margin-bottom:16px;border-color:var(--bad,#dc2626)">
      <b>🔑 ${esc(I18N.tr("Home Assistant tar inte emot token"))}</b>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(I18N.tr("Token har gått ut eller tagits bort. Utan den kan EnergyWizard varken läsa eller styra något."))} ${link}</div>
      ${form}
    </div>`)) return;
  const btn = document.getElementById("tokensave");
  if (!btn) return;
  btn.onclick = async () => {
    const msg = document.getElementById("tokenmsg");
    try {
      const j = await postJSON("api/setup/ha", { keep_url: true, token: document.getElementById("tokennew").value });
      msg.textContent = j.message || "";
      document.getElementById("tokennew").value = "";
      setTimeout(() => { const slot = document.getElementById("tokenslot"); if (slot) slot.innerHTML = ""; }, 1500);
    } catch (e) { msg.textContent = userErr(e); }
  };
}

// #1021: disken varnas i UI långt innan databasen stannar (#1010), inte bara som notis klockan 08.
async function storageWarningCard(fillBanner) {
  let h;
  try { h = await api("api/storage-health"); } catch (e) { return; }
  if (!h || !h.ok || (h.level !== "warn" && h.level !== "critical" && h.db_ok !== false)) return;
  const crit = h.level === "critical" || h.db_ok === false;
  const n = (v, d) => fmt(Number(v), d, "");
  const dbDown = h.db_ok === false;
  if (!fillBanner("diskslot", `<div class="card" id="diskbanner" style="margin-bottom:16px;border-color:var(--${crit ? "bad,#dc2626" : "warn,#f59e0b"})">
      <b>${dbDown ? "🗄️" : "💾"} ${esc(I18N.tr(dbDown ? "Databasen svarar inte" : crit ? "Disken är nästan full" : "Disken börjar bli full"))}</b>
      <div class="note" style="margin-top:4px;line-height:1.5">${h.disk_pct != null ? `<span data-noi18n>${esc(n(h.disk_pct, 0))} %</span> ${esc(I18N.tr("använt"))}, <span data-noi18n>${esc(n(h.free_gb, 1))} GB</span> ${esc(I18N.tr("ledigt"))}.` : ""}
        ${h.db_gb != null ? `${esc(I18N.tr("Databasen tar"))} <span data-noi18n>${esc(n(h.db_gb, 1))} GB</span>.` : ""}
        ${h.days_left != null ? `${esc(I18N.tr("Med nuvarande tillväxt räcker det ungefär"))} <b data-noi18n>${esc(h.days_left)}</b> ${esc(I18N.tr("dygn till."))}` : ""}
        ${dbDown ? esc(I18N.tr("EnergyWizard kan inte nå sin databas just nu. Vanligast är att disken är full. Frigör plats på servern (t.ex. gamla säkerhetskopior i Home Assistant), starta sedan om EnergyWizard-tillägget och ladda om sidan. Styrningen fortsätter så gott den kan, men historik och planer sparas inte förrän databasen svarar igen."))
                 : esc(I18N.tr("När disken är full stannar databasen och styrningen. Frigör plats på servern eller utöka disken."))}</div>
    </div>`)) return;
}

// #1020: husets förbrukning ur Home Assistants timstatistik tills egen logg finns (14 dygn).
function importedHistorySpark(daily) {
  const vals = daily.map((r) => Number(r.kwh) || 0);
  const max = Math.max(...vals, 0.001);
  const w = 100 / vals.length;
  return `<svg viewBox="0 0 100 30" preserveAspectRatio="none" style="width:100%;height:44px;display:block;margin-top:8px" aria-hidden="true">${vals.map((v, i) =>
    `<rect x="${(i * w + w * 0.15).toFixed(2)}" y="${(30 - 28 * v / max).toFixed(2)}" width="${(w * 0.7).toFixed(2)}" height="${(28 * v / max).toFixed(2)}" rx="0.6" fill="var(--primary,#1D6FB8)" opacity="0.75"></rect>`).join("")}</svg>`;
}

async function importedHistoryCard(fillBanner) {
  let h;
  try { h = await api("api/history-import"); } catch (e) { return; }
  if (!h || !h.ok || !Array.isArray(h.daily) || !h.daily.length) return;
  const peaks = (h.peak_hours || []).map((x) => `${String(x).padStart(2, "0")}:00`).join(", ");
  if (!fillBanner("historyslot", `<div class="card" id="historybanner" style="margin-bottom:16px">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap">
        <div style="flex:1 1 260px;min-width:0">
          <b>📈 Ditt hus de senaste veckorna</b>
          <div class="note" style="margin-top:4px;line-height:1.5"><span>Importerad historik ur Home Assistant, inte EnergyWizards egen mätning.</span>
            <span>Köpt el i snitt</span> <b data-noi18n>${esc(fmt(h.avg_kwh_day, 1, ""))} kWh</b> <span>per dygn</span> (<span data-noi18n>${esc(h.days)}</span> <span>hela dygn</span>).
            ${peaks ? `<span>Mest el går åt timmarna</span> <b data-noi18n>${esc(peaks)}</b>${h.peak_share_pct != null ? ` (<span data-noi18n>${esc(h.peak_share_pct)} %</span> <span>av dygnet</span>)` : ""}.` : ""}
            <span>Besparingen visas först när EnergyWizard har styrt och mätt själv.</span></div>
          ${importedHistorySpark(h.daily)}
        </div>
        <button class="icobtn" id="historydismiss">Visa inte igen</button>
      </div>
    </div>`)) return;
  document.getElementById("historydismiss").onclick = () => {
    localStorage.setItem("ew_history_import_dismissed", "1");
    const slot = document.getElementById("historyslot");
    if (slot) slot.innerHTML = "";
  };
}

// #1025: "vi har sett att laddboxen laddar på L2 (1 fas) - stämmer det?" ur huvudmätarens fasströmmar.
async function learnedPhasesNote() {
  let d;
  try { d = await api("api/house-config/charger-phases-learned"); } catch (e) { return; }
  const panel = document.getElementById("configuredCars");
  if (!panel || !d || !(d.learned || []).length) return;
  const box = document.createElement("div");
  box.className = "note";
  box.style.marginBottom = "8px";
  box.innerHTML = d.learned.map((r) => `${esc(I18N.tr("Uppmätt ur elmätaren"))}: ${esc(I18N.tr(r.source === "ev_carport_power_kw" ? "andra laddboxen" : "laddboxen"))} ` +
    `${esc(I18N.tr("laddar på"))} <b data-noi18n>${esc(r.on.join(", "))}</b> (${r.phases === 1 ? esc(I18N.tr("1 fas")) : r.phases + " " + esc(I18N.tr("faser"))}, ~<span data-noi18n>${esc(r.power_kw)}</span> kW). ` +
    `${esc(I18N.tr("Stämmer det inte med fasvalet nedan, ändra det."))}`).join("<br>");
  panel.prepend(box);
}

// #1025: inlärningsförslag ur husets egen historik.
// Förslag bara: användarens rättelse vinner och föreslås aldrig tillbaka.
async function learnedHouseNote() {
  let d;
  try { d = await api("api/learned-house"); } catch (e) { return; }
  const panel = document.getElementById("configuredCars");
  if (!panel || !d || !(d.proposals || []).length) return;
  const conf = { high: "säker", medium: "ganska säker", low: "osäker" };
  const label = { car_battery_kwh: "bilens batteri", thermal_tau_h: "husets tidskonstant" };
  const unit = { car_battery_kwh: "kWh", thermal_tau_h: "timmar" };
  const box = document.createElement("div");
  box.className = "note";
  box.style.marginBottom = "8px";
  box.innerHTML = d.proposals.map((p) =>
    `<div style="margin-bottom:6px"><span>Vi har lärt oss</span> <span>${esc(I18N.tr(label[p.key] || p.key))}</span>: ` +
    `<b data-noi18n>${esc(p.learned)} ${esc(I18N.tr(unit[p.key] || ""))}</b> ` +
    `(<span data-noi18n>${esc(p.n || 0)}</span> <span>observationer</span>, <span>${esc(I18N.tr(conf[p.confidence] || "osäker"))}</span>)` +
    `${p.configured != null ? ` <span>mot inställt</span> <span data-noi18n>${esc(p.configured)}</span>` : ""}. ` +
    `<span>Stämmer det inte, rätta här:</span> ` +
    `<input type="number" step="0.1" min="0" style="width:6em" data-learned-fix="${esc(p.key)}" aria-label="${esc(I18N.tr("Rätt värde"))}"> ` +
    `<button type="button" class="icobtn" data-learned-save="${esc(p.key)}"><span>Spara rättelsen</span></button></div>`).join("");
  panel.prepend(box);
  box.querySelectorAll("[data-learned-save]").forEach((btn) => {
    btn.onclick = async () => {
      const input = box.querySelector(`[data-learned-fix="${btn.dataset.learnedSave}"]`);
      try {
        await postJSON("api/learned-house/correction", { key: btn.dataset.learnedSave, value: Number(input.value) });
        toast(I18N.tr("Rättelsen är sparad och vinner över inlärningen"));
        box.remove();
      } catch (e) { toast(userErr(e)); }
    };
  });
}
async function mountConfiguredCars() {
  const panel = document.getElementById("configuredCars");
  if (!panel) return;
  try {
    const [{ cars, chargers }, st] = await Promise.all([
      api("api/house-config/cars?choices=1", { cache: "no-store" }),
      api("api/house-config-status").catch(() => ({ writable: false })),
    ]);
    const loneChargers = Array.isArray(chargers) ? chargers : [];
    const manualForm = st && st.writable ? `
      <div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--line)">
        <div style="font-weight:700"><span>Lägg till bil manuellt</span></div>
        <div class="note" style="margin-top:4px"><span>För en bil som inte finns i Home Assistant. Ange namn, batteristorlek och laddnivå själv och välj laddaren bilen laddar på. Laddningen styrs genom laddaren. Uppdatera laddnivån när du kopplar in bilen.</span></div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px">
          <label style="display:flex;flex-direction:column;gap:4px;flex:2 1 160px"><span class="note">Bilens namn</span>
            <input id="manual-car-name" type="text" placeholder="Zeekr 7X" maxlength="60"></label>
          <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 90px"><span class="note">Batteri (kWh)</span>
            <input id="manual-car-kwh" type="number" min="1" max="300" step="0.1" placeholder="100"></label>
          <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 90px"><span class="note">Laddnivå nu (%)</span>
            <input id="manual-car-soc" type="number" min="0" max="100" step="1" placeholder="50"></label>
          <label style="display:flex;flex-direction:column;gap:4px;flex:2 1 160px"><span class="note">Laddare</span>
            <select id="manual-car-charger">
              <option value="">Ingen laddare än</option>
              ${loneChargers.map((ch) => `<option value="${esc(ch.id)}" data-noi18n>${esc(ch.id)}</option>`).join("")}
            </select></label>
        </div>
        ${loneChargers.length ? "" : `<div class="note" style="margin-top:6px"><span>Ingen ledig laddare finns i installationen än. Skanna Home Assistant nedan, kryssa i laddaren och tryck Spara och starta först - sedan går den att välja här.</span></div>`}
        <button type="button" class="icobtn" id="manual-car-add" style="margin-top:10px;font-weight:700">Lägg till bilen</button>
        <div class="note" id="manual-car-msg" style="margin-top:6px"></div>
      </div>` : "";
    if (typeof learnedPhasesNote === "function") learnedPhasesNote();
    if (typeof learnedHouseNote === "function") learnedHouseNote();
    panel.innerHTML = (cars.length ? cars.map((car, i) => {
      const options = Array.isArray(car.soc_options) ? car.soc_options : [];
      const picker = car.manual
        ? `<div><span>Manuell bil</span> · <span>Laddare</span>: <code data-noi18n>${esc(car.charger_id ?? "–")}</code></div>
           <label style="display:block;margin-top:6px"><span>Laddnivå nu (%)</span>
             <input type="number" class="cfg-manual-soc" data-i="${i}" min="0" max="100" step="1" value="${esc(car.manual_soc ?? "")}" style="width:88px"></label>
           <div class="note">Uppdatera laddnivån när du kopplar in bilen.</div>
           <button type="button" class="icobtn cfg-manual-soc-save" data-i="${i}" style="margin-top:8px">Spara laddnivå</button>
           <button type="button" class="icobtn cfg-manual-remove" data-i="${i}" style="margin-top:8px">Ta bort bilen</button>
           <div class="note cfg-manual-msg" data-i="${i}"></div>`
        : st && st.writable && options.length > 1
        ? `${carSocSelect(car, i, "cfg-car-soc")}
           <div class="note">Välj bilens laddnivå, inte 12 V-batteriet.</div>
           <button type="button" class="icobtn cfg-car-soc-save" data-i="${i}" style="margin-top:8px">Spara laddnivå</button>
           <div class="note cfg-car-soc-msg" data-i="${i}"></div>`
        : `<div><span>Laddnivå</span> <code data-noi18n>${esc(car.soc ?? "–")}</code></div>`;
      return `<div class="note" style="margin-top:8px;overflow-wrap:anywhere">
        <b data-noi18n>${esc(car.name || car.id || "–")}</b> · <span data-noi18n>${esc(car.driver ?? "–")}</span> · <span data-noi18n>${esc(car.battery_kwh == null ? "–" : car.battery_kwh + " kWh")}</span><br>
        ${picker}
        <label style="display:block;margin-top:6px"><span>Laddar på</span>
          <select class="cfg-car-phases" data-i="${i}">
            <option value="auto"${car.phases === "auto" ? " selected" : ""}>Auto</option>
            <option value="1"${car.phases === "1" ? " selected" : ""}>1 fas (max ~3,3 kW)</option>
            <option value="3"${car.phases === "3" ? " selected" : ""}>3 fas</option>
          </select></label>
        <button type="button" class="icobtn cfg-car-phases-save" data-i="${i}" style="margin-top:6px">Spara fasval</button>
        <div class="note cfg-car-phases-msg" data-i="${i}"></div>
        <span>Kabel</span> <code data-noi18n>${esc(car.plugged_in ?? "–")}</code> · <span>Klimat</span> <code data-noi18n>${esc(car.climate ?? "–")}</code>
      </div>`;
    }).join("") : '<div class="note">Inga bilar är konfigurerade.</div>') + manualForm;
    if (typeof foldSection === "function") foldSection(panel, cars.length
      ? cars.map((car) => `${car.name || car.id}${car.manual && car.manual_soc != null ? " " + car.manual_soc + " %" : ""}`).join(" · ")
      : "Inga bilar ännu", !cars.length);
    // Manuell bil kopplas först; fas- och sensorknapparna nedan behåller sin ordning.
    panel.querySelectorAll(".cfg-manual-soc-save").forEach((btn) => {
      btn.onclick = async () => {
        const car = cars[btn.dataset.i];
        const input = panel.querySelector(`.cfg-manual-soc[data-i="${btn.dataset.i}"]`);
        const msg = panel.querySelector(`.cfg-manual-msg[data-i="${btn.dataset.i}"]`);
        if (!car || !input) return;
        try {
          const saved = await postJSON("api/house-config/manual-car-soc", { id: car.id, manual_soc: input.value });
          if (msg) msg.textContent = say(saved.message || "");
        } catch (e) { if (msg) msg.textContent = say(userErr(e)); }
      };
    });
    panel.querySelectorAll(".cfg-manual-remove").forEach((btn) => {
      btn.onclick = async () => {
        const car = cars[btn.dataset.i];
        const msg = panel.querySelector(`.cfg-manual-msg[data-i="${btn.dataset.i}"]`);
        if (!car) return;
        if (!confirm(`Ta bort bilen ${car.name || car.id}? Laddschemat för bilen slutar gälla. Det går att lägga till den igen senare.`)) return;
        try {
          const saved = await postJSON("api/house-config/manual-car-remove", { id: car.id });
          if (msg) msg.textContent = say(saved.message || "");
          mountConfiguredCars();
        } catch (e) { if (msg) msg.textContent = say(userErr(e)); }
      };
    });
    const addBtn = panel.querySelector ? panel.querySelector("#manual-car-add") : null;
    if (addBtn) addBtn.onclick = async () => {
      const msg = panel.querySelector("#manual-car-msg");
      const val = (id) => (panel.querySelector(id) || {}).value || "";
      try {
        const saved = await postJSON("api/house-config/manual-car", {
          name: val("#manual-car-name"), battery_kwh: val("#manual-car-kwh"),
          manual_soc: val("#manual-car-soc"), charger_id: val("#manual-car-charger") || null,
        });
        if (msg) msg.textContent = say(saved.message || "");
        mountConfiguredCars();
      } catch (e) { if (msg) msg.textContent = say(userErr(e)); }
    };
    panel.querySelectorAll(".cfg-car-phases-save").forEach((btn) => {
      btn.onclick = async () => {
        const car = cars[btn.dataset.i];
        const sel = panel.querySelector(`.cfg-car-phases[data-i="${btn.dataset.i}"]`);
        const msg = panel.querySelector(`.cfg-car-phases-msg[data-i="${btn.dataset.i}"]`);
        try { const saved = await postJSON("api/house-config/car-phases", { id: car.id, phases: sel.value });
          if (msg) msg.textContent = say(saved.message || ""); }
        catch (e) { if (msg) msg.textContent = say(userErr(e)); }
      };
    });
    panel.querySelectorAll(".cfg-car-soc-save").forEach((btn) => {
      btn.onclick = async () => {
        const car = cars[btn.dataset.i];
        const sel = panel.querySelector(`.cfg-car-soc[data-i="${btn.dataset.i}"]`);
        const msg = panel.querySelector(`.cfg-car-soc-msg[data-i="${btn.dataset.i}"]`);
        if (!car || !sel) return;
        if (msg) msg.textContent = say("Sparar…");
        try {
          const saved = await postJSON("api/house-config/car-soc", { id: car.id, soc: sel.value });
          if (msg) msg.textContent = say(saved.message || "");
        } catch (e) {
          if (msg) msg.textContent = say(userErr(e));
        }
      };
    });
  } catch (_) {
    panel.textContent = "Kunde inte läsa bilar från house_config.yaml.";
  }
}

// Para Android-app (#785): QR-koden genereras lokalt på servern (smartbox/qr_svg.py),
// råtoken visas en gång och sparas aldrig i webbläsaren. Bara ägaren kan skapa
// och återkalla tokens (403 för familj/gäst/flottkonto).
const ANDROID_APK_URL = "https://murre87.github.io/energywizard/downloads/energywizard-android.apk";
const ANDROID_RELEASES_URL = "https://murre87.github.io/energywizard/#android";

async function mountPairAndroid() {
  const card = document.getElementById("paircard");
  if (!card) return;
  let tokens;
  try { tokens = (await api("api/tokens")).tokens || []; } catch (e) {
    const notice = document.getElementById("pairowneronly");
    if (notice) notice.hidden = false;
    return;
  }
  card.hidden = false;
  const mobileUrl = new URL("mobile", window.location.href).href.replace(/\/$/, "");
  const loopback = ["localhost", "127.0.0.1", "::1"].includes(window.location.hostname);
  if (loopback) {
    const local = document.getElementById("pairlocal");
    if (local) { local.value = ""; local.placeholder = "http://192.168.x.x:8503/mobile"; }
    const note = document.createElement("div");
    note.className = "note"; note.style.marginTop = "8px";
    note.textContent = "Du är inne via localhost, så telefonen kan inte använda den adressen. Skriv husets LAN-adress (t.ex. http://192.168.1.10:8503/mobile) som lokal adress innan du skapar QR-koden.";
    if (local && local.parentElement) local.parentElement.appendChild(note);
  } else if (window.location.protocol === "https:") {
    document.getElementById("pairremote").value = mobileUrl;
  } else {
    document.getElementById("pairlocal").value = mobileUrl;
  }
  const roleName = { owner: "Ägare", family: "Familj", guest: "Gäst" };
  const renderList = (list) => {
    const box = document.getElementById("pairlist");
    if (!list.length) { box.innerHTML = `<div class="note">Inga parade enheter än.</div>`; return; }
    box.innerHTML = `<div style="font-weight:700;margin-bottom:6px">Parade enheter</div>` + list.map(t => `
      <div style="display:flex;justify-content:space-between;gap:10px;align-items:center;padding:6px 0;border-top:1px solid var(--line)">
        <div><b>${esc(t.name)}</b> <span class="note">${esc(roleName[t.role] || t.role)} · ${esc(t.prefix)}… · ${t.last_used_at ? "senast använd " + esc(String(t.last_used_at).slice(0, 10)) : "aldrig använd"}</span></div>
        <button class="icobtn" data-revoke="${esc(t.id)}">Återkalla</button>
      </div>`).join("");
    box.querySelectorAll("[data-revoke]").forEach(b => b.onclick = async () => {
      if (!confirm("Återkalla enhetstoken? Telefonen loggas ut och måste paras igen.")) return;
      try {
        await api(`api/tokens/${encodeURIComponent(b.dataset.revoke)}`, { method: "DELETE" });
        toast("Enhetstoken återkallad");
        renderList((await api("api/tokens")).tokens || []);
      } catch (e) { toast("⚠️ " + userErr(e)); }
    });
  };
  renderList(tokens);
  document.getElementById("pairbtn").onclick = async (ev) => {
    if (ev.target.disabled) return;
    const nameEl = document.getElementById("pairname");
    const name = nameEl.value.trim();
    if (!name) {
      toast("⚠️ Ange ett enhetsnamn");
      nameEl.setAttribute("aria-invalid", "true");
      nameEl.scrollIntoView({ block: "center", behavior: "smooth" });
      nameEl.focus({ preventScroll: true });
      return;
    }
    nameEl.removeAttribute("aria-invalid");
    ev.target.disabled = true;
    try {
      const res = await api("api/tokens", { method: "POST", body: JSON.stringify({
        name,
        role: document.getElementById("pairrole").value,
        remote_url: document.getElementById("pairremote").value.trim(),
        local_url: document.getElementById("pairlocal").value.trim(),
      }) });
      const box = document.getElementById("pairresult");
      // På själva telefonen går QR-koden inte att skanna: visa en tryckbar
      // länk med samma ewpair://v1-URI som QR-koden innehåller. Appen
      // registrerar schemat som deep link (AndroidManifest). På dator
      // utelämnas knappen, där är QR/kopiera rätt väg.
      const openInApp = /Android/i.test(navigator.userAgent)
        ? `<a class="icobtn" id="pairopen" href="${esc(res.pairing_uri)}" style="text-decoration:none;font-weight:700">Öppna i Android-appen</a>`
        : "";
      box.innerHTML = `
        <div style="display:inline-block;padding:12px;background:#fff;border-radius:12px" id="pairqr"></div>
        <div class="note" style="margin-top:8px"><b>Visas bara en gång</b> – öppna eller kopiera anslutningslänken, eller skanna QR-koden med EnergyWizard-appen.</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          ${openInApp}
          <button class="icobtn" id="paircopy">Kopiera anslutningslänk</button>
          <a class="icobtn" href="${ANDROID_APK_URL}" target="_blank" rel="noopener" style="text-decoration:none">⬇️ Ladda ner Android-appen (APK)</a>
        </div>`;
      const svgDoc = new DOMParser().parseFromString(res.qr_svg, "image/svg+xml");
      document.getElementById("pairqr").appendChild(document.importNode(svgDoc.documentElement, true));
      document.getElementById("paircopy").onclick = async () => {
        try { await navigator.clipboard.writeText(res.pairing_uri); toast("Anslutningslänken kopierad"); }
        catch (e) { toast("⚠️ Kunde inte kopiera"); }
      };
      renderList((await api("api/tokens")).tokens || []);
    } catch (e) { toast("⚠️ " + userErr(e)); }
    finally { ev.target.disabled = false; }
  };
}

async function renderApp() {
  const main = document.getElementById("main");
  const mobileUrl = new URL("mobile", window.location.href).href.replace(/\/$/, "");
  const loopback = ["localhost", "127.0.0.1", "::1"].includes(window.location.hostname);
  const activePort = window.location.port || (window.location.protocol === "https:" ? "443" : "8503");
  main.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.2rem;font-weight:700">📱 EnergyWizard för Android</div>
      <div class="note" style="margin-top:6px;line-height:1.5">
        Följ husets elflöde i realtid, anpassa och flytta kort direkt på skärmen, styr elbilsladdning, värmepump och spabad och växla automatiskt mellan hemma-WiFi och mobilnät. När en ny version släpps får du en avisering som uppdaterar appen med ett tryck.
      </div>
      <div class="grid" style="margin-top:12px">
        <div class="stat">
          <div class="l">Widget 1 · 2×2 till 4×4</div>
          <b>Elpris och 24h-prisgraf</b>
          <div class="note">Pris nu, billigaste fönster, 24h-staplar med Nu-pil eller 4×4 Allt i en.</div>
        </div>
        <div class="stat">
          <div class="l">Widget 2 · 2×2 till 4×4</div>
          <b>Kommande körningar</b>
          <div class="note">12-timmars tidslinje för varmvatten, batteri, elbil, värmepump och spabad.</div>
        </div>
        <div class="stat">
          <div class="l">Widget 3 · 2×2 till 4×2</div>
          <b>Elbil och snabbladdning</b>
          <div class="note">Laddnivå med batteristapel, nästa laddfönster samt knapparna Ladda nu och Auto.</div>
        </div>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px">
        <a class="icobtn" href="${ANDROID_APK_URL}" target="_blank" rel="noopener" style="text-decoration:none;font-weight:700">⬇️ Ladda ner senaste APK</a>
        <a class="icobtn" href="${ANDROID_RELEASES_URL}" target="_blank" rel="noopener" style="text-decoration:none">Alla versioner på GitHub</a>
        <a class="icobtn" href="mobile/" style="text-decoration:none">🌐 Öppna mobilvyn i webbläsaren</a>
      </div>
    </div>

    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">🌐 Komma åt appen utanför hemma-WiFi</div>
      <div class="note" style="margin-top:6px;line-height:1.6">
        På hemma-WiFi fungerar appen direkt utan någon routerinställning.<br>
        För att appen ska fungera även när du är borta (4G/5G) behöver du <b>öppna samma port som för webbdashboarden</b> i din router:
        <ul style="margin:8px 0 6px 18px;padding:0">
          <li><b>Port 8503</b> (EnergyWizards webbdashboard), eller <b>port 443 (HTTPS)</b> om du kör en reverse proxy med eget certifikat framför port 8503.</li>
          <li><b>Ingen separat app-port (8502) behövs</b> – Android-appen använder samma port och samma adress som webbdashboarden under <code>/mobile</code> ${loopback ? "(du är inne via localhost - telefonen behöver husets LAN-adress i stället)" : `(just nu: <code style="overflow-wrap:anywhere;word-break:break-word">${esc(mobileUrl)}</code>, port <code>${esc(activePort)}</code>)`}.</li>
          <li>Extern adress i appen kräver <b>HTTPS</b>.</li>
        </ul>
      </div>
    </div>

    <div class="card" style="margin-bottom:16px" id="pairowneronly" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔗 Para Android-app</div>
      <div class="note" style="margin-top:4px">Be husets ägare logga in och skapa en anslutningslänk eller QR-kod här för att para din telefon.</div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:10px">
        <a class="icobtn" href="${ANDROID_APK_URL}" target="_blank" rel="noopener" style="text-decoration:none">⬇️ Ladda ner Android-appen (APK)</a>
        <a class="note" href="${ANDROID_RELEASES_URL}" target="_blank" rel="noopener">Alla versioner på GitHub</a>
      </div>
    </div>

    <div class="card" style="margin-bottom:16px" id="paircard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔗 Para Android-app</div>
      <div class="note" style="margin-top:4px">Skapa en anslutningslänk och QR-kod för att koppla upp EnergyWizard-appen på Android-telefonen. Öppna länken direkt på telefonen, kopiera den, eller skanna QR-koden. Telefonen får en egen enhetstoken som du kan återkalla här när som helst.</div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:10px">
        <a class="icobtn" href="${ANDROID_APK_URL}" target="_blank" rel="noopener" style="text-decoration:none;font-weight:700">⬇️ Ladda ner Android-appen (APK)</a>
        <a class="note" href="${ANDROID_RELEASES_URL}" target="_blank" rel="noopener">Alla versioner på GitHub</a>
      </div>
      <div style="display:grid;gap:10px;margin-top:12px;max-width:520px">
        <label>Enhetsnamn
          <input id="pairname" type="text" maxlength="80" placeholder="Min Android"></label>
        <label>Roll
          <select id="pairrole">
            <option value="family" selected>Familj</option>
            <option value="owner">Ägare (full åtkomst)</option>
            <option value="guest">Gäst (bara titta)</option>
          </select></label>
        <label>Extern adress (HTTPS – samma port som webbdashboarden)
          <input id="pairremote" type="url" placeholder="https://din-adress.se/mobile"></label>
        <label>Lokal adress (valfri – samma port 8503 som webbdashboarden)
          <input id="pairlocal" type="url" placeholder="http://energywizard.local:8503/mobile"></label>
        <div><button class="icobtn" id="pairbtn">Skapa anslutningslänk &amp; QR-kod</button></div>
      </div>
      <div id="pairresult" style="margin-top:14px"></div>
      <div id="pairlist" style="margin-top:14px"></div>
    </div>`;
  mountPairAndroid();
}

// #774 punkt 8: Inställningar är fyra grupper. Statuskorten ritas på System.
const SETTINGS_GROUPS = [
  { id: "utrustning", name: "Utrustning" },
  { id: "elpris", name: "Elpris och batteri" },
  { id: "styrning", name: "Styrning" },
  { id: "appen", name: "Appen" },
];

function settingsNavHtml(groups) {
  return `<nav class="setnav" aria-label="Inställningar">` + (groups || []).map((g) =>
    `<button type="button" class="setnavbtn" data-set="${esc(g.id)}">${esc(g.name)}</button>`
  ).join("") + `</nav>`;
}

function settingsGroupHtml(id, inner) {
  const g = SETTINGS_GROUPS.find((x) => x.id === id);
  if (!g) throw new Error(id);
  return `<section class="setgroup" id="set-${g.id}"><h2 class="sethead">${esc(g.name)}</h2>${inner}</section>`;
}

function houseStatusCardsHtml() {
  return `<section class="setgroup" id="set-status"><h2 class="sethead">Status</h2>
    <div class="card" style="margin-bottom:16px" id="snapshotstatuscard">
      <h2>Planernas ögonblicksbilder</h2>
      <div id="snapshotstatusbody" class="note">⏳ Laddar status…<div role="progressbar" aria-label="Laddar" style="height:10px;border-radius:5px;background:var(--line);overflow:hidden;margin:8px 0"><div style="height:100%;width:40%;background:var(--acc);animation:ewload 1.2s ease-in-out infinite alternate"></div></div><style>@keyframes ewload{from{margin-left:0}to{margin-left:60%}}</style></div>
      <button class="icobtn" id="snapshotstatusrefresh" style="margin-top:8px">Uppdatera status</button>
    </div>
    <div class="card" style="margin-bottom:16px" id="hotwaterstatuscard" hidden>
      <h2>Varmvatten – rådgivande plan</h2>
      <div id="hotwaterstatusbody" class="note">⏳ Laddar status…<div role="progressbar" aria-label="Laddar" style="height:10px;border-radius:5px;background:var(--line);overflow:hidden;margin:8px 0"><div style="height:100%;width:40%;background:var(--acc);animation:ewload 1.2s ease-in-out infinite alternate"></div></div><style>@keyframes ewload{from{margin-left:0}to{margin-left:60%}}</style></div>
      <button class="icobtn" id="hotwaterstatusrefresh" style="margin-top:8px">Uppdatera status</button>
    </div>
    <div class="card" style="margin-bottom:16px" id="hotwatercontrolcard" hidden>
      <h2>Varmvattenstyrning</h2>
      <div id="hotwatercontrolbody" class="note">⏳ Laddar status…<div role="progressbar" aria-label="Laddar" style="height:10px;border-radius:5px;background:var(--line);overflow:hidden;margin:8px 0"><div style="height:100%;width:40%;background:var(--acc);animation:ewload 1.2s ease-in-out infinite alternate"></div></div><style>@keyframes ewload{from{margin-left:0}to{margin-left:60%}}</style></div>
      <button class="icobtn" id="hotwatercontrolrefresh" style="margin-top:8px">Uppdatera status</button>
    </div>
    <div class="card" style="margin-bottom:16px" id="smartplugstatuscard" hidden>
      <h2>🔌 <span>Smarta kontakter – status och besparing</span></h2>
      <div id="smartplugstatusbody" class="note">Laddar…</div>
      <button class="icobtn" id="smartplugstatusrefresh" style="margin-top:8px">Uppdatera status</button>
    </div>
  </section>`;
}

function mountHouseStatus() {
  mountSnapshotStatus();
  const snap = document.getElementById("snapshotstatusrefresh");
  if (snap) snap.onclick = mountSnapshotStatus;
  mountHotWaterStatus();
  const hw = document.getElementById("hotwaterstatusrefresh");
  if (hw) hw.onclick = mountHotWaterStatus;
  mountHotWaterControl();
  const hwc = document.getElementById("hotwatercontrolrefresh");
  if (hwc) hwc.onclick = mountHotWaterControl;
  mountSmartPlugStatus();
  const plugs = document.getElementById("smartplugstatusrefresh");
  if (plugs) plugs.onclick = mountSmartPlugStatus;
}

function wireSettingsNav() {
  const main = document.getElementById("main");
  const nav = main && main.querySelector(".setnav");
  if (!main || !nav) return;
  const buttons = [...nav.querySelectorAll("[data-set]")];
  const groups = buttons.map((b) => document.getElementById("set-" + b.dataset.set)).filter(Boolean);
  const mark = () => {
    if (!nav.isConnected) {
      main.removeEventListener("scroll", mark);
      if (main._setnav === mark) main._setnav = null;
      return;
    }
    const line = main.getBoundingClientRect().top + 72;
    let current = buttons[0] ? buttons[0].dataset.set : "";
    for (const g of groups) {
      if (g.getBoundingClientRect().top <= line) current = g.id.slice(4);
    }
    buttons.forEach((b) => {
      const on = b.dataset.set === current;
      b.classList.toggle("on", on);
      if (on) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    });
  };
  buttons.forEach((b) => {
    b.onclick = () => {
      const el = document.getElementById("set-" + b.dataset.set);
      if (el) el.scrollIntoView({ block: "start" });
      mark();
    };
  });
  if (main._setnav) main.removeEventListener("scroll", main._setnav);
  main._setnav = mark;
  main.addEventListener("scroll", mark, { passive: true });
  mark();
}

// Lampmeny (#889): premium vid registrering. Oregistrerad ser förklaring + befintliga grupper,
// men befintliga lampknappar och handredigerad konfig låses inte. Scheman körs lokalt i motorn.
let _lamp = null;
const LAMP_DAYS = ["Mån", "Tis", "Ons", "Tor", "Fre", "Lör", "Sön"];

async function mountLampMenu() {
  const body = document.getElementById("lampbody");
  if (!body) return;
  let d;
  try { d = await api("api/lamp-menu"); } catch (e) { body.innerHTML = `<div class="note">${esc(userErr(e))}</div>`; return; }
  _lamp = { config: d.config, entities: [] };
  if (!d.entitled && !d.registered) {
    const groups = (d.config.groups || []).map((g) =>
      `<div class="note">${esc(g.name)}: ${g.entities.length} <span>lampor valda</span></div>`).join("");
    body.innerHTML = `
      <div class="note" style="line-height:1.5"><span>Lampmenyn ingår med molnplaneringen, som är på från början. Där väljer du lampor från Home Assistant, gör egna grupper och sätter scheman för tändning och släckning, med fasta tider eller soluppgång och solnedgång. Scheman körs lokalt hemma hos dig och fortsätter fungera även om molnet är nere.</span></div>
      <div class="note" style="margin-top:8px;line-height:1.5"><span>Det du redan har fortsätter fungera utan registrering: lampknapparna i appen och dina nuvarande grupper låses inte. Registreringen är gratis under den öppna betan.</span></div>
      ${groups ? `<div style="margin-top:10px">${groups}</div>` : ""}
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px"><input id="lampmail" type="email" inputmode="email" autocomplete="email" placeholder="din@epost.se" style="flex:1;min-width:200px"><button class="icobtn" id="lampreg">Registrera mig gratis</button></div>
      <div id="lampmsg" class="note" style="margin-top:6px;color:var(--bad)"></div>`;
    document.getElementById("lampreg").onclick = async (ev) => {
      ev.target.disabled = true;
      try {
        await postJSON("api/portal/register", { email: document.getElementById("lampmail").value || "" });
        mountLampMenu();
      } catch (e) {
        document.getElementById("lampmsg").textContent = window.I18N ? I18N.tr(userErr(e)) : userErr(e);
        ev.target.disabled = false;
      }
    };
    return;
  }
  try { const le = await api("api/lamp-menu/entities"); _lamp.entities = le.entities || []; _lamp.haGroups = le.ha_groups || []; _lamp.entitiesError = ""; }
  catch (e) { _lamp.entities = []; _lamp.haGroups = []; _lamp.entitiesError = userErr(e); }
  renderLampMenu();
}

function lampEntityOptions(selected) {
  const sel = new Set(selected || []);
  const known = new Set(_lamp.entities.map((e) => e.entity));
  const extra = [...sel].filter((e) => !known.has(e)).map((e) => ({ entity: e, name: e, area: null, state: null }));
  return [..._lamp.entities, ...extra].map((e) =>
    `<option value="${esc(e.entity)}"${sel.has(e.entity) ? " selected" : ""}>${e.name && e.name !== e.entity ? esc(e.name) + (e.area ? " · " + esc(e.area) : "") + " (" + esc(e.entity) + ")" : esc(e.entity)}</option>`).join("");
}

function lampScheduleHtml(s) {
  const days = new Set(s.days && s.days.length ? s.days : [0, 1, 2, 3, 4, 5, 6]);
  return `<div class="lampsched" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">
    <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" class="ls-enabled"${s.enabled === false ? "" : " checked"}> <span>Aktivt</span></label>
    <select class="ls-action"><option value="on"${s.action === "on" ? " selected" : ""}>Tänd</option><option value="off"${s.action === "off" ? " selected" : ""}>Släck</option></select>
    <select class="ls-trigger">
      <option value="time"${s.trigger === "time" ? " selected" : ""}>Fast tid</option>
      <option value="sunrise"${s.trigger === "sunrise" ? " selected" : ""}>Soluppgång</option>
      <option value="sunset"${s.trigger === "sunset" ? " selected" : ""}>Solnedgång</option>
    </select>
    <input class="ls-time" type="time" value="${esc(s.time || "18:00")}">
    <label style="display:flex;gap:6px;align-items:center"><span>Förskjutning (min)</span> <input class="ls-offset" type="number" min="-180" max="180" step="5" value="${esc(Number(s.offset_min) || 0)}" style="width:5em"></label>
    <span>${LAMP_DAYS.map((d, i) => `<label style="margin-right:4px"><input type="checkbox" class="ls-day" value="${esc(i)}"${days.has(i) ? " checked" : ""}> ${d}</label>`).join("")}</span>
    <button type="button" class="icobtn ls-del">Ta bort schema</button>
  </div>`;
}

function renderLampMenu() {
  const body = document.getElementById("lampbody");
  if (!body || !_lamp) return;
  const cfg = _lamp.config;
  const groups = (cfg.groups || []).map((g, gi) => `
    <div class="lampgroup" data-id="${esc(g.id)}" style="border:1px solid var(--line);border-radius:10px;padding:12px;margin-top:12px">
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <input class="lg-name" type="text" value="${esc(g.name)}" maxlength="60" style="flex:1;min-width:160px" aria-label="Gruppnamn">
        <button type="button" class="icobtn lg-on">Tänd nu</button>
        <button type="button" class="icobtn lg-off">Släck nu</button>
        <button type="button" class="icobtn lg-del">Ta bort grupp</button>
      </div>
      <label style="display:block;margin-top:10px"><span>Lampor i gruppen</span>
        <select class="lg-entities" multiple size="6" style="width:100%">${lampEntityOptions(g.entities)}</select></label>
      <div class="note"><span>${typeof matchMedia === "function" && matchMedia("(pointer:coarse)").matches ? "Tryck på lampor för att välja flera." : "Håll inne Ctrl eller Cmd för att välja flera lampor."}</span></div>
      <div class="lg-schedules">${(g.schedules || []).map(lampScheduleHtml).join("")}</div>
      <button type="button" class="icobtn lg-addsched" style="margin-top:8px">Lägg till schema</button>
    </div>`).join("");
  const ns = cfg.night_skip || {};
  body.innerHTML = `
    ${_lamp.entitiesError ? `<div class="note" role="alert" style="color:var(--bad,#b42318);font-weight:600">Lamporna kunde inte läsas från Home Assistant (${esc(_lamp.entitiesError)}). Dina sparade grupper visas ändå, men nya lampor går inte att välja förrän Home Assistant svarar. Inget har ändrats.</div>` : ""}
    <div class="note" style="line-height:1.5"><span>Välj lampor från Home Assistant, gör grupper och sätt scheman. Scheman körs lokalt hemma hos dig.</span></div>
    <div style="margin-top:12px">
      <div style="font-weight:700"><span>Knappar i appen</span></div>
      <div class="note"><span>Välj vilka grupper som visas som tänd/släck-knappar i mobilappen.</span></div>
      <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:8px">${(cfg.groups || []).map((g) => `<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" class="lampappbtn" value="${esc(g.id)}"${(cfg.app_buttons || []).includes(g.id) ? " checked" : ""}> ${esc(g.name)}</label>`).join("")}</div>
    </div>
    ${groups}
    ${(_lamp.haGroups || []).length ? `<div style="margin-top:14px"><div style="font-weight:700"><span>Läs in grupper från Home Assistant</span></div>
      <div class="note"><span>HA:s lampgrupper och områden. Importera en grupp så slipper du välja lamporna för hand.</span></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">${_lamp.haGroups.map((g, i) =>
        `<button type="button" class="icobtn lampimport" data-i="${i}">${esc(g.name)} (${g.entities.length})</button>`).join("")}</div></div>` : ""}
    <button type="button" class="icobtn" id="lampaddgroup" style="margin-top:12px">Lägg till grupp</button>
    <div style="margin-top:16px">
      <div style="font-weight:700"><span>Nattregel</span></div>
      <div class="note"><span>En lampa som inte ska tändas nattetid, till exempel ett barnrum.</span></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">
        <select id="lampnightsel"><option value="">Ingen nattregel</option>${lampEntityOptions(ns.entity ? [ns.entity] : [])}</select>
        <label><span>Från timme</span> <input id="lampnightfrom" type="number" min="0" max="23" value="${esc(ns.from ?? 18)}" style="width:4em"></label>
        <label><span>Till timme</span> <input id="lampnightto" type="number" min="0" max="23" value="${esc(ns.to ?? 8)}" style="width:4em"></label>
      </div>
      <label style="display:block;margin-top:12px"><span>Lampor som ska hoppas över</span>
        <select id="lampskip" multiple size="4" style="width:100%">${lampEntityOptions(cfg.skip)}</select></label>
    </div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:16px">
      <button type="button" class="icobtn" id="lampsave" style="font-weight:700">Spara lampor och scheman</button>
      <span id="lampmsg" class="note"></span>
    </div>`;
  body.querySelectorAll(".lampgroup").forEach((el) => {
    const gid = el.dataset.id;
    el.querySelector(".lg-on").onclick = () => lampAction(gid, "on");
    el.querySelector(".lg-off").onclick = () => lampAction(gid, "off");
    el.querySelector(".lg-del").onclick = () => { _lamp.config = collectLamp(); _lamp.config.groups = _lamp.config.groups.filter((g) => g.id !== gid); renderLampMenu(); };
    el.querySelector(".lg-addsched").onclick = () => {
      _lamp.config = collectLamp();
      const g = _lamp.config.groups.find((x) => x.id === gid);
      g.schedules.push({ id: "s" + Date.now(), action: "on", trigger: "sunset", time: "18:00", offset_min: 0, days: [0, 1, 2, 3, 4, 5, 6], enabled: true });
      renderLampMenu();
    };
    el.querySelectorAll(".ls-del").forEach((btn) => { btn.onclick = () => { btn.closest(".lampsched").remove(); }; });
  });
  document.querySelectorAll(".lampimport").forEach((btn) => { btn.onclick = () => {
    const g = (_lamp.haGroups || [])[Number(btn.dataset.i)]; if (!g) return;
    _lamp.config = collectLamp();
    _lamp.config.groups.push({ id: "grupp" + Date.now(), name: g.name, entities: g.entities, schedules: [] });
    renderLampMenu();
  }; });
  document.getElementById("lampaddgroup").onclick = () => {
    _lamp.config = collectLamp();
    _lamp.config.groups.push({ id: "grupp" + Date.now(), name: "Ny grupp", entities: [], schedules: [] });
    renderLampMenu();
  };
  document.getElementById("lampsave").onclick = async (ev) => {
    ev.target.disabled = true;
    try {
      const d = await postJSON("api/lamp-menu", { config: collectLamp() });
      _lamp.config = d.config;
      renderLampMenu();
      document.getElementById("lampmsg").textContent = window.I18N ? I18N.tr("Sparat") : "Sparat";
    } catch (e) {
      document.getElementById("lampmsg").textContent = window.I18N ? I18N.tr(userErr(e)) : userErr(e);
      ev.target.disabled = false;
    }
  };
}

function collectLamp() {
  const groups = [...document.querySelectorAll(".lampgroup")].map((el) => ({
    id: el.dataset.id,
    name: el.querySelector(".lg-name").value,
    entities: [...el.querySelector(".lg-entities").selectedOptions].map((o) => o.value),
    schedules: [...el.querySelectorAll(".lampsched")].map((s, i) => ({
      id: "s" + (i + 1),
      action: s.querySelector(".ls-action").value,
      trigger: s.querySelector(".ls-trigger").value,
      time: s.querySelector(".ls-time").value || "18:00",
      offset_min: Number(s.querySelector(".ls-offset").value) || 0,
      days: [...s.querySelectorAll(".ls-day:checked")].map((c) => Number(c.value)),
      enabled: s.querySelector(".ls-enabled").checked,
    })),
  }));
  const nightEntity = document.getElementById("lampnightsel").value;
  return { groups,
           app_buttons: [...document.querySelectorAll(".lampappbtn:checked")].map((c) => c.value),
           night_skip: nightEntity ? { entity: nightEntity,
             from: Number(document.getElementById("lampnightfrom").value),
             to: Number(document.getElementById("lampnightto").value) } : {},
           skip: [...document.getElementById("lampskip").selectedOptions].map((o) => o.value) };
}

async function lampAction(group, action) {
  // Punkt 15: Tänd/Släck nu sparar ALDRIG hela configen (osparade
  // raderingar/ändringar i formuläret ska inte bli verklighet av en
  // testknapp). Den sparade gruppens lampor används; osparat syns ärligt.
  try {
    const unsaved = JSON.stringify(collectLamp()) !== JSON.stringify(_lamp.config);
    const r = await postJSON("api/lamp-menu/action", { group, action });
    const n = (r.entities || []).length;
    toast((action === "on" ? "Tänt" : "Släckt") + (n ? ` (${n} lampor)` : "")
      + (unsaved ? " - osparade ändringar i formuläret är inte sparade" : ""));
  } catch (e) { toast("⚠️ " + userErr(e)); }
}


// Vem styr vad? (Emil 2026-12-16): ett ägarval per sak, stora knappar, sparas
// direkt. Bil/batteri: EnergyWizard/Tibber/ingen. Pump: EnergyWizard eller
// pumpen sköter sig själv. Varmvatten/spabad/lampor: på/av.
const CO_TEXT = {
  car: { ew: "EnergyWizard planerar laddningen efter elpriset och ser till att bilen är klar i tid.",
         tibber: "Tibber styr bilen och ger Grid Rewards. EnergyWizard rör inte bilen, men planerar resten av huset runt den. Vill du sluta helt med Grid Rewards stänger du också av det i Tibber-appen.",
         none: "Ingen planerar laddningen. Bilen laddar som laddboxen och bilen själva bestämmer." },
  battery: { ew: "EnergyWizard laddar batteriet när elen är billig och använder det när elen är dyr.",
         tibber: "Tibber styr batteriet och ger Grid Rewards. EnergyWizard läser bara batteriet och planerar resten av huset runt det. Vill du sluta helt med Grid Rewards stänger du också av det i Tibber-appen.",
         none: "EnergyWizard rör inte batteriet alls. Växelriktarens egna inställningar gäller." },
  pump: { ew: "EnergyWizard höjer och sänker värmen efter elpriset, inom dina komfortgränser.",
          self: "EnergyWizard rör inte pumpen. Pumpens egna inställningar gäller igen, precis som före EnergyWizard." },
  hotwater: { ew: "EnergyWizard värmer varmvattnet när elen är billig.",
              off: "EnergyWizard rör inte varmvattnet. Pumpen värmer det efter sina egna inställningar." },
  spa: { ew: "EnergyWizard värmer spabadet när elen är billig och låter det svalna när elen är dyr.",
         off: "EnergyWizard rör inte spabadet. Det håller temperaturen du ställt in på badet självt." },
  lamps: { ew: "Lampgruppernas scheman körs som du ställt in dem.",
           off: "Inga lampscheman körs. Lamporna styrs bara för hand, som vanligt." },
};
const CO_LABEL = { ew: "EnergyWizard styr", tibber: "Tibber styr (Grid Rewards)", none: "Ingen styr",
                   self: "Pumpen sköter sig själv", off: "Av" };

function coRow(id, icon, label, kind, choice, options, disabledNote) {
  const btns = options.map((o) =>
    `<button type="button" data-co="${esc(id)}" data-choice="${esc(o)}" class="${choice === o ? "on" : ""}"${disabledNote ? " disabled" : ""} style="min-height:48px;font-size:.95rem;padding:0 16px">${CO_LABEL[o]}</button>`).join("");
  const text = disabledNote || CO_TEXT[kind][choice] || "";
  return `<div style="border-top:1px solid var(--line);padding:14px 0 4px">
    <div style="font-weight:700;font-size:1.02rem">${icon} <span data-noi18n>${esc(label)}</span></div>
    <div class="seg" style="margin-top:8px">${btns}</div>
    <div class="note" style="margin-top:8px;line-height:1.5"><span>${text}</span></div></div>`;
}

async function mountControlOwners() {
  const body = document.getElementById("controlownersbody");
  if (!body) return;
  let d;
  try { d = await api("api/control-owners"); } catch (e) { body.innerHTML = `<div class="note">${esc(userErr(e))}</div>`; return; }
  for (const k of ["battery", "pump", "hotwater", "spa", "lamps"]) d[k] = d[k] || {};
  const rows = [];
  for (const car of d.cars || []) rows.push(coRow("car:" + car.id, "🚗", car.label, "car", car.owner, ["ew", "tibber", "none"]));
  if (d.battery.present) rows.push(coRow("battery", "🔋", d.battery.label, "battery", d.battery.owner, ["ew", "tibber", "none"]));
  if (d.pump.present) rows.push(coRow("pump", "♨️", d.pump.label, "pump", d.pump.choice, ["ew", "self"]));
  if (d.hotwater.present) rows.push(coRow("hotwater", "🚿", "Varmvatten", "hotwater", d.hotwater.choice, ["ew", "off"],
    d.pump.choice === "self" ? "Pumpen sköter sig själv, så varmvattnet rörs inte heller. Välj EnergyWizard styr på värmepumpen för att styra varmvattnet separat." : null));
  if (d.spa.present) rows.push(coRow("spa", "🛁", d.spa.label, "spa", d.spa.choice, ["ew", "off"]));
  if (d.lamps.present) rows.push(coRow("lamps", "💡", "Lampor", "lamps", d.lamps.choice, ["ew", "off"]));
  const batMode = d.battery.present ? `
    <details style="border-top:1px solid var(--line);padding-top:12px;margin-top:10px">
      <summary style="font-weight:700;cursor:pointer"><span>Avancerat</span></summary>
      <div style="margin-top:10px"><div style="font-weight:700"><span>Batteriets läge</span></div>
      <div class="seg" style="margin-top:8px">${[["styr", "EnergyWizard styr"], ["samarbete", "Läs bara (annat system styr)"], ["av", "Av"]].map(([v, l]) =>
        `<button type="button" data-co="battery_mode" data-choice="${v}"${v === "styr" && d.battery.owner !== "ew" ? ' disabled title="Välj EnergyWizard styr på batteriet ovan först"' : ""} class="${d.battery.mode === v ? "on" : ""}" style="min-height:48px">${l}</button>`).join("")}</div>
      <div class="note" style="margin-top:8px;line-height:1.5"><span>Läs bara betyder att EnergyWizard ser batteriets laddning och planerar huset runt det, men sätter inga värden på batteriet. Tibber-valet ovan sätter alltid läs bara, ingen-valet sätter alltid av.</span></div></div>
    </details>` : "";
  body.innerHTML = (rows.join("") || `<div class="note"><span>Inga styrbara saker hittades i installationen än.</span></div>`)
    + `<div class="note" style="margin-top:14px;line-height:1.5">🛡️ <span>Säkringsskyddet är alltid på, oavsett vem som styr vad. EnergyWizard räknar alltid hela husets uppmätta effekt mot huvudsäkringen och drar ned sina egna laster först.</span></div>`
    + batMode;
  body.querySelectorAll("button[data-co]").forEach((b) => {
    b.onclick = async () => {
      b.disabled = true;
      try {
        await postJSON("api/control-owners", { id: b.dataset.co, choice: b.dataset.choice });
        toast("Sparat");
        mountControlOwners();
        if (b.dataset.co.startsWith("car:") || b.dataset.co === "battery") mountGridRewards();
      } catch (e) { toast(userErr(e)); b.disabled = false; }
    };
  });
}

// Grid Rewards (#930): opt-in med vem/varför/till när. Ägarskap är öppen grund;
// samordning, detektion ("sannolikt"), avfärdsgaranti och bokföring är premium.
let _gridRewards = null;

async function mountGridRewards() {
  const body = document.getElementById("gridrewardsbody");
  const card = document.getElementById("gridrewardscard");
  if (!body) return;
  let d;
  try { d = await api("api/grid-rewards"); } catch (e) { body.innerHTML = `<div class="note">${esc(userErr(e))}</div>`; return; }
  _gridRewards = d;
  // Plug-and-play: kortet syns bara när Tibber faktiskt gäller huset
  // (opt-in eller en enhet som Tibber styr). Valet görs under Vem styr
  // vad? - väljs Tibber där dyker kortet upp här direkt.
  const cfg = d.config || {};
  const relevant = !!cfg.opt_in || (cfg.devices || []).some((x) => x.owner === "tibber" || x.owner === "manual");
  if (card) card.hidden = !relevant;
  if (relevant) renderGridRewards();
}

function gridDeviceHtml(dev, i) {
  const until = dev.until_ts ? new Date(dev.until_ts * 1000).toISOString().slice(0, 16) : "";
  const owner = (v, label) => `<option value="${esc(v)}"${dev.owner === v ? " selected" : ""}>${label}</option>`;
  return `<div class="grdevice" style="border:1px solid var(--line);border-radius:10px;padding:12px;margin-top:12px">
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
      <input class="gr-label" type="text" value="${esc(dev.label || dev.id)}" maxlength="60" style="flex:1;min-width:140px" aria-label="Namn">
      <input class="gr-id" type="text" value="${esc(dev.id)}" style="width:9em" aria-label="Enhets-id" title="Bilens id i installationen, eller battery">
      <select class="gr-kind"><option value="car"${dev.kind === "car" ? " selected" : ""}>Bil</option><option value="battery"${dev.kind === "battery" ? " selected" : ""}>Batteri</option></select>
      <select class="gr-owner">${owner("ew", "EnergyWizard styr")}${owner("tibber", "Tibber styr (Grid Rewards)")}${owner("manual", "Jag styr tillfälligt")}</select>
      <button type="button" class="icobtn gr-del">Ta bort</button>
    </div>
    <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:10px;align-items:center">
      <label><span>Gäller till</span> <input class="gr-until" type="datetime-local" value="${esc(until)}"></label>
      <label><span>Mål (%)</span> <input class="gr-target" type="number" min="10" max="100" value="${esc(dev.target_soc ?? 80)}" style="width:5em"></label>
      <label><span>Avfärd</span> <input class="gr-deadline" type="time" value="${esc(dev.deadline || "")}"></label>
      <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" class="gr-homevolt"${dev.homevolt ? " checked" : ""}> Homevolt</label>
      <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" class="gr-localmode"${dev.local_mode ? " checked" : ""}> Local mode</label>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
      <button type="button" class="icobtn gr-takeover" data-id="${esc(dev.id)}">Ta tillbaka styrningen (2 h)</button>
      <button type="button" class="icobtn gr-handback" data-id="${esc(dev.id)}">Lämna till Tibber</button>
    </div>
  </div>`;
}

function collectGridRewards() {
  const auto = document.getElementById("grautobooking");
  return { opt_in: document.getElementById("groptin").checked,
    auto_booking: auto ? auto.value : ((_gridRewards.config || {}).auto_booking || "shadow"),
    devices: [...document.querySelectorAll(".grdevice")].map((el) => ({
      id: el.querySelector(".gr-id").value.trim().toLowerCase(),
      label: el.querySelector(".gr-label").value,
      kind: el.querySelector(".gr-kind").value,
      owner: el.querySelector(".gr-owner").value,
      until_ts: el.querySelector(".gr-until").value ? Date.parse(el.querySelector(".gr-until").value) / 1000 : null,
      target_soc: Number(el.querySelector(".gr-target").value) || null,
      deadline: el.querySelector(".gr-deadline").value || null,
      homevolt: el.querySelector(".gr-homevolt").checked,
      local_mode: el.querySelector(".gr-localmode").checked,
    })) };
}

function renderGridRewards() {
  const body = document.getElementById("gridrewardsbody");
  if (!body || !_gridRewards) return;
  const d = _gridRewards, info = d.info || {}, cfg = d.config || { devices: [] };
  const statusRows = ((d.status || {}).devices || []).map((r) => {
    const det = r.detection && r.detection.active ? " · sannolikt extern styrning" : "";
    const ha = r.ha && r.ha.confirmed ? ` · bekräftad status från Home Assistant${r.ha.compensation_kr != null ? ", ersättning " + r.ha.compensation_kr + " " + moneyUnit() : ""}` : "";
    return `<div class="note">${esc(r.label)}: ${r.owner === "tibber" ? "Tibber styr" : r.owner === "manual" ? "du styr tillfälligt" : "EnergyWizard styr"}${det}${ha}${r.warning ? `<br><span style="color:var(--bad)">${esc(r.warning)}</span>` : ""}</div>`;
  }).join("");
  const events = (d.events || []).slice(-8).reverse().map((e) =>
    `<div class="note">${esc(new Date(e.ts * 1000).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE")))} · ${esc(e.text)}</div>`).join("");
  const autoMode = (cfg.auto_booking || "shadow");
  const autoDevs = Object.entries(((d.status || {}).auto_booking || {}).devices || {}).map(([id, a]) => {
    const what = a.action === "shadow" ? `skulle bokföras: ${a.would_book_kr ?? 0} ${moneyUnit()} · ${a.period || ""} (skuggläge — påverkar inte total nytta)`
      : a.action === "booked" ? `bokfört automatiskt: ${a.would_book_kr ?? 0} ${moneyUnit()} · ${a.period || ""}`
      : `ingen automatisk bokföring (${a.reason_text || a.reason || ""})`;
    return `<div class="note" data-noi18n>${esc(id)}: ${esc(what)}</div>`;
  }).join("");
  const ledger = d.entitled ? `
    <div style="margin-top:16px"><div style="font-weight:700"><span>Ersättning (egen post i total nytta)</span></div>
    <div class="note" style="margin-top:6px;line-height:1.5"><span>${esc(info.auto_booking || "")}</span></div>
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap"><span>Automatisk bokföring från Home Assistant-sensorn</span>
      <select id="grautobooking">
        <option value="shadow"${autoMode === "shadow" ? " selected" : ""}>Skuggläge (räkna och visa, bokför inte)</option>
        <option value="on"${autoMode === "on" ? " selected" : ""}>På (bokför skarpt)</option>
        <option value="off"${autoMode === "off" ? " selected" : ""}>Av</option>
      </select></label>
    ${autoDevs}
    <div class="note"><span>Bokförd bekräftad ersättning:</span> <span data-noi18n>${esc((d.status || {}).ledger_total_kr ?? 0)} ${moneyUnit()}</span>. <span>Den räknas aldrig som EnergyWizards styrningsbesparing och ingår inte i månadstakten. Detektion bokförs aldrig — bara siffror från Home Assistant-sensorn eller Tibbers besked.</span></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;align-items:center">
      <input id="grcompamount" type="number" min="0" step="0.01" placeholder="${moneyUnit()}" style="width:7em">
      <input id="grcompperiod" type="text" placeholder="2026-12" style="width:7em">
      <select id="grcompsource"><option value="ha_sensor">Home Assistant-sensorn</option><option value="tibber_statement">Tibbers besked</option></select>
      <button type="button" class="icobtn" id="grcompbtn">Bokför ersättning</button>
    </div></div>` : `
    <div class="note" style="margin-top:12px;line-height:1.5"><span>Samordning runt Grid Rewards, avfärdsgaranti och bokförd ersättning ingår med molnplaneringen, som är på från början. Att lämna Tibber-enheten i fred och säkringsskyddet fungerar utan registrering.</span></div>`;
  body.innerHTML = `
    <div class="note" style="line-height:1.5"><span>${esc(info.who || "")}</span></div>
    <div class="note" style="margin-top:8px;line-height:1.5"><span>${esc(info.why || "")}</span></div>
    <div class="note" style="margin-top:8px;line-height:1.5"><span>${esc(info.until || "")}</span></div>
    <div class="note" style="margin-top:8px;line-height:1.5"><span>${esc(info.premium || "")}</span></div>
    <div class="note" style="margin-top:8px;line-height:1.5"><span>${esc(info.likely_label || "")}</span> <span>${esc(info.no_password || "")}</span></div>
    <label style="display:flex;gap:8px;align-items:center;margin-top:12px;font-weight:700"><input type="checkbox" id="groptin"${cfg.opt_in ? " checked" : ""}> <span>Jag har Tibber Grid Rewards och vill att EnergyWizard samordnar resten av huset</span></label>
    ${statusRows ? `<div style="margin-top:10px">${statusRows}</div>` : ""}
    ${(cfg.devices || []).map(gridDeviceHtml).join("")}
    <button type="button" class="icobtn" id="gradd" style="margin-top:12px">Lägg till enhet</button>
    <div style="display:flex;gap:8px;align-items:center;margin-top:16px">
      <button type="button" class="icobtn" id="grsave" style="font-weight:700">Spara Grid Rewards</button>
      <span id="grmsg" class="note"></span>
    </div>
    ${ledger}
    <div style="margin-top:16px"><div style="font-weight:700"><span>Exakta siffror via Home Assistant (valfritt)</span></div>
      ${(info.guide || []).map((g) => `<div class="note" style="margin-top:6px;line-height:1.5"><span>${esc(g)}</span></div>`).join("")}
      <a class="icobtn" style="display:inline-block;margin-top:10px" href="${esc(info.hacs_link || "#")}" target="_blank" rel="noopener">Öppna HACS-installationen i Home Assistant</a>
    </div>
    ${events ? `<div style="margin-top:16px"><div style="font-weight:700"><span>Senaste händelser</span></div>${events}</div>` : ""}`;
  body.querySelectorAll(".gr-del").forEach((b) => { b.onclick = () => { b.closest(".grdevice").remove(); }; });
  body.querySelectorAll(".gr-takeover").forEach((b) => { b.onclick = () => gridTakeover(b.dataset.id, "takeover"); });
  body.querySelectorAll(".gr-handback").forEach((b) => { b.onclick = () => gridTakeover(b.dataset.id, "hand_back"); });
  document.getElementById("gradd").onclick = () => {
    _gridRewards.config = collectGridRewards();
    _gridRewards.config.devices.push({ id: "battery", kind: "battery", owner: "tibber", label: "Husbatteri", target_soc: 100 });
    renderGridRewards();
  };
  document.getElementById("grsave").onclick = async (ev) => {
    ev.target.disabled = true;
    try {
      await postJSON("api/grid-rewards", { config: collectGridRewards() });
      mountGridRewards();
    } catch (e) {
      document.getElementById("grmsg").textContent = window.I18N ? I18N.tr(userErr(e)) : userErr(e);
      ev.target.disabled = false;
    }
  };
  const comp = document.getElementById("grcompbtn");
  if (comp) comp.onclick = async () => {
    try {
      await postJSON("api/grid-rewards/compensation", {
        amount_kr: Number(document.getElementById("grcompamount").value),
        period: document.getElementById("grcompperiod").value,
        source: document.getElementById("grcompsource").value, device: "battery" });
      mountGridRewards();
    } catch (e) { toast(userErr(e)); }
  };
}

async function gridTakeover(id, action) {
  try {
    await postJSON("api/grid-rewards", { config: collectGridRewards() });
    await postJSON("api/grid-rewards/takeover", { device: id, action, minutes: 120 });
    mountGridRewards();
  } catch (e) { toast(userErr(e)); }
}

// #975/#974 variant A "Bekräfta förslaget": frågetecken (?) vid varje val i
// startguiden och inställningarna. Tryck öppnar en kort förklaring på enkel
// svenska: vad som ska väljas, konkret exempel, vad som är fel val och vad
// som händer om man lämnar tomt. Samma mönster överallt, så användaren
// bekräftar ett förslag i stället för att gissa bland likadana namn.
const EW_HELP = {
  main_meter: { title: "Husets huvudmätare",
    what: "Mätaren på inkommande el till hela huset. Den visar effekten just nu, i watt. EnergyWizard använder den för säkringsskyddet och för att se vad huset köper och säljer.",
    example: "Tibber Pulse Effekt (sensor.tibber_pulse_effekt), t.ex. 3 119 W. En HAN/P1-mätares momentana effekt går lika bra.",
    wrong: "Max effekt, Min effekt och Genomsnittlig effekt är fel - de visar ett extremvärde eller medelvärde, inte nuet. Elproduktion är det du säljer, inte det huset använder.",
    empty: "Lämnar du tomt används mätaren i konfigfilen om det finns en. Utan huvudmätare kan säkringsskyddet inte se husets last." },
  pump_meter: { title: "Värmepumpens elmätare",
    what: "En egen elmätare som bara mäter värmepumpens el. Den gör pumpens effekt och verkningsgrad (COP) uppmätt i stället för uppskattad.",
    example: "En Shelly eller elmätare på pumpens matning, t.ex. 1 450 W när kompressorn går. Per fas om mätaren ger tre givare.",
    wrong: "Husets huvudmätare (t.ex. Tibber Pulse) är fel här - då tror EnergyWizard att hela husets förbrukning är pumpen. Samma mätare på båda ställena stoppas med varning.",
    empty: "Lämna tom om pumpen saknar egen mätare, till exempel om Husdata inte är installerad än. Pumpens effekt märks då som uppskattad, och det kan du ändra senare." },
  meter_search: { title: "Sök mätare",
    what: "Sök bland Home Assistants effektsensorer. Listan visar namn, entitet och aktuellt värde, och förslaget är märkt Rekommenderad.",
    example: "Skriv Pulse så syns Tibber Pulse-sensorerna. Välj den som heter bara Effekt för husets huvudmätare.",
    wrong: "Sensorer märkta Fel val (Max/Min/Genomsnittlig/Elproduktion) stoppas med varning om du väljer dem som huvudmätare.",
    empty: "Tom sökning visar alla effektsensorer." },
  other_meter: { title: "Övriga förbrukare",
    what: "Enskilda förbrukare du vill se separat, till exempel spa, garage eller laddbox, med var sin elmätare.",
    example: "Spabad med en Shelly på matningen. Namnet är det som visas i översikten.",
    wrong: "Husets huvudmätare igen är fel - den räknas redan som hela huset.",
    empty: "Lämna tomt om du inte har separata mätare. Det går att lägga till senare." },
  cars: { title: "Bilar",
    what: "Bilarna EnergyWizard planerar laddning för. Kryssa i bilen, kontrollera batteristorleken i kWh och välj laddnivågivaren (SOC).",
    example: "Kia Optima SW PHEV 2019: 11,26 kWh. Laddnivån är bilens stora batteri i procent.",
    wrong: "12 V-batteriets procent är fel givare. En bil som inte är uppkopplad mot Home Assistant ska inte ha en gammal SOC-givare - mata in laddnivån manuellt i appen i stället.",
    empty: "Ingen bil ikryssad betyder ingen laddplanering. Det går att lägga till senare." },
  heat_pump: { title: "Värmepump",
    what: "Pumpen EnergyWizard styr efter elpriset, inom dina temperaturgränser. Förslaget är förifyllt från skanningen - bekräfta att det är rätt pump.",
    example: "Thermia via Husdata, Nibe via Home Assistant-givare (BT1/BT2/BT50).",
    wrong: "En pump som någon annan redan styr (tillverkarapp, Node-RED, HA-automation) ska inte styras av två system samtidigt.",
    empty: "Ingen pump vald eller Husdata inte installerad än: värmen planeras inte, resten av huset fungerar. Styrningen börjar alltid i skuggläge." },
  solar: { title: "Solceller",
    what: "Solcellernas effekt- och energigivare, så EnergyWizard kan räkna egenanvändning och sälja överskott smart.",
    example: "Växelriktarens momentana effekt i W och dagsenergi i kWh.",
    wrong: "En prognos (Forecast.Solar, Solcast) är inte en mätare och ska aldrig väljas som solgivare.",
    empty: "Inga solceller valda: produktionen räknas inte in. Det går att lägga till senare." },
  spa: { title: "Spabad",
    what: "Spabadets temperatur- och effektgivare. EnergyWizard värmer när elen är billig och håller badtemperaturen till när du vill bada.",
    example: "Balboa/Gecko via Home Assistant: aktuell temperatur och effekt.",
    wrong: "En givare som visar börvärde i stället för aktuell temperatur ger fel planering.",
    empty: "Inget spa valt: badet styrs inte. Det går att lägga till senare." },
  battery: { title: "Husbatteri",
    what: "Husbatteriets laddnivå och effekt. Utan egen drivrutin läses det bara - EnergyWizard fattar inga automatiska laddbeslut för det.",
    example: "SOC i procent och effekt i W från växelriktaren.",
    wrong: "Bilens batteri är inte ett husbatteri, och tvärtom.",
    empty: "Inget batteri valt: inget läses. Det går att lägga till senare." },
  chargers: { title: "Laddare",
    what: "Laddboxen som laddar bilen. EnergyWizard styr strömmen efter pris och säkring, bilen bestämmer själv hur mycket den tar emot.",
    example: "Easee: status, effekt och sessionsenergi. Tibbers smarta laddning i boxen ska vara av när EnergyWizard styr, annars slåss två system om samma laddare.",
    wrong: "En laddbox som operatören styr (Grid Rewards) ska inte styras av EnergyWizard samtidigt - då gäller samordning, inte direktstyrning.",
    empty: "Ingen laddare vald: bilen planeras inte. Det går att lägga till senare." },
  grid_meter: { title: "Elmätare / Tibber Pulse",
    what: "Husets huvudmätare för effektvakt, säkringsskydd och solladdning. Förslaget är förifyllt - bekräfta det. Bäst är ström per fas (L1-L3).",
    example: "Tibber Pulse med köp-/säljeffekt och ström per fas. En HAN/P1-smartmätare med bara effekt fungerar också.",
    wrong: "Max/Min/Genomsnittlig effekt och Elproduktion är fel som huvudmätare. Att byta ut Pulse-förslaget mot en enkel effektsensor tar bort fasströmmen ur säkringsskyddet och stoppas med varning.",
    empty: "Ingen mätare vald: säkringsskyddet ser inte husets last. Välj förslaget om du har en Pulse." },
  price: { title: "Elpris",
    what: "Varifrån spotpriset hämtas, så planeringen vet vilka timmar som är billiga. Moms och avgifter ställs in separat under Elpris och avgifter.",
    example: "I Sverige hämtas Nord Pool-priset automatiskt för ditt elområde.",
    wrong: "En prissensor som visar pris inklusive moms och avgifter, när EnergyWizard också lägger på dem, ger dubbelräkning.",
    empty: "Utan priskälla kan inget planeras efter pris." },
  sensors: { title: "Sensorer",
    what: "Givare EnergyWizard läser, till exempel inne- och utetemperatur. De styr komfortgränserna: planen får aldrig kyla under din lägsta temperatur.",
    example: "Innetemperatur från en klimatsensor i hallen, utetemperatur från pumpen (BT1).",
    wrong: "En givare i ett kallt utrymme (garage, uterum) som innetemperatur ger fel styrning.",
    empty: "Saknas innegivare används pumpens egen eller ett antaget värde, och det märks ut. Det går att komplettera senare." },
  sharp: { title: "Skarp styrning och verifiering",
    what: "Skuggläge betyder att EnergyWizard räknar och journalför planen men skickar inga kommandon. Skarp styrning slås på först när verifieringen är grön: rätt mätare, rätt givare, säkringen känd.",
    example: "Verifieringen kontrollerar bland annat huvudmätare, innetemperatur och att ingen annan styr samma enhet.",
    wrong: "Att slå på skarp styrning innan mätare och givare är kontrollerade kan ge fel styrning av värme och laddning.",
    empty: "Lämna skuggläget på tills du sett planen stämma några dagar. Det går att slå på skarp styrning senare, och tillbaka till skuggläge när som helst." },
  setup_password: { title: "Lösenord",
    what: "Lösenordet skyddar webben och mobilappen. Det sparas bara lokalt hos dig.",
    example: "Minst 8 tecken. Du loggar in med bara lösenordet, användarnamn behövs inte för ägaren.",
    wrong: "Ett lösenord du använder på andra sidor är ett dåligt val, eftersom webben kan nås utifrån om du öppnar porten.",
    empty: "Utan lösenord går det inte vidare - det är skyddet för hela installationen." },
  setup_ha: { title: "Koppla Home Assistant",
    what: "EnergyWizard läser och styr allt via Home Assistant. Adressen är din HA och token är en långlivad åtkomsttoken du skapar i HA under ditt namn, Säkerhet, Långlivade åtkomsttoken.",
    example: "http://homeassistant.local:8123 eller 192.168.1.10.",
    wrong: "Ditt HA-lösenord är inte en token och ska aldrig klistras in här. Tokenen kan tas bort i HA när som helst.",
    empty: "Utan HA-koppling hittar EnergyWizard ingen utrustning och kan inte styra något." },
  place: { title: "Ort",
    what: "Orten och koordinaterna hämtas från Home Assistants hemzon. EnergyWizard använder dem för väderprognos, solprognos och elområde - du ska inte fylla i dem igen.",
    example: "Taberg, med koordinaterna från hemzonen i Home Assistant.",
    wrong: "Fel ort ger fel solprognos och kan ge fel elområde. Rätta hemzonen i Home Assistant, inte här.",
    empty: "Hittas ingen hemzon säger guiden det rakt ut. Sätt hemzonen i Home Assistant och skanna igen." },
  discovery: { title: "Hitta utrustning",
    what: "EnergyWizard skannar Home Assistant och föreslår bil, värmepump, solceller, spa, laddare och mätare. Du bekräftar förslagen ett steg i taget - inget sparas förrän du trycker Spara och starta.",
    example: "En Easee-laddare och en Tibber Pulse hittas automatiskt och förifylls.",
    wrong: "Att kryssa i utrustning du inte har, eller en givare som tillhör en annan enhet, ger fel planering. Avmarkera det som inte stämmer.",
    empty: "Hittas inget kan du ändå spara tomt och lägga till senare under Inställningar. Allt går att ändra i efterhand." },
};
function helpBtn(key) {
  const h = EW_HELP[key];
  if (!h) return "";
  // Förklaringsbalk A (Emil 2026-12-17): inga ?-knappar — markören samlas
  // i den fasta blå balken längst ner i stället.
  return `<span hidden data-help-key="${key}"></span>`;
}
function mountExplainBar() {
  let bar = document.getElementById("explainbar");
  const keys = [...new Set([...document.querySelectorAll("[data-help-key]")].map((e) => e.dataset.helpKey))];
  if (!keys.length) { if (bar) bar.remove(); document.body.style.paddingBottom = ""; const m0 = document.getElementById("main"); if (m0) m0.style.paddingBottom = ""; return; }
  // Oförändrade nycklar: bygg inte om balken (det tappade fokus och
  // skymde innehåll vid varje DOM-ändring). Bara platsreserven uppdateras.
  const bnav = document.getElementById("bnav");
  const bnavH = bnav && getComputedStyle(bnav).display !== "none" ? bnav.offsetHeight : 0;
  if (bar && bar.dataset.keys === keys.join(",")) {
    bar.style.bottom = bnavH + "px";
    requestAnimationFrame(() => { document.body.style.paddingBottom = (bar.offsetHeight + bnavH + 8) + "px"; const m = document.getElementById("main"); if (m) m.style.paddingBottom = (16 + bar.offsetHeight + 8) + "px"; });
    return;
  }
  if (!bar) { bar = document.createElement("div"); bar.id = "explainbar"; document.body.appendChild(bar); }
  const open = bar.dataset.open === "1";
  bar.innerHTML = `<button type="button" id="explainbartoggle" aria-expanded="${open}" style="width:100%;background:#1D6FB8;color:#fff;border:0;padding:12px 16px;font-weight:700;font-size:1rem;text-align:left;cursor:pointer">💡 ${window.I18N ? I18N.tr("Förklaring") : "Förklaring"} ${open ? "▾" : "▴"}</button>
    ${open ? `<div style="background:#123a5c;color:#eaf4ff;max-height:55vh;overflow:auto;padding:12px 16px">${keys.map((k) => { const h = EW_HELP[k]; return h ? `<div style="margin-bottom:14px"><b>${esc(h.title)}</b><div><b>Vad ska väljas:</b> ${esc(h.what)}</div><div><b>Exempel:</b> ${esc(h.example)}</div><div><b>Fel val:</b> ${esc(h.wrong)}</div><div><b>Om du lämnar tomt:</b> ${esc(h.empty)}</div></div>` : ""; }).join("")}</div>` : ""}`;
  bar.dataset.keys = keys.join(",");
  // Balken ligger OVANFÖR mobilens bottenmeny (#bnav), aldrig över den
  // (Emils foto 2026-12-19: menyn syntes halvt bakom balken).
  bar.style.cssText = `position:fixed;left:0;right:0;bottom:${bnavH}px;z-index:900;box-shadow:0 -2px 12px rgba(0,0,0,.25)`;
  requestAnimationFrame(() => { document.body.style.paddingBottom = (bar.offsetHeight + bnavH + 8) + "px"; const m = document.getElementById("main"); if (m) m.style.paddingBottom = (16 + bar.offsetHeight + 8) + "px"; });
  document.getElementById("explainbartoggle").onclick = () => { bar.dataset.open = open ? "" : "1"; bar.dataset.keys = ""; mountExplainBar(); const t = document.getElementById("explainbartoggle"); if (t) t.focus(); };
}
if (typeof document !== "undefined" && typeof MutationObserver !== "undefined") {
  new MutationObserver(() => { clearTimeout(window._explainT); window._explainT = setTimeout(mountExplainBar, 300); })
    .observe(document.documentElement, { childList: true, subtree: true });
}
function openHelp(key) {
  const h = EW_HELP[key];
  if (!h) return;
  closeHelp();
  const back = document.createElement("div");
  back.className = "helpbackdrop";
  back.id = "helpbackdrop";
  back.innerHTML = `<div class="helpsheet" role="dialog" aria-modal="true" aria-label="${esc(h.title)}">
    <button type="button" class="icobtn helpclose" id="helpclose">Stäng</button>
    <h3>${esc(h.title)}</h3>
    <div class="helprow"><b>Vad ska väljas:</b> <span>${esc(h.what)}</span></div>
    <div class="helprow"><b>Exempel:</b> <span>${esc(h.example)}</span></div>
    <div class="helprow"><b>Fel val:</b> <span>${esc(h.wrong)}</span></div>
    <div class="helprow"><b>Om du lämnar tomt:</b> <span>${esc(h.empty)}</span></div>
    <div class="helprow note"><span>Detta kan du ändra senare under Inställningar.</span></div>
  </div>`;
  document.body.appendChild(back);
  back.addEventListener("click", (ev) => { if (ev.target === back) closeHelp(); });
  document.getElementById("helpclose").onclick = closeHelp;
  document.getElementById("helpclose").focus();
}
function closeHelp() {
  const back = document.getElementById("helpbackdrop");
  if (back) back.remove();
}
if (typeof document !== "undefined" && document.addEventListener) {
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest ? ev.target.closest("[data-help]") : null;
    if (btn) { ev.preventDefault(); openHelp(btn.dataset.help); }
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") closeHelp(); });
}

// Mätareditor + pumpbekräftelse (#900): öppen grund, owner-only.
let _meter = null;
function meterVerdict(entity) {
  const e = (_meter.entities || []).find(x => x.entity === entity);
  return e ? (e.verdict || "ok") : "ok";
}
function meterReason(entity) {
  const e = (_meter.entities || []).find(x => x.entity === entity);
  return e ? (e.reason || "") : "";
}
function meterOptions(selected, blocked) {
  const sel = new Set(selected || []);
  const known = new Set((_meter.entities || []).map(e => e.entity));
  const extra = [...sel].filter(e => !known.has(e)).map(e => ({ entity: e, name: e, state: null, unit: null }));
  const block = blocked || {};
  return [...(_meter.entities || []), ...extra].map(e => {
    const why = block[e.entity] || "";
    const mark = why ? "⛔ " : e.verdict === "recommended" ? "★ Rekommenderad · "
      : e.verdict === "warn" ? "⚠ Varning som huvudmätare · "
      : e.verdict === "wrong" ? "⚠ Fel val som huvudmätare · " : "";
    return `<option value="${esc(e.entity)}"${sel.has(e.entity) && !why ? " selected" : ""}${why ? " disabled" : ""}>${mark}${e.name && e.name !== e.entity ? esc(e.name) + " · " : ""}${esc(e.entity)}${e.state != null ? " · " + esc(e.state) + (e.unit ? " " + esc(e.unit) : "") : ""}${why ? " · " + esc(why) : ""}</option>`;
  }).join("");
}
async function mountMeterEditor() {
  const body = document.getElementById("meterbody");
  if (!body) return;
  let d;
  try { d = await api("api/meter-editor"); } catch (e) { body.innerHTML = `<div class="note">${esc(userErr(e))}</div>`; return; }
  _meter = { config: d.config || {}, entities: [], recommended: null, recommendedReason: "",
             entitiesError: "", originalMain: (((d.config || {}).main || {}).entities || [])[0] || "" };
  try {
    const r = await api("api/meter-editor/entities");
    _meter.entities = r.entities || [];
    _meter.recommended = r.recommended_main || null;
    _meter.recommendedReason = r.recommended_reason || "";
  } catch (e) { _meter.entities = []; _meter.entitiesError = userErr(e); }
  renderMeterEditor();
}
// #974 variant A: fel val stoppas med varning, sparas aldrig tyst.
function meterChoiceProblem(cfg) {
  const main = (((cfg || {}).main || {}).entities || [])[0] || "";
  const pump = ((cfg || {}).pump || {}).entities || [];
  // Punkt 16 fail-closed: kunde givarna inte läsas går felskyddet inte
  // att köra. Då stoppas byte av huvudmätare (oförändrad sparning och
  // borttagning av pumpmätare går fortfarande) i stället för att en
  // overifierad mätare släpps igenom tyst.
  if (_meter.entitiesError && main && main !== _meter.originalMain) {
    return "Stopp: mätarna kunde inte läsas från Home Assistant (" + _meter.entitiesError
      + "), så den nya huvudmätaren går inte att kontrollera. Inget sparas förrän Home Assistant svarar igen.";
  }
  if (main && pump.includes(main)) {
    return "Stopp: samma mätare är vald för både husets huvudmätare och värmepumpens elmätare. "
      + "Huvudmätaren mäter hela huset - lämna värmepumpens elmätare tom om pumpen saknar en egen "
      + "mätare (t.ex. Husdata inte installerad än), då märks pumpens effekt som uppskattad.";
  }
  if (main && meterVerdict(main) === "wrong") {
    return "Stopp: den valda huvudmätaren är fel sorts givare. " + meterReason(main)
      + " Välj förslaget i stället, det är märkt Rekommenderad.";
  }
  const wrongPump = pump.find(e => meterVerdict(e) === "wrong");
  if (wrongPump) {
    return "Stopp: värmepumpens elmätare är fel sorts givare. " + meterReason(wrongPump)
      + " Välj en mätare som visar pumpens effekt just nu, eller lämna tomt.";
  }
  return "";
}
function paintMeterWarning() {
  const box = document.getElementById("meterwarn");
  const save = document.getElementById("metersave");
  if (!box) return "";
  const problem = meterChoiceProblem(collectMeter());
  box.hidden = !problem;
  box.textContent = problem ? (window.I18N ? I18N.tr(problem) : problem) : "";
  if (save) save.disabled = !!problem;
  return problem;
}
function renderMeterEditor() {
  const body = document.getElementById("meterbody");
  if (!body || !_meter) return;
  const cfg = _meter.config || {}; cfg.main = cfg.main || {}; cfg.pump = cfg.pump || {};
  const rec = (_meter.entities || []).find(e => e.entity === _meter.recommended);
  const mainChosen = (((cfg || {}).main || {}).entities || [])[0] || "";
  const pumpChosen = (((cfg || {}).pump || {}).entities || []).filter(e => e !== mainChosen && e !== _meter.recommended);
  const pumpOwn = pumpChosen.length ? cfg.pump.mode : "no";
  const blockedPump = {};
  if (mainChosen) blockedPump[mainChosen] = "husets huvudmätare – kan inte väljas här";
  if (_meter.recommended) blockedPump[_meter.recommended] = "husets huvudmätare – kan inte väljas här";
  (_meter.entities || []).forEach(e => { if (e.verdict === "wrong" && !blockedPump[e.entity]) blockedPump[e.entity] = "fel sorts givare för pumpen"; });
  const proposal = rec && mainChosen === rec.entity ? `
    <div class="meterproposal" id="meterproposal">
      <span class="tag">Förslag</span> <b>${esc(rec.name)}</b> · ${esc(rec.entity)}${rec.state != null ? " · " + esc(rec.state) + (rec.unit ? " " + esc(rec.unit) : "") : ""}
      <div class="note" style="margin-top:4px"><span>Systemet föreslår den här som husets huvudmätare, och den är redan vald. Stämmer det behöver du inte göra något.</span></div>
    </div>` : rec && mainChosen !== rec.entity ? `
    <div class="meterproposal" id="meterproposal">
      <span class="tag">Förslag</span> <b>${esc(rec.name)}</b> · ${esc(rec.entity)}${rec.state != null ? " · " + esc(rec.state) + (rec.unit ? " " + esc(rec.unit) : "") : ""}
      <div class="note" style="margin-top:4px"><span>${esc(_meter.recommendedReason || rec.reason || "")}</span>
      <span>Detta kan du ändra senare.</span></div>
      <button type="button" class="icobtn" id="meteruserec" style="margin-top:8px;font-weight:700">Använd förslaget</button>
    </div>` : "";
  const others = (cfg.others || []).map((o, i) => `
    <div class="meterother" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px">
      <input class="mo-name" type="text" value="${esc(o.name)}" maxlength="60" style="flex:1;min-width:140px" aria-label="Namn">
      <select class="mo-entities meterpick" multiple size="3" style="flex:2;min-width:220px">${meterOptions(o.entities)}</select>
      <button type="button" class="icobtn mo-del">Ta bort</button>
    </div>`).join("");
  body.innerHTML = `
    <label style="display:block"><span>Sök mätare</span>${helpBtn("meter_search")}
      <input type="search" id="metersearch" style="width:100%" placeholder="Shelly, Pulse, fas…"></label>
    ${proposal}
    <div style="margin-top:12px;font-weight:700"><span>Husets huvudmätare</span>${helpBtn("main_meter")}</div>
    <div class="note"><span>Mätaren på inkommande el till hela huset, effekten just nu. Förslaget är märkt Rekommenderad.</span></div>
    <select id="metermain" class="meterpick" style="margin-top:8px"><option value="">– som i konfigfilen –</option>${meterOptions(cfg.main.entities || [])}</select>
    <div style="margin-top:12px;font-weight:700"><span>Har värmepumpen en egen elmätare?</span>${helpBtn("pump_meter")}</div>
    <div class="note"><span>Systemet föreslår <b>Nej</b> om du är osäker. Då märks pumpens effekt som uppskattad. Husets huvudmätare kan aldrig väljas här – den mäter hela huset, inte bara pumpen.</span></div>
    ${(cfg.pump.entities || []).some(e => blockedPump[e]) ? `<div class="note" style="margin-top:6px"><span>Just nu är husets huvudmätare vald även för pumpen. Det är fel. Bekräfta förslaget Nej och tryck Spara mätare, så rättas det.</span></div>` : ""}
    <label style="display:flex;gap:12px;flex-wrap:wrap;margin-top:6px">
      <span><input type="radio" name="metermode" value="no"${pumpOwn === "no" ? " checked" : ""}> <span>Nej / vet inte</span></span>
      <span><input type="radio" name="metermode" value="total"${pumpOwn === "total" ? " checked" : ""}> <span>Ja, en totalmätare</span></span>
      <span><input type="radio" name="metermode" value="phases"${pumpOwn === "phases" ? " checked" : ""}> <span>Ja, per fas (summeras bara komplett)</span></span>
    </label>
    <div id="meterpumprow"${pumpOwn === "no" ? " hidden" : ""}>
      <div class="note" style="margin-top:6px"><span>Välj bara mätaren som sitter på pumpens egen matning. Spärrade rader går inte att välja.</span></div>
      <select id="meterpump" class="meterpick" multiple size="5" style="margin-top:8px">${meterOptions(pumpChosen, blockedPump)}</select>
    </div>
    <div style="margin-top:12px;font-weight:700"><span>Övriga förbrukare</span>${helpBtn("other_meter")}</div>
    <div id="meterothers">${others}</div>
    <button type="button" class="icobtn" id="meteraddother" style="margin-top:8px">Lägg till förbrukare</button>
    <div class="meterwarn" id="meterwarn" role="alert" hidden></div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:14px">
      <button type="button" class="icobtn" id="metersave" style="font-weight:700">Spara mätare</button>
      <span id="metermsg" class="note"></span>
    </div>`;
  document.getElementById("metersearch").oninput = (ev) => {
    const q = ev.target.value.trim().toLowerCase();
    body.querySelectorAll("option").forEach(o => {
      o.hidden = !!q && o.value && !o.textContent.toLowerCase().includes(q);
    });
  };
  const useRec = document.getElementById("meteruserec");
  if (useRec) useRec.onclick = () => {
    document.getElementById("metermain").value = _meter.recommended;
    paintMeterWarning();
    document.getElementById("metermsg").textContent = window.I18N
      ? I18N.tr("Förslaget är valt - tryck Spara mätare för att bekräfta.") : "Förslaget är valt - tryck Spara mätare för att bekräfta.";
  };
  ["metermain", "meterpump"].forEach(id => {
    document.getElementById(id).addEventListener("change", paintMeterWarning);
  });
  document.getElementById("metermain").addEventListener("change", () => {
    _meter.config = collectMeter(); renderMeterEditor();
  });
  body.querySelectorAll("input[name=metermode]").forEach(r => {
    r.addEventListener("change", () => {
      document.getElementById("meterpumprow").hidden = r.value === "no";
      paintMeterWarning();
    });
  });
  body.querySelectorAll(".mo-del").forEach(btn => {
    btn.onclick = () => { _meter.config = collectMeter(); _meter.config.others.splice([...body.querySelectorAll(".meterother")].indexOf(btn.closest(".meterother")), 1); renderMeterEditor(); };
  });
  document.getElementById("meteraddother").onclick = () => {
    _meter.config = collectMeter();
    _meter.config.others.push({ name: "", entities: [] });
    renderMeterEditor();
  };
  document.getElementById("metersave").onclick = async (ev) => {
    if (paintMeterWarning()) return;
    ev.target.disabled = true;
    try {
      const d = await postJSON("api/meter-editor", { config: collectMeter() });
      _meter.config = d.config;
      renderMeterEditor();
      document.getElementById("metermsg").textContent = window.I18N ? I18N.tr("Sparat") : "Sparat";
    } catch (e) {
      document.getElementById("metermsg").textContent = window.I18N ? I18N.tr(userErr(e)) : userErr(e);
      ev.target.disabled = false;
    }
  };
  paintMeterWarning();
  const mainEnt = (_meter.entities || []).find(e => e.entity === mainChosen);
  if (typeof foldSection === "function") foldSection(body, mainChosen
    ? `Huvudmätare: ${(mainEnt && mainEnt.name) || mainChosen}${pumpOwn === "no" ? " · pumpen har ingen egen mätare" : " · pumpen har egen mätare"}`
    : "Ingen huvudmätare vald ännu", !mainChosen);
}
function collectMeter() {
  const own = (document.querySelector("input[name=metermode]:checked") || {}).value || "no";
  const main = document.getElementById("metermain").value;
  return {
    pump: { mode: own === "phases" ? "phases" : "total",
            entities: own === "no" ? [] : [...document.getElementById("meterpump").selectedOptions].map(o => o.value).filter(e => e !== main) },
    main: { entities: main ? [main] : [] },
    others: [...document.querySelectorAll(".meterother")].map(el => ({
      name: el.querySelector(".mo-name").value,
      entities: [...el.querySelector(".mo-entities").selectedOptions].map(o => o.value),
    })).filter(o => o.name || o.entities.length),
  };
}
// #1049: Ferroamp-styrning nåbar utan YAML. Samma intyg som YAML-vägen, skuggläge först,
// och live_control_confirmed sätts aldrig härifrån.
async function mountFerroamp(force) {
  const card = document.getElementById("ferroampcard");
  const body = document.getElementById("ferroampbody");
  if (!card || !body) return;
  let d;
  try { d = await api("api/ferroamp-commissioning"); } catch (e) { return; }
  // Bara vid fynd i huset, eller när ägaren själv valt märket under
  // "Lägg till utrustning" (force). Aldrig för alla utan batteri.
  if (!d.present && !d.offer && !force) { card.hidden = true; return; }
  card.hidden = false;
  if (force) card.scrollIntoView({ behavior: "smooth", block: "start" });
  const chk = (id, on, text) => `<label style="display:flex;gap:8px;align-items:flex-start;margin-top:10px">
      <input type="checkbox" id="${id}"${on ? " checked" : ""}><span>${text}</span></label>`;
  const state = !d.present ? "Ingen Ferroamp i installationen än. Fyll i adressen så läser EnergyWizard batteriet."
    : d.can_control ? "Styrning är påslagen och intygad. EnergyWizard skickar bara kommandon när skuggläget är av."
    : "Läser batteriet. Styrning är av tills intygen nedan är gjorda.";
  const tr0 = d.transport === "mqtt" ? "mqtt" : "modbus";
  body.innerHTML = `
    <div class="note" style="line-height:1.5"><span>Drivrutinen är inte verifierad på riktig hårdvara. Börja alltid i skuggläge: planen räknas och journalförs, men inget skickas till batteriet förrän skuggläget stängs av.</span></div>
    <div class="note" style="margin-top:8px;line-height:1.5"><span>${state}</span></div>
    <label style="display:block;margin-top:12px"><span>EnergyHubens adress (Modbus TCP, port 502)</span><br>
      <input type="text" id="fahost" value="${esc(d.host || "")}" placeholder="192.168.1.50" style="width:14em"></label>
    <div class="seg" style="margin-top:10px">${[["modbus", "Modbus"], ["mqtt", "MQTT"]].map(([v, l]) =>
      `<button type="button" data-fatransport="${v}" class="${tr0 === v ? "on" : ""}">${l}</button>`).join("")}</div>
    <label style="display:block;margin-top:10px" id="famqttrow"${tr0 === "mqtt" ? "" : " hidden"}><span>MQTT-brokerns adress</span><br>
      <input type="text" id="famqtthost" value="${esc(d.mqtt_host || "")}" style="width:14em"></label>
    ${chk("fadefault", d.default_mode_verified, "Standardläget är verifierat på plats: batteriet går tillbaka till eget läge när EnergyWizard släpper (Modbus).")}
    ${chk("famqttok", d.mqtt_control_verified, "MQTT-styrningen är verifierad på plats (bara vid MQTT).")}
    ${chk("faexclusive", d.exclusive_owner_confirmed, "Inget annat system styr batteriet samtidigt (Ferroamps eget schema, HA-automation, annan app).")}
    <div class="seg" style="margin-top:12px">${[["samarbete", "Läs bara"], ["styr", "EnergyWizard styr"]].map(([v, l]) =>
      `<button type="button" data-facontrol="${v}" class="${d.control === "styr" ? (v === "styr" ? "on" : "") : (v === "samarbete" ? "on" : "")}" style="min-height:48px">${l}</button>`).join("")}</div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:12px">
      <button type="button" class="icobtn" id="fasave" style="font-weight:700"${d.writable ? "" : " disabled"}>Spara</button>
      <span id="famsg" class="note">${d.writable ? "" : "Den här installationen sparar inte från webben."}</span></div>`;
  let transport = tr0, control = d.control === "styr" ? "styr" : "samarbete";
  body.querySelectorAll("button[data-fatransport]").forEach((b) => b.onclick = () => {
    transport = b.dataset.fatransport;
    body.querySelectorAll("button[data-fatransport]").forEach((x) => x.classList.toggle("on", x === b));
    document.getElementById("famqttrow").hidden = transport !== "mqtt";
  });
  body.querySelectorAll("button[data-facontrol]").forEach((b) => b.onclick = () => {
    control = b.dataset.facontrol;
    body.querySelectorAll("button[data-facontrol]").forEach((x) => x.classList.toggle("on", x === b));
  });
  document.getElementById("fasave").onclick = async (ev) => {
    ev.target.disabled = true;
    const msg = document.getElementById("famsg");
    try {
      const r = await postJSON("api/ferroamp-commissioning", {
        host: document.getElementById("fahost").value.trim(), transport, control,
        mqtt_host: document.getElementById("famqtthost").value.trim(),
        default_mode_verified: document.getElementById("fadefault").checked,
        mqtt_control_verified: document.getElementById("famqttok").checked,
        exclusive_owner_confirmed: document.getElementById("faexclusive").checked });
      toast(r.message || "Sparat");
      mountFerroamp();
    } catch (e) {
      msg.textContent = window.I18N ? I18N.tr(userErr(e)) : userErr(e);
      ev.target.disabled = false;
    }
  };
}

// #1046: Homey-enheter med förslag på configutdrag. Visas bara när HOMEY_URL/HOMEY_API_KEY finns.
const HOMEY_SECTION = { heat_pump: "Värmepump", spa: "Spabad", battery: "Husbatteri", solar: "Solceller",
                        charger: "Laddbox", ev: "Elbil" };
async function mountHomey() {
  const card = document.getElementById("homeycard");
  const body = document.getElementById("homeybody");
  if (!card || !body) return;
  let d;
  try { d = await api("api/homey-devices"); } catch (e) { return; }
  if (!d.configured) { card.hidden = true; return; }
  card.hidden = false;
  if (!d.reachable) {
    body.innerHTML = `<div class="note" style="line-height:1.5"><span>Homey svarar inte. Kontrollera HOMEY_URL och HOMEY_API_KEY i installationens miljö.</span></div>`;
    return;
  }
  if (!d.devices.length) {
    body.innerHTML = `<div class="note" style="line-height:1.5"><span>Homey svarar, men ingen enhet som EnergyWizard kan använda hittades (värmepump, laddbox, bil, sol, batteri eller spa).</span></div>`;
    return;
  }
  body.innerHTML = `
    <div class="note" style="line-height:1.5"><span>Homey-drivrutinerna är inte verifierade på riktig hårdvara. Lägg in utdraget i house_config.yaml; skrivningar är blockerade tills du själv sätter control_unverified: true, och skuggläget gäller först.</span></div>
    ${d.devices.map((x) => `<div style="border-top:1px solid var(--line);padding:12px 0 4px">
      <div style="font-weight:700"><span>${esc(HOMEY_SECTION[x.section] || x.section)}</span>: <span data-noi18n>${esc(x.name)}</span></div>
      <div class="note" style="margin-top:4px"><span>${x.can_control ? "Kan styras via Homey (overifierat)" : "Bara läsning via Homey"}</span> · <span data-noi18n>${esc(x.capabilities.join(", "))}</span></div>
      <pre style="white-space:pre-wrap;font-size:.85rem;margin-top:8px" data-noi18n>${esc(x.yaml)}</pre></div>`).join("")}`;
}

async function mountPumpControl() {
  const card = document.getElementById("pumpcontrolcard");
  const body = document.getElementById("pumpcontrolbody");
  if (!card || !body) return;
  let d;
  try { d = await api("api/pump-control"); } catch (e) { return; }
  if (!d.applies) { card.hidden = true; return; }
  card.hidden = false;
  if (d.allowed) {
    body.innerHTML = `
      <div class="note" style="line-height:1.5"><span>Aktiv styrning är bekräftad för den overifierade pumpen. Bekräftelsen gäller även efter omstart och uppdatering, så länge pumpens inställningar (preset och entiteter) är desamma. Ändras de krävs en ny bekräftelse.</span></div>
      <button type="button" class="icobtn" id="pumpshadowbtn" style="margin-top:10px">Tillbaka till skuggläge</button>
      <span id="pumpmsg" class="note"></span>`;
    document.getElementById("pumpshadowbtn").onclick = async () => {
      await postJSON("api/pump-control", { confirm: false });
      mountPumpControl();
    };
    return;
  }
  body.innerHTML = `
    <div class="note" style="line-height:1.5"><span>${d.identity_changed ? "Pumpens inställningar (preset eller entiteter) har ändrats sedan du bekräftade aktiv styrning, så pumpen kör i skuggläge igen. Bekräfta på nytt för att styra den skarpt." : "Pumpmodellen är inte verifierad på riktig hårdvara, så EnergyWizard kör i skuggläge: planen räknas och journalförs med exakt samma kurvförskjutning som hade skickats, men inget kommando går till pumpen."}</span></div>
    <label style="display:flex;gap:8px;align-items:flex-start;margin-top:10px">
      <input type="checkbox" id="pumpexclusive">
      <span>Inget annat system styr pumpen samtidigt (ingen Node-RED, HA-automation eller tillverkarapp som sätter samma börvärde).</span></label>
    <div style="display:flex;gap:8px;align-items:center;margin-top:12px">
      <button type="button" class="icobtn" id="pumpconfirmbtn" style="font-weight:700">Aktivera aktiv pumpstyrning</button>
      <span id="pumpmsg" class="note"></span>
    </div>`;
  document.getElementById("pumpconfirmbtn").onclick = async (ev) => {
    ev.target.disabled = true;
    try {
      await postJSON("api/pump-control", { confirm: true, exclusive: document.getElementById("pumpexclusive").checked });
      mountPumpControl();
    } catch (e) {
      document.getElementById("pumpmsg").textContent = window.I18N ? I18N.tr(userErr(e)) : userErr(e);
      ev.target.disabled = false;
    }
  };
}

function renderLampor() {
  const main = document.getElementById("main");
  main.innerHTML = `
    <div class="card" style="margin-bottom:16px" id="lampcard">
      <div style="font-size:1.1rem;font-weight:700">💡 <span>Lampor och scheman</span></div>
      <div id="lampbody" style="margin-top:10px"><div class="note">Laddar…</div></div>
    </div>`;
  mountLampMenu();
}


// Laddbox via inbyggd OCPP-server: boxen kopplar direkt till EnergyWizard,
// ingen Home Assistant-integration behövs. Kortet visas bara när det gäller
// huset (box sedd, OCPP-box tillagd, eller ingen laddbox alls ännu).
async function mountOcpp() {
  const card = document.getElementById("ocppcard");
  const body = document.getElementById("ocppbody");
  if (!card || !body) return;
  let d;
  try { d = await api("api/ocpp", { cache: "no-store" }); } catch (_) { return; }
  if (!d || !d.show) { card.hidden = true; return; }
  card.hidden = false;
  const stations = Array.isArray(d.stations) ? d.stations : [];
  const configured = new Set(d.configured || []);
  const seenIds = new Set(stations.map((st) => st.id));
  const offlineRows = (d.configured_offline || [])
    .filter((st) => !seenIds.has(st.id))
    .map((st) => `<div class="note" style="margin-top:10px;overflow-wrap:anywhere">
      <b data-noi18n>${esc(st.id)}</b><br><span>Tillagd som laddbox, men inte ansluten just nu (offline). Starta om laddboxen eller kontrollera att dess OCPP-adress är</span> <code data-noi18n>${esc(d.address || "")}${esc(st.id)}</code></div>`)
    .join("");
  const rows = stations.map((st) => {
    const name = [st.vendor, st.model].filter(Boolean).join(" ") || st.id;
    const state = st.connected
      ? `<span>Ansluten</span>${st.status ? ` · <span data-noi18n>${esc(st.status)}</span>` : ""}${st.power_w != null ? ` · <span data-noi18n>${esc(Math.round(st.power_w))} W</span>` : ""}`
      : "<span>Inte ansluten just nu (offline). Starta om laddboxen eller kontrollera dess OCPP-adress.</span>";
    const action = configured.has(st.id)
      ? "<span>Tillagd som laddbox</span> ✅"
      : d.writable
        ? `<button type="button" class="icobtn ocpp-add" data-id="${esc(st.id)}" style="font-weight:700">Lägg till som laddbox</button>`
        : "<span>Installationen sparar inte från webben.</span>";
    return `<div class="note" style="margin-top:10px;overflow-wrap:anywhere">
      <b data-noi18n>${esc(name)}</b> · <code data-noi18n>${esc(st.id)}</code><br>${state}<br>${action}
      <div class="note ocpp-msg" data-id="${esc(st.id)}"></div></div>`;
  }).join("");
  body.innerHTML = `
    <div class="note"><span>Har laddboxen OCPP (t.ex. Fox, Wallbox, go-e, GARO, DEFA) kan den kopplas direkt till EnergyWizard, utan Home Assistant-integration. Skriv den här adressen som OCPP-server i laddboxens app eller inställningar, med laddboxens eget id sist:</span></div>
    <div style="margin-top:8px"><code data-noi18n style="overflow-wrap:anywhere">${esc(d.address || "")}&lt;laddboxens id&gt;</code></div>
    <div class="note" style="margin-top:6px"><span>Exempel:</span> <code data-noi18n>${esc(d.address || "")}fox-laddbox</code> <span>- välj OCPP 1.6J om boxen frågar. När boxen kopplat upp sig dyker den upp här och läggs till med ett tryck. Börja i skuggläge: styrningen är inte verifierad på riktig hårdvara ännu.</span></div>
    ${offlineRows}
    ${stations.length ? rows : (offlineRows ? "" : `<div class="note" style="margin-top:10px"><span>Ingen laddbox har kopplat upp sig ännu.</span>${d.engine_seen ? "" : " <span>Motorn har inte rapporterat OCPP-status ännu - starta om EnergyWizard om adressen inte svarar.</span>"}</div>`)}`;
  body.querySelectorAll(".ocpp-add").forEach((btn) => {
    btn.onclick = async () => {
      const msg = body.querySelector(`.ocpp-msg[data-id="${CSS.escape(btn.dataset.id)}"]`);
      try {
        const saved = await postJSON("api/house-config/ocpp-charger", { station_id: btn.dataset.id });
        if (msg) msg.textContent = say(saved.message || "");
        mountOcpp();
        mountConfiguredCars();
      } catch (e) { if (msg) msg.textContent = say(userErr(e)); }
    };
  });
}

// Plug-and-play (Emil 2026-12-18): färdiga val visas som en sammanfattningsrad
// med pil, inte som hela formuläret. En generell komponent för alla kort:
// foldSection(body, sammanfattning, öppenFrånStart) lägger en rad före body
// och fäller ihop body tills användaren trycker Ändra. Användarens eget
// öppna/stängda val behålls när kortet ritas om (spara, omladdning av delen).
function foldSection(body, summary, startOpen) {
  if (!body || !body.parentNode) return;
  let row = body.previousElementSibling;
  if (!row || !row.classList || !row.classList.contains("pp-fold")) {
    row = document.createElement("div");
    row.className = "pp-fold";
    row.innerHTML = `<span class="pp-fold-summary"></span>
      <button type="button" class="icobtn pp-fold-btn" aria-expanded="false">Ändra ▸</button>`;
    body.parentNode.insertBefore(row, body);
    row.querySelector(".pp-fold-btn").onclick = () => {
      body.dataset.ppOpen = body.hidden ? "1" : "0";
      paintFold(body, row);
    };
  }
  row.querySelector(".pp-fold-summary").textContent = summary || "";
  if (body.dataset.ppOpen === undefined) body.dataset.ppOpen = startOpen ? "1" : "0";
  paintFold(body, row);
}
function paintFold(body, row) {
  const open = body.dataset.ppOpen === "1";
  body.hidden = !open;
  const btn = row.querySelector(".pp-fold-btn");
  btn.textContent = open ? "Visa mindre ▴" : "Ändra ▸";
  btn.setAttribute("aria-expanded", open ? "true" : "false");
}

async function renderInstallningar() {
  const main = document.getElementById("main");
  main.innerHTML = settingsNavHtml(SETTINGS_GROUPS) + settingsGroupHtml("utrustning", `
    <div class="card" style="margin-bottom:16px">
      <h2>🚗 <span>Dina bilar</span>${helpBtn("cars")}</h2>
      <div id="configuredCars" class="note" aria-live="polite">Laddar…</div>
    </div>
    <div class="card" style="margin-bottom:16px" id="ocppcard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔌 <span>Laddbox via OCPP</span></div>
      <div id="ocppbody" style="margin-top:8px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="homesearchcard">
      <div style="font-size:1.1rem;font-weight:700">🔎 <span>Sök i mitt hem</span>${helpBtn("discovery")}</div>
      <div class="note" style="margin-top:4px"><span>EnergyWizard letar efter din utrustning — värmepump, laddbox, bil, solceller och elmätare — och föreslår vad som ska styras. Du bekräftar förslagen innan något sparas.</span></div>
      <label style="display:flex;gap:8px;align-items:flex-start;margin-top:10px"><input type="checkbox" id="homesearchconsent">
        <span>Ja, sök i mitt lokala nätverk. Sökningen läser bara och ändrar inget.</span></label>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
        <button class="icobtn" id="homesearchbtn">Sök i mitt hem</button>
        <button class="icobtn" id="homesearchdemo">Prova demohuset</button>
        <button class="icobtn" id="homesearchsupport">Supportpaket</button>
        <button class="icobtn" id="homesearchrestore">Återställ ägarval</button>
      </div>
      <div id="homesearchresults" style="margin-top:12px"></div>
      <details style="margin-top:12px"><summary style="font-weight:700;cursor:pointer;min-height:44px">Välj själv i Home Assistant ▸</summary>
        <div class="note" style="margin-top:4px">Skannar ditt Home Assistant efter värmepump, bilar, solceller, batteri, spa och laddare. Kryssa i det som stämmer och tryck <b>Spara och starta</b>.</div>
        <button class="icobtn" id="scanbtn" style="margin-top:10px">Skanna mitt Home Assistant</button>
        <div id="lastscan" style="margin-top:10px"></div>
      </details>
      <details style="margin-top:4px"><summary style="font-weight:700;cursor:pointer;min-height:44px">Lägg till utrustning ▸</summary>
        <div class="note" style="margin-top:4px">Utrustning som sökningen inte hittat ännu. Välj bara märket du faktiskt har.</div>
        <button class="icobtn" id="addferroamp" style="margin-top:10px">Ferroamp EnergyHub</button>
      </details>
    </div>

    <div id="discoverResults"></div>
    <div class="card" style="margin-bottom:16px" id="metercard">
      <div style="font-size:1.1rem;font-weight:700">🔌 <span>Elmätare</span>${helpBtn("main_meter")}</div>
      <div class="note" style="margin-top:4px"><span>Välj värmepumpens elmätare (total eller per fas), husets huvudmätare och övriga förbrukare. Gäller direkt, utan att köra om guiden. Pumpens effekt märks alltid med källa: elmätare, drivrutin eller uppskattad.</span></div>
      <div id="meterbody" style="margin-top:10px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="signcard" hidden>
      <div style="font-size:1.1rem;font-weight:700">± Effektgivarnas tecken${helpBtn("main_meter")}</div>
      <div class="note" style="margin-top:4px">EnergyWizard räknar nätet som <b>+ när du köper</b> och <b>− när du säljer</b>, och batteriet som <b>+ när det laddar</b>. Visar Översikt tvärtom (t.ex. "Köper" när du säljer): vänd tecknet här. Gäller direkt.</div>
      <div id="signbody" style="margin-top:8px"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="sensorcard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🏠 Givare inne och ute${helpBtn("sensors")}</div>
      <div class="note" style="margin-top:4px">Välj vilka temperaturgivare som visar husets innetemperatur (medianen används när du har tre eller fler) och vilken som sitter ute. Förslagen är markerade ⭐.</div>
      <div id="sensorbody" style="margin-top:10px"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="hacard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🏠 Home Assistant${helpBtn("setup_ha")}</div>
      <div class="note" style="margin-top:4px" id="hainfo"></div>
      <button class="icobtn" id="habtn" style="margin-top:10px">Ändra anslutning</button>
    </div>
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">📡 Sök Modbus-värmepump på nätverket${helpBtn("heat_pump")}</div>
      <div class="note" id="modbusnote" style="margin-top:4px">Om din värmepump inte syns i Home Assistant alls (pratar direkt Modbus) kan den här knappen leta upp den på ditt lokala nätverk istället. Kan ta upp till en minut - söker bara, ändrar inget.</div>
      <div id="modbuscurrent" class="note" style="margin-top:8px"></div>
      <button class="icobtn" id="scanmodbusbtn" style="margin-top:10px">Sök Modbus-värmepump på nätverket</button>
    </div>
    <div id="modbusScanResults"></div>
  `) + settingsGroupHtml("elpris", `
    <div class="card" style="margin-bottom:16px" id="pricecard" hidden>
      <div style="font-size:1.1rem;font-weight:700">💶 Elpris och avgifter${helpBtn("price")}</div>
      <div class="note" style="margin-top:4px">Gör spotpriset till din verkliga kostnad. Nätavgift, energiskatt och påslag står på elräkningen.</div>
      <div id="pricebody" style="margin-top:10px"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="batplancard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔋 Batteriets planering${helpBtn("battery")}</div>
      <div class="note" style="margin-top:4px">Hur mycket planen litar på prognosen för sol och förbrukning. Säkerhetsgränserna är desamma i alla stilar.</div>
      <div class="seg" id="batstyle" style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap"></div>
      <div style="display:flex;justify-content:space-between;font-size:.8rem;opacity:.7;margin-top:4px"><span>Sparar mer i batteriet</span><span>Litar mer på prognosen</span></div>
      <div class="note" id="batstyledesc" style="margin-top:8px"></div>
      <label style="display:block;margin-top:12px">Normal laddgräns (%)
        <input id="batnormalmax" type="number" min="1" max="100" step="1"></label>
      <div class="note">Gäller vanlig laddning. Balansering kan använda batteriets separata underhållsgräns.</div>
      <label style="display:block;margin-top:12px">Full laddning minst var
        <select id="batfullcharge">
          <option value="0">Av</option>
          <option value="14">Var 14:e dag</option>
          <option value="30">Var 30:e dag</option>
          <option value="90">Var 90:e dag</option>
        </select></label>
      <div class="note">Batteriet laddas till målnivån och hålls där i två timmar under de billigaste timmarna. En naturlig full laddning nollställer intervallet.</div>
      <div class="note" id="batfullstatus"></div>
      <label style="display:block;margin-top:12px">Marginal över reservnivån (%)
        <input id="batreservebuffer" type="number" min="0" max="20" step="1"></label>
      <div class="note">Styrd urladdning stoppas vid reservnivån plus denna marginal.</div>
      <div class="note" id="batfloornote"></div>
      <label style="display:block;margin-top:12px">Slitagekostnad (öre/kWh genom batteriet)
        <input id="batwearore" type="number" min="0" max="500" step="1"></label>
      <div class="note">Tomt: standardvärdet per urladdad kWh gäller. Ett värde räknas i stället per kWh som passerar batteriet, både vid laddning och urladdning, så planen undviker cykler som inte lönar sig. 0 stänger av slitagekostnaden i planen.</div>
      <label style="display:flex;gap:8px;align-items:flex-start;margin-top:12px"><input type="checkbox" id="batexport">
        <span>Tillåt batteriet att sälja till nätet när planen räknar med en lönsam försäljning.<br><span class="note">Av: batteriet täcker bara husets egen förbrukning. Solelen kan fortfarande säljas.</span></span></label>
      <label style="display:flex;gap:8px;align-items:flex-start;margin-top:12px"><input type="checkbox" role="switch" id="batsupportarbitrage">
        <span>Handla med uppskattat högkostnadsskydd<br>
          <span class="note">Påverkar den aktiva batteriplanen. Beräkningen förutsätter att laddning för återförsäljning omfattas av stödet.</span><br>
          <span class="note">Ordinarie priser används utanför stödperioden och när underlaget för stöd saknas.</span>
        </span></label>
    </div>
    <div class="card" style="margin-bottom:16px" id="batpowercard" hidden>
      <div style="font-size:1.1rem;font-weight:700">⚡ Batteriets effekt</div>
      <div class="note" style="margin-top:4px">Provet beställer största tillåtna effekt i fem minuter åt vardera håll, pausar billaddningen och håller sig inom huvudsäkringen. Urladdningen går mot nätet. Planen räknar med 90 % av det uppmätta värdet i sju dygn. Det automatiska nattprovet är av som standard.</div>
      <div id="batpowerbody" style="margin-top:10px"></div>
      <div style="margin-top:10px;display:flex;gap:10px;flex-wrap:wrap;align-items:center">
        <button class="icobtn" id="batpowerrun">Starta batteriprov nu</button>
        <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" role="switch" id="batpowernight"> Prova automatiskt kl <input type="text" id="batpowertime" size="5" style="width:4.5em"></label></div>
      <div class="note" style="margin-top:8px" id="batpowernote"></div>
    </div>
  `) + settingsGroupHtml("styrning", `
    <div class="card" style="margin-bottom:16px" id="controlownerscard">
      <div style="font-size:1.1rem;font-weight:700">🎛️ <span>Vem styr vad?</span></div>
      <div class="note" style="margin-top:4px;line-height:1.5"><span>Välj vem som styr varje sak. Valet sparas direkt när du trycker, ingen Spara-knapp behövs.</span></div>
      <div id="controlownersbody" style="margin-top:6px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="shadowcard">
      <div class="togglerow" style="align-items:flex-start;gap:14px"><div>
        <div style="font-size:1.1rem;font-weight:700">⚡ <span>Aktiv styrning</span>${helpBtn("sharp")}</div>
        <div class="note" style="margin-top:4px;line-height:1.5">${esc(I18N.tr("På: huset styrs skarpt med molnplaneringen. Av: skuggläge — EnergyWizard räknar och visar men skickar ingenting till prylarna."))}</div></div>
        <label class="switch" style="flex:0 0 auto"><input type="checkbox" id="shadowtoggle"><span class="slider"></span></label></div>
      <div id="shadowlist" style="margin-top:10px"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="ferroampcard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔋 <span>Ferroamp EnergyHub</span>${helpBtn("sharp")}</div>
      <div id="ferroampbody" style="margin-top:10px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="homeycard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🏠 <span>Homey</span>${helpBtn("sharp")}</div>
      <div id="homeybody" style="margin-top:10px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="pumpcontrolcard" hidden>
      <div style="font-size:1.1rem;font-weight:700">♨️ <span>Overifierad värmepump</span>${helpBtn("sharp")}</div>
      <div id="pumpcontrolbody" style="margin-top:10px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="gridrewardscard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔌 <span>Tibber Grid Rewards</span>${helpBtn("chargers")}</div>
      <div class="note" style="margin-top:4px;line-height:1.5"><span>Detaljer för den som vill: mål, avfärdstid, ersättning och exakta siffror via Home Assistant. Det vanliga valet gör du under Vem styr vad? ovan.</span></div>
      <div id="gridrewardsbody" style="margin-top:10px"><div class="note">Laddar…</div></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="aicard"></div>
    <div class="card" style="margin-bottom:16px" id="aicard-gw"></div>
    <div class="card" style="margin-bottom:16px" id="catalogcard"></div>
    <div class="card" style="margin-bottom:16px" id="mqttcard" hidden>
      <div style="font-size:1.1rem;font-weight:700">📡 Home Assistant via MQTT</div>
      <div class="note" style="margin-top:4px;line-height:1.5"><span>Med MQTT blir EnergyWizard en riktig enhet i Home Assistant: sensorerna behåller sina namn, går att redigera och finns kvar när HA startar om, och du kan slå på/av skuggläget och den automatiska exportstyrningen från HA.</span>
        <span>Använd samma broker som Home Assistant (oftast Mosquitto-tillägget).</span></div>
      <div id="mqttbody" style="margin-top:10px"></div>
    </div>
  `) + settingsGroupHtml("appen", `
    <div class="card" style="margin-bottom:16px" id="phonecard" hidden>
      <div style="font-size:1.1rem;font-weight:700">📱 Aviseringar till</div>
      <div class="note" style="margin-top:4px">Vilken telefon, notify-tjänst eller vilket skript i Home Assistant som får EnergyWizards aviseringar.</div>
      <div id="phonebody" style="margin-top:10px"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="notifycard" hidden>
      <div style="font-size:1.1rem;font-weight:700">🔔 Notiser</div>
      <div class="note" style="margin-top:4px">Välj vilka notiser du vill få. Allt går att stänga av.</div>
      <div id="notifybody" style="margin-top:10px"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="notifylogcard" hidden>
      <div id="notifylog"></div>
    </div>
    <div class="card" style="margin-bottom:16px" id="supportcard">
      <div class="togglerow" style="align-items:flex-start;gap:14px"><div>
        <div style="font-size:1.1rem;font-weight:700">🩺 Felsökningsutdrag vid fel</div>
        <div class="note" style="margin-top:4px;line-height:1.5"><span>När något går fel skickas ett</span> <b>sanerat</b> <span>utdrag (senaste felloggrader utan entiteter/IP) till utvecklaren tillsammans med felrapporten, så att auto-ärenden på GitHub blir begripliga. På som standard. Stäng av om du inte vill skicka mer än felklass + var i koden.</span></div></div>
        <label class="switch" style="flex:0 0 auto"><input type="checkbox" id="supporttoggle"><span class="slider"></span></label></div>
      <div class="togglerow" style="align-items:flex-start;gap:14px;margin-top:14px"><div>
        <div style="font-size:1.1rem;font-weight:700">Kräv mitt godkännande</div>
        <div class="note" style="margin-top:4px;line-height:1.5">När en administratör ber om den fullständiga loggen (14 dygn, sanerad) skickas den direkt. Kryssa i om appen ska fråga dig först. Loggen raderas efter 7 dagar.</div></div>
        <label class="switch" style="flex:0 0 auto"><input type="checkbox" id="supportapproval"><span class="slider"></span></label></div>
      <div id="supportreq"></div>
      <div style="margin-top:16px;border-top:1px solid var(--line,#ddd);padding-top:14px">
        <div style="font-size:1.1rem;font-weight:700">🛟 Supportåtkomst till Home Assistant</div>
        <div class="note" style="margin-top:4px;line-height:1.5"><span>Om supporten behöver se varför en bil, laddbox eller givare inte hittas kan du ge tillfällig läsåtkomst.</span> <span>Supporten kan då begära en ögonblicksbild med entitetsnamn och värden från Home Assistant.</span> <span>Inget kan styras eller ändras, din nyckel till Home Assistant lämnar aldrig huset och ingen port behöver öppnas.</span> <span>Personer, plats, kameror, lås och larm följer aldrig med.</span> <span>Bilden sparas i 7 dagar och kan bara läsas av administratörerna.</span></div>
        <div id="hasupportbody" style="margin-top:10px"><div class="note">Laddar…</div></div>
      </div>
    </div>
    <div class="card" style="margin-bottom:16px" id="glcard">
      <div class="togglerow" style="align-items:flex-start;gap:14px"><div>
        <div style="font-size:1.1rem;font-weight:700">📊 Anonym felrapportering</div>
        <div class="note" style="margin-top:4px;line-height:1.5">En gång per dygn skickas bara felkoder ur en fast lista, vilka typer av utrustning du har, versionen och elområdet. Aldrig entitetsnamn, adress, temperaturer, priser, förbrukning eller vem du är. Avsändaren är ett slumpat id som inte hör ihop med något annat. Stänger du av raderas id:t här. Utvecklaren sparar rapporterna i 90 dagar.</div></div>
        <label class="switch" style="flex:0 0 auto"><input type="checkbox" id="gltoggle"><span class="slider"></span></label></div>
      <div class="note" style="margin-top:10px">Exakt det som skickas nästa gång:</div>
      <pre id="glpayload" data-noi18n style="white-space:pre-wrap;overflow-wrap:anywhere;font-size:.8rem;margin:6px 0 0">…</pre>
      <div class="note" id="glsent" style="margin-top:6px"></div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">🌍 Språk / Language</div>
      <div class="note" style="margin-top:4px">Gäller hela installationen och alla enheter som inte valt eget språk.</div>
      <div style="margin-top:10px;display:flex;gap:10px;flex-wrap:wrap;align-items:center"><span id="setlang"></span>
        <a class="icobtn" href="https://github.com/murre87/energywizard/blob/main/TRANSLATING.md" target="_blank" rel="noopener">Hjälp till att översätta</a>
        <button class="icobtn" id="missingbtn" hidden>Ladda ner texter som saknar översättning</button></div>
      <div class="note" style="margin-top:8px">Översättningarna är vanliga textfiler på GitHub. Vem som helst kan rätta en text eller lägga till ett nytt språk.</div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">❤️ Sponsra EnergyWizard</div>
      <div class="note" style="margin-top:4px">EnergyWizard är gratis och byggs på fritiden. Ett litet bidrag hjälper till att betala för utvecklingen.</div>
      <div style="margin-top:10px;display:flex;gap:10px;flex-wrap:wrap;align-items:center">
        <a class="icobtn" href="${SPONSOR_URL}" target="_blank" rel="noopener">Sponsra på GitHub</a>
        <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="sponsornotice"> Påminn mig en gång i månaden</label></div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <div style="font-size:1.1rem;font-weight:700">💬 Discord-community</div>
      <div class="note" style="margin-top:4px">Fråga andra användare, få hjälp och följ utvecklingen i EnergyWizards Discord.</div>
      <div style="margin-top:10px"><a class="icobtn" href="${DISCORD_URL}" target="_blank" rel="noopener">Gå med i Discord</a></div>
    </div>
  `);
  wireSettingsNav();
  mountConfiguredCars();
  mountOcpp();
  document.getElementById("scanbtn").onclick = runDiscovery;
  document.getElementById("addferroamp").onclick = () => mountFerroamp(true);
  // #168 + plug-and-play: senaste skanningen ligger sparad på servern men
  // visas inte om automatiskt - gamla resultat är brus i ett färdigt hus.
  // Den finns kvar ihopfälld under "Välj själv" för den som vill se den.
  api("api/discover/last").then((last) => {
    const slot = document.getElementById("lastscan");
    if (!slot || !last || !last.ok) return;
    const when = last.scanned_at
      ? new Date(last.scanned_at * 1000).toLocaleDateString(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "numeric", month: "short" }) : "";
    slot.innerHTML = `<button class="icobtn" id="lastscanbtn">Senaste skanning${when ? " " + esc(when) : ""} ▸</button>`;
    document.getElementById("lastscanbtn").onclick = async () => {
      slot.innerHTML = "";
      await runDiscovery(null, { d: last });
      const results = document.getElementById("discoverResults");
      if (results) results.scrollIntoView({ behavior: "smooth", block: "start" });
    };
  }).catch(() => {});
  document.getElementById("scanmodbusbtn").onclick = runModbusScan;
  api("api/modbus-current").then((d) => { const el = document.getElementById("modbuscurrent"); if (!el || !d) return;
    if (d.host) {
      // Pumpen är redan ansluten: en rad, sökknappen under pilen.
      el.innerHTML = `✅ <b>Värmepump:</b> ${esc(d.driver || "värmepump")} · ${esc(d.host)}:${esc(d.port)}`;
      const btn = document.getElementById("scanmodbusbtn");
      const note = document.getElementById("modbusnote");
      if (note) note.hidden = true;
      if (btn) {
        btn.hidden = true;
        const toggle = document.createElement("button");
        toggle.type = "button"; toggle.className = "icobtn"; toggle.style.marginTop = "10px";
        toggle.textContent = "Sök igen ▸";
        toggle.onclick = () => { btn.hidden = false; if (note) note.hidden = false; toggle.remove(); };
        btn.parentNode.insertBefore(toggle, btn);
      }
    } else {
      el.textContent = "Ingen Modbus-anslutning konfigurerad än.";
    }
  }).catch(() => {});
  wireHomeSearch();
  // Auto-skanning vid första öppning: ingen utrustning sparad och ingen
  // skanning körd — kör HA-skanningen själv (läsande, ingen LAN-probe,
  // inget samtycke behövs) och visa godkänn-alla-kortet direkt. En gång
  // per session, aldrig omskanning varje öppning.
  // Egen flagga: Översikts auto-skanning får inte släcka
  // Inställningars kort i samma session (och tvärtom).
  if (!window._ewSettingsScanDone) {
    window._ewSettingsScanDone = true;
    api("api/onboarding-reminder").then(async (st) => {
      const box = document.getElementById("homesearchresults");
      if (!box || !st) return;
      // Fastnat hus (skannat men inget/ delvis sparat): visa senaste
      // sökningen med godkänn-kortet igen, ingen omskanning. Även
      // när bara elmätaren återstår (delvis sparat).
      if ((st.missing || []).includes("utrustning")
          || (st.missing || []).includes("lastmatare")) {
        try {
          const last = await api("api/home-search/last");
          if (last && last.ok) { _homeSearch = last; renderHomeSearch(_homeSearch); return; }
        } catch (e) {}
      }
      if (!st.auto_scan) return;
      box.innerHTML = `<div class="placeholder">Söker efter din utrustning i Home Assistant...</div>`;
      try {
        _homeSearch = await postJSON("api/home-search", { ha_only: true });
        renderHomeSearch(_homeSearch);
      } catch (e) { box.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; }
    }).catch(() => {});
  }
  mountLangSelect("setlang", true);
  mountBatteryPlanSettings();
  mountBatteryPowerTest();
  mountPriceSettings();
  mountSensorSettings();
  mountSignSettings();
  mountPhoneSetting();
  mountNotifyPrefs();
  mountNotifyLog();
  mountSupportDiag();
  mountGenomlysning();
  mountShadow();
  mountControlOwners();
  if (window.EWAiCard) EWAiCard.mount(document.getElementById("aicard"), (action, b) => api("/api/ai" + (action ? "/" + action : ""), b ? { method: "POST", body: JSON.stringify(b) } : undefined), (m) => { const t = document.getElementById("toast"); if (t) { t.textContent = m; t.className = "show"; setTimeout(() => t.className = "", 3000); } });
  if (window.EWAiGatewayCard) EWAiGatewayCard.mount(document.getElementById("aicard-gw"), (action, b) => api("/api/ai/gateway" + (action ? "/" + action : ""), b ? { method: "POST", body: JSON.stringify(b) } : undefined), (m) => { const t = document.getElementById("toast"); if (t) { t.textContent = m; t.className = "show"; setTimeout(() => t.className = "", 3000); } });
  if (window.EWDriverCatalog) EWDriverCatalog.mount(document.getElementById("catalogcard"), () => api("/api/driver-catalog"));
  mountMeterEditor();
  mountGridRewards();
  mountPumpControl();
  mountFerroamp();
  mountHomey();
  mountMqtt();
  if (window.I18N && I18N.lang !== "sv") {
    const mb = document.getElementById("missingbtn");
    mb.hidden = false; mb.onclick = () => I18N.downloadMissing();
  }
  api("api/sponsor").then(sp => {
    const cb = document.getElementById("sponsornotice");
    cb.checked = sp.enabled;
    cb.onchange = () => postJSON("api/sponsor/notice", { enabled: cb.checked }).catch(() => { cb.checked = !cb.checked; });
  }).catch(() => {});
  setupStatus().then(st => {
    if (!st || st.supervisor || st.ha_from_env || st.ha_url === undefined) return;
    document.getElementById("hacard").hidden = false;
    document.getElementById("hainfo").textContent = st.ha_invalid_env
      ? `${I18N.tr("HA-adressen i .env är ogiltig och räknas som inte ifylld")} (${st.ha_invalid_env.var}=${st.ha_invalid_env.value}). ${I18N.tr("Fyll i rätt adress och token här nedan, eller rätta .env och starta om.")}`
      : st.ha_ok ? `Kopplat till ${st.ha_url}.` : "Inte kopplat.";
    document.getElementById("habtn").onclick = () => setupHA(3, st.ha_url, st.ha_invalid_env);
  });
}

async function runModbusScan() {
  const results = document.getElementById("modbusScanResults");
  results.innerHTML = `<div class="placeholder">Söker på nätverket... (kan ta upp till en minut)</div>`;
  let d;
  try { d = await api("api/discover-modbus", { method: "POST" }); } catch (e) { results.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; return; }
  if (!d.ok) { results.innerHTML = `<div class="placeholder">${esc(d.error)}</div>`; return; }
  if (!d.found.length) { results.innerHTML = `<div class="note">Ingen Husdata-värmepump hittades på nätverket.</div>`; return; }
  results.innerHTML = `<div class="card" style="margin-bottom:16px"><h2>📡 Hittat på nätverket</h2>` +
    d.found.map(f => `<div class="note">Husdata-pump hittad på <b data-noi18n>${esc(f.ip)}</b>.</div>
      <button class="icobtn husdata-use" data-ip="${esc(f.ip)}" style="margin:4px 0 8px">Använd den här pumpen</button>`).join("") +
    `</div>`;
  // #1012: sparas direkt i installationen, ingen .env och ingen omstart.
  results.querySelectorAll(".husdata-use").forEach(b => {
    b.onclick = async () => {
      try { const r = await postJSON("api/house-config/husdata", { ip: b.dataset.ip }); toast(r.message || "Sparat"); }
      catch (e) { toast(userErr(e)); }
    };
  });
}

// Sök i mitt hem A (#1012-#1018): kort med förslag först, ett kort per enhet,
// ägaren explicit, övriga vägar läsning/reserv. Nordisk blå, platt.
let _homeSearch = null;
function wireHomeSearch() {
  const btn = document.getElementById("homesearchbtn");
  if (!btn) return;
  const consent = document.getElementById("homesearchconsent");
  const syncConsent = () => { btn.disabled = !(consent && consent.checked); btn.style.opacity = btn.disabled ? ".5" : ""; };
  if (consent) consent.onchange = syncConsent;
  syncConsent();
  btn.onclick = async () => {
    if (btn.disabled) return;
    const box = document.getElementById("homesearchresults");
    if (!document.getElementById("homesearchconsent").checked) {
      box.innerHTML = `<div class="note">Kryssa i att vi får leta i ditt lokala nätverk först. Vi läser bara och ändrar inget.</div>`;
      return;
    }
    box.innerHTML = `<div class="placeholder">Söker efter din utrustning. Det kan ta en minut...</div>`;
    btn.disabled = true;
    try {
      _homeSearch = await postJSON("api/home-search", { consent: true });
      renderHomeSearch(_homeSearch);
    } catch (e) { box.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; }
    finally { btn.disabled = false; if (btn.isConnected) btn.focus(); }
  };
  document.getElementById("homesearchdemo").onclick = async () => {
    const box = document.getElementById("homesearchresults");
    try { _homeSearch = await api("api/home-search/demo"); renderHomeSearch(_homeSearch); }
    catch (e) { box.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; }
  };
  document.getElementById("homesearchsupport").onclick = async () => {
    const box = document.getElementById("homesearchresults");
    try {
      // #1016: förkontrollen följer med i paketet (tidigare skickades den tom).
      const checks = {};
      ((_homeSearch || {}).precheck || []).forEach((c) => { checks[c.check] = !!c.ok; });
      const r = await postJSON("api/home-search/support-package",
        { search: _homeSearch || {}, checks, errors: [] });
      box.innerHTML = `<div class="note">Granska paketet innan du delar det. Det innehåller inga tokens, lösenord, koordinater eller IP-adresser.</div>
        <textarea readonly rows="10" style="width:100%;margin-top:8px">${esc(JSON.stringify(r.package, null, 2))}</textarea>`;
    } catch (e) { box.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; }
  };
  document.getElementById("homesearchrestore").onclick = async () => {
    try { const r = await postJSON("api/home-search/restore", {}); toast(r.why || "Återställt"); }
    catch (e) { toast(userErr(e)); }
  };
}
function homeSearchPathRow(device, path) {
  const rec = device.recommendation || {};
  const owner = rec.owner === path.source;
  const live = path.live_value != null ? `${esc(path.live_value)} ${esc(path.unit || "")}` : "inget värde ännu";
  const bits = [path.local && !path.cloud ? "lokalt" : "moln",
    path.can_control ? "kan styra" : "bara läsa",
    path.interval_s ? `var ${path.interval_s} s` : null,
    ...(path.missing || [])].filter(Boolean).join(" · ");
  const ftw = path.ftw || null;
  const ftwHtml = ftw ? `<span class="note">${esc(path.detail || "")}</span>
    ${ftw.setup_hint ? `<span class="note">Att slå på i enheten: ${esc(ftw.setup_hint)}</span>` : ""}
    ${(ftw.battery || ftw.solar) ? `<button type="button" class="icobtn hs-ftw-use" data-id="${esc(device.id)}">Använd förslaget</button>` : ""}` : "";
  // En enda väg = redan ägare, inget att välja: ingen radioknapp.
  const single = (device.paths || []).length < 2;
  return `<label class="hs-path${owner ? " hs-owner" : ""}">
    ${single ? "" : `<input type="radio" name="hs-${esc(device.id)}" value="${esc(path.source)}" ${owner ? "checked" : ""}>`}
    <span class="hs-path-main"><b>${esc(path.source_name)}</b> ${owner ? `<span class="hs-badge">Ägare, får styra</span>` : `<span class="hs-badge hs-reserve">Läsning och reserv</span>`}
    <span class="note">${esc(live)} · ${esc(bits)}</span>${ftwHtml}</span></label>`;
}
// #1013: elområdet är inte valt ännu. Förslaget visas med källa och bekräftas under Elpris, sparas aldrig tyst.
function priceAreaSuggestionHtml(s) {
  if (!s || !s.area) return "";
  const why = [s.kind === "price_entity" ? "Enligt prissensorn i Home Assistant." : "Enligt hemmets position i Home Assistant.",
    s.near_border ? "Hemmet ligger nära en gräns mellan elområden, så kolla elnätsfakturan." : "",
    "Bekräfta under Elpris och avgifter."].filter(Boolean).map(t => I18N.tr(t)).join(" ");
  return `<div class="hs-warn"><b>${esc(I18N.tr("Elområde, förslag"))}: <span data-noi18n>${esc(s.area)}</span></b>
    <div class="note">${esc(why)}</div></div>`;
}
// #1016: djup-länk till rätt sida i Home Assistant (bara relativa HA-sökvägar).
function haLink(path) {
  const base = window.EW_HA_UI;
  if (!path || !/^\/[a-z0-9/_-]+$/.test(path) || base == null || (base && !/^https?:\/\//.test(base))) return "";
  return ` <a href="${esc(base + path)}" target="_blank" rel="noopener">${esc(I18N.tr("Öppna i Home Assistant"))}</a>`;
}
function renderHomeSearch(d) {
  window.EW_HA_UI = d.ha_ui;
  const box = document.getElementById("homesearchresults");
  if (!box) return;
  const sources = d.sources || {};
  const sourceRows = Object.entries(sources).map(([key, s]) =>
    `<div class="hs-source"><b>${esc(key === "ha" ? "Home Assistant" : key === "lan" ? "Lokala nätverket" : key === "ftw" ? "FTW-drivrutiner (auto-upptäckt)" : key.toUpperCase())}</b>
     <span class="note">${s.ok ? "klar" : "ej klar"} · ${esc(s.why || "")}</span></div>`).join("");
  const known = d.known_facts || {};
  const knownText = [known.place_name, known.country, known.price_area, known.time_zone]
    .filter(Boolean).join(" · ");
  const panel = (d.energy_panel || []).map(r =>
    `<div class="note">✓ ${esc(r.entity)} <span>från Home Assistants energipanel</span></div>`).join("");
  const pre = (d.precheck || []).filter(c => !c.ok).map(c =>
    `<div class="hs-warn"><b>${esc(c.what)}</b><div class="note">${esc(c.cause)} ${esc(c.action)}${haLink(c.ha_link)}</div></div>`).join("");
  // Okända enheter som varken känns igen eller kan styras är brus som
  // egna kort: de samlas i en ihopfälld rad med äkta namn. Kända eller
  // styrbara enheter får kort som förut.
  const devices = d.devices || [];
  // Känd sort (elmätare/sol/...) är aldrig brus: generisk elmätare
  // utan profil kan inte styra, så den föll förut i ihopfällda
  // okända-högen trots att godkänn-planen sagt osäker med Spara ändå.
  const KNOWN_KINDS = ["meter", "solar", "heat_pump", "battery",
    "charger", "car", "spa", "radiator"];
  const isNoise = (device) => !device.profile
    && !KNOWN_KINDS.includes(device.kind)
    && !(device.paths || []).some(p => p.can_control);
  const shown = devices.filter(device => !isNoise(device));
  const unknown = devices.filter(isNoise);
  const cardHtml = (device) => {
    const rec = device.recommendation || {};
    // #1018: igenkänt märke med ärlig nivå (provad/skuggläge/läses/
    // saknas) direkt på kortet, inte bara i märkeslistan.
    const profile = device.profile
      ? `<span class="hs-badge">${esc(device.profile.maker)}-profil${device.profile.level_sv ? ` · ${esc(I18N.tr(device.profile.level_sv))}` : device.profile.verified_houses ? `, ${esc(I18N.tr("verifierad på # hus").replace("#", device.profile.verified_houses))}` : ", overifierad, skuggläge först"}</span>`
      : `<span class="hs-badge hs-reserve">Okänd enhet, vi guidar dig</span>`;
    const mappingRows = (device.proposed_mapping || []).filter(r => r.entity || r.description);
    const mapping = mappingRows.length
      ? `<div class="note hs-mapping"><b>${esc(I18N.tr("Föreslagen koppling"))}:</b>${mappingRows.map(r =>
          `<br><span data-noi18n>${esc(r.key)}</span>: ${r.entity ? `<code>${esc(r.entity)}</code>` : esc(r.description)}`).join("")}</div>` : "";
    const diagnostics = (device.diagnostics || []).map(x =>
      `<div class="note">⚠️ ${esc(x.message)} ${esc(x.action || "")}</div>`).join("");
    const guidance = device.guidance
      ? `<div class="note">${esc(device.guidance.why)} Peka ut: ${esc((device.guidance.wanted || []).join(", "))}.</div>`
      : device.profile && device.profile.pitfalls
        ? `<div class="note">${esc(device.profile.pitfalls)}</div>` : "";
    const inst = device.profile && device.profile.install;
    const install = inst ? `<div class="note"><b>${esc(I18N.tr(inst.level === "lases" || inst.level === "saknas" ? "Så kopplar du läsningen" : "Så kopplar du styrningen"))}:</b> ${esc(inst.integration)}${inst.link ? ` <a href="${esc(inst.link)}" target="_blank" rel="noopener">${esc(I18N.tr("Öppna integrationen"))}</a>` : ""}
      <br>${esc(I18N.tr("Slå på i Home Assistant"))}: ${esc((inst.enable_entities || []).join(", "))}
      ${(inst.steps || []).map(s => `<br>• ${esc(s)}`).join("")}</div>` : "";
    const paths = device.paths || [];
    // Punkt 3 (Emil 2026-12-24): osäker enhet har ALLTID en knapp —
    // "Spara ändå i skuggläge" — även med en enda väg. Förut kunde en
    // osäker enhet med en väg sakna knapp helt (återvändsgränd).
    // Rekommenderade enheter sparas med godkänn-allt eller var för sig.
    const isUncertain = uncReasons[device.id] !== undefined;
    const confirm = paths.length
      ? `<button class="icobtn hs-confirm${isUncertain ? " hs-save-anyway" : ""}" data-id="${esc(device.id)}" data-kind="${esc(device.kind)}"
        data-name="${esc(device.name)}" data-sources="${esc(paths.map(p => p.source).join(","))}">${esc(I18N.tr(isUncertain ? "Spara ändå i skuggläge" : "Spara den här enheten"))}</button>
        <div class="note hs-confirm-err" style="margin-top:6px"></div>`
      : `<div class="note">${esc(I18N.tr("Ingen väg hittades ännu, så enheten kan inte sparas. Koppla den i Home Assistant och sök igen."))}</div>`;
    return `<div class="hs-device">
      <div class="hs-device-head"><b>${esc(device.name)}</b> ${profile}
        ${device.uncertain ? `<span class="hs-badge hs-warn-badge">Troligen samma enhet, bekräfta</span>` : ""}</div>
      <div class="note">${esc([device.maker, device.model, device.area].filter(Boolean).join(" · "))}</div>
      ${rec.why ? `<div class="hs-why">${esc(rec.why)}</div>` : ""}
      ${paths.map(p => homeSearchPathRow(device, p)).join("")}
      ${mapping}
      ${diagnostics}
      ${guidance}
      ${install}
      ${confirm}
    </div>`;
  };
  // Topp 3 punkt 2: ETT godkänn-allt-kort med rekommendation + varför
  // och faktiska värden i stället för ett kort per enhet. Osäkra
  // enheter får egna kort/val som förut; de rekommenderades fulla kort
  // finns kvar ihopfällda så inget döljs. Ett tryck sparar ägarvalen —
  // skuggläge gäller, inget styrs skarpt förrän verifieringen är grön.
  const plan = d.approval || { recommended: [], uncertain: [] };
  const recIds = new Set((plan.recommended || []).map(r => r.id));
  const uncReasons = {};
  (plan.uncertain || []).forEach(r => { uncReasons[r.id] = r.reasons || []; });
  const recommended = shown.filter(device => recIds.has(device.id));
  const uncertain = shown.filter(device => !recIds.has(device.id));
  const approvalRow = (device) => {
    const rec = device.recommendation || {};
    const owner = (device.paths || []).find(x => x.source === rec.owner) || {};
    const live = owner.live_value != null
      ? `${esc(owner.live_value)} ${esc(owner.unit || "")}` : I18N.tr("inget värde ännu");
    const bits = [owner.local && !owner.cloud ? I18N.tr("lokalt") : I18N.tr("moln"),
      owner.can_control ? I18N.tr("kan styra") : I18N.tr("bara läsa"),
      owner.interval_s ? `${I18N.tr("var # s").replace("#", owner.interval_s)}` : null,
      rec.shadow_first ? I18N.tr("overifierad, skuggläge först") : null]
      .filter(Boolean).join(" · ");
    return `<div class="hs-approve-row">
      <div><b>${esc(device.name)}</b> <span class="hs-badge">${esc(I18N.tr("Ägare, får styra"))}: ${esc(owner.source_name || "")}</span>
      <span class="note">${esc(live)} · ${esc(bits)}</span></div>
      <div class="note">${esc(I18N.tr(rec.why || ""))}</div>
      ${(plan.recommended || []).some((r) => r.id === device.id && r.likely_of_many)
        ? `<div class="note">${esc(I18N.tr("Flera av samma sort hittades; den här är troligast och rekommenderas, övriga är reserv."))}</div>` : ""}</div>`;
  };
  const approveCard = recommended.length ? `<div class="hs-device hs-approve">
      <div class="hs-device-head"><b>${esc(I18N.tr("Rekommenderat för ditt hem"))}</b>
        <span class="hs-badge">${esc(I18N.tr("# enheter").replace("#", recommended.length))}</span></div>
      <div class="note">${esc(I18N.tr("Aktiv styrning är standard: ett tryck sparar allt, provar styrningen och slår på skarp styrning automatiskt när provet är grönt. Bara ägaren får styra varje enhet, övriga vägar är läsning och reserv — aldrig dubbelstyrning. Vill du hellre bara se vad EnergyWizard hade gjort väljer du skuggläge i stället."))}</div>
      ${recommended.map(approvalRow).join("")}
      ${d.demo
        ? `<div class="note">${esc(I18N.tr("Demohus. Exempeldata, inget i ditt riktiga hus rörs."))}</div>`
        : d._approved
        ? `<div class="hs-why">✓ ${esc(I18N.tr(d._approveWhy || "Sparat i house_config.yaml och bevisat genom att läsa tillbaka filen."))}</div>
           ${((d._activation || {}).blocked || []).concat((d._activation || {}).attention || []).length ? `<div class="hs-warn">⚠️ <span>Det här saknas innan aktiv styrning kan starta:</span> ${((d._activation || {}).blocked || []).concat((d._activation || {}).attention || []).map((t) => esc(I18N.tr(t))).join(", ")}</div>` : ""}
           ${(d._notSaved || []).map((n) => `<div class="hs-warn">⚠️ <b>${esc(n.name)}</b>: ${esc(I18N.tr(n.why))}</div>`).join("")}
           ${onboardingCardHtml(d._onboardingMissing || [])}
           <button class="icobtn" id="hsapproveundo" style="margin-top:10px">${esc(I18N.tr("Ångra"))}</button>`
        : `<button class="icobtn" id="hsapproveall" style="font-weight:700;margin-top:10px">${esc(I18N.tr("Ett tryck sparar allt och startar aktiv styrning"))}</button>
           <button class="icobtn" id="hsapproveshadow" style="margin-top:10px">${esc(I18N.tr("Spara och starta i skuggläge i stället"))}</button>
           <div class="note" id="hsapproveerr" style="margin-top:6px"></div>`}
      <details style="margin-top:10px"><summary style="font-weight:700;cursor:pointer;min-height:44px">${esc(I18N.tr("Visa varje enhet och ändra ägare"))} ▸</summary>
        ${recommended.map(cardHtml).join("")}</details>
    </div>` : "";
  const uncertainCards = uncertain.length ? `<div class="hs-why" style="margin-top:14px">${esc(I18N.tr("Osäkra enheter — välj själv"))}</div>
    <div class="note">${esc(I18N.tr("De här rekommenderar vi inte utan dina ögon. Varje enhet har en Spara ändå i skuggläge-knapp — sparar du den gäller den i skuggläge, annars styrs den inte alls."))}</div>`
    + uncertain.map(device => {
        const reasons = (uncReasons[device.id] || []).map(r =>
          `<div class="hs-warn">${esc(I18N.tr(r))}</div>`).join("");
        return reasons + cardHtml(device);
      }).join("") : "";
  const cards = approveCard + uncertainCards
    + (unknown.length ? `<details class="pp-unknown"><summary>${unknown.length} enheter vi inte känner igen än ▸</summary>
        <div class="note">${unknown.map(device => esc([device.name, device.maker, device.model].filter(Boolean).join(" · "))).join("<br>")}</div>
        ${unknown.map(cardHtml).join("")}</details>` : "");
  box.innerHTML = `
    ${d.demo ? `<div class="note"><b>Demohus.</b> Exempeldata, inget i ditt riktiga hus rörs.</div>` : ""}
    ${knownText ? `<div class="note">Det här vet vi redan från Home Assistant, så guiden frågar det inte: <b>${esc(knownText)}</b></div>` : ""}
    ${priceAreaSuggestionHtml(known.price_area_suggestion)}
    ${sourceRows ? `<div class="hs-sources">${sourceRows}</div>` : ""}
    ${d.docker_bridge ? `<div class="hs-warn"><b>${esc(d.docker_bridge.why)}</b><div class="note">${esc(d.docker_bridge.action)}</div>
      ${d.docker_bridge.compose ? `<pre data-noi18n style="white-space:pre-wrap;overflow-wrap:anywhere;margin-top:6px">${esc(d.docker_bridge.compose)}</pre>` : ""}</div>` : ""}
    ${pre}
    ${panel ? `<div style="margin-top:10px"><b>Redan valt i energipanelen</b>${panel}</div>` : ""}
    ${(d.gap_proposals || []).map(autoFoundCard).join("")}
    ${cards || `<div class="note">Inga enheter hittades ännu. Det betyder inte att de saknas: kontrollera förkontrollen ovan och sök igen.</div>`
      + (!d.demo && window._ewUpdateStatus && window._ewUpdateStatus.outdated && window._ewUpdateStatus.latest && window._ewUpdateStatus.banner_due !== false
        ? `<div class="note" style="margin-top:8px">⬆️ <span>Uppdatera först — en fix kan redan finnas. Du kör en äldre version, och sökningen kan hitta mer efter uppdateringen. Du kan fortsätta här ändå.</span></div>` : "")}`;
  bindAutoFoundCards(box);
  const hsApproveWithMode = async (mode, btn) => {
    btn.disabled = true;
    const rows = recommended.map(device => ({
      id: device.id, owner: (device.recommendation || {}).owner,
      sources: (device.paths || []).map(x => x.source),
      kind: device.kind, name: device.name }));
    try {
      const r = await postJSON("api/home-search/approve-all",
        { devices: rows, mode });
      _homeSearch._approved = true;
      _homeSearch._notSaved = r.not_saved || [];
      _homeSearch._onboardingMissing = r.onboarding_missing || [];
      _homeSearch._approveWhy = r.why || "";
      _homeSearch._activation = r.activation || null;
      toast(r.why || I18N.tr("Godkänt"));
      renderHomeSearch(_homeSearch);
      mountOnboardingCard();
    } catch (e) {
      btn.disabled = false;
      const err = box.querySelector("#hsapproveerr");
      if (err) err.textContent = userErr(e);
      toast(userErr(e));
    }
  };
  const approveBtn = box.querySelector("#hsapproveall");
  if (approveBtn) approveBtn.onclick = () => hsApproveWithMode("active", approveBtn);
  const hsShadowBtn = box.querySelector("#hsapproveshadow");
  if (hsShadowBtn) hsShadowBtn.onclick = () => hsApproveWithMode("shadow", hsShadowBtn);
  const undoBtn = box.querySelector("#hsapproveundo");
  if (undoBtn) undoBtn.onclick = async () => {
    try {
      const r = await postJSON("api/home-search/restore", {});
      _homeSearch._approved = false; _homeSearch._notSaved = [];
      toast(r.why || "Återställt");
      renderHomeSearch(_homeSearch);
    } catch (e) { toast(userErr(e)); }
  };
  box.querySelectorAll(".hs-confirm").forEach(btn => {
    btn.onclick = async () => {
      const device = (_homeSearch.devices || []).find(x => x.id === btn.dataset.id);
      const picked = box.querySelector(`input[name="hs-${btn.dataset.id}"]:checked`);
      // En enda väg har ingen radioknapp: den vägen är ägaren.
      const owner = picked ? picked.value
        : ((device && device.recommendation && device.recommendation.owner)
           || btn.dataset.sources.split(",")[0]);
      btn.disabled = true;
      try {
        const r = await postJSON("api/home-search/owner", {
          device_id: btn.dataset.id, owner,
          sources: btn.dataset.sources.split(","),
          kind: btn.dataset.kind, name: btn.dataset.name });
        toast(r.why || "Sparat");
        _homeSearch._saved = _homeSearch._saved || {};
        _homeSearch._saved[btn.dataset.id] = true;
        renderHomeSearch(_homeSearch);
      } catch (e) {
        btn.disabled = false;
        const err = btn.parentElement.querySelector(".hs-confirm-err");
        if (err) err.textContent = userErr(e);
        toast(userErr(e));
      }
    };
  });
  box.querySelectorAll(".hs-ftw-use").forEach(btn => {
    btn.onclick = (ev) => {
      ev.preventDefault();
      const device = (_homeSearch.devices || []).find(x => x.id === btn.dataset.id);
      const path = device && (device.paths || []).find(p => p.source === "ftw" && p.ftw);
      if (!path) return;
      _ftwProposal = path.ftw;
      toast("Skannar Home Assistant så förslaget kan fyllas i formuläret...");
      const scan = document.getElementById("scanbtn");
      if (scan) scan.click();
    };
  });
  box.querySelectorAll(".hs-path input").forEach(radio => {
    radio.onchange = () => {
      const device = (_homeSearch.devices || []).find(x => x.id === radio.name.slice(3));
      if (device) {
        _homeSearch._approved = false;
        device.recommendation.owner = radio.value;
        device.recommendation.reserve = device.paths.map(p => p.source).filter(s => s !== radio.value);
        renderHomeSearch(_homeSearch);
      }
    };
  });
}

// #163/#168: skanningens resultat sparas på servern (api/discover/last) och visas igen när man kommer tillbaka.
// #173: det man valt i guiden (vilka bilar/enheter som är ikryssade, bilarnas namn och batteristorlek) sparas när man
// sparar och fylls i igen när skanningen visas - förut stod guidens förval där (alla ikryssade, gissade namn).
// Nyckeln är enhetens egen entitet/namn, så valen hittar rätt även efter en ny skanning i annan ordning.
const _carKey = (c) => c.soc_entity || c.device_name || "";
function wizardForm() {
  const d = _discovered || {}, f = { cars: {}, chargers: {}, picks: {}, heaters: {} };
  (d.cars || []).forEach((c, i) => {
    const on = document.querySelector(`.car-pick[data-i="${i}"]`), id = document.querySelector(`.car-id[data-i="${i}"]`), kwh = document.querySelector(`.car-kwh[data-i="${i}"]`), soc = document.querySelector(`.car-soc[data-i="${i}"]`);
    if (on) f.cars[_carKey(c)] = { on: on.checked, id: id ? id.value : "", kwh: kwh ? kwh.value : "", soc: soc ? soc.value : "" };
  });
  (d.chargers || []).forEach((c, i) => { const cb = document.querySelector(`.charger-pick[data-i="${i}"]`); if (cb) f.chargers[c.device_name || i] = cb.checked; });
  (d.radiators || []).forEach((r, i) => {
    const on = document.querySelector(`.heat-pick[data-i="${i}"]`);
    if (!on) return;
    const v = (cls) => { const e = document.querySelector(`.${cls}[data-i="${i}"]`); return e ? e.value : ""; };
    f.heaters[r.entity] = { on: on.checked, min: v("heat-min"), max: v("heat-max"), kind: v("heat-kind"),
      room: v("heat-room"), rated: v("heat-rated"), mFrom: v("heat-mfrom"), mTo: v("heat-mto"),
      eFrom: v("heat-efrom"), eTo: v("heat-eto") };
  });
  document.querySelectorAll(".pick").forEach((cb) => { f.picks[cb.dataset.cat] = cb.checked; });
  // Elmätarvalen, generisk styrning och direkt anslutning till växelriktare (samma fel som bilarna)
  f.selects = {}; ["pm_main", "pm_export", "pm_second", "hp_compressor"].forEach((id) => { const e = document.getElementById(id); if (e) f.selects[id] = e.value; });
  f.generic = {}; document.querySelectorAll(".generic-pick").forEach((cb) => { f.generic[cb.dataset.key] = cb.checked; });
  const v = (id) => { const e = document.getElementById(id); return !e ? undefined : e.type === "checkbox" ? e.checked : e.value; };
  f.ftw = { drv: v("ftw_drv"), host: v("ftw_host"), port: v("ftw_port"), unit: v("ftw_unit"), bat: v("ftw_bat"), sol: v("ftw_sol") };
  return f;
}
let _pendingFtw = null;
let _ftwProposal = null;
function mountFtwSuggestion(hint) {
  // Knappen fyller i drivrutinen (och IP/port/enhets-id när auto-upptäckten
  // provkört den). Den kryssar inte i styrning: den är overifierad och ska
  // vara ett eget val.
  hint = _ftwProposal || hint;
  const s = document.getElementById("ftw_drv");
  if (!hint || !/^[a-z0-9_-]{1,40}$/.test(String(hint.driver || "")) || !s || s.value) return;
  if (![...s.options].some((o) => o.value === hint.driver) || document.getElementById("ftw_use")) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.id = "ftw_use";
  btn.className = "icobtn";
  btn.style.marginTop = "8px";
  btn.textContent = hint.host
    ? `Använd förslaget: ${hint.driver} på ${hint.host}:${hint.port || 502}`
    : "Välj " + hint.driver;
  btn.addEventListener("click", () => {
    s.value = hint.driver;
    if (typeof s.onchange === "function") s.onchange();
    const set = (id, val) => { const e = document.getElementById(id); if (e && val != null && val !== "") e.value = val; };
    set("ftw_host", hint.host); set("ftw_port", hint.port); set("ftw_unit", hint.unit_id);
    if (hint.battery != null) document.getElementById("ftw_bat").checked = !!hint.battery;
    if (hint.solar != null) document.getElementById("ftw_sol").checked = !!hint.solar;
    const ctl = document.getElementById("ftw_ctl");
    if (ctl) ctl.checked = false;
    _ftwProposal = null;
    btn.remove();
    toast("Förslaget ifyllt. Styrning är av — spara och börja i skuggläge.");
  });
  s.insertAdjacentElement("afterend", btn);
  if (_ftwProposal) btn.scrollIntoView({ behavior: "smooth", block: "center" });
}
function applyFtwForm() {
  const f = _pendingFtw, s = document.getElementById("ftw_drv");
  if (!f || !s || !f.drv || ![...s.options].some((o) => o.value === f.drv)) return;
  s.value = f.drv;
  const set = (id, val) => { const e = document.getElementById(id); if (!e || val === undefined) return; if (e.type === "checkbox") e.checked = !!val; else e.value = val; };
  set("ftw_host", f.host); set("ftw_port", f.port); set("ftw_unit", f.unit); set("ftw_bat", f.bat); set("ftw_sol", f.sol);
  _pendingFtw = null;
}
function applyWizardForm(f) {
  if (!f || !_discovered) return;
  (_discovered.cars || []).forEach((c, i) => {
    const s = (f.cars || {})[_carKey(c)]; if (!s) return;
    const on = document.querySelector(`.car-pick[data-i="${i}"]`), id = document.querySelector(`.car-id[data-i="${i}"]`), kwh = document.querySelector(`.car-kwh[data-i="${i}"]`), soc = document.querySelector(`.car-soc[data-i="${i}"]`);
    if (on) on.checked = !!s.on; if (id && s.id) id.value = s.id; if (kwh && s.kwh) kwh.value = s.kwh;
    if (soc && s.soc && [...soc.options].some((o) => o.value === s.soc)) soc.value = s.soc;
  });
  (_discovered.chargers || []).forEach((c, i) => { const v = (f.chargers || {})[c.device_name || i]; const cb = document.querySelector(`.charger-pick[data-i="${i}"]`); if (cb && v != null) cb.checked = !!v; });
  (_discovered.radiators || []).forEach((r, i) => {
    const s = (f.heaters || {})[r.entity]; if (!s) return;
    const on = document.querySelector(`.heat-pick[data-i="${i}"]`);
    if (on) on.checked = !!s.on;
    [["heat-min", s.min], ["heat-max", s.max], ["heat-kind", s.kind], ["heat-room", s.room],
     ["heat-rated", s.rated], ["heat-mfrom", s.mFrom], ["heat-mto", s.mTo],
     ["heat-efrom", s.eFrom], ["heat-eto", s.eTo]].forEach(([cls, val]) => {
      const e = document.querySelector(`.${cls}[data-i="${i}"]`); if (e && val) e.value = val;
    });
  });
  document.querySelectorAll(".pick").forEach((cb) => { const v = (f.picks || {})[cb.dataset.cat]; if (v != null) cb.checked = !!v; });
  Object.entries(f.selects || {}).forEach(([id, val]) => { const e = document.getElementById(id); if (e && [...e.options].some((o) => o.value === val)) e.value = val; });
  document.querySelectorAll(".generic-pick").forEach((cb) => { const v = (f.generic || {})[cb.dataset.key]; if (v != null && cb.checked !== !!v) { cb.checked = !!v; cb.onchange && cb.onchange(); } });
  _pendingFtw = f.ftw || null; applyFtwForm();
}

const HP_ROLES = [
  ["indoor_temp", "Innetemperatur (BT50)", "temperature"],
  ["outdoor_temp", "Utetemperatur (BT1)", "temperature"],
  ["forward_temp", "Framledning (BT2)", "temperature"],
  ["return_temp", "Retur (BT3)", "temperature"],
  ["water_temp", "Varmvatten, huvudgivare (valfri om BT7/BT6/BT5 väljs)", "temperature"],
  ["water_temp_top", "Varmvatten topp (BT7, valfri)", "temperature"],
  ["water_temp_mid", "Varmvatten laddning (BT6, valfri)", "temperature"],
  ["water_temp_start", "Varmvatten startgivare (BT5, valfri)", "temperature"],
  ["water_start", "Varmvatten start Normal (47044, valfri)", "number"],
  ["water_stop", "Varmvatten stopp Normal (47048, valfri)", "number"],
  ["water_start_economy", "Varmvatten start Economy (47045, valfri)", "number"],
  ["water_stop_economy", "Varmvatten stopp Economy (47049, valfri)", "number"],
  ["water_start_luxury", "Varmvatten start Luxury (47043, valfri)", "number"],
  ["water_stop_luxury", "Varmvatten stopp Luxury (47047, valfri)", "number"],
  ["water_comfort_mode", "Varmvatten komfortläge (47041, valfri, läses bara)", "select"],
  ["compressor", "Kompressor, frekvens eller status", "compressor"],
  ["curve_offset", "Kurvförskjutning (47011)", "number"],
  ["power_w", "Pumpens elmätare (valfri)", "power"],
];
// #945: hjälplänk till varmvatten/givare (sv/en; tjeckiska sidan finns inte än).
function hotWaterHelpUrl() {
  return (typeof window !== "undefined" && window.I18N && I18N.lang === "en")
    ? "https://murre87.github.io/energywizard/en/kunskapsbank/controlling-a-heat-pump-by-price.html"
    : "https://murre87.github.io/energywizard/kunskapsbank/styra-varmepump-efter-elpris.html";
}
function hpRoleOptions(d, kind, selected) {
  const pool = kind === "compressor" ? (d.compressor_sensors || [])
    : kind === "power" ? (d.power_sensors || [])
    : ((d.heat_pump_candidates || {})[kind] || []);
  const options = [...pool];
  if (selected && !options.some(e => e.entity === selected)) options.push({ entity: selected, name: selected });
  return `<option value="">– ingen –</option>` + options.map(e =>
    `<option value="${esc(e.entity)}"${e.entity === selected ? " selected" : ""}>${esc(e.name)} · ${esc(e.entity)}${e.state != null ? " · " + esc(e.state) : ""}</option>`).join("");
}
function compressorPicker(d) {
  if (!d.heat_pump || d.heat_pump.driver !== "ha_entities") return "";
  const ents = d.heat_pump.entities || {};
  const rows = HP_ROLES.map(([role, label, kind]) => `
    <label style="display:block;margin-top:8px"><span>${label}</span>
      <select class="hp-role" data-role="${role}"${role === "compressor" ? ' id="hp_compressor"' : ""} style="width:100%">${hpRoleOptions(d, kind, ents[role] || "")}</select></label>`).join("");
  return `<div style="margin-top:10px">
    <div style="font-weight:700"><span>NIBE via Home Assistant (givare och varmvatten)</span></div>
    <div class="note"><span>Förifyllt från pumpens givarkoder. Sök och rätta vid behov - inget är hårdkodat. Varmvattengivarna BT7 (topp), BT6 (laddning) och BT5 (startgivare) väljs var för sig nedan; BT5 är en temperaturgivare, inte startbörvärdet. Start/stopp är egna number-entiteter per komfortläge - välj dem för varmvattenstyrning och laddnivå (samma värden till alla valda komfortlägen; periodisk höjning rörs aldrig). Styrningen går via kurvförskjutningen och börjar i skuggläge: aktiv styrning kräver din bekräftelse i Inställningar.</span> <a href="${hotWaterHelpUrl()}" target="_blank" rel="noopener"><span>Hjälp: varmvatten och givare</span></a></div>
    <label style="display:block;margin-top:8px"><span>Sök entitet</span>
      <input type="search" id="hp_search" style="width:100%" placeholder="BT5, BT6, BT7, 30009, 47044, frekvens…"></label>
    ${rows}</div>`;
}
function wireHeatPumpPicker() {
  const search = document.getElementById("hp_search");
  if (!search) return;
  search.oninput = () => {
    const q = search.value.trim().toLowerCase();
    document.querySelectorAll(".hp-role option").forEach(o => {
      o.hidden = !!q && o.value && !o.textContent.toLowerCase().includes(q);
    });
  };
}
function selectedHeatPump(item) {
  if (!item || item.driver !== "ha_entities") return item;
  const entities = { ...(item.entities || {}) };
  document.querySelectorAll(".hp-role").forEach(sel => {
    if (sel.value) entities[sel.dataset.role] = sel.value; else delete entities[sel.dataset.role];
  });
  return { ...item, entities };
}
// #888: aggregerad effektsensor får aldrig tyst ersätta Pulse-förslaget och
// ta bort current_l1-l3. Statusen kommer från discovery, med härledning som
// reserv för äldre sparade skanningar.
function meterPhaseStatus(d) {
  const pm = (d || {}).power_meter || {};
  const ents = pm.entities || {};
  const current = [1, 2, 3].map(ph => ents[`current_l${ph}`]).filter(Boolean);
  const st = (d || {}).meter_phase_status || {};
  return {
    pulseDetected: st.pulse_detected ?? (pm.driver === "tibber_pulse"
      || ((d || {}).grid_meters || []).some(g => g.kind === "pulse")),
    phaseDataFound: st.phase_data_found ?? current.length === 3,
    currentEntities: st.current_entities || current,
    missingCurrentPhases: st.missing_current_phases
      || [1, 2, 3].filter(ph => !ents[`current_l${ph}`]),
  };
}
function meterOverrideConflict(d, meterChecked, aggregateEntity) {
  const ents = ((d || {}).power_meter || {}).entities || {};
  return !!(meterChecked && aggregateEntity
    && [1, 2, 3].every(ph => ents[`current_l${ph}`]));
}
const METER_PHASE_WARNING = "Stopp: den valda effektsensorn skulle ersätta elmätarförslaget och ta bort strömmen per fas (L1–L3) från säkringsskyddet. Välj Förslaget ovan, eller kryssa ur elmätarförslaget först om du verkligen vill byta elmätare.";
const METER_WRONG_WARNING = "Stopp: den valda huvudmätaren är fel sorts givare (Max/Min/Genomsnittlig effekt eller Elproduktion visar inte effekten just nu). Välj Förslaget ovan eller sensorn som heter bara Effekt, märkt Rekommenderad.";
function paintMeterPhaseWarning() {
  const box = document.getElementById("pm_phase_warning");
  if (!box) return false;
  const checked = document.querySelector('.pick[data-cat="Elmätare"]')?.checked;
  const aggregate = document.getElementById("pm_main")?.value || "";
  const conflict = meterOverrideConflict(_discovered, checked, aggregate);
  const wrong = !!aggregate && /max|peak|topp|min[ _-]?effekt|min[ _-]?power|minimum|lägsta|genomsnitt|average|medel|snitt|elproduktion|produktion|production|export/i.test(aggregate);
  const text = wrong ? METER_WRONG_WARNING : conflict ? METER_PHASE_WARNING : "";
  if (text) {
    box.hidden = false;
    box.textContent = window.I18N ? I18N.tr(text) : text;
    return true;
  }
  // Växelriktar-/laddboxmätare varnas men stoppas inte (installationsguide A):
  // den kan vara det enda som finns, men Pulse/P1 är alltid bättre.
  const ranked = ((_discovered || {}).install_guide || {}).meters || [];
  const chosen = ranked.find((m) => m.entity === aggregate);
  const warn = chosen && chosen.verdict === "warn" ? chosen.reason : "";
  box.hidden = !warn;
  box.textContent = warn ? (window.I18N ? I18N.tr(warn) : warn) : "";
  return false;
}
// Installationsguide A (Emils val): checklista till vänster, en fråga per
// skärm, förslaget förvalt med en mening om varför. Guiden frågar aldrig
// det Home Assistant redan vet (ort/koordinater, land, elområde) och minns
// var man var - läget sparas på servern och på enheten, så den går att
// lämna och återuppta. Korten från skanningen flyttas in i stegen; valen
// sparas som förut med Spara och starta i sista steget. #974/#975.
const GUIDE_STEPS = [
  { id: "plats", title: "Ort", question: "Stämmer orten?", help: "place" },
  { id: "varme", title: "Värme", question: "Hur värms huset?", help: "heat_pump" },
  { id: "huvudmatare", title: "Huvudmätare", question: "Vilken mätare sitter på inkommande el?", help: "main_meter" },
  { id: "sol_batteri", title: "Sol och batteri", question: "Har huset solceller, batteri eller spa?", help: "solar" },
  { id: "bil_laddare", title: "Bil och laddare", question: "Vilken bil och laddare ska planeras?", help: "cars" },
  { id: "elpris_klart", title: "Elpris och klart", question: "Stämmer elpriset?", help: "price" },
];

function guidePlaceCard(d) {
  const known = ((d || {}).install_guide || {}).known || {};
  let body;
  if (known.place_known) {
    const place = known.place_name || "";
    body = `<div class="guide-known">
      ${place ? `<div class="guide-known-place" data-noi18n>${esc(place)}</div>` : ""}
      <div class="note"><span>Koordinater från Home Assistant</span>: <span data-noi18n>${esc(known.latitude)}, ${esc(known.longitude)}</span></div>
      ${known.price_area ? `<div class="note"><span>Elområde</span>: <span data-noi18n>${esc(known.price_area)}</span>${known.country ? ` · <span data-noi18n>${esc(known.country)}</span>` : ""}</div>` : priceAreaSuggestionHtml(known.price_area_suggestion)}
      <div class="note" style="margin-top:6px"><span>Det här vet vi redan från Home Assistant, så guiden frågar det inte. Stämmer orten inte rättar du hemzonen i Home Assistant och skannar igen.</span></div>
    </div>`;
  } else {
    body = `<div class="note"><span>Home Assistant har ingen hemzon satt, så orten är okänd. Sätt hemzonen i Home Assistant (Inställningar, Områden och zoner) och skanna igen - då fylls ort, koordinater och elområde i automatiskt. Du kan gå vidare ändå, men solprognosen blir sämre.</span></div>`;
  }
  return `<div class="card" data-guide-step="plats" style="margin-bottom:16px"><h2>📍 <span>Ort</span>${helpBtn("place")}</h2>${body}</div>`;
}

function guideMeterProposal(d) {
  const guide = (d || {}).install_guide || {};
  const rec = guide.recommended_meter;
  const warns = (guide.meters || []).filter((m) => m.verdict === "warn").slice(0, 2);
  let html = "";
  if (rec) {
    html += `<div class="meterproposal guide-proposal">
      <span class="tag">Förvalt förslag</span> <b data-noi18n>${esc(rec.name)}</b>
      <div class="note" style="margin-top:4px"><span data-noi18n>${esc(rec.entity)}</span>${rec.state != null ? ` · <span data-noi18n>${esc(rec.state)} ${esc(rec.unit || "")}</span>` : ""}</div>
      <div class="note" style="margin-top:4px"><span>${esc(rec.why)}</span> <span>Detta kan du ändra senare.</span></div>
    </div>`;
  } else if ((guide.meters || []).length) {
    html += `<div class="note" style="margin-top:8px"><span>Ingen mätare kunde pekas ut säkert, så inget är förvalt. Välj mätaren på inkommande el - en Tibber Pulse eller P1-mätare är bäst.</span></div>`;
  }
  warns.forEach((m) => {
    html += `<div class="guide-warn" role="note">⚠ <b data-noi18n>${esc(m.name)}</b>
      <div class="note"><span>${esc(m.reason)}</span></div></div>`;
  });
  return html;
}

function mountInstallGuide(d) {
  const results = document.getElementById("discoverResults");
  if (!results || results.querySelector(".guide")) return;
  const guide = (d || {}).install_guide || {};
  const saved = guide.progress || {};
  let step = Number.isInteger(saved.step) ? saved.step : 0;
  let done = new Set(saved.done || []);
  try {
    const local = JSON.parse(localStorage.getItem("ew_install_guide") || "null");
    if (local && Number.isInteger(local.step) && !(saved.done || []).length) {
      step = local.step; done = new Set(local.done || []);
    }
  } catch (e) { /* serverns läge gäller */ }
  step = Math.max(0, Math.min(step, GUIDE_STEPS.length - 1));

  const shell = document.createElement("div");
  shell.className = "guide";
  shell.innerHTML = `
    <aside class="guide-check" aria-label="Installationsguide">
      <div class="guide-check-title"><span>Installationsguide</span>${helpBtn("discovery")}</div>
      <ol class="guide-list">${GUIDE_STEPS.map((st, i) => `
        <li><button type="button" class="guide-item" data-guide-go="${i}">
          <span class="guide-box" aria-hidden="true"></span>
          <span class="guide-item-text"><span>${esc(st.title)}</span>
          <span class="guide-item-sub note"><span>Steg</span> ${i + 1} <span>av</span> ${GUIDE_STEPS.length}</span></span>
        </button></li>`).join("")}
      </ol>
      <div class="note guide-resume"><span>Guiden minns var du var. Du kan lämna den och fortsätta senare.</span></div>
    </aside>
    <div class="guide-main">${GUIDE_STEPS.map((st, i) => `
      <section class="guide-panel" data-guide-panel="${st.id}" ${i === step ? "" : "hidden"}>
        <div class="note"><span>Steg</span> ${i + 1} <span>av</span> ${GUIDE_STEPS.length}</div>
        <h2 class="guide-question"><span>${esc(st.question)}</span>${helpBtn(st.help)}</h2>
        <div class="guide-slot"></div>
        <div class="guide-why note" role="status" hidden></div>
        <div class="guide-nav">
          <button type="button" class="icobtn" data-guide-back ${i === 0 ? "hidden" : ""}><span>Tillbaka</span></button>
          <button type="button" class="icobtn guide-dontknow" data-guide-dontknow><span>Jag vet inte – hjälp mig välja</span></button>
          ${i < GUIDE_STEPS.length - 1
            ? `<button type="button" class="icobtn guide-next" data-guide-next><span>Stämmer – nästa</span></button>`
            : `<span class="note"><span>Spara och starta när allt stämmer. Allt går att ändra senare under Inställningar.</span></span>`}
        </div>
      </section>`).join("")}
    </div>`;
  const cards = [...results.querySelectorAll("[data-guide-step]")];
  results.appendChild(shell);
  cards.forEach((card) => {
    const slot = shell.querySelector(`[data-guide-panel="${card.dataset.guideStep}"] .guide-slot`);
    if (slot) slot.appendChild(card);
  });
  // Förslaget med varför överst i mätarsteget (steg 3 av 6).
  const meterSlot = shell.querySelector('[data-guide-panel="huvudmatare"] .guide-slot');
  if (meterSlot) meterSlot.insertAdjacentHTML("afterbegin", guideMeterProposal(d));
  // #1020: sista steget pekar vidare till QR-parning och aviseringar.
  // Det går lika bra senare - guiden behöver aldrig köras igen för det.
  const lastSlot = shell.querySelector('[data-guide-panel="elpris_klart"] .guide-slot');
  if (lastSlot && !lastSlot.querySelector(".guide-next-steps")) {
    lastSlot.insertAdjacentHTML("beforeend", `<div class="card guide-next-steps" style="margin-bottom:16px">
      <div class="note" style="line-height:1.5"><span>När allt är sparat: para telefonen med QR-kod under fliken App och välj aviseringar under Aviseringar. Det går lika bra senare.</span></div>
      <button type="button" class="icobtn" id="guideappopen" style="margin-top:10px"><span>Öppna fliken App</span></button>
    </div>`);
    const appBtn = lastSlot.querySelector("#guideappopen");
    if (appBtn) appBtn.onclick = () => openPage("app");
  }
  // Förvalt: rekommenderad mätare vald om ingen nätmätare redan föreslagits.
  const rec = guide.recommended_meter;
  const pmMain = document.getElementById("pm_main");
  if (rec && pmMain && !d.power_meter && !pmMain.value) pmMain.value = rec.entity;

  const paint = () => {
    shell.querySelectorAll(".guide-panel").forEach((panel, i) => { panel.hidden = i !== step; });
    shell.querySelectorAll(".guide-item").forEach((item, i) => {
      const st = GUIDE_STEPS[i];
      item.classList.toggle("on", i === step);
      item.classList.toggle("done", done.has(st.id));
      item.querySelector(".guide-box").textContent = done.has(st.id) ? "✓" : String(i + 1);
      if (i === step) item.setAttribute("aria-current", "step"); else item.removeAttribute("aria-current");
    });
  };
  const save = () => {
    const progress = { step, done: GUIDE_STEPS.filter((st) => done.has(st.id)).map((st) => st.id) };
    try { localStorage.setItem("ew_install_guide", JSON.stringify(progress)); } catch (e) {}
    postJSON("api/install-guide/progress", progress).catch(() => { why("Guidens läge kunde inte sparas på servern just nu - det sparas på den här enheten och valen i stegen påverkas inte."); });
  };
  const go = (next, markDone) => {
    if (markDone) done.add(GUIDE_STEPS[step].id);
    step = Math.max(0, Math.min(next, GUIDE_STEPS.length - 1));
    paint(); save();
    shell.querySelector(".guide-question")?.scrollIntoView({ block: "nearest" });
  };
  const why = (text) => {
    const box = shell.querySelectorAll(".guide-why")[step];
    if (box) { box.hidden = false; box.textContent = window.I18N ? I18N.tr(text) : text; }
  };
  const check = (selector) => document.querySelectorAll(selector).forEach((cb) => { cb.checked = true; });

  shell.querySelectorAll("[data-guide-go]").forEach((btn) =>
    btn.addEventListener("click", () => go(Number(btn.dataset.guideGo), false)));
  shell.querySelectorAll("[data-guide-back]").forEach((btn) =>
    btn.addEventListener("click", () => go(step - 1, false)));
  shell.querySelectorAll("[data-guide-next]").forEach((btn) =>
    btn.addEventListener("click", () => go(step + 1, true)));
  shell.querySelectorAll("[data-guide-dontknow]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const id = GUIDE_STEPS[step].id;
      // Punkt 14: "Jag vet inte" markerar bara klart när ett val faktiskt
      // gjordes. Annars står steget kvar som ovaltt i checklistan.
      let chose = false;
      if (id === "plats") {
        chose = !!(((d.install_guide || {}).known || {}).place_known);
        why(chose ? "Orten hämtas från Home Assistant, så det finns inget att välja här. Gå vidare när orten stämmer."
          : "Orten är okänd än, så steget markeras inte klart. Sätt hemzonen i Home Assistant och skanna igen, eller gå vidare ändå med Stämmer – nästa.");
      } else if (id === "varme") {
        chose = !!d.heat_pump;
        check('.pick[data-cat="Värmepump"]');
        why(d.heat_pump ? "Värmepumpen från skanningen är vald. Styrningen börjar alltid i skuggläge, så inget ändras i huset förrän du slår på skarp styrning."
          : "Ingen värmepump hittades i Home Assistant. Det är normalt om pumpen pratar direkt via Modbus - gå vidare och lägg till den senare.");
      } else if (id === "huvudmatare") {
        chose = !!(d.power_meter || rec);
        if (d.power_meter) {
          check('.pick[data-cat="Elmätare"]');
          if (pmMain) pmMain.value = "";
          why("Mätaren på inkommande el är vald. Den visar hela husets effekt just nu, vilket säkringsskyddet behöver.");
        } else if (rec && pmMain) {
          pmMain.value = rec.entity;
          pmMain.dispatchEvent(new Event("change"));
          why(rec.why);
        } else {
          why("Ingen säker mätare hittades. Välj mätaren på inkommande el i listan, eller gå vidare och lägg till en Tibber Pulse eller P1-mätare senare - utan den ser säkringsskyddet inte husets last.");
        }
      } else if (id === "sol_batteri") {
        chose = !!(d.solar || d.spa || d.battery);
        check('.pick[data-cat="Solceller"], .pick[data-cat="Spabad"], .pick[data-cat="Husbatteri"]');
        why("Det som hittades i Home Assistant är valt. En riktig givare går alltid före en prognos - prognoser väljs aldrig som mätare.");
      } else if (id === "bil_laddare") {
        chose = !!((d.cars || []).length || (d.chargers || []).length);
        check(".car-pick, .charger-pick");
        why("Bil och laddare från skanningen är valda. Kontrollera batteristorleken i kWh - den gissas aldrig.");
      } else {
        const known = ((d.install_guide || {}).known || {});
        chose = !!(known.price_area || known.country);
        why(chose ? "Land och elområde hämtas automatiskt, så det finns inget att välja här. Moms och avgifter ställer du in senare under Elpris och avgifter."
          : "Landet är inte känt än, så steget markeras inte klart och Sverige antas inte. Välj land och priskälla i steget, eller gå vidare ändå med Stämmer – nästa.");
      }
      if (chose) done.add(id); else done.delete(id);
      paint(); save();
    }));
  // Punkt 2: systemet har redan hittat utrustningen och kryssen ar
  // forvalda - visa fynden med verkliga namn/varde overst och lat
  // ett tryck spara allt, i stallet for sex fragor fore sparknappen
  // i sista steget. Stegen finns kvar for den som vill kontrollera
  // sjalv. Sparandet gar samma vag som forut (generateConfig):
  // en agare per enhet, skugglage tills verifieringen ar gron.
  const proposal = guide.proposal || { rows: [] };
  if ((proposal.rows || []).length) {
    const box = document.createElement("div");
    box.className = "card guide-proposal-all";
    box.style.marginBottom = "16px";
    box.innerHTML = `
      <div style="font-size:1.1rem;font-weight:700">🏠 <span>${esc(I18N.tr("Vi hittade"))}</span></div>
      ${proposal.rows.map((r) => `<div class="note" style="margin-top:4px">✓ <span>${esc(I18N.tr(r.kind))}</span>: <b data-noi18n>${esc(r.name)}</b>${r.detail ? ` · <span data-noi18n>${esc(r.detail)}</span>` : ""}</div>`).join("")}
      <div class="note" style="margin-top:8px"><span>Ett tryck sparar allt hittat — stegen nedan är för den som vill kontrollera själv. Styrningen börjar i skuggläge och blir skarp först när verifieringen är grön.</span></div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">
        <button type="button" class="icobtn" id="guide-save-all" style="font-weight:700"><span>Spara och starta</span></button>
        <button type="button" class="icobtn" id="guide-check-self"><span>Visa varje enhet och välj själv</span></button>
      </div>`;
    shell.querySelector(".guide-main").prepend(box);
    box.querySelector("#guide-check-self").onclick = () => {
      shell.querySelector(".guide-list")?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    box.querySelector("#guide-save-all").onclick = async (ev) => {
      const needs = proposal.rows.find((r) => r.needs_input);
      if (needs) {
        // Bilens batteristorlek gissas aldrig: ett tryck pekar till
        // bilsteget med exakt vad som saknas, sedan sparar samma
        // knapp allt.
        go(GUIDE_STEPS.findIndex((st) => st.id === needs.step), false);
        why("Fyll i bilens batteristorlek i kWh först (t.ex. 11,26 för en Kia Optima SW PHEV) — EnergyWizard gissar inte 60 kWh.");
        return;
      }
      go(GUIDE_STEPS.length - 1, false);
      const saveBtn = document.getElementById("savebtn");
      if (saveBtn && saveBtn.style.display !== "none") {
        ev.currentTarget.disabled = true;
        await generateConfig(true);
        ev.currentTarget.disabled = false;
      }
      // Inte skrivbar installation: sista steget visar
      // nedladdningsknappen i stallet - knappen lovar aldrig ett
      // sparande som inte kan ske.
    };
  }
  paint();
}

// #983 + Pavan/Zeekr: förifyll skanningsbilarna från house_config så
// skanningen aldrig föreslår generisk 60 kWh över en konfigurerad bil.
// En manuell bil saknar sensor per definition: hittar skanningen samma
// bil i Home Assistant ska sensorn stå kvar att spara (uppgradering),
// inte raderas. Skyddet som raderar gäller konfigurerade HA-bilar
// utan sensor (odlans Kia med död SOC-sensor).
function applyConfiguredCars(cars, rows) {
  const used = new Set();
  const match = (c, r) => {
    used.add(r.id);
    c.configured_id = r.id; c.configured_kwh = r.battery_kwh;
    if (r.plugged_in) c.plugged_in_entity = r.plugged_in;
    if (r.manual || r.driver === "manual") {
      c.configured_manual = true;   // skanningens sensor behålls
    } else if (!r.soc) { c.soc_candidates = []; c.soc_entity = null; }
    else c.soc_entity = r.soc;
  };
  (cars || []).forEach((c) => {
    // Befintlig bil känns igen på gemensam givare, eller 1-mot-1 (#983).
    const r = (rows || []).find((row) => !used.has(row.id) && [row.soc, row.plugged_in, row.climate].some(
      (e) => e && (e === c.soc_entity || e === c.plugged_in_entity || e === c.climate_entity)));
    if (r) match(c, r);
  });
  const restCars = (cars || []).filter((c) => !c.configured_id);
  const restRows = (rows || []).filter((row) => !used.has(row.id));
  if (restCars.length === 1 && restRows.length === 1) match(restCars[0], restRows[0]);
  else if (restCars.length === 1 && restCars[0].soc_entity) {
    const manuals = restRows.filter((row) => row.manual || row.driver === "manual");
    if (manuals.length === 1) match(restCars[0], manuals[0]);
  }
}

async function runDiscovery(ev, cached) {
  const results = document.getElementById("discoverResults");
  let d = cached ? cached.d : null;
  if (!d) {
    results.innerHTML = `<div class="placeholder">Skannar... (kan ta en liten stund)</div>`;
    try { d = await api("api/discover", { method: "POST" }); } catch (e) { results.innerHTML = `<div class="placeholder">${esc(userErr(e))}</div>`; return; }
    if (!d.ok) { results.innerHTML = `<div class="placeholder">${esc(d.error)}</div>`; return; }
  }
  _discovered = d;
  // #983: skanningen får aldrig föreslå generisk 60 kWh-bil över en redan
  // konfigurerad bil — förifyll id/batteri/kabel från house_config.
  try {
    const conf = await api("api/house-config/cars");
    applyConfiguredCars(d.cars, (conf && conf.cars) || []);
  } catch (e) { /* skanningen visas ändå */ }

  const driverTag = (item, genericKey) => {
    if (item.driver_known) return `<span class="tag">drivrutin: ${esc(item.driver)}</span>`;
    const base = item.preset_name_sv
      ? `<span class="tag warn">${esc(item.preset_name_sv)} - namngiven preset, overifierad, skuggläge först</span>`
      : `<span class="tag warn">hittades (${esc(item.maker || "okänt märke")}) - ingen drivrutin än, bidra gärna</span>`;
    if (!item.generic_suggestion || !genericKey) return base;
    return base + `<label style="display:block;margin-top:4px;font-size:.8rem">
      <input type="checkbox" class="generic-pick" data-key="${genericKey}"> Använd generisk styrning (grundläggande, inte märkets fulla funktioner)</label>`;
  };

  let html = guidePlaceCard(d);

  const scannedAt = d.scanned_at ? new Date(d.scanned_at * 1000).toLocaleString(((window.I18N && window.I18N.locale) || "sv-SE"), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  html += `<div class="card" data-guide-step="bil_laddare" style="margin-bottom:16px"><h2>🚗 <span>${cached ? "Bilar i senaste skanningen" : "Bilar hittade i Home Assistant"}</span> (${d.cars.length})${helpBtn("cars")}</h2>
    <div class="note"><span>${cached ? "Sparat skanningsresultat" : "Ny skanning"}</span>${scannedAt ? ` · ${esc(scannedAt)}` : ""}. <span>EnergyWizard använder bilarnas givare från house_config.yaml.</span></div>
    <button type="button" class="icobtn" id="rescanbtn" style="margin-top:8px">Skanna mitt Home Assistant</button>`;
  // #604: ett sparat skanningsresultat kan vara gammalt (givare från första skanningen) och såg ut som bilarnas aktuella
  // inställning. Bilarna som gäller står under Dina bilar; den sparade skanningen fälls ihop.
  if (cached && d.cars.length) html += `<details style="margin-top:10px"><summary>Visa bilarna från den sparade skanningen</summary>
    <div class="note">Det här är vad Home Assistant visade vid skanningen. Det som gäller nu står under Dina bilar.</div>`;
  d.cars.forEach((c, i) => {
    html += `<div class="note" style="margin:10px 0;padding:10px;border:1px solid var(--line);border-radius:10px">
      <label><input type="checkbox" class="car-pick" data-i="${i}" checked> <b data-noi18n>${esc(c.device_name)}</b></label> ${driverTag(c)}<br>
      id: <input type="text" class="car-id" data-i="${i}" value="${esc(c.configured_id || c.driver)}" style="width:100px"> &nbsp;
      batteri (kWh): <input type="number" class="car-kwh" data-i="${i}" value="${esc(c.configured_kwh || c.battery_kwh_suggestion || "")}" placeholder="fyll i" style="width:88px">${helpBtn("cars")} ${c.configured_manual && c.soc_entity ? `<span class="note">manuell bil — laddnivån hämtas nu från Home Assistant i stället för det handskrivna värdet</span>` : c.configured_id ? `<span class="note">redan konfigurerad — värdena behålls</span>` : `<span class="note">förslag från skanningen — kontrollera batteristorleken</span>`}<br>
      ${carSocSelect(c, i, "car-soc")}${(c.soc_candidates || []).length > 1 ? `<div class="note">Välj bilens laddnivå, inte 12 V-batteriet.</div>` : ""}
      <span style="font-size:.8rem"><span>Kabel</span>: ${esc(c.plugged_in_entity || "-")} · <span>Klimat</span>: ${esc(c.climate_entity || "-")}</span>
      <div class="car-learned" data-i="${i}"></div>
    </div>`;
  });
  if (cached && d.cars.length) html += `</details>`;
  if (!d.cars.length) {
    // #1186: bilen kan finnas men vara inaktiverad i Home Assistant - då
    // syns den inte i skanningen alls. Säg exakt vad som ska aktiveras.
    const disabledCars = d.disabled_car_entities || [];
    html += `<div class="note">Inga bilar hittades.</div>`;
    if (disabledCars.length) {
      html += `<div class="note" style="margin-top:8px;line-height:1.5"><span>Bilen finns i Home Assistant men laddnivåentiteten är inaktiverad, så EnergyWizard kan inte se den:</span>
        ${disabledCars.map((c) => `<br><code data-noi18n>${esc(c.entity)}</code>`).join("")}
        <br><span>Aktivera den i Home Assistant under Inställningar → Enheter och tjänster → integrationen (t.ex. Tesla eller Tessie) → enheten → entiteten, och skanna sedan igen. Är hela integrationen inaktiverad aktiverar du den först.</span></div>`;
    } else {
      html += `<div class="note" style="margin-top:8px;line-height:1.5"><span>Har bilen funnits här förut kan den vara inaktiverad i Home Assistant. Kontrollera under Inställningar → Enheter och tjänster att bilens integration (t.ex. Tesla eller Tessie) är aktiverad och att laddnivåentiteten inte är inaktiverad, och skanna sedan igen.</span></div>`;
    }
  }
  html += `<div id="learned-other"></div></div>`;

  const HELP_BY_TITLE = { "Värmepump": "heat_pump", "Solceller": "solar", "Spabad": "spa", "Husbatteri": "battery" };
  const STEP_BY_TITLE = { "Värmepump": "varme", "Solceller": "sol_batteri", "Spabad": "sol_batteri", "Husbatteri": "sol_batteri" };
  const simpleCard = (icon, title, item, fields) => {
    if (!item) return `<div class="card" data-guide-step="${STEP_BY_TITLE[title]}" style="margin-bottom:16px"><h2>${icon} ${title}${helpBtn(HELP_BY_TITLE[title])}</h2><div class="note">Inget hittades i Home Assistant${title === "Värmepump" ? " - normalt om din pump pratar direkt via Modbus istället för via en HA-integration (t.ex. Thermia/Husdata). Sätt heat_pump.enabled: true och fyll i anslutningen för hand i den nedladdade filen efteråt." : ""}.</div></div>`;
    return `<div class="card" data-guide-step="${STEP_BY_TITLE[title]}" style="margin-bottom:16px"><h2>${icon} ${title}${helpBtn(HELP_BY_TITLE[title])}</h2>
      <label><input type="checkbox" class="pick" data-cat="${title}" checked> Använd detta fynd</label> ${driverTag(item, title)}
      <div class="note" style="margin-top:6px;font-size:.8rem">${fields}</div>${item.note ? `<div class="note" style="margin-top:6px">${esc(item.note)}</div>` : ""}</div>`;
  };
  html += simpleCard("♨️", "Värmepump", d.heat_pump, d.heat_pump ? `<span data-noi18n>${esc(d.heat_pump.device_name || "")}</span> ${compressorPicker(d)}` : "");
  if (d.configured_heat_pump) {
    html += `<div class="card" data-guide-step="varme" style="margin-bottom:16px">
      <label style="display:flex;gap:8px;align-items:flex-start"><input type="checkbox" id="heat-pump-remove" style="margin-top:2px">
      <span><b>Ta bort värmepumpen helt</b> <span class="note">(sparad drivrutin: ${esc(d.configured_heat_pump.driver || "okänd")}). EnergyWizard slutar försöka styra den och varningarna försvinner. Gäller när du trycker Spara och starta.</span></span></label></div>`;
  }
  if ((d.radiators || []).length) {
    html += `<div class="card" data-guide-step="varme" style="margin-bottom:16px"><h2>Direktel och luft-luft${helpBtn("heat_pump")}</h2>
      <div class="note">Kryssa i element, golvvärme och luft-luftvärmepumpar (även via Broadlink/SmartIR) som ska följa elpriset inom komfortbandet lägst–högst. Alla element behöver inte vara smarta. Schema (varmt morgon/kväll) går före priset. Styrningen är av tills du sätter control: true, så skuggläget visar börvärdet först.</div>`;
    d.radiators.forEach((r, i) => {
      html += `<div class="note" style="margin:10px 0"><label><input type="checkbox" class="heat-pick" data-i="${i}" data-entity="${esc(r.entity)}"> <b data-noi18n>${esc(r.name)}</b></label>
        · <code>${esc(r.entity)}</code>${r.area ? ` · <span data-noi18n>${esc(r.area)}</span>` : ""}${r.power ? ` · <code>${esc(r.power)}</code>` : ""}<br>
        <label>Sort <select class="heat-kind" data-i="${i}"><option value="direct"${r.kind === "air_air" ? "" : " selected"}>Direktel</option><option value="air_air"${r.kind === "air_air" ? " selected" : ""}>Luft-luft</option></select></label>
        <label>Rum <input type="text" class="heat-room" data-i="${i}" value="${esc(r.area || "")}" style="width:7rem"></label>
        <label>Lägst °C <input type="number" class="heat-min" data-i="${i}" value="15" min="5" max="35" step="0.5" style="width:4.5rem"></label>
        <label>Högst °C <input type="number" class="heat-max" data-i="${i}" value="21" min="5" max="35" step="0.5" style="width:4.5rem"></label>
        <label>Effekt W <input type="number" class="heat-rated" data-i="${i}" min="50" max="20000" step="50" placeholder="valfri" style="width:5.5rem"></label><br>
        <label>Varmt morgon <input type="time" class="heat-mfrom" data-i="${i}">–<input type="time" class="heat-mto" data-i="${i}"></label>
        <label>kväll <input type="time" class="heat-efrom" data-i="${i}">–<input type="time" class="heat-eto" data-i="${i}"></label>
        <span>(tomt = inget schema, högst-temperaturen gäller då)</span></div>`;
    });
    html += `</div>`;
  }
  // Etikett och värde i var sin textnod (#271): ordlistan kan översätta etiketten utan att
  // entitets-id:t hamnar i nyckeln. En sammanslagen sträng matchar bara just den installationen.
  html += simpleCard("☀️", "Solceller", d.solar, d.solar ? `<span>Effekt</span>: ${esc(d.solar.pv_power_entity || "-")} · <span>Dagsenergi</span>: ${esc(d.solar.today_kwh_entity || "-")}` : "");
  html += simpleCard("🛁", "Spabad", d.spa, d.spa ? `Temp: ${esc(d.spa.current_temp_entity || "-")} · Effekt: ${esc(d.spa.power_entity || "-")}` : "");
  // Punkt 13: aldrig rekommendera parallell styrning (dubbel styrning).
  // EnergyWizard styr allt själv; annan batteristyrning ska stängas av.
  html += simpleCard("🔋", "Husbatteri", d.battery, d.battery ? `SOC: ${esc(d.battery.soc_entity || "-")} · Effekt: ${esc(d.battery.power_entity || "-")} · EnergyWizard styr batteriet själv efter elpriset. Stäng av annan batteristyrning (t.ex. Predbat, växelriktarens eget schema eller en HA-automation) och leverantörens AI-läge, annars slåss två system om samma batteri.` : "");

  html += `<div class="card" data-guide-step="bil_laddare" style="margin-bottom:16px"><h2>🔌 Laddare (${d.chargers.length})${helpBtn("chargers")}</h2>`;
  d.chargers.forEach((c, i) => {
    html += `<label style="display:block;margin:6px 0"><input type="checkbox" class="charger-pick" data-i="${i}" checked> <span data-noi18n>${esc(c.device_name)}</span></label> ${driverTag(c, `charger:${i}`)}${c.note ? `<div class="note" style="margin:2px 0 8px">${esc(c.note)}</div>` : ""}`;
  });
  if (!d.chargers.length) html += `<div class="note">Inga laddare hittades.</div>`;
  html += `</div>`;

  // Enhet utan Home Assistant-integration: Sourcefuls FTW-drivrutin direkt mot enheten (Modbus/HTTP/MQTT)
  html += `<div class="card" data-guide-step="sol_batteri" style="margin-bottom:16px"><h2>🔌 Batteri eller växelriktare utan Home Assistant-integration${helpBtn("battery")}</h2>
    <div class="note">Har du t.ex. Pixii, Sungrow, Deye, Sigenergy eller Victron utan integration i Home Assistant kan EnergyWizard läsa den direkt i nätverket med en av Sourcefuls 93 FTW-drivrutiner. Den läses alltid; har drivrutinen styrning kan du låta EnergyWizard styra batteriet (valet nedan).</div>
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:10px"><span class="note">Drivrutin</span><select id="ftw_drv"><option value="">– ingen –</option></select></label>
    <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px">
      <label style="display:flex;flex-direction:column;gap:4px;flex:2 1 160px"><span class="note">IP-adress</span><input id="ftw_host" placeholder="192.168.1.50"></label>
      <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 70px"><span class="note">Port</span><input id="ftw_port" type="number" value="502"></label>
      <label style="display:flex;flex-direction:column;gap:4px;flex:1 1 70px"><span class="note">Enhets-id</span><input id="ftw_unit" type="number" value="1"></label></div>
    <div style="display:flex;gap:14px;margin-top:8px"><label><input type="checkbox" id="ftw_bat"> som husbatteri</label><label><input type="checkbox" id="ftw_sol"> som solceller</label></div>
    <label style="display:flex;gap:8px;align-items:flex-start;margin-top:8px" id="ftw_ctl_row" hidden><input type="checkbox" id="ftw_ctl" style="margin-top:2px">
      <span>Låt EnergyWizard <b>styra</b> batteriet (laddar billigt, laddar ur dyrt). <span class="note">Drivrutinen har styrning men är inte provad på riktig hårdvara – börja i skuggläge.</span></span></label>
    <div class="note" id="ftw_info" style="margin-top:6px"></div></div>`;

  // #271: "Använd" / "effektsensorn" / Tibber-delarna i egna noder, värdet utanför.
  const useMeter = (pm) => pm.driver === "tibber_pulse"
    ? `<span>Använd</span> Tibber Pulse (${[pm.entities.import_w ? "<span>köp- och säljeffekt</span>" : "", pm.entities.current_l1 ? "<span>ström per fas</span>" : ""].filter(Boolean).join(" + ")})`
    : pm.entities.import_w || pm.entities.import_l1_w
    ? `<span>Använd</span> <span>köp- och säljeffekt</span>: ${esc(pm.entities.import_w || [1, 2, 3].map(ph => pm.entities[`import_l${ph}_w`]).filter(Boolean).join(", "))} / ${esc(pm.entities.export_w || [1, 2, 3].map(ph => pm.entities[`export_l${ph}_w`]).filter(Boolean).join(", "))}${pm.entities.current_l1 ? " · <span>ström per fas</span>" : ""}`
    : `<span>Använd</span> <span>effektsensorn</span> ${esc(pm.entities.power_w)}`;
  const phaseStatus = meterPhaseStatus(d);
  const phaseStatusText = phaseStatus.phaseDataFound
    ? "Fasdata hittades: ström per fas (L1, L2 och L3) används av säkringsskyddet."
    : phaseStatus.currentEntities.length
    ? "Fasdata är ofullständig: ström saknas för någon fas, så säkringsskyddet får inte hela bilden."
    : "Fasdata saknas: säkringsskyddet får ingen ström per fas och kan bara räkna på total effekt.";
  html += `<div class="card" data-guide-step="huvudmatare" style="margin-bottom:16px"><h2>⚡ Elmätare / Tibber Pulse${helpBtn("grid_meter")}</h2>
    <div class="note">Krävs för effektvakten, säkringsskyddet och solladdningen. Bäst är en mätare med ström per fas (t.ex. Tibber Pulse); en smartmätare (HAN/P1) med bara effekt fungerar också.</div>
    ${d.power_meter ? `<label style="display:block;margin:8px 0"><input type="checkbox" class="pick" data-cat="Elmätare" checked> ${useMeter(d.power_meter)}</label>` : ""}
    <div class="note" id="pm_phase_status" style="margin-top:6px"><span>${phaseStatusText}</span></div>
    ${phaseStatus.pulseDetected && !phaseStatus.phaseDataFound ? `<div class="note" id="pm_pulse_guidance" style="margin-top:6px"><span>Tibber Pulse hittades, men spänning/ström per fas saknas. De kan vara avstängda som standard i Home Assistant. Gå till Inställningar → Enheter och tjänster → Tibber, öppna Pulse-enheten och aktivera entiteterna för spänning och ström fas 1–3. Kör sedan upptäckten igen.</span></div>` : ""}`;
  (d.grid_meters || []).forEach(g => {
    const kind = g.kind === "pulse" ? "Tibber Pulse" : "Smartmätare";
    html += `<div class="note" style="margin-top:6px">• <span>${kind}</span>: ${esc(g.power_entity)} (<span>${esc(g.maker || "okänt märke")}</span>)</div>`;
  });
  if (!(d.grid_meters || []).length) html += `<div class="note" style="margin-top:6px">Ingen hittades.</div>`;
  // Fritt val bland alla effektsensorer i HA (issue #86), plus en valfri mätare för en annan byggnad
  const ps = d.power_sensors || [];
  // #974: samma klassning som servern (smartbox/meter_choice.py) så förslaget
  // märks Rekommenderad och fel val (Max/Min/Genomsnittlig/Elproduktion)
  // stoppas med varning i guiden också, inte bara i mätareditorn.
  const ranked = ((d.install_guide || {}).meters || []);
  const rankOf = {}; ranked.forEach((m) => { rankOf[m.entity] = m; });
  const meterMark = (p) => { const m = rankOf[p.entity] || {};
    return m.verdict === "recommended" ? "★ Rekommenderad · "
      : m.verdict === "warn" ? "⚠ Varning som huvudmätare · "
      : m.verdict === "wrong" ? "⚠ Fel val som huvudmätare · " : ""; };
  ps.sort((a, b) => ((rankOf[a.entity] || {}).rank ?? 3) - ((rankOf[b.entity] || {}).rank ?? 3));
  const opt = (sel0, mark) => ps.map((p) => `<option value="${esc(p.entity)}"${p.entity === sel0 ? " selected" : ""}>${mark ? meterMark(p) : ""}${esc(p.name)} (${esc(p.entity)}${p.state != null ? ", " + esc(p.state) + " " + esc(p.unit || "") : ""})</option>`).join("");
  if (ps.length) html += `
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:12px"><span class="note">Elmätare för hela huset (valfri effektsensor, + = köper)</span>
      <select id="pm_main" class="meterpick"><option value="">${d.power_meter ? "Förslaget ovan" : "– ingen –"}</option>${opt("", true)}</select></label>
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:8px"><span class="note">Säljeffekt (valfri – om mätaren har en egen sensor för export, t.ex. Tibber Pulses "effekt produktion"; då räknas sensorn ovan som köp)</span>
      <select id="pm_export"><option value="">– ingen –</option>${opt("")}</select></label>
    <label style="display:flex;flex-direction:column;gap:4px;margin-top:8px"><span class="note">Mätare för en annan byggnad (valfri, t.ex. ett annex - visas, styr inte säkringsskyddet)</span>
      <select id="pm_second"><option value="">– ingen –</option>${opt("")}</select></label>
    <div class="note" id="pm_phase_warning" role="alert" hidden style="margin-top:10px;color:var(--bad,#b42318);font-weight:600"></div>`;
  if (ps.length) html += `<button class="icobtn" id="pm_proof" type="button" style="margin-top:10px">Prova mot gårdagen</button>
    <div id="pm_proof_out" style="margin-top:8px"></div>`;
  html += `</div>`;

  html += `<div class="card" data-guide-step="elpris_klart" style="margin-bottom:16px"><h2>💶 Elpris${helpBtn("price")}</h2>
    <div class="note">Hur betalar du för elen? I Norden och övriga Nord Pool-området hämtas spotpriset automatiskt. Utanför området, t.ex. i Perth, är fast pris vanligast: ställ in det under Inställningar, Elpris och avgifter, så används det direkt utan prissensor. Följer priset marknaden väljer du i stället en prissensor här nedan.</div>
    <div id="discprice" style="margin-top:8px"></div></div>`;

  html += `<div data-guide-step="elpris_klart"><button class="icobtn" id="savebtn" style="margin-top:6px;display:none">Spara och starta</button>
    <button class="icobtn" id="genbtn" style="margin-top:6px">Skapa house_config.yaml från de här valen</button>
    <a class="icobtn" id="filebtn" href="api/house-config/file" hidden style="text-decoration:none;margin-top:6px">Ladda ner filen motorn läser</a>
    <div class="note" id="cfgnote">Den skapade filen byggs från kryssen och tar med värmepump och säkring från filen motorn läser. Den monterade filen går att ladda ner oförändrad.</div>
    <div class="note" id="savemsg" style="margin-top:6px"></div></div>`;
  results.innerHTML = html;
  mountInstallGuide(d);
  wireHeatPumpPicker();
  document.getElementById("rescanbtn").onclick = runDiscovery;
  mountPriceSource("discprice", (((d.install_guide || {}).known || {}).country) || "");
  api("api/ftw-drivers").then((r) => {
    const s = document.getElementById("ftw_drv"); if (!s || !r.ok) return;
    const list = r.drivers.filter((x) => x.capabilities.some((c) => ["battery", "pv", "meter"].includes(c)));
    s.innerHTML += list.map((x) => `<option value="${esc(x.id)}">${esc(x.manufacturer ? x.manufacturer + " – " : "")}${esc(x.name)} (${esc(x.protocol)})${x.own ? " · egen" : ""}</option>`).join("");
    s.onchange = () => { const x = list.find((y) => y.id === s.value); const info = document.getElementById("ftw_info");
      if (!x) { info.textContent = ""; return; }
      document.getElementById("ftw_bat").checked = x.capabilities.includes("battery");
      document.getElementById("ftw_sol").checked = x.capabilities.includes("pv") && !x.capabilities.includes("battery");
      document.getElementById("ftw_port").value = x.protocol === "http" ? 80 : x.protocol === "mqtt" ? 1883 : 502;
      document.getElementById("ftw_ctl_row").hidden = !x.can_control;          // bara drivrutiner med batteristyrning
      info.textContent = `Kan: ${x.capabilities.join(", ")}${x.can_control ? ", styra batteriet" : ""}${x.verification ? " · " + x.verification : ""}${x.own ? " · egen drivrutin, inte provad av EnergyWizard: börja i skuggläge" : ""}`; };
    applyFtwForm();
    mountFtwSuggestion(d.ftw_suggestion);
  }).catch(() => {});
  document.getElementById("genbtn").onclick = () => generateConfig(false);
  document.getElementById("savebtn").onclick = () => generateConfig(true);
  // Spara direkt bara i installationer där install.sh gjort filen skrivbar; annars bara nedladdning.
  fetch("api/house-config-status", { credentials: "same-origin" }).then(r => r.ok ? r.json() : {}).then(st => {
    if (st && st.writable) document.getElementById("savebtn").style.display = "";
    const filebtn = document.getElementById("filebtn");
    if (filebtn && st && st.present) filebtn.hidden = false;
  }).catch(() => {});

  // Kryssar man i "Använd generisk styrning" skrivs fyndets driver/entities om till
  // förslaget (generic_suggestion) - annars tillbaka till det ursprungliga (okänt märke,
  // ingen drivrutin). generateConfig() läser direkt ur _discovered, så det räcker att
  // mutera objektet här, ingen separat state behövs.
  const itemForKey = (key) => key.startsWith("charger:") ? _discovered.chargers[key.split(":")[1]]
    : key === "Värmepump" ? _discovered.heat_pump
    : key === "Solceller" ? _discovered.solar
    : key === "Husbatteri" ? _discovered.battery
    : null;
  document.querySelectorAll(".generic-pick").forEach(cb => {
    cb.onchange = () => {
      const item = itemForKey(cb.dataset.key);
      if (!item || !item.generic_suggestion) return;
      if (cb.checked) {
        item._original_driver_state = { driver: item.driver, entities: item.entities,
                                        preset: item.preset, unverified: item.unverified,
                                        current_limit_service: item.current_limit_service };
        item.driver = item.generic_suggestion.driver;
        item.entities = item.generic_suggestion.entities;
        // Strömgräns via integrationens tjänst (Charge Amps utan number-entitet)
        // följer med förslaget till house_config, annars tappas den tyst.
        if (item.generic_suggestion.current_limit_service)
          item.current_limit_service = item.generic_suggestion.current_limit_service;
        // Namngiven overifierad preset (CTC/Daikin/Mitsubishi): preset +
        // unverified måste följa med till house_config, annars försvinner
        // skugglägesgrinden när förslaget väljs.
        if (item.generic_suggestion.preset) item.preset = item.generic_suggestion.preset;
        if (item.generic_suggestion.unverified) item.unverified = true;
      } else if (item._original_driver_state) {
        item.driver = item._original_driver_state.driver;
        item.entities = item._original_driver_state.entities;
        item.preset = item._original_driver_state.preset;
        item.unverified = item._original_driver_state.unverified;
        item.current_limit_service = item._original_driver_state.current_limit_service;
      }
    };
  });
  document.querySelectorAll(".car-id").forEach((el) => el.addEventListener("input", () => paintLearnedLimits(d)));
  applyWizardForm(d.form);
  document.getElementById("pm_main")?.addEventListener("change", paintMeterPhaseWarning);
  document.querySelector('.pick[data-cat="Elmätare"]')?.addEventListener("change", paintMeterPhaseWarning);
  paintMeterPhaseWarning();
  paintLearnedLimits(d);
  const proofBtn = document.getElementById("pm_proof");
  if (proofBtn) proofBtn.onclick = () => runMeterProof(d);
}

// #1014: bevisa mätarvalet mot gårdagens kurvor före Spara. Den valda mätaren plus de bäst
// rankade kandidaterna jämförs: huvudmätaren känns igen på köp och sälj, delmätare på en del av totalen.
function meterSparkline(series) {
  const v = (series || []).filter((x) => typeof x === "number");
  if (v.length < 2) return "";
  const lo = Math.min(0, ...v), hi = Math.max(0, ...v), span = (hi - lo) || 1, w = 240, h = 40;
  const pts = v.map((x, i) => `${(i / (v.length - 1) * w).toFixed(1)},${(h - (x - lo) / span * h).toFixed(1)}`).join(" ");
  const zero = (h - (0 - lo) / span * h).toFixed(1);
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" aria-hidden="true" style="max-width:${w}px;display:block">
    <line x1="0" x2="${w}" y1="${zero}" y2="${zero}" stroke="var(--line,#cbd5e1)" stroke-width="1"/>
    <polyline points="${pts}" fill="none" stroke="var(--accent,#1d4ed8)" stroke-width="1.5"/></svg>`;
}
async function runMeterProof(d) {
  const out = document.getElementById("pm_proof_out");
  if (!out) return;
  const chosen = (document.getElementById("pm_main") || {}).value || ((d.power_meter || {}).power_entity || "");
  const ranked = ((d.install_guide || {}).meters || []).map((m) => m.entity);
  const entities = [...new Set([chosen, ...ranked].filter(Boolean))].slice(0, 4);
  if (!entities.length) { out.innerHTML = `<div class="note">${esc(I18N.tr("Välj en mätare först."))}</div>`; return; }
  out.innerHTML = `<div class="note">${esc(I18N.tr("Hämtar gårdagens kurvor från Home Assistant..."))}</div>`;
  let r;
  try { r = await postJSON("api/home-search/compare-meters", { entities }); } catch (e) { out.innerHTML = `<div class="note">${esc(userErr(e))}</div>`; return; }
  const rows = r.rows || [];
  if (!rows.length) { out.innerHTML = `<div class="note">${esc(I18N.tr("Home Assistant har ingen historik för de här givarna ännu. Skuggläget visar mer i morgon."))}</div>`; return; }
  out.innerHTML = rows.map((row) => `<div style="padding:6px 0;border-top:1px solid var(--line)">
      <div><b data-noi18n>${esc(row.entity)}</b>${row.entity === chosen ? ` <span class="hs-badge">${esc(I18N.tr("Ditt val"))}</span>` : ""}</div>
      ${meterSparkline((r.series || {})[row.entity])}
      <div class="note">${esc(I18N.tr(row.why))}</div></div>`).join("");
}

function learnedLimitHtml(row, withId) {
  if (!row || typeof row.id !== "string") return "";
  const bits = [];
  if (row.phases === "1" || row.phases === "3") bits.push(`<span>${row.phases}-fas</span>`);
  const ma = row.max_a;
  if (Number.isInteger(ma) && ma >= 6 && ma < 16) bits.push(`<span>max ${ma} A</span>`);
  if (!bits.length) return "";
  const lead = withId
    ? `<span>Inlärt för bil-id</span> <span data-noi18n>${esc(row.id)}</span>: `
    : `<span>Inlärt av laddningarna:</span> `;
  return `${lead}${bits.join(" · ")}. <span>Lämna faser och maxström tomma i installationen så värdet följer med.</span>`;
}

function paintLearnedLimits(d) {
  const rows = (d && d.learned_limits) || [];
  const used = new Set();
  (d.cars || []).forEach((c, i) => {
    const box = document.querySelector(`.car-learned[data-i="${i}"]`);
    const idEl = document.querySelector(`.car-id[data-i="${i}"]`);
    if (!box) return;
    const id = idEl ? idEl.value.trim() : "";
    const row = rows.find((r) => r && r.id === id);
    if (row) used.add(row.id);
    box.innerHTML = learnedLimitHtml(row);
  });
  const other = document.getElementById("learned-other");
  if (other) other.innerHTML = rows.filter((r) => r && !used.has(r.id)).map((r) => `<div class="note">${learnedLimitHtml(r, true)}</div>`).join("");
}

async function generateConfig(save) {
  const sel = { cars: [], heat_pump: null, solar: null, spa: null, battery: null };
  const pickedChargers = [];
  document.querySelectorAll(".charger-pick:checked").forEach(cb => pickedChargers.push(_discovered.chargers[cb.dataset.i]));
  let missingKwh = null;
  document.querySelectorAll(".car-pick:checked").forEach((cb, idx) => {
    const i = cb.dataset.i;
    const car = { ..._discovered.cars[i] };
    car.id = document.querySelector(`.car-id[data-i="${i}"]`).value || car.driver;
    // #983: ingen 60 kWh-standard - tom storlek stoppar sparandet med besked.
    const kwhEl = document.querySelector(`.car-kwh[data-i="${i}"]`);
    car.battery_kwh = parseFloat(String(kwhEl.value).replace(",", "."));
    if (!(car.battery_kwh > 0) && !missingKwh) missingKwh = kwhEl;
    const socSel = document.querySelector(`.car-soc[data-i="${i}"]`);
    car.soc_entity = socSel && socSel.value ? socSel.value : null;
    // Ihopparning laddare<->bil är en gissning (index-ordning). Den visas
    // för användaren nedan och kräver bekräftelse när den är tvetydig -
    // aldrig tyst (punkt 14).
    car.charger = pickedChargers[idx] || null;
    sel.cars.push(car);
  });
  // Laddare utan bil att para med (bilen saknar HA-integration, t.ex. Zeekr):
  // sparas som laddare utan bil i stället för att tappas. En manuell bil
  // kopplas till den under Dina bilar efteråt.
  sel.chargers = pickedChargers.slice(sel.cars.length);
  if (missingKwh) {
    const msg = document.getElementById("savemsg");
    if (msg) msg.textContent = say("Fyll i bilens batteristorlek i kWh först (t.ex. 11,26 för en Kia Optima SW PHEV) — EnergyWizard gissar inte 60 kWh.");
    if (missingKwh.focus) missingKwh.focus();
    return;
  }
  document.querySelectorAll(".pick:checked").forEach(cb => {
    const cat = cb.dataset.cat;
    if (cat === "Värmepump") sel.heat_pump = selectedHeatPump(_discovered.heat_pump);
    if (cat === "Solceller") sel.solar = _discovered.solar;
    if (cat === "Spabad") sel.spa = _discovered.spa;
    if (cat === "Husbatteri") sel.battery = _discovered.battery;
    if (cat === "Elmätare") sel.power_meter = _discovered.power_meter;
  });
  sel.heat_pump_remove = !!(document.getElementById("heat-pump-remove") || {}).checked;
  if (sel.heat_pump_remove) sel.heat_pump = null;
  const fd = (document.getElementById("ftw_drv") || {}).value;
  if (fd) sel.ftw = { driver: fd, host: document.getElementById("ftw_host").value.trim(), port: +document.getElementById("ftw_port").value || 502,
    unit_id: +document.getElementById("ftw_unit").value || 1, battery: document.getElementById("ftw_bat").checked, solar: document.getElementById("ftw_sol").checked,
    control: !!(document.getElementById("ftw_ctl") || {}).checked };
  const pmMain = (document.getElementById("pm_main") || {}).value, pmSecond = (document.getElementById("pm_second") || {}).value;
  const pmExport = (document.getElementById("pm_export") || {}).value;
  if (paintMeterPhaseWarning()) {
    const msg = document.getElementById("savemsg");
    if (msg) msg.textContent = document.getElementById("pm_phase_warning")?.textContent || METER_PHASE_WARNING;
    document.getElementById("pm_main")?.focus();
    return;
  }
  if (pmMain) sel.power_meter = pmExport ? { driver: "import_export", entities: { import_w: pmMain, export_w: pmExport } } : { driver: "power_w", entities: { power_w: pmMain } };
  if (pmSecond) sel.power_meter = { ...(sel.power_meter || { driver: "power_w", entities: {} }), secondary_power_w: pmSecond };
  sel.heaters = [];
  document.querySelectorAll(".heat-pick:checked").forEach(cb => {
    const i = cb.dataset.i, r = _discovered.radiators[i];
    const v = (cls) => (document.querySelector(`.${cls}[data-i="${i}"]`) || {}).value || "";
    const min = parseFloat(v("heat-min")), max = parseFloat(v("heat-max"));
    const schedule = [];
    [[v("heat-mfrom"), v("heat-mto")], [v("heat-efrom"), v("heat-eto")]].forEach(([a, b]) => {
      if (a && b && a !== b) schedule.push({ start: a, end: b, temp_c: max });
    });
    sel.heaters.push({ ...r, min_c: min, max_c: max, kind: v("heat-kind") || r.kind || "direct",
      room: v("heat-room").trim(), rated_w: parseFloat(v("heat-rated")) || null, schedule });
  });

  const pairings = sel.cars.filter((c) => c.charger)
    .map((c) => `${c.id} ↔ ${c.charger.device_name || c.charger.driver || "laddare"}`);
  if (pairings.length > 1 && !confirm("Bil och laddare paras ihop i den här ordningen:\n" + pairings.join("\n") + "\n\nStämmer det inte, avbryt och kryssa bara i rätt laddare per bil i taget, eller rätta efteråt under Dina bilar. Fortsätta?")) {
    const msg0 = document.getElementById("savemsg");
    if (msg0) msg0.textContent = "Inte sparat - ihopparningen avbröts.";
    return;
  }
  if (save) {
    const msg = document.getElementById("savemsg");
    msg.textContent = "Sparar…";
    let rs, j;
    try {
      rs = await fetch("api/save-house-config", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sel) });
      j = await rs.json().catch(() => ({}));
    } catch (e) {
      // Aldrig "Sparar…" för evigt: nätfel är ett ärligt fel (punkt 14).
      msg.textContent = "Kunde inte spara: " + userErr(e) + " Inget är sparat - försök igen.";
      return;
    }
    msg.textContent = rs.ok ? (j.message || "Sparat") : ("Kunde inte spara: " + (j.error || j.detail || rs.status) + ". Inget är sparat.");
    if (rs.ok) {
      mountConfiguredCars();
      postJSON("api/discover/form", wizardForm()).catch(() => {});      // #173: valen visas igen nästa gång
      // Sista steget i guiden: erbjud systemtestet när installationen och alla val är sparade
      let sg = document.getElementById("systest-guide");
      if (!sg) { sg = document.createElement("div"); sg.id = "systest-guide"; sg.style.marginTop = "14px"; msg.insertAdjacentElement("afterend", sg); }
      systemTestCard(sg, { guide: true });
      // Veckobrevet läggs direkt under rutan med sparat-meddelandet, ovanför testet (nya element hamnar närmast meddelandet)
      let ng = document.getElementById("news-guide");
      if (!ng) { ng = document.createElement("div"); ng.id = "news-guide"; ng.style.marginTop = "14px"; msg.insertAdjacentElement("afterend", ng); }
      newsCard(ng, { guide: true });
    }
    return;
  }
  let r;
  try {
    r = await fetch("api/generate-house-config", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sel) });
  } catch (e) {
    const msg = document.getElementById("savemsg");
    if (msg) msg.textContent = "Kunde inte skapa filen: " + userErr(e);
    return;
  }
  if (r.ok) postJSON("api/discover/form", wizardForm()).catch(() => {});
  if (!r.ok) { const j = await r.json().catch(() => ({})); alert("Kunde inte generera filen: " + (j.error || j.detail || r.status)); return; }
  const blob = await r.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = "house_config.yaml"; a.click();
  URL.revokeObjectURL(url);
}

function openPage(id, opts) {
  opts = opts || {};
  pendingAnchor = id === "temperaturer" ? "temps" : id === "aviseringar" ? "notifycard" : "";
  // #161: en dold flik (utrustning installationen inte har) öppnar Översikt. #774: temperaturer och aviseringar slås ihop.
  id = resolveNavId(id, PAGES);
  currentPage = id;
  const page = PAGES.find((p) => p.id === id);
  setPageTitle(page ? page.name : "");
  if (!opts.fromHash) writePageHash(id);
  else if (pageIdFromHash(location.hash) !== id) writePageHash(id);
  renderSidebar();
  closeMobileMenu();
  if (id === "oversikt") {
    renderOversikt();
  } else if (id === "varmepump") {
    renderVarmepump();
  } else if (id === "nyheter") {
    renderNyheter();
  } else if (id === "om") {
    renderOm();
  } else if (id === "system") {
    renderSystem();
  } else if (id === "installationer") {
    renderInstalls();
  } else if (id === "app") {
    renderApp();
  } else if (id === "installningar") {
    renderInstallningar();
  } else if (id === "elbil") {
    renderElbil();
  } else if (id === "solceller") {
    renderSolceller();
  } else if (id === "ekonomi") {
    renderEkonomi();
  } else if (id === "elforbrukning") {
    renderElforbrukning();
  } else if (id === "spabad") {
    renderSpabad();
  } else if (id === "lampor") {
    renderLampor();
  } else if (id === "temperaturer") {
    renderTemperaturer();
  } else if (id === "prognos") {
    renderPrognos();
  } else if (id === "historik") {
    renderHistorik();
  } else if (id === "aviseringar") {
    renderAviseringar();
  } else if (id === "logg") {
    renderLogg();
  } else {
    document.getElementById("main").innerHTML = `<div class="placeholder">"${PAGES.find(p => p.id === id)?.name}" byggs i en senare fas.</div>`;
  }
}

async function renderOm() {
  const main = document.getElementById("main");
  const st = await api("api/planner/status").catch(() => ({ active: false }));
  const statusBox = st.active
    ? `<div style="margin:14px 0;padding:10px 14px;border-radius:10px;border:1px solid var(--acc,#10b981);background:rgba(16,185,129,.08)">
        <b>✅ Molnoptimeraren är aktiv (Gratis öppen beta)</b>${st.email ? ` <span class="note">· ${esc(st.email)}</span>` : ""}
        <div class="note" style="margin-top:4px">${st.state === "working" ? premiumTimeHtml(st.last_ok_at, "Premiumplaneringen arbetar. Senaste plan räknades kl {tid}.") : st.state === "waiting" || st.state === "starting" ? "<span>Premiumplaneringen är påslagen, men ingen plan har räknats än. Den lokala grunden styr huset tills första planen är klar.</span>" : "<span>Premiumplaneringen svarar inte just nu. Den lokala grunden styr huset, och säkerhetsspärrarna är alltid lokala.</span>"}</div>
        <div class="note" style="margin-top:4px"><span>Molnplaneringen är på från början, anonymt och utan e-post. Gratis under öppen beta, låg avgift på sikt.</span> <span>Säkerhetsspärrarna körs alltid lokalt hemma hos dig, och lås, larm och garage rörs aldrig.</span></div>
        ${st.env_locked ? "" : `<button class="icobtn" data-planner-opt="opt-out" style="margin-top:8px"><span>Stäng av aktiv styrning</span></button>`}
      </div>`
    : st.status === "payment_required"
    ? `<div style="margin:14px 0;padding:10px 14px;border-radius:10px;border:1px solid var(--warn,#f59e0b)">
        <b>⚠️ Molnoptimeraren är registrerad men prenumerationen är inaktiv</b>${st.email ? ` <span class="note">· ${esc(st.email)}</span>` : ""}
        <div class="note" style="margin-top:4px"><span>Skuggläge gäller tills du slår på aktiv styrning.</span></div>${sendLogBtn()}
      </div>`
    : st.status === "shadow"
    ? `<div style="margin:14px 0;padding:10px 14px;border-radius:10px;border:1px solid var(--line)">
        <b>Molnoptimeraren kör i skuggläge</b>${st.email ? ` <span class="note">· ${esc(st.email)}</span>` : ""}
        <div class="note" style="margin-top:4px">Den jämför bara sina beslut med den lokala styrningen och styr ingenting ännu.</div>
        ${st.state === "shadow_working" ? `<div class="note" style="margin-top:4px">${premiumTimeHtml(st.last_ok_at, "Senaste jämförelse kl {tid}.")}</div>` : ""}
      </div>`
    : st.opt_out
    ? `<div style="margin:14px 0;padding:12px 14px;border-radius:10px;border:1px solid var(--line)">
        <b>✨ <span>Molnplaneringen är avstängd</span></b>
        <div class="note" style="margin-top:4px"><span>Du har stängt av molnplaneringen. Den lokala grunden styr huset, och säkerhetsspärrarna är alltid lokala.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span></div>
        <button class="icobtn" data-planner-opt="opt-in" style="margin-top:8px"><span>Slå på aktiv styrning</span></button>
      </div>`
    : st.auto_pending
    ? `<div style="margin:14px 0;padding:12px 14px;border-radius:10px;border:1px solid var(--acc,#10b981)">
        <b>✨ <span>Premiumplaneringen</span></b>
        <div class="note" style="margin-top:4px"><span>Molnplaneringen kopplas på automatiskt, anonymt och utan e-post. Den är inte kopplad än, så ingen molnplan finns än — den lokala grunden styr huset och EnergyWizard försöker igen automatiskt.</span></div>
      </div>`
    : `<div style="margin:14px 0;padding:12px 14px;border-radius:10px;border:1px solid var(--acc,#10b981)">
        <b>✨ <span>Molnplaneringen är inte påslagen</span></b>
        <div class="note" style="margin-top:4px"><span>Den kopplas normalt på automatiskt, anonymt och utan e-post, gratis under öppen beta med låg avgift på sikt. Hos dig är den avstängd eller pausad i inställningarna.</span> <span>Skuggläge gäller tills du slår på aktiv styrning.</span></div>
        ${st.env_locked ? "" : `<button class="icobtn" data-planner-opt="opt-in" style="margin-top:8px"><span>Slå på aktiv styrning</span></button>`}
      </div>`;
  main.innerHTML = `
    <div class="card" style="max-width:780px;line-height:1.6">
      <h2 style="margin-top:0">💡 Om EnergyWizard</h2>
      ${statusBox}
      <p><b>Byggt på riktigt – för riktiga hus.</b> EnergyWizard började hemma hos mig ur en enkel frustration: jag hade värmepump, solceller, elbil och spabad, men inget system som pratade med alla delar samtidigt och hade ett enda mål – så lågt snittpris (kr/kWh) som möjligt utan att tappa komfort.</p>
      <p>Idag hjälper EnergyWizard över 100 hushåll i flera länder. Systemet är helt fritt från reklam och säljer aldrig din data.</p>
      <h3 style="margin:18px 0 6px">Varför vi har en molnoptimerare (energywizard-planner)</h3>
      <p>Att bygga, testa och vidareutveckla EnergyWizard i den här takten har kostat hundratals timmar och riktiga pengar ur egen ficka – bland annat <b>miljoner och åter miljoner AI-tokens</b>, löpande testning mot riktig hårdvara och serverdrift.</p>
      <p>För att projektet ska kunna leva vidare och fortsätta utvecklas långsiktigt – utan reklam och utan riskkapitalbolag som säljer användardata – har vi valt en tydlig uppdelning:</p>
      <ul style="padding-left:20px;margin:8px 0 14px">
        <li style="margin-bottom:8px"><b>Alltid öppet och lokalt hos dig (AGPL-3.0):</b> Drivrutiner, Home Assistant-koppling, din egen historik/data och alla säkerhetsspärrar (huvudsäkringsskydd, kompressorskydd och temperaturgolv) körs 100 % lokalt på din egen utrustning. Om internet någon gång går ner fortsätter huset fungera tryggt på lokalt basläge.</li>
        <li><b>Molnoptimeraren (energywizard-planner):</b> Här bygger vi den avancerade optimeringen framöver (värmepumps-MPC, smartare spabads-, elbil- och batteriplanering). Ditt hus skickar bara ett anonymt läge och får tillbaka optimerade börvärden – snabbt och säkert.</li>
      </ul>
      <h3 style="margin:18px 0 6px">Gratis under öppen beta (Early Access)</h3>
      <p>Under betaperioden är molnoptimeraren helt gratis. På sikt kommer den att finansieras med en låg månadsavgift, men tanken är självklar: den ska alltid vara en liten bråkdel av vad EnergyWizard sparar åt dig varje månad.</p>
      <p style="margin-top:16px"><a class="icobtn" href="${DISCORD_URL}" target="_blank" rel="noopener">💬 Gå med i Discord</a></p>
      <div class="note">Fråga andra användare, få hjälp och följ utvecklingen i EnergyWizards Discord.</div>
      <p class="note" style="margin-top:16px">Tack för att du är med och testar, rapporterar och hjälper till att göra EnergyWizard bättre! / Emil</p>
    </div>`;
}

// ---------- Startguiden (första start): lösenord -> Home Assistant -> prylar ----------
async function setupStatus() {
  try { const r = await fetch("api/setup/status", { credentials: "same-origin" }); return r.ok ? r.json() : null; }
  catch (e) { return null; }
}

function showSetup(step, total, title, bodyHtml, btnText, onSubmit) {
  document.getElementById("login").classList.remove("off");
  document.getElementById("shell").classList.remove("on");
  document.getElementById("loginform").style.display = "none";
  const f = document.getElementById("setupform");
  f.style.display = "";
  document.getElementById("setupstep").textContent = `Steg ${step} av ${total}: ${title}`;
  document.getElementById("setupbody").innerHTML = bodyHtml;
  document.getElementById("setuperr").textContent = "";
  document.getElementById("setupok").textContent = "";
  const btn = document.getElementById("setupbtn");
  btn.textContent = btnText;
  btn.disabled = false;
  f.onsubmit = async (e) => {
    e.preventDefault();
    btn.disabled = true;
    document.getElementById("setuperr").textContent = "";
    try { await onSubmit(); } catch (err) { document.getElementById("setuperr").textContent = err.message || String(err); btn.disabled = false; }
  };
  const first = f.querySelector("input"); if (first) first.focus();
}

function hideSetup() {
  document.getElementById("setupform").style.display = "none";
  document.getElementById("loginform").style.display = "";
}

async function postJSON(path, body) {
  const r = await fetch(path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const err = new Error(j.detail || j.error || r.statusText || `Servern svarade med fel ${r.status}`); err.data = j; throw err; }
  return j;
}

function setupPassword(total, needsCode) {
  mountLangSelect("setuplang", true);
  showSetup(1, total, "välj lösenord",
    `<div class="note">Lösenordet skyddar webben och mobilappen. Logga in med det sedan (användarnamn behövs inte).${helpBtn("setup_password")}</div>
     ${needsCode ? `<div class="note">Engångskoden står i EnergyWizards serverlogg (docker compose logs / tilläggets logg i Home Assistant), så att ingen annan på nätverket hinner välja lösenord före dig.</div>
     <input type="text" id="s_code" placeholder="Engångskod från serverloggen" autocomplete="one-time-code" required>` : ""}
     <input type="password" id="s_pw" placeholder="Lösenord, minst 8 tecken" autocomplete="new-password" required minlength="8">
     <input type="password" id="s_pw2" placeholder="Samma lösenord igen" autocomplete="new-password" required>`,
    "Spara lösenord", async () => {
      const a = document.getElementById("s_pw").value, b = document.getElementById("s_pw2").value;
      if (a !== b) throw new Error("Lösenorden är inte lika.");
      const codeEl = document.getElementById("s_code");
      await postJSON("api/setup/password", { password: a, setup_code: codeEl ? codeEl.value : "" });
      boot();
    });
}

function setupDevices(total) {
  // Steg 3 visades aldrig (punkt 14): efter lösenord + Home Assistant
  // ska användaren se att prylarna väljs härnäst, i samma flöde.
  showSetup(total, total, "välj dina prylar",
    `<div class="note">Nu letar EnergyWizard i Home Assistant efter värmepump, bilar, laddare, solceller och mätare och föreslår vad som ska styras. Du bekräftar förslagen - inget styrs skarpt förrän du själv slår på det efter verifieringen.</div>`,
    "Sök i mitt hem", async () => {
      hideSetup();
      showShell();
      openPage("installningar");
    });
}

function setupHA(total, prev, invalidEnv) {
  showSetup(2, total, "koppla Home Assistant",
    `${invalidEnv ? `<div class="note"><b>${esc(I18N.tr("HA-adressen i .env är ogiltig och räknas som inte ifylld"))} (<span data-noi18n>${esc(invalidEnv.var)}=${esc(invalidEnv.value)}</span>).</b> ${esc(I18N.tr("Fyll i rätt adress och token här nedan, eller rätta .env och starta om."))}</div>` : ""}
     <div class="note">EnergyWizard läser och styr allt via Home Assistant. Detta kan du ändra senare under Inställningar.${helpBtn("setup_ha")}</div>
     <input type="text" id="s_url" placeholder="Adress, t.ex. 192.168.1.10 eller http://homeassistant.local:8123" value="${esc(prev || "")}" required>
     <div class="note" id="s_found" hidden></div>
     <input type="password" id="s_tok" placeholder="Token" required>
     <details class="note"><summary>Var hittar jag token?</summary>
       I Home Assistant: klicka på ditt namn längst ner till vänster, välj fliken <b>Säkerhet</b>,
       scrolla längst ner till <b>Långlivade åtkomsttoken</b> och tryck <b>Skapa token</b>. Kopiera den och klistra in här.
     </details>
     <details class="note"><summary>Vad skickas till utvecklaren?</summary>
       <p style="margin:6px 0">En gång per dygn: vilken utrustning du har (drivrutin, märke och modell), priskälla och land, ungefärliga storlekar, inne-/utetemperatur i hela grader. Vid fel: var i koden + feltyp. Om felsökningsutdrag är på (standard) skickas också ett sanerat loggutdrag utan entiteter/IP. Du kan stänga av utdraget under Inställningar. Felen blir auto-ärenden på GitHub. Aldrig namn, adress eller entitets-id.</p><p style="margin:6px 0">Grundtelemetrin är på i EnergyWizards byggen. Koden är AGPL-3.0.</p>
     </details>
     <div class="note" style="margin-top:10px"><b>Anonym felrapportering är på</b> <span>från början: en gång per dygn bara felkoder ur en fast lista, typer av utrustning, version och elområde, från ett slumpat id som inte hör ihop med något annat. Ingenting skickas förrän du sett exakt innehåll under Inställningar → Appen. Exempel på hur en rapport ser ut:</span>
       <pre data-noi18n style="white-space:pre-wrap;font-size:.8rem;margin:6px 0">{"findings": [{"code": "spa_enabled_without_entities", "equipment": "spa"}], "equipment": ["heat_pump", "spa"], "version": "1.2.3", "price_area": "SE3"}</pre>
       <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="s_gl" checked> <span>Skicka anonym felrapportering (stäng av här eller senare med ett tryck)</span></label></div>`,
    "Testa och spara", async () => {
      const j = await postJSON("api/setup/ha", { url: document.getElementById("s_url").value, token: document.getElementById("s_tok").value });
      // #986: bara avstängningen sparas här. Lämnas den på skickas ändå
      // ingenting förrän exakt nästa rapport visats i Inställningar —
      // exemplet i guiden är inte den exakta rapporten och får aldrig
      // markeras som visad.
      if (!document.getElementById("s_gl").checked) {
        try { await postJSON("api/genomlysning", { enabled: false }); } catch (e) {}
      }
      document.getElementById("setupok").textContent = j.message || "Kopplat!";
      setTimeout(boot, 900);
    });
  if (!prev) suggestHomeAssistant();
}

// #1013: hittas Home Assistant i nätet fylls adressen i, och länken går direkt till tokensidan.
async function suggestHomeAssistant() {
  let d;
  try { d = await api("api/setup/ha-suggest"); } catch (e) { return; }
  const f = d && d.found, url = document.getElementById("s_url"), box = document.getElementById("s_found");
  if (!f || !url || !box || url.value) return;
  url.value = f.url;
  box.hidden = false;
  box.innerHTML = `${esc(I18N.tr("Hittade Home Assistant i nätet"))}: <b data-noi18n>${esc(f.url)}</b>. ` +
    `<a href="${esc(f.token_page)}" target="_blank" rel="noopener">${esc(I18N.tr("Öppna tokensidan i Home Assistant"))}</a>`;
}

function showRunningVersion(running, status = "unknown") {
  const badge = document.getElementById("running-version");
  if (!running || ["dev", "local", "unknown"].includes(String(running).toLowerCase())) { badge.hidden = true; return; }
  const labels = {
    up_to_date: "Du kör senaste versionen",
    update_available: "Ny version tillgänglig",
    unknown: "Versionsstatus okänd",
  };
  const label = `${running} · ${I18N.tr(labels[status] || labels.unknown)}`;
  const shown = /^[0-9a-f]{40}$/.test(running) ? running.slice(0, 7) : running;
  badge.textContent = (status === "update_available" ? "⬆ v" : "v") + shown + (status === "up_to_date" ? " ✓" : "");
  badge.style.cursor = status === "update_available" ? "pointer" : "";
  badge.onclick = status === "update_available" ? () => {
    const b = document.getElementById("updnow");
    if (b) b.click(); else openPage("system");
  } : null;
  badge.dataset.running = running;
  badge.dataset.status = status;
  badge.title = label;
  badge.setAttribute("aria-label", label);
  badge.hidden = false;
}

async function refreshRunningVersion() {
  if (document.hidden || !document.getElementById("shell").classList.contains("on")) return;
  const badge = document.getElementById("running-version");
  try {
    const version = await api("api/version");
    showRunningVersion(version.running || badge.dataset.running, version.status);
  } catch (_) {
    showRunningVersion(badge.dataset.running);
  }
}

async function boot() {
  const st = await setupStatus();
  const total = st && st.supervisor ? 2 : 3;
  if (st && st.needs_password) { setupPassword(total, !!st.needs_setup_code); return; }
  try {
    const me = await api("api/me");
    if (!me.role) { showLogin(); return; }
    hideSetup();
    PAGES = me.pages;
    moneyCurrency = me.currency || "SEK";
    moneySymbol = me.currency_symbol || "kr";
    houseTimezone = me.timezone || null;
    if (st && me.role === "owner" && !st.ha_ok && !st.supervisor) { setupHA(total, st.ha_url, st.ha_invalid_env); return; }
    showShell();
    showRunningVersion(me.version);
    const hid = document.getElementById("house-id");
    if (hid && me.house_id) { hid.hidden = false; hid.textContent = "hus " + me.house_id;
      hid.onclick = () => { navigator.clipboard && navigator.clipboard.writeText(me.house_id); toast("Hus-ID kopierat: " + me.house_id); }; }
    refreshRunningVersion();
    if (me.role === "owner") showSponsorBanner();
    if (st && me.role === "owner" && !st.devices_chosen) { setupDevices(total); return; }
    // Flottkonto (#265): default_page=installationer — aldrig ägarens översikt.
    // #774: #/ekonomi öppnar den sidan, och webbläsarens bakåtknapp följer med.
    openPage(pageIdFromHash(location.hash) || me.default_page || (me.mode === "fleet" ? "installationer" : "oversikt"));
  } catch (e) { showLogin(); }
}

document.getElementById("loginform").onsubmit = async (e) => {
  e.preventDefault();
  const err = document.getElementById("loginerr");
  err.textContent = "";
  try {
    await api("api/login", { method: "POST", body: JSON.stringify({ user: document.getElementById("user").value, password: document.getElementById("pw").value }) });
    boot();
  } catch (e) { err.textContent = userErr(e) === "Servern svarade inte som väntat just nu. Försök igen om en stund." ? "Fel användarnamn eller lösenord" : userErr(e); }
};

document.getElementById("logoutbtn").onclick = async () => { await api("api/logout", { method: "POST" }); showLogin(); };

function closeMobileMenu() {
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebarbackdrop").classList.remove("open");
}
document.getElementById("menubtn").onclick = () => {
  document.getElementById("sidebar").classList.toggle("open");
  document.getElementById("sidebarbackdrop").classList.toggle("open");
};
document.getElementById("sidebarbackdrop").onclick = closeMobileMenu;

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("hashchange", () => {
    if (location.hash === ignoreHash) { ignoreHash = ""; return; }
    const id = pageIdFromHash(location.hash);
    if (!id || !document.getElementById("shell").classList.contains("on")) return;
    openPage(id, { fromHash: true });
  });
}

boot();
setInterval(refreshRunningVersion, 60000);
