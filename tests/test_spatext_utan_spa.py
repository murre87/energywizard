"""Hus utan spa: spatext döljs i app/WD/beslut (idé från larsfrisk, egen implementation)."""
from pathlib import Path
R = Path(__file__).resolve().parent.parent
def read(p): return (R/p).read_text(encoding="utf-8")
def test_payload_bar_has_spa():
    assert '"has_spa"' in read("ewapp/app.py")
    assert '"has_spa": _house_parts()[1]' in read("webdashboard/app.py")
def test_borta_text_grindad_bada_frontend():
    for f in ("ewapp/static/app.js","webdashboard/static/app.js"):
        src=read(f); assert "has_spa === false" in src and "låter spabadet svalna" in src
        assert 'och låter spabadet svalna. Hemma' not in src
def test_app_installningar_och_kort_grindade():
    src=read("ewapp/static/app.js")
    assert 'defs.filter((d) => d[0] !== "hus-spabad")' in src
    assert src.count("has_spa === false") >= 5
def test_beslutslogg_utan_spa():
    src=read("smartbox/gpm.py")
    assert "Spabad i dvala, {_hw_word}" not in src
    assert "has_spa" in src
