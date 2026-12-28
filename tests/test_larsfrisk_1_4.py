"""Larsfrisk-punkterna 1-4 (från larsfrisk/energywizard lokal, AGPL-3.0).

1) Batterihåll: håll förnyas under alla regler utom gammal data, systemtestet
   nollställer motorns batteriminne, följer-varningen spärras under prov.
2) Timeout-testet ordningsoberoende: se test_issue_486_myuplink_write.py.
3) Hemkomst: datumstädning, latchad start, rampat börvärde, skugga skriver/tänder inget.
4) Elstödsregler ägarändringsbara med validering, aldrig tyst fallback.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import away_recovery
import electricity_support as es
from battery_control import keepalive_allowed

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


# --- 1) batterihåll -------------------------------------------------------
def test_hall_fornyas_under_alla_regler_utom_gammal_data():
    hold = {"intent": "hold", "power_w": None, "rule": "soc_limit"}
    for rule in ("soc_limit", "peak", "fuse", "fuse_cap", "reserve", "plan"):
        assert keepalive_allowed(rule, hold), rule
    assert not keepalive_allowed("stale", hold)
    # Inget beslut det här varvet (rule=None, t.ex. SOC saknas) förnyar
    # aldrig ett gammalt kommando, inte ens ett håll.
    assert not keepalive_allowed(None, hold)


def test_laddning_urladdning_fornyas_aldrig_under_sakerhetsregler():
    for intent in ("charge", "discharge"):
        last = {"intent": intent, "power_w": 3000, "rule": "plan"}
        for rule in ("soc_limit", "peak", "reserve", "stale"):
            assert not keepalive_allowed(rule, last), (intent, rule)


def test_systemtest_nollstaller_och_foljer_varning_sparras():
    main = (ROOT / "smartbox/main.py").read_text(encoding="utf-8")
    apply_fn = main.split("def _system_test_apply")[1].split("def _system_test_ctx")[0]
    assert "_battery.update(last=None, at=None, decision_rule=None)" in apply_fn
    follow = main.split("Följer batteriet det vi säger åt det?")[1][:900]
    assert "system_test.active()" in follow


# --- 3) hemkomst ----------------------------------------------------------
def test_gammalt_datum_stanger_inte_av_nytt_bortalage():
    assert away_recovery.classify(NOW, NOW - timedelta(days=30)) == "stale"
    assert away_recovery.classify(NOW, NOW - timedelta(hours=1)) == "due"
    assert away_recovery.classify(NOW, NOW + timedelta(days=2)) == "future"
    assert away_recovery.classify(NOW, None) == "none"


def test_passerat_datum_avvisas_i_ui_validering():
    with pytest.raises(ValueError):
        away_recovery.validate_future_return((NOW - timedelta(hours=1)).isoformat(), NOW)
    assert away_recovery.validate_future_return("", NOW) is None
    assert away_recovery.validate_future_return((NOW + timedelta(days=1)).isoformat(), NOW) is not None


def test_starten_ar_latchad_och_flipfloppar_inte():
    latch = away_recovery.Latch()
    ret = NOW + timedelta(hours=10)
    assert not latch.recovering(ret, NOW, NOW + timedelta(hours=2))
    assert latch.recovering(ret, NOW + timedelta(hours=3), NOW + timedelta(hours=2))
    # Modellen räknar om starttiden senare: latchen håller ändå.
    assert latch.recovering(ret, NOW + timedelta(hours=4), NOW + timedelta(hours=9))
    # Nytt datum nollställer.
    assert not latch.recovering(ret + timedelta(days=1), NOW + timedelta(hours=4), NOW + timedelta(hours=9))


def test_rampat_borvarde_max_1_5_over_inne():
    assert away_recovery.ramped_target(15.0, 22.0) == 16.5
    assert away_recovery.ramped_target(21.0, 22.0) == 22.0
    assert away_recovery.ramped_target(None, 22.0) == 22.0


def test_skugga_skriver_och_tander_inget_vid_hemkomst():
    main = (ROOT / "smartbox/main.py").read_text(encoding="utf-8")
    fn = main.split("def _evaluate_away_recovery")[1].split("_hold_was_connected")[0]
    shadow_branch = fn.split("if shadow.active():")[1].split("try:")[0]
    assert "UPDATE" not in shadow_branch and "turn_on_lights" not in shadow_branch
    assert "away_return_date = NULL" in fn  # datumet rensas vid genuin hemkomst


def test_hemkomst_ui_finns_i_bada_ytorna():
    ewapp = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    wd = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    for src in (ewapp, wd):
        assert "away-return" in src and "Hemkomst (valfritt)" in src


# --- 4) elstödsregler -----------------------------------------------------
def test_defaultregeln_ar_forslaget():
    rule = es.validate_rule(es.DEFAULT_RULE)
    assert rule["threshold_kr"] == 1.50 and rule["cap_kwh"] == 5000
    assert rule["months"] == ["2026-10", "2026-11", "2026-12"]
    assert es.eligible_area({"country": "SE", "area": "SE3"},
                            datetime(2026, 10, 15, tzinfo=es.STOCKHOLM), rule) is None
    assert es.eligible_area({"country": "SE", "area": "SE4"},
                            datetime(2026, 10, 15, tzinfo=es.STOCKHOLM), rule) == "SE4"


def test_forlangd_regel_galler_utan_release():
    rule = es.validate_rule({"threshold_kr": 1.20, "cap_kwh": 3000,
                             "months": ["2027-01", "2027-02"], "se4_only_months": []})
    jan = datetime(2027, 1, 15, tzinfo=es.STOCKHOLM)
    assert es.eligible_area({"country": "SE", "area": "SE1"}, jan, rule) == "SE1"
    assert es.estimate_kr(2.20, 9000, rule) == round((2.20 - 1.20) * 0.9 * 3000, 2)
    assert es.marginal_rate({"country": "SE", "area": "SE1"}, jan, 2.20, 3000, rule) == 0
    assert es.foregone_support_kr(100, 2950, 0.9, rule) == -45.0


@pytest.mark.parametrize("raw", [
    {"threshold_kr": -1, "cap_kwh": 5000, "months": ["2026-11"]},
    {"threshold_kr": 1.5, "cap_kwh": 0, "months": ["2026-11"]},
    {"threshold_kr": 1.5, "cap_kwh": 5000, "months": []},
    {"threshold_kr": 1.5, "cap_kwh": 5000, "months": ["2026-13"]},
    {"threshold_kr": 1.5, "cap_kwh": 5000, "months": ["nov"]},
    {"threshold_kr": True, "cap_kwh": 5000, "months": ["2026-11"]},
    {"threshold_kr": 1.5, "cap_kwh": 5000, "months": ["2026-11"], "okant": 1},
    "inte ett objekt",
])
def test_ogiltig_regel_avvisas_aldrig_tyst_fallback(raw):
    with pytest.raises(ValueError):
        es.validate_rule(raw)


def test_sparad_ogiltig_regel_hojer_i_stallet_for_default(monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: {"threshold_kr": -5})
    with pytest.raises(ValueError):
        es.active_rule()
    rule, err = es.rule_or_error()
    assert err and rule["threshold_kr"] == 1.50  # bara visningsvärde, räknas inte på
