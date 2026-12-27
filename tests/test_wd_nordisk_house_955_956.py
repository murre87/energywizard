"""#955 WD tema Nordisk blå + #956 husanimation med eget val.

Statiska kontroller (samma stil som test_wd2_dashboard.py): tokens, platt utan
glass/gradient, ingen sidscroll på mobil, skarp-knappen längst upp till höger,
bara E/F på dator och G på mobil, med val under bilden + paus, planklockans bågar/spel/panel,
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


def test_956_bara_ef_husvarianter_val_under_bilden_paus_persistens():
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    for old in ("A Tvärsnitt", "B Flödesschema", "C Snett uppifrån", "D Planritning"):
        assert old not in wd2, old
    assert 'const HOUSE_VARIANTS = [["e", "E Energibalans"], ["f", "F Raka ledningar"]];' in wd2
    assert 'houseVariant = "f"' in wd2  # F förvald i webbläsaren (Emil 2026-12-21); gamla A-D-val landar också på F
    assert 'if (!["e", "f"].includes(houseVariant)) houseVariant = "f";' in wd2
    assert "data-house-variant" in wd2 and "w2-housechoice" in wd2
    # Valet ligger direkt under husbilden (svg först, sedan choice; G-mobilreturen
    # tidigare i filen har också ${choice}, därför sista förekomsten)
    assert wd2.index('class="w2-house"') < wd2.rindex("${choice}")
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
    assert "html.w2m .w2-housechoice" not in css  # ingen G-knapp på mobil (toppbar A)
    js = _read("webdashboard/static/wd2/wd2.js")
    assert "stackN" in js  # F:s sidboxar (bil/spa) staplas utanför huset
    app = _read("webdashboard/static/app.js")
    assert 'class="grid cargrid"' in app
    assert "(t1 - t0) / step > 5000" in app  # ogiltig pump-modes-data får inte låsa sidan


def test_husanimering_ef_dator_g_mobil_2026_12_18():
    """Emils val 2026-12-18: E eller F valbar på dator, G på mobil.
    E Energibalans (bandbredd = kW), F raka ledningar via elcentralen,
    G In och ut (stapellista). Samma flödesnoder, inga exempelvärden."""
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    for variant in ("E Energibalans", "F Raka ledningar"):
        assert variant in wd2, variant
    assert '["e", "f"].includes(p.house_variant)' in wd2  # bara E/F sparas som val
    assert 'houseVariant === "e"' in wd2 and 'houseVariant === "f"' in wd2
    # Mobil får alltid G, oavsett sparad datorvariant
    assert 'classList.contains("w2m")' in wd2
    assert 'data-house-variant="g"' in wd2 and "Kommer in" in wd2 and "Går till" in wd2
    assert "Stapeln är andelen av hemmets effekt" in wd2
    # In/ut härleds ur noderna: batteri ger/laddar, nät köper/säljer, övrigt = resten
    assert "Övrigt hus" in wd2 and "knownOutKw" in wd2
    assert "det som inte mäts separat" in wd2
    # Inga hårdkodade exempelvärden/namn från förslagsfilen
    for fake in ("Kia EV6", "2,4 kW", "eco 10"):
        assert fake not in wd2, fake
    # Backend accepterar bara e/f (g är inte ett sparat val); gamla A-D läses som F
    app_py = _read("webdashboard/app.py")
    assert 'HOUSE_VARIANTS = ("e", "f")' in app_py
    assert 'in HOUSE_VARIANTS else "f"' in app_py
    # Standard i webbläsaren är F Raka ledningar (Emil 2026-12-21);
    # sparat eget val (localStorage/server) vinner alltid över standarden
    assert 'let houseVariant = "f"' in wd2
    assert 'localStorage.getItem("ew_house_variant") || "f"' in wd2
    assert 'if (!["e", "f"].includes(houseVariant)) houseVariant = "f";' in wd2
    assert '"house_variant ska vara e eller f"' in app_py
    css = _read("webdashboard/static/wd2/wd2.css")
    assert ".w2-housewrap.w2-ef{max-width:760px" in css  # E/F inte jättestora på bred skärm
    assert ".w2-gtrack" in css and "w2flowdash" in css
    assert "linear-gradient" not in css


def test_mobil_toppbar_a_2026_12_18():
    """Emils val A 2026-12-18: kompakt enradstoppbar på mobil — titeln hel
    synlig, Moln-pill, "Skarp på", … sist, hus-ID i …-menyn, ingen G-knapp
    (G väljs automatiskt), liten Pausa i huskortets hörn."""
    wd2 = _read("webdashboard/static/wd2/wd2.js")
    css = _read("webdashboard/static/wd2/wd2.css")
    # G-knappen borta, Pausa liten i hörnet
    assert ">G In och ut</button>" not in wd2
    assert 'class="w2-housepause" data-house-pause' in wd2
    assert ".w2-housepause{position:absolute" in css
    # Hus-ID dolt i toppbaren på mobil, finns i …-menyn med kopiering
    assert "html.w2m #house-id { display:none; }" in css
    assert 'id="w2-houseid"' in wd2 and '$("house-id")' in wd2
    # Emil 2026-12-18 kväll: hus-ID:t hittades inte i …-menyn (låg längst
    # ner under vecket). Nu överst i menyn, alltid i DOM:en, synkas från
    # #house-id när menyn öppnas och kopieras direkt med fallback.
    assert wd2.index('id="w2-houseid"') < wd2.index("groups.map")
    assert "function syncHouseId()" in wd2 and wd2.count("syncHouseId();") >= 3
    assert "navigator.clipboard.writeText(id)" in wd2
    assert "fallbackCopy" in wd2 and 'execCommand("copy")' in wd2
    assert ".w2-houseid-empty { display:none !important; }" in css
    # Piller + kort Skarp-etikett på mobil, full text på dator
    assert "html.w2m #sharpbtn { border-radius:99px" in css
    assert "html.w2m #sharpbtn .tb-full { display:none; }" in css
    ver = _read("webdashboard/static/verification.js")
    assert 'class="tb-full"' in ver and 'class="tb-short"' in ver
    assert 'tr("Aktiv styrning")' in ver and 'tr("Aktiv styrning på")' in ver
    assert 'tr("Skuggläge")' in ver and "cloudbtn" not in ver
    vcss = _read("webdashboard/static/verification.css")
    assert ".tb-short { display:none; }" in vcss
    # Titeln kläms inte av knapparna: brand-block får sin bredd, knappar fasta
    assert "html.w2m .brand-block { min-width:0; flex:0 1 auto; }" in css
