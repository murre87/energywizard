"""EW-A2R4B (Pavan, Perth, 2026-12-23): Fox OCPP-boxen lästes som 1-fas och
motorn begärde återställning till 3-fas varje minut i 298 minuter. Varje
försök satte gränsen 0 A och blockerade EV-blocket (gräns + turn_on) den
minuten, så i skarpt läge hade laddaren aldrig startat. Fasbytesförsök mot
samma mål ska spärras med växande paus; laddningen får gå emellan."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import ev_power


def test_samma_fasmal_begars_inte_varje_minut():
    gate = ev_power.PhaseSwitchGate()
    attempts = [m for m in range(0, 298) if gate.should_attempt("zeekr", 3, m * 60.0)]
    # Första försöket direkt, sedan växande paus (15, 30, 60, 120 min ...):
    # på 298 minuter blir det en handfull försök, inte 298.
    assert attempts[0] == 0
    assert len(attempts) <= 6, attempts
    assert all(b - a >= 15 for a, b in zip(attempts, attempts[1:])), attempts


def test_nytt_mal_och_lyckat_byte_nollstaller():
    gate = ev_power.PhaseSwitchGate()
    assert gate.should_attempt("zeekr", 3, 0.0)
    assert not gate.should_attempt("zeekr", 3, 60.0)
    # Annat mål är ett nytt beslut, inte en upprepning.
    assert gate.should_attempt("zeekr", 1, 120.0)
    # Fasläget nådde målet: nästa begäran om samma mål är ny igen.
    gate.note_current("zeekr", 1)
    assert gate.should_attempt("zeekr", 1, 180.0)


def test_clear_ger_nytt_forsok():
    gate = ev_power.PhaseSwitchGate()
    assert gate.should_attempt("zeekr", 3, 0.0)
    gate.clear("zeekr")  # urkopplad bil / skugga->skarp
    assert gate.should_attempt("zeekr", 3, 60.0)


def test_ogiltigt_mal_begars_aldrig():
    gate = ev_power.PhaseSwitchGate()
    for bad in (None, 0, 2, "3"):
        assert not gate.should_attempt("zeekr", bad, 0.0)


def test_motorn_anvander_spärren():
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py"),
               encoding="utf-8").read()
    assert "PhaseSwitchGate" in src
    assert "should_attempt" in src
