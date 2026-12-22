"""Laddtid ewapp (2026-12-22): Hem blockeras inte av savings, statiska filer
gzipas och cachas med versionsparameter, cachad data visas vid kallstart,
och daily_rows/money_rows (<= 40 dygn) cachas 5 minuter i savings.py."""
import gzip
import importlib.util
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def test_ewapp_laddtid_js():
    result = subprocess.run(["node", "scripts/test_ewapp_laddtid.cjs"], cwd=ROOT,
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


def _ewapp():
    os.environ.setdefault("POSTGRES_USER", "u")
    os.environ.setdefault("POSTGRES_PASSWORD", "p")
    os.environ.setdefault("POSTGRES_DB", "d")
    os.environ.setdefault("DASHBOARD_PASSWORD", "test")
    os.environ.setdefault("EW_NO_WATCH", "1")
    from starlette.staticfiles import StaticFiles
    original = StaticFiles.__init__

    def quiet(self, *args, **kwargs):
        original(self, *args, **{**kwargs, "check_dir": False})

    StaticFiles.__init__ = quiet
    cwd = os.getcwd()
    os.chdir(ROOT / "ewapp")
    try:
        spec = importlib.util.spec_from_file_location("ewapp_laddtid", ROOT / "ewapp" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def _req(headers=None, query=None):
    return SimpleNamespace(headers=headers or {}, query_params=query or {})


def test_statiskt_gzip_och_versionscache():
    ew = _ewapp()
    os.chdir(ROOT / "ewapp")
    try:
        # Utan version: gzip + no-cache + ETag.
        r = ew.appjs(_req({"accept-encoding": "gzip"}))
        assert r.headers["content-encoding"] == "gzip"
        assert r.headers["cache-control"] == "no-cache"
        raw = (ROOT / "ewapp" / "static" / "app.js").read_bytes()
        assert gzip.decompress(r.body) == raw
        assert len(r.body) < len(raw) // 2
        # Med rätt version: lång immutable-cache.
        r2 = ew.appjs(_req({"accept-encoding": "gzip"}, {"v": ew.VERSION}))
        assert "immutable" in r2.headers["cache-control"]
        assert "max-age=31536000" in r2.headers["cache-control"]
        # Fel version får aldrig immutable.
        r3 = ew.appjs(_req({}, {"v": "gammal"}))
        assert r3.headers["cache-control"] == "no-cache"
        assert "content-encoding" not in r3.headers
        # ETag -> 304.
        r4 = ew.appjs(_req({"accept-encoding": "gzip", "if-none-match": r.headers["etag"]}))
        assert r4.status_code == 304
        # gzip;q=0 respekteras.
        assert ew._accepts_gzip(_req({"accept-encoding": "gzip;q=0"})) is False
        assert ew._accepts_gzip(_req({"accept-encoding": "br, gzip"})) is True
        # Index pekar ut versionerade filer och cachas aldrig självt.
        idx = ew.index(_req({}))
        html = idx.body.decode()
        assert f'app.js?v={ew.VERSION}"' in html
        assert f'style.css?v={ew.VERSION}"' in html
        assert f'i18n/i18n.js?v={ew.VERSION}"' in html
        assert idx.headers["cache-control"] == "no-cache"
    finally:
        os.chdir(ROOT)


def test_i18n_gzip_entry():
    import i18n_routes
    raw, gz, etag = i18n_routes._entry(ROOT / "smartbox" / "i18n" / "en.json")
    assert gz is not None and len(gz) < len(raw) // 3
    assert gzip.decompress(gz) == raw


def test_savings_rows_cache_5_min(monkeypatch):
    import savings
    savings._rows_cache.clear()
    calls = {"daily": 0, "money": 0}

    def fake_daily(conn, days, min_hours):
        calls["daily"] += 1
        return [{"day": "2026-12-22", "saved_kr": 1.0}]

    def fake_money(conn, days):
        calls["money"] += 1
        return [{"day": "2026-12-22", "net": 2.0}]

    monkeypatch.setattr(savings, "_daily_rows", fake_daily)
    monkeypatch.setattr(savings, "_money_rows", fake_money)
    a = savings.daily_rows(None, days=40)
    a[0]["saved_kr"] = 999  # mutering får inte förgifta cachen
    b = savings.daily_rows(None, days=40)
    assert calls["daily"] == 1
    assert b[0]["saved_kr"] == 1.0
    savings.money_rows(None, days=40)
    savings.money_rows(None, days=40)
    assert calls["money"] == 1
    # 1 dygn (HA-sensorn idag) och hela historiken cachas inte här.
    savings.daily_rows(None, days=1, min_hours=1)
    savings.daily_rows(None, days=1, min_hours=1)
    savings.daily_rows(None, days=4000)
    savings.daily_rows(None, days=4000)
    assert calls["daily"] == 5
    # Efter TTL räknas det om.
    for key in list(savings._rows_cache):
        t, rows = savings._rows_cache[key]
        savings._rows_cache[key] = (t - savings.ROWS_TTL_S - 1, rows)
    savings.daily_rows(None, days=40)
    assert calls["daily"] == 6
    savings._rows_cache.clear()
