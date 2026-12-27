"""Batch 3 installation/plug-and-play (buggrapport 2026-12-18 punkter
3, 11-18, 30-32, 35, 36 + medel gränssnitt/installation).

Källåsande tester där beteendet bor i JS/YAML/skal, enhetstester där
logiken är ren Python. JS-beteende körs i test_batch3_installation.cjs.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


APP_JS = read("webdashboard", "static", "app.js")
WD2_JS = read("webdashboard", "static", "wd2", "wd2.js")
VERIF_JS = read("webdashboard", "static", "verification.js")
WD_APP = read("webdashboard", "app.py")
EWAPP = read("ewapp", "app.py")


# Punkt 3: onboarding kastas inte till login ------------------------------
def test_wd2_polls_only_when_shell_active():
    assert "pollHeaderTemps" in WD2_JS
    assert 'shell.classList.contains("on")' in WD2_JS
    # Den ovillkorliga pollen vid laddning är borta.
    assert 'api("api/overview").then(updateHeaderTemps).catch(() => {});\n    setInterval' not in WD2_JS


def test_api_401_never_hides_setup():
    assert "setupVisible()" in APP_JS
    assert "if (!setupVisible()) showLogin()" in APP_JS
    assert "if (setupVisible()) return;" in APP_JS


# Punkt 11+18: verifiering skriver inte över scheman, ljuger inte ---------
def test_comfort_save_preserves_days_soc_enabled():
    assert "days: [0, 1, 2, 3, 4, 5, 6]" not in VERIF_JS
    assert "soc: car.soc || 100" not in VERIF_JS
    assert "days: s.days" in VERIF_JS and "soc: s.soc" in VERIF_JS
    assert "comfortCarsHtml" in VERIF_JS  # faktiska värden i kortet
    assert "inget laddschema - inget skapas här" in VERIF_JS


def test_comfort_partial_failure_is_honest_not_confirmed():
    assert "Hann sparas" in VERIF_JS
    assert "inte bekräftad" in VERIF_JS
    assert "day_of_week" in WD_APP  # hela schemat ur databasen
    assert '"schedule": schedule' in WD_APP


def test_draft_save_failure_is_not_silent():
    assert "Bekräftelsen kunde inte sparas på servern" in VERIF_JS


# Punkt 12: oescapat innerHTML --------------------------------------------
def test_user_and_ha_strings_escaped():
    for bad in ("${c.name}", "${d.error}", "${e.message}", "· \" + c.status",
                "${d.solar.pv_power_entity", "${item.driver}",
                'data-car="${c.id}"', 'data-key="${i.key}"'):
        assert bad not in APP_JS, bad
    assert "${esc(c.name)}" in APP_JS
    assert "function esc(s)" in APP_JS


# Punkt 13: ingen Predbat-parallell ------------------------------------------------
def test_no_parallel_control_recommendation():
    assert "kör Predbat parallellt" not in APP_JS
    assert "Stäng av annan batteristyrning" in APP_JS
    assert "leverantörens AI-läge" in APP_JS


# Punkt 14: guide ärlig -----------------------------------------------------
def test_dontknow_only_marks_done_when_chose():
    assert "let chose = false" in APP_JS
    assert "if (chose) done.add(id); else done.delete(id);" in APP_JS
    assert "Sverige antas inte" in APP_JS
    assert "setupDevices(total)" in APP_JS  # steg 3 visas
    assert "Sparar…" in APP_JS and "Inget är sparat" in APP_JS
    assert "ihopparningen avbröts" in APP_JS  # index-parning bekräftas


def test_price_source_country_not_assumed_sweden():
    assert 'mountPriceSource("discprice", (((d.install_guide' in APP_JS
    assert "hämtas från landet i Home Assistant" in APP_JS


# Punkt 15: lampor ----------------------------------------------------------
def test_lamp_action_never_saves_whole_config():
    start = APP_JS.index("async function lampAction")
    body = APP_JS[start:start + 900]
    assert "collectLamp()" in body  # bara för osparat-jämförelsen
    assert 'postJSON("api/lamp-menu", { config: collectLamp() })' not in body
    assert "osparade ändringar" in body
    assert "entitiesError" in APP_JS
    assert "Inga lampor att" in WD_APP  # tom grupp är inte fake-success


# Punkt 16: mätareditor fail-closed -----------------------------------------
def test_meter_editor_fail_closed_on_api_error():
    assert "entitiesError" in APP_JS
    assert "main !== _meter.originalMain" in APP_JS
    assert "går inte att kontrollera" in APP_JS


# Punkt 17: varningar/knappar/toggles ljuger inte ---------------------------
def test_warnings_and_buttons_survive_api_errors():
    assert "Kontrollvarningar kunde inte läsas" in APP_JS
    assert "Skuggläget kunde inte läsas" in APP_JS
    # EN brytare (Emil 2026-12-27): okänt läge visas som "Aktiv styrning ?",
    # ingen separat Skarp/Moln-pill längre.
    assert 'tr("Aktiv styrning") + " ?"' in VERIF_JS
    assert "Skarp ?" not in VERIF_JS and "Moln ?" not in VERIF_JS
    assert "function toggleAction" in APP_JS
    assert APP_JS.count("toggleAction(e.target") >= 5
    assert "cb.checked = true; }" not in APP_JS.split("mountSupportDiag")[1][:600]


# Punkt 31: secure följer https ---------------------------------------------
def test_cookie_secure_follows_https():
    assert "secure=True" not in EWAPP
    assert "secure=True" not in WD_APP
    assert EWAPP.count("secure=_is_https(request)") == 3
    assert "secure=webauth.is_https(request)" in WD_APP


def test_is_https_helper():
    import webauth

    class Req:
        def __init__(self, proto, scheme):
            self.headers = {"x-forwarded-proto": proto} if proto else {}
            self.url = type("U", (), {"scheme": scheme})()

    assert webauth.is_https(Req("https", "http")) is True
    assert webauth.is_https(Req("", "https")) is True
    assert webauth.is_https(Req("", "http")) is False
    assert webauth.is_https(Req("http", "http")) is False


# Punkt 32: första lösenord + gästroll ---------------------------------------
def test_setup_code_logic():
    import setup_code
    code = setup_code.generate()
    assert len(setup_code.normalize(code)) == 8
    assert setup_code.verify(code.lower().replace("-", " "), code)
    assert not setup_code.verify("XXXX-XXXX", code)
    assert not setup_code.verify(code, "")
    assert "needs_setup_code" in WD_APP
    assert "setup_code=None" in WD_APP  # förbrukad efter användning
    assert "Engångskoden" in APP_JS


def test_guest_cannot_read_owner_apis():
    import webauth
    for p in ("/api/settings", "/api/log", "/api/verification",
              "/api/tokens", "/api/installs", "/api/house-config/cars"):
        assert not webauth.guest_may_read(p), p
    for p in ("/api/overview", "/api/me", "/api/setup/status"):
        assert webauth.guest_may_read(p), p


# Punkt 35: install.sh backup -------------------------------------------------
def test_install_sh_backs_up_existing_compose():
    sh = read("install.sh")
    assert "docker-compose.yml.backup-$(date" in sh
    assert "cmp -s" in sh
    assert 'curl -fsSL "$URL" -o docker-compose.yml' not in sh


# Punkt 36: compose generisk, webb nåbar --------------------------------------
def test_compose_generic_default_and_web_reachable():
    yml = read("docker-compose.yml")
    assert "emil_house" not in yml
    assert "./config/house_config.example.yaml" in yml
    assert 'profiles: ["webdashboard"]' not in yml
    assert '"8503:8503"' in yml
    assert "required: false" in yml  # env_file saknas != startfel
    assert "${POSTGRES_USER}" not in yml  # generiska defaults


# Medel -----------------------------------------------------------------------
def test_medium_destructive_pairing_explain_homesearch():
    assert "Ta bort bilen ${" in APP_JS or "Ta bort bilen " in APP_JS
    assert "Återkalla enhetstoken?" in APP_JS
    assert "Ta bort Easee-kontot?" in APP_JS
    assert '<option value="family" selected>' in APP_JS  # inte Ägare förvald
    assert "ev.target.disabled = true" in APP_JS  # dubbelklick
    assert "bar.dataset.keys" in APP_JS  # förklaringsbalken tappar inte fokus
    assert "btn.disabled = true" in APP_JS  # home search parallellt
    assert 'd.battery.owner !== "ew"' in APP_JS  # omöjlig kombination


def test_js_behaviour_cjs():
    import shutil
    import subprocess
    if shutil.which("node") is None:
        import pytest
        pytest.skip("node saknas")
    result = subprocess.run(
        ["node", "tests/test_batch3_installation.cjs"],
        cwd=os.path.abspath(ROOT), capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "batch3 cjs ok" in result.stdout
