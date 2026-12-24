"""Försiktig planeringsstil som standard (Emil 2026-12-24).

Nya hus och hus utan aktivt val planerar careful (sol x0,80, last x1,10).
Ett aktivt val — i webben (battery_plan_style) eller yaml (plan_style) —
rörs aldrig, inte heller balanced.
"""
import json
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import battery_plan
from house_config import battery_settings

ROOT = os.path.join(os.path.dirname(__file__), "..")
CAREFUL_TEXT = ("Standard. Prognoser slår fel åt båda håll, så planen räknar med lite mindre sol "
                "och lite mer förbrukning än prognosen. Färre överraskningar och ärligare besparing.")


def test_standard_ar_careful_med_marginal():
    assert battery_plan.DEFAULT_STYLE == "careful"
    assert battery_plan.style_params(None) == (0.80, 1.10, 35)
    assert battery_plan.style_params("") == (0.80, 1.10, 35)
    assert battery_plan.style_params("okand-stil") == (0.80, 1.10, 35)


def test_utan_aktivt_val_ar_plan_style_tom():
    # Tomt, inte "balanced": annars går standard inte att skilja från aktivt val
    # och DEFAULT_STYLE skulle aldrig nå fram till planeringen.
    assert battery_settings({"battery": {"enabled": True}})["plan_style"] == ""
    assert battery_settings({"battery": {"enabled": True, "plan_style": ""}})["plan_style"] == ""
    assert battery_settings({"battery": {"enabled": True, "plan_style": "skrap"}})["plan_style"] == ""


def test_aktivt_val_rors_aldrig():
    for style in ("very_careful", "careful", "balanced", "bold", "very_bold"):
        cfg = {"battery": {"enabled": True, "plan_style": style}}
        assert battery_settings(cfg)["plan_style"] == style
        assert battery_plan.style_params(style) == battery_plan.PLAN_STYLES[style]
    # Aktivt balanced är fortfarande utan marginal — det är ägarens val.
    assert battery_plan.style_params("balanced") == (1.00, 1.00, 25)


def test_effektiv_stil_utan_val_blir_careful():
    # Samma kedja som battery_plan.plan_from_db och webdashboard-API:t.
    for settings_style, yaml_style in ((None, ""), ("", "")):
        bs = battery_settings({"battery": {"enabled": True, "plan_style": yaml_style}})
        effective = settings_style or bs.get("plan_style") or battery_plan.DEFAULT_STYLE
        assert effective == "careful"
    # Aktivt webbval vinner över yaml och standard.
    bs = battery_settings({"battery": {"enabled": True, "plan_style": "balanced"}})
    assert ("very_careful" or bs.get("plan_style") or battery_plan.DEFAULT_STYLE) == "very_careful"
    assert (None or bs.get("plan_style") or battery_plan.DEFAULT_STYLE) == "balanced"


def test_careful_exportforbud_haller_och_besparing_arlig():
    # FTW #2542-scenariot: försiktig last 1,1 kW, ingen sol, export förbjuden.
    # Batteriet får täcka hela den försiktiga lasten men aldrig exportera,
    # och besparingen räknas mot verklig baseline, inte mot marginalen.
    slots = [{"t": f"t{i}", "buy": 2.0, "sell": 0.5, "load_kw": 1.1, "solar_kw": 0.0, "ev_kw": 0.0}
             for i in range(16)]
    r = battery_plan.optimize(slots, 9.0, 10.0, 1.0, 10.0, 5.0, 5.0, allow_export=False)
    for row in r["rows"]:
        assert row["grid_kw"] >= -1e-9
    assert r["saving_kr"] == r["baseline_cost"] - r["cost"]


def test_apptext_forklarar_varfor_pa_alla_sprak():
    app_js = open(os.path.join(ROOT, "webdashboard/static/app.js"), encoding="utf-8").read()
    assert CAREFUL_TEXT in app_js
    assert "till senare. Standard." not in app_js          # balanced är inte standard längre
    i18n = os.path.join(ROOT, "smartbox/i18n")
    langs = [f[:-5] for f in os.listdir(i18n) if f.endswith(".json") and f != "languages.json"]
    assert len(langs) == 14                                 # + svenska källtexten = 15 språk
    for lang in langs:
        d = json.load(open(os.path.join(i18n, lang + ".json"), encoding="utf-8"))
        assert d.get(CAREFUL_TEXT), lang
        assert d[CAREFUL_TEXT] != CAREFUL_TEXT, lang
