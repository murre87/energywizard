// Drivrutinskatalog med ärlig status (Emil 2026-12-31, steg 4 av 6):
// samma kort i appen (ewapp) och webben (webdashboard). Sök märke/
// modell före installation och se styrning/läsning + bevisnivå.
// Datan genereras av servern ur registren (/api/driver-catalog) —
// kortet hittar aldrig på stöd som koden inte har.
(function () {
  "use strict";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const tr = (s) => (window.I18N && I18N.tr ? I18N.tr(s) : s);
  const ROLE = {
    heatpump: "🌡️ Värmepump", battery: "🔋 Husbatteri", solar: "☀️ Solceller",
    meter: "⚡ Elmätare", car: "🚗 Elbil", charger: "🔌 Laddbox",
    spa: "🛁 Spabad", other: "💡 Övrigt",
  };
  const CONTROL = {
    control: "Styr", read: "Läser bara", missing: "Saknas",
    unknown: "Förmåga okänd",
  };
  const PROOF = {
    ew_hardware: "Provad skarp i riktigt hus",
    ftw_hardware: "FTW-verifierad på hårdvara (inte hos oss)",
    simulator: "Simulatorprovad — skuggläge först i riktigt hus",
    shadow: "Styrbar i skuggläge, ej hårdvaruprovad",
    unproven: "Obevisad — skuggläge först",
    read_only: "Läses, styrs inte",
    missing: "Ingen lokal väg ännu",
  };
  const NOTE = {
    own_fake: "egen fake-enhet i CI",
    ftw_simulator: "FTW-drivrutin mot Sourcefuls simulator",
    ocpp_server: "OCPP-servern simulatorprovad, märket ej hårdvaruprovat",
    simulator_gap: "känd avvikelse mot simulatorn — bevisar inget ännu",
  };
  const norm = (s) => String(s || "").normalize("NFKD")
    .replace(/[̀-ͯ]/g, "").toLowerCase();

  // fetchCatalog() -> Promise<katalog>; samma form i app och webb.
  async function mount(el, fetchCatalog) {
    if (!el) return;
    let data;
    try {
      data = await fetchCatalog();
    } catch (e) {
      el.innerHTML = `<div class="note">${esc(tr("Katalogen kunde inte laddas."))}</div>`;
      return;
    }
    const entries = data.entries || [];
    el.innerHTML = `
      <div style="font-size:1.1rem;font-weight:700">🧭 <span>${esc(tr("Stöds min utrustning?"))}</span></div>
      <div class="note" style="margin-top:4px;line-height:1.5">${esc(tr("Sök märke eller modell. Katalogen genereras ur drivrutinsregistren och visar ärligt vad som styrs, vad som bara läses och hur det är bevisat: riktig hårdvara, simulator eller skuggläge först."))}</div>
      <input type="search" data-catalog-search placeholder="${esc(tr("Sök märke eller modell (t.ex. Solis, NIBE, SH10RT)"))}"
        style="width:100%;margin-top:10px;padding:10px;border-radius:10px;border:1px solid var(--line,#ccc);background:var(--card,#fff);color:inherit">
      <div class="note" data-catalog-count style="margin-top:8px"></div>
      <div data-catalog-list></div>`;
    const input = el.querySelector("[data-catalog-search]");
    const list = el.querySelector("[data-catalog-list]");
    const count = el.querySelector("[data-catalog-count]");
    function render() {
      const words = norm(input.value).split(/\s+/).filter(Boolean);
      const hits = entries.filter((e) =>
        words.every((w) => e.search.includes(w) || norm(e.name).includes(w)));
      count.textContent = hits.length + " " + tr("träffar");
      list.innerHTML = hits.slice(0, 60).map((e) => {
        const bits = [tr(ROLE[e.role] || ROLE.other), tr(CONTROL[e.control] || CONTROL.unknown),
          tr(PROOF[e.proof] || PROOF.unproven)];
        if (e.proof_note && NOTE[e.proof_note]) bits.push(tr(NOTE[e.proof_note]));
        bits.push(e.source === "ftw" ? tr("FTW-drivrutin (lokal)") : tr("Via Home Assistant / lokalt API"));
        if (e.driver) bits.push(tr("Drivrutin") + ": " + e.driver);
        if (e.models && e.models.length) bits.push(tr("Testade modeller") + ": " + e.models.join(", "));
        if (e.note) bits.push(e.note);
        const title = e.source === "ftw" && e.name !== e.brand ? e.name : (e.brand || e.name);
        return `<div class="setrow" style="display:block"><span><b>${esc(title)}</b>
          <div class="note">${esc(bits.join(" · "))}</div></span></div>`;
      }).join("") || `<div class="note" style="margin-top:8px">${esc(tr("Ingen träff. Märket kan ändå läsas via generiska Home Assistant-entiteter — sök i mitt hem hittar det åt dig."))}</div>`;
    }
    input.addEventListener("input", render);
    render();
  }
  window.EWDriverCatalog = { mount };
})();
