"""Sidmarginaler på hela sajten (Emil 2026-12-23): innehåll får aldrig gå
kant i kant, mobil eller desktop, någon sida eller något språk.

Startsidor/nyheter: --gut i site.css. Kunskapsbank: .wrap i style.css.
Homey-sidorna har inline-CSS per sida och vaktas var för sig.
CSS-länkarna versionsätts (?v=2) mot browser-cache; bumpa vid CSS-ändring.
"""
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"


def _public_html():
    return [p for p in sorted(DOCS.rglob("*.html"))
            if p != DOCS / "facebook" / "index.html"]


def test_gutter_tokens():
    site = (DOCS / "site.css").read_text(encoding="utf-8")
    assert "--gut:clamp(24px,7vw,72px);" in site
    assert "padding:6px var(--gut);" in site  # headern följer samma marginal
    # Kortrubriker (legend) inuti kortet, aldrig pa kantlinjen.
    assert "body.site .compose-q legend { float:left; width:100%;" in site
    style = (DOCS / "style.css").read_text(encoding="utf-8")
    assert ".wrap { max-width:880px; margin:0 auto; " \
           "padding:0 clamp(24px,7vw,48px); }" in style


def test_all_public_pages_have_side_margins():
    pages = _public_html()
    assert len(pages) >= 80
    for page in pages:
        html = page.read_text(encoding="utf-8")
        if ".wrap{max-width:1000px" in html:  # Homey, inline-CSS
            assert "padding:24px clamp(24px,7vw,56px) 64px" in html, page
        else:  # gemensam CSS, versionsatt mot cache
            assert 'style.css?v=2"' in html, page
            if 'class="site"' in html:
                assert 'site.css?v=2"' in html, page
