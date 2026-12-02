"""Tidslinjens "nu"-linje och skuggning av framtiden: x-axeln är en kategoriaxel med bara klockslag ("14") som etiketter,
och de upprepas över dygnen. ECharts slår upp en etikett till dess sista förekomst, så med etiketten hamnade nu-linjen och
skuggningen ett eller två dygn för långt fram. Positionen ska ges som index (fix från Lars Frisk)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = (Path(__file__).resolve().parents[1] / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")


def timeline_body():
    start = APP.index("function timelineChart(")
    end = APP.index("\nfunction ", start + 1)
    return APP[start:end]


def test_markeringarna_slår_inte_upp_klockslagsetiketten():
    body = timeline_body()
    assert "xAxis: labels[" not in body
    assert "data: [{ xAxis: nowIdx }]" in body


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_skuggningen_börjar_på_nu_index_även_när_klockslagen_upprepas():
    m = re.search(r"(const futArea = .*?;)\n", timeline_body())
    assert m, "futArea-uttrycket finns inte i app.js"
    labels = [f"{h:02d}" for _ in range(3) for h in range(24)]
    code = "const labels = %s, n = labels.length, nowIdx = 14;\n%s\nconsole.log(JSON.stringify(futArea));" % (json.dumps(labels), m.group(1))
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    (start, end), = json.loads(out.stdout)
    assert start["xAxis"] == 14
    assert end["xAxis"] == 71
