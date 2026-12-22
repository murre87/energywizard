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

# Rekursivt: wd2/wd2.js (Kurvlabb) låg i underkatalog och missades, så Rumstemp/Börvärde/
# Utetemp/Insikter stod på svenska i engelska UI:t (Pavan 2026-12-21).
FILES = []
for _app in ("ewapp", "webdashboard", "smartbox"):
    for _dir, _dirs, _names in os.walk(os.path.join(ROOT, _app, "static")):
        for _f in sorted(_names):
            if (_f.endswith(".js") and _f != "sw.js") or _f.endswith(".html"):
                FILES.append(os.path.join(_dir, _f))
# Utökad 2026-12-22: "Betalt snittpris"/"Dygnsmedel"/"Tid i komfortbandet" saknade hint-ord och
# stod kvar på svenska i engelska UI:t (Emils skärmbild, Pris och komfort + husbilden).
SV_HINT = re.compile(r"[åäöÅÄÖ]|snittpris|komfort|dagar|pausa|starta|husbild|energibalans|ledningar|hemmet|batteri|varmvatten|"
                     r"värmepump|övrigt|elnät|golvet|taket|medel|betalt|billigare|dyrare|ungefär|badtider|billigast|timmen|"
                     r"utrustning|panelen|testet|avvikelse|datoranpassad|webbplats|skript|tider|styrning|journal|uppdaterad|"
                     r"uppnådd|jämförelse|räknades|smartstyrning|solladdar|spabadet|styrtester|tillbaka|toppa|nytta|solel|"
                     r"verifiera|varning|nattminimum|håller koll|containrar|servern|automatiskt|kollad|besparing|uppskattas|"
                     r"räknat|vanligt|hushåll|fryst|rapport|enheter|känner|prisschema|solladdning|väntas|kvartar|avvikelse|"
                     r"månader|inskrivna|per år|prissensor|samma pris|sedan start|dagarna|skarpa|ingenting|tills|via HA|"
                     r"behålls|bokfört|bokföras|provet|pågår|sol idag|alltid|aldrig|"
                     r"\b(och|inte|för|att|är|på|till|med|eller|när|kvar|idag|imorgon|ingen|laddar|laddat|veckan|månad|dygn|"
                     r"timmar|minuter|sparat|billig|dyr|elpris|bilen|huset|pumpen|planen|visa|stäng|spara|avbryt|välj|ladda|sol|nät|inne|"
                     r"ute|mål|läge|klar|borta|hemma|vilar|går|köper|säljer|totalt|senast|nästa|förra|alla|inga|okänd|saknas|"
                     r"allt|dygnet|egna|elen|motorn|just|sedan|redan|hitta|valt|ger|klart|tid|innan|hus|pris|start)\b", re.I)
SKIP = re.compile(r"[{}();=<>]|=>|\.\w+\(|^[a-z_]+$|^[a-z]+[A-Z]|https?:|/?api/|#[0-9a-f]{3}|\bvar\(|px\b|rem\b|^[a-z0-9_-]+$|cursor:|justify-content|text-decoration|icobtn|navitem|w2-|journal\.js|Europe/Stockholm|SourceGraphic|^',")


def visible_texts(src):
    found = set()
    for rx in (r">([^<>${}`]{2,200})<", r"""["']([A-ZÅÄÖa-zåäö][^"'\\\n]{1,150})["']""", r"`([^`$]{2,200})`"):
        found.update(m.group(1) for m in re.finditer(rx, src))
    # Malldelar som de blir textnoder i DOM:en (delade på taggar och ${...}), plus
    # attribut som i18n.js översätter. Utan detta missades fragment som
    # "Betalt snittpris" i tabellrader och husbildens sammansatta texter.
    for m in re.finditer(r"`([^`]*)`", src, re.S):
        tpl = m.group(1)
        for am in re.finditer(r'(?:title|aria-label|aria-describedby|placeholder|alt|data-label)="([^"${}]+)"', tpl):
            found.add(am.group(1))
        for chunk in re.split(r"<[^>]*>", tpl):
            found.update(re.split(r"\$\{[^}]*\}", chunk))
    for am in re.finditer(r'(?:title|aria-label|aria-describedby|placeholder|alt|data-label)="([^"${}]+)"', src):
        found.add(am.group(1))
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
