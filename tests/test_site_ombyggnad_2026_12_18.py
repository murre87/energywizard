"""Publika sajten ombyggd 2026-12-18 (#958-uppföljning).

Vaktar att plug-and-play (Sök i mitt hem/autodetect), premiumtabellen
(grunden vs premium, aldrig stympad grund) och den kompletta, ärligt
märkta stödlistan finns på både svenska och engelska sidan, och att
overifierad hårdvara aldrig påstås vara verifierad.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def _read(name):
    return (DOCS / name).read_text(encoding="utf-8")


def test_plug_and_play_hogt_upp_bada_sprak():
    sv, en = _read("index.html"), _read("en/index.html")
    for text, needle in ((sv, "Sök i mitt hem"), (en, "Search my home")):
        assert 'id="plugandplay"' in text
        assert needle in text
        # plug-and-play före funktionsraderna och utrustningslistan
        assert text.index('id="plugandplay"') < text.index('id="funktioner"')
        assert text.index('id="plugandplay"') < text.index('id="utrustning"')
    for needle in ("103 drivrutiner provas läsande", "Verifiering före skarp styrning",
                   "Skuggrapport efter 14 dagar", "Aldrig dubbel styrning"):
        assert needle in sv, needle
    for needle in ("102 drivers probed read-only", "Verification before sharp control",
                   "Shadow report after 14 days", "Never double control"):
        assert needle in en, needle


def test_premiumtabell_grunden_aldrig_stympad():
    sv, en = _read("index.html"), _read("en/index.html")
    assert 'id="premium"' in sv and 'id="premium"' in en
    assert "Grunden räcker för att styra. Premium planerar smartare." in sv
    assert "The base is enough to control. Premium plans smarter." in en
    assert "Gratis för alltid (AGPL)" in sv
    assert "Free forever (AGPL)" in en
    # Premiumvillkor 2026-12-27: minst 30 dagar gratis, sedan 49 kr/mån.
    assert "30 dagar gratis" in sv.lower() and "30 days free" in en.lower()
    assert "gratis i beta" not in sv.lower() and "free in beta" not in en.lower()
    # Grid Rewards: lämnas ifred utan premium, opt-in med premium
    assert "Lämnas ifred, utom säkringsskydd" in sv
    assert "Left alone, except fuse protection" in en
    assert "opt-in" in sv and "opt-in" in en
    # säkerhetsspärrar alltid lokala
    assert "Säkerhetsspärrarna är alltid lokala" in sv
    assert "Safety guards are always local" in en
    # tabell-CSS finns och mobilen scrollar inte i sidled
    assert ".premium-table" in _read("site.css")


def test_stodlista_komplett_och_arligt_markt():
    # Stödlistan är sedan steg 4 genererad ur registren
    # (docs/data/driver-catalog.json via driver-catalog.js), inte
    # handskrivna chips i HTML som ruttnar och överdriver.
    import json
    sv, en = _read("index.html"), _read("en/index.html")
    assert "driver-catalog.js" in sv and "driver-catalog.js" in en
    assert 'class="eq-chip' not in sv and 'class="eq-chip' not in en
    catalog = json.loads(_read("data/driver-catalog.json"))
    blob = json.dumps(catalog, ensure_ascii=False)
    for brand in ("Zaptec", "Polestar", "Zeekr", "Qvantum", "Sigrin",
                  "F370", "Homey", "Broadlink"):
        assert brand in blob, brand
    assert "Grid Rewards" in sv and "Grid Rewards" in en
    # overifierat sägs rakt ut, skuggläge först (katalogtexterna)
    js = _read("driver-catalog.js")
    assert "ej hårdvaruprovad" in js and "not hardware-proven" in js
    assert "skuggläge först" in js and "shadow mode first" in js
    # lampor finns men påstås aldrig prisstyrda
    assert "ej prisstyrda" in blob
    # Ferroamp: simulatorprovad egen drivrutin, aldrig provad skarp
    ferro = [e for e in catalog["entries"]
             if e["brand"] == "Ferroamp" and e["source"] == "brand"]
    assert ferro and all(e["proof"] != "ew_hardware" for e in ferro)
    assert any(e["proof"] == "simulator" for e in ferro)


def test_klarsprak_inte_mpc_forst():
    sv, en = _read("index.html"), _read("en/index.html")
    # hero leder med klarspråk, inte MPC
    # A17-heron (Emils val 2026-12-22) leder med klarspråk, inte MPC
    hero_sv = sv[sv.index('class="a17hero"'):sv.index('id="citat"')]
    hero_en = en[en.index('class="a17hero"'):en.index('id="citat"')]
    assert "MPC" not in hero_sv and "MPC" not in hero_en
    assert "Elpriset styr." in hero_sv and "Du slipper." in hero_sv
    assert "electricity price" in hero_en.lower()


def test_engelska_sidan_anvander_engelska_bilder():
    """Engelska sajten ska visa engelska skärmdumpar (docs/skarmdumpar/en/),
    svenska sidan de svenska — aldrig tvärtom."""
    import re

    sv, en = _read("index.html"), _read("en/index.html")
    en_refs = re.findall(r'src="(\.\./skarmdumpar/en/[^"]+\.png)"', en)
    assert len(en_refs) >= 6, en_refs  # hero är HTML-telefoner med engelsk text sedan 2026-12-23
    for ref in en_refs:
        assert (DOCS / "en" / ref).resolve().is_file(), ref
    # ingen svensk bild kvar på engelska sidan
    assert not re.search(r'src="\.\./skarmdumpar/(?!en/)[^"]+\.png"', en)
    # svenska sidan pekar inte på engelska bilder
    assert "skarmdumpar/en/" not in sv
    assert re.search(r'src="skarmdumpar/[^"]+\.png"', sv)


def test_a17_heron_visar_oversikt_pa_ratt_sprak():
    """Hero B (Emils val 2026-12-23): iPhone-telefoner i HTML med
    telefontexterna översatta per språk, ingen svensk bild på andra språk."""
    sv, en = _read("index.html"), _read("en/index.html")
    for text, marker in ((sv, "Översikt"), (en, "Overview")):
        hero = text[text.index('class="a17hero"'):text.index('id="citat"')]
        assert 'class="ewphones"' in hero and marker in hero
        assert 'src="hero-hembatteri.webp"' not in hero
    # citatbandet inom innehållsbredden
    assert ".qmarquee{width:min(calc(100% - 2*var(--gut))" in sv
    for lang, marker in (("fr", "Aperçu"), ("he", "סקירה"), ("ar", "نظرة عامة"),
                         ("ja", "概要"), ("cs", "Přehled"), ("de", "Übersicht"),
                         ("zh", "總覽")):
        text = _read(f"{lang}/index.html")
        hero = text[text.index('class="a17hero"'):text.index('id="citat"')]
        assert 'class="ewphones"' in hero and marker in hero, lang
        assert "skarmdumpar/en/" not in hero, lang
