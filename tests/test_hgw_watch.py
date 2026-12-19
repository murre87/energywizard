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
    monkeypatch.delenv("EW_NOTIFY_HGW", raising=False)
    assert not hgw_watch.is_enabled(None)
    assert hgw_watch.is_enabled(True)
    monkeypatch.setenv("EW_NOTIFY_HGW", "1")
    assert hgw_watch.is_enabled(False)


def test_thermia_h66_does_not_guess_hgw():
    src = (Path(__file__).resolve().parents[1] / "smartbox/drivers/thermia_pump.py").read_text(encoding="utf-8")
    assert "HgwDetector" not in src
    assert '"hgw_running":          None' in src



def _feed(det, temps, hg=75.0, comp=1, valve=0, aux=False, t0=0.0):
    r, t = None, t0
    for w in temps:
        r = det.update(comp, valve, w, hg, now_ts=t, aux_heat=aux)
        t += 60
    return r, t


def test_hgw_estimated_needs_two_degrees_and_hot_gas():
    from drivers.hgw_detect import HgwDetector
    # Emils facit 2026-12-19: topp 57->60 under husvärme, hetgas 75, ventil mot hus.
    d = HgwDetector()
    r, t = _feed(d, [57] * 10 + [58] * 10 + [59] * 10)
    assert r == 1
    # Hålls tills kompressorn stannar, även om hetgasen dippar.
    r, t = _feed(d, [59], hg=50.0, t0=t)
    assert r == 1
    r, t = _feed(d, [59], comp=0, t0=t)
    assert r == 0
    # 1 °C räcker inte (falsktrigger på avrundning).
    d = HgwDetector()
    r, _ = _feed(d, [57] * 10 + [58] * 20)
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


def test_hgw_estimated_only_opt_in_husdata_and_tile_labelled():
    root = Path(__file__).resolve().parents[1]
    main = (root / "smartbox/main.py").read_text(encoding="utf-8")
    assert 'hgw_estimated' in main and 'thermia_husdata' in main
    app = (root / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "HGW (beräknad)" in app
