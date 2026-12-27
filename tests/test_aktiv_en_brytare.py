"""EN brytare (Emil 2026-12-27): "Ska vi verkligen ha skarp och moln
som 2 saker. De borde vara samma sak. Om de inte kör moln så kör de
skuggläge."

Bevisar invarianten i webdashboardens endpoints: opt-out (stäng av
aktiv styrning) sätter skuggläge, opt-in slår aldrig på skarpt själv,
gäst kan inte ändra något. Plus UI: en pill, inga separata molnknappar.
"""
import asyncio
import importlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webdashboard"))
sys.path.insert(0, str(ROOT / "smartbox"))


def _app():
    for k, v in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"),
                 ("POSTGRES_DB", "d")):
        os.environ.setdefault(k, v)
    sys.modules.pop("app", None)
    cwd = os.getcwd()
    os.chdir(ROOT / "webdashboard")
    try:
        return importlib.import_module("app")
    finally:
        os.chdir(cwd)


def _isolated(mod, tmp_path, monkeypatch, role="owner"):
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH",
                        str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(mod.AUTH, "session", lambda request: (role, role))
    return ew_settings


def test_opt_out_satter_skugglage(tmp_path, monkeypatch):
    mod = _app()
    ew_settings = _isolated(mod, tmp_path, monkeypatch)
    ew_settings.update(shadow_mode=None, planner_opt_out=False,
                       planner_token="x")
    out = asyncio.run(mod.planner_opt_out(object()))
    assert out["ok"] is True and out["shadow"] is True
    assert ew_settings.get("shadow_mode") is True
    choice = ew_settings.get("shadow_choice") or {}
    assert choice.get("mode") == "shadow"
    assert choice.get("via") == "planner_opt_out"
    assert choice.get("explicit") is True
    assert ew_settings.get("planner_opt_out") is True


def test_opt_in_slar_inte_pa_skarpt(tmp_path, monkeypatch):
    mod = _app()
    ew_settings = _isolated(mod, tmp_path, monkeypatch)
    ew_settings.update(shadow_mode=True, planner_opt_out=True)
    import planner_auto
    monkeypatch.setattr(
        planner_auto, "opt_in",
        lambda: {"connected": True, "status": "waiting"})
    out = asyncio.run(mod.planner_opt_in(object()))
    assert out["ok"] is True
    # Molnet på, men skuggläget ligger kvar tills verifieringen.
    assert ew_settings.get("shadow_mode") is True


def test_gast_kan_inte_stanga_av(tmp_path, monkeypatch):
    mod = _app()
    ew_settings = _isolated(mod, tmp_path, monkeypatch, role="guest")
    ew_settings.update(shadow_mode=None, planner_opt_out=False)
    out = asyncio.run(mod.planner_opt_out(object()))
    assert out.status_code == 403
    assert not ew_settings.get("shadow_mode")
    assert ew_settings.get("planner_opt_out") is False


def test_ui_en_pill_inga_molnknappar():
    ver = (ROOT / "webdashboard/static/verification.js").read_text("utf-8")
    idx = (ROOT / "webdashboard/static/index.html").read_text("utf-8")
    wd = (ROOT / "webdashboard/static/app.js").read_text("utf-8")
    ew = (ROOT / "ewapp/static/app.js").read_text("utf-8")
    assert "cloudbtn" not in ver and "cloudbtn" not in idx
    assert 'tr("Aktiv styrning på")' in ver and 'tr("Skuggläge")' in ver
    assert "api/planner/status" in ver  # pillen kräver moln aktivt
    for src in (wd, ew):
        assert "Stäng av molnplaneringen" not in src
        assert "Slå på molnplaneringen" not in src
        assert "Stäng av aktiv styrning" in src
        assert "Slå på aktiv styrning" in src
        assert "Skuggläge gäller tills du slår på aktiv styrning." in src
    # ewapp-brytaren vänd: Aktiv styrning, på = ej skuggläge + moln.
    assert 'aria-label="Aktiv styrning"' in ew
