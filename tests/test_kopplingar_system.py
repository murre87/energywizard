"""Emil 2026-12-21/23: Kopplingar-kortet hör hemma under System.

På Översikt visas det bara vid fel, aldrig som grönt kort överst.
Beslutet byggdes aldrig 21 dec (fastnade på godkännande) och kortet
stod kvar; det här testet stoppar återkomst.
"""
from pathlib import Path

APP = (Path(__file__).resolve().parents[1]
       / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")


def test_overview_only_fault():
    assert "connectionCard(fill, true)" in APP
    assert "connectionCard(fillBanner, true)" in APP
    assert "if (onlyFault && !bad) return;" in APP


def test_system_shows_full_card():
    assert "connectionCard(fillConn, false)" in APP


def test_no_unconditional_overview_call():
    assert "connectionCard(fill);" not in APP
    assert "connectionCard(fillBanner);" not in APP
