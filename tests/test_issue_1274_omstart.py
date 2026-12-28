"""#1274: efter ett laddstopp väntar nästa start, så Zaptec inte låser sig."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import ev_restart  # noqa: E402


def test_forsta_starten_vantar_inte():
    hold = ev_restart.RestartHold()
    assert hold.hold("tesla", 10, 1000) == (10, None)


def test_stopp_gar_direkt_och_omstart_vantar():
    hold = ev_restart.RestartHold(min_s=300)
    hold.note_sent("tesla", 10, 1000)
    assert hold.hold("tesla", 0, 1010) == (0, None)
    hold.note_sent("tesla", 0, 1010)
    amps, left = hold.hold("tesla", 11, 1070)
    assert amps == 0
    assert left is not None and 230 < left < 250
    assert hold.hold("tesla", 11, 1310) == (11, None)


def test_upprepade_nollor_flyttar_inte_stopptiden():
    hold = ev_restart.RestartHold(min_s=300)
    hold.note_sent("tesla", 8, 1000)
    hold.note_sent("tesla", 0, 1100)
    hold.note_sent("tesla", 0, 1200)
    hold.note_sent("tesla", 0, 1300)
    assert hold.hold("tesla", 8, 1399)[0] == 0
    assert hold.hold("tesla", 8, 1400) == (8, None)


def test_stromandring_under_laddning_halls_inte():
    hold = ev_restart.RestartHold()
    hold.note_sent("tesla", 10, 1000)
    assert hold.hold("tesla", 6, 1010) == (6, None)
    assert hold.hold("tesla", 16, 1010) == (16, None)


def test_fasbyte_raknas_inte_som_lasande_stopp():
    hold = ev_restart.RestartHold()
    hold.note_sent("tesla", 10, 1000)
    hold.note_sent("tesla", 0, 1010, phase_switch=True)
    assert hold.hold("tesla", 10, 1020) == (10, None)


def test_urkoppling_nollstaller_vantan():
    hold = ev_restart.RestartHold()
    hold.note_sent("tesla", 10, 1000)
    hold.note_sent("tesla", 0, 1010)
    hold.clear("tesla")
    assert hold.hold("tesla", 10, 1020) == (10, None)


def test_bilar_halls_var_for_sig():
    hold = ev_restart.RestartHold(min_s=300)
    hold.note_sent("tesla", 10, 1000)
    hold.note_sent("tesla", 0, 1010)
    hold.note_sent("kia", 10, 1010)
    assert hold.hold("tesla", 10, 1020)[0] == 0
    assert hold.hold("kia", 10, 1020) == (10, None)


def test_orsaken_namner_vantetiden():
    text = ev_restart.RestartHold().reason(240)
    assert "4 min" in text
    assert "låser" in text
