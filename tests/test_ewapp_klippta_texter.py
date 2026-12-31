"""Självkontrollen (nattlig, 393 px telefon) flaggade 2026-12-19–23 fem
texter som klippta i mobilappen: "Alla data" (Bil), "alla rum",
"Ställ in: klart kl…" och "Badtider (7)" (Hus) samt
"Effekttoppar denna månad" (Historik). Alla fem är .link-knappar och
texterna ryms gott och väl — detektorn mäter scrollWidth > clientWidth,
och .link::after (större tryckyta, #1042) stack ut 4 px i sidled på
varje sida, vilket blåser upp scrollWidth trots att inget klipps.

Tryckytan får därför bara växa på höjden, aldrig i sidled. Då förblir
detektorn strikt: äkta klippt text flaggas fortfarande.
"""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _css():
    return open(os.path.join(ROOT, "ewapp", "static", "style.css"),
                encoding="utf-8").read()


def test_link_tryckyta_vaxer_bara_pa_hojden():
    m = re.search(r"\.link::after\s*\{([^}]*)\}", _css())
    assert m, ".link::after saknas"
    inset = re.search(r"inset:\s*(-?\d+)(?:px)?\s+(-?\d+)(?:px)?", m.group(1))
    assert inset, ".link::after saknar inset"
    vertikal, horisontell = int(inset.group(1)), int(inset.group(2))
    assert vertikal < 0, "tryckytan ska fortfarande växa på höjden"
    assert horisontell == 0, (
        "tryckyta i sidled blåser upp scrollWidth och flaggas som "
        "klippt text av självkontrollen")


def test_de_fem_flaggade_ar_link_knappar():
    js = open(os.path.join(ROOT, "ewapp", "static", "app.js"),
              encoding="utf-8").read()
    # cardata=Alla data, rooms=alla rum, spaready=Ställ in: klart kl…,
    # spabath=Badtider (7), peaks=Effekttoppar denna månad
    for action in ("cardata", "rooms", "spaready", "spabath", "peaks"):
        assert re.search(
            rf'class="link" data-a="{action}"', js), action


def test_pnrow2_etikett_klipps_inte():
    """Självkontrollen 2026-12-31: Hem klippte "Värmepump" (83 px) i
    beslutskortets fasta 64 px-etikettkolumn; även Varmvatten (80),
    Wärmepumpe (96) och Varmadæla (77) klipptes, mätt i Chromium
    390 px och desktop. Kolumnen ska växa till innehållet med tak,
    och etiketten radbrytas hellre än klippas på alla språk.
    WD:s motsvarande rad (flow-why) ska kunna krympa/brytas lika."""
    css = _css()
    assert "grid-template-columns:64px 1fr" not in css
    assert "grid-template-columns:84px 1fr" not in css
    assert css.count(
        "grid-template-columns:minmax(64px,min(38%,150px)) 1fr") == 2
    assert ".pnrow2 .pnk { color:var(--mut); min-width:0; " \
        "overflow-wrap:anywhere; }" in css
    wd = open(os.path.join(ROOT, "webdashboard", "static", "app.js"),
              encoding="utf-8").read()
    assert 'style="min-width:0;overflow-wrap:anywhere"><b' in wd
