"""Språkchecklistan ska alltid vara full (Emil 2026-12-27): varje sträng på
varje publicerat språk, ingen saknad, ingen tom, platshållare exakt lika.

Befintliga vakter täckte inte detta fullt ut: test_translation_coverage.py
kontrollerade bara en/cs och hoppade över tomma värden, och
test_i18n_coverage.py kontrollerar att synliga texter går att översätta men
inte att katalogerna är identiska i nycklar eller att platshållarna stämmer
i alla språk. Det släppte igenom extra {v1} i ja/zh och %s/%d i vi.
Checklistan (en rad per sträng och språk) genereras av
scripts/sprak_checklista.py.
"""
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "smartbox" / "i18n"
PLACEHOLDER = re.compile(r"\{[a-zA-Z][a-zA-Z0-9_]*\}|%[sd]|#")


def _languages():
    return json.loads((I18N / "languages.json").read_text(encoding="utf-8"))


def _catalogs():
    return {lang: json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))
            for lang in _languages() if lang != "sv"}


def test_alla_15_sprak_finns():
    languages = _languages()
    assert len(languages) == 15, languages
    assert "sv" in languages  # källspråk: nyckeln är svenska, ingen sv.json
    for lang in languages:
        if lang != "sv":
            assert (I18N / f"{lang}.json").exists(), lang


def test_samma_nycklar_i_alla_kataloger():
    catalogs = _catalogs()
    union = set().union(*(set(c) for c in catalogs.values()))
    problems = []
    for lang, catalog in sorted(catalogs.items()):
        for key in sorted(union - set(catalog)):
            problems.append(f"{lang} saknar: {key!r}")
    assert not problems, "\n".join(problems[:50])


def test_ingen_tom_oversattning():
    problems = []
    for lang, catalog in sorted(_catalogs().items()):
        for key, value in catalog.items():
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{lang}: tom översättning för {key!r}")
    assert not problems, "\n".join(problems[:50])


def test_platshallare_exakt_lika_i_alla_sprak():
    """#, {namn} och printf (%s/%d) ska förekomma lika många gånger och med
    samma namn i översättningen som i den svenska nyckeln. Metanycklarna
    _info/_language förklarar platshållarna och undantas."""
    problems = []
    for lang, catalog in sorted(_catalogs().items()):
        for key, value in catalog.items():
            if key.startswith("_") or not isinstance(value, str):
                continue
            if collections.Counter(PLACEHOLDER.findall(key)) != \
                    collections.Counter(PLACEHOLDER.findall(value)):
                problems.append(f"{lang}: {key!r} -> {value!r}")
    assert not problems, "Platshållarfel:\n" + "\n".join(problems[:50])


def _flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, key))
        else:
            out[key] = v
    return out


def test_ha_integration_en_sv_paritet():
    base = ROOT / "ha-integration/custom_components/energywizard/translations"
    en = _flatten(json.loads((base / "en.json").read_text(encoding="utf-8")))
    sv = _flatten(json.loads((base / "sv.json").read_text(encoding="utf-8")))
    assert set(en) == set(sv), (sorted(set(en) ^ set(sv)))
    for key in en:
        assert str(en[key]).strip() and str(sv[key]).strip(), key
        assert collections.Counter(PLACEHOLDER.findall(str(en[key]))) == \
            collections.Counter(PLACEHOLDER.findall(str(sv[key]))), key


def test_ha_addon_en_sv_paritet():
    base = ROOT / "ha-addon/smartbox/translations"
    key_sets = {}
    for lang in ("en", "sv"):
        text = (base / f"{lang}.yaml").read_text(encoding="utf-8")
        key_sets[lang] = set(re.findall(r"^  ([a-z0-9_]+):", text, re.M))
        # varje inställning ska ha både name och description
        assert text.count("name:") >= len(key_sets[lang]), lang
        assert text.count("description:") >= len(key_sets[lang]), lang
    assert key_sets["en"] == key_sets["sv"], key_sets
