"""#1211: System-rutan ska inte se ut som uppladdade planlösningsfoton."""
from pathlib import Path


def test_system_rutan_heter_planernas_ogonblicksbilder():
    src = Path(__file__).resolve().parents[1].joinpath("webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'tile("📸", "Planbilder"' not in src
    assert 'tile("🗂️", "Planernas ögonblicksbilder"' in src
    assert "Planernas ögonblicksbilder" in src
