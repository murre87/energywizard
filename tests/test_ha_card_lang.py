"""#774: tjeckiska i korttexterna, flödets namn utifrån nyckeln, kortväljare och aria på samma språk."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NODE_TEST = r"""
const fs = require("fs");
class HTMLElement {
  attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [] }; return this.shadowRoot; }
  dispatchEvent() { return true; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  appendChild() {}
}
global.HTMLElement = HTMLElement;
const registry = new Map();
global.customElements = { get: (t) => registry.get(t), define: (t, c) => registry.set(t, c) };
global.document = { createElement: (tag) => { const C = registry.get(tag); return C ? new C() : new HTMLElement(); }, documentElement: { lang: "" } };
global.window = globalThis;
global.CustomEvent = class { constructor(type, opts) { this.type = type; this.detail = opts.detail; } };
eval(fs.readFileSync(process.argv[1], "utf8"));

const flow = [
  { k: "sol", l: "Elnät", i: "☀️", w: 1200, on: true, d: "1.2 kW", r: "source" },
  { k: "nat", l: "Elnät", i: "🔌", w: 2100, on: true, d: "Köper 2.1 kW", r: "grid" },
  { k: "hus", l: "Hemmet", i: "🏠", w: 3300, on: true, d: "3.3 kW", r: "hub" },
  { k: "varmepump", l: "Värmepump", i: "🌡️", w: 800, on: true, d: "Går · inne 21.0 °C", r: "load" },
  { k: "ev_volvo", l: "Volvo EX40", i: "🚗", w: 3700, on: true, d: "Laddar 3.7 kW · 40 %", r: "load" },
];
const why = { varmepump: "Pumpen väntar på billigare el." };
function card(lang) {
  const el = new (registry.get("energywizard-house-card"))();
  el.setConfig({ language: lang, tab: "now" });
  el.hass = { language: lang, states: { "sensor.energywizard_kort": { attributes: { flow, why, price: { now: 1.2, mode: "C" }, unit: "kr" } } } };
  return el.shadowRoot.innerHTML;
}
const cs = card("cs");
if (!cs.includes("Síť") || !cs.includes("Slunce") || !cs.includes("Tepelné čerpadlo")) throw new Error("cs namn: " + cs);
if (cs.includes("Elnät") || cs.includes("Värmepump") || cs.includes(">Köper")) throw new Error("cs visade svenska namn");
if (!cs.includes("Odebírá") || !cs.includes("Volvo EX40")) throw new Error("cs status eller bilnamn: " + cs);
if (!cs.includes('aria-label="Tok energie"')) throw new Error("cs aria");
if (!cs.includes("Pumpen väntar på billigare el.")) throw new Error("varför-texten ska lämnas");
if (!cs.includes("Teď") || cs.includes(">Nu<")) throw new Error("cs flik");
const house = window.customCards.find((c) => c.type === "energywizard-house-card");
if (!house || house.name !== "EnergyWizard: Dům") throw new Error("kortväljare cs: " + (house && house.name));

const en = card("en");
if (!en.includes("Grid") || !en.includes("Heat pump") || !en.includes("Buying")) throw new Error("en: " + en);
if (en.includes("Elnät") || en.includes("Köper")) throw new Error("en visade svenska");
if (!en.includes("Volvo EX40") || !en.includes('aria-label="Energy flow"')) throw new Error("en bil eller aria");
if (window.customCards.find((c) => c.type === "energywizard-house-card").name !== "EnergyWizard: House") throw new Error("kortväljare en");

const sv = card("sv");
if (!sv.includes("Elnät") || !sv.includes("Köper") || !sv.includes("Värmepump")) throw new Error("sv: " + sv);
if (!sv.includes('aria-label="Energiflöde"')) throw new Error("sv aria");
if (window.customCards.find((c) => c.type === "energywizard-house-card").name !== "EnergyWizard: Hemmet") throw new Error("kortväljare sv");

const ed = registry.get("energywizard-house-card").getConfigElement();
ed.hass = { language: "cs", states: {} };
ed.setConfig({ type: "custom:energywizard-house-card", language: "cs-CZ" });
if (ed._data().language !== "cs") throw new Error("cs-CZ: " + ed._data().language);
const formLang = ed._lang();
if (formLang !== "cs") throw new Error("redigerarens språk: " + formLang);
console.log("lang-ok");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_kort_flode_och_valjare_foljer_sprak():
    r = subprocess.run(["node", "-e", NODE_TEST, str(ROOT / "ha-cards" / "energywizard-cards.js")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "lang-ok" in r.stdout, r.stdout + r.stderr


LIVE_TEST = r"""
const fs = require("fs"), vm = require("vm");
function render(lang) {
  const ctx = vm.createContext({ window: { I18N: lang ? { lang } : undefined } });
  vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
  const svg = ctx.window.EWLiveFlow.svg({ nodes: [
    { key: "nat", label: "Elnät", icon: "🔌", role: "grid", w: 2100, active: true, detail: "Köper 2.1 kW" },
    { key: "varmepump", label: "Värmepump", icon: "🌡️", role: "load", w: 800, active: true, detail: "Går" },
    { key: "ev_volvo", label: "Volvo EX40", icon: "🚗", role: "load", w: 3700, active: true, detail: "Laddar 3.7 kW" },
  ] }, {});
  const name = ctx.window.EWLiveFlow.name({ key: "sol", label: "Sol" });
  return { svg, name };
}
const en = render("en");
if (!en.svg.includes("Grid") || !en.svg.includes("Heat pump") || !en.svg.includes("Volvo EX40")) throw new Error(en.svg);
if (en.svg.includes("Elnät") || en.svg.includes("Värmepump")) throw new Error("en visade svenska namn");
if (!en.svg.includes('aria-label="Electricity right now"')) throw new Error("en aria");
if (en.name !== "Solar") throw new Error("en sol: " + en.name);
const cs = render("cs");
if (!cs.svg.includes("Síť") || !cs.svg.includes("Tepelné čerpadlo") || cs.name !== "Slunce") throw new Error("cs");
if (!cs.svg.includes('aria-label="Elektřina právě teď"')) throw new Error("cs aria");
const sv = render("");
if (!sv.svg.includes("Elnät") || !sv.svg.includes("Värmepump") || !sv.svg.includes('aria-label="Elen just nu"')) throw new Error("sv");
if (sv.name !== "Sol") throw new Error("sv sol");
console.log("live-ok");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node saknas")
def test_webbens_flode_namnger_noderna_utifr_nyckel():
    r = subprocess.run(["node", "-e", LIVE_TEST, str(ROOT / "smartbox" / "static" / "liveflow.js")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "live-ok" in r.stdout, r.stdout + r.stderr
