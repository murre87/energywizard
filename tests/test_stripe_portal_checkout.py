"""Stripe-sessioner i app/WD via planeraren (Emil 2026-12-30).

Köpknapparna skapar checkout-session kopplad till huset,
kundportalknappen öppnar portalen direkt utan e-postkod.
Betalande ser portal, aldrig köpknappar (ingen dubbelköp).
"""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ew_settings  # noqa: E402
import planner_status  # noqa: E402
import portal_signup as ps  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})


class _Resp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self.ok = status < 400
        self._payload = payload or {}

    def json(self):
        return self._payload


def test_checkout_session_med_husnyckel(monkeypatch):
    ew_settings.update(planner_token="husnyckel-hemlig")
    seen = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.update(url=url, json=json, headers=headers)
        return _Resp(200, {"url": "https://checkout.stripe.com/x"})

    monkeypatch.setattr(ps.requests, "post", fake_post)
    out = ps.billing_checkout("yearly", "https://hem.example/ok",
                              "https://hem.example/avbryt")
    assert out == {"ok": True, "url": "https://checkout.stripe.com/x"}
    assert seen["url"].endswith("/billing/checkout")
    assert seen["json"]["interval"] == "yearly"
    assert seen["headers"]["Authorization"] == "Bearer husnyckel-hemlig"
    assert "husnyckel-hemlig" not in str(out)


def test_portal_session_och_felkod(monkeypatch):
    ew_settings.update(planner_token="husnyckel")
    monkeypatch.setattr(
        ps.requests, "post",
        lambda *a, **k: _Resp(404, {"error": "no_stripe_customer"}))
    out = ps.billing_portal("https://hem.example/")
    assert out == {"ok": False, "error": "no_stripe_customer"}


def test_utan_husnyckel_ingen_session(monkeypatch):
    monkeypatch.setattr(
        ps.requests, "post",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("ska inte anropas")))
    assert ps.billing_checkout("monthly", "https://a.se", "https://a.se")["error"] == "no_house_key"
    assert ps.billing_checkout("weekly", "https://a.se", "https://a.se")["error"] == "bad_interval"
    assert ps.billing_portal("javascript:alert(1)")["error"] == "bad_url"


def test_status_betalande_har_portal_inte_kop():
    settings = {
        "planner_token": "x", "planner_mode": "remote",
        "planner_billing": {"billing_plan": "pro", "billing_status": "active",
                            "has_subscription": True, "cancel_at": None},
    }
    st = planner_status.cloud_status(settings.get, environ={})
    assert st["paying"] is True and st["has_subscription"] is True
    settings["planner_billing"]["billing_status"] = "canceled"
    st = planner_status.cloud_status(settings.get, environ={})
    assert st["paying"] is False and st["has_subscription"] is True


@pytest.mark.parametrize("rel", ["ewapp/static/app.js",
                                 "webdashboard/static/app.js"])
def test_frontend_sessionknappar_och_fallback(rel):
    js = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    # Köpknappar skapar session, betalningslänken är fallback.
    assert 'data-premium-buy="${interval}"' in js
    assert 'data-fallback="${href}"' in js
    assert 'post("api/billing/checkout"' in js
    assert 'post("api/billing/portal"' in js
    assert "already_subscribed" in js
    # Betalande: Hantera Premium, sälj-/påminnelsekort dolda.
    assert "data-premium-portal" in js
    assert "premiumManageHtml" in js
    assert "planner.has_subscription) return" in js
    # Generisk portallänk som ärlig fallback.
    assert "billing.stripe.com/p/login/" in js


@pytest.mark.parametrize("rel", ["ewapp/static/app.js",
                                 "webdashboard/static/app.js"])
def test_premiumkort_aplus(rel):
    """A+-designen (Emil 2026-12-30): besparing överst märkt
    uppskattad/verifierad, ärlig tidslinje om e-postkravet,
    ingen planbytes-text (ej aktiverat i Stripe)."""
    js = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    assert "premiumHeadHtml" in js
    assert "Provperiod till" in js
    assert "krävs efter provperioden" in js
    assert "verifierat snitt sparat per månad" in js
    assert "uppskattat snitt sparat per månad" in js
    assert "Förnyas automatiskt tills du säger upp själv i kundportalen" in js
    assert "Hantera prenumeration" in js
    # Planbyte är inte aktiverat i Stripe-portalen: aldrig lova det.
    assert "byt till årspris" not in js.lower()
    assert "byt plan" not in js.lower()
