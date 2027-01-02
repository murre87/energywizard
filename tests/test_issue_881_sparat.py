"""#881: Sparat är tajmningen. Uppskattat elstöd läggs inte på siffran."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NODE = r"""
const fs = require("fs");
const vm = require("vm");

function el() {
  return {
    style: { setProperty() {} },
    classList: { add() {}, remove() {}, contains() { return false; }, toggle() {} },
    dataset: {},
    setAttribute() {},
    removeAttribute() {},
    addEventListener() {},
    appendChild() {},
    remove() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
}

function context() {
  const document = {
    readyState: "loading",
    currentScript: null,
    documentElement: el(),
    body: el(),
    addEventListener() {},
    createElement: () => el(),
    getElementById: () => el(),
    querySelector: () => el(),
    querySelectorAll: () => [],
  };
  const ctx = vm.createContext({
    console,
    document,
    localStorage: { getItem: () => null, setItem() {} },
    navigator: { userAgent: "" },
    location: { search: "", hash: "" },
    URLSearchParams,
    history: { replaceState() {} },
    innerWidth: 400,
    innerHeight: 800,
    matchMedia: () => ({ matches: true }),
    setTimeout() {},
    clearTimeout() {},
    setInterval() {},
    fetch: async () => ({ ok: false, json: async () => ({}) }),
    HTMLElement: class HTMLElement {},
    customElements: { get() {}, define() {} },
  });
  ctx.window = ctx;
  ctx.addEventListener = () => {};
  ctx.removeEventListener = () => {};
  return ctx;
}

const webTail = `
savingsPeriod = "month";
const month = {
  periods: {
    month: { saved_kr: 40, support_kr: 60, pct: 12, kwh: 10, paid_kr: 200, days: 8 },
    week: { saved_kr: 10, pct: 5, kwh: 2, paid_kr: 40, days: 7 },
    support_pending: true,
  },
  benefit: null,
  hindsight: { pct: 42, days: 29 },
};
const card = savingsCardHtml(month);
if (!card.includes("Facit i efterhand") || !card.includes("42 %") || !card.includes("Varför gjorde huset så här?")) throw new Error(card);
if (!card.includes("Sparat genom smart tajmning")) throw new Error(card);
const hero = card.match(/id="savnum" data-val="([^"]+)"/);
if (!hero || !hero[1].startsWith("+40") || hero[1].includes("100")) throw new Error(card);
if (/uppskattat elstöd|Elstödet är inte inräknat/.test(card)) throw new Error(card);
const negative = savingsCardHtml({
  periods: { month: { saved_kr: -10, support_kr: 60, pct: -4, kwh: 10, paid_kr: 80, days: 3 } },
  benefit: null,
});
const neg = negative.match(/id="savnum" data-val="([^"]+)"/);
if (!neg || !neg[1].includes("10") || neg[1].includes("50")) throw new Error(negative);
const zero = econSavedTile({ saved_kr: 0, support_kr: 225, pct: 0, support_pending: true }, (v) => String(v) + " kr");
if (!zero.includes("Sparat genom tajmning") || !zero.includes("+0 kr") || zero.includes("225") || /elstöd/i.test(zero)) throw new Error(zero);
`;

const appTail = `
S = { currency_symbol: "kr" };
ROLE = "owner";
SV = {
  ok: true,
  periods: {
    month: { saved_kr: 40, support_kr: 60, pct: 12, days: 8 },
    support_pending: true,
  },
  money: {},
  hindsight: { pct: 42, days: 29 },
};
svPeriod = "month";
const shown = svShown({ saved_kr: 40, support_kr: 60, pct: 12 });
if (shown.kr !== 40 || shown.support !== 0) throw new Error(JSON.stringify(shown));
if (svShown({ saved_kr: 0, support_kr: 60 }).kr !== 0) throw new Error("zero became support");
if (svShown({ saved_kr: -8, support_kr: 60 }).kr !== -8) throw new Error("negative became support");
const line = svLine();
if (!line.includes("Sparat mot ett vanligt hushåll") || !line.includes('data-val="+40"') || !line.includes("(+12 %)")) throw new Error(line);
if (!line.includes("Facit i efterhand") || !line.includes("42 %")) throw new Error(line);
// 40 kr tajmning + 60 kr elstöd = 100: beloppet får aldrig visas. Bara "100" räcker inte
// som förbud - stapelbredder är legitimt 100 %.
if (/elstöd/i.test(line) || line.includes("+100") || line.includes("100 kr")) throw new Error(line);
EN = { house: {} };
const grid = quickGrid({}, {}, null, true);
if (!grid.includes("Sparat · Månad") || !grid.includes("+40") || /elstöd/i.test(grid) || grid.includes("+100") || grid.includes("100 kr")) throw new Error(grid);
`;

const cardTail = `
const cardObj = Object.create(EnergyWizardEconomyCard.prototype);
cardObj._config = { language: "sv" };
cardObj._period = "month";
const ecoHtml = cardObj._body({ eco: { month: { saved: 40, support: 60, pct: 12, buy: 10, sell: 1, net: 9 } } }, EW_TEXT.sv, "kr");
if (!ecoHtml.includes("Sparat genom tajmning") || !ecoHtml.includes("+40,00 kr") || !ecoHtml.includes("12 % billigare")) throw new Error(ecoHtml);
if (ecoHtml.includes("+100") || ecoHtml.includes("100 kr") || ecoHtml.includes("100,00") || /elstöd/i.test(ecoHtml)) throw new Error(ecoHtml);
`;

const web = fs.readFileSync("webdashboard/static/app.js", "utf8").replace(/\nboot\(\);\s*$/, "");
vm.runInContext(web + webTail, context());
const app = fs.readFileSync("ewapp/static/app.js", "utf8").replace(/\nsetTimeout\(maybeStyleNotice[\s\S]*$/, "\n");
vm.runInContext(app + appTail, context());
vm.runInContext(fs.readFileSync("ha-cards/energywizard-cards.js", "utf8") + cardTail, context());
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_sparat_raknar_inte_med_elstod():
    run = subprocess.run(["node", "-e", NODE], cwd=ROOT, text=True, capture_output=True)
    assert run.returncode == 0, run.stderr + run.stdout
