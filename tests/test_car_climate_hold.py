"""#598: håll bilen varm en vald tid efter sluttiden."""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))
import car_climate_schedule as cc

TZ = ZoneInfo("Europe/Stockholm")


def at(h, m, day=24):
    return datetime(2026, 11, day, h, m, tzinfo=TZ)


def step(state, now, c_state="off", c_temp=15.0, conn=True, away=False, hold=45):
    return cc.hold_step(state, now, "06:45", hold, 21.0, c_state, c_temp, conn, away)


def test_normalize_hålltid():
    assert cc.normalize(True, "06:45", 21, 45)["hold_min"] == 45
    assert cc.normalize(True, "06:45", 21)["hold_min"] == 0
    assert cc.normalize(True, "06:45", 21, 47)["hold_min"] == 45          # hela 5 minuter
    for bad in (-5, 361, "x"):
        with pytest.raises(ValueError):
            cc.normalize(True, "06:45", 21, bad)


def test_fönstret_gäller_bara_efter_tiden_och_hold_min():
    assert cc.hold_window(at(6, 44), "06:45", 45) is None
    assert cc.hold_window(at(6, 46), "06:45", 45) == at(6, 45)
    assert cc.hold_window(at(7, 29), "06:45", 45) == at(6, 45)
    assert cc.hold_window(at(7, 30), "06:45", 45) is None
    assert cc.hold_window(at(7, 0), "06:45", 0) is None


def test_hålltid_över_midnatt():
    assert cc.hold_window(at(0, 30, day=25), "23:30", 120) == at(23, 30, day=24)


def test_värmer_igen_när_kupén_svalnat_och_stänger_när_varm():
    st = {}
    assert step(st, at(7, 10), "off", 17.0)[0] == "on"         # varm 06:45, kall 07:10
    assert step(st, at(7, 12), "off", 20.5) == (None, None)    # bara 0,5 under: ingen cykling
    assert step(st, at(7, 15), "heat_cool", 21.0)[0] == "off"
    assert step(st, at(7, 16), "heat_cool", 19.0) == (None, None)


def test_urdragen_kabel_avslutar_inte_hålltiden():
    st = {}
    assert step(st, at(7, 0), "off", 16.0, conn=True)[0] == "on"
    assert step(st, at(7, 10), "off", 16.0, conn=False)[0] == "on"     # kabeln ur: värmen hålls ändå (föraren kan sitta kvar)
    assert not st.get("ended")


def test_avslutas_när_bilen_flyttas_och_förblir_avslutad():
    st = {}
    act, why = step(st, at(7, 10), "off", 16.0, away=True)
    assert act is None and "hämtad" in why
    assert step(st, at(7, 12), "off", 12.0, away=False) == (None, None)    # tillbaka hem samma morgon: rör inte


def test_utan_kabel_hela_tiden_håller_den_på():
    st = {}
    assert step(st, at(7, 10), "off", 16.0, conn=False)[0] == "on"


def test_nästa_dag_börjar_om():
    st = {}
    step(st, at(7, 10), away=True)
    assert st["ended"]
    assert step(st, at(7, 0, day=25), "off", 15.0)[0] == "on"


def test_okänd_temperatur_gör_inget():
    assert step({}, at(7, 10), "off", None) == (None, None)


def test_hålltiden_sparas_och_läses(db):
    import settings
    assert settings.save_climate_schedule_db("bil_x", True, "06:45", 21.0, 45)
    row = settings.get_climate_schedule(["bil_x"])["bil_x"]
    assert row["hold_min"] == 45 and row["target_time"] == "06:45"
    assert settings.save_climate_schedule_db("bil_x", True, "06:45", 21.0)           # äldre anrop utan hålltid
    assert settings.get_climate_schedule(["bil_x"])["bil_x"]["hold_min"] == 0


# ---- veckoschema med två tider per dag (#598) -------------------------------------------------------------------------------
def _week():
    w = cc.default_week()
    w[1][0] = {"enabled": True, "time": "06:45"}     # tisdag morgon
    w[1][1] = {"enabled": True, "time": "16:30"}     # tisdag hemresa
    w[2][0] = {"enabled": True, "time": "07:30"}     # onsdag morgon, annan tid
    return w


def test_nästa_tid_väljer_rätt_tid_och_dag():
    w = _week()
    tue = lambda h, m: datetime(2026, 11, 24, h, m, tzinfo=TZ)      # 2026-11-24 är en tisdag
    assert cc.next_target(w, tue(6, 0)) == tue(6, 45)
    assert cc.next_target(w, tue(7, 0)) == tue(16, 30)              # efter morgonen: hemresan
    assert cc.next_target(w, tue(17, 0)) == datetime(2026, 11, 25, 7, 30, tzinfo=TZ)   # nästa dag har annan tid
    assert cc.next_target(cc.default_week(), tue(6, 0)) is None


def test_hålltid_per_tid_i_veckoschemat():
    w = _week()
    tue = lambda h, m: datetime(2026, 11, 24, h, m, tzinfo=TZ)
    assert cc.hold_target(w, tue(7, 10), 45) == tue(6, 45)
    assert cc.hold_target(w, tue(16, 50), 45) == tue(16, 30)        # hemresans hålltid
    assert cc.hold_target(w, tue(12, 0), 45) is None
    assert cc.hold_target(w, tue(7, 10), 0) is None
    # hold_step tar datumtiden direkt
    st = {}
    assert cc.hold_step(st, tue(7, 10), tue(6, 45), 45, 21.0, "off", 15.0, False, False)[0] == "on"
    assert cc.hold_step({}, tue(8, 10), tue(6, 45), 45, 21.0, "off", 15.0, False, False) == (None, None)


def test_normalize_week():
    w = cc.normalize_week(_week())
    assert w[1][1] == {"enabled": True, "time": "16:30"}
    assert cc.normalize_week(None) == cc.default_week()
    for bad in ([], [[]] * 6, [[{}, {}, {}]] * 7, [[{"enabled": True, "time": "25:00"}, {}]] * 7):
        with pytest.raises(ValueError):
            cc.normalize_week(bad)


def test_veckoschemat_sparas_och_läses(db):
    import settings
    w = _week()
    assert settings.save_climate_schedule_db("bil_w", True, "06:45", 21.0, 30, w)
    got = settings.get_climate_schedule(["bil_w"])["bil_w"]
    assert got["week"][1] == w[1] and got["week"][2][0]["time"] == "07:30" and got["enabled"] is True and got["hold_min"] == 30
    # äldre rad utan veckoschema: samma tid alla dagar som första tid
    db.execute("DELETE FROM climate_schedule_week WHERE car_id = 'bil_w'")
    old = settings.get_climate_schedule(["bil_w"])["bil_w"]
    assert old["week"][4][0] == {"enabled": True, "time": "06:45"} and old["week"][4][1]["enabled"] is False


# ---- #903: samma uppföljning som manuella knappen (pacing, verifiering, larm) -------------------------------------
def test_grinden_skickar_med_paus_och_larmar_en_gang():
    """2026-12-15: startkommando varje minut i 27 min startade aldrig bilen. Nu: en gång, omskick var
    3:e minut, högst 4 försök, larm efter 12 min och sedan tyst i episoden."""
    st, key = {}, at(6, 45).isoformat()
    acts = [(m, cc.gate(st, at(6, m), key, "on", "off")[0]) for m in range(39, 60)]
    sends = [m for m, a in acts if a == "on"]
    alarms = [m for m, a in acts if a == "alarm"]
    assert sends == [39, 42, 45, 48]
    assert alarms == [51]


def test_grinden_verifierar_och_aterstartar_efter_bilens_eget_pass():
    """Bilen värmer, stänger själv av efter sitt pass före sluttiden: ny episod startar direkt."""
    st, key = {}, at(6, 45).isoformat()
    assert cc.gate(st, at(6, 23), key, "on", "off")[0] == "on"
    assert cc.gate(st, at(6, 24), key, None, "heat_cool")[0] == "verified"
    assert cc.gate(st, at(6, 30), key, None, "heat_cool") == (None, None)
    # bilen stängde av själv 06:38, kupén kall: återstart direkt, inte efter paus
    assert cc.gate(st, at(6, 38), key, "on", "off")[0] == "on"
    assert cc.gate(st, at(6, 39), key, "on", "off") == (None, None)     # inget minutspam
    assert cc.gate(st, at(6, 41), key, "on", "heat_cool")[0] == "verified"


def test_halltid_skickar_inte_varje_minut_och_larmar():
    st = {}
    acts = [(m, step(st, at(7, m), "off", 13.0)[0]) for m in range(0, 30)]   # hålltid efter 06:45, kall kupé
    assert [m for m, a in acts if a == "on"] == [0, 3, 6, 9]
    assert [m for m, a in acts if a == "alarm"] == [12]


def test_forvarmning_och_halltid_delar_uppfoljning():
    """Försöken före sluttiden räknas vidare i hålltiden för samma sluttid, ingen nollställning 06:45."""
    st, key = {}, at(6, 45).isoformat()
    assert cc.gate(st, at(6, 39), key, "on", "off")[0] == "on"
    assert cc.gate(st, at(6, 42), key, "on", "off")[0] == "on"
    assert step(st, at(6, 45), "off", 13.0)[0] == "on"          # försök 3, direkt när pausen gått
    assert step(st, at(6, 46), "off", 13.0) == (None, None)
    assert step(st, at(6, 48), "off", 13.0)[0] == "on"          # försök 4
    assert step(st, at(6, 51), "off", 13.0)[0] == "alarm"
    assert step(st, at(6, 54), "off", 13.0) == (None, None)


def test_av_kommando_skickas_inte_varje_minut():
    """Kupén vid mål men entiteten står kvar på heat_cool (gammalt värde): av med paus, sedan tyst."""
    st = {}
    acts = [(m, step(st, at(7, m), "heat_cool", 22.0)[0]) for m in range(0, 30)]
    assert [m for m, a in acts if a == "off"] == [0, 3, 6, 9]
    assert [m for m, a in acts if a == "give_up"] == [12]
    # okänt läge är redan "av": inget av-kommando alls
    assert step({}, at(7, 10), "unavailable", 22.0) == (None, None)


def test_halltid_aterstartar_nar_bilen_stangt_av_och_svalnat():
    st = {}
    assert step(st, at(6, 50), "off", 15.0)[0] == "on"
    assert step(st, at(6, 51), "heat_cool", 16.0)[0] == "verified"
    assert step(st, at(7, 5), "heat_cool", 20.0) == (None, None)        # värmer, under mål: rör inget
    assert step(st, at(7, 6), "off", 19.0)[0] == "on"                   # bilens pass slut, kupén svalnat


# ---- fryst kupétemp under hålltid (livettest 2026-12-15) ---------------------------------------------------------
def test_fryst_kupetemp_i_dodbandet_ger_refresh_och_aterstart():
    """Leafen 2026-12-15: kupén frös på mål-1 hela hålltiden medan klimatet var av, ingen
    återstart fast kupén svalnat. Nu: refresh efter 3 min gammal avläsning, återstart via
    grinden efter 6 min om avläsningen förblir fryst, inget minutspam."""
    st = {}
    def s(m, state="off", temp=20.0, age=None):
        return cc.hold_step(st, at(7, m), "06:45", 45, 21.0, state, temp, True, False, c_temp_age_s=age)
    assert s(0, age=60) == (None, None)                 # färsk avläsning i dödbandet: rör inget
    assert s(3, age=180)[0] == "refresh"                # 3 min gammal: begär färsk avläsning
    assert s(4, age=240) == (None, None)                # refresh pacas, inget spam
    assert s(6, age=360)[0] == "on"                     # fortfarande fryst: återstart en gång
    assert s(7, age=420) == (None, None)                # grinden pacar omskick
    assert s(8, state="heat_cool", temp=19.0, age=30)[0] == "verified"
    assert s(20, state="heat_cool", temp=21.0, age=30)[0] == "off"   # mål nått: stäng av lugnt


def test_farsk_varm_kupe_ger_ingen_aterstart():
    """Verkligt varm kupé med färsk avläsning ska inte värmas i onödan."""
    st = {}
    for m in range(0, 30):
        act, _ = cc.hold_step(st, at(7, m), "06:45", 45, 21.0, "off", 21.5, True, False, c_temp_age_s=30)
        assert act is None


def test_refresh_som_ger_farsk_avläsning_stoppar_aterstart():
    st = {}
    def s(m, temp, age):
        return cc.hold_step(st, at(7, m), "06:45", 45, 21.0, "off", temp, True, False, c_temp_age_s=age)
    assert s(0, 20.0, 180)[0] == "refresh"
    assert s(1, 20.5, 20) == (None, None)               # refresh gav färsk varm avläsning
    assert s(7, 20.5, 30) == (None, None)               # fortfarande färsk: ingen återstart


def test_oforandrat_varde_utan_tidsstampel_raknas_som_fryst():
    """Utan ålder från HA räknas ett oförändrat värde som fryst; ett nytt värde nollställer."""
    st = {}
    acts = [(m, step(st, at(7, m), "off", 20.0)[0]) for m in range(0, 8)]
    assert [a for _, a in acts] == [None, None, None, "refresh", None, None, "on", None]
    st2 = {}
    assert step(st2, at(7, 0), "off", 20.0) == (None, None)
    assert step(st2, at(7, 3), "off", 20.0)[0] == "refresh"
    assert step(st2, at(7, 4), "off", 20.5) == (None, None)    # nytt värde: fryst-räknaren börjar om
    assert step(st2, at(7, 6), "off", 20.5) == (None, None)
