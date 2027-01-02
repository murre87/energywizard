"""#774: Bil och Hus scrollar när innehållet inte får plats. fit() lägger inte på
t1–t5 där, så Resplan/Auto/Lås, priskortet och tillsatsvarningen inte tas bort.
Husets rutnät får innehållshöjd i stället för att dela en fast höjd."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_hus_rutor_far_innehallshojd_nar_sidan_scrollar():
    css = open(os.path.join(ROOT, "ewapp", "static", "stram.css"), encoding="utf-8").read()
    assert ".page.tscroll .grid2 { flex:none; height:auto; grid-auto-rows:auto; }" in css
    assert ".page.tscroll .chips.crowline { flex-wrap:wrap; }" in css


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for mobile UI checks")
def test_bil_och_hus_scrollar_utan_krympsteg():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_batch1.cjs"],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
