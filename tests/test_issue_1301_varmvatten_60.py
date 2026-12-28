"""#1301: vid minuspris sattes varmvattnet till 55/60 °C. En Nibe F1245 nådde
aldrig 60 °C, larmade 162/163 och kompressorn kortcyklade hela natten."""
from datetime import timedelta

from test_heat_feedback import NOW


def _eval(engine=None, **extra):
    from gpm import GlobalPriorityManager
    eng = engine or GlobalPriorityManager()
    base = {"now": NOW, "car_ids": [], "indoor_temp": 21.0, "indoor_min": 19.0,
            "indoor_max": 22.0, "temp_cheap": 22.0, "temp_expensive": 20.0,
            "current_price": -0.10, "dynamic_limit": 1.0, "hysteresis": 0.1,
            "outdoor_avg_5d": 2.0, "heat_stop_outdoor": 17.0, "water_temp": 52.0,
            "water_target_normal": 50.0, "hw_profile": {},
            "days_since_legionella": 0, "legionella_max_days": 14}
    return eng, eng.evaluate({**base, **extra})


def test_minuspris_hojer_fortfarande_till_60():
    _, a = _eval()
    assert a["water_target_temp"] == 60.0 and a["pump_run_water"] is True
    assert any("TERMISKT BATTERI" in l and "60°C" in l for l in a["log"])


def test_stillastaende_under_60_atergar_till_normal_styrning():
    eng, first = _eval(water_temp=52.0)
    assert first["water_target_temp"] == 60.0
    later = NOW + timedelta(minutes=61)
    _, stalled = _eval(eng, now=later, water_temp=57.0)
    # 52 -> 57 är en höjning, så stilleståndet räknas från 57.
    assert stalled["water_target_temp"] == 60.0
    done = NOW + timedelta(minutes=92)
    _, a = _eval(eng, now=done, water_temp=57.2)
    assert a["water_target_temp"] == 50.0
    assert a["pump_run_water"] is False
    assert any("nådde inte 60°C" in l and "kortcyklar" in l for l in a["log"])


def test_stigande_temperatur_behaller_60():
    eng, _ = _eval(water_temp=48.0)
    t = NOW
    temp = 48.0
    for _ in range(8):
        t = t + timedelta(minutes=15)
        temp += 1.2
        _, a = _eval(eng, now=t, water_temp=temp)
        assert a["water_target_temp"] == 60.0


def test_natt_malet_behaller_60():
    eng, _ = _eval(water_temp=59.2)
    _, a = _eval(eng, now=NOW + timedelta(minutes=90), water_temp=59.3)
    assert a["water_target_temp"] == 60.0


def test_nytt_minuspris_efter_aterstallning_far_forsoka_igen():
    eng, _ = _eval(water_temp=52.0)
    _eval(eng, now=NOW + timedelta(minutes=61), water_temp=52.1)
    _, stalled = _eval(eng, now=NOW + timedelta(minutes=92), water_temp=52.1)
    assert stalled["water_target_temp"] == 50.0
    _, reset = _eval(eng, now=NOW + timedelta(minutes=93), current_price=0.40, water_temp=52.1)
    assert not any("nådde inte 60°C" in l for l in reset["log"])
    _, again = _eval(eng, now=NOW + timedelta(minutes=94), current_price=-0.05, water_temp=52.1)
    assert again["water_target_temp"] == 60.0


def test_legionella_kraver_fortfarande_60_nar_det_ar_dags():
    eng, _ = _eval(water_temp=52.0)
    _eval(eng, now=NOW + timedelta(minutes=61), water_temp=52.1)
    _, a = _eval(eng, now=NOW + timedelta(minutes=92), water_temp=52.1,
                 days_since_legionella=14, legionella_temp=60.0)
    assert a["water_target_temp"] == 60.0
    assert any("LEGIONELLA" in l for l in a["log"])
