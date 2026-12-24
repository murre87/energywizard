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


def test_verifieringssidan_helt_översatt():
    """Pavan 2026-12-23: utrustningsbekräftelsen blandade svenska rubriker/text
    med engelska knappar. Servern bygger titlar/beskrivningar sammansatta
    (smartbox/verification.py), så statisk källkodssökning såg dem aldrig.
    Simulera hus (Pavan/tomt/fullt/dubbel bil/Husdata) och kräv att varje
    synligt fält översätts på alla 14 ordlistespråk — ingen svensk rest."""
    sys.path.insert(0, os.path.join(ROOT, "smartbox"))
    import verification
    cfgs = [
        {"power_meter": {"driver": "tibber_pulse"},
         "evs": [{"name": "Zeekr", "charger": {"id": "fox"}}], "chargers": [{"id": "fox"}],
         "battery": {"enabled": True, "driver": "fox", "control": "styr"},
         "heat_pump": {"enabled": True, "driver": "fox", "entities": {"water_temp": "sensor.x"}},
         "spa": {"enabled": True}, "solar": {"enabled": True},
         "fuse": {"main_fuse_a": 25}, "_fuse_in_file": True},
        {},
        {"power_meter": {"driver": "shelly"},
         "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                       "entities": {"indoor_temp": "s", "outdoor_temp": "s2"}},
         "battery": {"enabled": True, "driver": "x", "control": "samarbete"},
         "smart_plugs": [{}]},
        {"evs": [{"name": "Kia"}, {"name": "Kia"}], "chargers": [{"id": "a"}],
         "electric_heat": {"enabled": True, "zones": [{"entity": "climate.x"}]}},
    ]
    bad = []
    for cfg in cfgs:
        items = verification.build_items(
            cfg,
            {"price_area": "SE3",
             "comfort_limits": {"indoor_min": 19, "indoor_max": 22,
                                "hot_water_min": 40, "car_ready_time": "07:00"},
             "capacity_tariff": {"enabled": True}},
            ["Vardagsrum"],
            {"opt_in": True, "devices": [{"owner": "tibber", "id": "bil1"}]},
            {"place": "Perth", "forecast_temp": 30, "outdoor_value": 31,
             "indoor_values": {"Vardagsrum": 22},
             "husdata": {"trusted": False, "controller": "Rego", "firmware": "1.0",
                         "problems": ["kunde inte läsa registerlistan på H66:ans startsida"]}})
        for item in items:
            for field in ("group", "group_note", "title", "desc", "warn_note",
                          "yes_label", "no_label", "confirmed_as", "fix_text",
                          "fix_text_sharp"):
                v = item.get(field) or ""
                for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh",
                             "is", "de", "ar", "id", "vi", "pt"):
                    if v and i18n_py.tr(v, lang) == v and re.search(r"[åäöÅÄÖ]", v):
                        bad.append(f"{lang} {item['id']}.{field}: {v}")
    assert not bad, "Svenska kvar på verifieringssidan:\n" + "\n".join(sorted(set(bad)))


def test_nästlad_etikett_i_mall_översätts():
    """'Lastmätare: Pulse i elmätaren' — etiketten inuti mallen ska översättas,
    inte stå kvar på svenska mitt i engelska meningen (i18n.js + i18n_py)."""
    assert i18n_py.tr("Lastmätare: Pulse i elmätaren", "en") == \
        "Load meter: Pulse in the electricity meter"
    js = open(os.path.join(ROOT, "smartbox", "i18n", "i18n.js"), encoding="utf-8").read()
    assert "Nästlad etikett i mallen" in js
    assert "get locale()" in js


def test_ingen_hårdkodad_svensk_locale_i_gränssnitten():
    """Datum/månadsnamn/tal följer valt språk (I18N.locale), aldrig sv-SE."""
    for f in FILES:
        src = open(f, encoding="utf-8").read()
        # Tillåtet bara som fallback när I18N saknas.
        rest = src.replace('((window.I18N && window.I18N.locale) || "sv-SE")', "")
        assert '"sv-SE"' not in rest, f"Hårdkodad sv-SE i {os.path.relpath(f, ROOT)}"


def _template_in_catalog(c, lang):
    n = [0]
    def repl(m):
        n[0] += 1
        return "{v%d}" % n[0]
    return re.sub(r"\{x\}", repl, c) in i18n_py._dict(lang)


def test_js_sammansatta_texter_översatta():
    """Malltexter med ${...} blir en textnod i DOM:en ('Laddboxdata 2 h gammal').
    Fragmenten var för sig räcker inte — hela den sammansatta texten ska
    matcha en katalogmall {v1} på alla språk."""
    missing = []
    for f in FILES:
        if not f.endswith(".js"):
            continue
        src = open(f, encoding="utf-8").read()
        for m in re.finditer(r"`([^`]*)`", src, re.S):
            tpl = m.group(1)
            if "${" not in tpl:
                continue
            for chunk in re.split(r"<[^>]*>", tpl):
                c = re.sub(r"\$\{[^}]*\}", "{x}", chunk)
                c = re.sub(r"\s+", " ", c).strip()
                if len(c) < 4 or "{x}" not in c or not SV_HINT.search(c):
                    continue
                if re.search(r"[{}();=<>]|=>|px|rem|var\(|#[0-9a-f]{3}",
                             c.replace("{x}", "")):
                    continue
                # Generiska mallar ("{x} till {x}") får inte finnas i katalogen:
                # de kapar specifika översättningar. De verkliga ställena täcks
                # av specifika mallar ("Laddar till {v1}", månader-mallen).
                if c in ("{x} till {x}", "{x} på {x}:{x}"):
                    continue
                # Sätt in exempelvärden och kör genom översättningen.
                sample = c.replace("{x}", "3")
                for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh",
                             "is", "de", "ar", "id", "vi", "pt"):
                    # Identisk översättning ("{v1} öre/kWh") är korrekt, inte
                    # saknad: mallnyckeln finns i katalogen.
                    if not _translated(sample, lang) and not _template_in_catalog(c, lang):
                        missing.append(f"{lang}: {c} ({os.path.relpath(f, ROOT)})")
    assert not missing, "Sammansatt JS-text saknar översättning:\n" + "\n".join(sorted(set(missing)))


def test_pavan_ortmening_exakt_översatt():
    """Pavan 2026-12-23 23:27: ortmeningen stod kvar på svenska överst
    fast resten var engelska. Simulera hans hus exakt, alla språk,
    ingen svensk rest (hemzon/ort/säger/stämmer, inte bara åäö)."""
    sys.path.insert(0, os.path.join(ROOT, "smartbox"))
    import verification
    items = verification.build_items(
        {"solar": {"enabled": True}, "fuse": {"main_fuse_a": 25}},
        {}, [],
        facts={"place": "Wangara (Home Assistants hemzon -31.80, 115.83, "
                        "ort via © OpenStreetMap)",
               "forecast_temp": 23})
    desc = {i["id"]: i for i in items}["utetemp"]["desc"]
    sv_rest = re.compile(r"hemzon|ort via|säger|Stämmer|värmeplan|Prognosen|"
                         r"Temperaturen|just nu")
    for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh",
                 "is", "de", "ar", "id", "vi", "pt"):
        out = i18n_py.tr(desc, lang)
        assert out != desc, f"{lang}: oöversatt: {desc}"
        assert not sv_rest.search(out), f"{lang}: svensk rest: {out}"
    assert "home zone" in i18n_py.tr(desc, "en")
