#!/usr/bin/env python3
"""Språkchecklista (Emil 2026-12-27): en rad per sträng och språk, alla rader
alltid fulla. Genererar CSV (language,key,source,translation,placeholders,
placeholder_ok,status) för alla 15 publicerade språk plus en MD-sammanfattning
med antal per språk. Svenska är källspråk (nyckeln själv, ingen sv.json);
övriga 14 läses ur smartbox/i18n/<språk>.json. Metanycklar (_info/_language)
är inte användartext och tas inte med som rader.

Användning: python3 scripts/sprak_checklista.py [--csv FIL] [--md FIL]
Vakten som håller checklistan full i CI är tests/test_i18n_komplett.py.
"""
import argparse
import collections
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "smartbox" / "i18n"
PLACEHOLDER = re.compile(r"\{[a-zA-Z][a-zA-Z0-9_]*\}|%[sd]|#")


def placeholders(text):
    return collections.Counter(PLACEHOLDER.findall(text))


def rows():
    languages = json.loads((I18N / "languages.json").read_text(encoding="utf-8"))
    catalogs = {}
    for lang in languages:
        if lang == "sv":
            continue
        catalogs[lang] = json.loads(
            (I18N / f"{lang}.json").read_text(encoding="utf-8"))
    keys = sorted({k for c in catalogs.values() for k in c
                   if not k.startswith("_")})
    for lang in languages:
        for key in keys:
            if lang == "sv":
                translation, status = key, "ok"
            elif key not in catalogs[lang]:
                translation, status = "", "missing"
            elif not isinstance(catalogs[lang][key], str) \
                    or not catalogs[lang][key].strip():
                translation, status = catalogs[lang][key] or "", "empty"
            else:
                translation = catalogs[lang][key]
                if placeholders(key) != placeholders(translation):
                    status = "placeholder_mismatch"
                elif translation == key:
                    status = "identical_to_source"
                else:
                    status = "ok"
            yield {
                "language": lang,
                "key": key,
                "source": key,
                "translation": translation,
                "placeholders": " ".join(
                    sorted(placeholders(key).elements())),
                "placeholder_ok": str(
                    placeholders(key) == placeholders(translation)).lower(),
                "status": status,
            }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="ew-sprak-checklista.csv")
    ap.add_argument("--md", default="ew-sprak-checklista.md")
    args = ap.parse_args()
    all_rows = list(rows())
    with open(args.csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0]))
        writer.writeheader()
        writer.writerows(all_rows)
    per_lang = {}
    for r in all_rows:
        per_lang.setdefault(r["language"], collections.Counter())[r["status"]] += 1
    lines = [
        "# EnergyWizard språkchecklista",
        "",
        "En rad per sträng och språk i CSV-filen bredvid den här "
        "(`language,key,source,translation,placeholders,placeholder_ok,status`). "
        "Svenska är källspråk: nyckeln är den svenska texten. "
        "`identical_to_source` är medvetet samma text (enheter som öre/kWh, "
        "namn som Gotlands Elnät) — inte en lucka. Metanycklarna "
        "`_info`/`_language` är inte användartext och ingår inte.",
        "",
        "| Språk | Rader | ok | identical_to_source | missing | empty | placeholder_mismatch |",
        "|---|---|---|---|---|---|---|",
    ]
    for lang, counts in per_lang.items():
        total = sum(counts.values())
        lines.append(
            f"| {lang} | {total} | {counts['ok']} | "
            f"{counts['identical_to_source']} | {counts['missing']} | "
            f"{counts['empty']} | {counts['placeholder_mismatch']} |")
    bad = [r for r in all_rows
           if r["status"] in ("missing", "empty", "placeholder_mismatch")]
    lines += ["", f"Rader som inte är fulla: {len(bad)}."]
    for r in bad:
        lines.append(f"- {r['language']}: {r['status']}: {r['key']!r} "
                     f"-> {r['translation']!r}")
    lines += [
        "",
        "Generera om: `python3 scripts/sprak_checklista.py --csv <fil> --md <fil>`. "
        "Vakten `tests/test_i18n_komplett.py` fallerar i CI om en rad blir "
        "saknad, tom eller får fel platshållare. Översättningarna utöver "
        "sv/en/cs är maskinöversatta och inte granskade av modersmålstalare.",
        "",
    ]
    Path(args.md).write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(all_rows)} rader, {len(bad)} ofulla -> {args.csv}, {args.md}")


if __name__ == "__main__":
    main()
