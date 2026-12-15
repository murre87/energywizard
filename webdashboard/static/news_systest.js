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
      ${(i.items || []).map(([t, x]) => `<div style="margin:10px 0"><b>${esc(t)}</b><div class="note" style="margin-top:2px">${esc(x)}</div></div>`).join("")}</div>`).join("")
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
    body = `<div class="note" style="margin-bottom:6px"><span>Testet pågår. Låt installationen vara, det tar några minuter.</span></div>${reads ? `<div style="margin-top:8px"><b>Läsningar</b></div>${reads}` : ""}${steps ? `<div style="margin-top:8px"><b>Styrning</b></div>${steps}` : ""}`;
  } else if (st && (st.state === "done" || st.state === "failed")) {
    body = `<div style="font-weight:700;margin-bottom:6px">${esc(st.summary || "")}</div>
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
