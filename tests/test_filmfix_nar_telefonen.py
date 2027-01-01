"""Emils v1.1037-skärmbilder 2027-01-01: filmfixen (#1420) nådde inte
telefonen - containrarna körde bilden från före mergen. Dessutom hade
två av fixarna inte räckt ens deployade:

1. MCP-adressen https://ewapp:8502/mcp: mobilproxyn (/wd/mobile, vägen
   Android-appen använder) tappade Host. Nu skickas publik värd vidare.
2. Ladda nu helblå utan kabel: nocable-regeln förlorade specificiteten
   mot mjuktemats .big-regel (html:not x3). Regeln måste vinna i alla teman.
3. Död yta under Nissan Leaf-kortet på Bil: flex-grow på alla kort
   sträckte kompaktkortet. Bara Hem delar höjd; på Bil växer hero.
"""
from pathlib import Path

import mobile_proxy as mp

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "ewapp/static/style.css").read_text()


def test_mobilproxyn_skickar_publik_vard_till_ewapp():
    h = mp.upstream_headers(
        {"host": "energywizzard.profitalgos.com",
         "x-forwarded-host": "energywizzard.profitalgos.com",
         "x-forwarded-proto": "https"},
        "owner", "owner", b"hemlighet", proto="https")
    assert h["x-forwarded-host"] == "energywizzard.profitalgos.com"
    assert h["x-forwarded-proto"] == "https"


def test_nocable_vinner_over_mjuktemats_big_regel():
    # Mjuktemats regel har specificitet html + 3x:not + .big.
    assert "html:not([data-classic]):not([data-flat]):not([data-glass]) .big { background:var(--acc)" in CSS
    # Nocable måste finnas med minst samma specificitet, efter temareglerna.
    nocable = "html:not([data-classic]):not([data-flat]):not([data-glass]) .big.nocable"
    assert nocable in CSS
    assert CSS.rindex(nocable) > CSS.index("html:not([data-classic]):not([data-flat]):not([data-glass]) .big {")


def test_dod_yta_inga_kort_stracks():
    # v1.1039 (Emils skärmbild): flex:1 på alla Hem-kort sträckte varje
    # kort och tomrummet hamnade inuti korten, under flödesbilden.
    # Skärmtest 412x915 reproducerade det. Inga kort sträcks längre;
    # överskottshöjd blir gap före Anpassa-raden, aldrig inuti ett kort.
    assert ".page.tscroll > .card, .page.tscroll > .grid2 { flex:1 0 auto; }" not in CSS
    assert ".page[data-p=\"hem\"].tscroll > .card" not in CSS
    assert ".page.tscroll > .cardeditrow { margin-top:auto; }" in CSS
    assert ".page.tscroll > .hero { flex:1 0 auto; }" not in CSS


def test_ai_steg_per_ai_med_kopiering():
    # Emil 2027-01-01: allmänna AI-instruktioner var obegripliga. Varje
    # AI har egen knapp med exakta steg; adressen kopieras med knapp.
    js = (ROOT / "smartbox/static/ai_assistant.js").read_text()
    for ai in ("Muse", "ChatGPT", "Gemini", "Claude", "Cursor"):
        assert f'"{ai}"' in js, ai
    assert "data-ai-guide" in js and "data-ai-steps" in js
    assert "data-ai-copy" in js
    assert "Så kopplar du:" not in js


def test_dod_yta_native_nav_dubbelraknas_inte():
    # v1.1040 (Emils skärmbild): död yta kvar under flödeskortet, kortet
    # klippt mot bottenmenyn. Rotorsak: #app reserverade 96px + safe-area
    # för native-menyn, men menyn ligger UNDER webbvyn i Android-layouten,
    # så reservationen dubbelräknade den. Skärmtest 412x716 med
    # data-native-nav reproducerade det döda bandet.
    assert "html[data-native-nav] #app { padding-bottom:8px; }" in CSS
    assert "html[data-native-nav] #app { padding-bottom:calc(96px" not in CSS
