"""Emil topp 3 (2026-12-23) punkt 2+3, EW-delen.

2) Godkänn-allt-kort: rekommenderade med varför + faktiska värden godkänns
   med ett tryck, osäkra enheter får egna val, aldrig dubbelstyrning.
3) Verifiering automatiskt i bakgrunden under skuggläge: grönt först när
   inget blockerar/varnar, provskrivning i skarpt-trycket med ärlig dom —
   misslyckat eller ogenomförbart prov startar aldrig skarp styrning.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import home_search as hs
import verification as v


def _device(kind="meter", name="Tibber Pulse", maker="Tibber", **over):
    device = {"kind": kind, "name": name, "maker": maker,
              "paths": [{"source": "ha", "can_read": True,
                         "can_control": False, "local": True,
                         "live_value": 1840, "unit": "W"}]}
    device.update(over)
    return device


def test_rekommenderad_med_varfor_och_faktiska_varden():
    plan = hs.approval_plan(hs.dedupe([_device()]))
    assert len(plan["recommended"]) == 1 and not plan["uncertain"]
    row = plan["recommended"][0]
    assert row["owner"] == "ha" and row["reserve"] == []
    assert row["live_value"] == 1840 and row["unit"] == "W"
    assert row["why"] and "skuggläge" in plan["why"].lower()


def test_osaker_sammanslagning_och_okand_styrbar_far_egna_val():
    a = {"kind": "solar", "name": "Growatt", "maker": "Growatt",
         "paths": [{"source": "ha", "live_value": 2400, "unit": "W"}]}
    b = {"kind": "solar", "name": "Growatt växelriktare", "maker": "Growatt",
         "paths": [{"source": "mqtt", "live_value": 2410, "unit": "W",
                    "availability": True}]}
    unknown = {"kind": "heat_pump", "name": "Mystisk pump",
               "paths": [{"source": "ha", "can_control": True,
                          "live_value": 21.0, "unit": "°C"}]}
    plan = hs.approval_plan(hs.dedupe([a, b, unknown]))
    assert not plan["recommended"]
    assert len(plan["uncertain"]) == 2
    reasons = " ".join(r for row in plan["uncertain"] for r in row["reasons"])
    assert "samma enhet" in reasons and "Okänd enhet" in reasons


def test_saknat_varde_och_tyst_vag_ar_osakert():
    no_live = _device()
    no_live["paths"][0]["live_value"] = None
    plan = hs.approval_plan(hs.dedupe([no_live]))
    assert not plan["recommended"]
    assert "Inget aktuellt värde" in plan["uncertain"][0]["reasons"][0]


def test_tva_matare_troligaste_rekommenderas_ovriga_reserv():
    # Emil 2026-12-24 punkt 3 ersätter topp-3-regeln: troligaste
    # rekommenderas, övriga reserv med Spara ändå-knapp — aldrig båda
    # i godkänn-allt, aldrig återvändsgränd.
    pulse = _device()
    shelly = _device(name="Shelly EM", maker="Shelly")
    shelly["paths"][0]["live_value"] = 900
    plan = hs.approval_plan(hs.dedupe([pulse, shelly]))
    assert [r["name"] for r in plan["recommended"]] == ["Tibber Pulse"]
    assert len(plan["uncertain"]) == 1
    assert plan["uncertain"][0]["reserve_device"] is True
    assert "Reserv" in plan["uncertain"][0]["reasons"][0]


def test_okant_brus_ingar_inte_i_planen():
    noise = {"kind": "device", "name": "Någon pryl",
             "paths": [{"source": "lan", "can_control": False}]}
    plan = hs.approval_plan(hs.dedupe([_device(), noise]))
    assert len(plan["recommended"]) == 1
    assert plan["skipped_unknown"] == 1


def test_search_home_och_demo_bar_godkannplanen():
    result = hs.search_home(ha_devices=[_device()])
    assert result["approval"]["recommended"]
    demo = hs.demo_house()
    assert demo["approval"]["recommended"]
    # Demohusets pump är EN enhet med två vägar: exakt en ägare.
    pump = next(r for r in demo["approval"]["recommended"]
                if r["kind"] == "heat_pump")
    assert pump["owner"] == "modbus" and pump["reserve"] == ["ha"]


FULL = {
    "_fuse_in_file": True, "fuse": {"main_fuse_a": 20},
    "power_meter": {"driver": "tibber_pulse"},
    "evs": [{"id": "a", "name": "Bil", "charger": {"id": "box1"}}],
    "battery": {"enabled": True, "control": "styr"},
    "heat_pump": {"enabled": True, "driver": "shelly",
                  "entities": {"water_temp": "sensor.vv",
                               "outdoor_temp": "sensor.ute"}},
    "solar": {"enabled": True}, "spa": {"enabled": False},
}


def test_bakgrund_gron_utan_varningar():
    items = v.build_items(FULL, {"price_area": "SE3"},
                          indoor_labels=["Vardagsrum"])
    bg = v.background_status(items)
    assert bg["state"] == "green" and bg["ready"]
    assert len(bg["auto_ok"]) == len(items)


def test_bakgrund_varning_kraver_anvandarens_ogon():
    items = v.build_items(FULL, {}, indoor_labels=[])  # ingen innegivare
    bg = v.background_status(items)
    assert bg["state"] == "attention" and not bg["ready"]
    assert [r["id"] for r in bg["attention"]] == ["innetemp"]
    # Bekräftad varning (draft) släpper igenom till grönt.
    assert v.background_status(items, confirmed=["innetemp"])["ready"]


def test_bakgrund_blockerande_ar_aldrig_gron():
    cfg = {**FULL, "power_meter": {}}
    items = v.build_items(cfg, {}, indoor_labels=["Vardagsrum"])
    bg = v.background_status(items, confirmed=[i["id"] for i in items])
    assert bg["state"] == "blocked" and not bg["ready"]
    assert bg["blocked"][0]["id"] == "lastmatare"


def _status(steps, state="done", reads=None):
    return {"state": state, "steps": steps, "reads": reads or [],
            "summary": "sammanfattning"}


def test_prov_godkant_med_hoppade_steg_synliga():
    verdict = v.probe_verdict(_status([
        {"id": "heatpump", "name": "Värmepump", "ok": True, "note": "ok"},
        {"id": "charger:1", "name": "Laddbox", "ok": None,
         "note": "ingen bil inkopplad"},
    ]), picked=["heatpump", "charger:1"])
    assert verdict["ready"] and verdict["state"] == "passed"
    assert [r["name"] for r in verdict["skipped"]] == ["Laddbox"]


def test_prov_misslyckat_blockerar_skarpt():
    verdict = v.probe_verdict(_status([
        {"id": "battery:hold", "name": "Batteri: Håll", "ok": False,
         "note": "rörde sig"},
    ]), picked=["battery"])
    assert not verdict["ready"] and verdict["state"] == "failed"
    assert "Skuggläget är kvar" in verdict["error"]


def test_prov_ogenomforbart_ar_inte_gront():
    verdict = v.probe_verdict(_status([
        {"id": "charger:1", "name": "Laddbox", "ok": None,
         "note": "ingen bil inkopplad"},
    ]), picked=["charger:1"])
    assert not verdict["ready"]
    assert "Ingen provskrivning kunde genomföras" in verdict["error"]


def test_prov_avbrutet_och_utan_prov_ar_arliga():
    aborted = v.probe_verdict(_status([], state="failed"), picked=["spa"])
    assert not aborted["ready"]
    running = v.probe_verdict(_status([], state="running"), picked=["spa"])
    assert running["state"] == "running" and not running["ready"]
    no_probe = v.probe_verdict(_status([]), picked=[])
    assert no_probe["ready"] and no_probe["no_probe"] is True


def test_prov_lasfel_foljer_med_i_domen():
    verdict = v.probe_verdict(_status(
        [{"id": "spa", "name": "Spabad", "ok": True, "note": "ok"}],
        reads=[{"device": "Bil", "items": [
            {"label": "Laddnivå", "status": "fail", "note": "svarar inte"}]}]),
        picked=["spa"])
    assert verdict["ready"]
    assert verdict["read_fails"][0]["device"] == "Bil"


def test_api_och_ui_haller_flodena():
    root = os.path.join(os.path.dirname(__file__), "..")
    app = open(os.path.join(root, "webdashboard", "app.py"),
               encoding="utf-8").read()
    # Godkänn-allt (Emil 2026-12-24 punkt 1): bara ägaren, sparar i
    # house_config via _save_approved med snapshot/ångra och skuggläge
    # på — aldrig bara ägarval (fake-successen). Bevis i
    # tests/test_godkann_spara.py.
    approve = app.split("/api/home-search/approve-all", 1)[1] \
        .split("/api/home-search/restore", 1)[0]
    assert "_home_search_owner" in approve
    assert "_save_approved" in approve
    save = app.split("def _save_approved", 1)[1].split("def _disk_free_ok", 1)[0]
    assert "house_config" in save and "snapshot" in save
    assert "shadow_mode=True" in save and "equipment_saved" in save
    # Skarpt-trycket begär provet före pending och aktiverar först vid
    # grön dom; misslyckat prov lämnar pending rensad och skuggan på.
    # Samma skarpt-väg delas av verifieringstrycket och godkänn-
    # kortets aktiv-standard (_start_sharp_activation).
    activate = app.split("def _start_sharp_activation", 1)[1] \
        .split("# Månadsrapport", 1)[0]
    assert activate.index("_request_system_test") < \
        activate.index("_PROBE_PENDING: pending")
    assert '"probing": True' in activate
    assert "_start_sharp_activation" in app.split(
        "/api/verification/activate", 1)[1].split("# Månadsrapport", 1)[0]
    assert "_reconcile_sharp_probe" in app
    assert '"background": background' in app
    js = open(os.path.join(root, "webdashboard", "static", "app.js"),
              encoding="utf-8").read()
    assert "hsapproveall" in js and "Osäkra enheter" in js
    vjs = open(os.path.join(root, "webdashboard", "static",
                            "verification.js"), encoding="utf-8").read()
    assert "backgroundHtml" in vjs and "pollProbe" in vjs
    assert "Provskrivningen gick inte igenom" in vjs
