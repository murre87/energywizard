"""ML-styrt varmvatten (2026-11-15): startvärdet (30-55 °C på Thermia) efter inlärda vanor och pris. Stoppvärdet
(toppvärmningen) rörs inte; legionella och felskydd går före."""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.join(ROOT, "smartbox"))

import hw_ml

Z = ZoneInfo("Europe/Stockholm")
KVÄLL = {(d, h): (0.8 if 19 <= h <= 21 else 0.1) for d in range(7) for h in range(24)}   # duschar 19-21


def test_dyrt_utan_tappning_väntar():
    assert hw_ml.choose_start(datetime(2026, 11, 16, 14, 0, tzinfo=Z), "EXPENSIVE", KVÄLL, [], 56)[0] == 30.0


def test_dyrt_men_dusch_snart():
    assert hw_ml.choose_start(datetime(2026, 11, 16, 18, 0, tzinfo=Z), "EXPENSIVE", KVÄLL, [], 72)[0] == 35.0


def test_billigaste_kvarten_före_duschen_fyller():
    prices = [1.0] * 96
    prices[13 * 4:14 * 4] = [0.3] * 4                   # 13-14 billigast före 19
    nu = datetime(2026, 11, 16, 13, 0, tzinfo=Z)
    assert hw_ml.choose_start(nu, "CHEAP", KVÄLL, prices, 52)[0] == 50.0
    nu2 = datetime(2026, 11, 16, 15, 0, tzinfo=Z)          # 15:00 är inte bland de billigaste
    prices2 = [1.0] * 96
    prices2[17 * 4:18 * 4] = [0.3] * 4
    assert hw_ml.choose_start(nu2, "CHEAP", KVÄLL, prices2, 60)[0] == 45.0


def test_motorn_skugga_ändrar_inget_och_legionella_går_före():
    from gpm import GlobalPriorityManager
    from test_heat_feedback import NOW
    base = {"now": NOW, "car_ids": [], "indoor_temp": 21.0, "indoor_min": 19.0, "indoor_max": 22.0, "temp_cheap": 22.0,
            "temp_expensive": 20.0, "current_price": 2.0, "dynamic_limit": 1.0, "hysteresis": 0.1, "outdoor_avg_5d": 2.0,
            "heat_stop_outdoor": 17.0, "water_temp": 50.0, "hw_profile": {}}
    av = GlobalPriorityManager().evaluate(base)["water_target_temp"]
    sk = GlobalPriorityManager().evaluate({**base, "hw_ml": "skugga"})
    assert sk["water_target_temp"] == av and any("I skugga" in l for l in sk["log"])
    på = GlobalPriorityManager().evaluate({**base, "hw_ml": "på"})
    assert på["water_target_temp"] == 35.0                  # start 30
    leg = GlobalPriorityManager().evaluate({**base, "hw_ml": "på", "days_since_legionella": 30, "legionella_max_days": 14})
    assert leg["water_target_temp"] == 60.0


MORGON = {(d, h): (0.8 if h == 7 else 0.1) for d in range(7) for h in range(24)}   # duschar kl 07


def test_kvallen_vantar_pa_nattens_billigare_kvartar():
    """Granskningen 2026-12-08: kl 22 såg ML bara resten av dagen och fyllde tanken, fast natten var billigare."""
    nu = datetime(2026, 11, 16, 22, 0, tzinfo=Z)
    idag = [1.0] * 96
    idag[22 * 4:] = [0.6] * 8                              # kvällen är billigast av det som återstår idag
    imorgon = [1.0] * 96
    imorgon[2 * 4:5 * 4] = [0.2] * 12                      # 02-05 billigare
    assert hw_ml.choose_start(nu, "CHEAP", MORGON, idag, 88)[0] == 50.0                 # utan morgondagen: fyller nu
    start, why = hw_ml.choose_start(nu, "CHEAP", MORGON, idag, 88, imorgon)
    assert start == 45.0 and "nattens kvartar" in why
    nu3 = datetime(2026, 11, 17, 3, 0, tzinfo=Z)           # klockan 03: bland de billigaste -> fyller
    assert hw_ml.choose_start(nu3, "CHEAP", MORGON, imorgon, 12)[0] == 50.0


def test_morgondagen_okand_som_forut():
    nu = datetime(2026, 11, 16, 22, 0, tzinfo=Z)
    idag = [1.0] * 96
    idag[22 * 4:] = [0.6] * 8
    assert hw_ml.choose_start(nu, "CHEAP", MORGON, idag, 88, None)[0] == 50.0


def test_motorn_anvander_tidstariffens_pris_och_morgondagen():
    from gpm import GlobalPriorityManager
    nu = datetime(2026, 11, 16, 22, 0)
    spot = [0.5] * 96                                       # rått spotpris: allt lika -> fyller
    tou = [1.0] * 96
    tou[88:] = [0.6] * 8
    imorgon = [1.0] * 96
    imorgon[8:20] = [0.2] * 12
    st = {"now": nu, "car_ids": [], "indoor_temp": 21.0, "indoor_min": 19.0, "indoor_max": 22.0, "temp_cheap": 22.0,
          "temp_expensive": 20.0, "current_price": 0.5, "dynamic_limit": 1.0, "hysteresis": 0.1, "outdoor_avg_5d": 2.0,
          "heat_stop_outdoor": 17.0, "water_temp": 50.0, "hw_profile": MORGON, "hw_ml": "på",
          "all_prices": spot, "all_prices_tou": tou, "prices_tomorrow_tou": imorgon}
    a = GlobalPriorityManager().evaluate(st)
    assert a["hw_ml_start"] == 45.0 and any("nattens kvartar" in l for l in a["log"])
