"""#901: Hemmet var ett streck när batteriet laddade ur och solgivaren saknades.

Nätet visade köp och kabeln gick in i huset, så urladdningen såg ut som samma
el från nätet. Känt batteri räcker för att räkna hemmet. Saknad sol sägs vara
okänd och räknas inte som produktion. Bara nätet förblir okänt (#800).
"""
import live_flow


def _nodes(row):
    return {n["key"]: n for n in live_flow.nodes(row)["nodes"]}


def test_hus_nar_batteriet_ar_kant_och_solen_saknas():
    n = _nodes({"net_power": 8600, "battery_power_w": -808, "battery_soc": 10})
    assert n["hus"]["w"] == 9408
    assert n["hus"]["detail"] == "9,4 kW · sol okänd"
    assert n["sol"]["w"] is None
    assert n["nat"]["detail"].startswith("Köper")
    assert "Laddar ur" in n["batteri"]["detail"]


def test_kand_sol_far_ingen_okand_markning():
    n = _nodes({"net_power": 8600, "pv_power_w": 0, "battery_power_w": -808})
    assert n["hus"]["w"] == 9408
    assert n["hus"]["detail"] == "9,4 kW"


def test_loggad_husforbrukning_gar_fore_gissningen():
    n = _nodes({"net_power": 8600, "battery_power_w": -808, "house_consumption_w": 5000})
    assert n["hus"]["w"] == 5000
    assert "sol okänd" not in n["hus"]["detail"]


def test_saknad_sol_och_orimligt_negativt_hus_visas_inte():
    n = _nodes({"net_power": 1000, "battery_power_w": 5000})
    assert n["hus"]["w"] is None
    assert n["hus"]["detail"] == "–"


def test_sol_utan_batteri_hittar_inte_pa_huset():
    n = _nodes({"net_power": 2000, "pv_power_w": 400})
    assert n["hus"]["w"] is None


def test_oversiktens_hustext_ligger_under_taket_och_delar_upp():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    js = (root / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (root / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    assert 'text-anchor="middle">Hemmet ${hus && hus.w != null ? fw(hus.w) : "–"}</text>' in js
    assert "w2-balance" in js and "w2-balance" in css
    assert 'indexOf("sol okänd")' in js
    # Bilden först, sedan uppdelningen, sedan valet av husbild.
    assert js.index('class="w2-house"') < js.index("${balance}") < js.index("${choice}")
