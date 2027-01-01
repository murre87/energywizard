"""Batch 5 sajt/löften (buggjakt 2026-12-18 punkt 33, 34, 37, 38 + medel/låg).

Textlåsande tester: sajt/docs ska säga det koden gör — telemetri alltid på
med ort/elområde/köpta kWh/entitetshälsa/supportutdrag/14-dygnslogg, ingen
självläkning/auto-omsökning som inte finns (#1021), Watchtower utan
återställning, Android-push bara via UnifiedPush, månadsmejl kräver egen
SMTP, tillägget armv7/overifierat-märkt. Hero rörs inte här.
"""
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


SV = "docs/index.html"
EN = "docs/en/index.html"


def test_telemetri_sann_pa_sajten_sv_en():
    sv, en = read(SV), read(EN)
    for needle in ("Telemetrin är alltid påslagen", "ingen avstängning",
                   "ort (bara ortnamnet", "elområde", "köpta kWh",
                   "entitetshälsa", "supportutdrag", "14 dygnen",
                   "kräva att appen frågar dig först"):
        assert needle in sv, needle
    for needle in ("Telemetry is always on", "no off switch",
                   "town (name only", "price area", "bought kWh",
                   "entity health", "support excerpt", "last 14 days",
                   "require the app to ask you first"):
        assert needle in en, needle
    # ingen påhittad avstängning/opt-out för själva telemetrin
    assert "stäng av telemetrin" not in sv.lower()
    assert "turn off telemetry" not in en.lower()


def test_en_telemetry_doc_sann_mot_koden():
    doc = read("docs/en/telemetry.md")
    for needle in ("always on", "no off switch", "**town**", "**price area**",
                   "bought kWh plus EV kWh", "entity health",
                   "support excerpt", "last 14 days", "ask you first"):
        assert needle in doc, needle
    # gamla lögnerna får inte komma tillbaka
    assert "No prices or consumption" not in doc
    assert "Never in the daily report: names, addresses, location" not in doc


def test_ingen_sjalvlakning_som_inte_finns():
    sv, en = read(SV), read(EN)
    assert "Systemet lagar sig självt" not in sv
    assert "heals itself" not in en
    assert "söker systemet själv igen" not in sv
    assert "searches again on its own" not in en
    for needle in ("Sök i mitt hem", "förkontroll", "diskvakt",
                   "Skicka loggen", "inte byggt än", "#1021"):
        assert needle in sv, needle
    for needle in ("Search my home", "pre-check", "disk guard",
                   "Send the log", "not built yet", "#1021"):
        assert needle in en, needle


def test_autouppdatering_standard_pa_arlig_aterstallning():
    # Emil 2027-01-01: autouppdatering påslaget som standard för alla,
    # opt-out kvar, automatisk återställning via uppdateringsvakten.
    for rel in (SV, EN, "docs/compose.js", "docker-compose.enkel.yml",
                "docker-compose.yml", "install.sh",
                "docs/installation-och-utveckling.md",
                "docs/en/installation-and-development.md"):
        text = read(rel).lower()
        assert ("återställning" in text or "rollback" in text
                or "tillbaka" in text), rel
    assert "updater:" in read("docker-compose.enkel.yml")
    assert "watchtower:" not in read("docker-compose.enkel.yml")
    assert 'profiles: ["uppdatering"]' not in read("docker-compose.enkel.yml")
    assert 'profiles: ["uppdatering"]' not in read("docker-compose.yml")
    # sajtens compose-generator: autoupdate är standard ja i HTML
    assert 'name="update" value="yes" checked' in read(SV)
    assert 'name="update" value="yes" checked' in read(EN)


def test_android_push_bara_unifiedpush():
    sv, en = read(SV), read(EN)
    for text in (sv, en):
        assert "UnifiedPush" in text and "ntfy" in text
    assert "Telefonprov" in sv and "phone test" in en.lower()
    dup = read("android/README.md")
    assert "Gammal dubblett" in dup and "energywizard-android" in dup
    assert "0.1.0" in dup
    ewapp = read("ewapp/static/app.js")
    assert "UnifiedPush-distributör" in ewapp
    # PWA:n lovar inte längre notiser den inte kan leverera
    assert "snabbare start, notiser och alltid senaste versionen" not in ewapp


def test_manadsmejl_kraver_egen_smtp_mjuk_grans():
    sv, en = read(SV), read(EN)
    assert "egen SMTP" in sv and "registrering/premium" in sv
    assert "own SMTP" in en and "registration/premium" in en
    # mjuk gräns: arkiv/läs/PDF/manuell öppen, automatisk premium
    assert "manuell sändning är öppna för alla" in sv
    assert "manual sending are open to everyone" in en


def test_tillagg_armv7_och_overifierat_markt():
    for rel in (SV, "docs/compose.js", "README.sv.md",
                "docs/installation-och-utveckling.md",
                "ha-addon/smartbox/DOCS.md"):
        assert "armv7" in read(rel), rel
    assert "ännu inte körts mot en riktig Supervisor" in read(SV)
    assert "not yet been run against a real Supervisor" in read(EN)


def test_hardvarulistor_aktuella_overifierat_markt():
    for rel in ("docs/markeslista.md", "docs/en/supported-hardware.md"):
        text = read(rel)
        for brand in ("Zaptec", "go-e", "Polestar", "Zeekr", "Sigrin",
                      "Qvantum", "F370", "Homey", "Ferroamp", "OCPP 1.6J"):
            assert brand in text, (rel, brand)
    assert "ej prisstyrda" in read("docs/markeslista.md")
    assert "not price-controlled" in read("docs/en/supported-hardware.md")


def test_enkel_compose_generisk_tz_och_avinstallation():
    enkel = read("docker-compose.enkel.yml")
    assert "TZ=${TZ:-Europe/Stockholm}" in enkel
    assert "skuggläge" in enkel  # släpp-väg vid avinstallation
    assert "Avinstallera" in read("docs/installation-och-utveckling.md")
    assert "Uninstalling" in read("docs/en/installation-and-development.md")
    assert "Avinstallera" in read(SV) and "Uninstalling" in read(EN)


def test_readme_exempeldata_och_coffee_markor():
    for rel in ("README.md", "README.en.md"):
        text = read(rel)
        assert "example data" in text
        assert "<!--END_SECTION:buy-me-a-coffee-->" in text
        assert "buy-me-a-coffe-->" not in text
    sv = read("README.sv.md")
    assert "exempeldata" in sv
    assert "<!--END_SECTION:buy-me-a-coffee-->" in sv


def test_nyheter_uppdaterad_och_hero_orord():
    news = read("docs/nyheter.html")
    assert "13–18 december 2026" in news
    assert "inte byggd än (issue #1021)" in news
    # hero är Emils beslut: bilden/texten ska inte ha bytts i den här batchen
    assert "a17hero" in read(SV)  # A17 vald av Emil 2026-12-22, ersatte hembatteri-heron


def test_inga_stodtjanster_eller_krympt_bas():
    for rel in (SV, EN):
        text = read(rel)
        assert "stödtjänster" not in text.lower()
    assert "Ingen stympad grund" in read(SV)
    assert "No crippled base" in read(EN)
    assert "Säkerhetsspärrarna är alltid lokala" in read(SV)


def test_nya_lankar_och_ankare_finns():
    sv, en = read(SV), read(EN)
    assert 'id="telemetri"' in sv and 'id="telemetry"' in en
    # relativa länkar i nyheter-sidan som pekar på filer i docs/
    news = read("docs/nyheter.html")
    for href in re.findall(r'href="([^"#]+\.html)(?:#[^"]*)?"', news):
        if href.startswith(("http", "mailto")) or href.startswith("downloads/") or href.endswith("/"):
            continue
        target = (ROOT / "docs" / href.split("#")[0]).resolve()
        assert target.exists(), href


def test_compose_js_bygger_arlig_uppdateringsvakt_text():
    node = shutil.which("node")
    if not node:
        return  # textlåsen ovan täcker; node finns i CI för cjs-testerna
    script = (
        "const {build}=require(process.argv[1]);"
        "const y=build({ha:'docker',mqtt:'none',lan:true,update:true,"
        "tz:'Australia/Perth',lang:'sv'});"
        "if(!y.includes('updater:'))process.exit(2);"
        "if(!y.includes('rullas själv tillbaka'))process.exit(5);"
        "if(y.includes('watchtower'))process.exit(6);"
        "if(!y.includes('TZ=Australia/Perth'))process.exit(3);"
        "const n=build({ha:'docker',mqtt:'none',lan:true,update:false,"
        "tz:'Europe/Stockholm',lang:'en'});"
        "if(n.includes('updater:'))process.exit(4);"
    )
    r = subprocess.run([node, "-e", script, str(ROOT / "docs/compose.js")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
