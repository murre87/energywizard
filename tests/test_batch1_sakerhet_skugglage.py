"""Batch 1 säkerhet/skuggläge (buggjakt 2026-12-18, punkterna 1 och 4-10).

Skuggläget ska vara ett löfte: ingenting skrivs till hårdvara, ägarbyten
respekteras, trasiga inställningar stänger aldrig av skuggan tyst, och det
som "skickades" i skugga skickas på riktigt när skarpt slås på.
"""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import guest_charge
import ew_settings
import shadow

ROOT = Path(__file__).resolve().parent.parent
MAIN = (ROOT / "smartbox/main.py").read_text(encoding="utf-8")


# --- 1. FTW/Lua skriver aldrig skarpt i skuggläge ---------------------------

FAKE_DRIVER = """
PROTOCOL = "modbus"
function driver_init(cfg)
  host.modbus_write(40001, 5000)
  host.http_post("http://192.0.2.1/api/set", "{}")
  host.ws_send("set 5000")
  host.mqtt_publish("device/set", "5000")
end
function driver_poll() return 5000 end
"""


def _lua_driver(tmp_path, monkeypatch, allow_write, shadow_on):
    from drivers.lua_host import LuaDriver
    monkeypatch.setattr(shadow, "record", lambda *a, **k: None)
    if shadow_on:
        monkeypatch.setenv("SHADOW_MODE", "true")
    else:
        monkeypatch.delenv("SHADOW_MODE", raising=False)
    p = tmp_path / "fake.lua"
    p.write_text(FAKE_DRIVER, encoding="utf-8")
    return LuaDriver(str(p), host="192.0.2.1", allow_write=allow_write, log=lambda *a: None)


def test_ftw_skriver_inget_i_skugglage(tmp_path, monkeypatch):
    drv = _lua_driver(tmp_path, monkeypatch, allow_write=True, shadow_on=True)
    # driver_init försökte skriva med alla fyra primitiverna: ingen klient ens skapades.
    assert drv._mb is None
    assert drv._http_s is None
    assert drv._ws is None
    assert drv._mqtt is None


def test_ftw_ws_send_stoppas_i_laslage(tmp_path, monkeypatch):
    drv = _lua_driver(tmp_path, monkeypatch, allow_write=False, shadow_on=False)
    assert drv._ws is None
    assert drv._mb is None and drv._mqtt is None


def test_ha_toggle_switch_har_skuggspärr():
    body = MAIN.split("def ha_toggle_switch", 1)[1].split("\ndef ", 1)[0]
    assert "_shadow.active()" in body


# --- 4. Batteri-keepalive kräver ägande -------------------------------------

def test_batteri_keepalive_kraver_styr_i_kvartsloopen():
    quarter = MAIN.split("battery_driver.set_balancing", 1)[0].rsplit("battery_cfg[\"control\"]", 1)[-1]
    assert "== \"styr\"" in quarter
    refresh = MAIN.split("battery_driver.refresh()       # håller", 1)[0].rsplit("if (", 1)[-1]
    assert 'battery_cfg["control"] == "styr"' in refresh
    supervise = MAIN.split("battery_driver.supervise_power", 1)[0].rsplit("if (", 1)[-1]
    assert 'battery_cfg["control"] == "styr"' in supervise


# --- 5. Fail-closed skugga vid trasig inställningsfil -----------------------

def test_trasig_installningsfil_ger_skugglage(tmp_path, monkeypatch):
    path = tmp_path / "energywizard.json"
    monkeypatch.setattr(ew_settings, "PATH", str(path))
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    ew_settings._cache.update(mtime=None, data={})
    ew_settings._failed_cache.update(mtime=None, failed=False)
    assert ew_settings.load_failed() is False          # saknad fil: som förut
    assert shadow.active() is False
    path.write_text("{trasig json", encoding="utf-8")
    assert ew_settings.load_failed() is True
    assert shadow.active() is True                     # fail-closed
    path.write_text(json.dumps({"shadow_mode": False}), encoding="utf-8")
    assert ew_settings.load_failed() is False
    assert shadow.active() is False                    # lagad fil: skarp igen
    path.write_text(json.dumps(["inte", "ett", "objekt"]), encoding="utf-8")
    assert ew_settings.load_failed() is True
    assert shadow.active() is True


# --- 6. Fake-success-cache rensas vid skugga -> skarp -----------------------

def test_skugga_till_skarp_rensar_fake_success_cacher():
    helper = MAIN.split("def _clear_shadow_fake_success_caches", 1)[1].split("\ndef ", 1)[0]
    for name in ("last_sent_ev_limit.clear()", "_ev_limit_pending.clear()",
                 "last_sent_temp", "last_sent_water", "last_sent_spa_target",
                 "last_sent_spa_eco", "last_sent_operating_mode",
                 "last_sent_solar_limit", '_battery["last"] = None'):
        assert name in helper, name
    loop = MAIN.split("while True:", 1)[1][:600]
    assert "_shadow_was_active" in loop and "_clear_shadow_fake_success_caches()" in loop


# --- 7. Frusen elmätare är okänd --------------------------------------------

def _meter(monkeypatch, stamp):
    import homeassistant as ha
    monkeypatch.setattr(ha, "POWER_METER", {"power_w": "sensor.net"})
    state = {"state": "1000", "attributes": {"unit_of_measurement": "W"}}
    if stamp is not None:
        state["last_reported"] = stamp
    monkeypatch.setattr(ha, "_states_cache", {"sensor.net": state})
    monkeypatch.setattr(ha, "_get_numeric_state", lambda e: 1000.0)
    return ha


def test_frusen_elmatare_ar_okand(monkeypatch):
    old = (datetime.now(timezone.utc) - timedelta(seconds=300)).isoformat()
    assert _meter(monkeypatch, old).read_power_meter() is None


def test_farsk_eller_ostamplad_elmatare_lases(monkeypatch):
    fresh = datetime.now(timezone.utc).isoformat()
    assert _meter(monkeypatch, fresh).read_power_meter()["net_power_w"] == 1000.0
    assert _meter(monkeypatch, None).read_power_meter()["net_power_w"] == 1000.0


# --- 8. Gästbil: 0/okänt utrymme är 0 A --------------------------------------

def test_gastbil_utan_utrymme_laddar_inte():
    now = datetime(2026, 12, 18, 22, 0, tzinfo=timezone.utc)
    guest = {"kwh": 10, "until": None, "set_at": now.isoformat()}
    for available in (0, -3, None):
        amps, why = guest_charge.amps(now, guest, 0, max_a=16, phases=3,
                                      available_a=available, price_at=lambda t: 1.0)
        assert amps == 0 and "väntar" in why
    amps, _ = guest_charge.amps(now, guest, 0, max_a=16, phases=3,
                                available_a=12, price_at=lambda t: 1.0)
    assert amps == 10


# --- 9. Systemtestet respekterar ägarspärrar ---------------------------------

def test_systemtest_hoppar_over_blockerade_enheter(monkeypatch):
    import system_test
    writes = []

    class Driver:
        def read_state(self):
            return {"current_a": 0, "status": "paused", "target_temp": 38.0}

        def set_limit_a(self, a, reason=None):
            writes.append(("charger", a))
            return True

        def set_target_temp(self, v):
            writes.append(("spa", v))
            return True

        def set_room_temp(self, v):
            writes.append(("heatpump", v))
            return True

        def read_room_target(self):
            return 21.0

        turn_on = lambda self: writes.append(("turn_on", None))

    ctx = {"house_cfg": {}, "states": lambda: {},
           "battery": None, "heatpump": Driver(),
           "heatpump_blocked": "Pumpen styrs av sig själv.",
           "spa": Driver(), "spa_blocked": "Spa-styrningen är av.",
           "chargers": {"1": {"driver": Driver(), "label": "Laddbox (Bil)",
                              "connected": lambda st: True,
                              "blocked": "Laddboxen styrs av Tibber."}}}
    status = {}
    settings = {"system_test_restore_ops": [
        {"id": "heatpump", "value": 21.0}, {"id": "spa", "value": 38.0},
        {"id": "charger:1", "value": 0}]}

    class FakeSettings:
        @staticmethod
        def get(key, default=None):
            return settings.get(key, default)

        @staticmethod
        def update(**kw):
            settings.update(kw)

    # Återställningen skriver inte på blockerade enheter.
    system_test.recover(ctx, FakeSettings, shadow)
    assert writes == []

    started, _ = system_test.start(
        ctx, None, lambda k, v: status.update({k: v}), FakeSettings, shadow,
        sleep=lambda s: None, clock=time.monotonic)
    assert started
    for _ in range(100):
        if not system_test.active():
            break
        time.sleep(0.05)
    assert writes == []
    steps = json.loads(status[system_test.OVERRIDE_STATUS])["steps"]
    assert {s["id"] for s in steps} == {"heatpump", "spa", "charger:1"}
    assert all("Hoppades över" in s["note"] for s in steps)


def test_systemtest_ctx_markerar_agare():
    ctx = MAIN.split("def _system_test_ctx", 1)[1].split("\ndef ", 1)[0]
    assert "_gr_charger_blocked" in ctx
    assert "control_owners.pump_self()" in ctx
    assert "control_owners.spa_off()" in ctx


# --- 10. Skuggrapportknappen öppnar verifieringen ----------------------------

def test_skuggrapportknappen_oppnar_verifieringen():
    js = (ROOT / "webdashboard/static/news_systest.js").read_text(encoding="utf-8")
    assert 'postJSON("api/shadow", { active: false })' not in js
    sharp = js.split('getElementById("shadowreportsharp")', 1)[1]
    assert "window.openVerification" in sharp
