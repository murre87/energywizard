"""#957: ewapp och Android i Nordisk blå, testnotis utan Avancerat, rätt månad."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ["--bg:#f4f6f8", "--txt:#0f172a", "--acc:#0369a1", "--bg:#090d13"]


def test_ewapp_stram_tokens():
    # Stram enda stilen (2027-01-02), style.css raderad.
    css = (ROOT / "ewapp/static/stram.css").read_text(encoding="utf-8")
    for token in TOKENS:
        assert token in css, token
    assert "gradient(" not in css


def test_android_skal_ar_nordisk_bla():
    theme = (ROOT / "android/app/src/main/java/se/energywizard/app/ui/theme/Theme.kt").read_text(encoding="utf-8")
    xml = (ROOT / "android/app/src/main/res/values/themes.xml").read_text(encoding="utf-8")
    for token in ("0xFFF4F7FA", "0xFF1D6FB8", "0xFF142433", "0xFFD6E2EC"):
        assert token in theme
    assert "#22C55E" not in theme and "0xFF22C55E" not in theme
    assert "#F4F7FA" in xml
    icon = (ROOT / "android/app/src/main/res/drawable/ic_launcher.xml").read_text(encoding="utf-8")
    assert "#1D6FB8" in icon and "#22C55E" not in icon
    web = (ROOT / "android/app/src/main/java/se/energywizard/app/ui/EwWebViewScreen.kt").read_text(encoding="utf-8")
    assert "ew_theme=light" in web
    assert "0xFFF4F7FA" in web


def test_testnotis_ar_en_riktig_knapp():
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    notiser = js[js.index("notiser: ()"):js.index("logg: ()")]
    # Knappen bor i pushTestRow() (#1002), anropad från notiser.
    assert "pushTestRow()" in notiser
    row = js[js.index("function pushTestRow()"):js.index("notiser: ()")]
    assert 'data-s="pushtest"' in row
    assert "Skicka testnotis" in row
    assert "ew_push_tested" in row
    assert "<details" not in notiser
    assert "Avancerat" not in notiser
    app = (ROOT / "ewapp/app.py").read_text(encoding="utf-8")
    fn = app[app.index("async def mobile_push_test"):app.index("@app.get(\"/api/widget/summary\")")]
    assert "_push_test_user" in fn
    reg = app[app.index("async def mobile_push_register"):app.index("async def mobile_push_unregister")]
    assert "_push_bearer" in reg


def test_oversattningar():
    keys = [
        "Skicka testnotis",
        "Testnotis",
        "Testnotisen är skickad",
        "Skickar en notis till den här telefonen. Knappen försvinner när den har gått fram.",
        "Ingen telefon tar emot notiser ännu. Slå på notiser i appen och försök igen.",
    ]
    for name in ("en.json", "cs.json"):
        data = json.loads((ROOT / "smartbox/i18n" / name).read_text(encoding="utf-8"))
        for key in keys:
            assert data.get(key), key
