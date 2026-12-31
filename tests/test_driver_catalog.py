"""Drivrutinskatalog med ärlig status (steg 4 av 6).

Låser: katalogen genereras ur registren (sajt-JSON får aldrig ruttnar),
bevisnivåer överdrivs aldrig (FTW-verifiering/simulator/skuggläge är
inte "provad skarp"), simulatorbevisen matchar testerna som faktiskt
körs, och texterna finns på alla 15 språk på sajt- och appytorna.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
sys.path.insert(0, str(ROOT / "scripts"))

import brand_control  # noqa: E402
import driver_catalog  # noqa: E402
import ftw_discovery  # noqa: E402
import generate_driver_catalog  # noqa: E402

CATALOG = driver_catalog.build_catalog()
ENTRIES = CATALOG["entries"]
LANGS = ["sv", "en", "de", "fr", "it", "pt", "cs", "ro", "is", "ar",
         "he", "id", "vi", "ja", "zh"]


def _find(source, brand=None, driver=None, role=None):
    return [e for e in ENTRIES if e["source"] == source
            and (brand is None or e["brand"] == brand)
            and (driver is None or e["driver"] == driver)
            and (role is None or e["role"] == role)]


def test_katalogen_tacker_alla_register():
    assert CATALOG["summary"]["brand_rows"] == (
        len(brand_control.BRANDS) + len(driver_catalog.EXTRA_ROWS))
    ftw = [m for m in ftw_discovery.catalog() if m["driver"] != "hello"]
    assert CATALOG["summary"]["ftw_drivers"] == len(ftw)
    assert not _find("ftw", driver="hello")  # exempeldrivrutin är inget stöd
    for e in ENTRIES:
        assert e["proof"] in driver_catalog.PROOFS
        assert e["control"] in driver_catalog.CONTROLS
        assert e["roles"] and all(r in driver_catalog.ROLES for r in e["roles"])
        assert e["search"]


def test_sajt_json_ar_farsk_ur_registren():
    on_disk = (ROOT / "docs" / "data" / "driver-catalog.json").read_text(
        encoding="utf-8")
    assert on_disk == generate_driver_catalog.render(), (
        "docs/data/driver-catalog.json är inaktuell — kör "
        "scripts/generate_driver_catalog.py")


def test_provad_skarp_bara_ur_registrets_provad():
    # Bara märkesrader som registret säger "provad" får ew_hardware.
    provad = {(b, r) for b, r, level, _v, _n in brand_control.BRANDS
              if level == "provad"}
    for e in ENTRIES:
        if e["proof"] == "ew_hardware":
            assert e["source"] == "brand"
            assert (e["brand"], e["role"]) in provad
    # FTW:s egen verifiering är sin egen nivå, aldrig vår.
    for e in _find("ftw"):
        assert e["proof"] != "ew_hardware"
        if e["verification"] in ("production", "tested") \
                and e["driver"] not in driver_catalog.SIMULATOR_FTW \
                and e["driver"] not in driver_catalog.SIMULATOR_GAPS:
            assert e["proof"] == "ftw_hardware"


def test_styrning_och_lasning_ar_arlig():
    for brand, role, level, _via, _note in brand_control.BRANDS:
        e = _find("brand", brand=brand, role=role)[0]
        if level == "saknas":
            assert e["control"] == "missing" and e["proof"] == "missing"
        elif level == "lases" or role == "meter":
            assert e["control"] == "read", (brand, role)
    # read_only-drivrutiner får aldrig se ut som styrning (#1049).
    for meta in ftw_discovery.catalog():
        if meta["read_only"] and meta["driver"] != "hello":
            assert _find("ftw", driver=meta["driver"])[0]["control"] == "read"


def test_simulatorbevis_matchar_testerna_som_kors():
    own = (ROOT / "tests" / "simulator"
           / "test_own_drivers_simulated.py").read_text(encoding="utf-8")
    for tests in driver_catalog.SIMULATOR_OWN.values():
        for name in tests:
            assert f"def {name}" in own, name
    for name in driver_catalog.SIMULATOR_OWN_OCPP:
        assert f"def {name}" in own, name
    ftw = (ROOT / "tests" / "simulator"
           / "test_ftw_simulated.py").read_text(encoding="utf-8")
    want = re.search(r"want = \{([^}]*)\}", ftw).group(1)
    want = set(re.findall(r'"([^"]+)"', want))
    gaps = set(re.findall(r'^\s+"(\w+)":', ftw.split("KNOWN_READ_GAPS")[1]
                           .split("}")[0], re.M))
    assert set(driver_catalog.SIMULATOR_GAPS) == gaps
    assert set(driver_catalog.SIMULATOR_FTW) == want - gaps
    # Kända avvikelser bevisar inget och märks som lucka.
    for driver in driver_catalog.SIMULATOR_GAPS:
        e = _find("ftw", driver=driver)[0]
        assert e["proof"] == "unproven" and e["proof_note"] == "simulator_gap"
    for driver in driver_catalog.SIMULATOR_FTW:
        assert _find("ftw", driver=driver)[0]["proof"] == "simulator"


def test_sok_marke_modell_och_roll():
    assert _find("brand", brand="Solis", role="battery")
    hits = driver_catalog.search(CATALOG, "SH10RT")
    assert hits and all("sh10rt" in e["search"] for e in hits)
    assert any(e["driver"] == "sungrow" for e in hits)
    assert driver_catalog.search(CATALOG, "škoda") == \
        driver_catalog.search(CATALOG, "skoda")
    assert driver_catalog.search(CATALOG, "nibe", role="heatpump")
    assert not driver_catalog.search(CATALOG, "nibe", role="spa")
    assert not driver_catalog.search(CATALOG, "finns-inte-alls-xyz")


def test_sajten_15_sprak_genererad_katalog_inga_handlistor():
    for lang in LANGS:
        page = ROOT / "docs" / ("index.html" if lang == "sv"
                                else f"{lang}/index.html")
        html = page.read_text(encoding="utf-8")
        assert 'id="eqgrid"' in html and 'id="eqsearch"' in html, lang
        assert "driver-catalog.js" in html, lang
        # Handskrivna chips ruttnar och överdriver — de ska vara borta.
        assert 'class="eq-chip' not in html, lang
    js = (ROOT / "docs" / "driver-catalog.js").read_text(encoding="utf-8")
    for lang in LANGS:
        assert re.search(rf"\b{lang}: \{{ roles:", js), lang
    for proof in driver_catalog.PROOFS:
        assert js.count(proof + ":") >= len(LANGS), proof


def test_appen_och_webben_samma_kort_15_sprak():
    card = (ROOT / "smartbox" / "static" / "driver_catalog.js").read_text(
        encoding="utf-8")
    keys = set(re.findall(r'tr\("([^"]+)"\)', card))
    keys |= set(re.findall(r': "([^"]+)"', card.split("const ROLE")[1]
                           .split("};")[0]))
    for const in ("CONTROL", "PROOF", "NOTE"):
        keys |= set(re.findall(r': "([^"]+)"',
                               card.split(f"const {const}")[1].split("};")[0]))
    assert len(keys) >= 30
    for lang in LANGS:
        if lang == "sv":
            continue  # svenska är källspråket i gränssnittet
        data = json.loads((ROOT / "smartbox" / "i18n" / f"{lang}.json")
                          .read_text(encoding="utf-8"))
        missing = [k for k in keys if not data.get(k)]
        assert not missing, (lang, missing)
    for surface in ("ewapp/static/index.html",
                    "webdashboard/static/index.html"):
        assert "driver_catalog.js" in (ROOT / surface).read_text(
            encoding="utf-8"), surface
    assert "/api/driver-catalog" in (ROOT / "ewapp" / "app.py").read_text(
        encoding="utf-8")
    assert "/api/driver-catalog" in (ROOT / "webdashboard" / "app.py").read_text(
        encoding="utf-8")
