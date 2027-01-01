"""#1023: sajten skriver docker-compose.yml utifrån tre frågor (HA? MQTT? LAN?).

Varje kombination ska vara giltig YAML med host-nätverk när EnergyWizard ska
leta på LAN:et, och HA OS ska få tillägget i stället för Docker.
"""
import itertools
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")


def _build_all():
    combos = [dict(ha=h, mqtt=m, lan=l, update=u, tz=tz, lang=lang)
              for h, m, l, u in itertools.product(["haos", "docker", "other", "none"], ["ha", "new", "none"], [True, False], [True, False])
              for tz, lang in [("Europe/Stockholm", "sv"), ("Europe/Prague", "en")]]
    combos.append(dict(ha="none", mqtt="none", lan=True, update=False, tz="x\n  evil: 1", lang="sv"))
    script = ("const c=require(%s);const a=%s;console.log(JSON.stringify(a.map(x=>c.build(x))));"
              % (json.dumps(str(DOCS / "compose.js")), json.dumps(combos)))
    out = subprocess.run(["node", "-e", script], text=True, capture_output=True, check=True).stdout
    return list(zip(combos, json.loads(out)))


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
        assert ("updater" in doc["services"]) == a["update"]
        tz = [e for e in ew["environment"] if e.startswith("TZ=")][0]
        assert tz in ("TZ=Europe/Stockholm", "TZ=Europe/Prague")
        assert set(doc) == {"services"}


def test_autouppdatering_standard_ja():
    # Emil 2027-01-01: påslaget som standard, opt-out kvar i formuläret.
    for p in (DOCS / "index.html", DOCS / "en" / "index.html"):
        html = p.read_text(encoding="utf-8")
        i = html.index('name="update" value="yes"')
        assert "checked" in html[i:i + 40]
        assert 'name="update" value="no"' in html
        assert "compose.js" in html and 'id="installera"' in html


def test_ingen_sidscroll():
    css = (DOCS / "site.css").read_text(encoding="utf-8")
    block = css[css.index(".compose-yaml"):]
    block = block[:block.index("}")]
    assert "pre-wrap" in block and "overflow-x" not in block
