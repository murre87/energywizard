"""Gamla stilarna borttagna (Emil 2027-01-02): Stram är enda stilen.
Före detta låste filen Soft Nordisk-tokens i style.css; den filen är
raderad med Mjuk/Platt/Klassisk. Kvar: Android-uppdatering + verNewer."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "ewapp" / "static" / "app.js"
SW = ROOT / "ewapp" / "static" / "sw.js"


def test_gamla_stilarna_ar_borta():
    assert not (ROOT / "ewapp" / "static" / "style.css").exists()
    js = JS.read_text(encoding="utf-8")
    for old in ("ew_style", "Mjuk (standard)", "style:flat", "style:classic",
                "Glasdesign", "Dygnsfärger"):
        assert old not in js, old
    assert "const STRAM = () =>" in js and "EWStram" in js


def test_vernewer_och_android_uppdatering_via_node():
    js = JS.read_text(encoding="utf-8")
    assert "energywizard-android.apk" in js
    assert "murre87.github.io/energywizard/downloads/energywizard-android.apk" in js
    sw = SW.read_text(encoding="utf-8")
    assert '"ew-shell-v98"' in sw and "style.css" not in sw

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
