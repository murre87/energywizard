"""#955 WD tema Nordisk blå + #956 husanimation med eget val.

Statiska kontroller (samma stil som test_wd2_dashboard.py): tokens, platt utan
glass/gradient, ingen sidscroll på mobil, skarp-knappen längst upp till höger,
alla fyra husvarianter med val under bilden + paus, planklockans bågar/spel/panel,
och att inget befintligt WD-innehåll (sidor/inventarie) försvunnit.
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_955_nordisk_bla_tokens_platt_ingen_glass():
    style = _read("webdashboard/static/style.css")
    for token in ("--bg:#F4F7FA", "--card:#FFFFFF", "--txt:#142433", "--primary:#1D6FB8",
                  "--deep:#0F4C81", "--soft:#E3EEF7", "--line:#D6E2EC", "--r:14px",
                  "--amber:#D97706", "--ok:#1E7A4C"):
        assert token in style, token
    assert "linear-gradient" not in style and "radial-gradient" not in style
    assert "backdrop-filter" not in style and "data-glass" not in style
    app = _read("webdashboard/static/app.js")
    assert 'de.removeAttribute("data-glass")' in app  # glasläget aldrig på i WD
    wd2css = _read("webdashboard/static/wd2/wd2.css")
    assert "linear-gradient" not in wd2css


def test_955_ingen_sidscroll_kompakt_mobil():
    style = _read("webdashboard/static/style.css")
    assert "overflow-x:clip" in style
    assert "minmax(min(100%,270px), 1fr)" in style  # grid krymper i stället för att scrolla
    wd2css = _read("webdashboard/static/wd2/wd2.css")
    assert "html.w2m .w2-house { display:block; }" in wd2css  # huset syns kompakt på mobil
    assert "max-width:100%" in wd2css
    assert "prefers-reduced-motion" in style


def test_955_skarp_knapp_langst_upp_till_hoger_gra_klickbar():
    html = _read("webdashboard/static/index.html")
    assert html.index('id="logoutbtn"') < html.index('id="sharpbtn"')  # sist = längst till höger
    ver = _read("webdashboard/static/verification.js")
    assert "btn.onclick = open" in ver and 'classList.toggle("shadow"' in ver  # grå men klickbar
    css = _read("webdashboard/static/verification.css")
    assert "#sharpbtn.shadow" in css and "#1D6FB8" in css and "#0F4C81" in css


def test_955_inventarie_bevarad_alla_sidor_och_oversikt():
    app_py = _read("webdashboard/app.py")
    for page in ("oversikt", "ekonomi", "elforbrukning", "elbil", "varmepump", "solceller",
                 "spabad", "lampor", "temperaturer", "prognos", "historik", "logg", "app",
                 "installningar", "aviseringar", "nyheter", "om", "system"):
        assert f'"id": "{page}"' in app_py, page
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    for kept in ("Huset just nu", "Följer enheterna planen idag?", "kurvlabb", "bnav",
                 "androidpromoslot", "savingsslot", "w2-kpis", "deviceHtml", "kpiHtml"):
        assert kept in wd2, kept
    app = _read("webdashboard/static/app.js")
    for kept in ("flowslot", "planCardHtml", "mountFlow", "mountPlan", "EWPlanView"):
        assert kept in app, kept


def test_956_fyra_husvarianter_val_under_bilden_paus_persistens():
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    for variant in ("A Tvärsnitt", "B Flödesschema", "C Snett uppifrån", "D Planritning"):
        assert variant in wd2, variant
    assert 'houseVariant = "a"' in wd2  # A förvald/rekommenderas
    assert "data-house-variant" in wd2 and "w2-housechoice" in wd2
    # Valet ligger direkt under husbilden (svg först, sedan choice)
    assert wd2.index('class="w2-house"') < wd2.index("${choice}")
    assert "data-house-pause" in wd2 and "prefers-reduced-motion" in wd2
    assert "animateMotion" in wd2 and "keyPoints" in wd2  # prickar, riktning
    assert "4.2 - kw * 0.4" in wd2  # fart efter kW
    # Samtidigt: sol/nät/pump/varmvatten/bil/spa/batteri läses ur samma flöde
    for key in ('by("sol")', 'by("nat")', 'by("varmepump")', 'by("varmvatten")',
                'by("spabad")', 'by("batteri")', 'startsWith("ev_")'):
        assert key in wd2, key
    # Persistens per användare i config + localStorage-reserv
    assert "api/ui-prefs" in wd2 and "ew_house_variant" in wd2
    app_py = _read("webdashboard/app.py")
    assert '@app.get("/api/ui-prefs")' in app_py and '@app.post("/api/ui-prefs")' in app_py
    assert "ui_prefs" in app_py and "HOUSE_VARIANTS" in app_py


def test_955_planklocka_dragbar_bagar_spel_panel():
    pc = _read("smartbox/static/planclock.js")
    assert "pointerdown" in pc and "ewpc-hand" in pc  # dragbar
    for arc in ("ringDefs", "L.pump", "L.hw", "L.spa", "L.disk"):
        assert arc in pc, arc
    assert "ewpc-play" in pc and "setInterval" in pc  # drag/play
    assert "ewpc-panel" in pc and "L.runs" in pc and "L.next" in pc  # panel tid/pris/sol/körs/härnäst
    assert "ewpc-why" in pc and "cheapWhy" in pc  # förklaringstext i mitten
    app = _read("webdashboard/static/app.js")
    assert 'defaultMode: "clock"' in app  # planklockan låst överst som förval i WD


def test_plan_clock_load_intervals_bara_verklig_plan():
    import plan_clock
    now = datetime(2026, 12, 16, 10, 7, tzinfo=plan_clock.SWE)
    prices = [(now.replace(minute=0) + timedelta(minutes=15 * k), 1.0 + k / 100) for k in range(96)]
    out = plan_clock.build(now, prices, load_intervals=[
        ("hw", now.replace(minute=0) + timedelta(hours=2), now.replace(minute=0) + timedelta(hours=3)),
        ("spa", now.replace(minute=0) + timedelta(hours=5), now.replace(minute=0) + timedelta(hours=6)),
        ("okand", now, now + timedelta(hours=1)),
    ])
    slots = out["slots"]
    assert any(s["hw"] for s in slots) and any(s["spa"] for s in slots)
    assert not any(s["disk"] for s in slots)  # ingen diskplan = ingen båge, inget påhittat
    assert all(set(("hw", "spa", "disk")) <= set(s) for s in slots)


def test_skarptest_mobil_topbar_husbild_elbil():
    """Skärmtest 2026-12-16 (Emils foto): sidtiteln klipptes till 'Ö…', spabad-rutan
    hamnade utanför husbildens viewBox och bilkorten klämdes i två kolumner."""
    css = _read("webdashboard/static/wd2/wd2.css")
    assert "html.w2m .w2-hdr-temps { display:none; }" in css
    assert "html.w2m .grid.cargrid { grid-template-columns:1fr; }" in css
    assert "html.w2m .w2-housechoice { flex-wrap:nowrap; }" in css
    js = _read("webdashboard/static/wd2/wd2.js")
    assert "stackN" in js and "198 + Math.max(0, stackN - 1) * 64 + 38" in js
    app = _read("webdashboard/static/app.js")
    assert 'class="grid cargrid"' in app
    assert "(t1 - t0) / step > 5000" in app  # ogiltig pump-modes-data får inte låsa sidan


def test_house_capped_on_wide_screens():
    """Husbilden får inte skala upp till hela kortbredden på breda skärmar (Emil 2026-12-18)."""
    css = (ROOT / "webdashboard" / "static" / "wd2" / "wd2.css").read_text(encoding="utf-8")
    assert "max-width:min(100%,760px)" in css
    assert ".w2-house{max-height:62vh}" in css
