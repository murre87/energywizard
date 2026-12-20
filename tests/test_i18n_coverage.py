"""Alla synliga svenska texter i appen, webben och de delade skripten ska finnas på alla publicerade språk
(sv, en, cs, fr, it, he, ja, ro, zh, is, de, ar, id, vi, pt — Emil 2026-12-20).
Söker igenom källkoden (text mellan taggar, strängar och mallar) efter svensk text och kör den genom översättningen.
Fallerar när en ny text saknar översättning - så att ingen ändring kan mergas utan den (Emil 2026-11-14)."""
import os
import ast
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import i18n_py

FILES = [os.path.join(ROOT, app, "static", f) for app in ("ewapp", "webdashboard")
         for f in sorted(os.listdir(os.path.join(ROOT, app, "static"))) if f.endswith(".js") and f != "sw.js"] + \
    [os.path.join(ROOT, "smartbox", "static", f) for f in sorted(os.listdir(os.path.join(ROOT, "smartbox", "static"))) if f.endswith(".js")]
FILES += [os.path.join(ROOT, app, 'static', f) for app in ('ewapp', 'webdashboard')
          for f in sorted(os.listdir(os.path.join(ROOT, app, 'static'))) if f.endswith('.html')]
SV_HINT = re.compile(r"[åäöÅÄÖ]|\b(och|inte|för|att|är|på|till|med|eller|när|kvar|idag|imorgon|ingen|laddar|laddat|veckan|månad|dygn|"
                     r"timmar|minuter|sparat|billig|dyr|elpris|bilen|huset|pumpen|planen|visa|stäng|spara|avbryt|välj|ladda|sol|nät|inne|"
                     r"ute|mål|läge|klar|borta|hemma|vilar|går|köper|säljer|totalt|senast|nästa|förra|alla|inga|okänd|saknas)\b", re.I)
SKIP = re.compile(r"[{}();=<>]|=>|\.\w+\(|^[a-z_]+$|^[a-z]+[A-Z]|https?:|/api/|#[0-9a-f]{3}|\bvar\(|px\b|rem\b")


def visible_texts(src):
    found = set()
    for rx in (r">([^<>${}`]{2,200})<", r"""["']([A-ZÅÄÖa-zåäö][^"'\\\n]{1,150})["']""", r"`([^`$]{2,200})`"):
        found.update(m.group(1) for m in re.finditer(rx, src))
    for s in found:
        t = re.sub(r"\s+", " ", s).strip()
        if len(t) >= 3 and re.search(r"[A-Za-zÅÄÖåäö]{3}", t) and not SKIP.search(t) and SV_HINT.search(t):
            yield t, s.strip()


def _translated(t, lang, raw=None):
    d = i18n_py._dict(lang)
    if t in d or (raw and raw in d) or re.sub(r"\d+(?:[.,]\d+)?", "#", t) in d:
        return True                       # finns i katalogen (även om översättningen råkar vara likadan, t.ex. "öre")
    return i18n_py.tr(t, lang) != t


def test_alla_synliga_texter_är_översatta():
    missing = {}
    for f in FILES:
        src = open(f, encoding="utf-8").read()
        for t, raw in visible_texts(src):
            for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh", "is", "de", "ar", "id", "vi", "pt"):
                if not _translated(t, lang, raw):
                    missing.setdefault(f"{lang}: {t}", os.path.relpath(f, ROOT))
    assert not missing, "Saknar översättning:\n" + "\n".join(f"  {k}   ({v})" for k, v in sorted(missing.items()))


def test_avslutande_parentes_följer_med():
    """"Gråzon (1.39 kr)." tappade sin parentes vid uppslaget och stod kvar på svenska (i18n_py och i18n.js)."""
    assert i18n_py.tr("Gråzon (1.39 kr). Ligger kvar i läge 'EXPENSIVE'.", "en").startswith("Grey zone (1.39 kr).")
    js = open(os.path.join(ROOT, "smartbox", "i18n", "i18n.js"), encoding="utf-8").read()
    assert "en avslutande parentes som hör till texten" in js


def test_api_display_fields_are_translated():
    """Backend UI/error/discovery text must not bypass the frontend source scan."""
    fields = {'label', 'title', 'reason', 'detail', 'note', 'message', 'error', 'text', 'description'}
    files = [os.path.join(ROOT, app, 'app.py') for app in ('ewapp', 'webdashboard')]
    files += [os.path.join(ROOT, 'smartbox', f) for f in os.listdir(os.path.join(ROOT, 'smartbox')) if f.endswith('.py')]
    missing = []
    for file in files:
        with open(file, encoding='utf-8') as stream:
            tree = ast.parse(stream.read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values):
                if not (isinstance(key, ast.Constant) and key.value in fields
                        and isinstance(value, ast.Constant) and isinstance(value.value, str)):
                    continue
                source = value.value
                if len(source) < 3 or not SV_HINT.search(source):
                    continue
                for lang in ('en', 'cs', 'fr', 'it', 'he', 'ja', 'ro', 'zh', 'is', 'de', 'ar', 'id', 'vi', 'pt'):
                    if not _translated(source, lang):
                        missing.append(f'{lang}: {source} ({os.path.relpath(file, ROOT)}:{value.lineno})')
    assert not missing, '\n'.join(missing)
