"""Status efter omstart/uppdatering får inte fastna som okänd.

Emil 2026-12-26: Översikt visade Moln ? / Skarp ? plus "Skuggläget kunde
inte läsas" och "Kontrollvarningar kunde inte läsas" fast servern svarade
200 på alla fyra status-API:erna. Felbanners fylldes en gång och försöktes
aldrig igen; knapparna väntade på 30 s-intervallet.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
VER = (ROOT / "webdashboard/static/verification.js").read_text(encoding="utf-8")


def test_felbanners_forsoks_igen_och_rensas_vid_svar():
    assert "const loadControlAlerts" in APP
    assert "const loadShadow" in APP
    assert "retryStatus(\"alertslot\", attempt, loadControlAlerts)" in APP
    assert "retryStatus(\"shadowslot\", attempt, loadShadow)" in APP
    # Lyckat svar utan varningar/skuggläge rensar en gammal felbanner.
    assert "setBanner(\"alertslot\", \"\")" in APP
    assert "setBanner(\"shadowslot\", \"\")" in APP
    # 401 är inloggning, inte tillfälligt fel - ingen retry-loop.
    assert APP.count("e.message !== \"not authed\"") >= 2


def test_aktiv_pill_forsoker_igen_snart():
    # EN brytare (Emil 2026-12-27): en pill, ingen separat Moln-pill.
    assert "scheduleRetry(\"sharp\", refreshButton)" in VER
    assert "retryOk(\"sharp\")" in VER
    assert "refreshCloud" not in VER and "cloudbtn" not in VER
