"""EW-A2R4B hela kedjan (Pavan/Perth 2026-12-23, Emil: lös hans fel).

1. Fasbytesloopen: PR #1225.
2. En gammal OCPP-profil 0 A från skarp paus/systemtest kan ligga kvar i
   boxen (ChargePointMaxProfile) och blockera start även i skuggläge,
   eftersom skuggspärren blockerar även clear_limit. Skuggläge ska släppa
   boxen till egen styrning: ClearChargingProfile en gång per anslutning.
3. Bilkortet ska säga ärligt varför den inte laddar: skuggläge + planens
   paus, inte bara "0 A enligt planen".
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

from test_ftw_ocpp_fas_boot_sno import _drv_with_station
from test_ocpp_laddbox import _server

import ev_stop
import system_test


def test_ocpp_slapp_i_skugglage_rensar_profil_en_gang_per_anslutning(tmp_path):
    _srv, registry = _server(tmp_path)
    drv, st, sent = _drv_with_station(registry)
    st.limit_a = 0.0  # gammal 0 A-profil från skarp paus ligger kvar i boxen
    assert drv.release_for_shadow() is True
    assert [a for a, _ in sent] == ["ClearChargingProfile"]
    assert st.limit_a is None
    # Samma anslutning igen: ingen ny rensning varje minut.
    assert drv.release_for_shadow() is False
    assert len(sent) == 1
    # Ny anslutning (boot/återanslutning): profilen kan finnas igen, rensa en gång till.
    st.generation += 1
    st.limit_a = 0.0
    assert drv.release_for_shadow() is True
    assert [a for a, _ in sent] == ["ClearChargingProfile", "ClearChargingProfile"]


def test_ocpp_slapp_offline_markeras_inte_som_klart(tmp_path):
    _srv, registry = _server(tmp_path)
    drv, st, sent = _drv_with_station(registry)
    st.connected = False
    assert drv.release_for_shadow() is False
    assert sent == []
    st.connected = True
    assert drv.release_for_shadow() is True
    assert [a for a, _ in sent] == ["ClearChargingProfile"]


def test_systemtest_i_skugga_aterstaller_aldrig_0a():
    # Tidigare kända gränsen 0 A (skarp paus) får inte återställas efter
    # testet i skuggläge: då ligger 0 A-profilen kvar och bilen är pausad.
    cleared, limits = [], []
    t = [0.0]
    row = system_test.run_charger_test(
        "charger:fox", "Fox: 8 A",
        read_state=lambda: {"status": "awaiting_start",
                            "current_a": 8.0 if limits else 0.0, "limit_a": 0.0},
        set_limit=lambda a: limits.append(a) or True,
        connected=lambda st: True,
        record_restore=lambda v: None, clear_restore=lambda: None,
        sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0], poll_s=0,
        turn_on=lambda: None, shadow=True,
        clear_limit=lambda: cleared.append(1) or True, restore_a=16)
    assert cleared == [1], row
    assert limits == [system_test.CHARGE_TEST_A], limits


def test_skaltexten_sager_skugglage_och_planpaus():
    text, source = ev_stop.reason_text(
        0, {"status": "awaiting_start"}, ew_reason="🚗 Prio 3 (EV Plan): Pausar laddning enligt plan.",
        shadow=True)
    assert "Skuggläge" in text
    assert "Pausar laddning enligt plan" in text
    assert source == "energywizard"
    # Utan skuggläge: samma text som förut, ingen skuggmening.
    text2, _ = ev_stop.reason_text(0, {"status": "awaiting_start"}, ew_reason="Pausar enligt plan.")
    assert "Skuggläge" not in text2


def test_motorn_slapper_ocpp_i_skugglage_och_sager_det_i_skalet():
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py"),
               encoding="utf-8").read()
    assert "release_for_shadow" in src
    assert "shadow=shadow.active()" in src
