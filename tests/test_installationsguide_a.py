"""Installationsguide A: checklista till vänster, en fråga per skärm.

Emils val (artefakt energywizard-installationsguide-forslag, variant A):
steg 3 av 6 är huvudmätaren, Tibber Pulse förvald med varför,
växelriktarmätare varnad, ort/koordinater redan känt från HA,
"Jag vet inte – hjälp mig välja" och återupptagbar checklista.
Rangordna, lista inte: Pulse/P1 före växelriktare före laddbox som
huvudmätare; riktig givare före prognos. Kopplar till #974/#975.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import install_guide  # noqa: E402
import meter_choice  # noqa: E402

APP_JS = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
STYLE = (ROOT / "webdashboard" / "static" / "style.css").read_text(encoding="utf-8")


def _meter(entity, name, **kw):
    return {"entity": entity, "name": name, "unit": "W",
            "state_class": "measurement", "state": "1000", **kw}


PULSE = _meter("sensor.tibber_pulse_effekt", "Tibber Pulse Effekt", state="3119")
P1 = _meter("sensor.homewizard_p1_effekt", "HomeWizard P1 Effekt")
INVERTER = _meter("sensor.sungrow_grid_power", "Sungrow Grid Power", maker="Sungrow")
CHARGER = _meter("sensor.easee_effekt", "Easee Effekt", maker="Easee")
WRONG = {"entity": "sensor.tibber_pulse_max_effekt", "name": "Tibber Pulse Max effekt",
         "unit": "W", "state_class": None, "state": "12892"}


def test_sex_steg_huvudmatare_ar_steg_3():
    assert len(install_guide.STEPS) == 6
    assert install_guide.STEPS[2]["id"] == "huvudmatare"
    # En fråga per skärm och ?-hjälp vid varje steg (#975).
    assert all(s["question"].endswith("?") and s["help"] for s in install_guide.STEPS)


def test_rangordning_pulse_p1_fore_vaxelriktare_fore_laddbox():
    ranked = install_guide.rank_meters([CHARGER, WRONG, INVERTER, P1, PULSE])
    assert [m["entity"] for m in ranked] == [
        PULSE["entity"], P1["entity"], INVERTER["entity"],
        CHARGER["entity"], WRONG["entity"]]
    assert ranked[0]["verdict"] == "recommended"
    assert ranked[2]["verdict"] == "warn" and "Växelriktarens mätare" in ranked[2]["reason"]
    assert ranked[3]["verdict"] == "warn" and "Laddboxens mätare" in ranked[3]["reason"]
    assert ranked[4]["verdict"] == "wrong"


def test_pulse_forvald_med_en_mening_varfor():
    rec = install_guide.recommended_meter([INVERTER, CHARGER, PULSE])
    assert rec["entity"] == PULSE["entity"] and rec["source"] == "pulse"
    assert "inkommande el" in rec["why"] and "säkringsskydd" in rec["why"]
    # P1 vinner över växelriktare/laddbox när Pulse saknas.
    assert install_guide.recommended_meter([CHARGER, INVERTER, P1])["entity"] == P1["entity"]
    # Bara varnade mätare: inget förval gissas fram.
    assert install_guide.recommended_meter([INVERTER, CHARGER]) is None


def test_riktig_givare_fore_prognos():
    ranked = install_guide.rank_sensors([
        {"entity": "sensor.solcast_forecast", "name": "Solcast prognos"},
        {"entity": "sensor.sungrow_pv_power", "name": "Sungrow PV Power"},
    ])
    assert ranked[0]["entity"] == "sensor.sungrow_pv_power"
    assert ranked[1]["verdict"] == "warn" and "prognos" in ranked[1]["reason"]


def test_ort_redan_kand_fran_ha_fragas_aldrig():
    guide = install_guide.build_guide(
        {"power_sensors": [PULSE]},
        known={"place_known": True, "place_name": "Taberg",
               "latitude": 57.68, "longitude": 14.13,
               "country": "SE", "price_area": "SE3"},
        progress={"step": 2, "done": ["plats", "varme"]})
    assert guide["known"]["place_name"] == "Taberg"
    assert guide["known"]["price_area"] == "SE3"
    assert guide["steps"][0]["found"] is True
    assert guide["recommended_meter"]["entity"] == PULSE["entity"]
    # Återupptagbar: läget minns steg och klara steg.
    assert guide["progress"] == {"step": 2, "done": ["plats", "varme"]}


def test_progress_tal_trasigt_och_okanda_steg():
    assert install_guide.normalize_progress(None) == {"step": 0, "done": []}
    assert install_guide.normalize_progress(
        {"step": 99, "done": ["plats", "plats", "finns_inte"]}) == {
        "step": 5, "done": ["plats"]}
    assert install_guide.normalize_progress({"step": "x", "done": "plats"}) == {
        "step": 0, "done": []}


def test_meter_choice_varnar_men_stoppar_inte_vaxelriktare():
    c = meter_choice.classify(INVERTER["entity"], INVERTER["name"],
                              "measurement", "W", "Sungrow")
    assert c["verdict"] == "warn" and c["source"] == "inverter"
    # Easee Equalizer är en nätmätare, inte laddboxens mätare.
    eq = meter_choice.classify("sensor.easee_equalizer_effekt",
                               "Easee Equalizer Effekt", "measurement", "W")
    assert eq["source"] == "p1" and eq["verdict"] == "recommended"


def test_webben_har_checklista_till_vanster_och_jag_vet_inte():
    # Checklista till vänster, en fråga per skärm, återupptagbar.
    assert ".guide { display:grid; grid-template-columns:220px" in STYLE
    assert "Jag vet inte – hjälp mig välja" in APP_JS
    assert "api/install-guide/progress" in APP_JS
    assert "Guiden minns var du var" in APP_JS
    assert "Förvalt förslag" in APP_JS
    # Mobil: checklistan överst, aldrig sidscroll.
    assert "@media (max-width:720px)" in STYLE
    guide_css = STYLE[STYLE.index("Installationsguide A"):]
    assert "overflow-x:auto" not in guide_css and "linear-gradient" not in guide_css
    # Ingen Avancerat-sektion i guiden.
    assert "Avancerat" not in APP_JS[APP_JS.index("Installationsguide A"):
                                     APP_JS.index("async function runDiscovery")]
