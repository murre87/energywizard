"""Chattwidgeten ska finnas på alla publika sajtsidor, alla 15 språk.

Widgeten (docs/chat-widget.js) pratar med bot-backenden på nucen; ingen
nyckel i webbläsaren. Sökvägen ska vara relativ så den fungerar på
GitHub Pages projektpath (/energywizard/) från alla språksubmappar.
"""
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


def test_widget_file_exists_and_points_at_backend():
    js = (DOCS / "chat-widget.js").read_text(encoding="utf-8")
    assert "https://murrehtpc.axfors.se/ew-bot/chat" in js
    # Tangentbord på mobil får inte täcka inmatningsfältet.
    assert "visualViewport" in js
    # Bakåtknappen på telefonen stänger chatten, inte sidan.
    assert "pushState" in js and "popstate" in js
    for lang in LANGS:
        assert f"{lang}:" in js or f'"{lang}"' in js or f"T.{lang}" in js, lang


def test_all_public_pages_load_widget_with_relative_path():
    pages = _public_html()
    assert len(pages) >= 80
    for page in pages:
        depth = len(page.relative_to(DOCS).parts) - 1
        # Versionsparameter mot browser-cache: bumpa vid widgetändring.
        src = "../" * depth + "chat-widget.js?v=3"
        html = page.read_text(encoding="utf-8")
        assert f'<script src="{src}" defer></script>' in html, page


def test_homepages_all_15_languages():
    homes = [DOCS / "index.html"] + [DOCS / lang / "index.html"
                                     for lang in LANGS if lang != "sv"]
    assert len(homes) == 15
    for home in homes:
        assert home.exists(), home
        assert "chat-widget.js" in home.read_text(encoding="utf-8"), home
