"""Tester för smartbox/hgw_watch.py (valfri telefonnotis när HGW körs)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import hgw_watch


def test_realtime_notifies_once_and_respects_cooldown():
    st = None
    t = 1_000_000.0
    # Av -> ingen notis
    st, notify = hgw_watch.realtime(0, st, t)
    assert not notify
    # På -> skickar en notis
    st, notify = hgw_watch.realtime(1, st, t + 60)
    assert notify
    assert st["on"] is True
    # Fortsatt på -> ingen dubblett
    st, notify = hgw_watch.realtime(1, st, t + 120)
    assert not notify
    # Kort avbrott (5 min < OFF_MIN 15 min) -> fortfarande "on", ingen ny notis när den slår på igen
    st, notify = hgw_watch.realtime(0, st, t + 180)
    assert not notify
    st, notify = hgw_watch.realtime(1, st, t + 480)
    assert not notify
    # Av i >= 15 min -> återställs, nästa start ger notis igen
    st, notify = hgw_watch.realtime(0, st, t + 540)
    st, notify = hgw_watch.realtime(0, st, t + 540 + hgw_watch.OFF_MIN * 60)
    assert st["on"] is False
    st, notify = hgw_watch.realtime(1, st, t + 540 + hgw_watch.OFF_MIN * 60 + 60)
    assert notify


def test_realtime_ignores_none():
    st = {"on": False, "off_since": None}
    nst, notify = hgw_watch.realtime(None, st, 1234.0)
    assert nst == st
    assert not notify


def test_message_formats_temperatures():
    msg = hgw_watch.message(water_temp=58.0, hot_gas_temp=78.0, forward_temp=38.0, return_temp=32.0)
    assert "Varmvatten: 58.0 °C" in msg
    assert "Hetgas: 78.0 °C" in msg
    assert "38.0/32.0 °C (ΔT 6.0 °C)" in msg
    assert "Gå ner och kolla på pumpen!" in msg


def test_is_enabled_env_and_setting(monkeypatch):
    # På som standard (Emil 2026-12-20); explicit av vinner alltid.
    monkeypatch.delenv("EW_NOTIFY_HGW", raising=False)
    assert hgw_watch.is_enabled(None)
    assert hgw_watch.is_enabled(True)
    assert not hgw_watch.is_enabled(False)
    monkeypatch.setenv("EW_NOTIFY_HGW", "1")
    assert not hgw_watch.is_enabled(False)
    monkeypatch.setenv("EW_NOTIFY_HGW", "0")
    assert not hgw_watch.is_enabled(None)


def test_hgw_och_tillsats_egna_notiskategorier_pa_som_standard(monkeypatch):
    import ew_settings
    import notify_prefs
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: d)
    rows = {c["key"]: c for c in notify_prefs.listing()}
    assert rows["hgw"]["on"] and rows["tillsats"]["on"]
    assert notify_prefs.category_for("🔥💧 HGW aktivt på värmepumpen (beräknat)") == "hgw"
    assert notify_prefs.category_for("🔥⚡ Värmepumpen kör på tillsats") == "tillsats"
    main = (Path(__file__).resolve().parents[1] / "smartbox/main.py").read_text(encoding="utf-8")
    assert 'key="hgw"' in main and main.count('key="tillsats"') == 2


def test_thermia_h66_does_not_guess_hgw():
    src = (Path(__file__).resolve().parents[1] / "smartbox/drivers/thermia_pump.py").read_text(encoding="utf-8")
    assert "HgwDetector" not in src
    assert '"hgw_running":          None' in src



def _feed(det, temps, hg=75.0, comp=1, valve=0, aux=False, t0=0.0, wsp=None):
    r, t = None, t0
    for w in temps:
        r = det.update(comp, valve, w, hg, now_ts=t, aux_heat=aux, water_setpoint=wsp)
        t += 60
    return r, t


def test_hgw_estimated_needs_two_degrees_and_hot_gas():
    from hgw_estimated import HgwDetector
    # Emils facit 2026-12-19: topp 57->60 under husvärme, hetgas 75, ventil mot hus.
    d = HgwDetector()
    r, t = _feed(d, [57] * 10 + [58] * 10 + [59] * 10)
    assert r == 1
    # Hålls tills kompressorn stannar, även om hetgasen dippar.
    r, t = _feed(d, [59], hg=50.0, t0=t)
    assert r == 1
    r, t = _feed(d, [59], comp=0, t0=t)
    assert r == 0
    # 1 °C räcker inte vid omättad tank (falsktrigger på avrundning).
    d = HgwDetector()
    r, _ = _feed(d, [50] * 10 + [51] * 20)
    assert r == 0
    # Kall hetgas: ingen HGW trots stigning.
    d = HgwDetector()
    r, _ = _feed(d, [57] * 10 + [60] * 10, hg=60.0)
    assert r == 0
    # Varmvattenventil eller tillsats: aldrig beräknad HGW.
    d = HgwDetector()
    r, _ = _feed(d, [57] * 10 + [60] * 10, valve=1)
    assert r == 0
    d = HgwDetector()
    r, _ = _feed(d, [57] * 10 + [60] * 10, aux=True)
    assert r == 0


def test_hgw_mattad_tank_emils_livevarden():
    from hgw_estimated import HgwDetector
    # Emils livevärden 2026-12-24: tanktopp 58 °C platt, hetgas 72 °C,
    # kompressor husvärme, ventil stängd, displayen visade HGW.
    d = HgwDetector()
    r, _ = _feed(d, [58] * 10, hg=72.0)
    assert r == 0  # för kort stabilitet ännu
    r, t = _feed(d, [58] * 15, hg=72.0, t0=600.0)
    assert r == 1
    # Hålls tills kompressorn stannar.
    r, _ = _feed(d, [58], hg=72.0, comp=0, t0=t)
    assert r == 0
    # Hetgas exakt 65 räcker inte (krav > 65), inte heller kallare.
    d = HgwDetector()
    r, _ = _feed(d, [58] * 30, hg=65.0)
    assert r == 0
    # Stabil men inte hög topp är inte mättad.
    d = HgwDetector()
    r, _ = _feed(d, [54] * 30, hg=72.0)
    assert r == 0
    # Ostabil topp (tappning) startar om stabilitetsfönstret.
    d = HgwDetector()
    r, _ = _feed(d, [58] * 15 + [56] * 15, hg=72.0)
    assert r == 0
    # Ventil mot varmvatten eller tillsats: aldrig mättad-HGW.
    d = HgwDetector()
    r, _ = _feed(d, [58] * 30, hg=72.0, valve=1)
    assert r == 0
    d = HgwDetector()
    r, _ = _feed(d, [58] * 30, hg=72.0, aux=True)
    assert r == 0


def test_hgw_estimated_only_opt_in_husdata_and_tile_labelled():
    root = Path(__file__).resolve().parents[1]
    main = (root / "smartbox/main.py").read_text(encoding="utf-8")
    assert 'hgw_estimated' in main and 'thermia_husdata' in main
    app = (root / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "HGW (beräknad)" in app
    # Drift-rutan visar HGW (beräknad) när detektorn är aktiv.
    assert 'tile("Drift", p.hgw_estimated ? "HGW (beräknad)" : "HGW")' in app


def test_varmepump_av_släcker_tillsats_hgw_tills_de_slas_pa_var_for_sig(monkeypatch):
    import ew_settings
    import notify_prefs
    store = {"notify_off": ["varmepump"]}
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(ew_settings, "update", lambda **kw: store.update(kw))
    assert {"varmepump", "tillsats", "hgw"} <= notify_prefs.disabled()
    # Slå på tillsats var för sig (som API:t räknar fram off-listan):
    notify_prefs.set_disabled(["varmepump", "hgw"])
    assert "tillsats" not in notify_prefs.disabled()
    assert "hgw" in notify_prefs.disabled()


def test_hgw_mattad_tank_bara_under_varmvattenmalet():
    from hgw_estimated import HgwDetector
    # Emils falskträff 2026-12-27: topp 60 platt = mål 60, hetgas 73. Ingen HGW.
    d = HgwDetector()
    r, _ = _feed(d, [60] * 30, hg=73.0, wsp=60.0)
    assert r == 0
    d = HgwDetector()
    r, _ = _feed(d, [61] * 30, hg=73.0, wsp=60.0)
    assert r == 0
    # Emils falskträff 2026-12-28: topp 59 platt, bara 1 °C under mål 60,
    # hetgas 73, husvärme 30 min. Tanken hade svalnat 64 -> 59 under
    # förmiddagen och stod stilla av sig själv. Ingen HGW, ingen notis.
    d = HgwDetector()
    r, _ = _feed(d, [59] * 30, hg=73.0, wsp=60.0)
    assert r == 0
    # Facit 2026-12-24: 58 platt under mål 60, displayen visade HGW.
    d = HgwDetector()
    r, _ = _feed(d, [58] * 25, hg=72.0, wsp=60.0)
    assert r == 1
    # Saknat mål: gamla beteendet kvar.
    d = HgwDetector()
    r, _ = _feed(d, [58] * 25, hg=72.0, wsp=None)
    assert r == 1
