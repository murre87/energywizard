"""#480: bygg/granska varje release-bild en gång, promota exakt artefakten.

Workflow-delen av #480 (bygg/granska en gång, promota exakt artefakten) kräver
workflows-behörighet som GitHub-appen saknar; den ligger som färdig patch och
testerna för den följer med patchen.
Pillow-delen: advisory GHSA-rr9w-vmjp-9cg9 (2026-12-22, fix ej släppt) gjorde
ewapp/addon röda; Pillow används bara för ikongenerering vid bygge och ska inte
finnas i körtid.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return yaml.load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"),
                     Loader=yaml.BaseLoader)


def test_pillow_finns_bara_vid_bygge_inte_i_kortid():
    for f in ("ewapp/Dockerfile", "ewapp/Dockerfile.dhi", "ha-addon/smartbox/Dockerfile"):
        text = (ROOT / f).read_text(encoding="utf-8")
        for line in text.splitlines():
            if "pillow" in line.lower() and not line.strip().startswith("#"):
                assert "make_icons" in line and "pip uninstall -y pillow" in line, (f, line)
    # Ingen körtidskod importerar PIL; bara ikongeneratorn.
    for base in ("ewapp", "webdashboard", "smartbox"):
        for py in (ROOT / base).rglob("*.py"):
            if py.name == "make_icons.py":
                continue
            assert "import PIL" not in py.read_text(encoding="utf-8", errors="ignore"), py
