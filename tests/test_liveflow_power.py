"""Emil 2026-12-04: varje ruta i "Just nu" visar effekten i W, och texten krockar inte (scripts/test_liveflow_power.cjs)."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for UI checks")
def test_liveflow_power():
    result = subprocess.run(
        ["node", "scripts/test_liveflow_power.cjs"],
        cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
