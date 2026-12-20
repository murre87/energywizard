/* liveflow.js - "Just nu": vad som ger och drar el, delad av webben (Översikt) och mobilappen (Hem).
 *
 * 2026-11-07 (Emil: appen och webben ska göra samma sak på samma sätt): förut ritades flödet en gång i varje
 * gränssnitt, med olika siffror och ord. Nu samma kod och samma regler i båda, bara storleken skiljer:
 *   - källorna (sol, nät, batteri) till vänster, huset i mitten, det som drar el till höger
 *   - varje ruta: namn, en stor siffra och ett statusord ("köper", "producerar", "laddar ur", "går" ...)
 *   - prickarna rör sig åt det håll elen går (in mot huset från källorna, ut från huset till förbrukarna)
 *   - 2026-12-04 (Emil: man ska alltid se hur många watt varje sak drar): alla rutor har effekten som stor siffra.
 *     Temperatur, laddnivå och tillsats står i hörnet uppe till höger. Text som inte ryms trycks ihop
 *     (textLength) i stället för att klippas eller krocka med grannen.
 *
 * Data: api/flow (smartbox/live_flow.py). Användning:
 *   EWLiveFlow.svg(data, { compact: true|false, attrs: (node) => 'data-...', hubAttrs: 'data-...' })
 */
(function () {
  "use strict";
  const COL = { sol: "#D97706", nat: "#1D6FB8", natut: "#1E7A4C", batteri: "#0F4C81", varmepump: "#D97706", varmvatten: "#4C9BDD", spabad: "#52697D", ev: "#1D6FB8" };   // #955 Nordisk blå
  // Namn ur nodens nyckel (live_flow.py), inte ur den svenska etiketten. En bil som heter Sol ska inte bli Solar.
  // Samma ord som i smartbox/i18n. Okänt språk faller tillbaka på svenska. Statusorden översätts som förut.
  const FLOW_NAME = {
    sv: { sol: "Sol", nat: "Elnät", hus: "Hemmet", batteri: "Batteri", varmepump: "Värmepump", varmvatten: "Varmvatten", spabad: "Spabad" },
    en: { sol: "Solar", nat: "Grid", hus: "Home", batteri: "Battery", varmepump: "Heat pump", varmvatten: "Hot water", spabad: "Spa" },
    cs: { sol: "Slunce", nat: "Síť", hus: "Dům", batteri: "Baterie", varmepump: "Tepelné čerpadlo", varmvatten: "Teplá voda", spabad: "Vířivka" },
    fr: { sol: "Solaire", nat: "Réseau", hus: "Maison", batteri: "Batterie", varmepump: "Pompe à chaleur", varmvatten: "Eau chaude", spabad: "Spa" },
    it: { sol: "Solare", nat: "Rete", hus: "Casa", batteri: "Batteria", varmepump: "Pompa di calore", varmvatten: "Acqua calda", spabad: "Spa" },
    he: { sol: "סולארי", nat: "רשת", hus: "בית", batteri: "סוללה", varmepump: "משאבת חום", varmvatten: "מים חמים", spabad: "ג'קוזי" },
    ja: { sol: "太陽光", nat: "系統", hus: "家", batteri: "バッテリー", varmepump: "ヒートポンプ", varmvatten: "給湯", spabad: "スパ" },
    ro: { sol: "Solar", nat: "Rețea", hus: "Casă", batteri: "Baterie", varmepump: "Pompă de căldură", varmvatten: "Apă caldă", spabad: "Spa" },
    "zh-TW": { sol: "太陽能", nat: "電網", hus: "住家", batteri: "電池", varmepump: "熱泵", varmvatten: "熱水", spabad: "水療池" },
    is: { sol: "Sólarorka", nat: "Rafkerfi", hus: "Heimili", batteri: "Rafhlaða", varmepump: "Varmadæla", varmvatten: "Heitt vatn", spabad: "Heitur pottur" },
  };
  const flowLang = () => {
    const raw = String((window.I18N && window.I18N.lang) || "sv");
    const code = FLOW_NAME[raw] ? raw : raw.toLowerCase().slice(0, 2);
    return FLOW_NAME[code] ? code : "sv";
  };
  const flowName = (n) => {
    const key = n && (n.key || n.k);
    return (key && FLOW_NAME[flowLang()][key]) || (n && (n.label || n.l)) || "";
  };
  const flowFixed = (n) => !!(n && FLOW_NAME.sv[n.key || n.k]);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const f1 = (v) => { const s = (Math.round(v * 10) / 10).toFixed(1); const lang = (typeof window !== "undefined" && window.I18N && window.I18N.lang) || "sv"; return lang === "en" ? s : s.replace(".", ","); };

  function status(n, compact) {
    const w = n.w || 0;
    if (n.key === "nat") return w < -50 ? "säljer" : w > 50 ? "köper" : "i balans";
    if (n.key === "sol") return w > 50 ? "producerar" : "vilar";
    if (n.key === "batteri") return w < -30 ? "laddar ur" : w > 30 ? "laddar" : "vilar";
    if (n.key.startsWith("ev_")) return n.manual ? "ladda nu" : n.active ? "laddar" : (n.detail || "").replace(/\s*·.*$/, "").toLowerCase() || "laddar inte";
    const parts = parts_(n);
    if (n.key === "varmepump") {
      // Tillsatsen (elpatronen) står i statusraden: effekten och färgen visar redan om pumpen går.
      // Den smala appen kortar den och visar bara en tillsats som är på ("ingen tillsats" är det normala).
      const aux = parts.find((x) => /tillsats/i.test(x));
      if (aux && !compact) return aux;
      if (aux && /^tillsats\s/i.test(aux)) return aux.replace(/\s*\+\s*/g, "+").replace(/\s+\d+ %$/, "").replace(/^tillsats\s/i, "tills. ");
      if (parts.some((x) => /^varmvatten$/i.test(x))) return "varmvatten";   // pumpens el står i varmvattenrutan
      return n.active ? "går" : parts.some((x) => /^vilar$/i.test(x)) ? "vilar" : "";
    }
    if (n.key === "varmvatten") return n.active ? "värms" : "";
    if (n.key === "spabad") return n.active ? "värms" : "vilar";
    return n.active ? "går" : "vilar";
  }
  const parts_ = (n) => (n.detail || "").split("·").map((x) => x.trim()).filter(Boolean);
  // Hörnet uppe till höger: laddnivå för bil och batteri, temperatur för varmvatten och spa.
  function corner(n, compact) {
    const parts = parts_(n);
    if (n.key === "batteri" || n.key.startsWith("ev_")) { const m = (n.detail || "").match(/·\s*(\d+ %)$/); return m ? m[1] : ""; }
    if (n.key === "varmepump") return "";                 // inne-temperaturen har en egen ruta, tillsatsen står i statusraden
    const t = parts.find((x) => /°C/.test(x));
    return t ? t.replace(/^inne\s*/i, "").replace(/(\d)\.(\d)/, "$1,$2") : "";
  }
  const tw = (txt, fs) => Array.from(String(txt)).reduce((a, ch) => a + (/[\ufe00-\ufe0f\u200d]/.test(ch) ? 0 : ch.codePointAt(0) > 0x2000 ? 1.25 : 0.56) * fs, 0);
  // Ryms inte texten blir teckenstorleken mindre (aldrig större), så den varken klipps eller går in i grannen
  const fs_ = (txt, fs, max) => { const t = tw(txt, fs); return t > max ? Math.max(6, Math.floor(fs * max / t * 10) / 10) : fs; };
  const color = (n) => n.key === "nat" ? ((n.w || 0) < -50 ? COL.natut : COL.nat) : n.key.startsWith("ev_") ? COL.ev : (COL[n.key] || "#94a3b8");
  const inward = (n) => n.role === "source" || (n.role === "grid" && (n.w || 0) > 50) || (n.role === "battery" && (n.w || 0) < -30);

  function svg(d, opts) {
    opts = opts || {};
    if (!d || !d.nodes) return "";
    const c = !!opts.compact;
    // Geometri: appen (smal, läsbar text i mobilen) eller webben (bred)
    const G = c ? { W: 336, row: 57, minH: 210, LW: 108, LH: 58, RW: 108, RH: 44, hub: 32, fs: { lab: 11, big: 16.5, st: 9.5, rlab: 10.5, rbig: 13, rst: 9, unit: 10, hub: 11.5 }, maxRight: 5 }
                : { W: 960, row: 76, minH: 330, LW: 190, LH: 72, RW: 190, RH: 62, hub: 64, fs: { lab: 14, big: 22, st: 13, rlab: 14, rbig: 16, rst: 12.5, unit: 13, hub: 15 }, maxRight: 8 };
    const nodes = d.nodes.filter((n) => n.key !== "hus"), house = d.nodes.find((n) => n.key === "hus");
    const left = nodes.filter((n) => ["source", "grid", "battery"].includes(n.role)), right = nodes.filter((n) => n.role === "load").slice(0, G.maxRight);
    const rows = Math.max(left.length, right.length, 3), H = Math.max(G.minH, rows * G.row + 6), hub = { x: G.W / 2, y: H / 2 };
    const place = (arr, x, h) => arr.map((n, i) => ({ ...n, x, h, y: arr.length === 1 ? H / 2 : h / 2 + 4 + i * ((H - h - 8) / (arr.length - 1)) }));
    const all = [...place(left, 4, G.LH), ...place(right, G.W - G.RW - 4, G.RH)];
    const motion = !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
    const kw = (w) => w == null ? "–" : Math.abs(w) >= 1000 ? `${f1(Math.abs(w) / 1000)}<tspan font-size="${G.fs.unit}" font-weight="500"> kW</tspan>`
      : `${Math.round(Math.abs(w))}<tspan font-size="${G.fs.unit}" font-weight="500"> W</tspan>`;
    const pre = c ? "flc" : "flw";
    let paths = "", dots = "", cards = "";
    all.forEach((n, i) => {
      const isL = n.x < hub.x, w = isL ? G.LW : G.RW, sx = isL ? n.x + w : n.x, ex = isL ? hub.x - G.hub : hub.x + G.hub, col = color(n), id = `${pre}${i}`;
      paths += `<path data-flow-key="path-${esc(n.key)}" id="${id}" d="M${sx} ${n.y.toFixed(1)} C${(sx + ex) / 2} ${n.y.toFixed(1)} ${(sx + ex) / 2} ${hub.y} ${ex} ${hub.y}" fill="none" stroke="${col}" stroke-width="${n.active ? (c ? 2 : 2.5) : 1.2}" stroke-dasharray="${n.active ? "0" : "2 5"}" opacity="${n.active ? .6 : .25}"/>`;
      if (n.active && motion) {
        const k = Math.abs(n.w || 1000) / 1000, dur = Math.max(0.8, 3.2 - k * 0.35).toFixed(2), cnt = k > 3 ? 3 : 2;
        for (let j = 0; j < cnt; j++) dots += `<circle data-flow-key="dot-${esc(n.key)}-${j}" r="${((c ? 2.6 : 3.5) + Math.min(2, k / 2)).toFixed(1)}" fill="${col}"><animateMotion dur="${dur}s" begin="${(-j * dur / cnt).toFixed(2)}s" repeatCount="indefinite" keyPoints="${inward(n) ? "0;1" : "1;0"}" keyTimes="0;1" calcMode="linear"><mpath href="#${id}"/></animateMotion></circle>`;
      }
      const big = kw(n.w), stRaw = status(n, c), at = opts.attrs ? opts.attrs(n) : "";
      const st = esc(isL ? stRaw.slice(0, c ? 14 : 22) : stRaw);
      const cn = corner(n, c), soc = n.key === "batteri" && cn ? [cn, cn] : null;
      const p = c ? 10 : 14, inner = w - 2 * p + 4, gap = c ? 5 : 8;
      const fixed = flowFixed(n), name = flowName(n);
      const shown = (c && !isL && !fixed) ? String(name).split(" ")[0] : name;
      const label = (opts.icons === false ? "" : n.icon + " ") + shown;
      const noi = fixed ? "" : " data-noi18n=\"\"";
      // Högerrutorna: hörnet (kort: "57 °C", "23 %") får högst knappt halva raden, namnet resten. Effekten först,
      // statusordet resten.
      const cnW = cn ? Math.min(tw(cn, G.fs.rst), inner * .45) + gap : 0, cnFs = fs_(cn, G.fs.rst, inner * .45);
      const labFs = fs_(label, G.fs.rlab, inner - cnW);
      const bigW = tw(n.w == null ? "–" : (Math.abs(n.w) >= 1000 ? f1(Math.abs(n.w) / 1000) : String(Math.round(Math.abs(n.w)))), G.fs.rbig) + tw(" kW", G.fs.unit);
      const stFs = fs_(stRaw, G.fs.rst, inner - bigW - gap);
      cards += `<g data-flow-key="card-${esc(n.key)}" ${at} transform="translate(${n.x},${(n.y - n.h / 2).toFixed(1)})" style="cursor:pointer">
        <rect width="${w}" height="${n.h}" rx="${c ? 12 : 16}" fill="var(--card2, var(--card))" stroke="${n.active ? col : "var(--line)"}" stroke-width="${n.active ? 1.6 : 1}"/>`
        + (isL ? `<text${noi} x="${p}" y="${c ? 20 : 26}" font-size="${G.fs.lab}" fill="${col}" font-weight="700">${opts.icons === false ? "" : esc(n.icon) + " "}${esc(name)}</text>
        <text x="${p}" y="${c ? 42 : 55}" font-size="${G.fs.big}" font-weight="800" fill="var(--txt)">${kw(n.w)}</text>
        <text x="${w - p + 2}" y="${c ? 20 : 55}" font-size="${G.fs.st}" fill="var(--mut)" text-anchor="end">${st}</text>
        ${soc ? `<text x="${w - p + 2}" y="${c ? 42 : 26}" font-size="${G.fs.st}" fill="var(--txt)" text-anchor="end">${esc(soc[1])}</text>` : ""}`
        : `<text${noi} x="${p - 1}" y="${c ? 16 : 24}" font-size="${labFs}" fill="${n.active ? col : "var(--mut)"}" font-weight="700">${esc(label)}</text>
        ${cn ? `<text x="${w - p + 3}" y="${c ? 16 : 24}" font-size="${cnFs}" fill="var(--txt)" text-anchor="end">${esc(cn)}</text>` : ""}
        <text x="${p - 1}" y="${c ? 33 : 47}" font-size="${G.fs.rbig}" font-weight="700" fill="var(--txt)">${big}</text>
        ${st ? `<text x="${w - p + 3}" y="${c ? 33 : 47}" font-size="${stFs}" fill="var(--mut)" text-anchor="end">${st}</text>` : ""}`) + `</g>`;
    });
    const hubW = house && house.w != null ? house.w : null;
    const hk = hubW == null ? "–" : Math.abs(hubW) >= 1000 ? `${f1(hubW / 1000)} kW` : `${Math.round(hubW) === 0 && hubW !== 0 ? (hubW < 0 ? -1 : 1) : Math.round(hubW)} W`;
    const s = G.hub * 2;
    const hubSvg = `<g data-flow-key="hub" ${opts.hubAttrs || ""} style="cursor:pointer" transform="translate(${hub.x - G.hub},${hub.y - G.hub})"><rect width="${s}" height="${s}" rx="${c ? 18 : 26}" fill="var(--card2, var(--card))" stroke="var(--acc)" stroke-width="${c ? 1.6 : 2}"/>
      <path d="M${s * .32} ${s * .47} L${s / 2} ${s * .31} L${s * .68} ${s * .47} V${s * .68} H${s * .32} Z" fill="none" stroke="var(--acc)" stroke-width="${c ? 2 : 2.5}" stroke-linejoin="round"/>
      <text x="${s / 2}" y="${s * .9}" text-anchor="middle" font-size="${G.fs.hub}" font-weight="800" fill="var(--txt)">${hk}</text></g>`;
    return `<svg viewBox="0 0 ${G.W} ${H}" style="width:100%;height:auto;display:block${c ? "" : `;max-width:${G.W * 1.1}px;margin:0 auto`}" role="img" aria-label="Elen just nu">${paths}${dots}${hubSvg}${cards}</svg>`;
  }
  // Preserve SVG/SMIL element identity across polls so active dots keep moving.
  function patch(current, next) {
    const tr = (value) => window.I18N ? window.I18N.tr(value) : value;
    if (current.nodeType === 3) {
      const parent = current.parentNode;
      const skip = parent && parent.getAttribute && parent.getAttribute("data-noi18n") != null;
      const value = skip ? next.nodeValue : tr(next.nodeValue);
      if (current.nodeValue !== value) current.nodeValue = value;
      return;
    }
    for (const attr of Array.from(current.attributes)) {
      if (!next.hasAttribute(attr.name)) current.removeAttribute(attr.name);
    }
    for (const attr of Array.from(next.attributes)) {
      // Changing begin reschedules an existing SMIL animation. Its initial
      // staggering should survive new power readings and duration changes.
      if (current.localName === "animateMotion" && attr.name === "begin") continue;
      const value = attr.name === "aria-label" ? tr(attr.value) : attr.value;
      if (current.getAttribute(attr.name) !== value) current.setAttribute(attr.name, value);
    }
    const key = (node) => node.nodeType === 1 ? node.getAttribute("data-flow-key") : null;
    const wanted = new Set(Array.from(next.childNodes, key).filter(Boolean));
    const keyed = new Map();
    for (const child of Array.from(current.childNodes)) {
      const id = key(child);
      if (id && !wanted.has(id)) child.remove();
      else if (id) keyed.set(id, child);
    }
    let cursor = current.firstChild;
    for (const child of next.childNodes) {
      const id = key(child);
      let old = id ? keyed.get(id) : cursor;
      if (!old || key(old) !== id || old.nodeType !== child.nodeType || old.nodeName !== child.nodeName) {
        old = child.cloneNode(true);
        current.insertBefore(old, cursor);
      } else {
        if (old !== cursor) current.insertBefore(old, cursor);
        patch(old, child);
      }
      cursor = old.nextSibling;
    }
    while (cursor) { const old = cursor; cursor = cursor.nextSibling; old.remove(); }
  }

  function update(container, data, opts) {
    const template = document.createElement("template");
    template.innerHTML = svg(data, opts);
    const next = template.content.firstElementChild;
    const current = container.firstElementChild;
    if (current && next) patch(current, next);
    else container.replaceChildren(...template.content.childNodes);
  }
  window.EWLiveFlow = { svg, status, update, name: flowName, fixed: flowFixed };
})();
