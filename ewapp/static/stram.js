// Stram: appens nya utseende (Emil 2027-01-01). Kantiga kort, fast bottenlist, inställningar som grupperad lista,
// inga emojis. Filen ritar bara; data, behörigheter och anrop är samma som i app.js. Aktiv när ew_style = "stram".
// Laddas före app.js och läser dess globala värden (S, H, EN, PL ...) först när något ritas.
(function () {
  "use strict";
  let bilView = "", hr = 0, whyOpen = false, rep = null, repMonth = "", lamps = null, lampEnts = null, lampErr = "", lampGroup = "", cardScr = "hem", shadowPending = false, flowPending = false;
  const st = { full: false, nested: false };                      // inställningarna är ett helsidesark; nested = ett ark öppnat därifrån
  const owner = () => ER() === "owner";
  const hm = (v) => new Date(v).toTimeString().slice(0, 5);
  const loc = () => (window.I18N && I18N.locale) || "sv-SE";
  const T = (s) => (window.I18N && I18N.tr ? I18N.tr(s) : s);
  const DAYN = ["Måndag", "Tisdag", "Onsdag", "Torsdag", "Fredag", "Lördag", "Söndag"];
  // ---- byggstenar ----
  const tag = (t, c = "") => `<span class="t ${c}">${t}</span>`;
  const head = (l, r = "") => `<div class="h"><span>${l}</span>${r}</div>`;
  const act = (a, v, c) => `data-a="${a}"${v == null ? "" : ` data-v="${esc(v)}"`}${c == null ? "" : ` data-c="${esc(c)}"`}`;
  const row = (l, s, r, a) => `<button type="button" class="lb" ${a}><span><span>${l}</span>${s ? `<small>${s}</small>` : ""}</span><span class="lbv">${r || ""}<i aria-hidden="true">›</i></span></button>`;
  const set = (l, s, c) => `<div class="setrow"><span><span>${l}</span>${s ? `<small>${s}</small>` : ""}</span>${c}</div>`;
  const kv = (l, v) => `<div class="kv2"><span>${l}</span><b>${v}</b></div>`;
  const btn = (t, a, cls = "mini") => `<button type="button" class="${cls}" ${a}>${t}</button>`;
  const sw = (on, a, l, dis) => `<button type="button" class="sw ${on ? "on" : ""}" ${a} role="switch" aria-checked="${!!on}" aria-label="${esc(l)}"${dis ? " disabled" : ""}></button>`;
  const segm = (o, cur, a) => `<div class="seg">${o.map(([v, l]) => `<button type="button" ${a(v)} class="${cur === v ? "on" : ""}" aria-pressed="${cur === v}">${l}</button>`).join("")}</div>`;
  const grp = (l, i) => (i ? `<div class="grp"><div class="h">${l}</div><div class="card rows">${i}</div></div>` : "");
  const bar = (p, c) => `<div class="tr"><i style="width:${Math.max(0, Math.min(100, p))}%;background:var(--${c})"></i></div>`;
  const wait = () => `<div class="note" role="status">Laddar…</div>`;
  const unit = () => esc(moneyUnit());

  // ---- ramen: sidhuvud och bottenlist ----
  const GEAR = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10M14 4h4v6h-4zM6 14h4v6H6z"/></svg>';
  const IC = { hem: "M3 10l9-7 9 7v11h-6v-7H9v7H3z", bil: "M5 17H3v-5l2-6h14l2 6v5h-2M9 17h6M5 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0M15 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0M3 12h18", hus: "M14 14.8V3.5a2.5 2.5 0 0 0-5 0v11.3a4.5 4.5 0 1 0 5 0zM11.5 8v8", plan: "M4 5h16v16H4zM4 10h16M8 2v5M16 2v5M8 14h5M8 17h8", historik: "M4 21V10M10 21V3M16 21v-8M22 21H2" };
  function top() {
    const s = OFFLINE ? ["bad", "Ingen kontakt"] : CACHED ? ["mu", "Hämtar"] : !S || S.ok === false ? ["bad", "Huset svarar inte"] : ["ok", "Huset svarar"];
    const t = OFFLINE || CACHED ? lastOkAt : S && S._t, warn = S && S.health && S.health.length;
    return `<div class="top"><div class="greet"><strong>EnergyWizard</strong><small class="${s[0]}"><i class="sq"></i><span>${s[1]}</span>${t ? `<span data-noi18n>${hm(t)}</span>` : ""}${verBadge()}</small></div>
      <div class="tools">${warn ? `<button class="icobtn warn" data-a="health"><span>Varningar</span> ${S.health.length}</button>` : ""}${isNativeApp() ? "" : `<button class="icobtn" data-a="settings">${GEAR}<span>Inställningar</span></button>`}</div></div>`;
  }
  const tabs = () => TABS[ER()].filter((k) => k !== "nyheter").map((k) => `<button class="tab ${page === k ? "on" : ""}" data-a="tab" data-v="${k}"${page === k ? ' aria-current="page"' : ""}><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${IC[k]}"/></svg><span>${TABNAME[k]}</span></button>`).join("");

  // ---- priset och planen per timme ----
  const pages = {
    hem: () => EN ? `<div class="page">${owner() ? premiumTopReminderHtml(PL && PL.planner_cloud) : ""}${cardsHtml("hem")}</div>` : `<div class="page">${wait()}</div>`,
    bil: () => S ? pageBil() : `<div class="page">${wait()}</div>`,
    hus: () => H ? `<div class="page">${cardsHtml("hus")}</div>` : `<div class="page">${wait()}</div>`,
    plan: () => PL || PC ? `<div class="page">${cardsHtml("plan")}</div>` : `<div class="page">${wait()}</div>`,
    historik: () => pageHistorik(),
  };
  function cardDefs() {                                            // samma kort-id som i app.js, så dolda kort och ordning följer med
    historikCardDefs(); const old = Object.entries(CARD_DEFS).map(([id, d]) => [id, d.title, d.build]);
    CARD_DEFS = {}; CARD_SEQ = 0;
    Object.values(defs).forEach((f) => { try { f(old); } catch (e) {} });
    try { nyheterCardDefs(); } catch (e) {}
  }
  function hours() {
    const out = [], sl = (PC && PC.slots) || [];
    for (const s of sl) {
      const t = Date.parse(s.t), k = Math.floor(t / 3600e3); if (!isFinite(t)) continue;
      let h = out[out.length - 1]; if (!h || h.k !== k) out.push(h = { k, t: k * 3600e3, s: [] }); h.s.push(s);
    }
    return out.slice(0, 24).map((h) => {
      const avg = (f) => { const v = h.s.map((x) => x[f]).filter((x) => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
      const ev = {}; h.s.forEach((x) => Object.entries(x.ev || {}).forEach(([c, kw]) => { if (+kw > 0.05) ev[c] = Math.max(ev[c] || 0, +kw); }));
      const n = {}; h.s.forEach((x) => { if (x.heat) n[x.heat] = (n[x.heat] || 0) + 1; });
      const heat = Object.keys(n).sort((a, b) => n[b] - n[a])[0];
      return { t: h.t, spot: avg("spot"), tot: avg("price"), ev, heat, bat: (h.s.find((x) => x.bat && x.bat !== "idle") || {}).bat, hw: h.s.some((x) => x.hw), spa: h.s.some((x) => x.spa) };
    });
  }
  const carName = (k) => { const c = ((S && S.cars) || []).find((x) => x.key === k) || ((PC && PC.cars) || []).find((x) => x.id === k); return c ? c.name : k; };
  const shortName = (n) => { const w = String(n).split(" "); return w.length > 1 && /^(nissan|kia|volvo|bmw|audi|vw|volkswagen|skoda|škoda|hyundai|polestar|renault|ford|toyota|mercedes)$/i.test(w[0]) ? w[1] : w[0]; };
  const HEAT = { CHEAP: ["ok", "laddar huset med värme"], EXPENSIVE: ["warn", "sänker värmen"], COMFORT: ["mid", "håller normal värme"], SOLAR: ["ok", "värmer med solel"] };
  function doing(h) {
    const a = [];
    if (HEAT[h.heat]) a.push(`<span>${HEAT[h.heat][1]}</span>`);
    Object.keys(h.ev).forEach((c) => a.push(`<span><span>laddar</span> <span data-noi18n>${esc(shortName(carName(c)))}</span></span>`));
    if (h.hw) a.push("<span>värmer varmvatten</span>"); if (h.spa) a.push("<span>värmer spabadet</span>");
    if (h.bat === "charge") a.push("<span>laddar batteriet</span>"); else if (h.bat) a.push("<span>använder batteriet</span>");
    return a.join(", ") || "<span>inget planerat</span>";
  }
  function chart(mode, car) {
    const hs = hours(); if (hs.length < 2) return `<div class="note">Inga timpriser ännu.</div>`;
    hr = Math.min(hr, hs.length - 1);
    const n = hs.length, ps = hs.map((h) => h.spot ?? h.tot ?? 0), mx = Math.max(0.01, ...ps), mi = Math.min(...ps), H = 118, sel = hs[hr], pc = (i) => (i / n) * 100;
    const y = (v) => `<span class="yl" style="top:${Math.round((1 - Math.max(0, v) / mx) * H)}px" data-noi18n>${f1(v, 2)}</span>`;
    const col = (h) => mode === "car" ? (h.ev[car] ? "acc" : "barc") : (HEAT[h.heat] || ["barc"])[0] === "mid" ? "barc" : (HEAT[h.heat] || ["barc"])[0];
    const lane = (l, f, raw) => { const c = hs.map(f); return c.some(Boolean) ? `<div class="lane"><span${raw ? " data-noi18n" : ""}>${l}</span><div>${c.map((x, i) => x ? `<i style="left:${pc(i)}%;width:${pc(1)}%;background:var(--${x})"></i>` : "").join("")}</div></div>` : ""; };
    const day = new Date(hs[0].t).getDate(), mid = hs.findIndex((h) => new Date(h.t).getDate() !== day);
    const cars = [...new Set(hs.flatMap((h) => Object.keys(h.ev)))].filter((c) => mode !== "car" || c === car);
    return `<div class="stch" data-stch="${mode}" data-car="${esc(car || "")}"><div class="sp"><span><b data-noi18n>${hm(sel.t)}–${hm(sel.t + 3600e3)}</b>${hr === 0 ? " <span>nu</span>" : ""}<br><small>${doing(sel)}</small></span><span class="r"><b>${f1(sel.spot, 2)} ${unit()}</b> <span>spot</span><br><small><span>totalt</span> ${f1(sel.tot, 2)} ${unit()}</small></span></div>
      <div class="chx">${y(mx)}${mi > 0 && mx - mi > mx * 0.14 && mi > mx * 0.14 ? y(mi) : ""}${y(0)}<div class="px" data-sthr tabindex="0" role="slider" aria-label="Välj timme" aria-valuemin="0" aria-valuemax="${n - 1}" aria-valuenow="${hr}" aria-valuetext="${hm(sel.t)}, ${f1(sel.spot, 2)} ${unit()}">${hs.map((h, i) => `<i class="${i === hr ? "sel" : ""}" style="height:${Math.max(2, (ps[i] / mx) * 100).toFixed(1)}%;background:var(--${col(h)})"></i>`).join("")}${mid > 0 ? `<b class="mid" style="left:${pc(mid)}%"></b>` : ""}</div></div>
      ${mode === "plan" ? lane("Värme", (h) => HEAT[h.heat] && (HEAT[h.heat][0] === "mid" ? "barc" : HEAT[h.heat][0])) : ""}${cars.map((c) => lane(esc(shortName(carName(c))), (h) => h.ev[c] && "acc", true)).join("")}${mode === "plan" ? lane("Batteri", (h) => h.bat && (h.bat === "charge" ? "ok" : "warn")) + lane("Vatten", (h) => h.hw && "acc") + lane("Spabad", (h) => h.spa && "acc") : ""}
      <div class="ax" data-noi18n>${hs.map((h, i) => i % 4 === 0 ? `<span style="left:${pc(i)}%">${hm(h.t).slice(0, 2)}</span>` : "").join("")}</div>
      <div class="key">${mode === "plan" ? `<span><i style="background:var(--warn)"></i><span>värmen sänks</span></span><span><i style="background:var(--ok)"></i><span>huset laddas med värme</span></span>${cars.length ? `<span><i style="background:var(--acc)"></i><span>bilen laddas</span></span>` : ""}` : `<span><i style="background:var(--acc)"></i><span>bilen laddas</span></span>`}${mid > 0 ? "<span>Streckad linje är midnatt</span>" : ""}</div></div>`;
  }
  function pick(el, i) {
    const box = el.closest(".stch"), n = hours().length; i = Math.max(0, Math.min(n - 1, i)); if (i === hr) return;
    hr = i; const f = document.activeElement === el; box.outerHTML = chart(box.dataset.stch, box.dataset.car);
    if (f) { const e = document.querySelector("[data-sthr]"); if (e) e.focus({ preventScroll: true }); }
  }
  let drag = false;
  const at = (e) => { const el = e.target.closest && e.target.closest("[data-sthr]"); if (!el) return; const r = el.getBoundingClientRect(); pick(el, Math.floor(((e.clientX - r.left) / r.width) * hours().length)); };
  if (document.addEventListener) {
    document.addEventListener("pointerdown", (e) => { drag = !!(e.target.closest && e.target.closest("[data-sthr]")); if (drag) at(e); });
    document.addEventListener("pointermove", (e) => { if (drag) at(e); });
    ["pointerup", "pointercancel"].forEach((n) => document.addEventListener(n, () => { drag = false; }));
    document.addEventListener("keydown", (e) => { const el = e.target.closest && e.target.closest("[data-sthr]"); if (!el || !["ArrowLeft", "ArrowRight"].includes(e.key)) return; e.preventDefault(); pick(el, hr + (e.key === "ArrowRight" ? 1 : -1)); });
  }
  function line(series, labels, aria) {                            // linjediagram med skala; series: [[värden, färg, namn]]
    const all = series.flatMap(([d]) => d).filter((v) => v != null); if (!all.length) return `<div class="note">Ingen data</div>`;
    let lo = Math.min(...all), hi = Math.max(...all); const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50].find((x) => (hi - lo) / x <= 4) || 100;
    lo = Math.floor(lo / step) * step; hi = Math.max(lo + step, Math.ceil(hi / step) * step);
    const named = series.some((s) => s[2]), X0 = 36, X1 = named ? 284 : 330, B = 130, n = labels.length, x = (i) => X0 + (i / Math.max(1, n - 1)) * (X1 - X0), y = (v) => 10 + ((hi - v) / (hi - lo)) * (B - 10), ys = [];
    for (let v = lo; v <= hi + 1e-9; v += step) ys.push(v);
    const path = (d) => { let p = "", pen = false; d.forEach((v, i) => { if (v == null) { pen = false; return; } p += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); pen = true; }); return p; };
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * (n - 1)));
    return `<svg viewBox="0 0 334 150" role="img" aria-label="${esc(aria)}">${ys.map((v) => `<path d="M${X0} ${y(v)}H${X1}" stroke="var(--line)"/><text x="${X0 - 5}" y="${y(v) + 4}" text-anchor="end" font-size="12" fill="var(--mut)">${f1(v, step < 1 ? 1 : 0)}</text>`).join("")}${series.map(([d, c, nm]) => { const last = [...d].reverse().find((v) => v != null); return `<path d="${path(d)}" fill="none" stroke="var(--${c})" stroke-width="2"/>${nm && last != null ? `<text x="${X1 + 5}" y="${y(last) + 4}" font-size="12" font-weight="600" fill="var(--${c})">${nm}</text>` : ""}`; }).join("")}${ticks.map((i, k) => `<text data-noi18n x="${x(i)}" y="147" text-anchor="${k === 0 ? "start" : k === 4 ? "end" : "middle"}" font-size="12" fill="var(--mut)">${esc(labels[i])}</text>`).join("")}</svg>`;
  }

  // ---- Hem ----
  function power() {                                               // brytaren på Hem: samma läge och anrop som Premium-kortet
    const p = PL && PL.planner_cloud, a = aktivState(p); if (a == null) return null;
    return { on: a, can: owner() && !p.env_locked };
  }
  function statusCard() {
    const p = power(), now = (EN && EN.now) || [], name = GR && GR.hello ? GR.hello.replace(/!+$/, "") : "";
    const rows = now.slice(0, 3).map((i) => `<div class="now"><b>${esc(i.label)}</b><div class="note">${esc(i.text)}</div></div>`).join("");
    return `<section class="card rows"><div class="setrow"><span>${name ? `<b class="big1">${esc(name)}</b>` : ""}${p ? `<small class="${p.on ? "ok" : "warn"}"><b>${p.on ? "Aktiv styrning på" : "Skuggläge, inget styrs"}</b></small>` : ""}</span>${p ? sw(p.on, act(p.on ? "x-off" : "x-on", "hem"), "Aktiv styrning", !p.can) : ""}</div>${rows}${now.length ? row("Varför gör huset så här?", "", "", act("nowsheet")) : ""}</section>`;
  }
  function priceCard() {
    const g = EN && EN.grid; if (!g) return "";
    const v = (x) => x == null ? "–" : `${f1(x, 2)} <small>${unit()}/kWh</small>`;
    return `<section class="card cells" style="--k:2"><div><small>Spotpris inkl. moms</small><b>${v(g.spot_price)}</b><small>just nu</small></div><div><small>Totalt pris</small><b>${v(g.total_purchase_price)}</b><small>inkl. nät, skatt och moms</small></div></section>`;
  }
  function flow() {
    if (!FL || !FL.ok || !FL.nodes) return "";
    const by = Object.fromEntries(FL.nodes.map((n) => [n.key, n])), pickN = (ks) => ks.map((k) => by[k]).filter(Boolean), rest = FL.nodes.filter((n) => !["hus", "sol", "nat", "batteri"].includes(n.key));
    const tops = pickN(["sol", "nat"]), heat = pickN(["varmepump", "spabad"]), bots = heat.length ? heat : rest.slice(0, 2), bt = by.batteri, hub = by.hus || {};
    const mv = !OFFLINE && !CACHED && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    const txt = (s, x, y, max, a) => { const t = T(s); return `<text x="${x}" y="${y}" ${a}${t.length * 6.9 > max ? ` textLength="${max}" lengthAdjust="spacingAndGlyphs"` : ""}>${esc(t)}</text>`; };
    let w = "", b = "";
    const node = (n, x, yy, wd = 120) => { const k = n.key, t = k.startsWith("ev_") ? ["tab", "bil"] : (FL_TAB[k] || ["tab", "hus"]);
      const word = k === "nat" ? (n.w < -50 ? "säljer" : n.w > 50 ? "köper" : "i balans") : k === "sol" ? (n.w > 50 ? "producerar" : "vilar") : k === "batteri" ? (n.w < -30 ? "laddar ur" : n.w > 30 ? "laddar" : "vilar") : n.active ? (k === "spabad" || k === "varmvatten" ? "värms" : "går") : "vilar";
      const extra = (String(n.detail || "").match(/\d+(?:[.,]\d+)?\s*(?:°C|%)/) || [""])[0];
      return `<g data-a="${t[0]}"${t[1] ? ` data-v="${t[1]}"` : ""} role="button" tabindex="0"><rect x="${x}" y="${yy}" width="${wd}" height="80" rx="5" fill="var(--card2)" stroke="var(--${k === "nat" ? "acc" : "line2"})"/>${txt(n.label || k, x + 12, yy + 22, wd - 22, 'font-size="13" font-weight="600" fill="var(--txt)"')}<text x="${x + 12}" y="${yy + 47}" font-size="19" font-weight="700" fill="var(--txt)">${effekt(k === "nat" || k === "batteri" ? Math.abs(n.w || 0) : n.w)}</text>${txt([T(word), k === "varmepump" ? "" : extra].filter(Boolean).join(" · "), x + 12, yy + 67, wd - 22, 'font-size="12" fill="var(--mut)"')}</g>`; };
    const wire = (d, on, c, rev) => `<path d="${d}" fill="none" stroke="var(--${on ? c : "line2"})" stroke-width="2"${on ? "" : ' stroke-dasharray="2 5"'}/>${on && mv ? `<rect x="-3.5" y="-3.5" width="7" height="7" fill="var(--${c})"><animateMotion dur="2.2s" repeatCount="indefinite" path="${d}"${rev ? ' keyPoints="1;0" keyTimes="0;1" calcMode="linear"' : ""}/></rect>` : ""}`;
    tops.forEach((n) => { const L = n.key === "sol", x = L ? 4 : 210, sell = n.key === "nat" && n.w < -50; w += wire(`M${x + 60} 84V132H${L ? 117 : 217}`, Math.abs(n.w || 0) > 50, sell || L ? "ok" : "acc", sell); b += node(n, x, 4); });
    bots.forEach((n, i) => { const x = i ? 210 : 4; w += wire(`M${x + 60} 206V158H${i ? 217 : 117}`, !!n.active && (n.w || 0) > 30, "ok", true); b += node(n, x, 206); });
    const by0 = bots.length ? 300 : 206; if (bt) { w += wire(`M167 ${by0}V186`, Math.abs(bt.w || 0) > 30, "ok", bt.w > 30); b += node(bt, 92, by0, 150); }
    const vh = bt ? by0 + 84 : bots.length ? 290 : 190;
    return `<section class="card">${head("Just nu", FL.ts || (S && S._t) ? `<small data-noi18n>${esc(FL.ts ? String(FL.ts).slice(0, 5) : hm(S._t))}</small>` : "")}<svg class="flow" data-noi18n viewBox="0 0 334 ${vh}" role="img" aria-label="${esc(T("Energiflöden"))}">${w}<g data-a="insights" role="button" tabindex="0"><rect x="117" y="104" width="100" height="82" rx="5" fill="var(--card)" stroke="var(--ok)" stroke-width="2"/>${txt("Hemmet", 167, 137, 88, 'text-anchor="middle" font-size="13" font-weight="600" fill="var(--txt)"')}<text x="167" y="163" text-anchor="middle" font-size="19" font-weight="700" fill="var(--txt)">${effekt(hub.w)}</text></g>${b}</svg></section>`;
  }
  const simple = () => LS.get("ew_simple", "") === "1";
  const mainCar = () => { const cs = (S && S.cars) || []; return cs.find((c) => c.key === primary()) || cs[0]; };
  const cars = () => simple() ? [mainCar()].filter(Boolean) : (S && S.cars) || [];
  function moreCard() {
    const nodes = (FL && FL.nodes) || [], shown = nodes.some((n) => ["varmepump", "spabad"].includes(n.key)), r = [];
    const vv = nodes.find((n) => n.key === "varmvatten");
    if (vv && shown) r.push(row("Varmvatten", esc(vv.active ? "värms" : "vilar"), esc((String(vv.detail || "").match(/\d+(?:[.,]\d+)?\s*°C/) || [effekt(vv.w)])[0]), act("tab", "hus")));
    cars().forEach((c) => r.push(row(`<span data-noi18n>${esc(c.name)}</span>`, c.charging ? `<span>laddar</span> ${f1(c.power_kw)} kW` : !c.home ? "borta" : c.plugged ? "inkopplad" : "hemma", c.soc == null ? "–" : c.soc + " %", act("x-car", "", c.key))));
    return r.length ? `<section class="card rows">${head("Mer just nu")}${r.join("")}</section>` : "";
  }
  const plain = (t) => esc(String(t || ""));
  function nextCard() {
    const it = ((PL && PL.items) || []).filter((i) => !i.active).slice(0, 4);
    return it.length ? `<section class="card rows">${head("Härnäst")}${it.map((i) => row(plain(i.title), plain(i.when), "", act("tab", "plan"))).join("")}</section>` : "";
  }
  function savedCard() {
    const h = svLine(); if (!h) return "";
    return h.replace(/<h4>(.*?)<\/h4>/, (_, t) => `<div class="h"><span>${t}</span>${tag("Uppskattat", "w")}</div>`);
  }
  function lampCard() {
    if (!can("lights") || !LJ || !LJ.configured) return "";
    const g = (LJ.buttons || []).length ? LJ.buttons : [LJ.has_windows && { id: "windows", name: "Fönsterlampor", ...(LJ.windows || {}) }, LJ.has_up && { id: "up", name: "Uppe", ...(LJ.up || {}) }].filter(Boolean);
    const on = (b) => Array.isArray(b.on) ? b.on.length : +b.on || 0;
    const a = (b, v) => b.id === "windows" ? `windows_${v}` : b.id === "up" ? (v === "on" ? "up_on" : "goodnight") : `group:${b.id}:${v}`;
    return `<section class="card rows">${head("Lampor")}${g.map((b) => set(esc(b.name), on(b) ? "Tända" : "Släckta", sw(on(b), act("lights", a(b, on(b) ? "off" : "on")), b.name))).join("")}${owner() ? row("Välj grupper", "", "", act("x-sec", "lampor")) : ""}</section>`;
  }
  const defs = {
    hem() {
      const o = owner();
      registerCards("hem", [
        ["hem-varningar", "Varningar", () => alertsHtml(), true, true], ["hem-nastasteg", "Nästa steg", () => nextStepCard(), o, true], ["hem-status", "Styrning", statusCard, true, true],
        ["hem-pris", "Elpris just nu", priceCard], ["hem-justnu", "Just nu", flow], ["hem-mer", "Mer just nu", moreCard], ["hem-korningar", "Härnäst", nextCard], ["hem-sparat", "Sparat", savedCard, o],
        ["hem-lampor", "Lampor", lampCard, can("lights")], ["hem-prisgraf", "Prisgraf", () => (PC ? `<section class="card">${head("Elpris")}${chart("plan")}</section>` : ""), true, false, false, true],
        ["hem-autoskarpt", "Skarp styrning slås på automatiskt", () => autoSharpCard(), o], ["hem-skuggrapport", "Rapport i skuggläge", () => shadowReportCard(), o],
        ["hem-veckobrev", "Veckobrev med nyheter", () => newsLine(), o],
      ]);
    },
    bil() {
      const c = mainCar(); if (!c) return;
      registerCards("bil", [["bil-huvud", "Bilen", () => carCard(c), true, true], ["bil-prisgraf", "Laddplan", () => carPlan(c)], ["bil-mal", "Laddmål och klar-tid", () => goalCard(c), can("sch")],
        ["bil-mer", "Mer om bilen", () => carMore(c)], ["bil-kostnad", "Laddat", costCard]]);
    },
    hus() {
      if (!H) return;
      registerCards("hus", [["hus-ratt", "Värme", heatCard], ["hus-varmvatten", "Varmvatten", waterCard], ["hus-spabad", "Spabad", spaCard, H.has_spa !== false], ["hus-batteri", "Husbatteri", battCard],
        ["hus-borta", "Hemma eller borta", awayCard], ["hus-pump", "Värmepumpen, detaljer", pumpCard], ["hus-sol", "Solceller", sunCard], ["hus-effekt", "Effekt nu", powerCard]]);
    },
    plan() {
      registerCards("plan", [["plan-klocka", "Planen i diagram", planChartCard], ["plan-lista", "Planen", planRows], ["plan-varfor", "Varför gör huset så här?", whyCard]]);
    },
    historik(old) {
      const o = (id) => { const d = old.find((x) => x[0] === id); return d ? d[2] : () => ""; };
      registerCards("historik", [["hist-summor", "Använt, köpt och sålt", sumCard], ["hist-graf", "Effekt", o("hist-graf")], ["hist-journal", "Höll vi planen?", o("hist-journal")], ["hist-facit", "Facit i efterhand", facitCard, owner()],
        ["hist-temp", "Temperatur inne / ute", tempCard, true, true], ["hist-dygnet", "Elpris", pastPrice, true, true], ["hist-manad", "Månadsrapport", monthCard, owner(), true]]);
    },
  };

  // ---- Bil ----
  function carLine(c) {
    const s = statusInfo(c); return s.t.replace(/^☀\s*/, "").replace(/^(Planerad: )/, "");
  }
  function carCard(c) {
    const where = c.home ? [`<span>Hemma</span>`, c.plugged ? "<span>kabeln i</span>" : "<span>ingen kabel</span>"] : [`<span>Borta</span>`, c.away && c.away.car_km_from_home != null ? `<span>${c.away.car_km_from_home} km hemifrån</span>` : ""];
    const goal = c.plan_all && c.plan_all.summary && c.plan_all.summary.soc1, k = climateKind(c), notes = [c.limit_note, c.goal_risk].filter(Boolean).map((n) => `<div class="al">${esc(n)}</div>`).join("");
    const chips = [staleChip(c), chargerStaleChip(c), c.soc_stale ? '<span class="chip warn">Senast kända värde</span>' : "", c.mode === "manual" ? `<span class="chip warn"><span>${c.charge_now_target ? `Laddar till ${c.charge_now_target} %` : "Manuellt"}</span> ${c.amps} A${c.phases ? ` · ${c.phases}-fas` : ""}</span>` : "", ...(c.facts || []).slice(0, 2).map((f) => `<span class="chip">${esc(f)}</span>`)].join("");
    return `<section class="card"><div class="sp"><span><b class="big1" data-noi18n>${esc(c.name)}</b><br><small>${where.filter(Boolean).join(", ")}</small></span><button type="button" class="soc" data-a="refreshsoc" data-c="${esc(c.key)}" aria-label="Tryck för att uppdatera">${c.soc ?? "–"} %</button></div>
      <div class="tr car"><i style="width:${c.soc ?? 0}%;background:var(--${c.soc != null && c.soc < 20 ? "bad" : "acc"})"></i>${goal != null && goal > (c.soc ?? 0) ? `<b style="left:${Math.min(99.4, goal)}%"></b>` : ""}</div>
      <div class="sp"><b class="${c.charging ? "ok" : ""}">${esc(carLine(c))}</b>${goal != null ? `<small class="nw"><span>mål</span> ${goal} %</small>` : ""}</div>${c.away && c.away.km ? `<small>${c.away.km} km kvar</small>` : ""}
      ${c.home && c.plugged ? `<small class="${c.solar && c.solar.active ? "ok" : ""}">${esc(solarText(c))}</small>` : ""}${chips ? `<div class="chips">${chips}</div>` : ""}${notes}${stopNote(c)}
      <div class="g2">${actions(c, true)}${owner() || ER() === "family" ? btn(c.guest ? `<span>Gästbil</span> ${c.guest.kwh} kWh` : "Gästbil", act("guest", null, c.key)) : ""}</div>${c.mode !== "auto" ? btn("Tillbaka till Auto", act("auto", null, c.key)) : ""}</section>`;
  }
  function carPlan(c) {
    if (!c.home && !(c.plan_all && c.plan_all.blocks && c.plan_all.blocks.length)) return "";
    const pa = c.plan_all, bl = (pa && pa.blocks) || [], shadow = power() && !power().on;
    const sum = bl.length ? `<div class="sp"><b>${bl.slice(0, 3).map((b) => `<span class="nw">${b.day && b.day !== "idag" ? `<span>${esc(b.day)}</span> ` : ""}<span data-noi18n>${esc(b.start)}–${esc(b.end)}</span></span>`).join(", ")}${bl.length > 3 ? " …" : ""}</b>${pa.summary && pa.summary.soc0 != null ? `<span class="nw" data-noi18n>${pa.summary.soc0} → ${pa.summary.soc1} %</span>` : ""}</div><small>${bl.length} block · ${f1(pa.kwh)} kWh</small>${pa.floor && !pa.floor.ok ? `<small class="bad">${pa.floor.soc} % kl ${pa.floor.time} – under golvet 50 %</small>` : ""}` : `<small>Ingen laddning planerad</small>`;
    return `<section class="card">${head(shadow ? "Skuggplan, laddar inte" : "Laddplan")}${sum}${chart("car", c.key)}${bl.length ? btn("Visa alla laddblock", act("planlist", null, c.key)) : ""}</section>`;
  }
  function nextDay(w) {                                            // dagen schemat gäller härnäst: första påslagna dagen vars tid inte har passerat
    const d = new Date(), i = (d.getDay() + 6) % 7, now = pad2(d.getHours()) + ":" + pad2(d.getMinutes());
    for (let k = 0; k < 8; k++) { const x = w[(i + k) % 7]; if (x && x.enabled && (k || x.time > now)) return (i + k) % 7; }
    return -1;
  }
  function goalCard(c) {
    const w = SCH && SCH[c.key]; if (!w) return "";
    schCar = c.key; const d = nextDay(w), x = w[d], n = w.filter((y) => y.enabled).length;
    return `<section class="card rows">${x ? set("Laddmål", DAYN[d], `<div class="step"><button data-a="sch" data-d="${d}" data-f="soc-" aria-label="Minska">−</button><span>${x.soc} %</span><button data-a="sch" data-d="${d}" data-f="soc+" aria-label="Öka">+</button></div>`) + set("Klar till", DAYN[d], `<button class="tm" data-a="schclock" data-d="${d}"><span data-noi18n>${esc(x.time)}</span></button>`) : ""}${row("Laddschema", "Olika tid och mål per dag", `${n} <span>av 7 dagar</span>`, act("x-bil", "schema"))}</section>`;
  }
  function carMore(c) {
    const g = ER() === "guest", k = climateKind(c), on = !!k || c.climate_pending === "on", w = climWait(c), hx = CLIM && CLIM[c.key], r = [];
    if (!g && c.has_climate && !c.driving) r.push(set(k === "cool" ? "Kylningen är på" : k ? "Kupévärmen är på" : "Kupévärme", [w || c.climate_pending ? "<span>Bilen väcks…</span>" : "", c.inside != null ? `<span>Kupé</span> ${f1(c.inside, 0)}°` : ""].filter(Boolean).join(" · "), sw(on, act(on ? "heat_off" : "heat_on", null, c.key), "Kupévärme", !!w)));
    if (!g && hx && hx.has_climate) r.push(row("Tider för kupévärme", "Varm när du ska åka", `${hx.week.filter((x) => x.some((y) => y.enabled)).length} <span>av 7 dagar</span>`, act("x-bil", "klimat")));
    if (!g && c.home && c.plugged) { r.push(row("Resplan", "Ett engångsmål, veckoschemat ändras inte", c.trip ? `<span data-noi18n>${esc(new Date(c.trip.at).toLocaleString(loc(), { weekday: "short", hour: "2-digit", minute: "2-digit" }))} · ${c.trip.soc} %</span>` : "Ingen", act("trip", null, c.key))); r.push(row("Laddeffekt", "Gäller när du startar själv", c.amps ? c.amps + " A" : "", act("power", null, c.key))); }
    if (!g && c.access) r.push(row("Lås och luckor", "", c.access.locked ? "Låst" : `<span class="warn">Olåst</span>`, act("access", null, c.key)));
    if (ER() !== "family") r.push(row("Alla data om bilen", "", "", act("cardata", null, c.key)));
    return r.length ? `<section class="card rows">${head("Mer om bilen")}${r.join("")}</section>` : "";
  }
  function costCard() {
    const P = EC && EC.periods; if (!P || !P.today) return "";
    const cell = (k, l) => { const p = P[k]; return p ? `<div><small>${l}</small><b>${p.kr} ${unit()}</b><small>${f1(p.kwh, p.kwh >= 100 ? 0 : 1)} kWh${p.partial ? " · <span>delvis</span>" : ""}</small></div>` : ""; };
    return `<section class="card rows">${head("Laddat, alla bilar")}<div class="cells" style="--k:3">${cell("today", "Idag")}${cell("week", "Veckan")}${cell("month", "Månaden")}</div><div class="note">Från nätet till full köpkostnad, från solen till vad den annars hade sålts för.</div></section>`;
  }
  const back = (t, a) => `<div class="bk">${btn("‹ <span>Tillbaka</span>", a)}<h2>${t}</h2></div>`;
  function bilSub(c) {
    const b = back(bilView === "klimat" ? "Kupévärme" : "Laddschema", act("x-bil", "")); schCar = c.key;
    if (bilView === "klimat") {
      const x = CLIM && CLIM[c.key]; if (!x || !x.has_climate) return b + wait();
      return `${b}<div class="note"><span data-noi18n>${esc(c.name)}</span>. <span>Kupén är varm den tid du väljer. Starttiden räknas ut efter hur kall bilen är.</span></div><section class="card rows">${set("Temperatur", "", `<div class="step"><button data-a="clim" data-f="t-" aria-label="Minska">−</button><span>${x.temp}°</span><button data-a="clim" data-f="t+" aria-label="Öka">+</button></div>`)}${set("Håll varm", "Värmer igen när bilen svalnat", `<div class="step"><button data-a="clim" data-f="h-" aria-label="Minska">−</button><span>${x.hold_min ? x.hold_min + " min" : "av"}</span><button data-a="clim" data-f="h+" aria-label="Öka">+</button></div>`)}</section>
        <section class="card rows">${DAYN.map((d, i) => `<div class="day"><b>${d}</b>${[0, 1].map((k) => { const y = x.week[i][k]; return `<div>${sw(y.enabled, `data-a="clim" data-f="en" data-d="${i}" data-k="${k}"`, `${d} ${k + 1}`)}${y.enabled ? `<button class="tm" data-a="climclock" data-d="${i}" data-k="${k}"><span data-noi18n>${esc(y.time)}</span></button>` : `<small>${k ? "Tid 2 av" : "Tid 1 av"}</small>`}</div>`; }).join("")}</div>`).join("")}</section>${btn("Samma som måndag alla dagar", act("climall"))}`;
    }
    const w = SCH && SCH[c.key]; if (!w) return b + wait();
    return `${b}<div class="note"><span data-noi18n>${esc(c.name)}</span>. <span>Klar till vald tid och batterinivå. Av = laddar bara enligt pris/Auto.</span></div><section class="card rows">${DAYN.map((d, i) => { const x = w[i]; return `<div class="day one"><div class="sp"><b>${d}</b>${sw(x.enabled, `data-a="sch" data-d="${i}" data-f="enabled"`, d)}</div>${x.enabled ? `<div><button class="tm" data-a="schclock" data-d="${i}"><span data-noi18n>${esc(x.time)}</span></button><div class="step"><button data-a="sch" data-d="${i}" data-f="soc-" aria-label="Minska">−</button><span>${x.soc} %</span><button data-a="sch" data-d="${i}" data-f="soc+" aria-label="Öka">+</button></div></div>` : ""}</div>`; }).join("")}</section>`;
  }
  function pageBil() {
    const c = mainCar(); if (!c) return `<div class="page"><div class="note">Ingen bil hittades.</div></div>`;
    if (bilView) return `<div class="page">${bilSub(c)}</div>`;
    const cs = [...S.cars], m = !simple() && cs.length > 1 ? segm(cs.map((x) => [x.key, `<span data-noi18n>${esc(shortName(x.name))} · ${x.soc ?? "–"} %</span>`]), c.key, (v) => act("swap", null, v)) : "";
    return `<div class="page">${m}${cardsHtml("bil")}</div>`;
  }

  // ---- Hus ----
  const homeSeg = (k, cur, o) => segm(o, cur, (v) => `data-a="home" data-k="${k}" data-v="${v}"`);
  const auto = (t) => t ? `<small>Auto om ${hwLeft(t)}</small>` : "";
  function heatCard() {
    const h = H.heat;
    return `<section class="card">${head("Värme", `<small><span>ute</span> ${f1(h.outside, 0)}°</small>`)}<div class="g2"><div><small>Inne nu</small><div class="v2">${f1(h.inside)}°</div></div><div><small>Måltemperatur</small><div class="v2">${f1(h.target)}°</div></div></div>${homeSeg("heat", h.mode, [["auto", "Auto"], ["on", "Varm"], ["off", "Sänkt"]])}${auto(h.until)}${h.aux && h.aux.on ? auxNote(h.aux) : ""}<div class="g2">${btn("Alla rum", act("rooms"))}${TABS[ER()].includes("historik") ? btn("Senaste dygnet", act("x-hist", "temp")) : ""}</div></section>`;
  }
  const waterCard = () => `<section class="card">${head("Varmvatten")}<div class="v">${f1(H.water.temp, 0)} <small>°C</small></div>${homeSeg("hotwater", H.water.mode, [["auto", "Auto"], ["on", "Till"], ["off", "Från"]])}${auto(H.water.until)}</section>`;
  function spaCard() {
    const s = H.spa, n = (s.bath_windows || []).filter((x) => x.on).length, err = s.error && !/^(none|ok|null|unknown|unavailable)$/i.test(String(s.error).trim()), mode = s.force_heat ? "h" : s.eco ? "e" : "a";
    const b = (k, v, l, on) => `<button type="button" data-a="spa" data-k="${k}" data-v="${v}" class="${on ? "on" : ""}" aria-pressed="${on}">${l}</button>`;
    return `<section class="card">${head("Spabad", s.power_w != null ? `<small>${effekt(s.power_w)}</small>` : "")}<div class="sp"><div class="v">${f1(s.temp)} <small>°C</small></div><small><span>mål</span> ${f1(s.target)}°</small></div>${err ? `<div class="al e">${esc(s.error)}</div>` : ""}<div class="seg">${b("spa_auto", 1, "Auto", mode === "a")}${b("spa_heat", s.force_heat ? 0 : 1, "Värm nu", mode === "h")}${b("spa_eco", s.eco ? 0 : 1, "Eco", mode === "e")}</div>${s.eco_actual && !s.eco_manual ? "<small>Eco på (automatisk)</small>" : ""}${auto(s.force_heat_until || s.eco_until)}<div class="g2">${btn(s.ready_at ? `<span>Klart</span> <span data-noi18n>${esc(s.ready_at)}</span>` : "Klart i tid", act("spaready"))}${ER() === "guest" ? "" : btn(`<span>Badtider</span>${n ? ` (${n})` : ""}`, act("spabath"))}</div></section>`;
  }
  function battCard() {
    const b = EN && EN.battery; if (!b || b.soc == null) return "";
    const s = b.w == null ? "" : b.w > 30 ? `laddar ${f1(b.w / 1000)} kW` : b.w < -30 ? `laddar ur ${f1(-b.w / 1000)} kW` : "vilar";
    return `<section class="card rows">${head("Husbatteri")}${row(`${b.soc} %`, s, can("battery") ? "<span>Öppna</span>" : "", act("battery"))}</section>`;
  }
  function awayCard() {
    return `<section class="card">${head("Hemma eller borta")}${homeSeg("away", H.away ? "away" : "home", [["home", "Hemma"], ["away", "Borta"]])}${H.away ? `<small>${awayNote(H)}</small><label class="fld"><span>Hemkomst (valfritt)</span><input type="datetime-local" id="away-return" value="${esc(awayFuture(H.away_return))}" min="${nowLocalMin()}"></label><small>Huset värms upp i tid före hemkomsten.</small><div class="g2">${btn("Spara hemkomst", act("awayreturn"))}${H.away_return ? btn("Ta bort hemkomst", act("awayreturnclear")) : ""}</div>` : ""}</section>`;
  }
  function pumpCard() {
    const h = H.heat, r = []; if (h.pump_w != null) r.push(kv("Effekt nu", effekt(h.pump_w))); if (h.cop != null) r.push(kv("COP", f1(h.cop)));
    if (h.aux) r.push(kv("Tillsats", h.aux.on ? '<span class="warn">på</span>' : "av") + (h.aux.today_min || h.aux.week_min ? auxNote({ ...h.aux, on: false }) : ""));
    return r.length ? `<section class="card rows">${head("Värmepumpen, detaljer")}${r.join("")}</section>` : "";
  }
  function sunCard() {
    const s = (EN && EN.solar) || {}, w = H.power.solar_w ?? s.w, r = []; if (w == null && s.today_kwh == null) return "";
    const d = PL && PL.solar_days; r.push(kv("Just nu", w == null ? "–" : effekt(w))); if (s.today_kwh != null) r.push(kv("Idag", f1(s.today_kwh) + " kWh")); if (d && d.tomorrow_kwh != null) r.push(kv("Prognos imorgon", f1(d.tomorrow_kwh) + " kWh"));
    if (H.power.solar_limit_pct != null && H.power.solar_limit_pct < 99.5) r.push(kv("Begränsad till", Math.round(H.power.solar_limit_pct) + " %"));
    return `<section class="card rows">${head("Solceller")}${r.join("")}${EN ? row("Mer om solel", "", "", act("solarsheet")) : ""}</section>`;
  }
  function powerCard() {
    const p = H.power, pct = p.limit_kw && p.total_w != null ? (p.total_w / 1000 / p.limit_kw) * 100 : 0;
    return `<section class="card">${head("Effekt nu", p.peak_enabled ? `<small>gräns ${f1(p.limit_kw)} kW</small>` : "")}<div class="v">${p.total_w != null ? effektHtml(p.total_w) : "–"}</div>${p.total_w == null && p.error ? `<small>${esc(p.error)}</small>` : ""}${p.peak_enabled ? bar(pct, pct > 85 ? "bad" : "acc") : ""}${p.net_w != null ? `<small>${p.net_w < -50 ? `Säljer ${effekt(-p.net_w)}` : `Köper ${effekt(Math.max(0, p.net_w))}`}</small>` : ""}${p.ev_w > 50 ? `<small>Elbil ${effekt(p.ev_w)}</small>` : ""}</section>`;
  }

  // ---- Plan ----
  function planChartCard() {
    if (!PC || !PC.slots || !PC.slots.length) return ""; const p = power();
    return `<section class="card"><div class="h"><span>${p && !p.on ? "Skuggplan: så hade huset styrts" : ((PL && PL.headline_parts) || [(PL && PL.headline) || "Planen"]).map((x) => `<span>${esc(x)}</span>`).join(" ")}</span></div>${chart("plan")}<small>Tryck på en timme. Höjden är spotpriset, färgen är vad huset gör.</small></section>`;
  }
  function planRows() {
    const it = (PL && PL.items) || []; if (!it.length) return PL ? `<section class="card"><small>${esc(PL.note || "Inget planerat")}</small></section>` : "";
    const tom = (i) => /^imorgon /.test(i.when || "") && !i.active, d = new Date();
    const r = (i) => { const k = /batteri/i.test(i.title) ? "acc" : /ladda(s|r)? .*värme|värmer|billig/i.test(i.title + i.detail) ? "ok" : /sänk/i.test(i.title) ? "warn" : /ladda/i.test(i.title) ? "acc" : "barc"; return `<div class="now" style="border-left-color:var(--${k})"><div class="sp"><b>${plain(i.title)}</b><small class="r">${plain(tom(i) ? i.when.slice(8) : i.when)}</small></div><small>${esc(i.detail || "")}</small></div>`; };
    const box = (l, off, xs) => xs.length ? `<section class="card rows">${head(l, `<small data-noi18n>${esc(new Date(+d + off * 864e5).toLocaleDateString(loc(), { weekday: "long", day: "numeric", month: "long" }))}</small>`)}${xs.map(r).join("")}</section>` : "";
    return box("Idag", 0, it.filter((i) => !tom(i))) + box("Imorgon", 1, it.filter(tom));
  }
  function whyCard() {
    const now = (EN && EN.now) || [];
    return `<section class="card"><button type="button" class="mini" data-a="x-why" aria-expanded="${whyOpen}">${whyOpen ? "Dölj förklaringen" : "Varför gör huset så här?"}</button>${whyOpen ? (now.map((i) => `<div><b>${esc(i.label)}</b><br><small>${esc(i.text)}</small></div>`).join("") || "<small>Inget beslut loggat de senaste minuterna.</small>") + (owner() ? btn("Tidigare beslut", act("why")) : "") : ""}</section>`;
  }

  // ---- Historik ----
  function pageHistorik() {
    const o = [["energi", "Energi"], ["temp", "Temperatur"], ["pris", "Elpris"]]; if (owner()) o.push(["rapport", "Månad"]);
    if (!o.some(([k]) => k === histView)) histView = "energi";
    const miss = histView === "temp" ? !HIST : histView === "energi" ? !HX : histView === "pris" ? !TL : false;
    return `<div class="page">${reportOpenedHtml()}${segm(o, histView, (v) => act("histview", v))}${miss ? wait() : cardsHtml("historik")}</div>`;
  }
  function sumCard() {
    if (histView !== "energi" || !HX) return ""; const t = HX.totals[hxPeriod];
    const c = t ? [["Använt", t.used_kwh], ["Solel", t.solar_kwh], ["Köpt", t.bought_kwh], ["Sålt", t.sold_kwh], ["Batteri in", t.battery_in_kwh], ["Batteri ut", t.battery_out_kwh]].filter((x, i) => x[1] != null || i === 0 || i === 2) : [];
    return `<section class="card">${segm([["today", "Idag"], ["yesterday", "Igår"], ["7d", "7 dagar"], ["30d", "30 dagar"]], hxPeriod, (v) => act("hp", v))}${c.length ? `<div class="cells wrap" style="--k:${c.length % 3 ? 2 : 3}">${c.map(([l, v]) => `<div><small>${l}</small><b>${v == null ? "–" : f1(v, v >= 100 ? 0 : 1)}</b><small>kWh</small></div>`).join("")}</div>` : `<small>Ingen mätdata</small>`}${t && t.summary ? `<small>${esc(t.summary)}</small>` : ""}<div>${tag("Uppmätt", "g")}</div></section>`;
  }
  function facitCard() {
    const h = histView === "energi" && SV && SV.hindsight; if (!h || h.pct == null) return "";
    return `<section class="card">${head("Facit i efterhand", tag("Beräknat", "a"))}<div class="sp"><small>av bästa möjliga tajmning senaste ${h.days} dygn</small><div class="v nw">${f1(h.pct, 0)} %</div></div>${btn("Varför gjorde huset så här?", act("why"))}</section>`;
  }
  const tempCard = () => histView !== "temp" || !HIST ? "" : `<section class="card">${head("Temperatur inne / ute", "<small>°C</small>")}${line([[HIST.indoor || [], "warn", "Inne"], [HIST.outdoor || [], "acc", "Ute"]], (HIST.t || []).map((x) => String(x).slice(0, 2)), T("Temperatur inne / ute"))}</section>`;
  function pastPrice() {
    if (histView !== "pris" || !TL || !TL.hours) return ""; const k = TL.hours.map((_, i) => i).filter((i) => !(TL.future || [])[i]).slice(-25);
    return `<section class="card">${head("Elpris, senaste dygnet", `<small>${unit()}/kWh</small>`)}${line([[k.map((i) => (TL.price || [])[i]), "acc"]], k.map((i) => TL.hours[i].slice(11, 13)), T("Elpris, senaste dygnet"))}</section><section class="card rows">${row("Priserna framåt", "", "", act("tab", "plan"))}</section>`;
  }
  const ym = (d) => d.getFullYear() + "-" + pad2(d.getMonth() + 1);
  const shift = (m, n) => { const [y, k] = m.split("-").map(Number); return ym(new Date(y, k - 1 + n, 1)); };
  function loadRep(m) { repMonth = m; rep = null; api("monthly-reports/" + m).then((d) => { if (repMonth === m) { rep = d.report || { error: "Rapporten saknas" }; redraw(); } }).catch((e) => { if (repMonth === m) { rep = { error: e.message }; redraw(); } }); }
  function monthCard() {
    if (histView !== "rapport") return ""; const last = shift(ym(new Date()), -1); if (!repMonth) loadRep(last);
    const nav = `<div class="sp">${btn("‹", `${act("x-rep", -1)} aria-label="${T("Föregående månad")}"`, "mini sq44")}<b data-noi18n>${esc(new Date(repMonth + "-15").toLocaleDateString(loc(), { month: "long", year: "numeric" }))}</b>${btn("›", `${act("x-rep", 1)} aria-label="${T("Nästa månad")}"${repMonth >= last ? " disabled" : ""}`, "mini sq44")}</div>`;
    if (!rep) return `<section class="card">${nav}${wait()}</section>`; if (rep.error) return `<section class="card">${nav}<small>${esc(rep.error)}</small></section>`;
    const u = esc(rep.unit || moneyUnit()), kr = (v) => v == null ? "<span>okänt</span>" : `${Math.round(v).toLocaleString(loc())} ${u}`, r = (l, v, s, t) => `<div class="now flat"><div class="sp"><b>${l}</b><b>${v}</b></div><div class="sp"><small>${s}</small>${t}</div></div>`;
    const sus = rep.steering_suspect;
    return `<section class="card">${nav}<div class="v">${kr(rep.total_kr)} <small>total nytta</small></div>${rep.preliminary || rep.partial ? `<small>${rep.counted_days} av ${rep.days_in_month} dagar med data</small>` : ""}</section><section class="card rows">${r("Styrning", sus ? `${kr(sus.low_kr)}–${kr(sus.high_kr)}` : kr(rep.steering_kr), "El flyttad till billigare timmar, räknat mot ett vanligt hushåll", tag("Beräknat", "a"))}${r("Solel", kr(rep.solar_kr), "Uppmätta kWh gånger elpriset", tag("Beräknat", "a"))}${rep.grid_rewards_unknown || rep.grid_rewards_kr ? r("Grid Rewards", rep.grid_rewards_unknown ? "<span>okänt</span>" : kr(rep.grid_rewards_kr), "", "") : ""}${rep.support_kr != null ? r("Elstöd", kr(rep.support_kr), "Elstöd är uppskattat stöd och betalas ut separat.", tag("Uppskattat", "w")) : ""}${sus ? `<div class="note">Styrningsnyttan är över 0,75 kr per köpt kWh, så köpta kWh kan vara undermätta. Därför visas styrningen som intervall tills mätaren verifierats, inte som en exakt siffra.</div>` : ""}</section>`;
  }

  // ---- Ändra kort: dölj och ordning per skärm ----
  function cardsButton(scr) {
    if (!canCards()) return ""; const p = cardPrefs(), n = cardsOnScreen(scr, p).filter((id) => isCardHidden(id, p)).length;
    if (!cardsOnScreen(scr, p).some((id) => !CARD_DEFS[id].locked)) return "";
    return btn(n ? `<span>Ändra kort</span> · ${n} <span>dolda</span>` : "Ändra kort", act("x-cards", scr));
  }
  function cardSheet(scr) {
    cardScr = scr; allCardDefs(); const p = cardPrefs(), ids = cardsOnScreen(scr, p).filter((id) => !CARD_DEFS[id].locked);
    sheet(`<h3><span>Ändra kort</span> · <span>${TABNAME[scr]}</span></h3><div class="note">Välj vilka kort som visas och i vilken ordning. Varningar ligger alltid kvar överst. Valet sparas på den här enheten.</div><div class="card rows">${ids.map((id, i) => `<div class="cr2"><span class="${isCardHidden(id, p) ? "mu" : ""}">${CARD_DEFS[id].title}</span>${btn("↑", `${act("x-cmove", -1, id)} aria-label="Flytta upp"${i ? "" : " disabled"}`, "mini sq44")}${btn("↓", `${act("x-cmove", 1, id)} aria-label="Flytta ner"${i < ids.length - 1 ? "" : " disabled"}`, "mini sq44")}${sw(!isCardHidden(id, p), act("x-chide", null, id), CARD_DEFS[id].title)}</div>`).join("")}</div><div class="g2">${btn("Återställ", act("x-creset"))}${btn("Klar", act("closesheet"), "big")}</div>`);
  }
  function moveCard(id, n) {
    const p = cardPrefs(), all = cardsOnScreen(cardScr, p), ids = all.filter((x) => !CARD_DEFS[x].locked), i = ids.indexOf(id), j = i + n; if (i < 0 || j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]]; [...all.filter((x) => CARD_DEFS[x].locked), ...ids].forEach((x, k) => { p[x] = { ...(p[x] || {}), order: k }; }); saveCardPrefs(p);
  }

  // ---- Inställningar: grupperad lista med värdet till höger ----
  const SECN = { styrning: "Aktiv styrning", temp: "Temperaturer", effekt: "Säkring och effekt", elpris: "Elpris", utrustning: "Utrustning", lampor: "Lampor", grid: "Grid Rewards", notiser: "Notiser", ai: "AI-assistent", logg: "Logg och felrapport", appen: "Appen", konto: "Konto och Premium" };
  const stepper = (k, u) => { const v = SET.values[k], r = SET.rules[k]; if (!r) return ""; return r[0] === "bool" ? sw(v, `data-set="${k}" data-bool="1"`, k) : `<div class="step"><button data-set="${k}" data-d="-${r[3]}" aria-label="Minska"${v <= r[1] ? " disabled" : ""}>−</button><span>${f1(v, r[3] < 1 ? 1 : 0)}${u}</span><button data-set="${k}" data-d="${r[3]}" aria-label="Öka"${v >= r[2] ? " disabled" : ""}>+</button></div>`; };
  const sharp = () => SHD ? !!(!SHD.active && SHD.planner_cloud && SHD.planner_cloud.active) : null;
  function needs() {                                               // hämtar det listan visar, en gång, och ritar om när det kommit
    const again = () => { if (st.full && !st.nested && sheetOpen()) settingsSheet(); };
    if (owner() && SHD === null && !shadowPending) { shadowPending = true; api("shadow").then((d) => { SHD = d; again(); }).catch(() => {}).finally(() => { shadowPending = false; }); }
    if (!FL && !flowPending) { flowPending = true; api("flow").then((d) => { FL = d; if (setSec === "utrustning") again(); }).catch(() => {}); }
    if (owner() && lamps === null) { lamps = undefined; api("lamp-menu").then((d) => { lamps = d; again(); }).catch((e) => { lamps = { error: e.message }; if (setSec === "lampor") again(); }); }
  }
  const SEC = {
    "": () => {
      const v = SET.values, o = owner(), sh = sharp(), r = (k, s, val) => row(SECN[k], s, val, act("x-sec", k)), spa = !(H && H.has_spa === false);
      return (o ? grp("Styrning", r("styrning", "", sh == null ? "" : sh ? "På" : "Skuggläge") + r("temp", spa ? "Huset och spabadet" : "", `${f1(v.temp_expensive)}–${f1(v.temp_cheap)}°`) + r("effekt", "", `${v.fuse_size_a ?? "–"} A${v.peak_shaving_enabled ? `, ${f1(v.power_limit_kw)} kW` : ""}`) + r("elpris", "", v.nordpool_vat_enabled == null ? "" : v.nordpool_vat_enabled ? "med moms" : "utan moms") + r("utrustning", "", S && S.health && S.health.length ? `<span class="bad">${S.health.length} svarar inte</span>` : "") + r("lampor", "", lamps && lamps.config ? `${(lamps.config.app_buttons || []).length} på Hem` : "") + (SET.has_tibber ? r("grid", "", "") : "")) + grp("Notiser och hjälp", r("notiser", "", NP ? `${NP.filter((c) => c.on).length} av ${NP.length}` : "") + r("ai", "", "") + r("logg", "", "")) : grp("Utrustning", r("utrustning", "", ""))) +
        grp("App och konto", r("appen", "Språk, tema, uppdatering", `<span data-noi18n>${esc(I18N.languages[I18N.lang] || "")}</span>`) + (TABS[ER()].includes("nyheter") ? row("Nyheter", "", "", act("tab", "nyheter")) : "") + r("konto", "", ROLE === "owner" ? "" : esc(ME || ""))) + versionFooter();
    },
    styrning: (b) => `<div class="card rows">${b.styr()}</div>${btn("Visa planen", act("tab", "plan"))}<div class="note">En ny enhet stannar i skuggläge tills du har bekräftat den, även när brytaren är på.</div>`,
    temp: () => { const spa = !(H && H.has_spa === false), s = H && H.spa, n = s ? (s.bath_windows || []).filter((x) => x.on).length : 0;
      return grp("Huset", set("Vid billig el", "Lagrar värme i huset", stepper("temp_cheap", "°")) + set("Vid dyr el", "", stepper("temp_expensive", "°")) + set("Aldrig under", "", stepper("indoor_min", "°")) + set("Aldrig över", "", stepper("indoor_max", "°"))) + (spa ? grp("Spabad", set("Normalt", "", stepper("spa_normal_temp", "°")) + set("Eco, lägst", "Utanför badtiderna", stepper("spa_low_temp", "°")) + row("Badtider", "", s ? `${n} <span>av 7 dagar</span>` : "", act("spabath"))) : ""); },
    effekt: () => `<div class="card rows">${set("Huvudsäkring", "Står på säkringen i elcentralen", stepper("fuse_size_a", " A"))}${set("Effektvakt", "Håller nere effekttopparna", stepper("peak_shaving_enabled"))}${SET.values.peak_shaving_enabled ? set("Effektgräns", "", stepper("power_limit_kw", " kW")) : ""}</div>${row2(row("Effekttoppar denna månad", "", "", act("peaks")))}`,
    elpris: () => { const v = SET.values.nordpool_vat_enabled; return `<div class="card rows">${set("Räkna med moms", v == null ? "nuvarande läge okänt" : "Gäller både planen och priserna du ser", sw(v, 'data-set="nordpool_vat_enabled" data-bool="1"', "Räkna med moms"))}</div><div class="note">Priserna växlar om efter några sekunder.</div>`; },
    utrustning: (b) => { const bad = (S && S.health) || [], on = ((FL && FL.nodes) || []).filter((n) => n.key !== "hus"); return (bad.length ? grp("Svarar inte", bad.map((x) => `<div class="note bad">${esc(x)}</div>`).join("") + `<div class="note">${btn("Skicka felrapport", act("sendlog"))}</div>`) : "") + grp("I ditt hus", on.map((n) => kv(`<span>${esc(n.label)}</span>`, effekt(n.w))).join("")) + `<div class="card">${b.utrustning()}</div>`; },
    lampor: () => {
      if (!lamps) return wait(); if (lamps.error) return `<div class="al e">${esc(lamps.error)}</div>`;
      const c = lamps.config, can1 = lamps.entitled, g = c.groups || [];
      return `<div class="note">Välj vilka grupper du vill kunna tända och släcka på Hem. Tryck på en grupp för att välja lampor.</div>${can1 ? "" : '<div class="al">Lampmenyn ingår när du registrerar dig</div>'}<div class="card rows">${g.map((x) => `<div class="cr2"><button type="button" class="lb" ${act("x-lgrp", x.id)}${can1 ? "" : " disabled"}><span><span data-noi18n>${esc(x.name)}</span><small>${x.entities.length} ${x.entities.length === 1 ? "lampa" : "lampor"}</small></span></button>${sw((c.app_buttons || []).includes(x.id), act("x-lshow", x.id), x.name, !can1)}</div>`).join("") || `<div class="note">Inga grupper ännu.</div>`}</div>${can1 ? btn("Ny grupp", act("x-lnew"), "big") + (lampEnts && lampEnts.ha_groups.length ? grp("Läs in grupper från Home Assistant", lampEnts.ha_groups.map((x, i) => row(`<span data-noi18n>${esc(x.name)}</span>`, "", String(x.entities.length), act("x-limp", i))).join("")) : "") : ""}<div class="note">Scheman och nattregel ställs in på webben.</div>`;
    },
    grid: (b) => `<div class="card">${b.grid(true)}</div>`,
    notiser: (b) => `<div class="card">${b.notiser()}</div>`,
    ai: (b) => b.ai().replace(/<div id/g, '<div class="card" id'),
    logg: (b) => `<div class="card">${b.logg()}</div>`,
    appen: () => {
      const o = owner(), cs = (S && S.cars) || [], m = themeMode(), links = [[DISCORD_URL, "Discord", "Fråga andra användare"], [I18N.TRANSLATE_URL, "Hjälp till att översätta", ""], [SPONSOR_URL, "Sponsra EnergyWizard", ""]];
      const pick2 = (id, opts, cur) => `<select data-stsel="${id}"${id === "lang" ? " data-noi18n" : ""}>${opts.map(([k, l]) => `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
      return (isNativeApp() ? "" : grp("Tema", `<div class="pad">${segm([["auto", "Följ systemet"], ["light", "Ljust"], ["dark", "Mörkt"]], m, (v) => act("x-theme", v))}</div>`)) + grp("Språk", set("Språk / Language", "", pick2("lang", Object.entries(I18N.languages), I18N.lang))) +
        (cs.length ? grp("Bilar", set("Huvudbil", "Visas först på Bil", pick2("car", cs.map((c) => [c.key, c.name]), (mainCar() || {}).key)) + (cs.length > 1 ? set("Visa bara huvudbilen", "", sw(simple(), act("x-simple"), "Visa bara huvudbilen")) : "")) : "") +
        (canCards() ? grp("Kort på skärmarna", (allCardDefs(), TABS[ER()].filter((k) => k !== "nyheter").map((k) => { const p = cardPrefs(), ids = cardsOnScreen(k, p).filter((id) => !CARD_DEFS[id].locked); return ids.length ? row(TABNAME[k], "", `${ids.filter((id) => !isCardHidden(id, p)).length} av ${ids.length} visas`, act("x-cards", k)) : ""; }).join(""))) : "") +
        grp("Uppdatering", (verText() ? `<div class="note">${verText()}</div>` : "") + (UPD && UPD.status && UPD.status.outdated ? row("Uppdatera", "", "", act("update")) : "") + (o && AUTOUPD ? set("Autouppdatering", AUTOUPD.kind === "addon" ? "Nya versioner installeras automatiskt på natten via Home Assistant, med backup först." : "Nya versioner installeras automatiskt på natten och provas.", sw(AUTOUPD.auto_update !== false, 'data-s="autoupd"', "Autouppdatering")) : "") + row("Ladda om appen", "", "", 'data-s="reload"') + (isStandalone() ? "" : row(installEvt ? "Installera appen" : "Lägg till på hemskärmen", "", "", 'data-s="install"'))) +
        grp("Utseende", `<div class="pad">${segm([["stram", "Stram"], ["new", "Mjuk"], ["flat", "Platt"], ["classic", "Klassisk"]], "stram", (v) => `data-s="style:${v}"`)}</div>`) +
        grp("Gemenskap", links.map(([u, l, s]) => `<a class="lb" href="${u}" target="_blank" rel="noopener"><span><span>${l}</span>${s ? `<small>${s}</small>` : ""}</span><span class="lbv"><i aria-hidden="true">›</i></span></a>`).join("") + (o ? set("Påminn mig en gång i månaden", "", sw(SPONSOR && SPONSOR.enabled, 'data-s="sponsornotice"', "Påminn mig en gång i månaden")) : ""));
    },
    konto: () => `${owner() && PL && PL.planner_cloud ? `<div class="card">${premiumStripHtml(PL.planner_cloud)}</div>` : ""}${ER() !== "owner" ? `<div class="note">${ER() === "guest" ? "Gästläge: du kan titta på allt men inte ändra." : "Dina inställningar är bara bil, schema och ljus."}</div>` : ""}${ROLE === "owner" ? grp("Visa appen som", `<div class="pad">${segm([["", "Admin"], ["family", "Familj"], ["guest", "Gäst"]], VIEWAS, (v) => act("viewas", v))}</div>`) : ""}<div class="card rows">${kv("Inloggad som", esc(ME === "owner" ? "ägare" : ME || "–"))}${row("Familjelogg", "Vem som har ändrat vad", "", act("log"))}${owner() && NEWS ? row("Veckobrev med nyheter", "Varje torsdag kl 11, via e-post", "", act("newsopen")) : ""}${row("Logga ut", "", "", 'data-s="logout"')}</div>`,
  };
  const row2 = (r) => `<div class="card rows">${r}</div>`;
  function settings(bodies) {                                      // anropas av settingsSheet i app.js: samma data och samma klick
    if (!SEC[setSec] || (!owner() && !["", "utrustning", "appen", "konto"].includes(setSec))) setSec = "";
    if (!st.full) st.solo = true;
    needs(); if (setSec === "lampor" && lampEnts === null && lamps && lamps.entitled) { lampEnts = undefined; api("lamp-menu/entities").then((d) => { lampEnts = d; }).catch((e) => { lampEnts = { entities: [], ha_groups: [] }; lampErr = e.message; }).finally(() => { if (st.full && !st.nested && sheetOpen() && setSec === "lampor") settingsSheet(); }); }
    const p = document.querySelector("#sheet .panel"), keep = st.full && p && p.dataset.sec === setSec ? p.scrollTop : 0;
    st.full = true; st.nested = false; st.drawing = true;
    sheet(`${back(setSec ? SECN[setSec] : "Inställningar", act("closesheet"))}${SEC[setSec](bodies)}`); st.drawing = false;
    const q = document.querySelector("#sheet .panel"); if (q) { q.dataset.sec = setSec; q.scrollTop = keep; }
  }
  function go(sec) {
    const nested = st.full && !$("#sheet").hidden; if (setSec === sec && nested) return;
    setSec = sec; if (sec === "grid") GRD = null; if (sec === "notiser") NL = null; if (sec === "logg") { LG = null; LOGREQ = null; } if (sec === "styrning") SHD = null;
    if (nested) { try { history.pushState({ s: 1, page, sec }, ""); } catch (e) {} }
    st.full = nested; st.solo = !nested; settingsSheet();
  }
  function onSheet(el, wasOpen) {                                  // ark ovanpå inställningarna får en egen bakåtpost
    if (!st.drawing && st.full && wasOpen && !st.nested) { st.nested = true; try { history.pushState({ s: 1, page, sec: setSec }, ""); } catch (e) {} }
    if (!st.drawing && !wasOpen) { st.full = false; st.nested = false; }
    el.classList.toggle("stfull", !!st.drawing);
  }
  function leave(f) {                                              // lämna inställningarna helt: ta bort deras bakåtposter först, annars måste man backa flera gånger
    const n = (setSec && !st.solo ? 2 : 1) + (st.nested ? 1 : 0), ok = st.full && history.state && history.state.s;
    if (!ok) { if (sheetOpen() && history.state && history.state.s) { st.then = f; return history.back(); } $("#sheet").hidden = true; closed(); return f(); }
    st.then = f; history.go(-n);
  }
  function onBack() {                                              // true = inställningarna ritades om, arket ska vara kvar
    if (st.then) { const f = st.then; st.then = null; $("#sheet").hidden = true; closed(); f(); return true; }
    if (!st.full) return false;
    if (st.nested) { st.nested = false; settingsSheet(); return true; }
    if (setSec && !st.solo) { setSec = ""; settingsSheet(); return true; }
    return false;
  }
  const closed = () => { st.full = false; st.nested = false; st.solo = false; $("#sheet").classList.remove("stfull"); };
  const redraw = () => { if (!sheetOpen()) render(); };

  // ---- lampgrupper ----
  async function saveLamps(cfg) { try { const r = await api("lamp-menu", { config: cfg }); lamps = { ...lamps, config: r.config }; LJ = null; loadLights(); toast("Sparat"); return true; } catch (e) { toast(e.message); return false; } }
  function lampSheet(g) {
    const ents = (lampEnts && lampEnts.entities) || []; let on = new Set(g.entities);
    const all = [...ents, ...g.entities.filter((e) => !ents.some((x) => x.entity === e)).map((e) => ({ entity: e, name: e }))].sort((a, b) => on.has(b.entity) - on.has(a.entity));
    sheet(`<h3>Lampgrupp</h3><label class="fld"><span>Namn</span><input id="lgname" maxlength="60" value="${esc(g.name)}"></label>${lampErr ? `<div class="al e">${esc(lampErr)}</div>` : ""}<div class="card rows">${all.map((x) => set(`<span data-noi18n>${esc(x.name)}</span>`, "", sw(on.has(x.entity), `data-ent="${esc(x.entity)}"`, x.name))).join("") || `<div class="note">${lampEnts ? "Inga lampor hittades i Home Assistant." : "Laddar…"}</div>`}</div><div class="g2">${btn("Ta bort gruppen", 'data-x="del"', "mini bad")}${btn("Spara", 'data-x="ok"', "big")}</div>`);
    $("#sheet").onclick = async (e) => {
      if (e.target.id === "sheet") return closeSheet();
      const s = e.target.closest("[data-ent]"); if (s) { const k = s.dataset.ent; on.has(k) ? on.delete(k) : on.add(k); s.classList.toggle("on", on.has(k)); s.setAttribute("aria-checked", on.has(k)); return; }
      const b = e.target.closest("[data-x]"); if (!b) return; const c = JSON.parse(JSON.stringify(lamps.config)), i = c.groups.findIndex((x) => x.id === g.id);
      if (b.dataset.x === "del") { if (i < 0) return closeSheet(); c.groups.splice(i, 1); c.app_buttons = (c.app_buttons || []).filter((x) => x !== g.id); }
      else { const n = { ...g, name: $("#lgname").value.trim() || g.name, entities: [...on] }; if (i < 0) { c.groups.push(n); c.app_buttons = [...(c.app_buttons || []), n.id]; } else c.groups[i] = n; }
      if (await saveLamps(c)) closeSheet();
    };
  }
  function confirmOff(from) {
    sheet(`<h3>Stänga av aktiv styrning?</h3><div class="note">Huset går till skuggläge. Värmepump, laddbox och spabad följer då sina egna inställningar.</div><div class="note">Planen räknas fortfarande och visas som skuggplan. Du kan slå på igen när du vill.</div><div class="g2">${btn("Avbryt", act("closesheet"))}${btn("Stäng av", 'data-x="off"', "mini bad")}</div>`);
    $("#sheet").onclick = async (e) => {
      if (e.target.id === "sheet") return closeSheet(); if (!e.target.closest("[data-x]")) return;
      try { if (from === "hem") { await api("planner/opt-out", {}); PL = await api("plan").catch(() => PL); SHD = null; } else SHD = await api("shadow", { active: true, lang: I18N.lang }); toast("Aktiv styrning är avstängd. Huset är i skuggläge och ingenting styrs."); } catch (er) { toast(er.message); } closeSheet(); };
  }

  // ---- klick: bara knapparna som finns i den här stilen (x-...) ----
  function click(a, b, c, v) {
    if (a === "why" && owner()) { whySheet(); return true; }
    if (a === "planneroptout" && owner()) { confirmOff("hem"); return true; }
    if (a === "settings") { NL = null; go(""); return true; }
    if (a === "tab") { if (v !== "bil" || page !== "bil") bilView = ""; if (sheetOpen()) { leave(() => switchTab(v)); return true; } if (v === "bil" && page === "bil") bilView = ""; return false; }
    if (!a.startsWith("x-")) return false;
    const need = { "x-off": 1, "x-on": 1, "x-lgrp": 1, "x-lnew": 1, "x-limp": 1, "x-lshow": 1, "x-rep": 1 };
    if (need[a] && !owner()) { toast(ER() === "guest" ? "Gästläge – du kan bara titta" : "Det här kan bara administratören ändra"); return true; }
    const top0 = () => { const p = document.querySelector(".page"); if (p) p.scrollTop = 0; };
    if (a === "x-sec") go(v);
    else if (a === "x-bil") { bilView = v; render(); top0(); }
    else if (a === "x-car") { LS.set("ew_primary", c); bilView = ""; switchTab("bil"); }
    else if (a === "x-hist") { histView = v; LS.set("ew_hist_view", v); switchTab("historik"); }
    else if (a === "x-why") { whyOpen = !whyOpen; render(); }
    else if (a === "x-rep") { loadRep(shift(repMonth, +v)); render(); }
    else if (a === "x-off") confirmOff(v);
    else if (a === "x-on") { const x = document.createElement("button"); x.dataset.a = "planneroptin"; x.hidden = true; document.body.appendChild(x); x.click(); x.remove(); }
    else if (a === "x-theme") setTheme(v);
    else if (a === "x-simple") { LS.set("ew_simple", simple() ? "" : "1"); settingsSheet(); }
    else if (a === "x-cards") { if (canCards()) cardSheet(v); }
    else if (a === "x-cmove") { moveCard(c, +v); cardSheet(cardScr); }
    else if (a === "x-chide") { const p = cardPrefs(); p[c] = { ...(p[c] || {}), hidden: !isCardHidden(c, p) }; saveCardPrefs(p); cardSheet(cardScr); }
    else if (a === "x-creset") { const p = cardPrefs(); cardsOnScreen(cardScr, p).forEach((id) => { delete p[id]; }); saveCardPrefs(p); toast("Korten är återställda"); cardSheet(cardScr); }
    else if (a === "x-lgrp") lampSheet(lamps.config.groups.find((g) => g.id === v));
    else if (a === "x-lnew") lampSheet({ id: "g" + Date.now(), name: T("Ny grupp"), entities: [], schedules: [] });
    else if (a === "x-limp") { const g = lampEnts.ha_groups[+v]; if (g) lampSheet({ id: "g" + Date.now(), name: g.name, entities: g.entities, schedules: [] }); }
    else if (a === "x-lshow") { const k = JSON.parse(JSON.stringify(lamps.config)), l = k.app_buttons || []; k.app_buttons = l.includes(v) ? l.filter((x) => x !== v) : [...l, v]; saveLamps(k).then(() => { if (st.full) settingsSheet(); }); }
    return true;
  }
  function setTheme(n) {
    try { if (n === "auto") { localStorage.removeItem("ew_theme"); localStorage.removeItem("ew_wd2_theme"); } else { localStorage.setItem("ew_theme", n); localStorage.setItem("ew_wd2_theme", n); } } catch (e) {}
    if (n === "auto") document.documentElement.removeAttribute("data-theme"); else document.documentElement.setAttribute("data-theme", n);
    applyLook(); settingsSheet();
  }
  document.addEventListener && document.addEventListener("change", async (e) => {
    const s = e.target.closest && e.target.closest("[data-stsel]"); if (!s) return;
    if (s.dataset.stsel === "car") { LS.set("ew_primary", s.value); return; }
    if (owner()) { try { await api("setup/language", { language: s.value }); } catch (er) {} } I18N.set(s.value);
  });
  async function whySheet() {                                      // facit och varför: samma uppgifter som /api/why lämnar
    const hs = SV && SV.hindsight; let d = null, err = ""; try { d = await api("why"); } catch (e) { err = e.message; }
    const item = (i) => `<div class="now"><b>${esc(i.label || "")}</b><br><small>${esc(i.text || "")}</small></div>`;
    sheet(`<h3>Varför gjorde huset så här?</h3>${hs && hs.pct != null ? `<div class="v">${f1(hs.pct, 0)} % <small>av bästa möjliga tajmning senaste ${hs.days} dygn</small></div><div class="note">Samma köpta el och samma timpriser, billigaste timmarna i efterhand med timtak som dagens högsta timme. Komfort, batterislitage och solel ingår inte.</div>` : ""}${err ? `<div class="al e">${esc(err)}</div>` : ""}${d && d.shadow ? `<div class="al">Skuggläge: besluten simuleras, ingenting skickas skarpt.</div>` : ""}${d && d.current && d.current.length ? `<div class="card rows">${d.current.map(item).join("")}</div>` : d ? `<div class="note">Inga beslut ännu. När motorn utvärderat huset visas besluten här.</div>` : ""}${d && d.changes && d.changes.length ? `<div class="h">Senaste beslutsväxlingarna</div>${d.changes.map((x) => `<div><small data-noi18n>${esc(String(x.at || "").slice(5, 16).replace("T", " "))}</small><div class="card rows">${(x.items || []).map(item).join("")}</div></div>`).join("")}` : ""}${btn("Stäng", act("closesheet"))}`);
  }
  async function load(p) {                                         // det skärmarna visar utöver app.js egen hämtning
    const jobs = [];
    if (p === "bil") { if (!SCH) jobs.push(api("schedule").then((d) => { SCH = d; })); if (!CLIM) jobs.push(api("schedule/climate").then((d) => { CLIM = d; })); loadClock(); }
    if (p === "bil" && !PL) jobs.push(api("plan").then((d) => { PL = d; }));
    if (p === "hus") { jobs.push(api("energy").then((d) => { EN = d; })); if (!PL) jobs.push(api("plan").then((d) => { PL = d; })); }
    if (p === "historik") loadSavings();
    await Promise.all(jobs.map((j) => j.catch(() => {})));
  }

  // ---- inga emojis: text från motorn och delade kort rensas efter översättningen ----
  const EMO = /(?![©®™↔↕])[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}]|\uFE0F|\u200D/gu;
  const clean = (n) => {
    if (n.nodeType === 3) { const t = n.textContent; EMO.lastIndex = 0; if (!EMO.test(t)) return; const x = (n.parentElement && n.parentElement.closest("[data-noi18n]") ? t : T(t)).replace(EMO, "").replace(/ {2,}/g, " "); n.textContent = /^\s*\p{Extended_Pictographic}/u.test(t) ? x.replace(/^\s+/, "") : x; return; }
    if (n.nodeType === 1 && !["SCRIPT", "STYLE", "TEXTAREA"].includes(n.tagName)) for (let c = n.firstChild; c; c = c.nextSibling) clean(c);
  };
  if (typeof MutationObserver !== "undefined" && document.body) new MutationObserver((ms) => { if (!document.documentElement.hasAttribute("data-stram")) return; for (const m of ms) { if (m.type === "characterData") clean(m.target); else m.addedNodes.forEach(clean); } }).observe(document.body, { childList: true, subtree: true, characterData: true });

  window.EWStram = { top, tabs, pages, cardDefs, cardsButton, settings, go, onSheet, onBack, closed, click, load, confirmOff, isSettings: () => st.full && !st.nested && sheetOpen() };
})();
