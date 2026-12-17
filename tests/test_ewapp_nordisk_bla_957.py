"""#957: ewapp och Android i Nordisk blå, testnotis, rätt månad i rapporten."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ewapp_nordisk_bla_tokens():
    css = (ROOT / "ewapp/static/style.css").read_text()
    for token in ["#F4F7FA", "#FFFFFF", "#142433", "#1D6FB8", "#0F4C81", "#E3EEF7", "#D6E2EC"]:
        assert token in css
    assert "--acc:#0e9f7a" not in css


def test_nya_stilen_har_inte_glas():
    js = (ROOT / "ewapp/static/app.js").read_text()
    assert "nya stilen är platt Nordisk blå" in js
    assert "const glass = classic &&" in js
    assert "const amb = classic &&" in js
    # Glas och dygnsfärger syns bara när den klassiska stilen är vald.
    assert '${CL() ? `<div class="seg"><button data-s="glass"' in js


def test_testnotis_ar_en_knapp_utan_avancerat():
    js = (ROOT / "ewapp/static/app.js").read_text()
    assert 'data-a="pushtest"' in js
    assert "Skicka testnotis" in js
    assert 'LS.get("ew_push_test_ok", "") === "1"' in js
    assert "Avancerat" not in js
    app = (ROOT / "ewapp/app.py").read_text()
    assert "def _push_user" in app
    assert "info = _push_user(request)" in app.split('"/api/mobile/push/test"')[1][:800]


def test_manadsnotis_oppnar_ratt_manad():
    js = (ROOT / "ewapp/static/app.js").read_text()
    sw = (ROOT / "ewapp/static/sw.js").read_text()
    app = (ROOT / "ewapp/app.py").read_text()
    assert "manadsrapport/" in js and "monthly-report/" in js
    assert "notificationclick" in sw and "manadsrapport/" in sw
    assert '"/api/monthly-report/{month}"' in app
    assert "monthly_report.app_view" in app
    import monthly_report as mr
    view = mr.app_view({
        "month": "2026-11", "label": "november 2026", "unit": "kr",
        "counted_days": 30, "days_in_month": 30, "frozen": True,
        "steering_kr": 100, "solar_kr": 40, "grid_rewards_kr": None,
        "grid_rewards_unknown": True, "support_kr": 12, "support_status": "estimated",
        "total_kr": 152, "total_ex_support_kr": 140, "notes": ["intern"],
    })
    assert view["month"] == "2026-11"
    assert view["steering_kr"] == 100 and view["solar_kr"] == 40
    assert view["grid_rewards_unknown"] is True and view["support_kr"] == 12
    assert view["total_kr"] == 152 and view["total_ex_support_kr"] == 140
    assert "notes" not in view


def test_android_nordisk_bla():
    theme = (ROOT / "android/app/src/main/java/se/energywizard/app/ui/theme/Theme.kt").read_text()
    launcher = (ROOT / "android/app/src/main/res/drawable/ic_launcher.xml").read_text()
    assert "0xFFF4F7FA" in theme and "0xFF1D6FB8" in theme and "0xFF0F4C81" in theme
    assert "0xFF22C55E" not in theme and "0xFF090F1D" not in theme
    assert "#1D6FB8" in launcher and "#22C55E" not in launcher
    for name in ("EnergyPriceWidget.kt", "CarChargeWidget.kt"):
        text = (ROOT / "android/app/src/main/java/se/energywizard/app/widget" / name).read_text()
        assert "0xFFF4F7FA" in text
        assert "0xFF22C55E" not in text and "0xFF0B1222" not in text


def test_sklearn_dependabot_tak():
    assert "scikit-learn" in (ROOT / ".github/dependabot.yml").read_text()
