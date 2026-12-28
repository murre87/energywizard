"""#1301: minuspris satte varmvattnet till 60 °C. En Nibe F1245 nådde aldrig
stoppet, så kompressorn kortcyklade och larmade 162/163. Taket går att sänka,
lagringen går att stänga av, och en beredare som inte når målet återgår till
vanlig varmvattenstyrning. Legionella behåller sin egen temperatur."""
import os
import sys
from datetime import timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.join(ROOT, "smartbox"))

from test_heat_feedback import NOW


def _eval(gpm=None, **extra):
    from gpm import GlobalPriorityManager
    engine = gpm or GlobalPriorityManager()
    base = {"now": NOW, "car_ids": [], "indoor_temp": 21.0, "indoor_min": 19.0,
            "indoor_max": 22.0, "temp_cheap": 22.0, "temp_expensive": 20.0,
            "current_price": -0.05, "dynamic_limit": 1.0, "hysteresis": 0.1,
            "outdoor_avg_5d": 2.0, "heat_stop_outdoor": 17.0, "water_temp": 50.0,
            "water_target_normal": 50.0, "hw_profile": {}, "avg_net_w": 400.0}
    return engine, engine.evaluate({**base, **extra})


def test_minuspris_hojer_fortfarande_till_60_som_standard():
    _, a = _eval()
    assert a["water_target_temp"] == 60.0 and a["pump_run_water"] is True
    assert any("TERMISKT BATTERI" in l and "60°C" in l for l in a["log"])


def test_taket_kan_sankas_till_pumpens_nbara_stopp():
    _, a = _eval(hot_water_thermal_max=52.0)
    assert a["water_target_temp"] == 52.0
    assert any("52°C" in l for l in a["log"])


def test_lagringen_kan_stangas_av_utan_att_stanga_varmvattnet():
    _, a = _eval(hot_water_thermal=False)
    assert a["water_target_temp"] == 50.0
    assert not any("TERMISKT BATTERI" in l for l in a["log"])


def test_positivt_pris_lamnar_vanlig_styrning():
    _, a = _eval(current_price=0.40)
    assert a["water_target_temp"] != 60.0
    assert not any("TERMISKT BATTERI" in l for l in a["log"])


def test_beredare_som_inte_nar_malet_atergar_efter_90_minuter():
    from gpm import GlobalPriorityManager
    gpm = GlobalPriorityManager()
    _, first = _eval(gpm, water_temp=52.0)
    assert first["water_target_temp"] == 60.0
    later = NOW + timedelta(minutes=90)
    _, stalled = _eval(gpm, now=later, water_temp=53.0)
    assert stalled["water_target_temp"] == 50.0
    assert any("nådde inte 60°C" in l for l in stalled["log"])
    _, still = _eval(gpm, now=later + timedelta(minutes=20), water_temp=53.0)
    assert still["water_target_temp"] == 50.0
    assert not any("Maximerar varmvattenberedaren" in l for l in still["log"])


def test_natt_mal_avbryter_inte():
    from gpm import GlobalPriorityManager
    gpm = GlobalPriorityManager()
    _eval(gpm, water_temp=52.0)
    _, ok = _eval(gpm, now=NOW + timedelta(minutes=90), water_temp=58.5)
    assert ok["water_target_temp"] == 60.0
    assert not any("nådde inte" in l for l in ok["log"])


def test_nytt_minuspris_forsoker_igen_efter_avbrott():
    from gpm import GlobalPriorityManager
    gpm = GlobalPriorityManager()
    _eval(gpm, water_temp=52.0)
    _eval(gpm, now=NOW + timedelta(minutes=90), water_temp=53.0)
    _, after = _eval(gpm, now=NOW + timedelta(minutes=120), current_price=0.80, water_temp=50.0)
    assert after["water_target_temp"] != 60.0
    _, again = _eval(gpm, now=NOW + timedelta(minutes=180), current_price=-0.10, water_temp=48.0)
    assert again["water_target_temp"] == 60.0


def test_legionella_behaller_egen_temperatur_nar_taket_ar_sankt():
    _, a = _eval(hot_water_thermal_max=52.0, days_since_legionella=30,
                 legionella_max_days=14, legionella_temp=60.0)
    assert a["water_target_temp"] == 60.0
    assert any("LEGIONELLA" in l for l in a["log"])


def test_soloverskott_anvander_samma_tak():
    _, a = _eval(current_price=0.40, avg_net_w=-2500.0, hot_water_thermal_max=54.0)
    assert a["water_target_temp"] == 54.0


def test_main_skickar_tak_och_av_till_motorn():
    src = open(os.path.join(ROOT, "smartbox", "main.py"), encoding="utf-8").read()
    assert 'hot_water_thermal_max' in src and 'hot_water_thermal' in src


def test_komfortgranser_tar_emot_tak_och_av():
    import verification
    out = verification.clean_comfort_limits({
        "hot_water_thermal_max": 52, "hot_water_thermal": False})
    assert out == {"hot_water_thermal_max": 52.0, "hot_water_thermal": False}
    try:
        verification.clean_comfort_limits({"hot_water_thermal_max": 80})
        raise AssertionError("80 °C ska avvisas")
    except ValueError:
        pass
    try:
        verification.clean_comfort_limits({"hot_water_thermal": "nej"})
        raise AssertionError("text ska avvisas")
    except ValueError:
        pass


def test_komforteditorn_har_tak_och_kryss():
    js = open(os.path.join(ROOT, "webdashboard/static/verification.js"), encoding="utf-8").read()
    assert "vcomfortthermal" in js and "vcomfortthermalon" in js
    assert "Högsta varmvatten vid minuspris" in js
    assert "Lagra varmvatten vid minuspris och solöverskott" in js
