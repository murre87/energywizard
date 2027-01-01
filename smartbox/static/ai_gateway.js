// Gemensam MCP-gateway (2027-01-01): samma kort i appen (ewapp) och webben
// (webdashboard), under per-hus-kortet. Visar den gemensamma adressen,
// parningskod, steg per AI och anslutna assistenter med återkallande.
// Bara ägaren — servern (ewapp /api/ai/gateway) vägrar alla andra.
(function () {
  "use strict";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>\"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '\"': "&quot;", "'": "&#39;" }[c]));
  const tr = (s) => (window.I18N && I18N.tr ? I18N.tr(s) : s);
  const day = (ts) => ts ? new Date(ts * 1000).toLocaleDateString(
    ((window.I18N && window.I18N.locale) || "sv-SE")) : "–";
  const when = (ts) => ts ? new Date(ts * 1000).toLocaleString(
    ((window.I18N && window.I18N.locale) || "sv-SE")) : "–";

  // Ärliga steg per AI: där anpassad MCP ännu inte finns för alla konton
  // (Gemini) eller stegen inte är verifierade av oss (Antigravity) står det.
  const AIS = [
    ["Claude", [
      "Öppna Claude och gå till Inställningar, sedan Connectors.",
      "Välj Lägg till anpassad connector och klistra in adressen nedan.",
      "Tryck Anslut och skriv parningskoden på sidan som öppnas."]],
    ["ChatGPT", [
      "Öppna ChatGPT och gå till Inställningar, sedan Appar eller Connectors.",
      "Välj att lägga till en anpassad MCP-server och klistra in adressen nedan.",
      "Om valet saknas tillåter ditt konto eller din arbetsyta ännu inte anpassade MCP-servrar."]],
    ["Gemini", [
      "Gemini tillåter ännu inte anpassade MCP-servrar för alla konton.",
      "Om din Gemini har anslutna appar med anpassad MCP, klistra in adressen nedan där.",
      "Saknas valet går det inte att ansluta Gemini ännu — använd en annan AI så länge."]],
    ["Cursor", [
      "Öppna Cursor och gå till Inställningar, sedan MCP.",
      "Lägg till en ny MCP-server med adressen nedan som URL.",
      "Godkänn anslutningen i webbläsaren och skriv parningskoden."]],
    ["Muse", [
      "Skriv till Muse: Koppla EnergyWizard med den här MCP-adressen: och klistra in adressen nedan.",
      "Muse skickar en anslutningslänk. Öppna den och skriv parningskoden."]],
    ["Antigravity", [
      "Öppna Antigravitys MCP-inställningar (Manage MCP Servers).",
      "Lägg till en anpassad server med adressen nedan som URL.",
      "Namnen i Antigravity kan skilja sig — vi har inte verifierat stegen där ännu."]],
  ];

  function scopeText(scopes) {
    const parts = [tr("Läser live, plan, historik och hälsa")];
    if ((scopes || []).includes("ew.diagnostics")) parts.push(tr("Läser diagnostik"));
    if ((scopes || []).includes("ew.control")) parts.push(tr("Styr tillfälligt och föreslår ändringar"));
    return parts.join(" · ");
  }

  function proposalText(p) {
    if (p.kind === "shadow_mode") {
      return p.params && p.params.active
        ? tr("Vill slå på skuggläge (planerar bara, skickar ingenting)")
        : tr("Vill slå på skarp styrning");
    }
    if (p.kind === "temperatures") {
      const bits = Object.entries(p.params || {}).map(([k, v]) => `${k} ${v} °C`);
      return tr("Vill ändra temperaturer:") + " " + bits.join(", ");
    }
    return p.kind || "";
  }

  async function copyText(text, toast) {
    try {
      await navigator.clipboard.writeText(text);
      if (toast) toast(tr("Kopierat"));
    } catch (e) { if (toast) toast(text); }
  }

  // fetchGw(action, body) -> Promise; action: "", "enable", "pairing",
  // "revoke", "decide".
  async function mount(el, fetchGw, toast, chosenAi) {
    if (!el) return;
    let data;
    try {
      data = await fetchGw("");
    } catch (e) {
      el.innerHTML = "";
      return;  // inte ägare eller gammal version: inget kort, inget påhitt
    }
    const grants = data.grants || [], pending = data.pending || [];
    const ai = AIS.some(([n]) => n === chosenAi) ? chosenAi : "Claude";
    const steps = (AIS.find(([n]) => n === ai) || AIS[0])[1];
    el.innerHTML = `
      <div style="font-size:1.1rem;font-weight:700">🤖 <span>${esc(tr("Anslut AI via gemensam adress"))}</span></div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("Samma adress för alla hus. Din AI kopplas till just ditt hus med en parningskod som du hämtar här."))}</div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("Huset rapporterar live, plan, historik och hälsa till molnplaneraren så att din AI kan läsa dem. Diagnostik och styrning ger du separat tillstånd till när AI:n ansluter."))}</div>
      ${data.cloud_planner ? "" : `<div class="note" style="margin-top:4px;line-height:1.5"><b>${esc(tr("Kräver att molnplaneraren är påkopplad för huset."))}</b></div>`}
      <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
        <button type="button" class="mini" style="flex:1 1 40%;white-space:normal" data-gw-enable="${data.enabled ? "0" : "1"}">${esc(tr(data.enabled ? "AI-anslutningen är på" : "Slå på AI-anslutningen"))}</button>
        ${data.enabled ? `<button type="button" class="mini" style="flex:1 1 40%;white-space:normal" data-gw-pairing="1">${esc(tr("Hämta parningskod"))}</button>` : ""}
      </div>
      <div data-gw-code></div>
      <div style="font-weight:700;margin-top:14px">${esc(tr("Välj din AI:"))}</div>
      <div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap">
        ${AIS.map(([n]) => `<button type="button" class="mini${n === ai ? " on" : ""}" style="flex:1 1 28%;min-width:fit-content;white-space:nowrap;padding:10px 8px" data-gw-ai="${esc(n)}" aria-pressed="${n === ai}">${esc(n)}</button>`).join("")}
      </div>
      <ol style="margin:10px 0 0;padding-left:22px;line-height:1.6">
        ${steps.map((s) => `<li>${esc(tr(s))}</li>`).join("")}
        <li>${esc(tr("Klistra in adressen och parningskoden när AI:n ber om dem, och kryssa bara i de tillstånd du vill ge."))}</li>
      </ol>
      <div class="note" style="margin-top:6px">${esc(tr("Stegen kan ändras när AI-apparna uppdateras."))}</div>
      <div class="note" style="margin-top:10px">${esc(tr("MCP-adress att klistra in i AI-appen:"))}</div>
      <div data-noi18n style="overflow-wrap:break-word;font-family:monospace;font-size:.8rem;line-height:1.5;margin-top:2px">${esc(data.mcp_url || "").replace(/\//g, "/<wbr>")}</div>
      <div style="margin-top:6px"><button type="button" class="mini" style="width:100%" data-gw-copy-url="1">${esc(tr("Kopiera adressen"))}</button></div>
      <div class="note" style="margin-top:10px">${data.snapshot_ts
        ? esc(tr("Senast rapporterat till din AI:")) + " " + esc(when(data.snapshot_ts))
        : esc(tr("Huset har inte rapporterat ännu."))}</div>
      ${pending.length ? `<div style="font-weight:700;margin-top:14px">${esc(tr("Förslag att bekräfta"))}</div>` +
        pending.map((p) => `
        <div class="setrow" style="display:block">
          <span>${esc(proposalText(p))}
          <div class="note">${esc(when(p.created_at))}</div></span>
          <div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap">
            <button type="button" class="mini" data-gw-decide="1" data-gw-id="${esc(p.id)}">${esc(tr("Bekräfta"))}</button>
            <button type="button" class="mini" data-gw-decide="0" data-gw-id="${esc(p.id)}">${esc(tr("Avvisa"))}</button>
          </div>
        </div>`).join("") : ""}
      <div style="font-weight:700;margin-top:14px">${esc(tr("Anslutna AI-assistenter"))}</div>
      ${data.grants_error ? `<div class="note" style="margin-top:4px">${esc(tr("Kunde inte hämta anslutna AI-assistenter just nu."))}</div>`
        : grants.length ? grants.map((g) => `
        <div class="setrow" style="display:block">
          <span><b>${esc(g.client_name)}</b>
          <div class="note">${esc(scopeText(g.scopes))}</div>
          <div class="note">${esc(tr("Gäller till"))} ${esc(day(g.expires_at))}${g.revoked ? " · " + esc(tr("Återkallad")) : g.expired ? " · " + esc(tr("Utgången")) : ""}</div></span>
          ${g.revoked || g.expired ? "" : `<div style="margin-top:6px"><button type="button" class="mini" data-gw-revoke="${esc(g.id)}">${esc(tr("Återkalla"))}</button></div>`}
        </div>`).join("")
        : `<div class="note" style="margin-top:4px">${esc(tr("Ingen AI är ansluten ännu."))}</div>`}`;

    el.querySelectorAll("[data-gw-ai]").forEach((b) => {
      b.onclick = () => mount(el, fetchGw, toast, b.dataset.gwAi);
    });
    const copyBtn = el.querySelector("[data-gw-copy-url]");
    if (copyBtn) copyBtn.onclick = () => copyText(data.mcp_url || "", toast);
    const enableBtn = el.querySelector("[data-gw-enable]");
    if (enableBtn) enableBtn.onclick = async () => {
      try {
        const on = enableBtn.dataset.gwEnable === "1";
        await fetchGw("enable", { enabled: on });
        if (toast) toast(tr(on ? "AI-anslutningen är på" : "AI-anslutningen är av"));
        mount(el, fetchGw, toast, ai);
      } catch (e) { if (toast) toast(e.message); }
    };
    const pairingBtn = el.querySelector("[data-gw-pairing]");
    if (pairingBtn) pairingBtn.onclick = async () => {
      try {
        const out = await fetchGw("pairing", {});
        const box = el.querySelector("[data-gw-code]");
        box.innerHTML = `
          <div class="note" style="margin-top:10px">${esc(tr("Parningskod (gäller 10 minuter, används en gång):"))}</div>
          <div data-noi18n style="font-family:monospace;font-size:1.3rem;font-weight:700;margin-top:2px">${esc(out.pairing_code || "")}</div>
          <div style="margin-top:6px"><button type="button" class="mini" style="width:100%" data-gw-copy-code="1">${esc(tr("Kopiera koden"))}</button></div>`;
        box.querySelector("[data-gw-copy-code]").onclick =
          () => copyText(out.pairing_code || "", toast);
      } catch (e) { if (toast) toast(e.message); }
    };
    el.querySelectorAll("[data-gw-revoke]").forEach((b) => {
      b.onclick = async () => {
        try {
          await fetchGw("revoke", { id: b.dataset.gwRevoke });
          if (toast) toast(tr("Åtkomsten är återkallad"));
          mount(el, fetchGw, toast, ai);
        } catch (e) { if (toast) toast(e.message); }
      };
    });
    el.querySelectorAll("[data-gw-decide]").forEach((b) => {
      b.onclick = async () => {
        const approve = b.dataset.gwDecide === "1";
        try {
          await fetchGw("decide", { id: b.dataset.gwId, approve });
          if (toast) toast(tr(approve ? "Förslaget är bekräftat" : "Förslaget är avvisat"));
          mount(el, fetchGw, toast, ai);
        } catch (e) { if (toast) toast(e.message); }
      };
    });
  }

  window.EWAiGatewayCard = { mount };
})();
