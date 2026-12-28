"""Emil 2026-12-28 "Som mock exakt": hela appen = mocken (scripts/test_ewapp_exakt_mock.cjs)."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required for UI checks")
def test_ewapp_exakt_mock():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_exakt_mock.cjs"],
        cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
