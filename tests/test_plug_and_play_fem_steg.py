"""Plug-and-play fem steg (Emil 2026-12-18, genomlysning samma dag).

1. Dölj det irrelevanta  2. Ihopfällbara kort  3. Sökresultat utan brus
4. Tecken utan fråga     5. MQTT på riktigt plug-and-play
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ferroamp_commissioning as fc
import home_search
import mqtt_suggest

APP_JS = open(os.path.join(ROOT, "webdashboard", "static", "app.js"),
              encoding="utf-8").read()


# Steg 1: dölj det irrelevanta -------------------------------------------
def test_ferroamp_offer_only_when_found():
    assert fc.status({})["offer"] is False
    assert fc.status({"solar": {"driver": "growatt"}})["offer"] is False
    assert fc.status({"solar": {"driver": "ferroamp_modbus"}})["offer"] is True


def test_no_separate_entity_picker_card():
    # En enda väg: manuell sensorval inne i Sök i mitt hem-kortet.
    assert "⚙️ Entitetsväljare" not in APP_JS
    assert "Välj själv i Home Assistant" in APP_JS
    assert 'id="scanbtn"' in APP_JS          # skanningen finns kvar, i samma kort
    assert "Lägg till utrustning" in APP_JS  # märkesstöd bor här tills det hittats


def test_old_scan_not_shown_automatically():
    assert "Senaste skanning" in APP_JS
    assert "await runDiscovery(null, { d: last });\n    }\n  } catch" not in APP_JS


def test_grid_rewards_card_hidden_until_tibber_applies():
    assert 'id="gridrewardscard" hidden' in APP_JS
    assert "card.hidden = !relevant" in APP_JS


def test_modbus_search_collapsed_when_pump_connected():
    assert "Sök igen" in APP_JS
    assert 'id="modbusnote"' in APP_JS


# Steg 2: ihopfällbara kort med sammanfattning ----------------------------
def test_fold_component_used_for_finished_choices():
    assert "function foldSection" in APP_JS
    # givare, elpris, elmätare, bilar
    assert APP_JS.count("foldSection(") >= 5


# Steg 3: sökresultat utan brus -------------------------------------------
def _device(**kw):
    base = {"kind": "device", "name": "X", "paths": [
        {"source": "ha", "source_name": "Home Assistant", "can_read": True,
         "can_control": False, "local": True, "cloud": False,
         "live_value": None, "missing": []}]}
    base.update(kw)
    return base


def test_recommendation_never_claims_local_complete_for_cloud():
    d = _device()
    d["paths"][0].update(cloud=True, local=False)
    why = home_search.recommend(d)["why"]
    assert "molnet" in why and "lokal, komplett" not in why


def test_recommendation_truthful_when_read_only_or_missing():
    d = _device()
    d["paths"][0]["live_value"] = 100
    assert "bara läsa" in home_search.recommend(d)["why"]
    d["paths"][0].update(can_control=True, missing=["effekt"])
    assert "saknar värden" in home_search.recommend(d)["why"]
    d["paths"][0].update(missing=[], live_value=None)
    assert "inget värde" in home_search.recommend(d)["why"]
    d["paths"][0]["live_value"] = 100
    assert "lokal, komplett" in home_search.recommend(d)["why"]


def test_unknown_devices_grouped_and_uncertain_always_has_button():
    # Emil 2026-12-24 punkt 3 ersätter "en väg = ingen knapp": osäker
    # enhet har alltid Spara ändå i skuggläge-knapp, även med en väg.
    assert "enheter vi inte känner igen än" in APP_JS
    assert "isNoise" in APP_JS
    assert "hs-save-anyway" in APP_JS
    assert "Spara ändå i skuggläge" in APP_JS


def test_real_name_instead_of_generic():
    out = home_search.dedupe([{"kind": "spa", "maker": "Balboa",
                               "model": "Water Group", "paths": [
                                   {"source": "ha", "can_read": True}]}])
    assert out[0]["name"] == "Balboa Water Group"


# Steg 4: tecken utan fråga ------------------------------------------------
def test_sign_card_hidden_for_known_sensor():
    assert "grid_known" in APP_JS
    assert "if (!askGrid && !askBattery) { card.hidden = true; return; }" in APP_JS
    assert "Vänd tecknet själv" in APP_JS   # manuell brytare under pilen


# Steg 5: MQTT plug-and-play ----------------------------------------------
def test_mqtt_probe_of_ha_host_is_last_source():
    class Sock:
        def close(self):
            pass
    found = mqtt_suggest.suggest(ws_result=lambda *a: [],
                                 ha_host="192.168.1.193",
                                 connect=lambda addr, timeout=None: Sock())
    assert found["source"] == "ha_host_probe"
    assert found["host"] == "192.168.1.193" and found["port"] == 1883
    assert found["has_password"] is False


def test_mqtt_probe_failure_is_no_suggestion():
    def refuse(addr, timeout=None):
        raise OSError("refused")
    assert mqtt_suggest.probe_host("192.168.1.193", connect=refuse) is None
    assert mqtt_suggest.probe_host("inte en adress!", connect=refuse) is None


def test_mqtt_card_collapsed_with_one_button():
    assert "Använd brokern från Home Assistant" in APP_JS
    assert "Fyll i själv" in APP_JS
