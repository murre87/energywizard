"""Soft Nordisk i ewapp + direktuppdatering för Android-appen (Emil 2026-12-28)."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "ewapp" / "static" / "style.css"
JS = ROOT / "ewapp" / "static" / "app.js"
SW = ROOT / "ewapp" / "static" / "sw.js"


def test_soft_nordisk_tokens_och_kombo_regel():
    css = CSS.read_text(encoding="utf-8")
    assert "--bg:#E4EBF1" in css
    assert "--bg:#18222E" in css
    assert "--sn-up:7px 7px 16px var(--sd), -7px -7px 16px var(--sl)" in css
    assert "--sn-in:inset 4px 4px 9px var(--sd), inset -4px -4px 9px var(--sl)" in css
    assert "--sn-cvx:linear-gradient(145deg, var(--g1), var(--g2))" in css
    # Platt och Klassisk finns kvar som val utan att krocka med Soft Nordisk.
    assert ":not([data-classic]):not([data-flat]):not([data-glass])" in css
    # Platt/Klassisk har egen yta men samma komponentlayout (skärmtest 2026-12-28)
    assert ":root[data-flat]" in css and ":root[data-classic]" in css
    assert ".pricecard .big { background:none" in css


def test_vernewer_och_android_uppdatering_via_node():
    js = JS.read_text(encoding="utf-8")
    assert "ew_style_notice_soft" in js
    assert "energywizard-android.apk" in js
    assert 'data-s="style:flat"' in js and "Mjuk (standard)" in js
    assert "murre87.github.io/energywizard/downloads/energywizard-android.apk" in js
    sw = SW.read_text(encoding="utf-8")
    assert '"ew-shell-v81"' in sw

    # Kör verNewer direkt i Node så versionsjämförelsen (0.3.10 > 0.3.9, v-prefix, -beta) testas på riktigt.
    start = js.index("function verNewer(")
    end = js.index("function androidUpdate(")
    fn_src = js[start:end]
    probe = (
        fn_src
        + "\nconst assert = require('assert');"
        + "\nassert.strictEqual(verNewer('v0.4.0', '0.3.4'), true);"
        + "\nassert.strictEqual(verNewer('0.3.10', '0.3.9'), true);"
        + "\nassert.strictEqual(verNewer('0.4.0', '0.4.0'), false);"
        + "\nassert.strictEqual(verNewer('0.3.4', '0.4.0'), false);"
        + "\nassert.strictEqual(verNewer('v0.4.1-beta1', '0.4.0'), true);"
    )
    res = subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
