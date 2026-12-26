"""#1023: mallar för Portainer, Unraid, TrueNAS och Proxmox, plus kompatibilitet före installation."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
LANGS = ["sv", "en", "cs", "fr", "it", "he", "ja", "ro", "zh", "is", "de", "ar", "id", "vi", "pt"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")


def _eval(expr):
    script = "const c=require(%s); console.log(JSON.stringify(%s));" % (
        json.dumps(str(DOCS / "compose.js")), expr)
    out = subprocess.run(["node", "-e", script], text=True, capture_output=True, check=True).stdout
    return json.loads(out)


def test_platform_files_keep_the_same_services_and_stay_honest():
    files = _eval("c.platforms({ha:'docker',mqtt:'none',lan:true,update:false,tz:'Europe/Stockholm',lang:'sv'})")
    assert set(files) == {
        "docker-compose.yml", "portainer-stack.yml", "unraid-compose.yml",
        "truenas-compose.yml", "proxmox-lxc.sh",
    }
    base = yaml.safe_load(files["docker-compose.yml"])
    for name in ("portainer-stack.yml", "unraid-compose.yml", "truenas-compose.yml"):
        doc = yaml.safe_load(files[name])
        assert doc["services"].keys() == base["services"].keys()
        assert doc["services"]["energywizard"]["network_mode"] == "host"
        assert "Inte" in files[name] or "not" in files[name].lower() or "Portainer" in files[name] or "Unraid" in files[name] or "TrueNAS" in files[name]
    script = files["proxmox-lxc.sh"]
    assert script.startswith("#!/bin/bash")
    assert "pct create" in script and "nesting=1" in script
    assert "docker compose up -d" in script
    assert "Inte provad" in script
    assert "ghcr.io/murre87/energywizard" in script
    assert _eval("c.platforms({ha:'haos',mqtt:'ha',lan:true,update:false,tz:'Europe/Stockholm',lang:'sv'})") is None


def test_compat_says_control_read_or_shadow_without_guessing():
    proven = _eval("c.compat({pump:'thermia',battery:'solax',car:'tesla',charger:'easee',meter:'tibber'})")
    assert proven == {
        "overview": True, "pump": "control", "battery": "control",
        "car": "control", "charger": "control", "meter": "read",
    }
    careful = _eval("c.compat({pump:'sigrin',battery:'solaredge',car:'polestar',charger:'ocpp',meter:'none'})")
    assert careful["overview"] is False
    assert careful["pump"] == "shadow"
    assert careful["battery"] == "read"
    assert careful["car"] == "read"
    assert careful["charger"] == "shadow"
    unknown = _eval("c.compat({pump:'other',battery:'other',car:'none',charger:'none',meter:'p1'})")
    assert unknown["pump"] == "unknown" and unknown["battery"] == "read" and unknown["overview"] is True


def test_every_language_page_has_the_templates_and_the_check():
    for lang in LANGS:
        path = DOCS / "index.html" if lang == "sv" else DOCS / lang / "index.html"
        html = path.read_text(encoding="utf-8")
        assert 'id="composePlatforms"' in html, lang
        assert 'data-platform="proxmox-lxc.sh"' in html, lang
        assert 'id="compatForm"' in html and 'id="compatOut"' in html, lang
        assert "EnergyWizard" in html
        # data-lines måste gå att läsa som JSON i webbläsaren
        start = html.index('id="compatOut"')
        chunk = html[start:start + 1200]
        raw = chunk.split("data-lines='", 1)[1].split("'", 1)[0]
        labels = json.loads(raw.replace("&#39;", "'"))
        assert labels["shadow"] and labels["honest"]
