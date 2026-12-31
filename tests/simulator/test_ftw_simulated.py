"""FTW-drivrutinerna genom vår Lua-brygga mot Sourcefuls enhetssimulator.

Simulatorn är srcfl/device-simulator (MIT, Copyright (c) 2026 Sourceful Labs
AB) och körs bara i GitHub Actions (.github/workflows/simulator.yml), där
start_sims.sh startat en simulerad växelriktare per drivrutin plus ett
mätarhus med SDM630. Läsning ska stämma med det simulerade huset (sol 3 kW,
batteri 50 %) med FTW:s tecken: pv.w negativ = produktion, battery.w positiv
= laddning, meter.w positiv = import. Ett teckenfel rapporteras som känd
avvikelse (xfail), det passerar aldrig tyst via abs(). Styrning provas för
hybriderna: efter "ladda 2 kW" ska batteriet ladda, efter "ladda ur" ladda ur.
Resultatet skrivs till out/report.json (artefakt). Utan simulatorn hoppas
testerna över; våra egna drivrutiner provas i test_own_drivers_simulated.py.
"""
import json
import os
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
DEVICES = HERE / "out" / "devices.json"
REPORT = HERE / "out" / "report.json"
pytestmark = pytest.mark.skipif(not DEVICES.exists(), reason="simulatorn körs bara i GitHub Actions")
pytest.importorskip("lupa")

from lua_host import LuaDriver, FTW_DIR  # noqa: E402


# Kända avvikelser mellan FTW-drivrutinen och simulatorn (rapporteras, gör inte körningen röd)
KNOWN_READ_GAPS = {
    "fronius": "FTW:s fronius-drivrutin läser solen som 0 W mot simulatorns Fronius GEN24 (2026-11-06)",
    "ferroamp_modbus": "simulatorns ferroamp-profil saknar RevD-registeruppsättningen (inget RegisterSetName i "
                       "srcfl/device-simulator vid låst version), så drivrutinen kan läsa 0/inget - vår egen "
                       "Ferroamp-drivrutin provas i stället mot fake_devices.EnergyHub i vanlig CI",
}


def _devices():
    return json.loads(DEVICES.read_text()) if DEVICES.exists() else []


def _report(driver, **kv):
    r = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    r.setdefault(driver, {}).update(kv)
    REPORT.write_text(json.dumps(r, indent=1, ensure_ascii=False))


def _poll(drv, n=4, wait=1.5):
    em = {}
    for _ in range(n):
        em, _nxt = drv.poll()
        if em.get("battery") or em.get("pv"):
            time.sleep(wait)
            em, _nxt = drv.poll()
            break
        time.sleep(wait)
    return em


def test_simulatorn_startade_alla_hus():
    # Tyst bortfall är inte täckning: varje drivrutin start_sims.sh lovar ska
    # finnas i devices.json, annars ska körningen bli röd och säga vilken.
    got = {d["driver"] for d in _devices()}
    want = {"sungrow", "huawei", "solaredge", "fronius", "sma", "solis", "deye",
            "pixii", "ferroamp_modbus", "sdm630"}
    assert want <= got, f"simulatorhus saknas: {sorted(want - got)} (fick {sorted(got)})"


@pytest.mark.parametrize("dev", [d for d in _devices() if d.get("kind") != "meter"],
                         ids=lambda d: d["driver"])
def test_lasning_stammer_med_huset(dev):
    drv = LuaDriver(os.path.join(FTW_DIR, dev["driver"] + ".lua"), host="127.0.0.1", port=dev["modbus_port"],
                    unit_id=dev["unit_id"], log=lambda *a: None)
    try:
        em = _poll(drv)
    finally:
        drv.close()
    _report(dev["driver"], emits={k: {kk: v for kk, v in (vv or {}).items() if kk in ("w", "W", "soc", "SoC_nom_fract")} for k, vv in em.items()})
    assert em, f"{dev['driver']}: inget rapporterat"
    pv_d = em.get("pv") or {}
    pv = pv_d.get("w", pv_d.get("W"))
    if dev["driver"] in KNOWN_READ_GAPS and (pv is None or abs(pv) < 1):
        _report(dev["driver"], read_ok=False, note=KNOWN_READ_GAPS[dev["driver"]])
        pytest.xfail(KNOWN_READ_GAPS[dev["driver"]])
    if pv is not None:
        # FTW:s tecken: produktion är negativ. Positiv sol är ett teckenfel i
        # drivrutinen eller simulatorn - rapportera det, dölj det inte med abs().
        if pv > 0:
            note = f"teckenfel: pv.w {pv} W positiv, FTW-konventionen är negativ produktion"
            _report(dev["driver"], read_ok=False, note=note)
            pytest.xfail(note)
        assert abs(-pv - dev["spec"]["pv_w"]) <= 0.25 * dev["spec"]["pv_w"], \
            f"sol {pv} W, väntat ~{-dev['spec']['pv_w']} (negativ produktion)"
    bat_d = em.get("battery") or {}
    soc = bat_d.get("soc", bat_d.get("SoC_nom_fract"))
    if soc is not None:
        soc = soc * 100 if soc <= 1 else soc
        assert abs(soc - dev["spec"]["soc_pct"]) <= 3, f"laddnivå {soc} %, väntat ~{dev['spec']['soc_pct']}"
    _report(dev["driver"], read_ok=True)


@pytest.mark.parametrize("dev", [d for d in _devices() if d.get("kind") == "meter"],
                         ids=lambda d: d["driver"])
def test_matare_fasstrommar_och_importtecken(dev):
    """SDM630 i mätarhuset: import 900/600/300 W. Fasordning, fasströmmar
    (900 W / 230 V ≈ 3,9 A på L1) och importtecknet ska stämma var för sig -
    en fasförväxling eller ett teckenfel syns inte i totalen."""
    drv = LuaDriver(os.path.join(FTW_DIR, dev["driver"] + ".lua"), host="127.0.0.1",
                    port=dev["modbus_port"], unit_id=dev["unit_id"], log=lambda *a: None)
    try:
        meter = {}
        for _ in range(6):
            meter = drv.poll()[0].get("meter") or {}
            if meter.get("w") is not None:
                break
            time.sleep(1.5)
    finally:
        drv.close()
    _report(dev["driver"], emits={"meter": {k: meter.get(k) for k in
            ("w", "l1_w", "l2_w", "l3_w", "l1_a", "l2_a", "l3_a", "l1_v", "hz")}})
    assert meter.get("w") is not None, f"sdm630: ingen mätarläsning {meter}"
    house = dev["house_w"]
    assert abs(meter["w"] - sum(house)) <= 0.15 * sum(house), \
        f"meter.w {meter['w']} W, väntat import ~{sum(house)} W (positiv)"
    for i, phase in enumerate(("l1", "l2", "l3")):
        w, a = meter.get(f"{phase}_w"), meter.get(f"{phase}_a")
        assert w is not None and abs(w - house[i]) <= 0.2 * house[i], \
            f"{phase}_w {w} W, väntat ~{house[i]} W"
        assert a is not None and abs(abs(a) - house[i] / 230.0) <= 0.25 * house[i] / 230.0 + 0.2, \
            f"{phase}_a {a} A, väntat ~{house[i] / 230.0:.1f} A"
    _report(dev["driver"], read_ok=True)


@pytest.mark.parametrize("dev", [d for d in _devices() if d["spec"].get("battery_kwh")], ids=lambda d: d["driver"])
def test_styrning_laddar_och_laddar_ur(dev):
    """Informativt: vilka drivrutiners styrning som fungerar mot simulatorn (underlag för FTW_CONTROL_VERIFIED)."""
    drv = LuaDriver(os.path.join(FTW_DIR, dev["driver"] + ".lua"), host="127.0.0.1", port=dev["modbus_port"],
                    unit_id=dev["unit_id"], allow_write=True, config={"nominal_w": 10000}, log=lambda *a: None)
    out = {}
    try:
        _poll(drv, n=2)
        if drv.L.globals().driver_command is None:
            _report(dev["driver"], control="ingen driver_command")
            pytest.skip("drivrutinen har ingen styrning")
        for name, w in (("charge", 2000), ("discharge", -2000)):
            ok = drv.command("battery", w, {"source": "ci"})
            got = None
            for _ in range(45):                                  # simulatorn svarar med modellens egen fördröjning
                time.sleep(1.0)
                b = drv.poll()[0].get("battery") or {}
                got = b.get("w", b.get("W"))
                if got is not None and ((w > 0 and got > 500) or (w < 0 and got < -500)):
                    break
            out[name] = {"command_ok": bool(ok), "battery_w": got}
        try:
            drv.L.globals().driver_default_mode and drv.L.globals().driver_default_mode()
        except Exception:
            pass
    finally:
        drv.close()
    works = all(v["battery_w"] is not None and ((k == "charge" and v["battery_w"] > 500) or (k == "discharge" and v["battery_w"] < -500))
                for k, v in out.items())
    _report(dev["driver"], control=out, control_ok=works)
    if not works:
        pytest.xfail(f"{dev['driver']}: styrningen följde inte i simulatorn: {out}")
