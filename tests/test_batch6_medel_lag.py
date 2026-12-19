"""Batch 6 medel/låg + rester batch 1-5 (buggjakt 2026-12-18).
Handräknade värden; ingen hårdvara, ingen databas."""
import os
import sys
import types
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

# Stödmoduler som finns i repot men inte i den här lokala delmängden:
# stubba bara om de saknas (CI kör med riktiga moduler).
for _name, _attrs in {
    "local_sql": {"local_sql": lambda q: q,
                  "installation_timezone": lambda: timezone.utc},
    "news_signup": {"valid_email": lambda a: "@" in str(a)},
    "logger": {"get_db": lambda: None},
}.items():
    try:
        __import__(_name)
    except ImportError:
        _m = types.ModuleType(_name)
        for _k, _v in _attrs.items():
            setattr(_m, _k, _v)
        sys.modules[_name] = _m


def _mod(monkeypatch, name, **attrs):
    # monkeypatch.setitem återställer sys.modules efter testet: en permanent
    # stubb (shadow/ew_settings/drivers) förgiftar annars resten av sviten.
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    monkeypatch.setitem(sys.modules, name, m)
    return m


# --- Entitetsföljaren: datetime från main kraschade tick (Anton) ---
def test_entity_follow_datetime_now():
    import entity_follow as ef
    ef._state["at"] = 0.0
    now = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)
    out = ef.tick({}, now, fetch=lambda: [{"entity_id": "sensor.a", "id": "1"}])
    assert out == []
    # icke-dict i inställningarna kraschar inte heller
    known, aliases, found = ef.detect({"sensor.a"}, {"sensor.b": "1"}, "trasig", 42)
    assert found == []


# --- Notifier: skriptmål körs inte i skuggläge ---
def test_notifier_script_blocked_in_shadow(monkeypatch):
    _mod(monkeypatch, "shadow", active=lambda: True)
    import notifier
    assert notifier.script_blocked_in_shadow("script.styr_nagot") is True
    assert notifier.script_blocked_in_shadow("mobile_app_telefon") is False
    assert notifier._send("script.styr_nagot", "T", "M") is False
    sys.modules["shadow"].active = lambda: False
    assert notifier.script_blocked_in_shadow("script.styr_nagot") is False


# --- EV-panic: bara morgongolv eller uttrycklig panic ---
def test_decisions_panic_stage_rule():
    src = open(os.path.join(os.path.dirname(__file__), "..", "smartbox",
                            "decisions.py")).read()
    assert "bool(car.get('floor') and stage_idx == 0) or car['panic_mode']" in src


# --- Lampor: last_run bara vid verklig körning ---
def test_lamp_last_run_only_on_real_send(monkeypatch):
    import lamp_menu
    # due() ger ett schema; send returnerar shadow_blocked -> inte kört
    cfg = {"groups": [{"id": "g", "entities": ["light.a"], "schedules": [
        {"id": "s", "trigger": "time", "time": "07:00", "action": "on",
         "enabled": True, "days": list(range(7))}]}],
        "skip": [], "night_skip": {}}
    monkeypatch.setattr(lamp_menu, "load", lambda: cfg)
    monkeypatch.setattr(lamp_menu, "registered", lambda: True)
    saved = {}
    fake_settings = types.SimpleNamespace(
        get=lambda k, d=None: saved.get(k, d),
        update=lambda **kw: saved.update(kw))
    monkeypatch.setitem(sys.modules, "ew_settings", fake_settings)
    monkeypatch.setattr(lamp_menu, "ew_settings", fake_settings)
    now = datetime(2026, 12, 19, 7, 1)   # lördag
    blocked = types.SimpleNamespace(shadow_blocked=True)
    assert lamp_menu.run_due(now, {}, lambda e, a: blocked, 59.0, 18.0) == []
    assert saved == {}
    assert lamp_menu.run_due(now, {}, lambda e, a: True, 59.0, 18.0) == ["g:s"]
    assert saved["lamp_menu_last_run"] == {"g:s": "2026-12-19"}


# --- Grid Rewards garanti vid okänd SOC ---
def test_gr_guarantee_unknown_soc(monkeypatch):
    fake = _mod(monkeypatch, "ew_settings",
                get=lambda k, d=None: d, update=lambda **kw: None)
    import grid_rewards as gr
    monkeypatch.setattr(gr, "ew_settings", fake)
    # 2 timmar kvar, okänd SOC: ärligt okänt, aldrig "ok"
    g = gr.guarantee(0, 7200, None, 80, 60, 11000)
    assert g["action"] == "unknown" and g["notify"] is True and g["need_kwh"] is None
    # sista timmen: ta tillbaka och ladda
    g = gr.guarantee(4000, 7200, None, 80, 60, 11000)
    assert g["action"] == "reclaim" and g["panic"] is True
    # känd SOC vid målet: ok som förut
    g = gr.guarantee(0, 7200, 90, 80, 60, 11000)
    assert g["action"] == "ok"


def _gr_config():
    return {"opt_in": True, "auto_booking": "on", "devices": [
        {"id": "bil", "kind": "car", "label": "Bil", "owner": "tibber"},
        {"id": "bat", "kind": "battery", "label": "Batteri", "owner": "tibber"}]}


def test_gr_auto_observe_guards():
    import grid_rewards as gr
    cfg = _gr_config()
    # enhet saknas / None
    r = gr.auto_observe(cfg, None, {"earned_today_kr": 1, "earned_month_kr": 2},
                        0, is_entitled=True, today="2026-12-19", state={}, rows=[])
    assert r["reason"] == "device_unknown"
    # icke-numerisk sensor
    r = gr.auto_observe(cfg, "bil", {"earned_today_kr": "x", "earned_month_kr": 2},
                        0, is_entitled=True, today="2026-12-19", state={}, rows=[])
    assert r["reason"] == "sensor_invalid"
    # månadsskifte efter dag 1: förra månaden 300 kr ligger kvar i månadssiffran
    state = {"bil": {"day": "2026-11-30", "period": "2026-11",
                     "last_today_kr": 10.0, "last_month_kr": 300.0}}
    r = gr.auto_observe(cfg, "bil", {"earned_today_kr": 5, "earned_month_kr": 305},
                        0, is_entitled=True, today="2026-12-03", state=state, rows=[])
    assert r["reason"] == "month_not_reset"
    # nollställd sensor dag 3 (månad 12 = dag1+2+3) bokförs
    state = {"bil": {"day": "2026-11-30", "period": "2026-11",
                     "last_today_kr": 10.0, "last_month_kr": 300.0}}
    r = gr.auto_observe(cfg, "bil", {"earned_today_kr": 5, "earned_month_kr": 12},
                        0, is_entitled=True, today="2026-12-03", state=dict(state),
                        rows=[], timing_overlap_kr=2.0)
    assert r["action"] == "booked" and r["booked_kr"] == 10.0
    # batteri: okänt överlapp stoppar skarp bokföring
    r = gr.auto_observe(cfg, "bat", {"earned_today_kr": 5, "earned_month_kr": 12},
                        0, is_entitled=True, today="2026-12-03", state={},
                        rows=[], timing_overlap_kr=None)
    assert r["reason"] == "overlap_unknown"


# --- SMTP STARTTLS: aldrig klartext-login ---
def test_smtp_starttls_failure_no_login(monkeypatch):
    import monthly_report as mr
    calls = []

    class FakeSMTP:
        def starttls(self):
            raise OSError("nej")

        def login(self, u, p):
            calls.append("login")

        def send_message(self, m):
            calls.append("send")

        def quit(self):
            pass

    monkeypatch.setattr(mr, "mail_settings", lambda: {
        "host": "smtp.example", "port": 587, "user": "u", "password": "p",
        "from": "a@b.se", "starttls": True, "source": "env"})
    monkeypatch.setattr(mr, "mail_configured", lambda: True)
    rep = {"month": "2026-11", "label": "november 2026"}
    monkeypatch.setattr(mr, "report_text", lambda r: "text")
    monkeypatch.setattr(mr, "report_pdf", lambda r: b"%PDF")
    try:
        mr.send_email(rep, "emil@example.se", smtp_factory=lambda h, p: FakeSMTP())
        raise AssertionError("skulle ha kastat")
    except mr.MonthlyReportError:
        pass
    assert calls == []


def test_due_months_catch_up(monkeypatch):
    import monthly_report as mr
    monkeypatch.setattr(mr, "archive", lambda: {"2026-09": {}, "2026-11": {}})
    monkeypatch.setattr(mr, "_sent_state", lambda: {})
    from datetime import date
    assert mr.due_months(date(2026, 12, 19)) == ["2026-09", "2026-10", "2026-11"]
    monkeypatch.setattr(mr, "archive", lambda: {})
    assert mr.due_months(date(2026, 12, 19)) == ["2026-11"]


# --- Manuell SOC tidsstämpel/invalidering ---
def test_manual_soc_stale(monkeypatch):
    _mod(monkeypatch, "drivers")
    _mod(monkeypatch, "drivers.car", CarDriver=object)
    _mod(monkeypatch, "drivers.host", homeassistant=types.SimpleNamespace(
        _get_numeric_state=lambda e: None))
    sys.modules["drivers"].car = sys.modules["drivers.car"]
    sys.modules["drivers"].host = sys.modules["drivers.host"]
    import manual_car as mc
    import time
    cfg = {"evs": [], "chargers": []}
    car = mc.add_manual_car(cfg, name="Zeekr 7X", battery_kwh=75, manual_soc=50)
    assert car["manual_soc_at"] and mc.manual_soc_fresh(car["manual_soc_at"])
    assert not mc.manual_soc_fresh(int(time.time()) - 8 * 86400)
    assert not mc.manual_soc_fresh(None)
    d = mc.ManualCarDriver(id="x", battery_kwh=75, manual_soc=50,
                           manual_soc_at=int(time.time()) - 8 * 86400)
    st = d.read_state()
    assert st["soc"] is None and st["soc_stale"] is True


# --- DST kvartindex: 2026-10-25 har 100 kvartar i Stockholm ---
def test_quarter_index_dst():
    import nordpool
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Stockholm")
    # 03:00 lokal tid på höstdagen = 4 timmar förflutna (klockan ställdes tillbaka)
    now = datetime(2026, 10, 25, 3, 0, tzinfo=tz)
    # fold=1 är andra 02-timmen; 03:00 är entydig: förflutet 4 h = kvart 16
    assert nordpool.quarter_index(now) == 16
    normal = datetime(2026, 10, 24, 3, 0, tzinfo=tz)
    assert nordpool.quarter_index(normal) == 12


# --- Säkringsklamp + färskhet ---
def test_clamp_and_freshness():
    import fuse_guard as fg
    assert fg.clamp_ev_limits({"a": 16, "b": 16}, 20) == {"a": 10, "b": 10}
    assert fg.clamp_ev_limits({"a": 16, "b": 6}, 10) == {"a": 7, "b": 0}
    assert fg.clamp_ev_limits({"a": 16}, None) == {"a": 16}
    m = fg.FuseThermalModel()
    assert m.check(25)[0] == "unknown"
    m.update([10, 10, 10], ts=1000.0)
    assert m.check(25, ts=1030.0)[0] == "ok"
    assert m.check(25, ts=2000.0)[0] == "unknown"


# --- Contracts NaN loggas ---
def test_contracts_nan_logged(capsys=None):
    import contracts
    contracts._nan_warned.clear()
    out = contracts.plain({"a": float("nan"), "b": [float("inf")]})
    assert out == {"a": None, "b": [None]}
    assert contracts._nan_warned == {"a", "b[0]"}


# --- Verifieringsfingeravtryck finare, gamla kvitton gäller ---
def test_verification_identity():
    import verification as v
    items = [{"id": "sakring", "confirmed_as": "Huvudsäkring 25 A",
              "identity": '{"fuse_a": "25 A"}', "blocking": False}]
    saved = {"answers": {"sakring": "Huvudsäkring 25 A"},
             "identities": {"sakring": '{"fuse_a": "25 A"}'}}
    assert v.receipt_valid(saved, items)
    items[0]["identity"] = '{"fuse_a": "16 A"}'   # bytt säkring, samma rubrik
    assert not v.receipt_valid(saved, items)
    old = {"answers": {"sakring": "Huvudsäkring 25 A"}}   # gammalt kvitto
    assert v.receipt_valid(old, items)


# --- Collector: okänt läge + kWh + rate limit ---
def test_collector_helpers():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "telemetry-collector", "app.py")).read()
    assert '"bought_kwh", "ev_kwh"' in src
    assert 'hh["shadow"] is False' in src
    assert "unknown_mode_houses" in src
    assert "def ingest_allowed" in src and "def prune_old" in src


# --- B/C: källtextlås för UI-fixar (JS körs inte i pytest) ---
def _src(*parts):
    return open(os.path.join(os.path.dirname(__file__), "..", *parts)).read()


def test_b_ui_honesty_locks():
    wd = _src("webdashboard", "static", "app.js")
    ew = _src("ewapp", "static", "app.js")
    assert "dyrare" in wd and "dyrare" in ew            # negativt är inte "billigare"
    assert 'timeZone: "Europe/Stockholm"' not in wd     # husets tidszon, inte Stockholm
    assert "houseToday()" in wd                          # nätnytta-datum i husets tid
    assert "d.fuse_size_a || 25" not in wd               # 25 A gissas aldrig
    assert "slice(0, 12)" not in wd.split("planCardHtml")[1].split("mountPlan")[0]
    assert "Ersätt är valt" in wd                        # CSV-ersätt bekräftas
    assert "Byta land?" in wd                            # landbyte nollställer inte tyst
    assert 'aria-live' in wd and 'aria-live' in ew       # toast live-region
    assert "labelSwitches" in wd                         # namnlösa switches får namn


def test_b_server_locks():
    ewapp = _src("ewapp", "app.py")
    assert "Ladda {c.get" not in ewapp                   # manifest läcker inga bilnamn
    assert "_maybe_reload_config" in ewapp               # config omladdning
    assert "EW_TRUSTED_PROXIES" in ewapp
    webauth = _src("smartbox", "webauth.py")
    assert "EW_TRUSTED_PROXIES" in webauth and "is_loopback" in webauth
    collector = _src("telemetry-collector", "app.py")
    assert 'ingest_allowed("/ingest/support-bundle"' in collector
    main = _src("smartbox", "main.py")
    assert "last_spa_send_at = None" in main             # skugga->skarp rensar spa-spärren
    hc = _src("smartbox", "house_config.py")
    assert "_cycle_cost_default" in hc                   # slitage skalas per valuta
