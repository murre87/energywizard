"""Agentdocs + demo (steg 5 av 6): genererat ur källor, färskhetslåst,
demo kör riktig planerarkod på fejkdata, 15 språk, inga hemligheter."""
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANGS = ["sv", "en", "de", "fr", "it", "pt", "cs", "ro", "is", "ar",
         "he", "id", "vi", "ja", "zh"]


def _ref():
    return json.loads((ROOT / "docs/data/agent-reference.json").read_text(encoding="utf-8"))


def test_agentdocs_ar_aktuella():
    r = subprocess.run([sys.executable, "scripts/generate_agent_docs.py", "--check"],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_llms_txt_pekar_pa_riktiga_filer():
    txt = (ROOT / "docs/llms.txt").read_text(encoding="utf-8")
    assert txt.startswith("# EnergyWizard")
    for rel in ("docs/llms-full.txt", "docs/data/agent-reference.json",
                "docs/data/driver-catalog.json", "docs/demo/index.html"):
        assert (ROOT / rel).exists(), rel
    for name in ("llms-full.txt", "agent-reference.json", "driver-catalog.json", "/demo/"):
        assert name in txt


def test_mcp_referensen_matchar_koden():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "gen", ROOT / "scripts/generate_agent_docs.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    _, tools = gen.parse_ai_assistant()
    ref = _ref()
    assert [t["name"] for t in ref["mcp"]["tools"]] == [t["name"] for t in tools]
    assert all(t["scope"].startswith("ew.") for t in ref["mcp"]["tools"])
    assert ref["mcp"]["limits"]["max_control_days"] == 90
    # HTTP-kartan är genererad, inte handskriven: rutter finns på riktigt
    assert len(ref["http_api"]["app_routes"]) > 80
    assert any(r["path"] == "/mcp" for r in ref["http_api"]["app_routes"])


def test_felkoder_och_katalog_i_referensen():
    ref = _ref()
    codes = {e["code"] for e in ref["error_codes"]}
    assert {"-32600", "-32601", "scope_missing", "shadow_mode", "401", "503"} <= codes
    catalog = json.loads((ROOT / "docs/data/driver-catalog.json").read_text(encoding="utf-8"))
    assert ref["driver_catalog"]["summary"] == catalog["summary"]
    assert ref["languages"] == LANGS


def test_demo_planerare_ar_ordagrant_produktionskod():
    for name in ("battery_plan.py", "battery_efficiency.py",
                 "battery_learning.py", "local_sql.py"):
        demo = (ROOT / "docs/demo/planner" / name).read_text(encoding="utf-8")
        prod = (ROOT / "smartbox" / name).read_text(encoding="utf-8")
        assert demo == prod, name


def test_demo_kor_riktig_planerare_pa_fejkdata():
    sys.path.insert(0, str(ROOT / "docs/demo/planner"))
    try:
        import battery_plan
        slots = [{"t": f"{q//4:02d}:{(q%4)*15:02d}",
                  "buy": 0.7 if q < 24 else 3.4, "sell": 0.1 if q < 24 else 2.2,
                  "load_kw": 1.0, "solar_kw": 0.0, "ev_kw": 0.0} for q in range(48)]
        r = battery_plan.optimize(slots, soc0_kwh=3.0, capacity_kwh=10.0,
                                  reserve_kwh=2.0, max_kwh=10.0,
                                  charge_kw=5.0, discharge_kw=5.0, eff=0.9)
        assert r["saving_kr"] > 1
        assert min(x["soc_kwh"] for x in r["rows"]) >= 2.0 - 0.11
        assert battery_plan.blocks(r["rows"])
    finally:
        sys.path.remove(str(ROOT / "docs/demo/planner"))


def test_demo_15_sprak_och_arlig_markning():
    js = (ROOT / "docs/demo/demo.js").read_text(encoding="utf-8")
    for lang in LANGS:
        assert re.search(rf'^{lang}:\{{badge:', js, re.M), lang
    # varje språk har samma nycklar (badge..act) — räkna nyckelförekomster
    for key in ("badge", "honest", "fail", "costPlan", "explain"):
        assert js.count(key + ":") >= len(LANGS), key
    assert "fejkdata" in js and "fake data" in js
    html = (ROOT / "docs/demo/index.html").read_text(encoding="utf-8")
    assert "demo.js" in html and "pyodide" in html


def test_demo_inga_hemligheter_eller_riktiga_hus():
    blob = ""
    for rel in ("docs/demo/index.html", "docs/demo/demo.js", "docs/llms.txt",
                "docs/llms-full.txt", "docs/data/agent-reference.json"):
        blob += (ROOT / rel).read_text(encoding="utf-8")
    for bad in ("house_id", "setup_code", "BEGIN PRIVATE", "sk_live", "rk_live",
                "password=", "Bearer "):
        assert bad not in blob, bad
    # demon skickar ingenting: inga POST/fetch till annat än egna plannerfiler
    js = (ROOT / "docs/demo/demo.js").read_text(encoding="utf-8")
    assert "method:" not in js and "XMLHttpRequest" not in js
    assert set(re.findall(r'fetch\("([^"]+)"', js)) == {"planner/"}


def test_sajten_lankar_demo_pa_alla_sprak():
    for lang in LANGS:
        page = ROOT / "docs" / ("" if lang == "sv" else lang + "/") / "index.html"
        html = page.read_text(encoding="utf-8")
        assert 'href="demo/"' in html or f'href="../demo/?lang={lang}"' in html, lang
