"""#774 punkt 7: grupperad meny, hopslagna dubbletter och #/sida."""
import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _assign(name):
    """Läser en literal tilldelning ur app.py utan att starta webbservern."""
    src = (ROOT / "webdashboard/app.py").read_text()
    start = src.index(f"\n{name} = ") + len(f"\n{name} = ")
    opener = src[start]
    closer = { "[": "]", "{": "}" }[opener]
    depth = 0
    for i, ch in enumerate(src[start:], start):
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return ast.literal_eval(src[start:i + 1])
    raise AssertionError(name)


def test_sidorna_har_grupp_och_dubbletterna_slas_ihop():
    pages = {p["id"]: p for p in _assign("PAGES")}
    assert pages["oversikt"]["group"] == "Hus"
    assert pages["ekonomi"]["group"] == "Hus"
    assert pages["elbil"]["group"] == "Utrustning"
    assert pages["prognos"]["group"] == "Tid"
    assert pages["historik"]["group"] == "Tid"
    assert pages["logg"]["group"] == "Tid"
    assert pages["logg"].get("menu") is not False
    assert pages["installningar"]["group"] == "System"
    assert pages["temperaturer"]["fold"] == "varmepump"
    assert pages["aviseringar"]["fold"] == "installningar"
    assert pages["aviseringar"]["menu"] is False
    assert _assign("INSTALLS_PAGE")["group"] == "System"
    assert all(p.get("group") for p in pages.values())


def test_historik_har_inte_egen_logg():
    js = (ROOT / "webdashboard/static/app.js").read_text()
    hist = js[js.index("async function renderHistorik"):js.index("async function renderAviseringar")]
    logg = js[js.index("async function renderLogg"):js.index("async function mountCapacityTariff")]
    assert "📜 Logg" not in hist
    assert "api/historylog" not in hist
    assert "api/historylog" in logg
    assert "Händelser" in logg
    assert 'id="temps"' in js
    assert 'id="notifylogcard"' in js
    assert 'id="pagetitle"' in (ROOT / "webdashboard/static/index.html").read_text()


def test_nya_menyorden_finns_pa_engelska_och_tjeckiska():
    for name in ("en.json", "cs.json"):
        data = json.loads((ROOT / "smartbox/i18n" / name).read_text())
        for key in ("Utrustning", "Tid", "Händelser", "Det som skrivits i husets logg."):
            assert data.get(key)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_menyn_grupperas_och_hashen_valjer_sida():
    script = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync("webdashboard/static/app.js", "utf8");
const start = source.indexOf("function pageIdFromHash");
const end = source.indexOf("let pendingAnchor");
const esc = `function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }`;
const ctx = {};
vm.runInNewContext(esc + "\n" + source.slice(start, end), ctx);
const pages = [
  {id:"oversikt", name:"Översikt", icon:"📊", group:"Hus"},
  {id:"ekonomi", name:"Ekonomi", icon:"💰", group:"Hus"},
  {id:"elbil", name:"Elbil", icon:"⚡", group:"Utrustning"},
  {id:"varmepump", name:"Värmepump", icon:"♨️", group:"Utrustning"},
  {id:"temperaturer", name:"Temperaturer", icon:"🌡️", group:"Utrustning", fold:"varmepump"},
  {id:"historik", name:"Historik", icon:"📈", group:"Tid"},
  {id:"logg", name:"Logg", icon:"📜", group:"Tid"},
  {id:"installningar", name:"Inställningar", icon:"⚙️", group:"System"},
  {id:"aviseringar", name:"Aviseringar", icon:"🔔", group:"System", menu:false, fold:"installningar"},
  {id:"system", name:"System", icon:"🛠️", group:"System"},
];
const same = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));
same(ctx.navGroups(pages).map(g => g.name), ["Hus", "Utrustning", "Tid", "System"]);
same(ctx.menuPages(pages).map(p => p.id), ["oversikt", "ekonomi", "elbil", "varmepump", "historik", "logg", "installningar", "system"]);
assert.equal(ctx.resolveNavId("aviseringar", pages), "installningar");
assert.equal(ctx.resolveNavId("temperaturer", pages), "varmepump");
assert.equal(ctx.resolveNavId("logg", pages), "logg");
assert.equal(ctx.pageIdFromHash("#/ekonomi"), "ekonomi");
assert.equal(ctx.pageIdFromHash("#/historik/manadsrapport/2026-11"), "historik");
assert.equal(ctx.pageIdFromHash(""), "");
assert.equal(ctx.reportMonthFromHash("#/historik/manadsrapport/2026-11"), "2026-11");
assert.equal(ctx.reportMonthFromHash("#/historik"), "");
assert.equal(ctx.pageHashToWrite("#/historik/manadsrapport/2026-11", "historik"), "#/historik/manadsrapport/2026-11");
assert.equal(ctx.pageHashToWrite("#/oversikt", "historik"), "#/historik");
assert.equal(ctx.pageTitleText("Ekonomi"), "Ekonomi · EnergyWizard");
assert.equal(ctx.pageTitleText(""), "EnergyWizard");
const html = ctx.sidebarHtml(pages, "ekonomi");
assert.ok(html.includes('class="navgroup">Hus'));
assert.ok(html.includes('data-page="ekonomi" class="navitem on"') || html.includes('class="navitem on" data-page="ekonomi"'));
assert.ok(!html.includes("Aviseringar"));
assert.ok(!html.includes("Temperaturer"));
const noPump = pages.filter(p => p.id !== "varmepump");
assert.ok(ctx.menuPages(noPump).some(p => p.id === "temperaturer"));
assert.equal(ctx.resolveNavId("temperaturer", noPump), "temperaturer");
const fleet = [{id:"installationer", name:"Installationer", icon:"👥", group:"System"}];
assert.equal(ctx.resolveNavId("ekonomi", fleet), "installationer");
assert.equal(ctx.sidebarHtml(fleet, "installationer").includes("navgroup"), false);
assert.equal(ctx.resolveNavId("saknas", pages), "oversikt");
"""
    subprocess.run(["node", "-e", script], cwd=ROOT, check=True)
