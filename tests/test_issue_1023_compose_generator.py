"""#1023: sajten skriver docker-compose.yml utifrån tre frågor (HA? MQTT? LAN?).

Varje kombination ska vara giltig YAML med host-nätverk när EnergyWizard ska
leta på LAN:et, och HA OS ska få tillägget i stället för Docker.
Plattformsmallar för Unraid, TrueNAS, Portainer och Proxmox ska gå att ladda ner.
"""
import itertools
import json
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PAGES = [
    DOCS / "index.html",
    DOCS / "en" / "index.html",
    DOCS / "cs" / "index.html",
    DOCS / "fr" / "index.html",
    DOCS / "it" / "index.html",
    DOCS / "he" / "index.html",
    DOCS / "ja" / "index.html",
    DOCS / "ro" / "index.html",
    DOCS / "zh" / "index.html",
    DOCS / "is" / "index.html",
    DOCS / "de" / "index.html",
    DOCS / "ar" / "index.html",
    DOCS / "id" / "index.html",
    DOCS / "vi" / "index.html",
    DOCS / "pt" / "index.html",
]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")


def _node(expr, payload):
    script = ("const c=require(%s);const a=%s;console.log(JSON.stringify(%s));"
              % (json.dumps(str(DOCS / "compose.js")), json.dumps(payload), expr))
    out = subprocess.run(["node", "-e", script], text=True, capture_output=True, check=True).stdout
    return json.loads(out)


def _build_all():
    combos = [dict(ha=h, mqtt=m, lan=l, update=u, tz=tz, lang=lang)
              for h, m, l, u in itertools.product(["haos", "docker", "other", "none"], ["ha", "new", "none"], [True, False], [True, False])
              for tz, lang in [("Europe/Stockholm", "sv"), ("Europe/Prague", "en")]]
    combos.append(dict(ha="none", mqtt="none", lan=True, update=False, tz="x\n  evil: 1", lang="sv"))
    built = _node("a.map(x=>c.build(x))", combos)
    return list(zip(combos, built))


def test_varje_kombination_ar_giltig_compose():
    for a, yml in _build_all():
        if a["ha"] == "haos":
            assert yml is None, a
            continue
        doc = yaml.safe_load(yml)
        ew = doc["services"]["energywizard"]
        assert ew["image"].startswith("ghcr.io/murre87/energywizard")
        assert "./data:/data" in ew["volumes"]
        if a["lan"]:
            assert ew["network_mode"] == "host" and "ports" not in ew
        else:
            assert "network_mode" not in ew and "8503:8503" in ew["ports"]
        assert ("mosquitto" in doc["services"]) == (a["mqtt"] == "new")
        if a["mqtt"] == "new":
            host = "127.0.0.1" if a["lan"] else "mosquitto"
            assert f"MQTT_HOST={host}" in ew["environment"]
        assert ("watchtower" in doc["services"]) == a["update"]
        tz = [e for e in ew["environment"] if e.startswith("TZ=")][0]
        assert tz in ("TZ=Europe/Stockholm", "TZ=Europe/Prague")
        assert set(doc) == {"services"}


def test_aldrig_tyst_uppdatering_som_standard():
    for p in (DOCS / "index.html", DOCS / "en" / "index.html"):
        html = p.read_text(encoding="utf-8")
        i = html.index('name="update" value="no"')
        assert "checked" in html[i:i + 40]
        assert "compose.js" in html and 'id="installera"' in html


def test_plattform_finns_pa_alla_sprak():
    for p in PAGES:
        html = p.read_text(encoding="utf-8")
        assert 'name="platform" value="docker" checked' in html, p
        for value in ("unraid", "truenas", "portainer", "proxmox"):
            assert f'name="platform" value="{value}"' in html, (p, value)
        assert 'id="composeHint"' in html, p
        i = html.index('name="update" value="no"')
        assert "checked" in html[i:i + 40], p


def test_unraid_xml_utan_extra_tjanster():
    art = _node("c.artifact(a)", dict(ha="docker", mqtt="ha", lan=True, update=False,
                                      tz="Europe/Stockholm", lang="sv", platform="unraid"))
    assert art["filename"] == "energywizard-unraid.xml"
    root = ElementTree.fromstring(art["text"])
    assert root.findtext("Name") == "EnergyWizard"
    assert root.findtext("Repository").startswith("ghcr.io/murre87/energywizard")
    assert root.findtext("Network") == "host"
    assert root.findtext("Privileged") == "false"
    paths = [c.attrib.get("Target") for c in root.findall("Config")]
    assert "/data" in paths and "TZ" in paths
    assert "/mnt/user/appdata/energywizard" in art["text"]
    assert "inte körd" in art["hint"].lower() or "Inte körd" in art["text"]


def test_unraid_compose_nar_broker_eller_watchtower():
    art = _node("c.artifact(a)", dict(ha="none", mqtt="new", lan=False, update=True,
                                      tz="Europe/Prague", lang="en", platform="unraid"))
    assert art["filename"] == "docker-compose.yml"
    doc = yaml.safe_load(art["text"])
    assert "/mnt/user/appdata/energywizard:/data" in doc["services"]["energywizard"]["volumes"]
    assert "mosquitto" in doc["services"] and "watchtower" in doc["services"]
    assert "8503:8503" in doc["services"]["energywizard"]["ports"]


def test_truenas_och_portainer_ar_giltig_compose():
    for platform in ("truenas", "portainer"):
        art = _node("c.artifact(a)", dict(ha="other", mqtt="none", lan=True, update=False,
                                          tz="Europe/Stockholm", lang="sv", platform=platform))
        doc = yaml.safe_load(art["text"])
        assert doc["services"]["energywizard"]["network_mode"] == "host"
        assert "./data:/data" in doc["services"]["energywizard"]["volumes"]
        assert "watchtower" not in doc["services"]
        assert art["filename"] == "docker-compose.yml"


def test_proxmox_skript_ar_giltig_bash_och_kraver_ctid():
    art = _node("c.artifact(a)", dict(ha="docker", mqtt="none", lan=True, update=False,
                                      tz="x\n  evil: 1", lang="sv", platform="proxmox"))
    assert art["filename"] == "energywizard-proxmox.sh"
    text = art["text"]
    assert text.startswith("#!/usr/bin/env bash")
    assert "CTID=" in text and "--unprivileged 1" in text
    assert "nesting=1,keyctl=1" in text
    assert "privileged 0" not in text
    assert "TZ=Europe/Stockholm" in text
    assert "evil" not in text
    r = subprocess.run(["bash", "-n"], input=text, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    assert "Inte körd" in text or "inte körd" in art["hint"].lower()


def test_haos_ger_ingen_plattformsmall():
    art = _node("c.artifact(a)", dict(ha="haos", mqtt="ha", lan=True, update=False,
                                      tz="Europe/Stockholm", lang="sv", platform="proxmox"))
    assert art is None


def test_ingen_sidscroll():
    css = (DOCS / "site.css").read_text(encoding="utf-8")
    block = css[css.index(".compose-yaml"):]
    block = block[:block.index("}")]
    assert "pre-wrap" in block and "overflow-x" not in block
