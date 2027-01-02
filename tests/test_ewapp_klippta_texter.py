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
    return open(os.path.join(ROOT, "ewapp", "static", "stram.css"),
                encoding="utf-8").read()


def test_link_tryckyta_vaxer_bara_pa_hojden():
    # Stram: .link har 44 px tryckhöjd och ingen ::after som sticker ut i sidled.
    css = _css()
    assert ".link::after" not in css
    m = re.search(r"\.link, \.rbtn \{([^}]*)\}", css)
    assert m and "min-height:44px" in m.group(1)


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
    assert "grid-template-columns:minmax(64px,min(38%,150px)) 1fr" in css
    assert ".pnrow2 .pnk { color:var(--mut); min-width:0; overflow-wrap:anywhere; }" in css
    wd = open(os.path.join(ROOT, "webdashboard", "static", "app.js"),
              encoding="utf-8").read()
    assert 'style="min-width:0;overflow-wrap:anywhere"><b' in wd


def test_installningspanelen_blaser_inte_upp_bredden():
    """Emils skärmbild 2026-12-31: Inställningar → Appen visade
    Mjuk/Huvudbil/Glasdesign högerställda och två tomma knappar, och
    språkvalet klipptes av bottenmenyn. Rotorsak mätt i Chromium
    390 px: flikradens min-bredd (1133 px) blåste upp panelens
    gridkolumn, så varje .seg-knapp blev 370-1126 px bred med texten
    centrerad utanför skärmen. Panelkolumnen ska vara låst till
    panelens bredd, språkvalet radbrytas och native-panelen ha
    bottenluft över bottenmenyn."""
    css = _css()
    # Stram-panelen: full bredd, aldrig sidscroll, bottenluft med safe-area.
    assert ".panel { width:100%;" in css
    assert "overflow-x:hidden" in css
    assert "env(safe-area-inset-bottom)" in css
    js = open(os.path.join(ROOT, "ewapp", "static", "app.js"),
              encoding="utf-8").read()
    assert 'class="seg langseg" data-noi18n' in js


def test_versionsrad_synlig_och_tryckbar_app_och_wd():
    """Emil 2026-12-31 (WD Översikt): det ska framgå vilken version man
    kör och vilken som är senaste, och man ska kunna trycka för att
    uppdatera. Förr syntes version bara i Inställningar (app) resp.
    som banner när huset låg >2 versioner efter och inte avfärdat (WD).
    Nu: versionsrad alltid i appens huvud + Inställningar och på WD:s
    Översikt, tryckbar med provkörning/rollback när nyare finns.
    Emil 2027-01-01: diskret i headern (vX ✓ / ⬆ vX → vY), stora
    Översikt-kortet bara när nyare version väntar."""
    js = open(os.path.join(ROOT, "ewapp", "static", "app.js"),
              encoding="utf-8").read()
    assert "function verText()" in js
    assert "<span>Du kör</span> v${esc(shown)}" in js
    assert "<span>senaste</span> v${esc(u.latest)}" in js
    assert 'data-a="update"' in js and "tryck för att uppdatera" in js
    wd = open(os.path.join(ROOT, "webdashboard", "static", "app.js"),
              encoding="utf-8").read()
    assert "const verRow =" in wd and "<span>senaste</span>" in wd
    assert "Versionsraden bor diskret i headern" in wd
    assert 'badge.textContent = (status === "update_available" ? "⬆ v" : "v")' in wd
    assert 'id="updnow"' in wd and "api/update-trial-start" in wd
    # nya texter i alla 14 kataloger (sv är källspråk, 15 totalt)
    import glob
    import json
    for f in glob.glob(os.path.join(ROOT, "smartbox", "i18n", "*.json")):
        if f.endswith("languages.json"):
            continue
        d = json.load(open(f, encoding="utf-8"))
        assert d.get("senaste"), f
        assert d.get("tryck för att uppdatera"), f
