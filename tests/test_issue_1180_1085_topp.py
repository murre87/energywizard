"""#1180 (jesryn) + Thailand EW-KKBMJ/#1085.

#1180: elen dyr, värmen sänkt korrekt, men planklockans förklaring sade
"Billigt – därför körs det nu" eftersom den bara tittade på prisets relativa
läge inom dygnet. Förklaringen ska följa styrläget och namnge vad som körs.

Thailand: Nord Pool-sensor vald i land Nord Pool inte täcker gav prislucka/
EXPENSIVE utan fastprisfråga. Icke-Nord-Pool-land förväljer fast pris, aldrig
Nord Pool; en sensor som svarar men ger inga priser för idag räknas som död;
skuggläge loggar skulle-sätta/inte skickat i stället för "Sätter pumpens...".
"""
import os
from datetime import datetime

import pytest

import ew_settings
import nordpool

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _read(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def test_1180_dyrt_och_sankt_varme_ger_aldrig_billigt_text():
    js = _read("smartbox/static/planclock.js")
    assert '"Billigt – därför körs det nu"' not in js                      # det oklara "det" är borta
    # Värmeläget avgör före den relativa prisnivån (lev)
    why = js[js.index("mid.why.textContent"):]
    assert why.index('s.heat === "EXPENSIVE"') < why.index("lev < 0.33")
    assert why.index('s.heat === "CHEAP"') < why.index("lev < 0.33")
    assert "Dyrt – därför sänks värmen från värmepumpen" in js
    assert "Billigt – därför värmer värmepumpen på huset" in js
    # Relativ nivå sägs ärligt och lasterna som körs namnges
    assert "jämfört med resten av dygnet" in js
    assert "running.join" in js and "carName(car)" in js and "L.battery" in js


@pytest.mark.parametrize("country,kw,expected", [
    ("TH", {}, "fixed"),                                # Thailand: fast förvalt
    ("TH", {"has_sensor": True, "sensor_mismatch": True}, "fixed"),
    ("TH", {"has_sensor": True}, None),                 # fungerande lokal sensor: spot
    ("AU", {}, "fixed"), ("NZ", {}, "fixed"),           # generellt icke-Nord-Pool
    ("CZ", {}, "spot"),                                 # OTE-sensor vanligast
    ("SE", {}, None), ("DE", {}, None),                 # Nord Pool: ingen fråga
    ("TH", {"buy_mode": "fixed"}, None),                # redan valt
])
def test_icke_nordpool_land_forvaljer_fast_pris_aldrig_nordpool(country, kw, expected):
    assert nordpool.price_question(country, **kw) == expected


def test_nordpool_sensor_i_fel_land_ar_mismatch():
    assert nordpool.nordpool_sensor_mismatch("TH", "sensor.nordpool") is True
    assert nordpool.nordpool_sensor_mismatch("TH", "sensor.nordpool_th") is True
    assert nordpool.nordpool_sensor_mismatch("SE", "sensor.nordpool") is False
    assert nordpool.nordpool_sensor_mismatch("TH", "sensor.mea_price") is False
    assert nordpool.nordpool_sensor_mismatch("TH", None) is False


def test_thailand_profil_valuta_tidszon():
    th = nordpool.COUNTRIES["TH"]
    assert th["currency"] == "THB" and th["timezone"] == "Asia/Bangkok"
    assert nordpool.CURRENCY_SYMBOL["THB"] == "฿"
    assert "TH" not in nordpool.NORDPOOL_API_COUNTRIES
    assert nordpool.nordpool_api_supported({"country": "TH", "area": "TH", "currency": "THB"}) is False
    assert nordpool.unit_currency("THB/kWh") == "THB"
    assert nordpool.implausible_price(450, "THB") == 4.5    # 450 baht när 4,50 menas
    assert nordpool.implausible_price(4.5, "THB") is None


def test_sensor_som_svarar_men_ger_inga_priser_idag_raknas_som_dod(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "settings.json"))
    before = dict(ew_settings._cache)
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(nordpool, "_sensor_fail", {})
    monkeypatch.setattr(nordpool, "_price_entities", lambda: ["sensor.nordpool"])
    monkeypatch.setattr(nordpool, "_ha_state", lambda e: {"attributes": {}})
    try:
        today = datetime.now(nordpool.price_timezone()).date()
        for _ in range(nordpool.SENSOR_DEAD_AFTER):
            assert nordpool.fetch_ha_nordpool_and_save(today) is False
        problem = ew_settings.get("price_sensor_problem")
        assert problem["entity"] == "sensor.nordpool" and problem["status"] == 0
        assert "gav inga priser för idag" in capsys.readouterr().out
        # Morgondagen före publicering är legitimt tom och ska inte fälla sensorn
        monkeypatch.setattr(nordpool, "_sensor_fail", {})
        ew_settings.update(price_sensor_problem=None)
        from datetime import timedelta
        assert nordpool.fetch_ha_nordpool_and_save(today + timedelta(days=1)) is False
        assert ew_settings.get("price_sensor_problem") is None
    finally:
        ew_settings._cache.clear()
        ew_settings._cache.update(before)


def test_skugglage_loggar_skulle_satta_inte_skickat():
    main = _read("smartbox/main.py")
    assert "Skuggläge: skulle sätta pumpens måltemp till" in main
    assert "inte skickat till pumpen" in main
    # Den skarpa raden finns kvar men bara i grenen utan simulering
    sim = main.index("if _pump_simulated:")
    sharp = main.index('print(f"🔧 Sätter pumpens måltemp')
    assert sim < sharp
    assert "elif _pump_ok:" in main[sim:sharp]


def test_api_och_ui_nordpool_forval_bara_i_nordpool_land():
    app = _read("webdashboard/app.py")
    assert "nordpool_sensor_mismatch" in app
    assert '"sensor.nordpool" if c["country"] in nordpool.NORDPOOL_API_COUNTRIES else ""' in app
    js = _read("webdashboard/static/app.js")
    assert "Den valda Nord Pool-sensorn täcker inte ditt land" in js
