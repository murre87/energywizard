"""Premiumkort Kombo A+B (Emil 2026-12-27): bevis + nedräkning.

A = besparingen störst bredvid priset (bara verklig siffra ur
besparingsdatan), B = ring/tidslinje nu -> notis+mejl 3 dagar innan ->
köp eller paus. Nedräkningen kommer bara från planerarens trial_until;
saknas den är fälten null och inget kort gissas fram. Admin/vip/beta
(entitled) ser aldrig säljkortet.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import planner_status

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


def _status(store):
    return planner_status.cloud_status(
        lambda key, default=None: store.get(key, default),
        environ={}, now=NOW)


def _house(**extra):
    return {"planner_token": "t", "planner_mode": "remote",
            "planner_status": "active", **extra}


def test_utan_trial_until_ar_falten_null():
    out = _status(_house())
    assert out["trial_until"] is None
    assert out["trial_days_left"] is None
    assert out["trial_state"] is None


def test_dag_ett_aktiv_nedrakning():
    out = _status(_house(planner_trial_until=(NOW + timedelta(days=30)).isoformat()))
    assert out["trial_state"] == "active" and out["trial_days_left"] == 30


def test_tre_dagar_kvar_ar_varning():
    out = _status(_house(planner_trial_until=(NOW + timedelta(days=3)).isoformat()))
    assert out["trial_state"] == "warn" and out["trial_days_left"] == 3


def test_upphort_ar_ended_noll_dagar():
    out = _status(_house(planner_trial_until=(NOW - timedelta(hours=1)).isoformat()))
    assert out["trial_state"] == "ended" and out["trial_days_left"] == 0


def test_epoch_fran_planeraren_accepteras():
    ts = int((NOW + timedelta(days=10)).timestamp())
    out = _status(_house(planner_trial_until=ts))
    assert out["trial_state"] == "active" and out["trial_days_left"] == 10


def test_ogiltigt_trial_until_blir_null_inte_gissning():
    out = _status(_house(planner_trial_until="snart"))
    assert out["trial_until"] is None and out["trial_state"] is None


def test_house_hash_till_stripe_client_reference_id():
    import hashlib
    # Registrerad hash vinner (exakt den planeraren känner huset på).
    out = _status(_house(planner_house_hash="aabbccdd11223344",
                         telemetry_id="f" * 32))
    assert out["house_hash"] == "aabbccdd11223344"
    # Utan registrerad hash: samma härledning som telemetrin.
    out = _status(_house(telemetry_id="f" * 32))
    assert out["house_hash"] == hashlib.sha256(("f" * 32).encode()).hexdigest()[:16]
    # Inget id alls: None, aldrig hash av "unknown" (delat spökhus).
    assert _status(_house())["house_hash"] is None
    # Trasig lagrad hash används inte; härledningen tar över.
    out = _status(_house(planner_house_hash="inte en hash!",
                         telemetry_id="f" * 32))
    assert out["house_hash"] == hashlib.sha256(("f" * 32).encode()).hexdigest()[:16]


def test_kortet_finns_i_app_och_wd_med_stripe_och_entitled_guard():
    for rel in ("webdashboard/static/app.js", "ewapp/static/app.js"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "premiumSalesHtml" in src, rel
        assert "buy.stripe.com/7sY7sL2Lt7MO25jc7x5c400" in src, rel
        assert "buy.stripe.com/6oU8wP85N2su25jb3t5c401" in src, rel
        # Båda knapparna bär husets id, annars låser betalningen inget hus.
        assert "client_reference_id=" in src, rel
        assert src.count("premiumStripeUrl(PREMIUM_STRIPE_") == 8  # säljkortet 4 + toppbannern 4 (EUR+SEK), rel
        # admin/vip/beta ser aldrig säljkortet, opt-out likaså
        assert "planner.entitled || planner.opt_out" in src, rel
        # bara verklig besparing: ärlig text utan siffra när data saknas
        assert "Din besparing räknas ur husets egna mätvärden" in src, rel


def test_mejl_steg_skugglage_och_daglig_paminnelse_i_bada():
    for rel in ("webdashboard/static/app.js", "ewapp/static/app.js"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        # mejl/konto-steget tydligt före trial-slut, samma konto båda
        assert "Mejl/konto krävs för att fortsätta med molnplaneringen" in src, rel
        assert "data-premium-email-btn" in src, rel
        assert "api/portal/register" in src, rel
        # utan mejl / utan betalning = auto skuggläge, lokal säkerhet kvar
        assert "Utan e-post går huset automatiskt över i skuggläge" in src, rel
        assert "Betalar du inte går huset automatiskt över i skuggläge" in src, rel
        # A+-tidslinjen (Emil 2026-12-30): sista steget är skuggläge,
        # mejlsteget ärligt om kravet efter provperioden.
        assert "krävs efter provperioden" in src, rel
        assert "Provperiod till" in src, rel
        # daglig vänlig påminnelse, en gång per dag, stängbar för dagen
        assert "premiumDailyReminderHtml" in src, rel
        assert "ew_premium_remind_dismissed" in src, rel
        assert "Stäng för idag" in src, rel
        assert "Vänlig påminnelse" in src, rel


def test_snitt_per_manad_storst_totalt_under():
    # Emil 2026-12-27: båda siffrorna, snitt/mån störst (mot 49 kr/mån).
    for rel in ("webdashboard/static/app.js", "ewapp/static/app.js"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "premiumSavedInner(savedKr, benefit)" in src, rel
        assert "steering_monthly_kr" in src and "steering_monthly_estimated_kr" in src, rel
        assert "snitt sparat per månad med smartstyrning" in src, rel
        assert "uppskattat snitt sparat per månad med smartstyrning" in src, rel
        assert "sparat hittills totalt" in src, rel
        assert "kr/mån" in src, rel
    # nya texter på alla språk (14 filer + svenska källan)
    import json
    for lang in ("en", "fr", "it", "he", "ja", "ro", "zh", "is", "id",
                 "ar", "vi", "de", "pt", "cs"):
        d = json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                       .read_text(encoding="utf-8"))
        for key in ("snitt sparat per månad med smartstyrning",
                    "uppskattat snitt sparat per månad med smartstyrning",
                    "sparat hittills totalt"):
            assert d.get(key), (lang, key)


def test_toppbanner_betalfönster_i_app_och_wd():
    # Hus utan e-post nås aldrig av mejlpåminnelsen och premiumkortet
    # går att gömma/flytta: i varningsfönstret (<=3 dagar, slut eller
    # payment_required) ligger en låst banner överst på Hem/Översikt
    # med e-postfält + betalknappar, stängbar för dagen, aldrig för
    # entitled/opt-out och aldrig under hela gratisperioden.
    for rel in ("webdashboard/static/app.js", "ewapp/static/app.js"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "function premiumTopReminderHtml(planner)" in src, rel
        assert "data-premium-top" in src, rel
        assert 'planner.trial_state === "warn"' in src, rel
        assert "premiumReminderDismissedToday()" in src, rel
    ew = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert 'premiumTopReminderHtml(PL && PL.planner_cloud)' in ew
    wd = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="premiumtopslot">${premiumTopReminderHtml(d.planner_cloud)}' in wd
