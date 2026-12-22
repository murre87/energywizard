"""#480: bygg/granska varje release-bild en gång, promota exakt artefakten.

Före: docker.yml körde tester.yml inklusive security.yml (sex byggen/granskningar)
och byggde/granskade sedan samma bilder en gång till. Nu granskas exakt de bilder
som publiceras, en gång, och latest/dev flyttas först när allt är grönt.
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


def test_main_dubbelbygger_inte_security_bilderna():
    docker = workflow("docker.yml")["jobs"]
    assert docker["tester"]["with"]["image_security"] == "false"
    tester = workflow("tester.yml")
    # Standard är på: PR/grenar och schedule granskar fortfarande alla sex bilder.
    inputs = tester["on"]["workflow_call"]["inputs"]
    assert inputs["image_security"]["default"] == "true"
    assert "inputs.image_security != false" in tester["jobs"]["security"]["if"]


def test_telemetri_granskas_men_publiceras_inte_pa_main():
    job = workflow("docker.yml")["jobs"]["telemetri-granskning"]
    assert job["needs"] == "tester"
    assert job["permissions"] == {"contents": "read"}
    steps = job["steps"]
    assert steps[-1]["uses"] == "./.github/actions/audit-image"
    assert not any("login-action" in s.get("uses", "") for s in steps)
    assert not any("docker push" in s.get("run", "") for s in steps)


def test_bygg_pushar_bara_commit_taggen_efter_granskning():
    steps = workflow("docker.yml")["jobs"]["bygg"]["steps"]
    audit = next(i for i, s in enumerate(steps)
                 if s.get("uses") == "./.github/actions/audit-image")
    push = next(i for i, s in enumerate(steps) if "docker push" in s.get("run", ""))
    assert audit < push
    run = steps[push]["run"]
    assert ":latest" not in run and ":dev" not in run
    assert "$EW_IMAGE:$EW_COMMIT" in run


def test_promotering_kraver_alla_bilder_och_bygger_inget_om():
    jobs = workflow("docker.yml")["jobs"]
    promo = jobs["allt-i-ett"]
    assert set(promo["needs"]) == {"bygg", "allt-i-ett-bygg", "telemetri-granskning"}
    run = "\n".join(s.get("run", "") for s in promo["steps"])
    # Alla artefakter kontrolleras innan någon kanal flyttas (failed gate = ingen publicering).
    assert run.index("imagetools inspect") < run.index("imagetools create")
    for img in ("energywizard-ewapp", "energywizard-smartbox",
                "energywizard-webdashboard", "energywizard"):
        assert img in run
    assert "docker build " not in run.replace("docker buildx", "")
    # Tilläggets versionstagning sker först efter promoteringen.
    assert jobs["tillagg"]["needs"] == "allt-i-ett"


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
