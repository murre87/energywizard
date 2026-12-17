"""FastAPI-apparna använder lifespan, inte deprecated on_event (varv 17)."""
import asyncio
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APPS = ("webdashboard/app.py", "ewapp/app.py", "telemetry-collector/app.py")


def test_inga_on_event_kvar():
    for rel in APPS:
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert ".on_event(" not in src, rel
        assert "lifespan=_lifespan" in src, rel


def test_telemetri_lifespan_kor_valkomst(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "telemetry.sqlite3"))
    spec = importlib.util.spec_from_file_location(
        "collector_lifespan", ROOT / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    async def run():
        async with mod._lifespan(mod.app):
            pass
    asyncio.run(run())
    assert "telemetri-samlare är igång" in capsys.readouterr().out
