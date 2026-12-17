// Nyheter, veckobrev och "Testa ditt system" (utbrutna ur webdashboard/static/app.js).
async function renderNyheter() {
  const main = document.getElementById("main");
  main.innerHTML = `<div class="placeholder">Laddar…</div>`;
  let d;
  try { d = await api("api/news/issues?lang=" + ((window.I18N && I18N.lang) || "sv")); }
  catch (e) { main.innerHTML = `<div class="card"><h2 style="margin:0 0 8px">Nyheter</h2><div class="note"><span>Kunde inte hämta nyheterna just nu.</span></div></div>`; return; }
  const issues = d.issues || [];
  const cards = issues.length ? issues.map((i) => `<div class="card" style="margin-bottom:16px" data-noi18n><h2 style="margin:0 0 4px">${esc(I18N.tr("Vecka"))} ${esc(String(i.id).split("-w")[1] || "")}${i.period ? ` · ${esc(i.period)}` : ""}</h2>
      ${i.versions ? `<div class="note" style="margin-bottom:10px">${esc(I18N.tr("version"))} ${esc(i.versions)}</div>` : ""}
      ${(i.items || []).map(([t, x]) => `<div style="margin:10px 0"><b>${esc(t)}</b><div class="note" style="margin-top:2px">${esc(x).replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>')}</div></div>`).join("")}</div>`).join("")
    : `<div class="card"><h2 style="margin:0 0 8px">Nyheter</h2><div class="note"><span>Inga veckobrev ännu. Det första kommer på en torsdag kl 11.</span></div></div>`;
  main.innerHTML = `<div id="newscard-top"></div>${cards}`;
  newsCard(document.getElementById("newscard-top"), {});
}

async function newsCard(host, opts) {
  if (!host) return;
  opts = opts || {};
  let st;
  try { st = await api("api/news"); } catch (e) { host.innerHTML = ""; return; }
  if (opts.guide && (st.status !== "none")) { host.innerHTML = ""; return; }                // redan anmäld: inget extra steg i guiden
  const em = esc(st.email || "");
  const body = st.status === "confirmed"
    ? `<div class="note"><span>Du får veckobrevet till</span> <b data-noi18n>${em}</b> <span>varje torsdag kl 11.</span></div><div style="margin-top:8px"><button class="icobtn" id="newscancel">Avsluta prenumerationen</button></div>`
    : st.status === "pending"
      ? `<div class="note"><span>Vi har skickat ett mejl till</span> <b data-noi18n>${em}</b><span>. Klicka på länken i mejlet för att bekräfta. Hittar du det inte, titta i skräpposten.</span></div><div style="margin-top:8px"><button class="icobtn" id="newscancel">Ändra adress</button></div>`
      : `<div class="note" style="margin-bottom:8px"><span>En kort sammanfattning av nyheterna i EnergyWizard, varje torsdag kl 11. Du skriver bara in din e-postadress och bekräftar via ett mejl. Du kan avsluta när du vill med länken i varje brev.</span></div>
         <div style="display:flex;gap:8px;flex-wrap:wrap"><input id="newsmail" type="email" inputmode="email" autocomplete="email" placeholder="din@epost.se" style="flex:1;min-width:200px"><button class="icobtn" id="newssub">Anmäl</button></div>
         <div class="note" style="margin-top:8px"><span>Personuppgiftsansvarig är EnergyWizards skapare. Adressen används bara för veckobrevet, lämnas inte vidare och raderas när du avslutar. Den kopplas inte till telemetrin.</span></div>`;
  host.innerHTML = `<div class="card" style="margin-bottom:16px"><h2 style="margin:0 0 8px">${opts.guide ? "Valfritt: få nyheterna via e-post" : "Veckobrev med nyheter"}</h2>${body}<div id="newsmsg" class="note" style="margin-top:6px;color:var(--bad)"></div></div>`;
  const msg = (t) => { const m = document.getElementById("newsmsg"); if (m) m.textContent = window.I18N ? I18N.tr(t) : t; };
  const sub = document.getElementById("newssub");
  if (sub) sub.onclick = async () => {
    sub.disabled = true;
    try { await postJSON("api/news/subscribe", { email: (document.getElementById("newsmail") || {}).value || "", lang: (window.I18N && I18N.lang) || "sv" }); newsCard(host, opts); }
    catch (e) { msg(e.message || "Kunde inte anmäla."); sub.disabled = false; }
  };
  const cancel = document.getElementById("newscancel");
  if (cancel) cancel.onclick = async () => {
    cancel.disabled = true;
    try { await postJSON("api/news/cancel", {}); newsCard(host, opts); } catch (e) { msg(e.message || "Kunde inte avsluta."); cancel.disabled = false; }
  };
}

let sysTestTimer = null;
const SYS_ICON = { ok: "✅", warn: "⚠️", fail: "❌" };
function sysReadsHtml(reads) {
  return (reads || []).map((g) => {
    const n = g.items.length, ok = g.items.filter((i) => i.status === "ok").length;
    return `<details${g.worst !== "ok" ? " open" : ""} style="margin:4px 0"><summary style="cursor:pointer">${SYS_ICON[g.worst] || ""} <b>${esc(g.device)}</b> <span class="note" data-noi18n>${ok}/${n}</span></summary>
      ${g.items.map((i) => `<div class="setrow" style="padding:3px 0 3px 22px;gap:10px"><span>${SYS_ICON[i.status] || ""} <span>${esc(i.label)}</span></span> <span class="note">${esc(i.note || "")}</span></div>`).join("")}</details>`;
  }).join("");
}

async function systemTestCard(host, opts) {
  if (!host) return;
  opts = opts || {};
  clearTimeout(sysTestTimer);
  let d;
  try { d = await api("api/system_test"); } catch (e) { host.innerHTML = ""; return; }
  const st = opts.fresh ? null : (d.status || null), running = !opts.fresh && (!!(st && st.state === "running") || d.requested);
  const icon = (r) => r.ok === true ? "✅" : r.ok === false ? "❌" : "➖";
  const steps = ((st && st.steps) || []).map((r) => `<div class="setrow" style="gap:10px"><span>${icon(r)} <b>${esc(r.name)}</b></span> <span class="note">${esc(r.note || "")}</span></div>`).join("");
  const reads = sysReadsHtml(st && st.reads);
  let body;
  if (running) {
    const doneSteps = ((st && st.steps) || []).length, totalSteps = (d.tests || []).filter((t) => t.eligible).length;
    const pct = reads && totalSteps ? Math.min(95, 30 + Math.round(65 * doneSteps / totalSteps)) : reads ? 60 : 15;
    const nowWhat = steps ? "Provar styrningen" : reads ? "Läser av enheterna" : "Startar testet";
    body = `<div style="font-weight:700;margin-bottom:6px">⏳ <span>Testet pågår</span> — <span>${nowWhat}</span></div>
      <div role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" style="height:12px;border-radius:6px;background:var(--line);overflow:hidden;margin-bottom:8px"><div style="height:100%;width:${pct}%;background:var(--acc);transition:width .6s"></div></div>
      <div class="note" style="margin-bottom:6px"><span>Låt installationen vara, det tar några minuter. Sidan uppdateras själv.</span></div>${reads ? `<div style="margin-top:8px"><b>Läsningar</b></div>${reads}` : ""}${steps ? `<div style="margin-top:8px"><b>Styrning</b></div>${steps}` : ""}`;
  } else if (st && (st.state === "done" || st.state === "failed")) {
    const allItems = (st.reads || []).flatMap((g) => g.items || []);
    const nWarn = allItems.filter((i) => i.status === "warn").length, nFail = allItems.filter((i) => i.status === "fail").length;
    const nBadSteps = ((st.steps) || []).filter((r) => r.ok === false).length;
    body = `<div style="font-weight:700;font-size:1.05rem;margin-bottom:6px">${nFail || nBadSteps ? "❌" : nWarn ? "⚠️" : "✅"} <span>Testet är klart</span>${nWarn ? ` — ${nWarn} <span>varningar</span>` : ""}${nFail ? ` — ${nFail} <span>fel</span>` : ""}</div>
      <div role="progressbar" aria-valuenow="100" aria-valuemin="0" aria-valuemax="100" style="height:12px;border-radius:6px;background:var(--line);overflow:hidden;margin-bottom:8px"><div style="height:100%;width:100%;background:${nFail || nBadSteps ? "var(--bad,#e74c3c)" : "var(--acc)"}"></div></div>
      <div style="font-weight:700;margin-bottom:6px">${esc(st.summary || "")}</div>
      ${reads ? `<div style="margin-top:8px"><b>Läsningar</b></div>${reads}` : ""}${steps ? `<div style="margin-top:8px"><b>Styrning</b></div>${steps}` : ""}
      ${steps ? '<div class="note" style="margin-top:6px"><span>Det som ändrades under testet har satts tillbaka.</span></div>' : ""}
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px"><button class="icobtn" id="systestagain">Kör om testet</button><button class="icobtn" id="systestsend">Skicka resultatet till utvecklaren</button></div><div class="note" id="systestref"></div>`;
  } else {
    const boxes = (d.tests || []).map((t) => `<label style="display:flex;gap:8px;align-items:flex-start;padding:4px 0;${t.eligible ? "" : "opacity:.55"}"><input type="checkbox" class="systestpick" data-id="${esc(t.id)}" ${t.eligible ? "checked" : "disabled"}><span><span data-noi18n>${esc(t.label)}</span>${t.eligible ? "" : `<span class="note" style="display:block" data-noi18n>${esc(t.reason || "")}</span>`}</span></label>`).join("");
    body = `<div style="margin-bottom:8px">${opts.guide ? "Installationen och alla dina val är sparade. " : ""}Som sista steg kontrollerar EnergyWizard allt du har valt. Först läser den av alla valda enheter och sensorer, utan att ändra något. Sedan kan den prova styrningen av det du kryssar i nedan, och sätter tillbaka allt den ändrat.</div>
      ${boxes ? `<div style="margin:8px 0"><b>Styrtester</b>${boxes}</div>` : `<div class="note" style="margin:8px 0"><span>Inga styrbara enheter är valda, så bara läsningarna kontrolleras.</span></div>`}
      <div class="note" style="margin-bottom:10px"><span>Du kan hoppa över det och göra det senare under System. Det tar några minuter och skickar riktiga kommandon även i skuggläge, men bara för det du kryssat i.</span></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="icobtn" id="systestgo">Starta testet</button>${opts.guide ? '<button class="icobtn" id="systestskip">Hoppa över</button>' : ""}</div>`;
  }
  host.innerHTML = `<div class="card" style="margin-bottom:16px;${opts.guide ? "border-color:var(--acc)" : ""}"><h2 style="margin:0 0 8px">${opts.guide ? "Sista steget: testa ditt system" : "Testa ditt system"}</h2>${body}</div>`;
  const again = document.getElementById("systestagain");
  if (again) again.onclick = () => { host.innerHTML = ""; systemTestCard(host, Object.assign({}, opts, { fresh: true })); };
  const go = document.getElementById("systestgo");
  if (go) go.onclick = async () => {
    const picked = [...host.querySelectorAll(".systestpick:checked")].map((x) => x.dataset.id);
    const hasControl = picked.length > 0;
    if (hasControl && !confirm("Testet skickar riktiga kommandon till det du kryssat i, även i skuggläge, och sätter tillbaka allt efteråt. Fortsätta?")) return;
    go.disabled = true;
    try { await postJSON("api/system_test/start", { confirm: true, tests: picked }); } catch (e) { alert(e.message || "Kunde inte starta testet"); }
    setTimeout(() => systemTestCard(host, Object.assign({}, opts, { fresh: false })), 3000);
  };
  const skip = document.getElementById("systestskip");
  if (skip) skip.onclick = () => { host.innerHTML = ""; };
  const send = document.getElementById("systestsend");
  if (send) send.onclick = async () => {
    send.disabled = true;
    try { const r = await postJSON("api/support/send", {}); document.getElementById("systestref").innerHTML = `Skickat. Din referens: <b data-noi18n>${esc(r.ref || "")}</b>. Skriv den i ett ärende på GitHub.`; }
    catch (e) { document.getElementById("systestref").textContent = "Kunde inte skicka."; send.disabled = false; }
  };
  if (running) sysTestTimer = setTimeout(() => { if (document.body.contains(host)) systemTestCard(host, opts); }, 4000);
}

// Kundportalen/optimeringsmotorn: frivillig registrering med e-post (mjuka incitament).
// Förklarar på vanlig svenska vad man får - aldrig "MPC" som säljord. Döljbar, visas inte
// för den som redan registrerat sig. Grunden fungerar utan registrering.
async function portalCard(main) {
  if (!main || document.getElementById("portalcard")) return;
  let st;
  try { st = await api("api/portal"); } catch (e) { return; }
  if (!st || st.entitled || st.registered || st.dismissed) return;
  main.insertAdjacentHTML("beforeend", `<div class="card" id="portalcard" style="margin-top:16px">
    <h2 style="margin:0 0 8px">Få den smarta planeringen för ditt hus</h2>
    <div class="note" style="margin-bottom:8px"><span>Registrera dig gratis med din e-postadress så planerar EnergyWizard värmen innan kylan kommer: huset förvärms på billig el i stället för att köra tillsats på dyr el, och batteri, bil och varmvatten optimeras i en och samma plan. Alla förbättringar av planeringen sker i molnet och når dig automatiskt, utan att du behöver uppdatera något hemma. Du får också besparingsrapporter och larm om något slutar fungera. Registrerade får dessutom lampmenyn: välj lampor, gör grupper och sätt scheman för tändning och släckning.</span></div>
    <div class="note" style="margin-bottom:8px"><span>Det du redan har fortsätter fungera utan registrering: drivrutiner, dashboard och säkerhetsspärrar ligger kvar lokalt hos dig. Registreringen är frivillig och gratis under den öppna betan.</span></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap"><input id="portalmail" type="email" inputmode="email" autocomplete="email" placeholder="din@epost.se" style="flex:1;min-width:200px"><button class="icobtn" id="portalreg">Registrera mig gratis</button><button class="icobtn" id="portaldismiss">Inte nu</button></div>
    <div class="note" style="margin-top:8px"><span>Adressen används bara för ditt konto och viktiga meddelanden om tjänsten, lämnas inte vidare och säljs aldrig.</span></div>
    <div id="portalmsg" class="note" style="margin-top:6px;color:var(--bad)"></div></div>`);
  const msg = (t) => { const m = document.getElementById("portalmsg"); if (m) m.textContent = window.I18N ? I18N.tr(t) : t; };
  const reg = document.getElementById("portalreg");
  reg.onclick = async () => {
    reg.disabled = true;
    try {
      await postJSON("api/portal/register", { email: (document.getElementById("portalmail") || {}).value || "" });
      const card = document.getElementById("portalcard");
      if (card) card.innerHTML = `<h2 style="margin:0 0 8px">Klart, du är registrerad</h2><div class="note"><span>Den smarta planeringen är nu kopplad till ditt hus. Förbättringar av planeringen når dig automatiskt i molnet.</span></div>`;
    } catch (e) { msg(e.message || "Registreringen gick inte igenom. Försök igen senare."); reg.disabled = false; }
  };
  document.getElementById("portaldismiss").onclick = async () => {
    try { await postJSON("api/portal/dismiss", {}); } catch (e) { /* dölj ändå lokalt */ }
    const card = document.getElementById("portalcard");
    if (card) card.remove();
  };
}

// Beslutet efter 14 dygn i skuggläge (variant A "Beslutet först", shadow_report.py):
// beslutet överst - så här mycket hade styrningen sparat, tydligt märkt simulering
// med intervall, aldrig fakta. Styrning separat från solel och elstöd, total nytta
// labelad. Väg vidare: Granska verifieringen (#953) eller stanna 14 dygn till.
// Efter beslutet gäller 30/60-rapporten nedan som förut. Klarspråk, aldrig "MPC".
async function shadowDecisionCard(slot, st) {
  const d = st.decision, u = moneyUnit();
  const row = (label, val) => `<div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:4px 0;border-top:1px solid var(--line,#d7e3ef)"><span>${label}</span><b>${val}</b></div>`;
  let body;
  if (d.insufficient_data) {
    body = `<div class="note" style="margin-bottom:8px"><span>EnergyWizard har räknat i 14 dygn men har för lite mätdata för en ärlig siffra än.</span> <span>Stanna i skuggläge 14 dygn till så räknar den vidare, eller granska verifieringen och slå på skarp styrning ändå.</span></div>`;
  } else {
    const comfort = d.comfort && (d.comfort.indoor_min != null || d.comfort.indoor_max != null)
      ? `<span>Komfortgränserna du satt, ${d.comfort.indoor_min ?? "–"}–${d.comfort.indoor_max ?? "–"} °C inne, hade gällt hela perioden.</span>`
      : `<span>Komfortgränser sätter du i verifieringen innan skarp styrning startar.</span>`;
    body = `
    <div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin:4px 0">
      <span style="font-size:2rem;font-weight:800;color:var(--acc)">ca ${Math.round(d.steering_14d_kr)} ${u}</span>
      <span class="note"><span>hade styrningen sparat på 14 dygn</span> (${Math.round(d.steering_14d_low_kr)}–${Math.round(d.steering_14d_high_kr)} ${u} <span>med osäkerhet</span>)</span>
    </div>
    <div class="note" style="margin-bottom:8px"><span>Det motsvarar ca ${Math.round(d.steering_monthly_low_kr)}–${Math.round(d.steering_monthly_high_kr)} ${u}/mån.</span> <span>Räknat på ${d.counted_days} räknade dygn mot ett vanligt hushåll utan styrning.</span> <span>EnergyWizard har ännu inte styrt något i skuggläget.</span></div>
    ${row(`<span>Styrning (simulering)</span>`, `ca ${Math.round(d.steering_14d_kr)} ${u}`)}
    ${row(`<span>Solel, räknas separat</span>`, `ca ${Math.round(d.solar_14d_kr)} ${u}`)}
    ${row(`<span>Elstöd, räknas separat</span>`, `ca ${Math.round(d.support_14d_kr)} ${u}`)}
    ${row(`<span>Total nytta (styrning + solel, utan elstöd)</span>`, `ca ${Math.round(d.total_benefit_14d_kr)} ${u}`)}
    <div class="note" style="margin:8px 0"><span>Komforten hålls:</span> ${comfort} <span>I skuggläge har EnergyWizard inte styrt, så komforten hittills är husets egen.</span></div>
    <div id="shadowdecisiontimeline" class="note" style="margin-bottom:8px"></div>`;
  }
  const verifyBtn = st.forced_by_env ? "" : `<button class="icobtn" id="shadowdecisionverify" style="font-weight:700">⚡ Granska verifieringen och slå på skarpt</button>`;
  const envNote = st.forced_by_env ? `<div class="note" style="margin-bottom:8px"><span>Skuggläget är påslaget med SHADOW_MODE i miljön och kan inte stängas av härifrån.</span></div>` : "";
  slot.innerHTML = `<div class="card" id="shadowreportcard" style="margin-bottom:16px;border-color:var(--acc)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <h2 style="margin:0">🕶️ <span>14 dygn i skuggläge – dags att bestämma</span></h2>
      <span style="font-size:.75rem;font-weight:700;letter-spacing:.04em;border:1.5px solid var(--acc);color:var(--acc);border-radius:999px;padding:2px 10px">SIMULERING</span>
    </div>
    ${body}${envNote}
    <div style="display:flex;gap:8px;flex-wrap:wrap">${verifyBtn}<button class="icobtn" id="shadowdecisionextend">Stanna i skuggläge 14 dygn till</button><button class="icobtn" id="shadowreportdismiss">Inte nu</button></div>
  </div>`;
  const dismiss = document.getElementById("shadowreportdismiss");
  if (dismiss) dismiss.onclick = async () => {
    try { await postJSON("api/shadow-report/dismiss", {}); } catch (e) { /* dölj ändå lokalt */ }
    slot.innerHTML = "";
  };
  const extend = document.getElementById("shadowdecisionextend");
  if (extend) extend.onclick = async () => {
    extend.disabled = true;
    try {
      const r = await postJSON("api/shadow-report/extend", {});
      const when = r && r.decision_due_ts ? new Date(r.decision_due_ts * 1000).toLocaleDateString() : "";
      slot.innerHTML = `<div class="card" style="margin-bottom:16px;border-color:var(--acc)"><div class="note"><span>Klart – du stannar i skuggläge. Beslutet återkommer om 14 dygn</span>${when ? ` (${esc(when)})` : ""}.</div></div>`;
    } catch (e) { extend.disabled = false; toast(e.message || "Kunde inte förlänga skuggläget"); }
  };
  const verify = document.getElementById("shadowdecisionverify");
  if (verify) verify.onclick = () => { if (window.openVerification) window.openVerification(); };
  // Tidslinje: det senaste EnergyWizard hade gjort. Planklockan på Översikt
  // visar planen timme för timme framåt - den dupliceras inte här.
  const tl = document.getElementById("shadowdecisiontimeline");
  if (tl) {
    try {
      const sh = await api("api/shadow");
      const acts = (sh && sh.actions || []).slice(0, 5);
      if (acts.length) tl.innerHTML = `<b><span>Senast hade EnergyWizard gjort:</span></b>` +
        acts.map((a) => `<div style="display:flex;gap:10px;flex-wrap:wrap;padding:2px 0"><span data-noi18n>${esc(String(a.ts || "").slice(5, 16))}</span><span data-noi18n>${esc(a.what || "")}</span></div>`).join("");
    } catch (e) { /* tidslinjen är ett plus, aldrig ett krav */ }
  }
}

// Skugglägesrapporten (shadow_report.py): efter 30 räknade dygn i skuggläge, uppdaterad
// vid 60. Samma siffror som Sparat-kortet: styrningen är huvudvärdet, total nytta inkl.
// solel separat, solel/elstöd egna poster. Klarspråk, aldrig "MPC". Döljbar med "Inte nu".
async function shadowReportCard(tries = 0) {
  const slot = document.getElementById("shadowreportslot");
  if (!slot || document.getElementById("shadowreportcard")) return;
  let st;
  try { st = await api("api/shadow-report"); } catch (e) { return; }
  if (!st || !st.active || st.dismissed) return;
  if (st.decision && st.pending && st.decision.insufficient_data && tries < 6) {
    setTimeout(() => shadowReportCard(tries + 1), 3000); return;   // cachen värms: visa inte "för lite data" i onödan
  }
  if (st.decision) { await shadowDecisionCard(slot, st); return; }   // beslutet först
  const r = st.report;
  if (!r && st.decision_due_ts && !st.due_reached) {
    // Skuggläge med utgångsdatum: säg när beslutet kommer, lova inget utskick.
    const when = new Date(st.decision_due_ts * 1000).toLocaleDateString();
    slot.innerHTML = `<div class="card" id="shadowreportcard" style="margin-bottom:16px">
      <div class="note">🕶️ <span>Skuggläget har ett utgångsdatum:</span> <b data-noi18n>${esc(when)}</b> <span>(${st.days_left} dygn kvar). Då visas beslutet här – en simulering av vad styrningen hade sparat – och du väljer att granska verifieringen eller stanna 14 dygn till.</span></div>
    </div>`;
    return;
  }
  if (!r) {  // besparingscachen värms upp i bakgrunden - prova igen en stund
    if (st.pending && tries < 6) setTimeout(() => shadowReportCard(tries + 1), 3000);
    return;
  }
  const u = moneyUnit();
  const steering = Math.round(r.steering_monthly_kr), total = Math.round(r.total_monthly_kr);
  const first = r.estimated
    ? `Vi har räknat på ${r.days} dygn i ditt hus. Styrningsbesparingen uppskattas till ca ${steering} ${u}/mån, räknat mot ett vanligt hushåll utan styrning.`
    : `Vi har räknat på ${r.days} dygn i ditt hus. Styrningsbesparingen är ca ${steering} ${u}/mån, räknat mot ett vanligt hushåll utan styrning.`;
  const sharpBtn = st.forced_by_env ? "" : `<button class="icobtn" id="shadowreportsharp" style="font-weight:700">⚡ Slå på skarp styrning</button>`;
  slot.innerHTML = `<div class="card" id="shadowreportcard" style="margin-bottom:16px;border-color:var(--acc)">
    <h2 style="margin:0 0 8px">📊 Din rapport efter ${r.milestone} dygn i skuggläge</h2>
    <div class="note" style="margin-bottom:8px"><span>${first}</span> <span>Total nytta inkl. solel är ca ${total} ${u}/mån, där solel och elstöd räknas separat.</span></div>
    <div class="note" style="margin-bottom:8px"><span>EnergyWizard har ännu inte styrt något i skuggläget.</span> <span>Öppna EnergyWizard och slå på skarp styrning så börjar den flytta värme, laddning och varmvatten till billiga timmar automatiskt.</span> <span>Registrerar du dig gratis får du dessutom den smarta planeringen som förbättras i molnet.</span> <span>Grunden fungerar utan registrering.</span></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">${sharpBtn}<button class="icobtn" id="shadowreportdismiss">Inte nu</button></div>
  </div>`;
  const dismiss = document.getElementById("shadowreportdismiss");
  if (dismiss) dismiss.onclick = async () => {
    try { await postJSON("api/shadow-report/dismiss", {}); } catch (e) { /* dölj ändå lokalt */ }
    slot.innerHTML = "";
  };
  const sharp = document.getElementById("shadowreportsharp");
  if (sharp) sharp.onclick = async () => {
    if (!confirm(I18N.tr("Vill du stänga av skuggläget och slå på skarp styrning? EnergyWizard börjar då styra dina inkopplade enheter automatiskt."))) return;
    sharp.disabled = true;
    try {
      await postJSON("api/shadow", { active: false });
      slot.innerHTML = "";
      const banner = document.getElementById("shadowslot");
      if (banner) banner.innerHTML = "";
      toast("Skarp styrning är nu på!");
    } catch (e) {
      sharp.disabled = false;
      toast(e.message || "Kunde inte ändra skuggläget");
    }
  };
}
