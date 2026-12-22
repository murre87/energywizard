"""#986: anonym felrapportering (Emil 2026-12-19: på från början, 90 dagar, befintlig telemetri).

Klienten skickar bara {code, equipment} ur fasta listor, utrustningstyper, version och elområde, från ett
eget slumpat id. Ingenting skickas förrän innehållet visats. Av raderar id:t. Samlaren kräver exakt schema,
signatur, och har tak per id och för nya id:n. Rådata rensas efter 90 dagar."""
import hashlib
import hmac
import importlib.util
import json
import pathlib
from datetime import datetime, timedelta, timezone

import pytest

import ew_settings
import genomlysning

ROOT = pathlib.Path(__file__).resolve().parent.parent
T0 = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
CFG = {"house_id": "storgatan-12", "heat_pump": {"enabled": True, "entities": {"indoor": "sensor.vardagsrum_bp6013"}},
       "spa": {"enabled": True}, "evs": [{"name": "Kia", "entities": {"soc": "sensor.kia_soc"}}]}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(genomlysning, "_last_pending", None)
    return tmp_path


def _send(now, findings=None, status=200):
    sent = []

    def post(raw, sig):
        sent.append((raw, sig))
        return status
    r = genomlysning.maybe_send(CFG, now=now, post=post, version="1.2.3", price_area="SE3",
                                findings=findings if findings is not None else
                                [{"code": "command_rejected_by_ha", "equipment": "climate", "service": "set_temperature", "count": 76},
                                 {"code": "spa_enabled_without_entities", "equipment": "spa"},
                                 {"code": "bp6013_okänd", "equipment": "spa"}])
    return r, sent


def test_inget_skickas_forran_innehallet_visats(settings):
    r, sent = _send(T0)
    assert r == "not_shown" and sent == []
    p = genomlysning.preview()
    assert p == {"findings": [{"code": "command_rejected_by_ha", "equipment": "ha"},
                              {"code": "spa_enabled_without_entities", "equipment": "spa"}],
                 "equipment": ["ev", "heat_pump", "spa"], "version": "1.2.3", "price_area": "SE3"}


def test_skickar_exakt_det_som_visats_en_gang_per_dygn(settings):
    _send(T0)
    genomlysning.mark_shown(T0)
    r, sent = _send(T0 + timedelta(minutes=1))
    assert r == "sent" and len(sent) == 1
    raw, sig = sent[0]
    body = json.loads(raw)
    key = body.pop("key")                       # första gången: nyckeln för signaturen följer med
    hid = body.pop("id")
    assert len(hid) == 32 and hid != ew_settings.get("telemetry_id")
    assert body == genomlysning.preview()
    assert sig == hmac.new(bytes.fromhex(key), raw, hashlib.sha256).hexdigest()
    for bad in ("storgatan", "bp6013", "kia", "set_temperature", '"count"', '"service"', "sensor.", "climate"):
        assert bad not in raw.decode().lower()
    r, sent = _send(T0 + timedelta(hours=5))
    assert r == "sent_recently" and sent == []
    r, sent = _send(T0 + timedelta(hours=25))
    assert r == "sent" and "key" not in json.loads(sent[0][0])    # mottagen: nyckeln skickas inte igen


def test_av_raderar_id_och_ett_nytt_skapas_vid_pa(settings):
    genomlysning.mark_shown(T0)
    _send(T0)
    old = ew_settings.get("genomlysning_id")
    genomlysning.set_enabled(False)
    assert ew_settings.get("genomlysning_id") is None and genomlysning.enabled() is False
    r, sent = _send(T0 + timedelta(days=2))
    assert r == "off" and sent == []
    genomlysning.set_enabled(True)
    r, sent = _send(T0 + timedelta(days=3))
    assert r == "sent" and json.loads(sent[0][0])["id"] != old


def test_okant_id_hos_samlaren_skickar_nyckeln_igen(settings):
    genomlysning.mark_shown(T0)
    _send(T0)
    r, _ = _send(T0 + timedelta(days=1), status=409)
    assert r == "failed:409" and not ew_settings.get("genomlysning_registered")
    _, sent = _send(T0 + timedelta(days=2))
    assert "key" in json.loads(sent[0][0])


# ---- Samlaren ---------------------------------------------------------------------------------------------------
class _Req:
    def __init__(self, raw=b"", headers=None):
        self._raw, self.headers, self.cookies = raw, headers or {}, {}

    async def body(self):
        return self._raw


class _Client:
    """Anropar samlarens funktioner direkt (CI har inte httpx för TestClient)."""
    def __init__(self, mod):
        self.mod = mod

    def post(self, raw, sig):
        import asyncio
        r = asyncio.run(self.mod.ingest_genomlysning(_Req(raw, {"x-ew-signature": sig})))
        return _Resp(r)

    def groups(self, token=None):
        import asyncio
        return _Resp(asyncio.run(self.mod.genomlysning_groups(_Req(headers={"X-Stats-Token": token} if token else {}), days=7)))


class _Resp:
    def __init__(self, r):
        if isinstance(r, dict):
            self.status_code, self._j = 200, r
        else:
            self.status_code, self._j = r.status_code, json.loads(r.body)

    def json(self):
        return self._j


@pytest.fixture
def collector(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("STATS_TOKEN", "hemlig")
    spec = importlib.util.spec_from_file_location("collector_986", ROOT / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return _Client(mod), mod


def _post(client, body, key):
    raw = json.dumps(body).encode()
    return client.post(raw, hmac.new(bytes.fromhex(key), raw, hashlib.sha256).hexdigest())


BODY = {"id": "a" * 32, "findings": [{"code": "spa_enabled_without_entities", "equipment": "spa"}],
        "equipment": ["spa"], "version": "1.2.3", "price_area": "SE3"}
KEY = "b" * 64


def test_samlaren_tar_emot_och_aggregerar_utan_id(collector):
    c, _ = collector
    assert _post(c, BODY | {"key": KEY}, KEY).json() == {"ok": True}
    assert _post(c, dict(BODY, id="c" * 32, key="d" * 64), "d" * 64).status_code == 200
    assert c.groups().status_code == 403
    g = c.groups("hemlig").json()
    assert g["houses_reporting"] == 2 and g["retention_days"] == 90
    assert g["groups"] == [{"code": "spa_enabled_without_entities", "equipment": "spa", "houses": 2, "versions": ["1.2.3"], "issue": 986}]
    assert "a" * 32 not in json.dumps(g)


def test_samlaren_kraver_signatur_och_schema(collector):
    c, _ = collector
    assert _post(c, BODY, KEY).status_code == 409                          # okänt id utan nyckel
    assert _post(c, BODY | {"key": KEY}, "e" * 64).status_code == 401      # fel signatur
    assert _post(c, BODY | {"key": KEY}, KEY).status_code == 200
    raw = json.dumps(BODY).encode()
    assert c.post(raw, "å" * 64).status_code == 401                       # icke-ASCII i signaturen ger inget 500
    assert _post(c, BODY, "e" * 64).status_code == 401                     # någon annan kan inte skriva som id:t
    assert _post(c, BODY | {"key": "e" * 64}, "e" * 64).status_code == 401  # och kan inte byta nyckeln
    for bad in (BODY | {"entity": "sensor.x"},
                dict(BODY, findings=[{"code": "x_y_z", "equipment": "spa", "service": "s"}]),
                dict(BODY, findings=[{"code": "Bad Code!", "equipment": "spa"}]),
                dict(BODY, equipment=["garage"]),
                dict(BODY, price_area="Storgatan 12"),
                dict(BODY, findings=[{"code": "abc", "equipment": "spa"}] * 31)):
        assert _post(c, bad, KEY).status_code == 422, bad


def test_samlaren_tak_per_id_och_rensning_efter_90_dagar(collector):
    c, mod = collector
    for _ in range(5):
        _post(c, BODY | {"key": KEY}, KEY)
    with mod._db() as db:
        assert db.execute("SELECT COUNT(*) FROM gl_reports").fetchone()[0] == mod.GL_PER_ID_PER_DAY
        old = (datetime.now(timezone.utc) - timedelta(days=91)).isoformat()
        db.execute("UPDATE gl_reports SET received_at = ?", (old,))
        db.execute("UPDATE gl_ids SET last_seen = ?, first_seen = ?", (old, old))
    assert _post(c, dict(BODY, id="f" * 32, key=KEY), KEY).status_code == 200
    with mod._db() as db:
        assert db.execute("SELECT COUNT(*) FROM gl_reports").fetchone()[0] == 1
        assert [r[0] for r in db.execute("SELECT id FROM gl_ids")] == ["f" * 32]


def test_samlaren_loggar_ingen_ip_for_felrapporterna(collector):
    import logging
    _, mod = collector
    f = mod._NoGlAccessLog()
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "POST", "/ingest/genomlysning", "1.1", 200), None)
    assert f.filter(rec) is False
    rec2 = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "POST", "/ingest/drivers", "1.1", 200), None)
    assert f.filter(rec2) is True
