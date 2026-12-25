"""Punkt 4+5 (Emil 2026-12-25): skarp utan first_command_ok (10 aktiva,
9 utan verifieringskvitto, noll skickade kommandon) + gap indoor:none
28, säkring obekräftad 13, sol unavailable 10.

Bevisat i collectorn 2026-12-25: de 10 husen hade inga kommandon
alls registrerade — inte avvisade, inga. Rotorsakerna som låses här:
- "skarpt" utan verifiering fick generiskt systemtestkort vars knapp
  bara navigerade, och verifieringen gav kvitto utan provskrivning.
- Systemtestets godkända steg gav inget funnel-kvitto för drivrutiner
  som inte går via HA (Thermia/Easee/OCPP/Modbus).
- Vald givare/solmätare som slutat svara fick inget byte-förslag;
  förslaget fanns bara när ingenting var valt.
- Säkringsvalet fanns bara inne i verifieringen.
"""
import json
import os
import sys
import time

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import auto_found
import onboarding_status
import sanity_flags
import system_test
import verification

CFG = {"heat_pump": {"enabled": True, "driver": "husdata"},
       "power_meter": {"entities": {"power_w": "sensor.matare"}}}
NOW = 1_700_000_000


# ---- exakt nästa steg ---------------------------------------------------

def test_skarpt_utan_kvitto_verifierar_forst():
    settings = {"fuse_choice": {"a": 20}, "shadow_mode": False}
    assert onboarding_status.next_step(CFG, settings, {}, NOW,
                                       has_indoor=True) == {
        "id": "verify_sharp"}


def test_skarpt_med_kvitto_systemtest_efter_24h():
    settings = {"fuse_choice": {"a": 20}, "shadow_mode": False,
                "sharp_verification": {"ok": True}}
    assert onboarding_status.next_step(
        CFG, settings, {"sharp": NOW - 25 * 3600}, NOW,
        has_indoor=True) == {"id": "system_test"}
    assert onboarding_status.next_step(
        CFG, settings, {"sharp": NOW - 3600}, NOW,
        has_indoor=True) is None


def test_blockerande_sakring_och_matare_gar_fore_skarpt():
    # Säkring obekräftad i skarpt hus: exakt steg är säkringen, inte
    # systemtest — skyddet är blint tills storleken är vald.
    settings = {"shadow_mode": False, "sharp_verification": {"ok": True}}
    assert onboarding_status.next_step(
        CFG, settings, {"sharp": NOW - 99 * 3600}, NOW,
        has_indoor=True) == {"id": "choose_fuse"}
    cfg_no_meter = {"heat_pump": {"enabled": True, "driver": "husdata"}}
    assert onboarding_status.next_step(
        cfg_no_meter, {**settings, "fuse_choice": {"a": 20}}, {}, NOW,
        has_indoor=True) == {"id": "connect_meter"}


def test_klart_hus_inget_steg():
    settings = {"fuse_choice": {"a": 20}, "shadow_mode": False,
                "sharp_verification": {"ok": True}}
    assert onboarding_status.next_step(
        CFG, settings,
        {"sharp": NOW - 99 * 3600, "first_command_ok": NOW - 3600},
        NOW, has_indoor=True) is None


def test_sanity_flagga_aven_overifierat_skarpt():
    # Utan sharp-steg missades 9 av 10 hus av flaggan.
    assert sanity_flags.sharp_no_command_flag({}, NOW, mode="sharp")
    assert sanity_flags.sharp_no_command_flag({}, NOW, mode="shadow") == []
    assert sanity_flags.sharp_no_command_flag(
        {"first_command_ok": NOW - 10}, NOW, mode="sharp") == []


# ---- provskrivning även för skarpt utan kvitto --------------------------

def test_probe_needed():
    assert verification.probe_needed(True, {}) is True
    assert verification.probe_needed(False, {}) is True
    assert verification.probe_needed(
        False, {"sharp_verification": {"ok": True}}) is False


def test_probe_verdict_arlig_text_utan_skugglage():
    verdict = verification.probe_verdict(
        {"state": "done", "steps": [
            {"id": "heatpump", "name": "Värmepump", "ok": False,
             "note": "svarar inte"}]},
        ["heatpump"], was_shadow=False)
    assert verdict["ready"] is False
    assert "skuggläget är kvar" not in verdict["error"].lower()
    assert "verifieringen sparades inte" in verdict["error"]


# ---- systemtestets kvitto -----------------------------------------------

class _Settings:
    def __init__(self):
        self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, **kw):
        self.data.update(kw)


class _Shadow:
    @staticmethod
    def active():
        return False

    class bypass:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False


def _run_system_test(monkeypatch, hp):
    import funnel
    import homeassistant
    monkeypatch.setattr(homeassistant, "update_states", lambda: True)
    receipts = []
    monkeypatch.setattr(funnel, "record_command",
                        lambda svc, outcome: receipts.append((svc, outcome)))
    monkeypatch.setattr(funnel, "record_step",
                        lambda step, now=None: receipts.append(("step", step)))
    status = {}
    ctx = {"house_cfg": {}, "states": lambda: {},
           "battery": None, "heatpump": hp, "spa": None, "chargers": {}}
    ticks = [0.0]

    def fake_clock():
        ticks[0] += 10.0
        return ticks[0]

    started, _ = system_test.start(
        ctx, ["heatpump"],
        lambda key, value: status.update({key: value}),
        _Settings(), _Shadow, sleep=lambda s: None, clock=fake_clock)
    assert started
    for _ in range(3000):
        raw = status.get(system_test.OVERRIDE_STATUS)
        if raw and json.loads(raw).get("state") in ("done", "failed"):
            break
        time.sleep(0.01)
    return json.loads(status[system_test.OVERRIDE_STATUS]), receipts


def test_systemtest_godkant_steg_ger_first_command_ok(monkeypatch):
    class HP:
        room_target_step = 0.5

        def __init__(self):
            self.target = 21.0

        def read_room_target(self):
            return self.target

        def set_room_temp(self, value):
            self.target = value
            return True

    body, receipts = _run_system_test(monkeypatch, HP())
    assert body["steps"][0]["ok"] is True
    assert ("step", "first_command_ok") in receipts
    assert ("system_test", "confirmed") in receipts


def test_systemtest_misslyckat_steg_ger_inget_kvitto(monkeypatch):
    class HP:
        room_target_step = 0.5

        def read_room_target(self):
            return 21.0            # ändras aldrig: kommandot landar inte

        def set_room_temp(self, value):
            return True

    body, receipts = _run_system_test(monkeypatch, HP())
    assert body["steps"][0]["ok"] is False
    assert receipts == []


def test_config_tests_fristående_laddbox_och_samarbete():
    tests = system_test.config_tests(
        {"chargers": [{"id": "box1"}]}, {"control": "samarbete"})
    by_id = {t["id"]: t for t in tests}
    assert by_id["charger:box1"]["eligible"] is True
    assert by_id["battery"]["eligible"] is False
    assert "samarbete" in by_id["battery"]["reason"]


# ---- gap: död vald givare/solmätare --------------------------------------

DISCOVERY = {
    "cars": [],
    "indoor_sensors": [
        {"entity": "sensor.vardagsrum_temp", "name": "Vardagsrum",
         "value": 21.4}],
    "solar": {"pv_power_entity": "sensor.sol_ny", "name": "Växelriktare",
              "maker": "Growatt", "power_w": 850},
}


def test_dod_vald_innegivare_far_byteforslag():
    settings = {"sensors": {"indoor": [
        {"entity": "sensor.gammal_temp", "label": "Hall"}]}}
    proposals = auto_found.proposals(
        {}, DISCOVERY, settings=settings,
        live={"sensor.vardagsrum_temp"})
    indoor = [p for p in proposals if p["kind"] == "attach_indoor_sensor"]
    assert len(indoor) == 1
    assert indoor[0]["replaces_dead"] is True
    assert indoor[0]["value_now"] == 21.4


def test_innegivare_som_svarar_igen_ger_inget_forslag():
    # Auto-heal: vald givare lever -> inget kort, inget byte.
    settings = {"sensors": {"indoor": [
        {"entity": "sensor.gammal_temp", "label": "Hall"}]}}
    proposals = auto_found.proposals(
        {}, DISCOVERY, settings=settings,
        live={"sensor.vardagsrum_temp", "sensor.gammal_temp"})
    assert [p for p in proposals
            if p["kind"] == "attach_indoor_sensor"] == []
    # Okänt läge (HA onåbar): påstå aldrig att givaren är död.
    proposals = auto_found.proposals({}, DISCOVERY, settings=settings,
                                     live=None)
    assert [p for p in proposals
            if p["kind"] == "attach_indoor_sensor"] == []


SOLAR_CFG = {"solar": {"enabled": True, "driver": "generic_number",
                       "entities": {"pv_power_w": "sensor.sol_gammal",
                                    "export_limit_pct": "number.grans"}}}


def test_dod_solmatare_far_byteforslag_med_varde():
    proposals = auto_found.proposals(SOLAR_CFG, DISCOVERY,
                                     live={"sensor.sol_ny"})
    solar = [p for p in proposals if p["kind"] == "replace_solar_meter"]
    assert len(solar) == 1
    assert solar[0]["value_now_w"] == 850
    assert solar[0]["dead_entity"] == "sensor.sol_gammal"


def _solar_only(proposals):
    return [p for p in proposals if p["kind"] == "replace_solar_meter"]


def test_solmatare_som_svarar_eller_okand_ger_inget_forslag():
    assert _solar_only(auto_found.proposals(
        SOLAR_CFG, DISCOVERY,
        live={"sensor.sol_ny", "sensor.sol_gammal"})) == []
    assert _solar_only(auto_found.proposals(
        SOLAR_CFG, DISCOVERY, live=None)) == []
    # Märkesdrivrutin äger sina entiteter: byt aldrig tyst under den.
    cfg = {"solar": {"enabled": True, "driver": "solaredge",
                     "entities": {"pv_power_w": "sensor.sol_gammal"}}}
    assert _solar_only(auto_found.proposals(
        cfg, DISCOVERY, live={"sensor.sol_ny"})) == []


def test_solbyte_ror_bara_matentiteten():
    proposal = [p for p in auto_found.proposals(
        SOLAR_CFG, DISCOVERY, live={"sensor.sol_ny"})
        if p["kind"] == "replace_solar_meter"][0]
    cfg = json.loads(json.dumps(SOLAR_CFG))
    auto_found.apply(cfg, proposal)
    assert cfg["solar"]["entities"] == {
        "pv_power_w": "sensor.sol_ny",
        "export_limit_pct": "number.grans"}
    assert cfg["solar"]["driver"] == "generic_number"
