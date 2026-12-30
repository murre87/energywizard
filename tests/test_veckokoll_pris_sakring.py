"""Veckokoll 2026-12-30 punkterna 1+2 (Emil: "Bygg 1-7").

1. Pristillägg obekräftat i 200/274 aktiva hus: obekräftat får inte
   tyst räknas som valt. Bekräftelsekort med faktiskt värde vid
   första plan (Översikt, samma kort som säkringen, ett tryck) och
   planen märks ärligt. Rotorsaken stoppas vid källan: formulärets
   förifyllda standardvärde kopieras inte in som explicit val.
2. Säkring obekräftad 171 hus, 94 på 25 A: bekräftelse i samma kort,
   annars konservativt tak 16 A i motor + planerare så ett
   obekräftat 25 A aldrig ger farlig plan. Guiden skriver inte
   längre platshållaren 25 A in i house_config.yaml.
"""
import importlib.util
import os
import sys
from pathlib import Path

import yaml

import confirm_defaults as cd
import onboarding_status
import price_contract

ROOT = Path(__file__).resolve().parent.parent

SE_COST = {"country": "SE", "buy_extra": 0.62675,
           "sell_extra": 0.02125, "sell_extra_base": 0.02125,
           "sell_extra_schedule": []}
FULL_CFG = {"power_meter": {"driver": "tibber_pulse"},
            "heat_pump": {"enabled": True, "driver": "nibe"},
            "indoor": {"entity": "sensor.inne"},
            "_fuse_in_file": True, "fuse": {"main_fuse_a": 20}}


def _wd():
    mod = sys.modules.get("webdashboard_app")
    if mod is None:
        cwd = os.getcwd()
        os.chdir(ROOT / "webdashboard")
        try:
            spec = importlib.util.spec_from_file_location(
                "webdashboard_app", ROOT / "webdashboard" / "app.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules["webdashboard_app"] = mod
            spec.loader.exec_module(mod)
        finally:
            os.chdir(cwd)
    return mod


# ---- Punkt 2: säkringstaket ----

def test_obekraftad_25a_klams_till_16a():
    assert cd.effective_fuse_a(25, chosen=False) == 16.0
    assert cd.effective_fuse_a(32, chosen=False) == 16.0
    assert cd.effective_fuse_a(16, chosen=False) == 16.0
    # Mindre inskrivet värde höjs aldrig av taket.
    assert cd.effective_fuse_a(10, chosen=False) == 10.0


def test_vald_sakring_rors_aldrig():
    assert cd.effective_fuse_a(25, chosen=True) == 25.0
    assert cd.effective_fuse_a(20, chosen=True) == 20.0
    assert cd.effective_fuse_a(63, chosen=True) == 63.0


def test_ogiltig_sakring_blir_taket_aldrig_25():
    for bad in (None, "", "abc", 0, -5, 9999):
        assert cd.effective_fuse_a(bad, chosen=False) == 16.0
        assert cd.effective_fuse_a(bad, chosen=True) == 16.0


def test_fuse_chosen_kraver_aktivt_val():
    assert cd.fuse_chosen({"_fuse_in_file": True}, {}) is True
    assert cd.fuse_chosen({}, {"fuse_choice": {"a": 20}}) is True
    assert cd.fuse_chosen({}, {}) is False
    assert cd.fuse_chosen({"fuse": {"main_fuse_a": 25}}, {}) is False
    assert cd.fuse_chosen(None, None) is False


def test_guiden_skriver_aldrig_platshallaren_25a():
    text = _wd()._build_house_config_yaml({})
    cfg = yaml.safe_load(text) or {}
    # Ingen säkring i genererad config = obekräftad, kortet frågar.
    assert not (cfg.get("fuse") or {}).get("main_fuse_a")
    assert "main_fuse_a: 25" not in text


def test_motorn_klammer_bade_skydd_och_laddplan():
    main = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    # Säkringsskyddets gräns (_fuse_cfg) och EV-laddplanens cfg.
    assert main.count("confirm_defaults.effective_fuse_a") >= 2
    assert "'max_fuse_a': _fuse_cfg[\"fuse_a\"]" in main
    # Planeraren får bekräftelsestatus på tråden.
    assert '"price_extra_confirmed"' in main
    assert '"fuse_confirmed"' in main
    # Ärlig märkning i beslutsloggen, utan dubbletter.
    assert "confirm_defaults.FUSE_CAP_LOG not in" in main
    assert "confirm_defaults.PRICE_UNCONFIRMED_LOG not in" in main


# ---- Punkt 1: pristillägget ----

def test_svenskt_standardvarde_ar_obekraftat():
    assert cd.price_unconfirmed({}, SE_COST) is True
    # Inskrivet exakt standardvärde (kopierat) är också obekräftat.
    assert cd.price_unconfirmed(
        {"price_buy_extra": 0.62675, "price_sell_extra": 0.02125},
        SE_COST) is True
    # Inskrivet eget värde utan bekräftelse är obekräftat.
    cost = {**SE_COST, "buy_extra": 0.55}
    assert cd.price_unconfirmed({"price_buy_extra": 0.55}, cost) is True


def test_bekraftat_avtal_jagas_aldrig():
    record = price_contract.confirm_record(SE_COST, "2026-12-30")
    assert cd.price_unconfirmed(
        {"price_contract_confirmed": record}, SE_COST) is False
    # Ändras värdet efter bekräftelsen faller den för det fältet.
    cost = {**SE_COST, "buy_extra": 0.70}
    assert cd.price_unconfirmed(
        {"price_contract_confirmed": record}, cost) is True


def test_utanfor_sverige_ar_noll_ett_aktivt_lage():
    cost = {"country": "NL", "buy_extra": 0.0, "sell_extra": 0.0,
            "sell_extra_base": 0.0, "sell_extra_schedule": []}
    assert cd.price_unconfirmed({}, cost) is False
    # Men inskrivna obekräftade värden visas även där.
    cost2 = {**cost, "buy_extra": 0.18}
    assert cd.price_unconfirmed({"price_buy_extra": 0.18}, cost2) is True


def test_standardvarde_kopieras_inte_in_vid_sparande():
    upd = {"price_buy_extra": 0.62675, "price_sell_extra": 0.02125,
           "price_area": "SE3"}
    out = cd.strip_copied_standard(upd, 0.62675, 0.02125)
    assert out["price_buy_extra"] is None
    assert out["price_sell_extra"] is None
    assert out["price_area"] == "SE3"
    # Eget värde rörs aldrig.
    out = cd.strip_copied_standard({"price_buy_extra": 0.55}, 0.62675, 0.02125)
    assert out["price_buy_extra"] == 0.55
    # Datumstyrd nätnytta: basvärdet är ägarens, rörs inte.
    out = cd.strip_copied_standard({"price_sell_extra": 0.02125},
                                   0.62675, 0.02125, has_sell_schedule=True)
    assert out["price_sell_extra"] == 0.02125
    # Miljövariabel-styrt hus: värdet kan komma från miljön.
    out = cd.strip_copied_standard({"price_buy_extra": 0.62675},
                                   0.62675, 0.02125, buy_env_set=True)
    assert out["price_buy_extra"] == 0.62675


def test_prissparande_anvander_rotfixen():
    wd = (ROOT / "webdashboard" / "app.py").read_text(encoding="utf-8")
    assert "confirm_defaults.strip_copied_standard" in wd


# ---- Samma kort på Översikt ----

def test_prisrad_i_samma_kort_icke_blockerande():
    rows = onboarding_status.missing(FULL_CFG, {}, has_indoor=True,
                                     cost=SE_COST)
    pris = [r for r in rows if r["id"] == "prisavtal"]
    assert pris and pris[0]["blocking"] is False
    # Bekräftat avtal: ingen rad. Utan prisdata: ingen rad (okänt
    # jagas aldrig), så auto-skarp/påminnelse påverkas inte.
    record = price_contract.confirm_record(SE_COST, "2026-12-30")
    rows = onboarding_status.missing(
        FULL_CFG, {"price_contract_confirmed": record},
        has_indoor=True, cost=SE_COST)
    assert "prisavtal" not in [r["id"] for r in rows]
    rows = onboarding_status.missing(FULL_CFG, {}, has_indoor=True)
    assert "prisavtal" not in [r["id"] for r in rows]


def test_sakring_och_pris_i_samma_kort_ordning():
    cfg = {k: v for k, v in FULL_CFG.items() if k != "_fuse_in_file"}
    rows = onboarding_status.missing(cfg, {}, has_indoor=True, cost=SE_COST)
    ids = [r["id"] for r in rows]
    assert ids.index("sakring") < ids.index("prisavtal")
    sakring = [r for r in rows if r["id"] == "sakring"][0]
    assert sakring["blocking"] is True


def test_kortet_visar_faktiskt_varde_och_ett_tryck():
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(
        encoding="utf-8")
    assert "prisavtal" in js
    assert "onboarding-price-confirm" in js
    assert 'postJSON("api/price-contract/confirm", {})' in js
    assert "m.price.buy_extra" in js
    # Säkringsraden säger taket rakt ut.
    assert "Planen räknar med högst 16 A tills huvudsäkringen är vald." in js
    ewapp = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'prisavtal: "Obekräftade pristillägg"' in ewapp


def test_loggraderna_finns_pa_alla_sprak():
    import json
    for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh",
                 "is", "de", "ar", "id", "vi", "pt"):
        d = json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                       .read_text(encoding="utf-8"))
        assert cd.FUSE_CAP_LOG in d, lang
        assert cd.PRICE_UNCONFIRMED_LOG in d, lang
