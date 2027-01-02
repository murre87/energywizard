"""Batch 1 snabba vinster (ewapp): flödet full bredd utan max-height-letterbox,
beslutstext radbryts hel, native äger insets + enda kugghjulet, ingen
versionstext/nyhetsbrevsbanner på Hem i native. Beteendet körs i node-harnessen."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "ewapp" / "static" / "stram.css").read_text(encoding="utf-8")
INDEX = (ROOT / "ewapp" / "static" / "index.html").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for mobile UI checks")
def test_batch1_beteende():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_batch1.cjs"],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_flodet_full_bredd_utan_letterbox():
    # Inget max-height-tak och inget min-height-golv på flödes-SVG:n:
    # golvet sträckte/klippte bilden när kortet krymptes (video
    # 2026-12-29, toppnoderna Sol/Elnät avklippta). Höjden följer
    # bredden; Hem scrollar i stället (fit() i app.js).
    assert not re.search(r"\.flowcard svg \{[^}]*max-height", CSS)
    assert ".flowcard svg { width:100%; height:auto; display:block; }" in CSS
    assert ".flowcard svg { min-height:0; max-width:min(100%, 560px); margin-inline:auto; }" in CSS
    assert 'page === "hem" || page === "bil" || page === "hus"' in APP_JS and "growFlow" not in APP_JS


def test_beslutstext_klipps_aldrig():
    assert not re.search(r"\.pnrow[^{]*\{[^}]*line-clamp", CSS)
    assert not re.search(r"\.plannow[^{]*\{[^}]*display\s*:\s*none", CSS)
    assert ".pnrow > span:last-child, .pnrow2 > span:last-child" in CSS


def test_native_ager_insets_och_kugghjul():
    # Insets på ett ställe: native (Compose) äger dem, ewapp nollställer sina.
    for rule in ("html[data-native] body { padding-top:0; }",
                 "html[data-native] .tabs { padding-bottom:8px; }",
                 "html[data-native] #toast { bottom:86px; }",
                 "html[data-native] .panel { padding-bottom:calc(20px + env(safe-area-inset-bottom)); }"):
        assert rule in CSS
    # data-native sätts före CSS:en (index.html) så insets aldrig dubblas.
    assert 'dataset.native="1"' in INDEX.split("stram.css")[0]
    # Ett kugghjul: ewapps döljs i native, native-menyn öppnar husinställningarna.
    assert '${isNativeApp() ? "" : `<button class="icobtn" data-a="settings"' in APP_JS
    assert "window.__ewOpenHouseSettings" in APP_JS


def test_i18n_en_cs_identiska():
    dicts = {lang: json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                               .read_text(encoding="utf-8")) for lang in ("en", "cs")}
    assert set(dicts["en"]) == set(dicts["cs"]), "en/cs-nycklarna ska vara identiska"
