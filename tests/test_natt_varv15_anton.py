"""Nattloop varv 15 del B Anton (odlan, 2026-12-17 ~02:06 CET).

Fynd:
- Easee dynamisk gräns flappade 14->13->12->13->16 A vid 0 A dragning.
  Rotorsak: taket för stillastående bil = säkring - värsta fasens
  ögonblicksvärde (fuse_guard.ev_cap_a), så huslastens svängningar blir
  gränsändringar varje minut. Fix: hysteres bara uppåt +1 A i högst
  5 min (lägre gräns är alltid säkrare); sänkning/start/+2 skrivs direkt.
- Verifieringskvittot sa "inga övriga stora laster" trots spabad:
  kvittot sparades 21:06 CET, spabadet slogs på 21:12, så kvittot blev
  korrekt ogiltigt (needs_reverification) - men alla 14 kort krävdes
  igen. Fix: oförändrade kort förifylls från kvittot, bara det ändrade
  (spabad) bekräftas på nytt.
- Bil utan completed: ready_to_charge, 0 A, SOC saknas - observerat,
  inget att markera klart utan bevis (completed-beviset finns i
  ev_completed.py och återställs efter omstart).
- Spa: mål 10,0 °C eco, skarp styrning på, innegivare orörda.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import fuse_guard  # noqa: E402
import verification  # noqa: E402

damp = fuse_guard.damp_limit_increase


def test_sankning_skrivs_alltid_direkt():
    # Skyddet försvagas aldrig: varje sänkning går igenom direkt,
    # även mitt i en hållen +1-ökning.
    assert damp(14, 13, None, ts=0) == (13, None)
    assert damp(13, 12, None, ts=60) == (12, None)
    assert damp(12, 6, 0.0, ts=60) == (6, None)
    assert damp(12, 0, 0.0, ts=60) == (0, None)


def test_start_och_stor_okning_direkt():
    assert damp(None, 16, None, ts=0) == (16, None)
    assert damp(0, 6, None, ts=0) == (6, None)
    assert damp(13, 16, None, ts=0) == (16, None)   # Antons 13->16
    assert damp(12, 14, 0.0, ts=60) == (14, None)


def test_plus1_halls_och_pendel_nollstaller():
    # Antons sekvens 12->13->12->13: 13 skrivs aldrig.
    amps, pend = damp(12, 13, None, ts=0)
    assert (amps, pend) == (12, 0.0)
    amps, pend = damp(12, 13, pend, ts=60)
    assert amps == 12
    amps, pend = damp(12, 12, pend, ts=120)         # taket tillbaka
    assert (amps, pend) == (12, None)
    amps, pend = damp(12, 13, pend, ts=180)         # ny väntan börjar om
    assert (amps, pend) == (12, 180.0)


def test_plus1_skrivs_efter_hold():
    amps, pend = damp(12, 13, None, ts=0)
    assert damp(12, 13, pend, ts=299)[0] == 12
    assert damp(12, 13, pend, ts=300) == (13, None)


def _cfg(spa_enabled):
    return {
        "power_meter": {"driver": "tibber_pulse"},
        "solar": {"enabled": True, "driver": "generic_number"},
        "evs": [{"id": "kia_optima", "name": "Kia Optima SW PHEV 2019",
                 "charger": {"id": "EHZZS4RF", "driver": "easee"}}],
        "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
        "spa": {"enabled": spa_enabled, "driver": "balboa"},
        "fuse": {"main_fuse_a": 25}, "_fuse_in_file": True,
    }


def test_spa_paslaget_efter_kvitto_bara_spa_kortet_igen():
    items_before = verification.build_items(
        _cfg(False), {"price_area": "SE3"}, indoor_labels=["Matkällare"])
    rec = verification.receipt(items_before, "odlan", 1797451611)
    assert rec["answers"]["spabad"] == "Inga övriga stora laster — bekräftat"

    items_after = verification.build_items(
        _cfg(True), {"price_area": "SE3"}, indoor_labels=["Matkällare"])
    assert not verification.receipt_valid(rec, items_after)
    prefilled = verification.unchanged_answers(rec, items_after)
    assert "spabad" not in prefilled
    assert set(prefilled) == {i["id"] for i in items_after} - {"spabad"}


def test_gammalt_kvitto_utan_per_kort_hash():
    items_before = verification.build_items(
        _cfg(False), {"price_area": "SE3"}, indoor_labels=["Matkällare"])
    rec = verification.receipt(items_before, "odlan", 1797451611)
    del rec["item_fingerprints"]                    # kvitto före varv 15
    items_after = verification.build_items(
        _cfg(True), {"price_area": "SE3"}, indoor_labels=["Matkällare"])
    prefilled = verification.unchanged_answers(rec, items_after)
    assert "spabad" not in prefilled
    assert len(prefilled) == len(items_after) - 1


def test_unchanged_answers_utan_kvitto():
    items = verification.build_items(_cfg(True), {}, indoor_labels=[])
    assert verification.unchanged_answers(None, items) == []
    assert verification.unchanged_answers({}, items) == []
    assert verification.unchanged_answers({"answers": "trasigt"}, items) == []
