// AI-assistent med scope (Emil 2026-12-31): samma kort i appen (ewapp) och
// webben (webdashboard). Visar MCP-adressen, anslutna AI-assistenter med
// scope/utgångstid, förslag att bekräfta och senaste anrop. Bara ägaren —
// servern (ewapp /api/ai) vägrar alla andra, kortet döljs då ärligt.
(function () {
  "use strict";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tr = (s) => (window.I18N && I18N.tr ? I18N.tr(s) : s);
  const day = (ts) => ts ? new Date(ts * 1000).toLocaleDateString(
    ((window.I18N && window.I18N.locale) || "sv-SE")) : "–";
  const when = (ts) => ts ? new Date(ts * 1000).toLocaleString(
    ((window.I18N && window.I18N.locale) || "sv-SE")) : "–";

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
    return p.kind;
  }

  // fetchAi(action, body) -> Promise; action: "" (översikt), "revoke", "decide".
  async function mount(el, fetchAi, toast) {
    if (!el) return;
    let data;
    try {
      data = await fetchAi("");
    } catch (e) {
      el.innerHTML = "";
      return;  // inte ägare eller gammal version: inget kort, inget påhitt
    }
    const grants = data.grants || [], pending = data.pending || [], audit = data.audit || [];
    el.innerHTML = `
      <div style="font-size:1.1rem;font-weight:700">🤖 <span>${esc(tr("AI-assistent"))}</span></div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("Koppla din egen AI (ChatGPT, Claude eller Cursor) till huset. Standard är bara läsning: live, plan, historik och hälsa."))}</div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("Diagnostik och styrning ger du separat tillstånd till när AI:n ansluter, med utgångstid och gränser."))}</div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("Bestående ändringar bekräftar du alltid själv här i appen. Åtkomsten kan återkallas när som helst."))}</div>
      <div class="note" style="margin-top:10px">${esc(tr("MCP-adress att klistra in i AI-appen:"))}</div>
      <div data-noi18n style="overflow-wrap:anywhere;font-family:monospace;font-size:.85rem;margin-top:2px">${esc(data.mcp_url || "Ingen publik adress ännu - öppna EnergyWizard via din publika https-adress så visas MCP-adressen här.")}</div>
      <div class="seg" style="margin-top:6px"><button type="button" class="mini" data-ai-copy="1">${esc(tr("Kopiera MCP-adressen"))}</button></div>
      <div style="font-weight:700;margin-top:12px">${esc(tr("Välj din AI för exakta steg:"))}</div>
      <div class="seg" style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">
        ${["Muse", "ChatGPT", "Claude", "Gemini", "Cursor"].map((n) =>
          `<button type="button" class="mini" data-ai-pick="${n}">${n}</button>`).join("")}
      </div>
      <div class="note" data-ai-steps style="margin-top:8px;line-height:1.5"></div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("AI i molnet behöver en publik https-adress till den här sidan. AI på samma nätverk kan använda den lokala adressen."))}</div>
      ${pending.length ? `<div style="font-weight:700;margin-top:14px">${esc(tr("Förslag att bekräfta"))}</div>` +
        pending.map((p) => `
        <div class="setrow" style="display:block">
          <span><b>${esc(p.client_name)}</b> · ${esc(proposalText(p))}
          <div class="note">${esc(when(p.created_at))}</div></span>
          <div class="seg" style="display:flex;gap:8px;margin-top:6px">
            <button type="button" class="mini" data-ai-decide="1" data-ai-id="${esc(p.id)}">${esc(tr("Bekräfta"))}</button>
            <button type="button" class="mini" data-ai-decide="0" data-ai-id="${esc(p.id)}">${esc(tr("Avvisa"))}</button>
          </div>
        </div>`).join("") : ""}
      <div style="font-weight:700;margin-top:14px">${esc(tr("Anslutna AI-assistenter"))}</div>
      ${grants.length ? grants.map((g) => `
        <div class="setrow" style="display:block">
          <span><b>${esc(g.client_name)}</b>
          <div class="note">${esc(scopeText(g.scopes))}</div>
          <div class="note">${esc(tr("Gäller till"))} ${esc(day(g.expires_at))}${g.revoked ? " · " + esc(tr("Återkallad")) : g.expired ? " · " + esc(tr("Utgången")) : ""}</div></span>
          ${g.revoked || g.expired ? "" : `<div class="seg" style="margin-top:6px"><button type="button" class="mini" data-ai-revoke="${esc(g.id)}">${esc(tr("Återkalla"))}</button></div>`}
        </div>`).join("")
        : `<div class="note" style="margin-top:4px">${esc(tr("Ingen AI är ansluten ännu."))}</div>`}
      ${audit.length ? `<details style="margin-top:12px"><summary style="font-weight:700;cursor:pointer;min-height:44px">${esc(tr("Senaste AI-anrop"))}</summary>` +
        audit.slice(0, 20).map((a) => `<div class="note" style="margin-top:4px">${esc(when(a.ts))} · ${esc(a.client_name || "")} · <span data-noi18n>${esc(a.tool)}</span> · ${a.ok ? "OK" : esc(tr("Avvisat"))}</div>`).join("") +
        `</details>` : ""}`;
    const AI_STEPS = [
        ["Muse", "Muse: säg till Muse i chatten: Koppla EnergyWizard, adressen är {url}. Muse skapar en säker anslutningslänk — tryck den och godkänn här. Du ska aldrig behöva fylla i något klient-id."],
        ["ChatGPT", "ChatGPT (webben): öppna chatgpt.com/plugins, tryck plus och välj Add custom MCP server. Namn EnergyWizard, adress {url}, inloggning OAuth. Godkänn varningen, skapa och godkänn sedan här."],
        ["Claude", "Claude: öppna claude.ai/customize/connectors, välj Add och Add custom connector. Klistra in {url}, fortsätt, välj Register automatically (DCR) eller Claudes identitet, lägg till och godkänn här."],
        ["Gemini", "Gemini: Gemini-appen kan ännu inte lägga till egna MCP-servrar. I Gemini CLI kör du: gemini mcp add --transport http energywizard {url} -s user, sedan /mcp auth energywizard och godkänner här."],
        ["Cursor", "Cursor: öppna Settings, MCP, Add new MCP server. Lägg till energywizard med url {url} i JSON-filen, slå på servern och godkänn här i webbläsaren som öppnas."]];
    el.querySelectorAll("[data-ai-pick]").forEach((b) => {
      b.onclick = () => {
        const hit = AI_STEPS.find(([n]) => n === b.dataset.aiPick);
        const box = el.querySelector("[data-ai-steps]");
        if (hit && box) box.textContent = tr(hit[1]).replace("{url}", data.mcp_url || "");
      };
    });
    el.querySelectorAll("[data-ai-copy]").forEach((b) => {
      b.onclick = async () => {
        try {
          await navigator.clipboard.writeText(data.mcp_url || "");
          if (toast) toast(tr("Adressen är kopierad"));
        } catch (e) { if (toast) toast(data.mcp_url || ""); }
      };
    });
    el.querySelectorAll("[data-ai-revoke]").forEach((b) => {
      b.onclick = async () => {
        try {
          await fetchAi("revoke", { id: b.dataset.aiRevoke });
          if (toast) toast(tr("Åtkomsten är återkallad"));
          mount(el, fetchAi, toast);
        } catch (e) { if (toast) toast(e.message); }
      };
    });
    el.querySelectorAll("[data-ai-decide]").forEach((b) => {
      b.onclick = async () => {
        const approve = b.dataset.aiDecide === "1";
        try {
          await fetchAi("decide", { id: b.dataset.aiId, approve });
          if (toast) toast(tr(approve ? "Förslaget är bekräftat" : "Förslaget är avvisat"));
          mount(el, fetchAi, toast);
        } catch (e) { if (toast) toast(e.message); }
      };
    });
  }

  window.EWAiCard = { mount };
})();
