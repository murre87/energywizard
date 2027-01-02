"""Stilen Stram: enda stilen (Emil 2027-01-02), samma regler som resten av appen."""
import os
import re
import subprocess

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def test_stram_js():
    r = subprocess.run(["node", "scripts/test_ewapp_stram.cjs"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_stram_ar_enda_stilen():
    html = _read("ewapp", "static", "index.html")
    assert '<link rel="stylesheet" href="stram.css">' in html
    assert "style.css" not in html and "ew_style" not in html
    assert not os.path.exists(os.path.join(ROOT, "ewapp", "static", "style.css"))
    js = _read("ewapp", "static", "app.js") + _read("ewapp", "static", "stram.js")
    for old in ("Mjuk (standard)", "style:flat", "style:classic", "ew_style"):
        assert old not in js, old
    assert html.index('src="stram.js"') < html.index('src="app.js"')


def test_filerna_serveras_med_version():
    app = _read("ewapp", "app.py")
    for f in ("stram.css", "stram.js"):
        assert f'@app.get("/{f}")' in app
        assert f'"{f}"' in app.split("for asset in (")[1].split(")")[0]
        assert f'"{f}"' in _read("ewapp", "static", "sw.js")


def test_kantig_och_lasbar():
    css = re.sub(r"/\*.*?\*/", "", _read("ewapp", "static", "stram.css"), flags=re.S)
    for v in re.findall(r"border-radius:([^;}]+)", css):
        for px in re.findall(r"(\d+)px", v):
            assert int(px) <= 6, v
    assert "gradient" not in css and "backdrop-filter" not in css
    assert all(int(x) >= 12 for x in re.findall(r"font-size:(\d+)px", css))


def test_lampor_i_appen_kraver_agare():
    app = _read("ewapp", "app.py")
    part = app.split("# ---- Lampgrupper")[1].split('@app.post("/api/shadow-report/dismiss")')[0]
    assert part.count("@app.") == 3
    assert part.count("_lamp_owner(request)") == 2 and 'if _role(request) != "owner"' in part


def test_lampval_delas_med_webben():
    import sys
    sys.path.insert(0, os.path.join(ROOT, "smartbox"))
    import lamp_menu
    r = lamp_menu.choices([{"e": "light.a", "n": "A", "a": "Kök"}, {"e": "switch.b", "n": "B", "a": "Kök"},
                           {"e": "sensor.x"}, {"e": "light.g", "n": "Alla", "members": ["light.a", "switch.b"]}])
    assert [e["entity"] for e in r["entities"]] == ["light.g", "light.a", "switch.b"]
    assert r["ha_groups"] == [{"name": "Alla", "entities": ["light.a", "switch.b"]}, {"name": "Kök", "entities": ["light.a", "switch.b"]}]
