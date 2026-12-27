"""Auto-skarpt om 7 dagar (Emil 2026-12-27): nedräkning bara när allt
verifierat ser bra ut, opt-out permanent, påslag efter 7 dagar först
efter omkontroll + grön provskrivning, uppskjutning med orsak synlig
när kraven inte håller. Tillståndet persisteras i ew_settings."""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import auto_sharp  # noqa: E402

NOW = 1_800_000_000.0
DAY = 86400


@pytest.fixture()
def env(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "PATH",
                        str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    sent = {"notice": [], "email": [], "activated": []}

    def notify(title, msg, tag):
        sent["notice"].append((title, msg, tag))
        return True

    def email(subject, body):
        sent["email"].append((subject, body))
        return "sent"

    def activate(facts, verdict, now):
        sent["activated"].append((facts, verdict, now))
        return True

    yield ew_settings, sent, notify, email, activate


def green(**over):
    facts = {
        "shadow": True, "env_forced": False, "settings_failed": False,
        "controllable": True, "meter_ok": True, "fuse_ok": True,
        "verification_ready": True, "verification_detail": [],
        "entity_unavailable": [], "plan_fresh": True,
        "control_warnings": [], "probe_running": False,
        "fingerprint": "fp1", "items": [], "cfg": {},
        "receipt_valid": False, "receipt_probe_passed": False,
        "was_sharp": False, "shadow_choice": None,
        "shadowed_controls": [],
    }
    facts.update(over)
    return facts


def tick(env, now, facts, **kw):
    _ew, _sent, notify, email, activate = env
    kw.setdefault("notify_fn", notify)
    kw.setdefault("email_fn", email)
    kw.setdefault("activate_fn", activate)
    return auto_sharp.tick(now=now, facts=facts, **kw)


def start(env, now=NOW, **over):
    r = tick(env, now, green(**over))
    assert r["action"] == "started", r
    return r


# ---------- nedräkningen startar bara när allt ser bra ut ----------

@pytest.mark.parametrize("over,reason", [
    ({"controllable": False}, "no_controllable_equipment"),
    ({"meter_ok": False}, "meter_missing"),
    ({"fuse_ok": False}, "fuse_not_confirmed"),
    ({"verification_ready": False}, "verification_not_green"),
    ({"entity_unavailable": ["Pulse"]}, "entity_unavailable"),
    ({"plan_fresh": False}, "plan_not_fresh"),
    ({"control_warnings": ["Följer inte"]}, "control_warnings"),
    ({"probe_running": True}, "probe_running"),
    ({"env_forced": True}, "env_forced_shadow"),
    ({"settings_failed": True}, "settings_unreadable"),
])
def test_saknat_krav_ingen_nedrakning_inget_meddelande(env, over, reason):
    ew, sent, *_ = env
    r = tick(env, NOW, green(**over))
    assert r["action"] == "none"
    assert reason in r["missing"]
    assert sent["notice"] == [] and sent["email"] == []
    assert auto_sharp.public_state(NOW)["visible"] is False


def test_allt_gront_startar_nedrakning_med_notis_och_mejl(env):
    ew, sent, *_ = env
    r = start(env)
    assert r["due_at"] == NOW + 7 * DAY
    assert r["notified"] is True
    title, msg, tag = sent["notice"][0]
    assert tag == "auto_sharp_start"
    assert "Allt ser bra ut" in msg and "om 7 dagar" in msg
    assert "Stanna i skuggläge" in msg and "Slå på skarpt nu" in msg
    assert "Lås, larm och garage rörs aldrig" in msg
    assert len(sent["email"]) == 1
    st = auto_sharp.public_state(NOW)
    assert st["visible"] is True and st["state"] == "counting"
    assert st["days_left"] == 7
    # Persisterat med starttid + källa (överlever omstart/uppdatering).
    saved = ew.get("auto_sharp")
    assert saved["started_at"] == NOW and saved["source"] == "all_green"
    assert saved["due_at"] == NOW + 7 * DAY


def test_mejl_utan_tjanst_sags_rakt_ut(env):
    ew, sent, notify, _email, activate = env
    r = auto_sharp.tick(now=NOW, facts=green(), notify_fn=notify,
                        email_fn=lambda s, b: "not_configured",
                        activate_fn=activate)
    assert r["action"] == "started" and r["notified"] is True
    assert ew.get("auto_sharp")["email_status"] == "not_configured"


def test_skarpt_hus_far_ingen_nedrakning(env):
    r = tick(env, NOW, green(shadow=False))
    assert r["action"] == "sharp"
    assert auto_sharp.public_state(NOW)["visible"] is False


# ---------- opt-out är permanent ----------

def test_opt_out_stoppar_permanent(env):
    ew, sent, *_ = env
    start(env)
    st = auto_sharp.opt_out("webdashboard", now=NOW + DAY)
    assert st["opt_out"] is True and st["visible"] is False
    # Även efter utgången och med allt grönt: aldrig igen.
    r = tick(env, NOW + 30 * DAY, green())
    assert r["action"] == "opted_out"
    assert sent["activated"] == []
    assert ew.get("auto_sharp")["opt_out_source"] == "webdashboard"


def test_manuellt_skugglage_efter_skarpt_ar_opt_out(env):
    """Manuellt byte till skuggläge efter att ha varit skarp = uttryckligt
    val: ingen auto-nedräkning, även om allt ser bra ut."""
    ew, sent, *_ = env
    tick(env, NOW, green(shadow=False))          # funktionen ses först
    choice = {"mode": "shadow", "via": "shadow_toggle",
              "at": int(NOW + DAY), "explicit": True}
    r = tick(env, NOW + DAY, green(was_sharp=True, shadow_choice=choice))
    assert r["action"] == "opted_out"
    assert r["source"] == "manual_shadow_after_sharp"
    assert sent["notice"] == []


def test_uttryckligt_skugglagesval_efter_funktionen_ar_opt_out(env):
    tick(env, NOW, green(meter_ok=False))        # funktionen ses först
    choice = {"mode": "shadow", "via": "approve", "at": int(NOW + 60),
              "explicit": True}
    r = tick(env, NOW + 120, green(shadow_choice=choice))
    assert r["action"] == "opted_out"
    assert r["source"] == "explicit_shadow_choice"


def test_befintligt_skugglagesval_fore_funktionen_far_nedrakning(env):
    """Emils order: hus som uttryckligen valde skuggläge FÖRE funktionen
    får nedräkning + notis (med tydlig opt-out-knapp i texten)."""
    ew, sent, *_ = env
    choice = {"mode": "shadow", "via": "shadow_toggle",
              "at": int(NOW - 30 * DAY), "explicit": True}
    r = tick(env, NOW, green(shadow_choice=choice))
    assert r["action"] == "started"
    assert "Stanna i skuggläge" in sent["notice"][0][1]


def test_opt_out_under_nedrakning_avbryter(env):
    ew, sent, *_ = env
    start(env)
    auto_sharp.opt_out("ewapp", now=NOW + DAY)
    r = tick(env, NOW + 4 * DAY, green(),
             probe_start_fn=lambda f: {"state": "no_probe", "tests": [],
                                       "verdict": {"state": "passed"}})
    assert r["action"] == "opted_out"
    assert sent["activated"] == []


# ---------- påslag efter 7 dagar med omkontroll + prov ----------

def test_paslag_efter_3_dagar_med_gront_prov(env):
    ew, sent, *_ = env
    start(env)
    # Före utgången: ingenting slås på, skuggläget respekteras.
    r = tick(env, NOW + 2 * DAY, green())
    assert r["action"] == "counting" and sent["activated"] == []
    # Vid utgången: provskrivning begärs först.
    r = tick(env, NOW + 7 * DAY, green(),
             probe_start_fn=lambda f: {"state": "started",
                                       "tests": ["heatpump"]})
    assert r["action"] == "probing" and sent["activated"] == []
    # Grön dom + oförändrad utrustning: skarpt på + notis.
    r = tick(env, NOW + 7 * DAY + 600, green(),
             probe_poll_fn=lambda s, f: {
                 "state": "passed",
                 "verdict": {"state": "passed", "ready": True}})
    assert r["action"] == "activated"
    assert len(sent["activated"]) == 1
    assert any(tag == "auto_sharp_on" for _t, _m, tag in sent["notice"])
    assert any("Skarp styrning är på" in m for _t, m, _tag in sent["notice"])
    assert auto_sharp.public_state(NOW + 7 * DAY)["visible"] is False


def test_paslag_utan_prov_for_utrustningen(env):
    ew, sent, *_ = env
    start(env)
    r = tick(env, NOW + 7 * DAY, green(),
             probe_start_fn=lambda f: {
                 "state": "no_probe", "tests": [],
                 "verdict": {"state": "passed", "ready": True,
                             "no_probe": True}})
    assert r["action"] == "activated"
    assert sent["activated"][0][1]["no_probe"] is True


def test_giltigt_kvitto_med_gront_prov_slipper_nytt_prov(env):
    ew, sent, *_ = env
    start(env)
    def boom(facts):
        raise AssertionError("prov ska inte köras igen")
    r = tick(env, NOW + 7 * DAY,
             green(receipt_valid=True, receipt_probe_passed=True),
             probe_start_fn=boom)
    assert r["action"] == "activated"


def test_uppskjutet_paslag_vid_fel_med_orsak_synlig(env):
    """Kraven håller inte vid utgången: uppskjutet, orsak i kortet +
    notis, försök igen när kraven håller. Ingen tyst påslagning."""
    ew, sent, *_ = env
    start(env)
    r = tick(env, NOW + 7 * DAY, green(entity_unavailable=["Pulse"],
                                       verification_ready=False))
    assert r["action"] == "postponed"
    assert "entity_unavailable" in r["reasons"]
    st = auto_sharp.public_state(NOW + 7 * DAY)
    assert st["visible"] is True and st["state"] == "postponed"
    assert "En sparad enhet svarar inte just nu." in st["reason_texts"]
    assert any(tag == "auto_sharp_postponed"
               for _t, _m, tag in sent["notice"])
    assert sent["activated"] == []
    # Samma orsak igen: ingen ny notis-spam.
    n = len(sent["notice"])
    tick(env, NOW + 7 * DAY + 3600,
         green(entity_unavailable=["Pulse"], verification_ready=False))
    assert len(sent["notice"]) == n
    # Löst: prov + påslag vid nästa koll.
    r = tick(env, NOW + 8 * DAY, green(),
             probe_start_fn=lambda f: {
                 "state": "no_probe", "tests": [],
                 "verdict": {"state": "passed", "ready": True}})
    assert r["action"] == "activated"


def test_misslyckat_prov_skjuter_upp_och_provar_igen_nasta_dygn(env):
    ew, sent, *_ = env
    start(env)
    tick(env, NOW + 7 * DAY, green(),
         probe_start_fn=lambda f: {"state": "started", "tests": ["x"]})
    r = tick(env, NOW + 7 * DAY + 600, green(),
             probe_poll_fn=lambda s, f: {
                 "state": "failed",
                 "verdict": {"state": "failed", "ready": False}})
    assert r["action"] == "postponed" and r["reasons"] == ["probe_failed"]
    assert sent["activated"] == []
    # Samma dygn: inget nytt prov (skrivspam), nästa dygn: nytt försök.
    calls = []
    def probe(facts):
        calls.append(1)
        return {"state": "no_probe", "tests": [],
                "verdict": {"state": "passed", "ready": True}}
    r = tick(env, NOW + 7 * DAY + 3600, green(), probe_start_fn=probe)
    assert r["action"] == "postponed" and calls == []
    r = tick(env, NOW + 8 * DAY + 3600, green(), probe_start_fn=probe)
    assert r["action"] == "activated" and calls == [1]


def test_olevererad_notis_ger_ingen_tyst_paslagning(env):
    """Nådde startnotisen aldrig fram via någon kanal slås ingenting på
    tyst vid utgången: leverans provas igen och påslaget väntar."""
    ew, sent, _notify, email, activate = env
    r = auto_sharp.tick(now=NOW, facts=green(),
                        notify_fn=lambda t, m, tag: False,
                        email_fn=lambda s, b: "not_configured",
                        activate_fn=activate)
    assert r["action"] == "started" and r["notified"] is False
    r = auto_sharp.tick(
        now=NOW + 7 * DAY, facts=green(),
        notify_fn=lambda t, m, tag: False,
        email_fn=lambda s, b: "not_configured",
        activate_fn=activate,
        probe_start_fn=lambda f: {"state": "no_probe", "tests": [],
                                  "verdict": {"state": "passed"}})
    assert r["action"] == "postponed"
    assert r["reasons"] == ["notice_not_delivered"]
    assert sent["activated"] == []


def test_utrustningsbyte_under_nedrakning_startar_om(env):
    ew, sent, *_ = env
    start(env)
    r = tick(env, NOW + DAY, green(fingerprint="fp2"))
    assert r["action"] == "started"
    assert r["due_at"] == NOW + DAY + 7 * DAY
    assert len([1 for _t, _m, tag in sent["notice"]
                if tag == "auto_sharp_start"]) == 2


def test_sla_pa_skarpt_nu_fran_appen(env):
    ew, sent, *_ = env
    start(env)
    st = auto_sharp.request_activate(now=NOW + DAY)
    assert st["activate_requested"] is True
    r = tick(env, NOW + DAY + 60, green(),
             probe_start_fn=lambda f: {
                 "state": "no_probe", "tests": [],
                 "verdict": {"state": "passed", "ready": True}})
    assert r["action"] == "activated"


def test_manuellt_skarpt_under_nedrakning_avslutar(env):
    ew, sent, *_ = env
    start(env)
    r = tick(env, NOW + DAY, green(shadow=False))
    assert r["action"] == "already_sharp"
    assert auto_sharp.public_state(NOW + DAY)["visible"] is False
    assert sent["activated"] == []      # ägaren gjorde det själv


def test_persistens_over_omstart(env):
    """Tillståndet läses ur ew_settings-filen, inte ur minnet: en ny
    process (cache tömd) ser samma nedräkning och opt-out."""
    ew, sent, *_ = env
    start(env)
    ew._cache.update(mtime=None, data={})
    st = auto_sharp.public_state(NOW + DAY)
    assert st["visible"] is True and st["due_at"] == NOW + 7 * DAY
    auto_sharp.opt_out("webdashboard", now=NOW + DAY)
    ew._cache.update(mtime=None, data={})
    assert auto_sharp.public_state(NOW + 2 * DAY)["opt_out"] is True
    r = tick(env, NOW + 10 * DAY, green())
    assert r["action"] == "opted_out"


def test_texter_finns_pa_alla_sprak():
    """Alla användartexter i språkkatalogen, alla 15 språk."""
    import i18n_py
    texts = list(auto_sharp.REASON_TEXTS.values()) + [
        "Allt ser bra ut.",
        "Skarp styrning slås på automatiskt om 7 dagar (2027-01-03) "
        "om du inte säger annat.",
        "Stanna i skuggläge", "Slå på skarpt nu",
        "Skarp styrning är på",
        "Provskrivning pågår. Skarp styrning slås på först när "
        "provet är grönt.",
    ]
    for lang in ("en", "cs", "fr", "it", "he", "ja", "ro", "zh", "is",
                 "de", "ar", "id", "vi", "pt"):
        for text in texts:
            assert i18n_py.tr(text, lang) != text, (lang, text)


def test_auto_aktiv_kopplar_molnet(env, monkeypatch):
    """Integrationen auto-skarpt + skarp-moln + en brytare: när
    nedräkningen slår på aktiv styrning kopplas molnstyrningen på
    direkt (ensure_on_sharp), precis som vid manuellt skarpt-tryck."""
    ew, _sent, *_ = env
    import planner_auto
    calls = []
    monkeypatch.setattr(planner_auto, "ensure_on_sharp",
                        lambda echo=print: calls.append(True))
    ew.update(shadow_mode=True)
    assert auto_sharp._activate(green(), None, NOW) is True
    assert calls == [True]
    assert ew.get("shadow_mode") is None
    assert ew.get("shadow_choice")["via"] == "auto_sharp_7d"
