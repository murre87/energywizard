"""#1119: premiumplaneringen ska märkas ärligt - arbetar bara när en färsk
plan faktiskt räknats, annars väntar/misslyckades/pausad och lokal grund."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import planner_status

NOW = datetime(2026, 12, 21, 17, 45, tzinfo=timezone.utc)


def _status(store, env=None, **kw):
    return planner_status.cloud_status(
        lambda key, default=None: store.get(key, default),
        environ=env or {}, now=NOW, **kw)


def _premium(**extra):
    return {"planner_token": "t", "planner_mode": "remote",
            "planner_status": "active", "planner_email": "a@b.se", **extra}




def _stamped(decision, wire):
    """Fejkplaneraren stämplar kontraktkuvertet som den riktiga."""
    import plan_contract
    req = (wire or {}).get("contract") or {}
    return plan_contract.stamp(decision, "1.0", "1.8.0",
                               req.get("request_id"))

def test_arbetar_bara_med_farsk_plan():
    out = _status(_premium(planner_last_ok_at=(NOW - timedelta(minutes=4)).isoformat(),
                           planner_last_ok_mode="remote"))
    assert out["state"] == "working" and out["active"] is True
    assert out["last_ok_at"] is not None and out["registered"] is True


def test_ingen_plan_an_ar_vantar_inte_arbetar():
    out = _status(_premium())
    assert out["state"] == "waiting" and out["last_ok_at"] is None


def test_nyare_fel_vinner_over_gammal_plan():
    out = _status(_premium(
        planner_last_ok_at=(NOW - timedelta(minutes=10)).isoformat(),
        planner_last_ok_mode="remote",
        planner_last_fallback_at=(NOW - timedelta(minutes=2)).isoformat(),
        planner_last_fallback_mode="remote",
        planner_last_fallback_why="http"))
    assert out["state"] == "failed" and out["last_fallback_why"] == "http"


def test_gammal_plan_ar_stale_inte_arbetar():
    out = _status(_premium(planner_last_ok_at=(NOW - timedelta(hours=3)).isoformat(),
                           planner_last_ok_mode="remote"))
    assert out["state"] == "stale"


def test_startar_utan_plan():
    out = _status(_premium(
        planner_last_fallback_at=(NOW - timedelta(minutes=1)).isoformat(),
        planner_last_fallback_mode="remote",
        planner_last_fallback_why="starting"))
    assert out["state"] == "starting"


def test_bevis_fran_annat_lage_galler_inte():
    # En jämförelse i skuggläge bevisar inte att premium styr nu.
    out = _status(_premium(planner_last_ok_at=(NOW - timedelta(minutes=2)).isoformat(),
                           planner_last_ok_mode="shadow"))
    assert out["state"] == "waiting" and out["last_ok_at"] is None


def test_skuggjamforelse_och_paus_och_gratis():
    out = _status({"planner_token": "t", "planner_mode": "shadow",
                   "planner_last_ok_at": (NOW - timedelta(minutes=3)).isoformat(),
                   "planner_last_ok_mode": "shadow"})
    assert out["state"] == "shadow_working" and out["active"] is False

    out = _status(_premium(planner_status="payment_required",
                           planner_last_ok_at=(NOW - timedelta(minutes=3)).isoformat(),
                           planner_last_ok_mode="remote"))
    assert out["state"] == "payment_required" and out["active"] is False

    out = _status({})
    assert out["state"] == "inactive" and out["registered"] is False


def test_premium_admin_utan_token_och_env_ar_arbetar_inte_saljkort():
    # Emil 2026-12-24: premium_admin i delade /data, ingen planner_token,
    # ewapp-processen saknar EW_PLANNER_* som smartbox/WD har. App och WD
    # ska läsa samma källa (ew_settings) och visa arbetar, aldrig grunden.
    out = _status({"premium_admin": True, "planner_status": "active",
                   "planner_last_ok_at": (NOW - timedelta(minutes=2)).isoformat(),
                   "planner_last_ok_mode": "remote"}, env={})
    assert out["state"] == "working" and out["active"] is True
    assert out["admin"] is True and out["entitled"] is True
    assert out["plan"] == "owner" and out["registered"] is True
    # Samma hus, annan processmiljö: exakt samma svar (synk app/WD).
    out2 = _status({"premium_admin": True, "planner_status": "active",
                    "planner_last_ok_at": (NOW - timedelta(minutes=2)).isoformat(),
                    "planner_last_ok_mode": "remote"},
                   env={"EW_PLANNER_MODE": "remote", "EW_PLANNER_URL": "https://x"})
    assert out2["state"] == out["state"] == "working"


def test_admin_vip_beta_ser_aldrig_salj_eller_pauskort():
    for store in ({"premium_admin": True},
                  {"portal_signup": {"plan": "vip", "api_key": "k",
                                     "email": "anton@example.se"},
                   "planner_status": "payment_required"},
                  {"portal_signup": {"plan": "beta_free", "api_key": "k"},
                   "planner_status": "payment_required"}):
        out = _status(store, env={})
        assert out["entitled"] is True
        assert out["state"] not in ("inactive", "payment_required")


def test_utan_rattighet_ar_fortfarande_grunden():
    out = _status({}, env={})
    assert out["state"] == "inactive" and out["entitled"] is False


def test_husets_skugglage_foljer_med():
    assert _status(_premium(), shadow_house=True)["shadow_house"] is True
    assert _status(_premium())["shadow_house"] is False


def test_record_evidence_sparar_bara_tid_lage_och_kategori():
    saved = {}
    planner_status.record_evidence("ok", "remote", now=NOW,
                                   update=lambda **kw: saved.update(kw))
    assert saved == {"planner_last_ok_at": NOW.isoformat(),
                     "planner_last_ok_mode": "remote"}
    planner_status.record_evidence("fallback", "remote",
                                   why="HTTPError: HTTP 500: hemlig kropp", now=NOW,
                                   update=lambda **kw: saved.update(kw))
    assert saved["planner_last_fallback_why"] == "http"
    assert "hemlig" not in str(saved)


def test_bryggan_sparar_bevis_vid_svar_och_fallback(monkeypatch):
    import planner_bridge

    evidence = []
    monkeypatch.setattr(planner_status, "record_evidence",
                        lambda kind, mode, why=None: evidence.append((kind, mode, why)))

    class Engine:
        def evaluate(self, state):
            return {"pump_target_temp": 21.0, "log": []}

    ok = planner_bridge.Bridge(mode="remote", url="https://x", token="t",
                               post=lambda path, wire: _stamped({"pump_target_temp": 20.0, "log": []}, wire),
                               clock=lambda: 1000.0, echo=lambda *a: None)
    ok._set_planner_status = lambda s: None
    ok.evaluate(Engine(), {"current_price": 1.0})
    assert evidence == [("ok", "remote", None)]

    def boom(path, wire):
        raise RuntimeError("nere")

    bad = planner_bridge.Bridge(mode="remote", url="https://x", token="t",
                                post=boom, clock=lambda: 2000.0, echo=lambda *a: None)
    bad._set_planner_status = lambda s: None
    res = bad.evaluate(Engine(), {"current_price": 1.0})
    assert res["pump_target_temp"] == 21.0          # lokal grund styr varvet
    assert evidence[-1][0] == "fallback"


def test_remsan_finns_i_webb_och_mobil():
    wd = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    ew = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    for src in (wd, ew):
        assert "premiumStripHtml" in src
        assert "Premiumplaneringen arbetar" in src
        assert "den är inte låst" in src
        assert "planner.entitled" in src  # entitled ser aldrig säljkortet
        assert "MPC" not in src.split("premiumStripHtml")[1].split("function ")[0]
    assert 'mountPlan("planslot", d.planner_cloud)' in wd
    assert "premiumStripHtml(PL.planner_cloud)" in ew
