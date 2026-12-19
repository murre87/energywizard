"""Pavan (Perth) 2026-12-19: ingen läsbar värmepump, men motorn loggade
"Sätter pumpens måltemp till 22.0°C..." varje minut för alltid."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import pump_write_guard


def test_ingen_pump_skriver_aldrig():
    g = pump_write_guard.PumpWriteGuard()
    assert g.should_attempt(220, 1000.0, has_pump=False) is False
    assert g.should_attempt(220, 999999.0, has_pump=False) is False


def test_misslyckad_skrivning_vantar_fore_omprov():
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    assert g.should_attempt(220, 0.0, has_pump=True) is True
    g.record(220, False, 0.0)
    assert g.should_attempt(220, 60.0, has_pump=True) is False
    assert g.should_attempt(220, 899.0, has_pump=True) is False
    assert g.should_attempt(220, 900.0, has_pump=True) is True


def test_nytt_mal_provas_direkt_och_lyckad_nollstaller():
    g = pump_write_guard.PumpWriteGuard(retry_s=900)
    g.record(220, False, 0.0)
    assert g.should_attempt(210, 60.0, has_pump=True) is True
    g.record(210, True, 60.0)
    assert g.should_attempt(220, 120.0, has_pump=True) is True
