"""Sidmarginaler på hela sajten (Emil 2026-12-23): innehåll får aldrig gå
kant i kant, mobil eller desktop, någon sida eller något språk.

Omtag 2026-12-23 kväll: PR #1232 räckte inte. Rotorsaken var
specificitet: "body.site section { padding:0 }" (0,1,2) slog ut de
inline-reglerna ".a17sec"/".qsec" (0,1,0) i startsidorna, så
sektionerna under hero gick kant i kant trots --gut. Det förra testet
mätte bara CSS-variabeln och missade det. Testerna här vaktar därför
per sektion: varje sektionsklass på startsidorna ska ha en regel med
minst samma specificitet som den generella section-regeln, med
var(--gut) i sidled.

Startsidor/nyheter: --gut i site.css. Kunskapsbank: .wrap i style.css.
Homey-sidorna har inline-CSS per sida och vaktas var för sig.
CSS-länkarna versionsätts (?v=3) mot browser-cache; bumpa vid CSS-ändring.
"""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
LANGS = ["sv", "en", "fr", "it", "he", "ja", "ro", "zh", "is", "id",
         "ar", "vi", "de", "pt", "cs"]


def _public_html():
    # Googles verifieringsfil (docs/google<hash>.html) är ingen sida:
    # den ska innehålla exakt en verifieringsrad och inget annat.
    return [p for p in sorted(DOCS.rglob("*.html"))
            if p != DOCS / "facebook" / "index.html"
            and not (p.parent == DOCS and p.name.startswith("google")
                     and p.suffix == ".html")]


def _homes():
    return [DOCS / "index.html"] + [DOCS / lang / "index.html"
                                    for lang in LANGS if lang != "sv"]


def test_gutter_tokens():
    site = (DOCS / "site.css").read_text(encoding="utf-8")
    assert "--gut:clamp(24px,7vw,72px);" in site
    assert "padding:6px var(--gut);" in site  # headern följer samma marginal
    # Kortrubriker (legend) inuti kortet, aldrig pa kantlinjen.
    assert "body.site .compose-q legend { float:left; width:100%;" in site
    style = (DOCS / "style.css").read_text(encoding="utf-8")
    assert ".wrap { max-width:880px; margin:0 auto; " \
           "padding:0 clamp(24px,7vw,48px); }" in style


def test_section_classes_beat_generic_section_rule():
    """Varje <section class=...> på startsidorna ska ha sidmarginal som
    inte kan slås ut av "body.site section { padding:0 }"."""
    site = (DOCS / "site.css").read_text(encoding="utf-8")
    generic = site.index("body.site section { border-top:0; padding:0; }")
    # a17sec/qsec: explicita regler med högre specificitet, efter generella.
    for cls, rule in [
        ("a17sec", "body.site section.a17sec { max-width:var(--max); "
                   "margin:0 auto; padding:48px var(--gut) 8px;"),
        ("qsec", "body.site section.qsec { overflow:hidden; "
                 "padding:40px 0 8px; }"),
        ("qsec-kicker", "body.site section.qsec .kicker { "
                        "max-width:var(--max); margin:0 auto; "
                        "padding:0 var(--gut);"),
    ]:
        assert rule in site, cls
        assert site.index(rule) > generic, cls
    # Inga nya sektionsklasser utan vakt: kända klasser är a17hero
    # (inre .hero-in har var(--gut)), qsec och a17sec.
    known = {"a17hero", "qsec", "a17sec"}
    for home in _homes():
        html = home.read_text(encoding="utf-8")
        for cls in re.findall(r'<section class="([^"]+)"', html):
            assert cls in known, (home, cls)
        assert html.count('<section class="a17sec">') == 3, home
        assert '<section class="qsec" id="citat">' in html, home
        # Hero-innehållet har gutter i inline-CSS med högre specificitet.
        assert ".a17hero .hero-in{max-width:var(--max);margin:0 auto;" \
               "padding:56px var(--gut) 48px;" in html, home


def test_no_sideways_scroll_helpers():
    site = (DOCS / "site.css").read_text(encoding="utf-8")
    # Långa kodsträngar och månadstabellen på mobil/RTL.
    assert "body.site code { overflow-wrap:anywhere; }" in site
    assert "body.site .monthtable { font-size:12px; table-layout:fixed;" in site
    assert '[dir="rtl"] code { direction:ltr; unicode-bidi:isolate; }' in site
    # Homey-tabellen: krymp på mobil, aldrig sidscroll.
    for page in _public_html():
        html = page.read_text(encoding="utf-8")
        if "min-width:760px" in html:
            assert "@media(max-width:640px){table{min-width:0;width:100%;" \
                   "table-layout:fixed;font-size:11.5px}" in html, page
            assert ".tbl{overflow-x:hidden}" in html, page


def test_all_public_pages_have_side_margins():
    pages = _public_html()
    assert len(pages) >= 80
    for page in pages:
        html = page.read_text(encoding="utf-8")
        if ".wrap{max-width:1000px" in html:  # Homey, inline-CSS
            assert "padding:24px clamp(24px,7vw,56px) 64px" in html, page
        else:  # gemensam CSS, versionsatt mot cache
            assert 'style.css?v=3"' in html, page
            if 'class="site"' in html:
                assert 'site.css?v=3"' in html, page
