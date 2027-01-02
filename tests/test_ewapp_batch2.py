"""Batch 2 (skalet blir Android, ewapp-sidan): temat ägs native i
Android-appen och skickas hit via ?ew_theme=light|dark i start-URL:en
plus live-bryggan window.__ewSetTheme(...). Ewapps tema-knapp på Hem
döljs i native-läge; webbläsare/PWA oförändrade. Beteendet körs i
node-harnessen."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "ewapp" / "static" / "stram.css").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for mobile UI checks")
def test_batch2_tema_beteende():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_batch2.cjs"],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_native_ager_temat():
    # Bryggan + start-URL-parametern, bara i native-läge.
    assert "window.__ewSetTheme" in APP_JS
    assert 'new URLSearchParams(location.search).get("ew_theme")' in APP_JS
    assert "if (isNativeApp()) return;" in APP_JS  # cycleTheme avstängd native
    # Tema-knappen på Hem försvinner i native-läge, kvar i webbläsare.
    assert 'html[data-native] [data-a="theme"] { display:none; }' in CSS


def test_i18n_en_cs_identiska():
    dicts = {lang: json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                               .read_text(encoding="utf-8")) for lang in ("en", "cs")}
    assert set(dicts["en"]) == set(dicts["cs"]), "en/cs-nycklarna ska vara identiska"
