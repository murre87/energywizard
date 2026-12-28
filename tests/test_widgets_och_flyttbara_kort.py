"""Tester för flyttbara kort på skärmen, Kommande körningar, Prisgraf och modulärt widget-underlag (Emil 2026-12-28)."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import update_check as uc  # noqa: E402
import widget_summary as ws  # noqa: E402


def test_widget_summary_price_bars_best_window_and_runs_match_schema():
    schema = json.loads((ROOT / "contracts" / "widget-summary.schema.json").read_text(encoding="utf-8"))
    now = datetime(2026, 12, 28, 22, 0, tzinfo=timezone.utc)
    slots = []
    for i in range(48):
        t = now + timedelta(minutes=15 * i)
        # Billig nattgrop timme +2h..+4h (kvart 8..15)
        cheap_slot = 8 <= i < 16
        p = 0.18 if cheap_slot else (1.45 if 24 <= i < 32 else 0.62)
        slots.append({
            "t": t.isoformat(),
            "price": p,
            "spot": round(p * 0.5, 3),
            "heat": "CHEAP" if 12 <= i < 18 else "COMFORT",
            "hw": 6 <= i < 10,
            "bat": "charge" if 8 <= i < 16 else ("discharge" if 26 <= i < 30 else "idle"),
            "soc": 64,
            "ev": {"polestar": 11.0} if 10 <= i < 20 else {},
        })
    flow = {
        "nodes": [
            {"key": "nat", "w": 1400, "active": True},
            {"key": "hus", "w": 900, "active": True},
            {"key": "batteri", "w": 0, "detail": "64 %", "active": False},
            {"key": "ev_polestar", "label": "Polestar 2", "w": 0, "detail": "72 %", "active": False},
        ],
        "why": {"ev": "Laddar i natt kl 00:30"},
    }
    res = ws.build_summary(
        flow,
        {"slots": slots},
        now=now,
        savings_periods={"today": {"saved_kr": 18.4, "pct": 24.0}, "month": {"saved_kr": 412.0, "pct": 31.0}},
        role="owner",
    )
    assert res["ok"] is True
    assert len(res["price_bars"]) == 12
    assert res["price_bars"][0]["now"] is True
    assert res["best_window"] is not None
    assert res["best_window"]["avg_price"] == 0.18
    assert res["best_window"]["pct_below_now"] > 50
    kinds = [r["kind"] for r in res["runs"]]
    assert "hw" in kinds
    assert "bat_charge" in kinds
    assert "ev" in kinds
    assert "heat" in kinds
    assert "bat_use" in kinds
    ev_run = next(r for r in res["runs"] if r["kind"] == "ev")
    assert ev_run["label"] == "Polestar 2"

    try:
        import jsonschema
        jsonschema.validate(instance=res, schema=schema)
    except ImportError:
        assert set(res.keys()) <= set(schema["properties"].keys())


def test_android_status_direct_apk_asset(monkeypatch):
    uc._android_state.update(at=0.0, result=None, busy=False)
    import requests

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "tag_name": "v0.4.1",
                "html_url": "https://github.com/murre87/energywizard-android/releases/tag/v0.4.1",
                "assets": [
                    {"name": "energywizard-android.apk", "browser_download_url": "https://example.invalid/ew.apk"}
                ],
            }

    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp())
    st = uc.android_status(block=True)
    assert st["latest"] == "v0.4.1"
    assert st["apk"] == "https://example.invalid/ew.apk"


def test_ewapp_inline_anpassa_och_kommande_korningar_i_node():
    probe = r"""
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const element = () => ({ innerHTML: '', textContent: '', style: { setProperty() {} }, dataset: {},
  classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, removeAttribute() {}, querySelector: () => null, querySelectorAll: () => [],
  getBoundingClientRect: () => ({ bottom: 0, top: 0 }), scrollTop: 0, scrollHeight: 0, clientHeight: 800,
  replaceWith() {}, remove() {}, addEventListener() {}, removeEventListener() {} });
const store = {};
const app = element(), tabs = element(), sheet = element();
const ctx = vm.createContext({ console,
  document: { documentElement: element(), body: element(), hidden: false,
    querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet : null,
    querySelectorAll: () => [],
    getElementById: () => null, addEventListener() {}, createElement: () => element() },
  localStorage: { getItem: k => (k in store ? store[k] : null),
    setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
  navigator: { userAgent: 'Mozilla/5.0 Chrome/131 Mobile EnergyWizardAndroid/0.3.4' }, location: { search: '' },
  URLSearchParams, innerWidth: 390, innerHeight: 844,
  history: { replaceState() {} }, addEventListener() {},
  matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
  setInterval: () => 0, clearInterval() {},
  fetch: async () => ({ status: 200, ok: true, json: async () => ({}) }) });
ctx.window = ctx;
vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
const t0 = Date.now();
const slots = Array.from({ length: 24 }, (_, i) => ({
  t: new Date(t0 + i * 900e3).toISOString(),
  price: i >= 4 && i < 12 ? 0.19 : 0.78,
  spot: 0.15,
  hw: i >= 2 && i < 6,
  bat: i >= 4 && i < 10 ? 'charge' : 'idle',
  ev: i >= 6 && i < 14 ? { polestar: 11 } : {},
  heat: 'COMFORT'
}));
vm.runInContext(`
  ROLE = "owner"; VIEWAS = ""; ME = "owner"; page = "hem";
  S = { ok: true, health: [], currency_symbol: "kr", cars: [{ key: "polestar", name: "Polestar 2", soc: 72, home: true, plugged: true, charging: false, power_kw: 0 }] };
  EN = { solar: { w: 0 }, grid: { net_w: 1400, spot_price: 0.42, total_purchase_price: 1.18 }, house: { inside: 21.2, target: 21, water: 51 }, alerts: [{ level: "warn", device: "Spabad", title: "Varning", text: "T", hint: "H" }] };
  PC = ${JSON.stringify({ slots })};
  UPD = { ok: true, android: { latest: "v0.4.0", apk: "https://example.invalid/ew.apk" } };
`, ctx);
let hem = vm.runInContext('pageHem()', ctx);
assert.match(hem, /Kommande körningar/, 'Kommande körningar visas när plan finns');
assert.match(hem, /Polestar 2/, 'bilens planerade körning visas i tidslinjen');
assert.match(hem, /Anpassa/, 'Anpassa-knapp på Hem');
assert.ok(!hem.includes('pgraphcard'), 'Prisgraf är valbar (av som standard)');
// Slå på Anpassa-läge: dra-handtag, låst varning och valbar Prisgraf syns
vm.runInContext('cardEditMode = true', ctx);
let editHtml = vm.runInContext('pageHem()', ctx);
assert.match(editHtml, /ew-dragh/, 'dra-handtag i Anpassa-läge');
assert.match(editHtml, /Prisgraf/, 'valbara Prisgraf-kortet syns i Anpassa-läge');
assert.match(editHtml, /🔒/, 'varningskortet är låst');
// Slå på Prisgraf och flytta upp Kommande körningar före Spotpris
vm.runInContext('toggleCardInline("hem-prisgraf"); moveCardInline("hem-korningar", -3); cardEditMode = false;', ctx);
hem = vm.runInContext('pageHem()', ctx);
assert.ok(hem.includes('pgraphcard'), 'Prisgraf visas efter påslag');
assert.ok(hem.indexOf('Kommande körningar') < hem.indexOf('Spotpris'), 'Kommande körningar flyttad överst');
// Android < 0.4.0 får direktuppdateringsraden
const bar = vm.runInContext('appUpdateBar()', ctx);
assert.match(bar, /https:\/\/example\.invalid\/ew\.apk/, 'äldre Android-app får direktlänk till APK');
"""
    res = subprocess.run(["node", "-e", probe], cwd=str(ROOT), capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
