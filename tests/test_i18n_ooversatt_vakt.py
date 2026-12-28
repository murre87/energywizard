"""Vakt mot oöversatta värden (Emil 2026-12-28: all text översatt alla språk).

Audit 2026-12-28 hittade 1 812 värden identiska med engelska och 212 med
svenska trots att nyckelkompletthetsvakten var grön. Den här vakten fäller
varje flerordigt värde som är identiskt med engelska eller svenska, med
allowlist för egennamn/enheter och för kognater som råkar stavas likadant
på målspråket (t.ex. tyska "Kabel", rumänska "Manual").
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "smartbox" / "i18n"

# Egennamn, tjänster, enheter och format som är lika på alla språk.
ALLOW_KEYS = {
    "Home Assistant", "Home Assistant via MQTT", "Nissan Leaf",
    "Nissan Leaf – all data", "Tesla Model Y", "Tibber Pulse",
    "Thermia via Husdata", "Solcast via Home Assistant", "via HA",
    "Gotlands Elnät", "Jämtkraft Elnät", "Mälarenergi Elnät",
    "Västerbergslagens Elnät", "Öre per kWh",
    "{v1}: {v2} öre/kWh", "{v1} öre/kWh",
    "max # A", "min # · max #", "min #  · max #",
    # Engelska källtexter som redan är engelska i koden (nyckel = värde).
    "Disk #% full", "Ventilation in", "pump # W", "pump {power} W",
    "# kW in",
}

# Kognater: korrekt på målspråket trots att de råkar vara identiska
# med engelska/svenska.
ALLOW_PER_LANG = {
    "cs": {"Kabel: {entity}"},
    "de": {"Kabel: {entity}", "Signal: # · Kanal: #", "Auto om # min",
           "Auto om # h # min", "Sol # kW", "Sol: # kW", "Sol {v1}",
           "Sol: {v1}", "Spabad normal"},
    "fr": {"NIBE S (lokalt", "NIBE S (lokalt)", "Shelly, Pulse, fas…"},
    "id": {"Spabad normal", "💰 {v1} totalt"},
    "pt": {"NIBE S (lokalt", "NIBE S (lokalt)", "Sol: # kW", "Sol {v1}",
           "Sol: {v1}", "kW sol", "Spabad normal", "Manuellt # A"},
    "ro": {"NIBE S (lokalt)", "Sol # kW", "Sol: # kW", "Sol {v1}",
           "Sol: {v1}", "kW sol", "Spabad normal", "Manuellt # A",
           "🛁 Spa # kW", "💰 {v1} totalt"},
}


def _words(s):
    return [w for w in re.split(r"\s+", s.strip())
            if re.search(r"[A-Za-zÀ-ÿĀ-ſ]", w)]


def test_inga_flerordiga_ooversatta_varden():
    languages = json.loads((I18N / "languages.json").read_text(encoding="utf-8"))
    catalogs = {lang: json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))
                for lang in languages if lang != "sv"}
    en = catalogs["en"]
    fel = []
    for lang, catalog in catalogs.items():
        allow = ALLOW_KEYS | ALLOW_PER_LANG.get(lang, set())
        for key, value in catalog.items():
            if key.startswith("_") or key in allow:
                continue
            if len(_words(value)) <= 1:
                continue
            if (lang != "en" and value == en.get(key)) or value == key:
                fel.append(f"{lang}: {key!r} = {value!r}")
    assert not fel, (
        f"{len(fel)} flerordiga värden identiska med engelska/svenska "
        f"(oöversatta?):\n" + "\n".join(fel[:40]))
