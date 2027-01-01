"""#802 EV-förklarbarhet: stoppskäl från laddaren/bilen/EW:s beslut, utgången pilotdata, Easee-diagnostik.
Bara rapporterade fakta - saknas skäl ska det stå okänt, aldrig gissas."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import ev_stop  # noqa: E402

T0 = datetime(2026, 12, 9, 3, 0, tzinfo=timezone.utc)
CHARGING = {"status": "charging", "current_a": 16, "power_kw": 11.0}


def test_easee_skäl_översätts():
    r = {"status": "paused", "current_a": 0, "reason_no_current": "max_circuit_current_too_low"}
    text, src = ev_stop.reason_text(16, r)
    assert src == "charger" and "lastbalanseringen" in text
    r["reason_no_current"] = "charger_schedule"
    assert "schema" in ev_stop.reason_text(16, r)[0]
    r["reason_no_current"] = "something_new_from_easee"
    text, src = ev_stop.reason_text(16, r)
    assert "something new from easee" in text and src == "charger"      # okänd kod visas rå, gissas inte


def test_status_och_bil_utan_skäl():
    assert ev_stop.reason_text(16, {"status": "completed"})[1] == "charger"
    assert "klar enligt bilen" in ev_stop.reason_text(16, {"status": "awaiting_start"}, "complete")[0]
    assert "pausad" in ev_stop.reason_text(16, {"status": "paused"})[0]
    assert "offline" in ev_stop.reason_text(16, {"status": "offline"})[0]
    assert "Bilen har stoppat" in ev_stop.reason_text(16, {"status": "awaiting_start"}, "stopped")[0]
    assert "erbjuder 0 A" in ev_stop.reason_text(16, {"status": "awaiting_start", "output_limit_a": 0})[0]


def test_okänt_skäl_sägs_rakt_ut():
    # Generisk laddbox/OCPP: bara status, inget skäl. SuspendedEVSE normaliseras till paused av drivrutinen.
    text, src = ev_stop.reason_text(16, {"status": "awaiting_start", "reason_no_current": "unknown"})
    assert src == "charger" and "väntar på start" in text
    text, src = ev_stop.reason_text(16, {"status": "charging", "current_a": 0})
    assert src == "unknown" and text.startswith("Okänt skäl") and "16 A" in text


def test_ew_beslut_härleds_ur_beställningen():
    text, src = ev_stop.reason_text(0, {"status": "awaiting_start", "reason_no_current": "max_circuit_current_too_low"})
    assert src == "energywizard" and "0 A" in text                     # vi pausade: laddarens skäl är inte orsaken
    text, _ = ev_stop.reason_text(0, {}, ew_reason="Säkring: pausar EV")
    assert "Säkring: pausar EV" in text


def test_stopp_bekräftas_och_tidsstämplas():
    w = ev_stop.StopWatch()
    assert w.step("tesla", connected=True, reading=CHARGING, ordered_a=16, now=T0) is None
    stopped = {"status": "paused", "current_a": 0, "power_kw": 0, "reason_no_current": "max_dynamic_circuit_current_too_low"}
    assert w.step("tesla", connected=True, reading=stopped, ordered_a=16, now=T0 + timedelta(minutes=10)) is None
    note = w.step("tesla", connected=True, reading=stopped, ordered_a=16, now=T0 + timedelta(minutes=12))
    assert note["kind"] == "stop" and note["at"] == (T0 + timedelta(minutes=10)).isoformat()
    assert "lastbalanseringen" in note["text"] and note["source"] == "charger"
    # Samma läge igen: ingen ny notis, stoppets tid står kvar.
    assert w.step("tesla", connected=True, reading=stopped, ordered_a=16, now=T0 + timedelta(minutes=13)) is None


def test_kort_avbrott_och_fasbyte_är_inget_stopp():
    w = ev_stop.StopWatch()
    w.step("leaf", connected=True, reading=CHARGING, ordered_a=16, now=T0)
    idle = {"status": "awaiting_start", "current_a": 0, "power_kw": 0}
    assert w.step("leaf", connected=True, reading=idle, ordered_a=16, now=T0 + timedelta(minutes=5)) is None
    assert w.step("leaf", connected=True, reading=CHARGING, ordered_a=16, now=T0 + timedelta(minutes=6)) is None
    assert w.step("leaf", connected=True, reading=idle, ordered_a=0, phase_switch=True,
                  now=T0 + timedelta(minutes=20)) is None


def test_kabel_ur_under_laddning():
    w = ev_stop.StopWatch()
    w.step("tesla", connected=True, reading=CHARGING, ordered_a=16, now=T0)
    note = w.step("tesla", connected=False, reading={"status": "disconnected"}, ordered_a=16,
                  now=T0 + timedelta(minutes=30))
    assert note["kind"] == "stop" and "Kabeln kopplades ur" in note["text"]


def test_väntan_förklaras_men_inte_under_uppstart():
    w = ev_stop.StopWatch()
    idle = {"status": "awaiting_start", "current_a": 0, "power_kw": 0}
    note = w.step("tesla", connected=True, reading=idle, ordered_a=0, now=T0)
    assert note["kind"] == "waiting" and note["source"] == "energywizard"
    w2 = ev_stop.StopWatch()
    assert w2.step("tesla", connected=True, reading=idle, ordered_a=16, now=T0) is None   # uppstart
    note = w2.step("tesla", connected=True, reading=idle, ordered_a=16, now=T0 + timedelta(minutes=3))
    assert note["kind"] == "waiting" and "väntar på start" in note["text"]


def test_utgången_pilotdata_markeras():
    w = ev_stop.StopWatch()
    w.step("tesla", connected=True, reading=CHARGING, ordered_a=16, now=T0)
    stopped = {"status": "completed", "current_a": 0, "power_kw": 0}
    w.step("tesla", connected=True, reading=stopped, ordered_a=16, now=T0 + timedelta(minutes=10))
    note = w.step("tesla", connected=True, reading=stopped, ordered_a=16,
                  data_age_min=95, now=T0 + timedelta(minutes=12))
    assert note["stale"] is True and "95 min gammal" in note["text"] and "inaktuellt" in note["text"]
    assert ev_stop.age_min("2026-12-09T02:00:00+00:00", T0) == 60
    assert ev_stop.age_min("2026-12-09T04:00:00+00:00", T0) == 0        # klockskew är inte utgång
    assert ev_stop.age_min(None, T0) is None and ev_stop.age_min("skräp", T0) is None


def test_easee_diagnostik_bara_rapporterade_fält():
    diag = ev_stop.diag_text({"status": "paused", "reason_no_current": "max_circuit_current_too_low",
                              "output_limit_a": 0, "dynamic_limit_a": 16, "circuit_limit_a": 10, "online": True})
    assert "laddboxen pausad" in diag and "erbjuden 0 A" in diag and "kretsgräns 10 A" in diag and "online" in diag
    assert ev_stop.diag_text({"status": "paused"}) is None              # generisk laddbox: ingen påhittad diagnostik
    assert ev_stop.diag_text(None) is None


def test_ingen_data_ändrar_inget():
    w = ev_stop.StopWatch()
    assert w.step("tesla", connected=True, reading={}, ordered_a=16, now=T0) is None
    assert ev_stop.drawing({}) is None
    assert ev_stop.drawing({"power_kw": 0, "current_a": 16}) is False  # uppmätt effekt före gräns-som-ström


def test_inkoppling_bilkort_och_journal():
    root = Path(__file__).resolve().parents[1]
    rd = lambda *p: (root.joinpath(*p)).read_text(encoding="utf-8")
    assert '"stop_note":' in rd("ewapp", "app.py") and "stopNote(c)" in rd("ewapp", "static", "app.js")
    assert '"stop_note": c.get("stop_note")' in rd("webdashboard", "app.py")
    assert "c.stop_note" in rd("webdashboard", "static", "app.js")
    main = rd("smartbox", "main.py")
    assert "_ev_stop.step(" in main and "_stop_note" in main and "reason_text(ev_amps[car_id]" in main
