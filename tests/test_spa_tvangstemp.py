"""Tvångsvärme med tillfällig temperatur + sluttid (Emil 2026-12-30).

Vald temp/sluttid valideras mot badets max och 40 °C-gränsen, motorn
värmer till vald temp (aldrig över max), och efter sluttiden går badet
tillbaka till Auto/schema. Utan val gäller äldre beteende.
"""
import os

import pytest

import timed_override as to

T = 1_800_000_000.0
ROOT = os.path.join(os.path.dirname(__file__), "..")


def rd(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


def test_vald_temp_och_sluttid():
    assert to.spa_force_plan(38.5, T + 7200, None, T, 39) == (38.5, int(T + 7200))
    assert to.spa_force_plan("37,5", None, 120, T, 40) == (37.5, int(T + 7200))


def test_utan_val_aldre_beteende():
    assert to.spa_force_plan(None, None, None, T, 40) == (None, None)


def test_aldrig_over_max():
    with pytest.raises(ValueError):
        to.spa_force_plan(41, T + 7200, None, T, 40)
    with pytest.raises(ValueError):  # enhetens eget max är lägre
        to.spa_force_plan(39.5, T + 7200, None, T, 39)
    with pytest.raises(ValueError):
        to.spa_force_plan(10, T + 7200, None, T, 40)


def test_sluttid_granser():
    with pytest.raises(ValueError):
        to.spa_force_plan(38, T + 300, None, T, 40)
    with pytest.raises(ValueError):
        to.spa_force_plan(38, T + 25 * 3600, None, T, 40)


def test_sparad_temp_lases_sakert():
    assert to.spa_force_temp({"spa_force_temp": "38.5"}) == 38.5
    assert to.spa_force_temp({"spa_force_temp": "99"}) is None
    assert to.spa_force_temp({}) is None


def test_kopplat_motor_app_wd():
    gpm = rd("smartbox", "gpm.py")
    assert "spa_force_temp" in gpm and "_cap = min(float(state.get('spa_max_temp'" in gpm
    main = rd("smartbox", "main.py")
    assert "'spa_force_temp': timed_override.spa_force_temp(all_overrides)" in main
    # vald sluttid efter midnatt nollställs inte av midnattsreseten
    assert "_until0 > time.time()" in main
    app = rd("ewapp", "app.py")
    assert "spa_force_plan" in app and '"force_temp"' in app
    assert "spaForceSheet" in rd("ewapp", "static", "app.js")
    wd = rd("webdashboard", "static", "app.js")
    assert "spaforcetemp" in wd and "spaforceuntil" in wd and "spaforceoff" in wd
    assert '"force_temp"' in rd("webdashboard", "app.py")
