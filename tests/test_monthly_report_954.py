"""Månadsrapport A Kvittot (#954): fryst arkiv, uppdelning styrning/solel/
Grid Rewards/elstöd separat, A/B/C nettokostnad + snitt + besparing mot
ostyrt, B som skuggsimulering ± osäkerhet, PDF, mail (ärlig kö utan
mailtjänst) och notis den 2:a som bär rätt månad."""
from datetime import date, datetime

import pytest

import ew_settings
import monthly_report as mr


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    for var in ("EW_SMTP_HOST", "EW_SMTP_USER", "EW_SMTP_PASSWORD"):
        monkeypatch.delenv(var, raising=False)


def november(**kw):
    """Riktiga novembersiffror ur #954: nettokostnad 7 576 kr, snitt
    2,612 kr/kWh, styrning 1 286 kr, total besparing exkl elstöd 1 734 kr."""
    base = dict(money={"bought_kwh": 7576 / 2.612, "cost": 7576, "sold_kwh": 0,
                       "income": 0, "net": 7576},
                timing_kr=1286, counted_days=30, solar_self_kr=448)
    base.update(kw)
    return mr.build_report("2026-11", **base)


def test_novemberreferensen_och_uppdelningen():
    rep = november()
    assert rep["steering_kr"] == 1286
    assert rep["total_ex_support_kr"] == 1734
    a, c = rep["scenarios"]["a"], rep["scenarios"]["c"]
    assert a["net_kr"] == 7576 and a["avg_kr_per_kwh"] == 2.612
    assert a["saved_vs_uncontrolled_kr"] == 1286       # styrning, solel separat
    assert c["net_kr"] == 7576 + 1286 and c["saved_vs_uncontrolled_kr"] == 0
    assert [i["key"] for i in rep["items"]] == \
        ["steering", "solar", "grid_rewards", "support"]
    assert rep["frozen"] is True and rep["partial"] is False


def test_elstod_separat_och_okant_ingaar_inte():
    rep = november(support_kr=300, support_status="estimated")
    assert rep["total_kr"] == 1734 + 300
    assert rep["total_ex_support_kr"] == 1734
    okand = november(support_kr=None, support_status="pending")
    assert okand["total_kr"] == 1734 and okand["support_kr"] is None
    assert "Elstöd: okänt" in mr.report_text(okand)


def test_grid_rewards_bara_bekraftad_aldrig_gissad():
    # Bekräftad ersättning dras av A och ingår i totalen, aldrig i styrningen.
    rep = november(grid_rewards_kr=214, tibber_steered=True,
                   ev_shadow={"actual_kr": 500, "optimistic_kr": 380,
                              "conservative_kr": 440, "ev_kwh": 200, "days": 20})
    assert rep["scenarios"]["a"]["net_kr"] == 7576 - 214
    assert rep["steering_kr"] == 1286
    assert rep["total_ex_support_kr"] == 1734 + 214
    # B: utan ersättning, laddningen omprisad till mitten av spannet (410).
    b = rep["scenarios"]["b"]
    assert b["net_kr"] == 7576 - 214 + 214 + (410 - 500)
    assert b["uncertainty_kr"] == 30 + 25              # halva spannet + 5 %
    assert rep["verdict"]["winner"] == "a"             # 124 > 55
    # Okänd ersättning: ingen siffra, ingen B, A drar inte av något.
    okand = november(grid_rewards_kr=None, grid_rewards_unknown=True,
                     tibber_steered=True)
    assert okand["grid_rewards_kr"] is None
    assert okand["scenarios"]["a"]["net_kr"] == 7576
    assert okand["scenarios"]["b"] is None
    assert "gissas aldrig" in okand["verdict"]["text"]


def test_b_for_nara_att_avgora():
    rep = november(grid_rewards_kr=100, tibber_steered=True,
                   ev_shadow={"actual_kr": 500, "optimistic_kr": 300,
                              "conservative_kr": 500, "ev_kwh": 200, "days": 20})
    # B-netto = A + 100 + (400-500) = A, osäkerhet 100+25 -> för nära.
    assert rep["scenarios"]["b"]["net_kr"] == rep["scenarios"]["a"]["net_kr"]
    assert rep["verdict"]["winner"] is None
    assert "För nära att avgöra" in rep["verdict"]["text"]


def test_b_samma_som_a_nar_ew_redan_styrde_bilen():
    rep = november()
    assert rep["scenarios"]["b"]["net_kr"] == rep["scenarios"]["a"]["net_kr"]
    assert "styrde redan bilen" in rep["verdict"]["text"]


def test_skuggsimulering_flyttar_laddenergi_till_billiga_timmar():
    prices = [(h, 3.0 if 17 <= h <= 20 else 1.0 if h < 6 else 2.0) for h in range(24)]
    sim = mr.simulate_ev_shadow([{"ev_kwh": 14, "actual_cost_kr": 42,
                                  "hour_prices": prices, "max_kw": 7}])
    assert sim["optimistic_kr"] == 14.0                # 2 h à 7 kW till 1 kr
    assert sim["conservative_kr"] == 14.0              # natten räcker
    assert mr.simulate_ev_shadow([]) is None
    assert mr.simulate_ev_shadow([{"ev_kwh": 0, "actual_cost_kr": 0,
                                   "hour_prices": prices, "max_kw": 7}]) is None


def test_arkivet_ar_fryst_och_skrivs_aldrig_over():
    rep = november()
    mr.freeze(rep)
    annan = november(timing_kr=9999)
    assert mr.freeze(annan)["steering_kr"] == 1286     # gamla vinner
    assert mr.archived("2026-11")["total_ex_support_kr"] == 1734
    lista = mr.archive_list()
    assert lista[0]["month"] == "2026-11" and lista[0]["label"] == "november 2026"


def test_pdf_ar_riktig_pdf_med_siffrorna():
    pdf = mr.report_pdf(november())
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    assert b"7 576" in pdf and b"november 2026" in pdf


def test_mail_utan_mailtjanst_koas_arligt():
    rep = november()
    out = mr.send_email(rep, "emil@example.se")
    assert out["ok"] is False and out["queued"] is True
    pending = ew_settings.get(mr.PENDING_MAIL_KEY)
    assert pending[0]["month"] == "2026-11"
    with pytest.raises(mr.MonthlyReportError):
        mr.send_email(rep, "inte-en-adress")


def test_mail_via_smtp_med_pdf_bilaga(monkeypatch):
    monkeypatch.setenv("EW_SMTP_HOST", "smtp.example.se")
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port):
            sent["host"] = host

        def starttls(self):
            pass

        def send_message(self, msg):
            sent["msg"] = msg

        def quit(self):
            pass

    out = mr.send_email(november(), "emil@example.se", smtp_factory=FakeSMTP)
    assert out["ok"] is True
    msg = sent["msg"]
    assert msg["To"] == "emil@example.se"
    bilagor = [p.get_filename() for p in msg.iter_attachments()]
    assert bilagor == ["energywizard-manadsrapport-2026-11.pdf"]


def test_notis_den_andra_bar_ratt_manad_och_skickas_en_gang():
    mr.freeze(november())
    ew_settings.update(**{mr.EMAIL_KEY: "emil@example.se"})
    calls = []
    den_andra = datetime(2026, 12, 2, 9, 0)
    out = mr.maybe_send_due(now=den_andra,
                            send_fn=lambda t, m: calls.append((t, m)) or True)
    assert out["month"] == "2026-11" and out["push"] is True
    assert "november 2026" in calls[0][0]
    assert "Historik → Månadsrapporter → november 2026" in calls[0][1]
    assert mr.deep_link("2026-11") == "#/historik/manadsrapport/2026-11"
    # Mail utan mailtjänst: köat, inte låtsas skickat.
    assert out["mail"]["queued"] is True
    # Samma dag igen: ingen ny notis.
    out2 = mr.maybe_send_due(now=den_andra,
                             send_fn=lambda t, m: calls.append((t, m)) or True)
    assert out2["push"] is False and len(calls) == 1
    # Före den 2:a händer inget.
    assert mr.maybe_send_due(now=datetime(2026, 12, 1, 9, 0))["month"] is None


def test_manadshjalpare():
    assert mr.prev_month(date(2027, 1, 2)) == "2026-12"
    assert mr.month_bounds("2026-02")[2] == 28
    assert mr.valid_month("2026-13") is False
    with pytest.raises(mr.MonthlyReportError):
        mr.build_report("2026-11", money={}, timing_kr=0, counted_days=0)
