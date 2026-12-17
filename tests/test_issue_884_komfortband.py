"""#884: komfortbandet (indoor_min/indoor_max) justerbart i webben/appen/yaml.

Förr fanns bandet bara i databasen. Med billigt 23 °C och fabriks­taket 22,5 °C
låg huset normalt runt 23,5 °C, så överhettningsskyddet (gpm Prio 5) slog till
dygnet runt. Nu: kontroller på Värmepump-sidan och i appen (samma
settings-action/SETTING_RULES som billig/dyr), heat_pump.indoor_min/max i
house_config.yaml synkas över fabriksvärdet vid start, och taket ligger alltid
minst billigt + 1 °C (lyfts och sägs rakt ut, avvisas aldrig tyst).
"""
import ast
import asyncio
import importlib.util
import os
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import settings

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src(p):
    return open(os.path.join(ROOT, p), encoding="utf-8").read()


# --- Takregeln -----------------------------------------------------------------

def test_taket_aldrig_under_billigt_plus_en_grad():
    assert settings.effective_indoor_max(22.5, 23.0) == 24.0   # rapportörens hus (#884)
    assert settings.effective_indoor_max(22.5, 22.0) == 23.0
    assert settings.effective_indoor_max(25.0, 22.0) == 25.0   # eget högre tak gäller
    assert settings.effective_indoor_max(None, None) == 22.5   # inget känt: fabriksvärdet
    assert settings.effective_indoor_max("trasigt", 23.0) == 24.0


# --- Start: yaml över fabriksvärde + taklyft -----------------------------------

class _Cur:
    def __init__(self, row, updates):
        self.row, self.updates = row, updates

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        if sql.startswith("UPDATE"):
            self.updates.append(params)

    def fetchone(self):
        return self.row


class _Conn:
    def __init__(self, row, updates):
        self.row, self.updates = row, updates

    def cursor(self):
        return _Cur(self.row, self.updates)

    def commit(self):
        pass


def _run_start(monkeypatch, row, house_cfg):
    updates = []

    @contextmanager
    def fake_db(timeout=None):
        yield _Conn(row, updates)

    monkeypatch.setattr(settings, "get_db", fake_db)
    settings.set_comfort_band_from_house_config(house_cfg)
    return updates


def test_start_lyfter_fabrikstaket_over_billigt(monkeypatch):
    # Rapportören: billigt 23, tak kvar på fabrik 22,5 -> 24 sparas vid uppgradering.
    assert _run_start(monkeypatch, (19.0, 22.5, 23.0), {}) == [(19.0, 24.0)]


def test_start_yaml_galler_over_fabriksvardet(monkeypatch):
    cfg = {"heat_pump": {"indoor_min": 20.0, "indoor_max": 24.5}}
    assert _run_start(monkeypatch, (19.0, 22.5, 22.0), cfg) == [(20.0, 24.5)]


def test_start_yaml_skriver_aldrig_over_andrat_i_webben(monkeypatch):
    cfg = {"heat_pump": {"indoor_min": 20.0, "indoor_max": 24.5}}
    assert _run_start(monkeypatch, (18.5, 24.0, 22.0), cfg) == []   # redan ändrat: orört


def test_start_yaml_far_aldrig_vanda_bandet(monkeypatch):
    cfg = {"heat_pump": {"indoor_min": 23.0, "indoor_max": 23.0}}
    assert _run_start(monkeypatch, (19.0, 22.5, 22.0), cfg) == [(19.0, 23.0)]  # bara taklyftet


def test_start_yaml_utanfor_granserna_ignoreras(monkeypatch):
    cfg = {"heat_pump": {"indoor_min": 5.0, "indoor_max": 40.0}}
    assert _run_start(monkeypatch, (19.0, 22.5, 21.0), cfg) == []   # inget giltigt i filen, taket räcker redan


# --- ewapp: regler + tvärvalidering ---------------------------------------------

def _setting_rules():
    tree = ast.parse(_src("ewapp/app.py"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "SETTING_RULES":
            return ast.literal_eval(node.value)
    raise AssertionError("SETTING_RULES saknas")


def test_ewapp_tar_emot_bandet_med_granser_i_synk_med_motorn():
    r = _setting_rules()
    assert r["indoor_min"] == ("float", *settings.INDOOR_MIN_RANGE, 0.5)
    assert r["indoor_max"] == ("float", *settings.INDOOR_MAX_RANGE, 0.5)


class _Request:
    def __init__(self, body):
        self.body, self.cookies, self.headers = body, {}, {}
        self.client = SimpleNamespace(host="127.0.0.1")

    async def json(self):
        return self.body


@pytest.fixture(scope="module")
def ew():
    with pytest.MonkeyPatch.context() as patch:
        from starlette.staticfiles import StaticFiles
        original_init = StaticFiles.__init__
        patch.setattr(StaticFiles, "__init__", lambda self, *a, **kw: original_init(self, *a, **{**kw, "check_dir": False}))
        patch.setenv("DASHBOARD_PASSWORD", "test-884")
        patch.chdir(os.path.join(ROOT, "ewapp"))
        spec = importlib.util.spec_from_file_location("ewapp_884", os.path.join(ROOT, "ewapp/app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        yield mod


def _fake_ew(ew, monkeypatch, row):
    seen = []

    class Engine:
        def begin(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query, params):
            seen.append((str(query), params))

    monkeypatch.setattr(ew, "ENGINE", Engine())
    monkeypatch.setattr(ew, "logact", lambda *a: None)
    monkeypatch.setattr(ew, "get_settings_row", lambda: dict(row))
    return seen


def test_ewapp_sparar_bandet(ew, monkeypatch):
    seen = _fake_ew(ew, monkeypatch, {"temp_cheap": 23.0, "indoor_min": 19.0, "indoor_max": 22.5})
    out = asyncio.run(ew.set_setting(_Request({"key": "indoor_max", "value": 24.5})))
    assert out == {"ok": True, "value": 24.5}
    assert seen == [("UPDATE system_settings SET indoor_max = :v WHERE id = 1", {"v": 24.5})]


def test_ewapp_avvisar_tak_under_billigt_plus_en(ew, monkeypatch):
    seen = _fake_ew(ew, monkeypatch, {"temp_cheap": 23.0, "indoor_min": 19.0, "indoor_max": 24.0})
    with pytest.raises(HTTPException) as e:
        asyncio.run(ew.set_setting(_Request({"key": "indoor_max", "value": 23.5})))
    assert e.value.status_code == 400 and "24" in e.value.detail and not seen


def test_ewapp_avvisar_golv_over_taket(ew, monkeypatch):
    seen = _fake_ew(ew, monkeypatch, {"temp_cheap": 22.0, "indoor_min": 19.0, "indoor_max": 23.0})
    with pytest.raises(HTTPException) as e:
        asyncio.run(ew.set_setting(_Request({"key": "indoor_min", "value": 23.0})))
    assert e.value.status_code == 400 and not seen


def test_ewapp_hojd_billig_lyfter_taket_och_sager_det(ew, monkeypatch):
    seen = _fake_ew(ew, monkeypatch, {"temp_cheap": 22.0, "indoor_min": 19.0, "indoor_max": 23.0})
    out = asyncio.run(ew.set_setting(_Request({"key": "temp_cheap", "value": 23.0})))
    assert out["ok"] and out["values"] == {"indoor_max": 24.0} and "24" in out["msg"]
    assert [p for _, p in seen] == [{"v": 23.0}, {"v": 24.0}]


def test_ewapp_visar_taket_som_galler(ew, monkeypatch):
    monkeypatch.setattr(ew, "get_settings_row",
                        lambda: {"temp_cheap": 23.0, "indoor_min": None, "indoor_max": 22.5})
    values = ew.get_settings()["values"]
    assert values["indoor_max"] == 24.0 and values["indoor_min"] == 19.0


# --- Webb + app visar kontrollerna ------------------------------------------------

def test_webben_slapper_igenom_och_visar_bandet():
    w = _src("webdashboard/app.py")
    assert '"indoor_min", "indoor_max",' in w                       # settings-action-allowlist
    assert '"indoor_min": _comfort_band(cfg)[0]' in w               # overview skickar bandet
    js = _src("webdashboard/static/app.js")
    for k in ('id="indoormin"', 'id="indoormax"', 'id="savebandbtn"',
              '"indoor_min", lo', '"indoor_max", hi', "Komfortgränser för innetemperaturen"):
        assert k in js, k
    # Mobil: raden är en .numfield (flex-wrap i style.css), aldrig sidscroll.
    assert ".numfield { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }" in _src("webdashboard/static/style.css")


def test_appen_visar_bandet_i_installningarna():
    js = _src("ewapp/static/app.js")
    assert 'row("indoor_min", "Komfortband lägst", "°")' in js
    assert 'row("indoor_max", "Komfortband högst", "°")' in js
    assert "Object.assign(SET.values, r.values)" in js   # taklyftet syns direkt


def test_motorn_laser_bandet_och_synkar_vid_start():
    m = _src("smartbox/main.py")
    assert "set_comfort_band_from_house_config(house_cfg)" in m
    assert "'indoor_max': cfg.get(\"indoor_max\", 22.5)" in m   # gpm-state som förut, nu justerbart
