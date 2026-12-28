"""API:t för inskrivna månader på årets förbrukning (#603). Bara ägaren får skriva, och förhandsgranskning sparar inget."""
import asyncio
import importlib
import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webdashboard"))
sys.path.insert(0, str(ROOT / "smartbox"))
CSV = ("manad;anvant_kwh;kopt_kwh;elbil_kwh;varmepump_kwh;varmvatten_kwh;spabad_kwh;ovrigt_kwh\n"
       "2024-01;1820,5;1640;210;980;140;0;490\n")


def _app():
    for key, value in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"), ("POSTGRES_DB", "d")):
        os.environ.setdefault(key, value)
    sys.modules.pop("app", None)
    cwd = os.getcwd()
    os.chdir(ROOT / "webdashboard")
    try:
        return importlib.import_module("app")
    finally:
        os.chdir(cwd)


class Req:
    def __init__(self, body=None):
        self._b = body or {}

    async def json(self):
        return self._b


def _mod(monkeypatch):
    mod = _app()
    store = {}
    monkeypatch.setattr(mod.ew_settings, "get", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(mod.ew_settings, "update", lambda **kw: store.update(kw))
    mod._store = store
    mod._role = "owner"
    monkeypatch.setattr(mod.AUTH, "session", lambda request: (mod._role, "x"))
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value.execute.side_effect = Exception("ingen databas i testet")
    mod.ENGINE = engine
    return mod


def _body(resp):
    return json.loads(resp.body)


def test_bara_agaren_far_skriva(monkeypatch):
    mod = _mod(monkeypatch)
    mod._role = "guest"
    resp = asyncio.run(mod.api_consumption_year_history(Req({"csv": CSV})))
    assert resp.status_code == 403 and mod._store == {}


def test_felaktig_fil_sparas_inte_och_forhandsgranskning_skriver_inte(monkeypatch):
    mod = _mod(monkeypatch)
    resp = asyncio.run(mod.api_consumption_year_history(Req({"csv": "a;b\n1;2"})))
    assert resp.status_code == 400 and "Saknar kolumn" in _body(resp)["detail"] and mod._store == {}
    preview = asyncio.run(mod.api_consumption_year_history(Req({"csv": CSV, "preview": True})))
    assert preview["rows"] == 1 and preview["first"] == "2024-01" and mod._store == {}


def test_manader_laggs_till_ersatts_och_syns_i_aret(monkeypatch):
    mod = _mod(monkeypatch)
    assert asyncio.run(mod.api_consumption_year_history(Req({"csv": CSV})))["total"] == 1
    other = CSV.replace("2024-01", "2024-02")
    assert asyncio.run(mod.api_consumption_year_history(Req({"csv": other})))["total"] == 2
    assert asyncio.run(mod.api_consumption_year_history(Req({"csv": other, "replace": True})))["total"] == 1
    assert [row["manad"] for row in mod._store["consumption_year"]["history"]] == ["2024-02"]
    out = asyncio.run(mod.api_consumption_year(Req(), 2024))
    assert out["ok"] is True and out["owner"] is True and out["history_months"] == 1
    assert out["csv_columns"][0] == "manad"
    february = out["months"][1]
    assert february["used_kwh"] == 1820.5 and february["bought_kwh"] == 1640.0
    assert february["hot_water_kwh"] == 140.0 and february["spa_kwh"] == 0.0
    assert february["source"] == "entered"
    assert out["months"][0]["source"] is None


def test_arets_forbrukning_skickar_med_om_huset_har_spa(monkeypatch):
    """Utan spabad ska sidan kunna dölja Spabad-raden och -kolumnen. Okänt (None) betyder visa allt."""
    import year_use
    mod = _mod(monkeypatch)
    monkeypatch.setattr(year_use, "load", lambda c, y, history=None: {"months": []})
    for parts, expected in (((None, False, True), False), ((None, True, True), True), ((None, None, None), None)):
        monkeypatch.setattr(mod, "_house_parts", lambda parts=parts: parts)
        assert asyncio.run(mod.api_consumption_year(Req(), 2026))["has_spa"] is expected


def test_bara_agaren_sparar_visningen(monkeypatch):
    mod = _mod(monkeypatch)
    mod._role = "guest"
    resp = asyncio.run(mod.api_consumption_year_view(Req({"hidden": ["ev"]})))
    assert resp.status_code == 403 and "consumption_view" not in mod._store
    mod._role = "owner"
    saved = asyncio.run(mod.api_consumption_year_view(Req({"hidden": ["ev", "garage"], "hidden_extras": ["Server"]})))
    assert saved["ok"] is True and saved["view"]["hidden"] == ["ev"]
    assert mod._store["consumption_view"]["hidden_extras"] == ["Server"]
