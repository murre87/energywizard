"""#977: verifieringen visar Husdata-kartan och gatewayens avlästa värden.
Frånvaron i själva läsningen är #993 och görs inte om här."""
from pathlib import Path

import pump

PAGE = (Path(__file__).parent / "fixtures" / "husdata_h66_home_thermia_diplomat.html").read_text(encoding="utf-8")


def test_confirmation_names_controller_map_and_readings():
    page = pump.parse_home_page(PAGE)
    text = pump.confirmation_text(page)
    assert page["registers"][1]["value"] == "43.0 C"
    assert "Thermia Diplomat" in text and "360301" in text
    assert "Diplomat Optimum G3" in text
    assert "framledning 43.0 C" in text
    assert "ute -1.0 C" in text and "varmvatten 60.0 C" in text
    assert "köldbärare in 1.0 C" in text


def test_shifted_pool_register_is_named():
    page = pump.parse_home_page(PAGE)
    water = page["registers"].pop(6)
    page["registers"][7] = {"kind": "Input", "name": "Pool", "value": "24.0 C", "range": None, "var_id": "pool"}
    page["registers"][8] = water
    text = pump.confirmation_text(page)
    assert "kartan förskjuten karta" in text
    assert "Pool står i listan och styrs inte" in text
    assert "varmvatten 60.0 C" in text


def test_missing_essential_field_says_the_map_cannot_be_chosen():
    page = pump.parse_home_page(PAGE.replace(">Outdoor<", ">Heat fluid out<"))
    text = pump.confirmation_text(page)
    assert "kunde inte väljas" in text
    assert "outdoor" in text


def test_unreadable_page_is_honest():
    assert "gick inte att läsa" in pump.confirmation_text({"registers": {}})


def test_confirmation_for_host_uses_the_page_and_caches(monkeypatch):
    calls = []

    def fetch(ip, timeout=3.0):
        calls.append(ip)
        return pump.parse_home_page(PAGE)

    monkeypatch.setattr(pump, "_confirm_cache", {})
    monkeypatch.setattr(pump, "fetch_home_page", fetch)
    assert "framledning 43.0 C" in pump.confirmation_for_host("10.0.0.5")
    assert "framledning 43.0 C" in pump.confirmation_for_host("10.0.0.5")
    assert calls == ["10.0.0.5"]
