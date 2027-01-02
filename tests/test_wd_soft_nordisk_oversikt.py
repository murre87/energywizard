"""Tester för WD i Soft Nordisk, flyttbar Översikt, Kommande körningar & temasynk (2026-12-28)."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_wd_soft_nordisk_tokens_och_morkerpiller_fixade():
    style = _read("webdashboard/static/style.css")
    wd2css = _read("webdashboard/static/wd2/wd2.css")
    # Soft Nordisk ljust + mörkt som standard när data-flat inte är satt
    assert ":root:not([data-flat])" in style
    assert "--bg:#E4EBF1" in style
    assert "--bg:#18222E" in style
    assert "--sn-up:" in style and "--sn-in:" in style and "--sn-dome:" in style
    # Platt läge ([data-flat]) finns kvar och inga hårdkodade #FEF3C7/#FEE2E2 ligger kvar på .pill/.badge
    assert ":root[data-flat]" in style
    assert "background:#FEF3C7" not in style and "background:#FEE2E2" not in style
    assert "background:#FEF3C7" not in wd2css and "background:#FEE2E2" not in wd2css
    assert "#FEF3C7" not in wd2css


def test_wd_temasynk_kommande_korningar_och_ui_prefs():
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    ewapp = _read("ewapp/static/app.js")
    app_py = _read("webdashboard/app.py")

    # Tvåvägssynk av tema mellan WD och /mobile. Stilvalet är borttaget (Emil 2027-01-02: bara Stram)
    assert 'localStorage.getItem("ew_theme") || localStorage.getItem("ew_wd2_theme")' in wd2
    assert 'localStorage.getItem("ew_theme") || localStorage.getItem("ew_wd2_theme")' in ewapp
    assert "ew_style" not in wd2 and "w2-stylebtn" not in wd2

    # Kommande körningar (12 h) och Anpassa-läge på Översikten
    assert "function upcomingRunsHtml(" in wd2
    assert 'id="w2runs"' in wd2 and "Kommande körningar" in wd2
    assert "data-w2act" in wd2 and "data-w2drag" in wd2 and "data-w2mv" in wd2 and "data-w2tg" in wd2

    # Backend api/ui-prefs sparar oversikt_order och oversikt_hidden utan att tappa house_variant
    assert "OVERSIKT_BLOCKS" in app_py
    assert "oversikt_order" in app_py and "oversikt_hidden" in app_py


def test_docs_och_wd_app_visar_tre_skalbara_widgets_pa_alla_15_sprak():
    wd_app = _read("webdashboard/static/app.js")
    assert "Widget 1 · 2×2 till 4×4" in wd_app
    assert "Widget 2 · 2×2 till 4×4" in wd_app
    assert "Widget 3 · 2×2 till 4×2" in wd_app

    docs = ROOT / "docs"
    pages = [docs / "index.html"] + [
        docs / lang / "index.html"
        for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh", "is", "de", "ar", "id", "vi", "pt")
    ]
    for p in pages:
        html = p.read_text(encoding="utf-8")
        assert "2×2" in html and "4×4" in html, f"Saknar 2×2/4×4 i #android på {p}"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_wd2_upcoming_runs_och_blockordning_i_node():
    """Kör wd2.js upcomingRunsHtml + blockrensning direkt i Node mot verkliga planclock-slots."""
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    s1 = wd2.index("const OVERSIKT_BLOCKS =")
    e1 = wd2.index("function renderW2Top()")
    snippet = wd2[s1:e1]
    probe = f"""
      const assert = require("assert");
      const E = (s) => String(s == null ? "" : s);
      const N = (v, d) => Number(v).toFixed(d || 0);
      const localStorage = {{ getItem: () => null, setItem: () => {{}} }};
      {snippet}
      assert.deepStrictEqual(cleanBlockOrder(["runs", "kpis", "okand"]), ["runs", "kpis", "savings", "house_plan", "devices"]);
      assert.deepStrictEqual(cleanBlockHidden(["devices", "fel"]), ["devices"]);

      const now = 1798500000;
      const slots = [];
      for (let i = 0; i < 20; i++) {{
        slots.push({{
          t: now + i * 900,
          p: i >= 4 && i < 16 ? 0.35 : 1.45,
          hw: i >= 4 && i < 8,
          bat: i >= 6 && i < 10 ? 2.5 : 0,
          ev: i >= 5 && i < 12 ? ["polestar"] : [],
          heat: i >= 8 && i < 12 ? "CHEAP" : "NORMAL",
          spa: false,
          disk: false,
        }});
      }}
      const html = upcomingRunsHtml({{ ok: true, now, slots }}, {{ nodes: [{{ key: "ev_polestar", label: "Polestar 2" }}] }}, "kr");
      assert.ok(html.includes("Varmvatten"));
      assert.ok(html.includes("Ladda batteri"));
      assert.ok(html.includes("Polestar 2"));
      assert.ok(html.includes("Förvärm hus"));
      assert.ok(html.includes("Billigast"));
      assert.ok(!html.includes("Spabad"), "Ej planerat spabad får aldrig hittas på");

      const emptyHtml = upcomingRunsHtml({{ ok: true, now, slots: [] }}, {{ nodes: [] }}, "kr");
      assert.ok(emptyHtml.includes("Inga extra körningar planerade närmaste 12 h."));
    """
    res = subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
