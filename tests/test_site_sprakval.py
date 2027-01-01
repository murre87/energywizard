"""Automatiskt språkval på sajten (Emil 2026-12-23).

Roten (svenska startsidan) skickar besökare utan sparat val till
matchande språksida utifrån webbläsarens språk. Manuellt val i
språkmenyn sparas i localStorage och vinner alltid. Direktlänkar till
språksidor redirectas aldrig (data-auto finns bara på roten).
"""
import json
import shutil
import subprocess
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


def test_auto_only_on_root_and_manual_save_everywhere():
    root = (DOCS / "index.html").read_text(encoding="utf-8")
    # Synkront tidigt i head: ingen flash av fel språk.
    head = root.split("</head>")[0]
    assert '<script src="lang-choice.js?v=1" data-auto="1"></script>' in head
    for page in _public_html():
        html = page.read_text(encoding="utf-8")
        depth = len(page.relative_to(DOCS).parts) - 1
        src = "../" * depth + "lang-choice.js?v=1"
        assert f'<script src="{src}" defer></script>' in html, page
        if page != DOCS / "index.html":
            assert "data-auto" not in html, page  # direktlänk redirectas ej


def test_language_menus_cover_all_15():
    homes = [DOCS / "index.html"] + [DOCS / lang / "index.html"
                                     for lang in LANGS if lang != "sv"]
    for home in homes:
        html = home.read_text(encoding="utf-8")
        for lang in LANGS:
            if home == DOCS / "index.html" and lang == "sv":
                continue  # svenska menyn listar övriga språk
            href = f'href="{lang}/"' if home == DOCS / "index.html" \
                else f'href="../{lang}/"' if lang != "sv" else 'href="../"'
            assert href in html, (home, lang)


def test_pick_redirect_logic():
    node = shutil.which("node")
    assert node, "node krävs för att köra språkvalslogiken"
    cases = [
        # [sparat val, webbläsarspråk, förväntat redirectmål eller None]
        [None, ["en-US", "en"], "en"],
        [None, ["de-DE"], "de"],
        [None, ["sv-SE", "en"], None],          # svenska stannar
        [None, ["da-DK", "nb-NO"], None],       # okänt språk stannar
        [None, ["zh-TW"], "zh"],                # traditionell kinesiska
        [None, ["zh-CN"], "zh"],                # enda kinesiskan på sajten
        [None, ["iw-IL"], "he"],                # äldre hebreisk kod
        [None, ["fr-CA", "en"], "fr"],          # första matchen vinner
        ["fr", ["en-US"], "fr"],                # manuellt val vinner
        ["sv", ["en-US"], None],                # manuellt svenska vinner
        ["xx", ["de"], "de"],                   # ogiltigt sparat ignoreras
    ]
    script = (
        "const {pickRedirect} = require(process.argv[1]);"
        "const cases = JSON.parse(process.argv[2]);"
        "console.log(JSON.stringify(cases.map(c => pickRedirect(c[0], c[1]))));"
    )
    out = subprocess.run(
        [node, "-e", script, str(DOCS / "lang-choice.js"),
         json.dumps([[c[0], c[1]] for c in cases])],
        capture_output=True, text=True, timeout=30, check=True)
    got = json.loads(out.stdout)
    assert got == [c[2] for c in cases], list(zip(cases, got))
