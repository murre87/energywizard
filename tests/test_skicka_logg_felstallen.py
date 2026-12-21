"""Emil 2026-12-18: Skicka logg på alla ställen ett fel visas om autoheal
inte löst det, och hus-ID mycket litet."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


def test_wd_sendlog_helper_och_felstallen():
    js = read("webdashboard/static/app.js")
    assert "function sendLogBtn()" in js
    assert 'data-sendlog' in js
    assert 'postJSON("api/support/send"' in js
    # solgivare, orimlig förbrukning, växelriktare, styr-larm, moln inaktiv
    assert js.count("sendLogBtn()") >= 6


def test_verifiering_och_systemtest():
    assert "data-sendlog" in read("webdashboard/static/verification.js")
    assert "Skicka felrapport" in read("webdashboard/static/news_systest.js")


def test_ewapp_felstallen():
    js = read("ewapp/static/app.js")
    assert js.count('data-a="sendlog"') >= 5  # inställningar + felställen


def test_hus_id_mycket_litet():
    assert "font-size:.55rem" in read("webdashboard/static/index.html")
    assert "font-size:.55rem" in read("webdashboard/static/verification.css")
