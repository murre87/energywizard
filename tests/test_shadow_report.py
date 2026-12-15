"""Skugglägesrapporten (shadow_report.py, Emil 2026-12-15 punkt 2): efter 30 räknade
dygn i skuggläge, uppdaterad vid 60. Siffrorna är Sparat-kortets (savings.py):
styrningen separat från solel/elstöd, uppskattad 30-59 dygn, fast 60+. Anti-spam
som portal_notify: dagtid, en gång per milstolpe, bortklickbar, kategori "system"."""
import pytest

import ew_settings
import shadow_report as sr

T0 = 1_800_000_000.0


def benefit(days, level, steering_kr, ex_support_kr, support_kr=100):
    """Benefit-dict i samma form som savings.total_benefit, med månadsvärden enligt
    samma formel (total * 30.4375 / räknade dygn, exkl. elstöd)."""
    solar = ex_support_kr - steering_kr
    b = {
        "days": days, "level": level, "since": "2026-11-10",
        "steering_kr": steering_kr, "benefit_ex_support_kr": ex_support_kr,
        "total_kr": ex_support_kr + support_kr,
        "items": [{"key": "timing", "kr": steering_kr, "kwh": 900},
                  {"key": "solar_self", "kr": round(solar * 0.68), "kwh": 300},
                  {"key": "solar_sold", "kr": solar - round(solar * 0.68), "kwh": 200},
                  {"key": "support", "kr": support_kr, "kwh": 800}],
    }
    if level == "estimated":
        b["steering_monthly_estimated_kr"] = round(steering_kr * 30.4375 / days)
        b["total_monthly_estimated_kr"] = round(ex_support_kr * 30.4375 / days)
    elif level == "fixed":
        b["steering_monthly_kr"] = round(steering_kr * 30.4375 / days)
        b["monthly_kr"] = round(ex_support_kr * 30.4375 / days)
    return b


# 35 dygn: styrning 385 kr -> 335 kr/mån uppskattat, total exkl. elstöd 1122 -> 976.
EST = benefit(35, "estimated", 385, 1122)
# 75 dygn: styrning 825 kr -> 335 kr/mån fast, total exkl. elstöd 2405 -> 976.
FIXED = benefit(75, "fixed", 825, 2405)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    ew_settings.update(shadow_mode=True)


def test_under_30_dygn_ingen_rapport():
    assert sr.build_report(benefit(29, "collecting", 300, 900)) is None
    assert sr.build_report(None) is None
    assert sr.build_report({}) is None


def test_30_till_59_uppskattad_och_styrning_separat_fran_sol_och_elstod():
    r = sr.build_report(EST)
    assert r["milestone"] == 30 and r["level"] == "estimated" and r["estimated"] is True
    assert r["days"] == 35
    assert r["steering_monthly_kr"] == 335          # 385 * 30.4375 / 35, Sparat-formeln
    assert r["total_monthly_kr"] == 976             # 1122 * 30.4375 / 35, exkl. elstöd
    assert r["solar_kr"] == 737                     # solel egen post, inte i styrningen
    assert r["support_kr"] == 100                   # elstöd egen post


def test_60_plus_fast_varde():
    r = sr.build_report(FIXED)
    assert r["milestone"] == 60 and r["level"] == "fixed" and r["estimated"] is False
    assert r["steering_monthly_kr"] == 335 and r["total_monthly_kr"] == 976


def test_saknade_manadsfalt_raknas_med_samma_formel():
    b = benefit(40, "estimated", 440, 1200)
    del b["steering_monthly_estimated_kr"], b["total_monthly_estimated_kr"]
    r = sr.build_report(b)
    assert r["steering_monthly_kr"] == round(440 * 30.4375 / 40)
    assert r["total_monthly_kr"] == round(1200 * 30.4375 / 40)


def test_notis_vid_30_och_uppdatering_vid_60_en_gang_vardera():
    sent = []
    send = lambda t, m: sent.append((t, m)) or True
    # Natt: vänta till dagtid
    assert sr.maybe_notify(EST, now_ts=T0, local_hour=3, send_fn=send) is False
    # Dagtid vid 35 dygn: 30-rapporten, uppskattad och ärlig om skuggläget
    assert sr.maybe_notify(EST, now_ts=T0, local_hour=14, send_fn=send) is True
    assert len(sent) == 1
    title, msg = sent[0]
    assert "30 dygn" in title and "335 kr/mån" in msg and "976 kr/mån" in msg
    assert "uppskattas" in msg and "35 dygn" in msg
    assert "ännu inte styrt" in msg and "skarp styrning" in msg
    assert "MPC" not in title + msg
    # Aldrig igen för samma milstolpe
    assert sr.maybe_notify(EST, now_ts=T0 + 86400, local_hour=14, send_fn=send) is False
    # Vid 60+ dygn: uppdaterad rapport en gång, nu fast värde
    assert sr.maybe_notify(FIXED, now_ts=T0 + 40 * 86400, local_hour=14, send_fn=send) is True
    assert len(sent) == 2
    assert "60 dygn" in sent[1][0] and "uppskattas" not in sent[1][1]
    assert sr.maybe_notify(FIXED, now_ts=T0 + 90 * 86400, local_hour=14, send_fn=send) is False
    assert len(sent) == 2


def test_redan_forbi_60_far_bara_en_notis():
    sent = []
    assert sr.maybe_notify(FIXED, now_ts=T0, local_hour=14,
                           send_fn=lambda t, m: sent.append(t) or True) is True
    assert sr.maybe_notify(FIXED, now_ts=T0 + 86400, local_hour=14,
                           send_fn=lambda t, m: sent.append(t) or True) is False
    assert len(sent) == 1 and "60 dygn" in sent[0]


def test_bara_i_skugglage_och_inte_env_tvingat(monkeypatch):
    sent = []
    send = lambda t, m: sent.append(t) or True
    ew_settings.update(shadow_mode=None)             # skarpt läge: ingen rapport
    assert sr.maybe_notify(EST, now_ts=T0, local_hour=14, send_fn=send) is False
    ew_settings.update(shadow_mode=True)
    monkeypatch.setenv("SHADOW_MODE", "true")        # env-tvingat: kort ja, notis nej
    assert sr.maybe_notify(EST, now_ts=T0, local_hour=14, send_fn=send) is False
    assert sent == []
    assert sr.state(EST)["report"]["steering_monthly_kr"] == 335


def test_bortklickad_rapport_ingen_notis_och_inget_kort():
    sr.dismiss()
    sent = []
    assert sr.maybe_notify(EST, now_ts=T0, local_hour=14,
                           send_fn=lambda t, m: sent.append(t) or True) is False
    assert sent == []
    assert sr.state(EST) == {"dismissed": True, "report": None}


def test_misslyckat_forsok_provas_igen_nasta_dygn_inte_varje_minut():
    attempts = []
    fail = lambda t, m: attempts.append(t) or False
    assert sr.maybe_notify(EST, now_ts=T0, local_hour=14, send_fn=fail) is False
    assert sr.maybe_notify(EST, now_ts=T0 + 600, local_hour=14, send_fn=fail) is False
    assert len(attempts) == 1
    sent = []
    assert sr.maybe_notify(EST, now_ts=T0 + 86400, local_hour=14,
                           send_fn=lambda t, m: sent.append(t) or True) is True
    assert len(sent) == 1


def test_notistexten_oversatts_en_och_cs():
    import i18n_py
    title, msg = sr.notification_text(sr.build_report(EST), unit="kr")
    en_title, en_msg = i18n_py.tr(title, "en"), i18n_py.tr(msg, "en")
    assert "Your report after 30 days in shadow mode" in en_title
    assert "estimated at about 335 kr/month" in en_msg
    assert "976 kr/month" in en_msg and "counted separately" in en_msg
    assert "uppskattas" not in en_msg and "skuggläget" not in en_msg
    cs_title, cs_msg = i18n_py.tr(title, "cs"), i18n_py.tr(msg, "cs")
    assert "stínovém režimu" in cs_title
    assert "335 kr/měsíc" in cs_msg and "976 kr/měsíc" in cs_msg
    assert "uppskattas" not in cs_msg and "skuggläget" not in cs_msg
