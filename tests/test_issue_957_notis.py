"""#957: månadsrapportens notis öppnar månaden, testnotisen är en riktig knapp, Android är Nordisk blå."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NODE = r"""
const fs = require("fs");
const vm = require("vm");
const store = {};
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
  localStorage: {
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => { store[k] = String(v); },
  },
  navigator: { userAgent: "" },
  location: { search: "", hash: "#/historik/manadsrapport/2026-11" },
  URLSearchParams,
  history: { replaceState() {}, pushState() {}, back() {} },
  innerWidth: 400,
  innerHeight: 800,
  matchMedia: () => ({ matches: true }),
  setTimeout() {},
  clearTimeout() {},
  setInterval() {},
  fetch: async () => ({ ok: false, json: async () => ({}) }),
});
ctx.window = ctx;
ctx.addEventListener = () => {};
ctx.removeEventListener = () => {};
const app = fs.readFileSync("ewapp/static/app.js", "utf8").replace(/\nsetTimeout\(maybeStyleNotice[\s\S]*$/, "\n");
vm.runInContext(app, ctx);
const tail = `
if (monthFromLink("#/historik/manadsrapport/2026-11") !== "2026-11") throw new Error("month");
if (monthFromLink("#/oversikt") !== "") throw new Error("other hash");
if (mrMonth !== "2026-11" || page !== "historik") throw new Error("boot " + page + " " + mrMonth);
MR = { label: "november 2026", total_kr: 120, steering_kr: 40, solar_kr: 80, grid_rewards_unknown: true, unit: "kr" };
const html = reportOpenedHtml();
if (!html.includes("november 2026") || !html.includes("120") || !html.includes("Grid Rewards okänd")) throw new Error(html);
if (html.includes("Avancerat")) throw new Error(html);
MR = { label: "oktober 2026", total_kr: 10, steering_kr: 10, solar_kr: null, grid_rewards_kr: 5, grid_rewards_unknown: false, unit: "kr" };
mrMonth = "2026-10";
const withReward = reportOpenedHtml();
if (!withReward.includes("Grid Rewards 5") || withReward.includes("okänd")) throw new Error(withReward);
const row = pushTestRow();
if (!row.includes("Skicka testnotis") || !row.includes('data-s="pushtest"') || row.includes("Avancerat") || /<details/i.test(row)) throw new Error(row);
LS.set("ew_push_tested", "1");
if (pushTestRow() !== "") throw new Error("button stayed");
if (!applyReportLink("#/historik/manadsrapport/2026-12") || mrMonth !== "2026-12" || MR !== null) throw new Error("relink");
`;
vm.runInContext(tail, ctx);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_manadsrapport_och_testnotis_i_appen():
    run = subprocess.run(["node", "-e", NODE], cwd=ROOT, text=True, capture_output=True)
    assert run.returncode == 0, run.stderr + run.stdout


def test_notisen_har_en_riktig_knapp_och_android_ar_nordisk_bla():
    app = (ROOT / "ewapp/static/app.js").read_text()
    assert 'data-s="pushtest"' in app
    assert "Skicka testnotis" in app
    start = app.index("notiser:")
    block = app[start:start + 700]
    assert "pushTestRow()" in block
    assert "Avancerat" not in block
    sw = (ROOT / "ewapp/static/sw.js").read_text()
    assert "notificationclick" in sw
    assert "ew-open" in sw
    api = (ROOT / "ewapp/app.py").read_text()
    assert '@app.get("/api/monthly-reports/{month}")' in api
    theme = (ROOT / "android/app/src/main/java/se/energywizard/app/ui/theme/Theme.kt").read_text()
    assert "0xFFF4F7FA" in theme
    assert "0xFF1D6FB8" in theme
    assert "0xFF22C55E" not in theme
    assert "lightColorScheme" in theme
    android = "\n".join(
        p.read_text() for p in (ROOT / "android").rglob("*") if p.suffix in {".kt", ".xml"}
    )
    assert "0xFF22C55E" not in android
    assert "#22C55E" not in android
    assert "#090F1D" not in android
