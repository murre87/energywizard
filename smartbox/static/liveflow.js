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
  const COL = { sol: "#2DD4BF", nat: "#38BDF8", natut: "#34D399", batteri: "#818CF8", varmepump: "#38BDF8", varmvatten: "#22D3EE", spabad: "#A78BFA", ev: "#A78BFA" };   // variant A: Nordisk blå/cyan, lite lila, grönt bara såld el; gult aldrig i flödet
  // Namn ur nodens nyckel (live_flow.py), inte ur den svenska etiketten. En bil som heter Sol ska inte bli Solar.
  // Samma ord som i smartbox/i18n. Okänt språk faller tillbaka på svenska. Statusorden översätts som förut.
  const FLOW_NAME = {
    sv: { sol: "Sol", nat: "Elnät", hus: "Hemmet", batteri: "Batteri", varmepump: "Värmepump", varmvatten: "Varmvatten", spabad: "Spabad" },
    en: { sol: "Solar", nat: "Grid", hus: "Home", batteri: "Battery", varmepump: "Heat pump", varmvatten: "Hot water", spabad: "Spa" },
    cs: { sol: "Slunce", nat: "Síť", hus: "Dům", batteri: "Baterie", varmepump: "Tepelné čerpadlo", varmvatten: "Teplá voda", spabad: "Vířivka" },
  };
  const flowLang = () => {
    const code = String((window.I18N && window.I18N.lang) || "sv").toLowerCase().slice(0, 2);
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


  // Mocken exakt (Emil 2026-12-28): solida nodkort med linjeikon, huset som
  // stor cirkel i mitten, prickade linjer bakom korten kant-till-kant så de
  // aldrig går över någon text. Klassisk stil (icons:true från ewapp) och
  // webbens breda vy behåller de gamla rektangelkorten.
  function glyph(n, col, x, y) {
    const st = `transform="translate(${x},${y})" fill="none" stroke="${col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"`;
    if (n.key === "sol") return `<g ${st}><circle r="5.5"/>${[0,45,90,135,180,225,270,315].map((a) => { const r = a * Math.PI / 180; return `<path d="M${(Math.cos(r) * 8.5).toFixed(1)} ${(Math.sin(r) * 8.5).toFixed(1)} L${(Math.cos(r) * 11.5).toFixed(1)} ${(Math.sin(r) * 11.5).toFixed(1)}"/>`; }).join("")}</g>`;
    if (n.key === "nat") return `<g ${st}><path d="M-4 -11 V-4 M4 -11 V-4 M-7 -4 H7 V2 a7 7 0 0 1 -14 0 Z M0 9 V13"/></g>`;
    if (n.key === "batteri") return `<g ${st}><rect x="-11" y="-6" width="19" height="12" rx="3"/><path d="M11 -2.5 V2.5"/><path d="M-1 -3.5 L-4.5 1 H-0.5 L-2.5 4.5 L2.5 -1 H-1.5 Z" fill="${col}" stroke="none"/></g>`;
    if (n.key === "varmepump") return `<g ${st}><circle r="10.5"/><path d="M0 0 C3 -6 8 -6 9 -2 C5 1 2 1 0 0 Z M0 0 C6 3 6 8 2 9 C-1 5 -1 2 0 0 Z M0 0 C-3 6 -8 6 -9 2 C-5 -1 -2 -1 0 0 Z M0 0 C-6 -3 -6 -8 -2 -9 C1 -5 1 -2 0 0 Z"/></g>`;
    if (n.key === "spabad") return `<g ${st}><path d="M-11 -3c3-3 6-3 9 0s6 3 9 0 4-2.4 6-1M-11 4c3-3 6-3 9 0s6 3 9 0 4-2.4 6-1"/></g>`;
    if (n.key === "varmvatten") return `<g ${st}><path d="M0 -11 C4 -5 7 -1.5 7 3 a7 7 0 1 1 -14 0 C-7 -1.5 -4 -5 0 -11 Z"/></g>`;
    if (n.key.startsWith("ev_")) return `<g ${st}><path d="M-11 4 L-9 -3 a3 3 0 0 1 3 -2.2 H5 a3 3 0 0 1 3 2.2 L10.5 4 M-11 4 H11 M-11 4 V8 M11 4 V8"/><circle cx="-6.5" cy="8" r="2.2"/><circle cx="6.5" cy="8" r="2.2"/></g>`;
    return `<path transform="translate(${x},${y})" d="M1.5 -11 L-6 1.5 H-0.5 L-2.5 11 L7 -2.5 H1.5 Z" fill="${col}"/>`;
  }

  function svgA(d, opts) {
    // Mocken exakt (Emil 2026-12-28 "Som mock exakt"): upphöjda solida
    // nodkort (40 % breda, rund ikoncirkel, namn, stor siffra, status),
    // huset som stor cirkel i mitten med accentring, prickade linjer
    // BAKOM korten kant-till-kant - de syns bara i mellanrummen och
    // går aldrig över någon text. I appen (opts.mock) står värmepump +
    // spabad i flödet och resten i "Mer just nu" som mocken; webbens
    // mobilvy visar alla förbrukare i samma kortform, två per rad.
    const W = 336, CW = 134, CH = 126, hub = { x: W / 2, y: 202, r: 61 };
    const nodes = d.nodes.filter((n) => n.key !== "hus"), house = d.nodes.find((n) => n.key === "hus");
    const sources = nodes.filter((n) => ["source", "grid", "battery"].includes(n.role)).slice(0, 3);
    let loads = nodes.filter((n) => n.role === "load");
    if (opts.mock) {
      const first = loads.filter((n) => ["varmepump", "spabad"].includes(n.key));
      loads = (first.length ? first : loads).slice(0, 2);
    } else loads = loads.slice(0, 6);
    const xs = (count) => count <= 1 ? [(W - CW) / 2] : count === 2 ? [3, W - CW - 3] : [0, (W - CW) / 2, W - CW];
    const placed = [];
    sources.forEach((n, i) => placed.push({ ...n, x: xs(sources.length)[i], y: 2, src: true }));
    const rows = [];
    for (let i = 0; i < loads.length; i += 2) rows.push(loads.slice(i, i + 2));
    rows.forEach((row, ri) => row.forEach((n, i) => placed.push({ ...n, x: xs(row.length)[i], y: 292 + ri * (CH + 14), src: false })));
    const H = loads.length === 0 ? 272 : 292 + rows.length * CH + (rows.length - 1) * 14 + 4;
    const motion = !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
    const kwA = (w) => w == null ? "–" : Math.abs(w) >= 1000 ? `${f1(Math.abs(w) / 1000)}<tspan font-size="10.5" font-weight="600"> kW</tspan>`
      : `${Math.round(Math.abs(w))}<tspan font-size="10.5" font-weight="600"> W</tspan>`;
    let paths = "", dots = "", cards = "";
    placed.forEach((n, i) => {
      const col = color(n), id = `fla${i}`, cx = n.x + CW / 2, cy = n.y + CH / 2;
      // Linjen från kortets kant mot hubbens kant, ritad före korten.
      const dx = hub.x - cx, dy = hub.y - cy, len = Math.hypot(dx, dy) || 1, ux = dx / len, uy = dy / len;
      const tCard = Math.min(Math.abs(ux) > 0.01 ? (CW / 2) / Math.abs(ux) : 1e9, Math.abs(uy) > 0.01 ? (CH / 2) / Math.abs(uy) : 1e9);
      const sx = cx + ux * (tCard + 2), sy = cy + uy * (tCard + 2);
      const ex = hub.x - ux * (hub.r + 3), ey = hub.y - uy * (hub.r + 3);
      paths += `<path data-flow-key="path-${esc(n.key)}" id="${id}" d="M${sx.toFixed(1)} ${sy.toFixed(1)} L${ex.toFixed(1)} ${ey.toFixed(1)}" fill="none" stroke="var(--flowline, #8b5cf6)" stroke-width="1.4" stroke-linecap="round" stroke-dasharray="0.1 5" opacity="${n.active ? .95 : .45}"/>`;
      if (n.active && motion) {
        const k = Math.abs(n.w || 1000) / 1000, dur = Math.max(0.8, 3.2 - k * 0.35).toFixed(2), cnt = k > 3 ? 3 : 2;
        for (let j = 0; j < cnt; j++) dots += `<circle data-flow-key="dot-${esc(n.key)}-${j}" r="${(2.6 + Math.min(2, k / 2)).toFixed(1)}" fill="var(--flowline, #8b5cf6)"><animateMotion dur="${dur}s" begin="${(-j * dur / cnt).toFixed(2)}s" repeatCount="indefinite" keyPoints="${inward(n) ? "0;1" : "1;0"}" keyTimes="0;1" calcMode="linear"><mpath href="#${id}"/></animateMotion></circle>`;
      }
      const at = opts.attrs ? opts.attrs(n) : "";
      const fixed = flowFixed(n), name = flowName(n);
      const shown = (!n.src && !fixed) ? String(name).split(" ")[0] : name;
      const noi = fixed ? "" : " data-noi18n=\"\"";
      const st = status(n, true), cn = corner(n, true);
      // Mockens statusrader, del för del i egna tspans så översättningen
      // träffar varje ord (producerar/köper/säljer/huset/vilar ...).
      // Innetemperatur och "ingen tillsats" hör inte hemma i pumprutan,
      // och laddnivå/temperatur upprepas aldrig från detail-texten.
      const norm = (x) => String(x).replace(/(\d)\.(\d)/g, "$1,$2").trim().toLowerCase();
      const detail = parts_(n).filter((x) => {
        const v = norm(x);
        if (cn && v === norm(cn)) return false;
        if (/^(går|vilar|värms|köper|säljer|producerar|laddar|laddar ur|laddar inte|ladda nu|i balans|varmvatten)$/.test(v)) return false;
        if (/^laddar\s/.test(v) || /^inne\b/.test(v) || /^ingen tillsats$/.test(v) || /tillsats/.test(v)) return false;
        if (/^\d+ %$/.test(v) && (cn.endsWith("%") || (n.key === "sol" && !/^producerar\b/i.test(n.detail || "")))) return false;
        if (n.key === "nat" && /kr/.test(v)) return false;
        return true;
      }).map((x) => x.replace(/(\d)\.(\d)/g, "$1,$2"));
      let lines;
      if (n.key === "sol" && st === "producerar") lines = [["producerar", "→", "huset"], detail.slice(0, 1)];
      else if (n.key === "nat" && st !== "i balans") lines = [[st, st === "säljer" ? "←" : "→", "huset"]];
      else if (cn.endsWith("%")) lines = [[st], [cn]];            // batteri/bil: status och laddnivå var för sig
      else lines = [[cn, st].filter(Boolean), detail.slice(0, 2)];
      lines = lines.filter((l) => l.length).slice(0, 2);
      let ty = n.y + 74;
      let texts = `<text${noi} x="${cx}" y="${ty}" text-anchor="middle" font-size="${fs_(shown, 13.5, CW - 12)}" font-weight="700" fill="var(--txt)">${esc(shown)}</text>`;
      ty += 21;
      texts += `<text x="${cx}" y="${ty}" text-anchor="middle" font-size="17" font-weight="900" fill="var(--txt)">${kwA(n.w)}</text>`;
      lines.forEach((parts) => {
        ty += 14;
        const sep = parts.includes("→") || parts.includes("←") ? " " : " · ";
        const joined = parts.join(sep);
        const inner = parts.length === 1 ? esc(parts[0])
          : parts.map((t) => `<tspan>${esc(t)}</tspan>`).join(`<tspan>${sep}</tspan>`);
        texts += `<text x="${cx}" y="${ty}" text-anchor="middle" font-size="${fs_(joined, 10.5, CW - 10)}" fill="var(--mut)">${inner}</text>`;
      });
      cards += `<g data-flow-key="card-${esc(n.key)}" ${at} style="cursor:pointer" opacity="${n.active ? 1 : .88}">`
        + `<rect x="${n.x}" y="${n.y}" width="${CW}" height="${CH}" rx="24" fill="var(--card2, #171F2E)" stroke="var(--line)" stroke-width="1" filter="url(#flshadow)"/>`
        + `<circle cx="${cx}" cy="${n.y + 34}" r="22" fill="var(--raise2, var(--card2, #1b1b27))" stroke="var(--line)" stroke-width="1"/>`
        + `${texts}${glyph(n, col, cx, n.y + 34)}</g>`;
    });
    const hubW = house && house.w != null ? house.w : null;
    const hk = hubW == null ? "–" : Math.abs(hubW) >= 1000 ? `${f1(hubW / 1000)} kW` : `${Math.round(hubW)} W`;
    const hubName = house ? flowName(house) : "Huset";
    const hubSvg = `<defs><filter id="flshadow" x="-30%" y="-30%" width="160%" height="170%"><feDropShadow dx="0" dy="7" stdDeviation="7" flood-color="#000000" flood-opacity="0.45"/></filter></defs>`
      + `<g data-flow-key="hub" ${opts.hubAttrs || ""} style="cursor:pointer">`
      + `<circle cx="${hub.x}" cy="${hub.y}" r="${hub.r}" fill="var(--card2, #171F2E)" stroke="var(--flowline, #8b5cf6)" stroke-width="3" filter="url(#flshadow)"/>`
      + `<circle cx="${hub.x}" cy="${hub.y - 30}" r="20" fill="var(--raise2, var(--card2, #1b1b27))" stroke="var(--line)" stroke-width="1"/>`
      + `<path d="M${hub.x - 10} ${hub.y - 27} L${hub.x} ${hub.y - 40} L${hub.x + 10} ${hub.y - 27} V${hub.y - 17} H${hub.x - 10} Z" fill="none" stroke="var(--flowline, #8b5cf6)" stroke-width="2" stroke-linejoin="round"/>`
      + `<text x="${hub.x}" y="${hub.y + 12}" text-anchor="middle" font-size="13" font-weight="700" fill="var(--txt)">${esc(hubName === "Hemmet" ? "Huset" : hubName)}</text>`
      + `<text x="${hub.x}" y="${hub.y + 34}" text-anchor="middle" font-size="22" font-weight="900" fill="var(--txt)">${hk}</text>`
      + (house && house.ute_c != null ? `<text x="${hub.x}" y="${hub.y + 52}" text-anchor="middle" font-size="11" font-weight="600" fill="var(--mut)">ute ${f1(house.ute_c)}°</text>` : "")
      + `</g>`;
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="Elen just nu">${paths}${dots}${hubSvg}${cards}</svg>`;
  }

  function svg(d, opts) {
    opts = opts || {};
    if (!d || !d.nodes) return "";
    const c = !!opts.compact;
    if (c && opts.icons !== true) return svgA(d, opts);   // variant A i appen + WD mobilvy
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
      // Kortytan är alltid solid (--card2 med solid reserv): linjer och prickar
      // ritas före korten och får aldrig synas genom ett kort över texten.
      const labFsL = fs_((opts.icons === false ? "" : n.icon + " ") + name, G.fs.lab, inner - (stRaw ? tw(stRaw, G.fs.st) + gap : 0));
      cards += `<g data-flow-key="card-${esc(n.key)}" ${at} transform="translate(${n.x},${(n.y - n.h / 2).toFixed(1)})" style="cursor:pointer">
        <rect width="${w}" height="${n.h}" rx="${c ? 12 : 16}" fill="var(--card2, #171F2E)" stroke="${n.active ? col : "var(--line)"}" stroke-width="${n.active ? 1.6 : 1}"/>`
        + (isL ? `<text${noi} x="${p}" y="${c ? 20 : 26}" font-size="${labFsL}" fill="${col}" font-weight="700">${opts.icons === false ? "" : esc(n.icon) + " "}${esc(name)}</text>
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
    const hubSvg = `<g data-flow-key="hub" ${opts.hubAttrs || ""} style="cursor:pointer" transform="translate(${hub.x - G.hub},${hub.y - G.hub})"><rect width="${s}" height="${s}" rx="${c ? 18 : 26}" fill="var(--card2, #171F2E)" stroke="var(--acc)" stroke-width="${c ? 1.6 : 2}"/>
      <path d="M${s * .32} ${s * .47} L${s / 2} ${s * .31} L${s * .68} ${s * .47} V${s * .68} H${s * .32} Z" fill="none" stroke="var(--acc)" stroke-width="${c ? 2 : 2.5}" stroke-linejoin="round"/>
      <text x="${s / 2}" y="${s * (house && house.ute_c != null ? .82 : .9)}" text-anchor="middle" font-size="${G.fs.hub}" font-weight="800" fill="var(--txt)">${hk}</text>${house && house.ute_c != null ? `<text x="${s / 2}" y="${s * .97}" text-anchor="middle" font-size="${c ? 8.5 : 11}" font-weight="600" fill="var(--mut)">ute ${f1(house.ute_c)}°</text>` : ""}</g>`;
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
