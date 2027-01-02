"""Batch 3 (2A, ewapp-sidan): native NavigationBar i Android-appen
(Hem, Bil, Hus, Plan, Historik; Nyheter i overflow-menyn). Tillståndssynk
via JS-bryggan: window.__ewSetTab('<flik>') native->ewapp och
EnergyWizardNative.onNativeTab(flik, varningar, flikar) ewapp->native.
Ewapps egen flikrad döljs bara när appen har bryggan; webbläsare/PWA och
äldre appversioner oförändrade. Beteendet körs i node-harnessen."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "ewapp" / "static" / "stram.css").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for mobile UI checks")
def test_batch3_native_nav_beteende():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_batch3.cjs"],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_native_nav_brygga():
    # Native styr flikvalet; ewapp speglar flik/varningar/rollflikar.
    assert "window.__ewSetTab" in APP_JS
    assert "EnergyWizardNative.onNativeTab" in APP_JS
    # Egen flikrad döljs bara i native-nav-läge.
    assert "html[data-native-nav] #tabs { display:none; }" in CSS
    # Flikklick i ewapp och native-val går via samma switchTab.
    assert 'if (a === "tab") return switchTab(v);' in APP_JS


def test_i18n_en_cs_identiska():
    dicts = {lang: json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                               .read_text(encoding="utf-8")) for lang in ("en", "cs")}
    assert set(dicts["en"]) == set(dicts["cs"]), "en/cs-nycklarna ska vara identiska"
